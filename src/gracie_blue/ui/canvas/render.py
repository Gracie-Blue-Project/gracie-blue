from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
)

from gracie_blue.geometry import (
    build_border_pieces,
    build_quilting_paths,
    build_sashing_pieces,
    build_shaped_outer_silhouette,
    cell_placement_polygon,
    create_grid_geometry,
    document_outer_silhouette_in,
    is_modular_grid,
    map_patch_to_cell,
    polygon_interior_point,
    transform_normalized_polygon,
    world_fpp_piece_polygons,
)
from gracie_blue.models import (
    BorderLayer,
    FPPLayer,
    FreeformLayer,
    FussyCutTransform,
    GridLayer,
    Point,
    QuiltDocument,
    RectBounds,
    ReferenceLayer,
    resolve_grid_line_color,
    should_show_grid_color_badge,
)
from gracie_blue.operations import (
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
)
from gracie_blue.ui.canvas.items import (
    SCENE_UNITS_PER_INCH,
    BorderGraphicsItem,
    FloatingBlockPatchGraphicsItem,
    FPPPieceGraphicsItem,
    FreeformPolygonGraphicsItem,
    PatchGraphicsItem,
    SashingGraphicsItem,
)
from gracie_blue.ui.textures import (
    build_fabric_brush,
    load_swatch_pixmap,
    polygon_bounds_center,
)


