from __future__ import annotations

import math
from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPen,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
)

from gracie_blue.geometry import (
    cell_placement_polygon,
    is_modular_grid,
)
from gracie_blue.models import (
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Point,
    RectBounds,
)
from gracie_blue.operations import (
    item_bounds_in,
    selection_bounds_in,
)
from gracie_blue.ui.canvas.items import (
    SCENE_UNITS_PER_INCH,
    FloatingBlockPatchGraphicsItem,
    FPPPieceGraphicsItem,
    FreeformPolygonGraphicsItem,
)


class CanvasSelectionMixin:
    """Cell/freeform selection, marquee overlay, and group drag."""

    @property
    def selected_cells(self) -> list[str]:
        return list(self._selected_cells)

    def set_selected_cells(self, cell_keys: list[str]) -> None:
        unique = list(dict.fromkeys(cell_keys))
        if unique == self._selected_cells:
            return
        self._selected_cells = unique
        self._rebuild_selection_overlay()
        self.selection_changed.emit(list(self._selected_cells))

    @property
    def selected_freeform_item(self) -> tuple[str, str, str] | None:
        return self._selected_freeform

    @property
    def selected_freeform_items(self) -> list[tuple[str, str, str]]:
        return list(self._selected_freeform_items)

    def set_selected_freeform_items(
        self,
        items: Sequence[tuple[str, str, str]],
        *,
        emit_signal: bool = True,
    ) -> None:
        """Set one or more selected Modular blocks / Freeform items (on the same layer)."""
        cleaned: list[tuple[str, str, str]] = []
        seen: set[tuple[str, str, str]] = set()
        target_layer_id = items[-1][0] if items else None
        for entry in items:
            if len(entry) != 3 or not all(entry):
                continue
            if target_layer_id is not None and entry[0] != target_layer_id:
                continue
            if entry not in seen:
                seen.add(entry)
                cleaned.append(entry)

        new_primary = cleaned[-1] if cleaned else None
        if cleaned == self._selected_freeform_items and new_primary == self._selected_freeform:
            self._rebuild_freeform_selection_overlay()
            return
        self._selected_freeform_items = cleaned
        self._selected_freeform = new_primary
        if self._ff_node_edit_mode and (
            len(cleaned) != 1 or new_primary is None or new_primary[1] != "polygon"
        ):
            self._ff_node_edit_mode = False
            self._ff_drag_node_index = None
            self.freeform_node_edit_toggled.emit(False)
        self._rebuild_freeform_selection_overlay()
        if emit_signal:
            if new_primary is None:
                self.freeform_item_selected.emit("", "", "")
            else:
                self.freeform_item_selected.emit(*new_primary)
            self.freeform_multi_selection_changed.emit(list(cleaned))

    def select_items_in_rect(
        self,
        rect_in: RectBounds,
        *,
        additive: bool = False,
    ) -> list[tuple[str, str, str]]:
        """Select all Modular blocks or Freeform items on the active layer intersecting rect."""
        if self._document is None or self._active_layer_id is None:
            return []
        try:
            layer = self._document.get_layer(self._active_layer_id)
        except KeyError:
            return []
        if not layer.visible:
            return []

        def _intersects(r: RectBounds) -> bool:
            return (
                (r.x + r.width) >= rect_in.x
                and (rect_in.x + rect_in.width) >= r.x
                and (r.y + r.height) >= rect_in.y
                and (rect_in.y + rect_in.height) >= r.y
            )

        found: list[tuple[str, str, str]] = []
        if isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type):
            for fb in layer.modular_blocks:
                r = item_bounds_in(layer, "block", fb.id)
                if r is not None and _intersects(r):
                    found.append((layer.id, "block", fb.id))
        elif isinstance(layer, FreeformLayer):
            for poly in layer.polygons:
                r = item_bounds_in(layer, "polygon", poly.id)
                if r is not None and _intersects(r):
                    found.append((layer.id, "polygon", poly.id))
            for fb in layer.blocks:
                r = item_bounds_in(layer, "block", fb.id)
                if r is not None and _intersects(r):
                    found.append((layer.id, "block", fb.id))

        combined = list(self._selected_freeform_items) + found if additive else found
        self.set_selected_freeform_items(combined)
        return list(self._selected_freeform_items)

    def freeform_handle_positions_in(self) -> dict[str, Point]:
        """Return active manipulation handle positions in quilt inches."""
        return dict(self._freeform_handles_in)

    def cell_transform_handle_positions_in(self) -> dict[str, Point]:
        """Return active fixed-grid cell transform handle positions in quilt inches."""
        return dict(self._cell_transform_handles_in)

    @property
    def freeform_node_edit_mode(self) -> bool:
        return self._ff_node_edit_mode

    def set_freeform_node_edit_mode(
        self,
        enabled: bool,
        *,
        emit_signal: bool = True,
    ) -> None:
        can_edit = (
            bool(enabled)
            and len(self._selected_freeform_items) <= 1
            and self._selected_freeform is not None
            and self._selected_freeform[1] == "polygon"
        )
        if self._ff_node_edit_mode == can_edit:
            return
        self._ff_node_edit_mode = can_edit
        self._ff_drag_node_index = None
        self._rebuild_freeform_selection_overlay()
        if emit_signal:
            self.freeform_node_edit_toggled.emit(can_edit)

    def set_selected_freeform_item(
        self,
        layer_id: str | None,
        item_kind: str | None = None,
        item_id: str | None = None,
        *,
        emit_signal: bool = True,
    ) -> None:
        new_sel = (
            (layer_id, item_kind, item_id)
            if (layer_id and item_kind and item_id)
            else None
        )
        self.set_selected_freeform_items(
            [new_sel] if new_sel is not None else [],
            emit_signal=emit_signal,
        )

    def clear_freeform_selection(self, *, emit_signal: bool = True) -> None:
        self.set_selected_freeform_items([], emit_signal=emit_signal)

    def _get_selected_freeform_model(
        self,
    ) -> (
        tuple[
            FreeformLayer | GridLayer | FPPLayer,
            str,
            str,
            float,
            float,
            float,
            float,
            list[Point],
        ]
        | None
    ):
        if self._document is None or self._selected_freeform is None:
            return None
        layer_id, item_kind, item_id = self._selected_freeform
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return None
        if not layer.visible:
            return None
        if isinstance(layer, FPPLayer) and item_kind == "fpp_layer":
            if not layer.sections:
                return None
            all_pts: list[Point] = []
            for sec in layer.sections:
                all_pts.extend(sec.section_quad_in())
            if not all_pts:
                return None
            xs = [pt[0] for pt in all_pts]
            ys = [pt[1] for pt in all_pts]
            cx = (min(xs) + max(xs)) * 0.5
            cy = (min(ys) + max(ys)) * 0.5
            rot = layer.sections[0].rotation_deg
            return (layer, item_kind, item_id, cx, cy, 1.0, rot, all_pts)
        if isinstance(layer, GridLayer) and item_kind == "block":
            try:
                fb = layer.get_modular_block(item_id)
            except KeyError:
                return None
            return (
                layer,
                item_kind,
                item_id,
                fb.x_in,
                fb.y_in,
                fb.scale,
                fb.rotation_deg,
                fb.cell_polygon(),
            )
        if not isinstance(layer, FreeformLayer):
            return None
        try:
            if item_kind == "polygon":
                poly = layer.get_polygon(item_id)
                return (
                    layer,
                    item_kind,
                    item_id,
                    poly.x_in,
                    poly.y_in,
                    poly.scale,
                    poly.rotation_deg,
                    poly.world_points(),
                )
            fb = layer.get_block(item_id)
            return (
                layer,
                item_kind,
                item_id,
                fb.x_in,
                fb.y_in,
                fb.scale,
                fb.rotation_deg,
                fb.cell_polygon(),
            )
        except KeyError:
            return None

    def _rebuild_freeform_selection_overlay(self) -> None:
        for item in self._freeform_overlay_items:
            if hasattr(item, "scene") and item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._freeform_overlay_items.clear()
        self._freeform_handles_in.clear()

        if len(self._selected_freeform_items) > 1 and self._document is not None:
            layer_id = self._selected_freeform_items[0][0]
            try:
                layer_obj = self._document.get_layer(layer_id)
            except KeyError:
                return
            item_pen = QPen(QColor("#2563EB"), 1.5, Qt.PenStyle.DashLine)
            item_pen.setCosmetic(True)
            fill_brush = QBrush(QColor(37, 99, 235, 22))
            pairs: list[tuple[str, str]] = []
            for _lid, kind, iid in self._selected_freeform_items:
                r = item_bounds_in(layer_obj, kind, iid)
                if r is None:
                    continue
                pairs.append((kind, iid))
                rect_item = QGraphicsRectItem(
                    QRectF(
                        self.inches_to_scene(r.x, r.y),
                        self.inches_to_scene(r.x + r.width, r.y + r.height),
                    )
                )
                rect_item.setPen(item_pen)
                rect_item.setBrush(fill_brush)
                rect_item.setZValue(958.0)
                self._scene.addItem(rect_item)
                self._freeform_overlay_items.append(rect_item)
            group_b = selection_bounds_in(layer_obj, pairs)
            if group_b is not None:
                group_pen = QPen(QColor("#1D4ED8"), 2.0, Qt.PenStyle.SolidLine)
                group_pen.setCosmetic(True)
                g_item = QGraphicsRectItem(
                    QRectF(
                        self.inches_to_scene(group_b.x, group_b.y),
                        self.inches_to_scene(
                            group_b.x + group_b.width, group_b.y + group_b.height
                        ),
                    )
                )
                g_item.setPen(group_pen)
                g_item.setBrush(QBrush(QColor(37, 99, 235, 14)))
                g_item.setZValue(962.0)
                self._scene.addItem(g_item)
                self._freeform_overlay_items.append(g_item)

                # Subtle corner markers reinforce that the marquee box moves as a single unit
                corner_pen = QPen(QColor("#1D4ED8"), 1.4)
                corner_brush = QBrush(QColor("#FFFFFF"))
                for cx_c, cy_c in (
                    (group_b.x, group_b.y),
                    (group_b.x + group_b.width, group_b.y),
                    (group_b.x + group_b.width, group_b.y + group_b.height),
                    (group_b.x, group_b.y + group_b.height),
                ):
                    sp = self.inches_to_scene(cx_c, cy_c)
                    marker = QGraphicsRectItem(-3.5, -3.5, 7.0, 7.0)
                    marker.setFlag(
                        QGraphicsRectItem.GraphicsItemFlag.ItemIgnoresTransformations, True
                    )
                    marker.setPos(sp)
                    marker.setPen(corner_pen)
                    marker.setBrush(corner_brush)
                    marker.setZValue(964.0)
                    self._scene.addItem(marker)
                    self._freeform_overlay_items.append(marker)
            return

        info = self._get_selected_freeform_model()
        if info is None:
            return
        layer, kind, _item_id, _cx, _cy, _scale, _rot, world_pts = info
        if not world_pts:
            return

        if self._ff_node_edit_mode and kind == "polygon" and isinstance(layer, FreeformLayer):
            # Node-edit overlay: crisp polygon outline + draggable vertex handles
            outline_pen = QPen(QColor("#2563EB"), 1.8)
            outline_pen.setCosmetic(True)
            outline = QGraphicsPolygonItem(self._polygon_from_inches(world_pts))
            outline.setPen(outline_pen)
            outline.setBrush(Qt.BrushStyle.NoBrush)
            outline.setZValue(962.0)
            self._scene.addItem(outline)
            self._freeform_overlay_items.append(outline)

            if layer.locked:
                return

            node_pen = QPen(QColor("#1D4ED8"), 1.6)
            node_brush = QBrush(QColor("#FFFFFF"))
            active_brush = QBrush(QColor("#FBBF24"))
            for idx, pt in enumerate(world_pts):
                self._freeform_handles_in[f"node:{idx}"] = pt
                sp = self.inches_to_scene(*pt)
                r = 4.5 if idx == self._ff_drag_node_index else 3.8
                dot = QGraphicsEllipseItem(-r, -r, r * 2.0, r * 2.0)
                dot.setFlag(
                    QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations, True
                )
                dot.setPos(sp)
                dot.setPen(node_pen)
                dot.setBrush(active_brush if idx == self._ff_drag_node_index else node_brush)
                dot.setZValue(974.0)
                self._scene.addItem(dot)
                self._freeform_overlay_items.append(dot)
            return

        xs = [pt[0] for pt in world_pts]
        ys = [pt[1] for pt in world_pts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        mid_x = (min_x + max_x) / 2.0

        box_pen = QPen(QColor("#2563EB"), 1.6, Qt.PenStyle.DashLine)
        box_pen.setCosmetic(True)
        if kind == "block" and len(world_pts) == 4:
            box_item: QGraphicsPolygonItem | QGraphicsRectItem = QGraphicsPolygonItem(
                self._polygon_from_inches(world_pts)
            )
        else:
            box_rect = QRectF(
                self.inches_to_scene(min_x, min_y),
                self.inches_to_scene(max_x, max_y),
            )
            box_item = QGraphicsRectItem(box_rect)
        box_item.setPen(box_pen)
        box_item.setBrush(Qt.BrushStyle.NoBrush)
        box_item.setZValue(960.0)
        self._scene.addItem(box_item)
        self._freeform_overlay_items.append(box_item)

        if layer.locked:
            return

        zoom = max(0.15, self.current_zoom())
        stem_len_in = max(1.2, 24.0 / (SCENE_UNITS_PER_INCH * zoom))
        handle_pen = QPen(QColor("#2563EB"), 1.8)
        handle_brush = QBrush(QColor("#FFFFFF"))

        if kind == "block" and len(world_pts) == 4:
            tl, tr, br, bl = world_pts
            mid_top = ((tl[0] + tr[0]) * 0.5, (tl[1] + tr[1]) * 0.5)
            mid_right = ((tr[0] + br[0]) * 0.5, (tr[1] + br[1]) * 0.5)
            mid_bottom = ((br[0] + bl[0]) * 0.5, (br[1] + bl[1]) * 0.5)
            mid_left = ((bl[0] + tl[0]) * 0.5, (bl[1] + tl[1]) * 0.5)
            handles: dict[str, Point] = {
                "tl": tl,
                "tr": tr,
                "br": br,
                "bl": bl,
                "top": mid_top,
                "right": mid_right,
                "bottom": mid_bottom,
                "left": mid_left,
            }
            rad = math.radians(_rot)
            rot_pt = (
                mid_top[0] + math.sin(rad) * stem_len_in,
                mid_top[1] - math.cos(rad) * stem_len_in,
            )
            p_top = self.inches_to_scene(*mid_top)
            p_rot = self.inches_to_scene(*rot_pt)
        else:
            rot_pt = (mid_x, min_y - stem_len_in)
            p_top = self.inches_to_scene(mid_x, min_y)
            p_rot = self.inches_to_scene(*rot_pt)
            handles = {
                "tl": (min_x, min_y),
                "tr": (max_x, min_y),
                "br": (max_x, max_y),
                "bl": (min_x, max_y),
            }

        stem_pen = QPen(QColor("#2563EB"), 1.5)
        stem_pen.setCosmetic(True)
        stem = QGraphicsLineItem(p_top.x(), p_top.y(), p_rot.x(), p_rot.y())
        stem.setPen(stem_pen)
        stem.setZValue(962.0)
        self._scene.addItem(stem)
        self._freeform_overlay_items.append(stem)

        for name, pt in handles.items():
            self._freeform_handles_in[name] = pt
            sp = self.inches_to_scene(*pt)
            sz = 4.0 if name in ("top", "right", "bottom", "left") else 5.0
            h_item = QGraphicsRectItem(-sz, -sz, sz * 2.0, sz * 2.0)
            h_item.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
            h_item.setPos(sp)
            h_item.setPen(handle_pen)
            h_item.setBrush(handle_brush)
            h_item.setZValue(970.0)
            self._scene.addItem(h_item)
            self._freeform_overlay_items.append(h_item)

        self._freeform_handles_in["rotate"] = rot_pt
        rot_item = QGraphicsEllipseItem(-5.5, -5.5, 11.0, 11.0)
        rot_item.setFlag(
            QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations, True
        )
        rot_item.setPos(p_rot)
        rot_item.setPen(handle_pen)
        rot_item.setBrush(QBrush(QColor("#DBEAFE")))
        rot_item.setZValue(972.0)
        self._scene.addItem(rot_item)
        self._freeform_overlay_items.append(rot_item)

    def _hit_freeform_handle(self, x_in: float, y_in: float) -> str | None:
        if not self._freeform_handles_in:
            return None
        zoom = max(0.15, self.current_zoom())
        tol_in = max(0.6, 12.0 / (SCENE_UNITS_PER_INCH * zoom))
        best_name: str | None = None
        best_dist = tol_in
        for name, (hx, hy) in self._freeform_handles_in.items():
            d = math.hypot(x_in - hx, y_in - hy)
            if d <= best_dist:
                best_dist = d
                best_name = name
        return best_name

    def _freeform_item_at_scene_pos(
        self,
        scene_pos: QPointF,
    ) -> (
        FreeformPolygonGraphicsItem
        | FloatingBlockPatchGraphicsItem
        | FPPPieceGraphicsItem
        | None
    ):
        for item in self._scene.items(scene_pos):
            if isinstance(
                item,
                (
                    FreeformPolygonGraphicsItem,
                    FloatingBlockPatchGraphicsItem,
                    FPPPieceGraphicsItem,
                ),
            ):
                return item
        return None

    def clear_selection(self) -> None:
        self.set_selected_cells([])
        self.clear_freeform_selection()

    def _rect_cells_between(self, key_a: str, key_b: str) -> list[str]:
        try:
            c0, r0 = (int(v) for v in key_a.split(","))
            c1, r1 = (int(v) for v in key_b.split(","))
        except ValueError:
            return [key_a]
        min_c, max_c = min(c0, c1), max(c0, c1)
        min_r, max_r = min(r0, r1), max(r0, r1)
        return [
            f"{c},{r}"
            for r in range(min_r, max_r + 1)
            for c in range(min_c, max_c + 1)
        ]

    def _hit_cell_transform_handle(self, x_in: float, y_in: float) -> str | None:
        if not self._cell_transform_handles_in:
            return None
        zoom = max(0.15, self.current_zoom())
        tol_in = max(0.6, 12.0 / (SCENE_UNITS_PER_INCH * zoom))
        best_name: str | None = None
        best_dist = tol_in
        for name, (hx, hy) in self._cell_transform_handles_in.items():
            d = math.hypot(x_in - hx, y_in - hy)
            if d <= best_dist:
                best_dist = d
                best_name = name
        return best_name

    def _rebuild_selection_overlay(self) -> None:
        for item in self._selection_items:
            if hasattr(item, "scene") and item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._selection_items.clear()
        self._cell_transform_handles_in.clear()

        if self._active_geometry is None or not self._selected_cells:
            return

        sel_pen = QPen(QColor("#2563EB"), 2.2)
        sel_pen.setCosmetic(True)
        sel_brush = QBrush(QColor(37, 99, 235, 52))

        for cell_key in self._selected_cells:
            try:
                poly_in = self._active_geometry.cell_polygon(cell_key)
            except KeyError:
                continue
            item = QGraphicsPolygonItem(self._polygon_from_inches(poly_in))
            item.setPen(sel_pen)
            item.setBrush(sel_brush)
            item.setZValue(950.0)
            self._scene.addItem(item)
            self._selection_items.append(item)

        # Render 8-point Smart Transform + Rotate + Center Move handles for a single placed cell
        if (
            len(self._selected_cells) != 1
            or self._document is None
            or self._active_layer_id is None
        ):
            return
        try:
            active_layer = self._document.get_layer(self._active_layer_id)
        except KeyError:
            return
        if not isinstance(active_layer, GridLayer) or active_layer.locked:
            return
        cell_key = self._selected_cells[0]
        placement = active_layer.cells.get(cell_key)
        if placement is None or placement.block_key not in self._document.blocks:
            return
        try:
            unclipped = (
                self._active_geometry.unclipped_cell_polygon(cell_key)
                if hasattr(self._active_geometry, "unclipped_cell_polygon")
                else self._active_geometry.cell_polygon(cell_key)
            )
        except KeyError:
            return
        quad = cell_placement_polygon(unclipped, placement)
        if len(quad) != 4:
            return

        # Compute exact rotated corner quad when placement doesn't have custom transform yet
        if not placement.has_custom_transform():
            xs = [p[0] for p in unclipped]
            ys = [p[1] for p in unclipped]
            cx = (min(xs) + max(xs)) * 0.5
            cy = (min(ys) + max(ys)) * 0.5
            hw = max(0.5, (max(xs) - min(xs)) * 0.5)
            hh = max(0.5, (max(ys) - min(ys)) * 0.5)
            rad = math.radians(placement.effective_rotation_deg())
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            quad = [
                (cx + px * cos_a - py * sin_a, cy + px * sin_a + py * cos_a)
                for px, py in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
            ]

        xf_pen = QPen(QColor("#2563EB"), 1.6, Qt.PenStyle.DashLine)
        xf_pen.setCosmetic(True)
        xf_poly = QGraphicsPolygonItem(self._polygon_from_inches(quad))
        xf_poly.setPen(xf_pen)
        xf_poly.setBrush(Qt.BrushStyle.NoBrush)
        xf_poly.setZValue(960.0)
        self._scene.addItem(xf_poly)
        self._selection_items.append(xf_poly)

        tl, tr, br, bl = quad
        mid_top = ((tl[0] + tr[0]) * 0.5, (tl[1] + tr[1]) * 0.5)
        mid_right = ((tr[0] + br[0]) * 0.5, (tr[1] + br[1]) * 0.5)
        mid_bottom = ((br[0] + bl[0]) * 0.5, (br[1] + bl[1]) * 0.5)
        mid_left = ((bl[0] + tl[0]) * 0.5, (bl[1] + tl[1]) * 0.5)
        center = (sum(p[0] for p in quad) * 0.25, sum(p[1] for p in quad) * 0.25)

        zoom = max(0.15, self.current_zoom())
        stem_len_in = max(1.2, 24.0 / (SCENE_UNITS_PER_INCH * zoom))
        rad = math.radians(placement.effective_rotation_deg())
        rot_pt = (
            mid_top[0] + math.sin(rad) * stem_len_in,
            mid_top[1] - math.cos(rad) * stem_len_in,
        )

        stem_pen = QPen(QColor("#2563EB"), 1.5)
        stem_pen.setCosmetic(True)
        p_top = self.inches_to_scene(*mid_top)
        p_rot = self.inches_to_scene(*rot_pt)
        stem = QGraphicsLineItem(p_top.x(), p_top.y(), p_rot.x(), p_rot.y())
        stem.setPen(stem_pen)
        stem.setZValue(962.0)
        self._scene.addItem(stem)
        self._selection_items.append(stem)

        handle_pen = QPen(QColor("#2563EB"), 1.8)
        handle_brush = QBrush(QColor("#FFFFFF"))
        scale_handles = {
            "tl": tl,
            "tr": tr,
            "br": br,
            "bl": bl,
            "top": mid_top,
            "right": mid_right,
            "bottom": mid_bottom,
            "left": mid_left,
        }
        for name, pt in scale_handles.items():
            self._cell_transform_handles_in[name] = pt
            sp = self.inches_to_scene(*pt)
            sz = 4.0 if name in ("top", "right", "bottom", "left") else 5.0
            h_item = QGraphicsRectItem(-sz, -sz, sz * 2.0, sz * 2.0)
            h_item.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
            h_item.setPos(sp)
            h_item.setPen(handle_pen)
            h_item.setBrush(handle_brush)
            h_item.setZValue(970.0)
            self._scene.addItem(h_item)
            self._selection_items.append(h_item)

        self._cell_transform_handles_in["rotate"] = rot_pt
        rot_item = QGraphicsEllipseItem(-5.5, -5.5, 11.0, 11.0)
        rot_item.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        rot_item.setPos(p_rot)
        rot_item.setPen(handle_pen)
        rot_item.setBrush(QBrush(QColor("#DBEAFE")))
        rot_item.setZValue(972.0)
        self._scene.addItem(rot_item)
        self._selection_items.append(rot_item)

        self._cell_transform_handles_in["move"] = center
        move_item = QGraphicsEllipseItem(-4.5, -4.5, 9.0, 9.0)
        move_item.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        move_item.setPos(self.inches_to_scene(*center))
        move_item.setPen(handle_pen)
        move_item.setBrush(QBrush(QColor("#FFFFFF")))
        move_item.setZValue(971.0)
        self._scene.addItem(move_item)
        self._selection_items.append(move_item)

    def _update_transform_hud(
        self,
        text: str,
        pos_in: Point,
        *,
        warning: bool = False,
    ) -> None:
        if self._transform_hud_item is None or self._transform_hud_item.scene() is not self._scene:
            hud = QGraphicsSimpleTextItem()
            hud.setFlag(QGraphicsSimpleTextItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
            f = QFont()
            f.setPointSize(9)
            f.setBold(True)
            hud.setFont(f)
            hud.setZValue(990.0)
            self._scene.addItem(hud)
            self._transform_hud_item = hud
        self._transform_hud_item.setText(text)
        self._transform_hud_item.setBrush(
            QBrush(QColor("#B45309") if warning else QColor("#1D4ED8"))
        )
        sp = self.inches_to_scene(pos_in[0], pos_in[1])
        self._transform_hud_item.setPos(sp.x() + 12.0, sp.y() + 12.0)

    def _clear_transform_hud(self) -> None:
        if self._transform_hud_item is not None:
            if self._transform_hud_item.scene() is self._scene:
                self._scene.removeItem(self._transform_hud_item)
            self._transform_hud_item = None

    @staticmethod
    def _get_item_xy(layer: object, kind: str, item_id: str) -> Point | None:
        if kind == "block":
            if isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type):
                try:
                    fb = layer.get_modular_block(item_id)
                    return (fb.x_in, fb.y_in)
                except KeyError:
                    return None
            if isinstance(layer, FreeformLayer):
                try:
                    fb = layer.get_block(item_id)
                    return (fb.x_in, fb.y_in)
                except KeyError:
                    return None
        elif kind == "polygon" and isinstance(layer, FreeformLayer):
            try:
                poly = layer.get_polygon(item_id)
                return (poly.x_in, poly.y_in)
            except KeyError:
                return None
        return None

    def _clear_marquee_overlay(self) -> None:
        if self._marquee_rect_item is not None:
            if self._marquee_rect_item.scene() is self._scene:
                self._scene.removeItem(self._marquee_rect_item)
            self._marquee_rect_item = None

    def _update_marquee_overlay(self) -> None:
        x0, y0 = self._marquee_start_in
        x1, y1 = self._marquee_end_in
        p0 = self.inches_to_scene(min(x0, x1), min(y0, y1))
        p1 = self.inches_to_scene(max(x0, x1), max(y0, y1))
        rect = QRectF(p0, p1)
        if self._marquee_rect_item is None or self._marquee_rect_item.scene() is not self._scene:
            pen = QPen(QColor("#2563EB"), 1.4, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            item = QGraphicsRectItem(rect)
            item.setPen(pen)
            item.setBrush(QBrush(QColor(37, 99, 235, 32)))
            item.setZValue(980.0)
            self._scene.addItem(item)
            self._marquee_rect_item = item
        else:
            self._marquee_rect_item.setRect(rect)

    def _current_group_selection_bounds(self) -> tuple[str, RectBounds] | None:
        if len(self._selected_freeform_items) <= 1 or self._document is None:
            return None
        layer_id = self._selected_freeform_items[0][0]
        try:
            layer_obj = self._document.get_layer(layer_id)
        except KeyError:
            return None
        pairs = [(k, iid) for _lid, k, iid in self._selected_freeform_items]
        gb = selection_bounds_in(layer_obj, pairs)
        if gb is None:
            return None
        return (layer_id, gb)

    def _begin_group_drag(self, layer_id: str, x_in: float, y_in: float) -> bool:
        if self._document is None or len(self._selected_freeform_items) <= 1:
            return False
        try:
            layer_obj = self._document.get_layer(layer_id)
        except KeyError:
            return False
        if layer_obj.locked:
            return False
        origins: list[tuple[str, str, float, float]] = []
        pairs: list[tuple[str, str]] = []
        for _lid, k, iid in self._selected_freeform_items:
            pos = self._get_item_xy(layer_obj, k, iid)
            if pos is not None:
                origins.append((k, iid, pos[0], pos[1]))
                pairs.append((k, iid))
        if not origins:
            return False
        self._ff_drag_mode = "group_move"
        self._ff_drag_start_in = (x_in, y_in)
        self._ff_group_drag_origins = origins
        self._ff_group_drag_bounds = selection_bounds_in(layer_obj, pairs)
        return True