class CanvasRenderMixin:
    """Scene rebuilding and per-layer QGraphics rendering."""

    # ------------------------------------------------------------------
    # Coordinate helpers
    # ------------------------------------------------------------------

    @staticmethod
    def inches_to_scene(x_in: float, y_in: float) -> QPointF:
        return QPointF(x_in * SCENE_UNITS_PER_INCH, y_in * SCENE_UNITS_PER_INCH)

    @staticmethod
    def scene_to_inches(pos: QPointF) -> Point:
        return (pos.x() / SCENE_UNITS_PER_INCH, pos.y() / SCENE_UNITS_PER_INCH)

    @classmethod
    def _polygon_from_inches(cls, points: list[Point]) -> QPolygonF:
        return QPolygonF([cls.inches_to_scene(x, y) for x, y in points])

    # ------------------------------------------------------------------
    # Scene rendering
    # ------------------------------------------------------------------

    def _brush_for_fabric(
        self,
        doc: QuiltDocument,
        fabric_id: str | None,
        *,
        fussy_cut: FussyCutTransform | None = None,
        anchor_in: Point | None = None,
    ) -> QBrush:
        if fussy_cut is None:
            cached = self._brush_cache.get(fabric_id)
            if cached is not None:
                return cached
            fabric = doc.fabrics.get(fabric_id) if fabric_id is not None else None
            if (
                getattr(self, "_fabric_realism", False)
                and (fabric is None or not fabric.image_path)
            ):
                from gracie_blue.ui.canvas.realism import build_cotton_weave_brush

                base_hex = fabric.color_hex if fabric is not None else "#E6E4DF"
                col = QColor(base_hex)
                if not col.isValid():
                    col = QColor("#E6E4DF")
                brush = build_cotton_weave_brush(
                    col,
                    units_per_inch=SCENE_UNITS_PER_INCH,
                    grayscale=self._grayscale_mode,
                )
            else:
                brush = build_fabric_brush(
                    fabric,
                    units_per_inch=SCENE_UNITS_PER_INCH,
                    grayscale=self._grayscale_mode,
                )
            self._brush_cache[fabric_id] = brush
            return brush
        fabric = doc.fabrics.get(fabric_id) if fabric_id is not None else None
        return build_fabric_brush(
            fabric,
            units_per_inch=SCENE_UNITS_PER_INCH,
            grayscale=self._grayscale_mode,
            fussy_cut=fussy_cut,
            anchor_in=anchor_in,
        )

    def rebuild_scene(self) -> None:
        self.setUpdatesEnabled(False)
        try:
            self._rebuild_scene_inner()
        finally:
            self.setUpdatesEnabled(True)

    def _rebuild_scene_inner(self) -> None:
        self._scene.clear()
        self._marquee_rect_item = None
        self._brush_cache: dict[str | None, QBrush] = {}
        self._hover_item = None
        self._patch_items.clear()
        self._cell_patch_items: dict[tuple[str, str], list[PatchGraphicsItem]] = {}
        self._border_items.clear()
        self._freeform_items.clear()
        self._fpp_items.clear()
        self._sashing_items.clear()
        self._reference_items.clear()
        self._quilting_items.clear()
        self._selection_items.clear()
        self._cell_transform_handles_in.clear()
        self._transform_hud_item = None
        self._freeform_overlay_items.clear()
        self._draft_preview_items.clear()
        self._snap_guide_items.clear()
        self._measure_overlay_items.clear()
        self._active_snap_guides.clear()
        self._fussy_loupe_overlay_items.clear()
        self._active_geometry = None

        doc = self._document
        if doc is None:
            return

        quilt_w = doc.width_in * SCENE_UNITS_PER_INCH
        quilt_h = doc.height_in * SCENE_UNITS_PER_INCH
        pad = 12.0 * SCENE_UNITS_PER_INCH
        self._scene.setSceneRect(QRectF(-pad, -pad, quilt_w + 2 * pad, quilt_h + 2 * pad))

        # Soft 3-layer shadow & backing behind quilt (shaped if outer border is non-straight)
        shadow_layers = (
            (10.0, 11.0, 14, -22.0),
            (6.0, 7.0, 22, -21.0),
            (2.0, 3.0, 32, -20.0),
        )
        bg_brush = self._canvas_background_brush(doc)
        outer_sil = document_outer_silhouette_in(doc)
        if outer_sil is not None and len(outer_sil) >= 3:
            sil_qpoly = self._polygon_from_inches(outer_sil)
            for dx, dy, alpha, z_val in shadow_layers:
                shadow_poly = QGraphicsPolygonItem(sil_qpoly)
                shadow_poly.setPos(dx, dy)
                shadow_poly.setBrush(QBrush(QColor(0, 0, 0, alpha)))
                shadow_poly.setPen(Qt.PenStyle.NoPen)
                shadow_poly.setZValue(z_val)
                self._scene.addItem(shadow_poly)

            backing_poly = QGraphicsPolygonItem(sil_qpoly)
            backing_poly.setBrush(bg_brush)
            backing_pen = QPen(QColor("#5C6370"), 1.5)
            backing_pen.setCosmetic(True)
            backing_poly.setPen(backing_pen)
            backing_poly.setZValue(-10.0)
            self._scene.addItem(backing_poly)
        else:
            for dx, dy, alpha, z_val in shadow_layers:
                shadow = QGraphicsRectItem(QRectF(dx, dy, quilt_w, quilt_h))
                shadow.setBrush(QBrush(QColor(0, 0, 0, alpha)))
                shadow.setPen(Qt.PenStyle.NoPen)
                shadow.setZValue(z_val)
                self._scene.addItem(shadow)

            backing = QGraphicsRectItem(QRectF(0.0, 0.0, quilt_w, quilt_h))
            backing.setBrush(bg_brush)
            backing_pen = QPen(QColor("#5C6370"), 1.5)
            backing_pen.setCosmetic(True)
            backing.setPen(backing_pen)
            backing.setZValue(-10.0)
            self._scene.addItem(backing)

        # Render layers in stack order
        for layer_index, layer in enumerate(doc.layers):
            if not layer.visible:
                continue
            z_base = float(layer_index * 10)
            if isinstance(layer, GridLayer):
                self._render_grid_layer(doc, layer, z_base)
            elif isinstance(layer, BorderLayer):
                self._render_border_layer(doc, layer, z_base)
            elif isinstance(layer, FreeformLayer):
                self._render_freeform_layer(doc, layer, z_base)
            elif isinstance(layer, ReferenceLayer):
                self._render_reference_layer(layer, z_base)
            elif isinstance(layer, FPPLayer):
                self._render_fpp_layer(doc, layer, z_base)

        # Render batched pressed-seam bevels & appliqué loft shadows when Realism is active
        if getattr(self, "_fabric_realism", False):
            self._render_realism_bevels()

        # Render non-destructive Quilting / Stitching Preview Overlay above all fabric layers
        self._render_quilting_overlay(doc)

        # Prepare reusable hover highlight polygon
        self._hover_item = QGraphicsPolygonItem()
        hover_pen = QPen(QColor("#2563EB"), 2.0)
        hover_pen.setCosmetic(True)
        self._hover_item.setPen(hover_pen)
        self._hover_item.setBrush(QBrush(QColor(37, 99, 235, 36)))
        self._hover_item.setZValue(1000.0)
        self._hover_item.setVisible(False)
        self._scene.addItem(self._hover_item)
        self._rebuild_selection_overlay()
        self._rebuild_freeform_selection_overlay()
        self._rebuild_draft_polygon_preview()
        self._rebuild_measurement_overlay()

    def _render_realism_bevels(self) -> None:
        from gracie_blue.ui.canvas.realism import add_batched_seam_bevels

        pieced_shadow = QPainterPath()
        pieced_highlight = QPainterPath()
        for item in (*self._patch_items, *self._border_items, *self._fpp_items):
            poly = item.polygon()
            if poly.size() >= 3:
                pieced_shadow.addPolygon(poly.translated(0.65, 0.75))
                pieced_highlight.addPolygon(poly.translated(-0.35, -0.35))
        add_batched_seam_bevels(
            self._scene,
            pieced_shadow,
            pieced_highlight,
            z_value=860.0,
            is_applique=False,
        )

        app_shadow = QPainterPath()
        app_highlight = QPainterPath()
        for item in self._freeform_items:
            if isinstance(item, FreeformPolygonGraphicsItem):
                poly = item.polygon()
                if poly.size() >= 3:
                    app_shadow.addPolygon(poly.translated(1.4, 1.8))
                    app_highlight.addPolygon(poly.translated(-0.4, -0.4))
        add_batched_seam_bevels(
            self._scene,
            app_shadow,
            app_highlight,
            z_value=870.0,
            is_applique=True,
        )

    def _render_quilting_overlay(self, doc: QuiltDocument) -> None:
        from gracie_blue.ui.canvas.realism import render_realistic_quilting_overlay

        spec = doc.quilting_overlay
        paths = build_quilting_paths(doc.width_in, doc.height_in, spec)
        if not paths:
            return
        scene_paths = [
            [self.inches_to_scene(*pt) for pt in poly] for poly in paths if len(poly) >= 2
        ]
        items = render_realistic_quilting_overlay(
            self._scene,
            scene_paths,
            spec,
            realism=bool(getattr(self, "_fabric_realism", False)),
            z_value=900.0,
        )
        self._quilting_items.extend(items)  # type: ignore[arg-type]

    def _render_fpp_patch_label(
        self,
        pts_in: list[Point],
        label: str,
        opacity: float,
        z_value: float,
    ) -> None:
        if not label or len(pts_in) < 3:
            return
        lx, ly = polygon_interior_point(pts_in)
        scene_pt = self.inches_to_scene(lx, ly)
        label_font = QFont("Sans Serif", 9)
        label_font.setBold(True)
        txt = QGraphicsSimpleTextItem(label)
        txt.setFont(label_font)
        txt.setBrush(QBrush(QColor("#111827")))
        txt.setFlag(
            QGraphicsSimpleTextItem.GraphicsItemFlag.ItemIgnoresTransformations,
            True,
        )
        bounds = txt.boundingRect()
        txt.setPos(
            scene_pt.x() - bounds.width() * 0.35,
            scene_pt.y() - bounds.height() * 0.35,
        )
        txt.setOpacity(opacity)
        txt.setZValue(z_value)
        self._scene.addItem(txt)

    def _seam_pen(self, width: float = 1.0, color_hex: str = "#24272B") -> QPen:
        if not self._show_seam_lines:
            return QPen(Qt.PenStyle.NoPen)
        pen = QPen(QColor(color_hex), width)
        pen.setCosmetic(True)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        return pen

    def _render_grid_layer(self, doc: QuiltDocument, layer: GridLayer, z_base: float) -> None:
        canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        is_active = layer.id == self._active_layer_id
        if is_active:
            self._active_geometry = geom

        clip_poly = geom.clip_polygon() if hasattr(geom, "clip_polygon") else None

        seam_pen = self._seam_pen(1.0)

        # Render SquareGrid sashing strips & cornerstones cleanly behind/between blocks
        for sp in build_sashing_pieces(layer.grid_spec):
            if len(sp.points) < 3:
                continue
            s_brush = self._brush_for_fabric(doc, sp.fabric_id)
            s_item = SashingGraphicsItem(
                self._polygon_from_inches(sp.points),
                layer_id=layer.id,
                part=sp.part,
            )
            s_item.setBrush(s_brush)
            s_item.setPen(seam_pen)
            s_item.setOpacity(layer.opacity)
            s_item.setZValue(z_base + (0.8 if sp.part == "strip" else 0.9))
            self._scene.addItem(s_item)
            self._sashing_items.append(s_item)

        grid_hex = resolve_grid_line_color(doc.layers, layer)
        has_distinct_grid_color = should_show_grid_color_badge(doc.layers, layer)

        empty_col = QColor(grid_hex)
        if has_distinct_grid_color:
            empty_col.setAlpha(220 if is_active else 115)
            empty_width = 1.35 if is_active else 1.0
        else:
            empty_col.setAlpha(215 if is_active else 135)
            empty_width = 1.0 if is_active else 0.9
        empty_grid_pen = QPen(empty_col, empty_width, Qt.PenStyle.DashLine)
        empty_grid_pen.setCosmetic(True)

        if has_distinct_grid_color:
            occ_col = QColor(grid_hex)
            occ_col.setAlpha(145 if is_active else 75)
            occupied_grid_pen = QPen(occ_col, 1.15 if is_active else 0.9)
        else:
            occupied_grid_pen = QPen(QColor(36, 39, 43, 85), 1.0)
        occupied_grid_pen.setCosmetic(True)

        if is_modular_grid(layer.grid_spec.grid_type):
            if self._show_grid_lines and hasattr(geom, "bounds_in"):
                b = geom.bounds_in()  # type: ignore[union-attr]
                step = max(1.0, float(layer.grid_spec.snap_increment_in))
                if step < 2.0 and max(b.width, b.height) > 36.0:
                    step = 2.0
                mod_col = QColor(grid_hex)
                mod_col.setAlpha(170 if is_active else 85)
                mod_pen = QPen(mod_col, 1.0 if is_active else 0.85, Qt.PenStyle.DotLine)
                mod_pen.setCosmetic(True)
                x_cur = b.x + step
                while x_cur < b.x + b.width - 1e-6:
                    p0 = self.inches_to_scene(x_cur, b.y)
                    p1 = self.inches_to_scene(x_cur, b.y + b.height)
                    ln = QGraphicsLineItem(p0.x(), p0.y(), p1.x(), p1.y())
                    ln.setPen(mod_pen)
                    ln.setOpacity(layer.opacity)
                    ln.setZValue(z_base + 0.5)
                    self._scene.addItem(ln)
                    x_cur += step
                y_cur = b.y + step
                while y_cur < b.y + b.height - 1e-6:
                    p0 = self.inches_to_scene(b.x, y_cur)
                    p1 = self.inches_to_scene(b.x + b.width, y_cur)
                    ln = QGraphicsLineItem(p0.x(), p0.y(), p1.x(), p1.y())
                    ln.setPen(mod_pen)
                    ln.setOpacity(layer.opacity)
                    ln.setZValue(z_base + 0.5)
                    self._scene.addItem(ln)
                    y_cur += step

            for b_idx, fb in enumerate(layer.modular_blocks):
                block = doc.blocks.get(fb.block_key)
                if block is None:
                    continue
                cell_poly = fb.cell_polygon()
                for patch in block.patches:
                    patch_poly = map_patch_to_cell(
                        patch.points,
                        cell_poly,
                        flip_h=fb.flip_h,
                        flip_v=fb.flip_v,
                        geometry_family=block.geometry_family,
                    )
                    if len(patch_poly) < 3:
                        continue
                    fab_id = resolve_floating_patch_fabric(doc, layer, fb.id, patch.patch_index)
                    fc = fb.fussy_cuts.get(patch.patch_index)
                    brush = self._brush_for_fabric(
                        doc,
                        fab_id,
                        fussy_cut=fc,
                        anchor_in=polygon_bounds_center(patch_poly) if fc is not None else None,
                    )
                    p_item = FloatingBlockPatchGraphicsItem(
                        self._polygon_from_inches(patch_poly),
                        layer_id=layer.id,
                        item_id=fb.id,
                        patch_index=patch.patch_index,
                    )
                    p_item.setBrush(brush)
                    p_item.setPen(seam_pen)
                    p_item.setOpacity(layer.opacity)
                    p_item.setZValue(z_base + 2.0 + b_idx * 0.01)
                    self._scene.addItem(p_item)
                    self._freeform_items.append(p_item)
                    if self._show_fpp_numbers and block.is_fpp:
                        self._render_fpp_patch_label(
                            patch_poly,
                            patch.fpp_display_label(),
                            layer.opacity,
                            z_base + 4.5,
                        )
            return

        is_fast_square = layer.grid_spec.grid_type == "square" and clip_poly is None
        unit_patch_cache: dict[
            tuple[str, int, bool, bool], list[tuple[int, list[Point], str]]
        ] = {}
        empty_outline_path = QPainterPath() if self._show_grid_lines else None
        occupied_outline_path = QPainterPath() if self._show_grid_lines else None
        has_empty_outlines = False
        has_occupied_outlines = False
        upi = SCENE_UNITS_PER_INCH

        for cell_key in geom.all_cell_keys():
            cell_poly_in = geom.cell_polygon(cell_key)
            placement = layer.cells.get(cell_key)

            if placement is not None and placement.block_key in doc.blocks:
                block = doc.blocks[placement.block_key]
                has_custom_xf = placement.has_custom_transform()
                if is_fast_square and not has_custom_xf:
                    u_key = (
                        placement.block_key,
                        placement.rotation_deg,
                        placement.flip_h,
                        placement.flip_v,
                    )
                    transformed_patches = unit_patch_cache.get(u_key)
                    if transformed_patches is None:
                        transformed_patches = [
                            (
                                patch.patch_index,
                                transform_normalized_polygon(
                                    patch.points,
                                    rotation_deg=placement.rotation_deg,
                                    flip_h=placement.flip_h,
                                    flip_v=placement.flip_v,
                                ),
                                patch.fpp_display_label(),
                            )
                            for patch in block.patches
                        ]
                        unit_patch_cache[u_key] = transformed_patches

                    x0_in, y0_in = cell_poly_in[0]
                    x1_in, y1_in = cell_poly_in[2]
                    cw_in = x1_in - x0_in
                    ch_in = y1_in - y0_in
                    x0_sc = x0_in * upi
                    y0_sc = y0_in * upi
                    cw_sc = cw_in * upi
                    ch_sc = ch_in * upi
                    fussy_map = placement.fussy_cuts
                    show_labels = self._show_fpp_numbers and block.is_fpp

                    for pidx, norm_pts, fpp_lbl in transformed_patches:
                        if len(norm_pts) < 3:
                            continue
                        fabric_id = resolve_patch_fabric(doc, layer, cell_key, pidx)
                        fc = fussy_map.get(pidx) if fussy_map else None
                        patch_poly_in: list[Point] | None = None
                        if fc is not None or (show_labels and fpp_lbl):
                            patch_poly_in = [
                                (x0_in + u * cw_in, y0_in + v * ch_in) for u, v in norm_pts
                            ]
                        if fc is not None and patch_poly_in is not None:
                            brush = self._brush_for_fabric(
                                doc,
                                fabric_id,
                                fussy_cut=fc,
                                anchor_in=polygon_bounds_center(patch_poly_in),
                            )
                        else:
                            brush = self._brush_for_fabric(doc, fabric_id)
                        qpoly = QPolygonF(
                            [QPointF(x0_sc + u * cw_sc, y0_sc + v * ch_sc) for u, v in norm_pts]
                        )
                        item = PatchGraphicsItem(
                            qpoly,
                            layer_id=layer.id,
                            cell_key=cell_key,
                            patch_index=pidx,
                        )
                        item.setBrush(brush)
                        item.setPen(seam_pen)
                        item.setOpacity(layer.opacity)
                        item.setZValue(z_base + 1.0)
                        self._scene.addItem(item)
                        self._patch_items.append(item)
                        self._cell_patch_items.setdefault((layer.id, cell_key), []).append(item)
                        if show_labels and fpp_lbl and patch_poly_in is not None:
                            self._render_fpp_patch_label(
                                patch_poly_in,
                                fpp_lbl,
                                layer.opacity,
                                z_base + 4.5,
                            )
                else:
                    unclipped_poly_in = (
                        geom.unclipped_cell_polygon(cell_key)
                        if hasattr(geom, "unclipped_cell_polygon")
                        else cell_poly_in
                    )
                    target_poly_in = (
                        cell_placement_polygon(unclipped_poly_in, placement)
                        if has_custom_xf
                        else unclipped_poly_in
                    )
                    patch_rot = 0 if has_custom_xf else placement.rotation_deg
                    for patch in block.patches:
                        patch_poly_in = map_patch_to_cell(
                            patch.points,
                            target_poly_in,
                            rotation_deg=patch_rot,
                            flip_h=placement.flip_h,
                            flip_v=placement.flip_v,
                            clip_polygon=clip_poly,
                            geometry_family=block.geometry_family,
                        )
                        if len(patch_poly_in) < 3:
                            continue
                        fabric_id = resolve_patch_fabric(doc, layer, cell_key, patch.patch_index)
                        fc = placement.fussy_cuts.get(patch.patch_index)
                        brush = self._brush_for_fabric(
                            doc,
                            fabric_id,
                            fussy_cut=fc,
                            anchor_in=(
                                polygon_bounds_center(patch_poly_in) if fc is not None else None
                            ),
                        )

                        item = PatchGraphicsItem(
                            self._polygon_from_inches(patch_poly_in),
                            layer_id=layer.id,
                            cell_key=cell_key,
                            patch_index=patch.patch_index,
                        )
                        item.setBrush(brush)
                        item.setPen(seam_pen)
                        item.setOpacity(layer.opacity)
                        item.setZValue(z_base + 1.0)
                        self._scene.addItem(item)
                        self._patch_items.append(item)
                        self._cell_patch_items.setdefault((layer.id, cell_key), []).append(item)
                        if self._show_fpp_numbers and block.is_fpp:
                            self._render_fpp_patch_label(
                                patch_poly_in,
                                patch.fpp_display_label(),
                                layer.opacity,
                                z_base + 4.5,
                            )

            if self._show_grid_lines:
                qpoly = self._polygon_from_inches(cell_poly_in)
                if placement is not None and occupied_outline_path is not None:
                    occupied_outline_path.addPolygon(qpoly)
                    occupied_outline_path.closeSubpath()
                    has_occupied_outlines = True
                elif empty_outline_path is not None:
                    empty_outline_path.addPolygon(qpoly)
                    empty_outline_path.closeSubpath()
                    has_empty_outlines = True

        if has_empty_outlines and empty_outline_path is not None:
            empty_item = QGraphicsPathItem(empty_outline_path)
            empty_item.setBrush(Qt.BrushStyle.NoBrush)
            empty_item.setPen(empty_grid_pen)
            empty_item.setOpacity(layer.opacity)
            empty_item.setZValue(z_base + 2.0)
            self._scene.addItem(empty_item)
        if has_occupied_outlines and occupied_outline_path is not None:
            occ_item = QGraphicsPathItem(occupied_outline_path)
            occ_item.setBrush(Qt.BrushStyle.NoBrush)
            occ_item.setPen(occupied_grid_pen)
            occ_item.setOpacity(layer.opacity)
            occ_item.setZValue(z_base + 2.05)
            self._scene.addItem(occ_item)

    def update_painted_cell_fast(
        self,
        layer_id: str,
        cell_key: str,
        fabric_id: str | None,
    ) -> bool:
        """Update a single-patch painted cell's brush in place without rebuilding the scene."""
        if self._document is None or not hasattr(self, "_cell_patch_items"):
            return False
        items = self._cell_patch_items.get((layer_id, cell_key))
        if items is None or len(items) != 1:
            return False
        items[0].setBrush(self._brush_for_fabric(self._document, fabric_id))
        return True

    def _render_border_layer(
        self,
        doc: QuiltDocument,
        layer: BorderLayer,
        z_base: float,
    ) -> None:
        seam_pen = self._seam_pen(1.0)
        sil_path: QPainterPath | None = None
        if layer.border_spec.edge_shape != "straight":
            sil_pts = build_shaped_outer_silhouette(layer.border_spec)
            if len(sil_pts) >= 3:
                sil_path = QPainterPath()
                sil_path.addPolygon(self._polygon_from_inches(sil_pts))
                sil_path.closeSubpath()

        pieces = build_border_pieces(layer.border_spec, doc)
        for piece in pieces:
            if len(piece.points) < 3:
                continue
            fabric = doc.fabrics.get(piece.fabric_id) if piece.fabric_id is not None else None
            brush = build_fabric_brush(
                fabric,
                units_per_inch=SCENE_UNITS_PER_INCH,
                grayscale=self._grayscale_mode,
            )
            qpoly = self._polygon_from_inches(piece.points)
            polys_to_draw: list[QPolygonF]
            if sil_path is not None:
                p_path = QPainterPath()
                p_path.addPolygon(qpoly)
                p_path.closeSubpath()
                clipped = p_path.intersected(sil_path)
                polys_to_draw = [
                    sp for sp in clipped.toSubpathPolygons() if sp.count() >= 3
                ]
            else:
                polys_to_draw = [qpoly]
            for draw_poly in polys_to_draw:
                item = BorderGraphicsItem(
                    draw_poly,
                    layer_id=layer.id,
                    region_kind=piece.region_kind,
                    region_name=piece.region_name,
                    color_slot=piece.color_slot,
                    unit_index=piece.unit_index,
                    patch_index=piece.patch_index,
                )
                item.setBrush(brush)
                item.setPen(seam_pen)
                item.setOpacity(layer.opacity)
                item.setZValue(z_base + 1.0)
                self._scene.addItem(item)
                self._border_items.append(item)
                if self._show_fpp_numbers and piece.fpp_label:
                    pts_in = [
                        (pt.x() / SCENE_UNITS_PER_INCH, pt.y() / SCENE_UNITS_PER_INCH)
                        for pt in draw_poly
                    ]
                    self._render_fpp_patch_label(
                        pts_in,
                        piece.fpp_label,
                        layer.opacity,
                        z_base + 4.5,
                    )

        if sil_path is not None:
            contour = QGraphicsPathItem(sil_path)
            c_pen = QPen(QColor("#334155"), 1.6)
            c_pen.setCosmetic(True)
            contour.setPen(c_pen)
            contour.setBrush(Qt.BrushStyle.NoBrush)
            contour.setOpacity(layer.opacity)
            contour.setZValue(z_base + 2.5)
            self._scene.addItem(contour)

    def _render_freeform_layer(
        self,
        doc: QuiltDocument,
        layer: FreeformLayer,
        z_base: float,
    ) -> None:
        seam_pen = self._seam_pen(1.2)

        # Render appliqué/improv polygons
        for idx, poly in enumerate(layer.polygons):
            world_pts = poly.world_points()
            if len(world_pts) < 3:
                continue
            fabric = doc.fabrics.get(poly.fabric_id) if poly.fabric_id is not None else None
            fc = poly.fussy_cut
            brush = build_fabric_brush(
                fabric,
                units_per_inch=SCENE_UNITS_PER_INCH,
                grayscale=self._grayscale_mode,
                fussy_cut=fc,
                anchor_in=polygon_bounds_center(world_pts) if fc is not None else None,
            )
            holes = [
                self._polygon_from_inches(h)
                for h in poly.world_holes()
                if len(h) >= 3
            ]
            item = FreeformPolygonGraphicsItem(
                self._polygon_from_inches(world_pts),
                layer_id=layer.id,
                item_id=poly.id,
                holes=holes,
            )
            item.setBrush(brush)
            item.setPen(seam_pen)
            item.setOpacity(layer.opacity)
            item.setZValue(z_base + 1.0 + idx * 0.001)
            self._scene.addItem(item)
            self._freeform_items.append(item)

        # Render floating blocks
        for b_idx, fb in enumerate(layer.blocks):
            block = doc.blocks.get(fb.block_key)
            if block is None:
                continue
            cell_poly = fb.cell_polygon()
            for patch in block.patches:
                patch_poly = map_patch_to_cell(
                    patch.points,
                    cell_poly,
                    flip_h=fb.flip_h,
                    flip_v=fb.flip_v,
                    geometry_family=block.geometry_family,
                )
                if len(patch_poly) < 3:
                    continue
                fab_id = resolve_floating_patch_fabric(doc, layer, fb.id, patch.patch_index)
                fabric = doc.fabrics.get(fab_id) if fab_id is not None else None
                fc = fb.fussy_cuts.get(patch.patch_index)
                brush = build_fabric_brush(
                    fabric,
                    units_per_inch=SCENE_UNITS_PER_INCH,
                    grayscale=self._grayscale_mode,
                    fussy_cut=fc,
                    anchor_in=polygon_bounds_center(patch_poly) if fc is not None else None,
                )
                p_item = FloatingBlockPatchGraphicsItem(
                    self._polygon_from_inches(patch_poly),
                    layer_id=layer.id,
                    item_id=fb.id,
                    patch_index=patch.patch_index,
                )
                p_item.setBrush(brush)
                p_item.setPen(seam_pen)
                p_item.setOpacity(layer.opacity)
                p_item.setZValue(z_base + 2.0 + b_idx * 0.01)
                self._scene.addItem(p_item)
                self._freeform_items.append(p_item)
                if self._show_fpp_numbers and block.is_fpp:
                    self._render_fpp_patch_label(
                        patch_poly,
                        patch.fpp_display_label(),
                        layer.opacity,
                        z_base + 4.5,
                    )

    def _canvas_background_brush(self, doc: QuiltDocument) -> QBrush:
        bg = doc.canvas_background
        if bg.mode == "fabric":
            return self._brush_for_fabric(doc, bg.fabric_id)
        col = QColor(bg.color_hex)
        if not col.isValid():
            col = QColor("#FCFCFA")
        if getattr(self, "_fabric_realism", False):
            from gracie_blue.ui.canvas.realism import build_cotton_weave_brush

            return build_cotton_weave_brush(
                col,
                units_per_inch=SCENE_UNITS_PER_INCH,
                grayscale=self._grayscale_mode,
            )
        if self._grayscale_mode:
            lum = round(0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue())
            col = QColor(lum, lum, lum)
        return QBrush(col)

    def _render_reference_layer(self, layer: ReferenceLayer, z_base: float) -> None:
        pixmap = load_swatch_pixmap(layer.image_path)
        if pixmap is None or pixmap.width() <= 0 or pixmap.height() <= 0:
            return
        item = QGraphicsPixmapItem(pixmap)
        target_w = layer.width_in * SCENE_UNITS_PER_INCH
        target_h = layer.height_in * SCENE_UNITS_PER_INCH
        sx = target_w / float(pixmap.width())
        sy = target_h / float(pixmap.height())
        from PySide6.QtGui import QTransform

        transform = QTransform()
        transform.translate(
            layer.x_in * SCENE_UNITS_PER_INCH + target_w / 2.0,
            layer.y_in * SCENE_UNITS_PER_INCH + target_h / 2.0,
        )
        transform.rotate(layer.rotation_deg)
        transform.translate(-target_w / 2.0, -target_h / 2.0)
        transform.scale(sx, sy)
        item.setTransform(transform)
        item.setOpacity(layer.opacity)
        item.setZValue(z_base + 0.5)
        self._scene.addItem(item)
        self._reference_items.append(item)

    def _render_fpp_layer(self, doc: QuiltDocument, layer: FPPLayer, z_base: float) -> None:
        seam_pen = self._seam_pen(1.5, "#111827")

        outline_pen = QPen(QColor("#1D4ED8"), 2.0, Qt.PenStyle.DashLine)
        outline_pen.setCosmetic(True)

        label_font = QFont("Sans Serif", 9)
        label_font.setBold(True)

        for s_idx, section in enumerate(layer.sections):
            for p_idx, (piece, pts_in) in enumerate(world_fpp_piece_polygons(section)):
                fabric = doc.fabrics.get(piece.fabric_id) if piece.fabric_id is not None else None
                fc = piece.fussy_cut
                brush = build_fabric_brush(
                    fabric,
                    units_per_inch=SCENE_UNITS_PER_INCH,
                    grayscale=self._grayscale_mode,
                    fussy_cut=fc,
                    anchor_in=polygon_bounds_center(pts_in) if fc is not None else None,
                )
                item = FPPPieceGraphicsItem(
                    self._polygon_from_inches(pts_in),
                    layer_id=layer.id,
                    section_id=section.id,
                    piece_number=piece.piece_number,
                )
                item.setBrush(brush)
                item.setPen(seam_pen)
                item.setOpacity(layer.opacity)
                item.setZValue(z_base + 1.0 + s_idx * 0.1 + p_idx * 0.001)
                self._scene.addItem(item)
                self._fpp_items.append(item)

                if layer.show_numbers:
                    lx, ly = polygon_interior_point(pts_in)
                    scene_pt = self.inches_to_scene(lx, ly)
                    txt = QGraphicsSimpleTextItem(section.piece_display_label(piece))
                    txt.setFont(label_font)
                    txt.setBrush(QBrush(QColor("#111827")))
                    txt.setFlag(
                        QGraphicsSimpleTextItem.GraphicsItemFlag.ItemIgnoresTransformations,
                        True,
                    )
                    bounds = txt.boundingRect()
                    txt.setPos(
                        scene_pt.x() - bounds.width() * 0.35,
                        scene_pt.y() - bounds.height() * 0.35,
                    )
                    txt.setOpacity(layer.opacity)
                    txt.setZValue(z_base + 5.0)
                    self._scene.addItem(txt)

            quad_in = section.section_quad_in()
            frame = QGraphicsPolygonItem(self._polygon_from_inches(quad_in))
            frame.setBrush(Qt.BrushStyle.NoBrush)
            frame.setPen(outline_pen)
            frame.setOpacity(layer.opacity)
            frame.setZValue(z_base + 4.0)
            self._scene.addItem(frame)
