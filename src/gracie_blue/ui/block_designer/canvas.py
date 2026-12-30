from __future__ import annotations

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QWidget,
)

from gracie_blue.geometry import (
    BlockDesignerState,
    Segment,
    SubUnitKind,
    SymmetryMode,
    apply_symmetry_to_curve,
    apply_symmetry_to_point,
    apply_symmetry_to_segment,
    polygon_grid_lines,
    polygon_interior_point,
    polygon_snap_points,
)
from gracie_blue.geometry.block_builder import _DesignerSnapshot
from gracie_blue.geometry.block_builder.precision import (
    auto_extend_block_segment,
    find_block_seam_near,
    move_block_vertex,
    stamp_subunit_span,
)
from gracie_blue.models import (
    BLOCK_GEOMETRY_ASPECT_RATIOS,
    Fabric,
    Point,
    block_boundary_polygon,
)
from gracie_blue.ui.block_designer.canvas_precision import BlockCanvasPrecisionMixin
from gracie_blue.ui.block_designer.tools import (
    BLOCK_CANVAS_SIZE,
    MAX_CANVAS_ZOOM,
    MIN_CANVAS_ZOOM,
    TOOL_HINTS,
    BlockEditorTool,
)
from gracie_blue.ui.icons import (
    slot_preview_color,
)
from gracie_blue.ui.textures import build_fabric_brush, load_swatch_pixmap
from gracie_blue.ui.theme import get_studio_palette


class BlockEditorCanvas(BlockCanvasPrecisionMixin, QGraphicsView):
    """Interactive unit-square editor with zoom/pan, straight seams, curves & drag-paint."""

    state_changed = Signal()
    status_hint_changed = Signal(str)
    stamp_rotation_changed = Signal(int)
    zoom_changed = Signal(float)
    slot_sampled = Signal(int)
    hud_updated = Signal(object, str, object, str)  # (pt_norm, snap_kind, anchor_norm, num_hint)

    def __init__(
        self,
        state: BlockDesignerState,
        *,
        slot_fabrics: dict[int, Fabric] | None = None,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._state = state
        self._slot_fabrics: dict[int, Fabric] = slot_fabrics if slot_fabrics is not None else {}
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self.tool: BlockEditorTool = BlockEditorTool.DRAW_SEAM
        self.half_step_snap: bool = False
        self.freehand_mode: bool = False
        self.active_color_slot: int = 1
        self.active_subunit: SubUnitKind = SubUnitKind.HST
        self.stamp_rotation_deg: int = 0
        self.reference_image_path: str | None = None
        self.reference_opacity: float = 0.55
        self.reference_hidden: bool = False

        # Zoom & Pan state
        self._zoom_factor: float = 1.0
        self._space_pressed: bool = False
        self._is_panning: bool = False
        self._pan_start_pos: QPoint | None = None

        # Straight seam drag state
        self._drag_start_norm: Point | None = None

        # 2-step Bezier curve drawing state
        self._curve_phase: str | None = None  # "drag_endpoints" | "bend_control"
        self._curve_start: Point | None = None
        self._curve_end: Point | None = None
        self._curve_ctrl: Point | None = None

        # Click-and-drag slot paint state (single Undo step per stroke)
        self._is_painting_slots: bool = False
        self._paint_pre_snapshot: _DesignerSnapshot | None = None
        self._paint_stroke_changed: bool = False

        # Live overlay items
        self._preview_items: list[object] = []
        self._snap_marker: QGraphicsEllipseItem | None = None
        self._last_hover_norm: Point | None = None
        self._dark_mode = bool(dark_mode)
        self._init_precision_state()

        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(460, 460)
        self.set_dark_mode(dark_mode)
        self._scene.setSceneRect(
            QRectF(-28.0, -28.0, BLOCK_CANVAS_SIZE + 56.0, BLOCK_CANVAS_SIZE + 56.0)
        )
        self.rebuild_scene()

    @property
    def zoom_factor(self) -> float:
        return self._zoom_factor

    @property
    def zoom_percent(self) -> int:
        return round(self._zoom_factor * 100.0)

    def set_dark_mode(self, dark_mode: bool) -> None:
        p = get_studio_palette("dark" if dark_mode else "light")
        self.setBackgroundBrush(QBrush(QColor(p.canvas_surround)))

    def set_zoom(self, factor: float) -> None:
        clamped = max(MIN_CANVAS_ZOOM, min(MAX_CANVAS_ZOOM, float(factor)))
        if abs(clamped - self._zoom_factor) < 1e-4:
            return
        ratio = clamped / self._zoom_factor
        self._zoom_factor = clamped
        self.scale(ratio, ratio)
        self.zoom_changed.emit(self._zoom_factor)

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom_factor * 1.2)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom_factor / 1.2)

    def fit_view(self) -> None:
        self.resetTransform()
        self._zoom_factor = 1.0
        self.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom_factor = max(
            MIN_CANVAS_ZOOM, min(MAX_CANVAS_ZOOM, self.transform().m11())
        )
        self.zoom_changed.emit(self._zoom_factor)

    @property
    def canvas_width(self) -> float:
        fam = self._state.geometry_family
        if fam in BLOCK_GEOMETRY_ASPECT_RATIOS:
            r = BLOCK_GEOMETRY_ASPECT_RATIOS[fam]
            return BLOCK_CANVAS_SIZE if r >= 1.0 else BLOCK_CANVAS_SIZE * r
        cols = max(1, self._state.grid_cols)
        rows = max(1, self._state.grid_rows)
        return BLOCK_CANVAS_SIZE if cols >= rows else BLOCK_CANVAS_SIZE * (cols / float(rows))

    @property
    def canvas_height(self) -> float:
        fam = self._state.geometry_family
        if fam in BLOCK_GEOMETRY_ASPECT_RATIOS:
            r = BLOCK_GEOMETRY_ASPECT_RATIOS[fam]
            return BLOCK_CANVAS_SIZE if r <= 1.0 else BLOCK_CANVAS_SIZE / r
        cols = max(1, self._state.grid_cols)
        rows = max(1, self._state.grid_rows)
        return BLOCK_CANVAS_SIZE if rows >= cols else BLOCK_CANVAS_SIZE * (rows / float(cols))

    def _norm_to_scene(self, pt: Point) -> QPointF:
        return QPointF(pt[0] * self.canvas_width, pt[1] * self.canvas_height)

    def _scene_to_norm(self, pos: QPointF) -> Point:
        cw = max(1.0, self.canvas_width)
        ch = max(1.0, self.canvas_height)
        return (
            max(0.0, min(1.0, pos.x() / cw)),
            max(0.0, min(1.0, pos.y() / ch)),
        )

    def snap_point(self, pt: Point) -> Point:
        return self.resolve_snap(pt).point

    def cancel_active_interaction(self) -> None:
        """Cancel any in-progress seam drag, curve bend, offset, or vertex drag cleanly."""
        self._drag_start_norm = None
        self._curve_phase = None
        self._curve_start = None
        self._curve_end = None
        self._curve_ctrl = None
        self._dragging_vertex = False
        self._vertex_pre_snapshot = None
        self._offset_base_seg = None
        self._cons_start = None
        self._stamp_start_cell = None
        self._stamp_end_cell = None
        self._numeric.reset()
        self._clear_preview_items()
        self.status_hint_changed.emit(TOOL_HINTS[self.tool])

    @property
    def has_reference_image(self) -> bool:
        return bool(self.reference_image_path)

    def set_reference_image(self, image_path: str | None, *, opacity: float | None = None) -> None:
        self.reference_image_path = image_path
        self.reference_hidden = False
        if opacity is not None:
            self.reference_opacity = max(0.0, min(1.0, opacity))
        self.rebuild_scene()

    def set_reference_hidden(self, hidden: bool) -> None:
        self.reference_hidden = bool(hidden)
        self.rebuild_scene()

    def set_reference_opacity(self, opacity: float) -> None:
        self.reference_opacity = max(0.0, min(1.0, opacity))
        self.rebuild_scene()

    def _clear_preview_items(self) -> None:
        for item in self._preview_items:
            if hasattr(item, "scene") and item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._preview_items.clear()

    def _add_preview_segments(
        self,
        segments: list[Segment],
        *,
        color_hex: str = "#2563EB",
        width: float = 2.4,
        dashed: bool = False,
    ) -> None:
        style = Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        pen = QPen(QColor(color_hex), width, style)
        for a, b in segments:
            line = QGraphicsLineItem(QLineF(self._norm_to_scene(a), self._norm_to_scene(b)))
            line.setPen(pen)
            line.setZValue(22.0)
            self._scene.addItem(line)
            self._preview_items.append(line)

    def rebuild_scene(self) -> None:
        self._scene.clear()
        self._preview_items.clear()
        self._snap_marker = None

        cw = self.canvas_width
        ch = self.canvas_height
        self._scene.setSceneRect(QRectF(-28.0, -28.0, cw + 56.0, ch + 56.0))

        # True-aspect block backing (exact polygon silhouette for hex/triangle/diamond)
        fam = self._state.geometry_family
        if fam in BLOCK_GEOMETRY_ASPECT_RATIOS:
            bpoly = QPolygonF([self._norm_to_scene(pt) for pt in block_boundary_polygon(fam)])
            backing: QGraphicsPolygonItem | QGraphicsRectItem = QGraphicsPolygonItem(bpoly)
        else:
            backing = QGraphicsRectItem(QRectF(0.0, 0.0, cw, ch))
        backing.setBrush(QBrush(QColor("#FFFFFF")))
        backing.setPen(QPen(QColor("#1F2937"), 1.6))
        backing.setZValue(-10.0)
        self._scene.addItem(backing)

        # Optional translucent reference image underlay
        ref_pixmap = (
            None if self.reference_hidden else load_swatch_pixmap(self.reference_image_path)
        )
        has_ref = ref_pixmap is not None and ref_pixmap.width() > 0 and ref_pixmap.height() > 0
        if has_ref and ref_pixmap is not None:
            from PySide6.QtGui import QTransform

            scale = min(
                cw / float(ref_pixmap.width()),
                ch / float(ref_pixmap.height()),
            )
            dw = ref_pixmap.width() * scale
            dh = ref_pixmap.height() * scale
            ox = (cw - dw) / 2.0
            oy = (ch - dh) / 2.0
            ref_item = QGraphicsPixmapItem(ref_pixmap)
            ref_item.setTransform(QTransform().translate(ox, oy).scale(scale, scale))
            ref_item.setOpacity(self.reference_opacity)
            ref_item.setZValue(-5.0)
            self._scene.addItem(ref_item)

        # Extracted planar patches
        seam_pen = QPen(QColor("#1F2937"), 1.6)
        seam_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        patch_alpha = 145 if has_ref else 255
        for patch in self._state.patches:
            poly = QPolygonF([self._norm_to_scene(pt) for pt in patch.points])
            item = QGraphicsPolygonItem(poly)
            slot_fab = self._slot_fabrics.get(patch.color_slot)
            if slot_fab is not None and slot_fab.image_path:
                item.setBrush(
                    build_fabric_brush(
                        slot_fab,
                        units_per_inch=max(cw, ch) / 12.0,
                    )
                )
                if has_ref:
                    item.setOpacity(patch_alpha / 255.0)
            else:
                fill_color = (
                    QColor(slot_fab.color_hex)
                    if slot_fab is not None
                    else slot_preview_color(patch.color_slot)
                )
                if not fill_color.isValid():
                    fill_color = slot_preview_color(patch.color_slot)
                fill_color.setAlpha(patch_alpha)
                item.setBrush(QBrush(fill_color))
            item.setPen(seam_pen)
            item.setZValue(1.0)
            self._scene.addItem(item)

        # User seam segments (including dangling lines)
        seg_pen = QPen(QColor("#1D4ED8"), 1.3, Qt.PenStyle.DashLine)
        for a, b in self._state.segments:
            pa, pb = self._norm_to_scene(a), self._norm_to_scene(b)
            line_item = QGraphicsLineItem(QLineF(pa, pb))
            line_item.setPen(seg_pen)
            line_item.setZValue(2.0)
            self._scene.addItem(line_item)

        # Subtle symmetry axis guides so mirroring/rotation is immediately visible
        self._render_symmetry_guides()

        # Snap grid lines & dots (or advanced grid overlays: Inch / Oct / Polar / Iso)
        self._paint_precision_scene_layers()
        grid_pen = QPen(QColor(31, 41, 55, 65), 1.0, Qt.PenStyle.DotLine)
        if self.grid_spec.mode == "rectangular" and fam in BLOCK_GEOMETRY_ASPECT_RATIOS:
            for ga, gb in polygon_grid_lines(fam, self._state.grid_cols):
                pa, pb = self._norm_to_scene(ga), self._norm_to_scene(gb)
                self._scene.addLine(pa.x(), pa.y(), pb.x(), pb.y(), grid_pen).setZValue(5.0)
            if not self.freehand_mode:
                primary_pts = polygon_snap_points(fam, self._state.grid_cols, half_step=False)
                primary_keys = {(round(p[0] * 1e4), round(p[1] * 1e4)) for p in primary_pts}
                all_pts = polygon_snap_points(
                    fam, self._state.grid_cols, half_step=self.half_step_snap
                )
                dot_brush = QBrush(QColor(37, 99, 235, 130))
                dot_pen = QPen(Qt.PenStyle.NoPen)
                for pt in all_pts:
                    sp = self._norm_to_scene(pt)
                    is_primary = (round(pt[0] * 1e4), round(pt[1] * 1e4)) in primary_keys
                    radius = 2.5 if is_primary else 1.7
                    dot = QGraphicsEllipseItem(
                        sp.x() - radius, sp.y() - radius, radius * 2, radius * 2
                    )
                    dot.setBrush(dot_brush)
                    dot.setPen(dot_pen)
                    dot.setZValue(6.0)
                    self._scene.addItem(dot)
        elif self.grid_spec.mode == "rectangular":
            for c in range(1, self._state.grid_cols):
                x = (c / self._state.grid_cols) * cw
                self._scene.addLine(x, 0.0, x, ch, grid_pen).setZValue(5.0)
            for r in range(1, self._state.grid_rows):
                y = (r / self._state.grid_rows) * ch
                self._scene.addLine(0.0, y, cw, y, grid_pen).setZValue(5.0)

            # Snap dots (hidden in Freehand mode)
            if not self.freehand_mode:
                mult = 2 if self.half_step_snap else 1
                sx = self._state.grid_cols * mult
                sy = self._state.grid_rows * mult
                dot_brush = QBrush(QColor(37, 99, 235, 130))
                dot_pen = QPen(Qt.PenStyle.NoPen)
                for r in range(sy + 1):
                    for c in range(sx + 1):
                        px = (c / sx) * cw
                        py = (r / sy) * ch
                        radius = 2.5 if (c % mult == 0 and r % mult == 0) else 1.7
                        dot = QGraphicsEllipseItem(
                            px - radius, py - radius, radius * 2, radius * 2
                        )
                        dot.setBrush(dot_brush)
                        dot.setPen(dot_pen)
                        dot.setZValue(6.0)
                        self._scene.addItem(dot)

        # Active snap highlight circle
        self._snap_marker = QGraphicsEllipseItem(-5.5, -5.5, 11.0, 11.0)
        self._snap_marker.setPen(QPen(QColor("#2563EB"), 2.0))
        self._snap_marker.setBrush(QBrush(QColor(37, 99, 235, 60)))
        self._snap_marker.setZValue(25.0)
        self._snap_marker.setVisible(False)
        self._scene.addItem(self._snap_marker)

    def _render_symmetry_guides(self) -> None:
        sym = self._state.symmetry
        if sym == SymmetryMode.NONE:
            return
        pen = QPen(QColor(139, 92, 246, 135), 1.3, Qt.PenStyle.DashDotLine)
        cw = self.canvas_width
        ch = self.canvas_height
        mid_x = cw * 0.5
        mid_y = ch * 0.5
        if sym in (SymmetryMode.MIRROR_H, SymmetryMode.MIRROR_4, SymmetryMode.OCTAGONAL_8):
            self._scene.addLine(mid_x, 0.0, mid_x, ch, pen).setZValue(4.0)
        if sym in (SymmetryMode.MIRROR_V, SymmetryMode.MIRROR_4, SymmetryMode.OCTAGONAL_8):
            self._scene.addLine(0.0, mid_y, cw, mid_y, pen).setZValue(4.0)
        if sym == SymmetryMode.OCTAGONAL_8:
            self._scene.addLine(0.0, 0.0, cw, ch, pen).setZValue(4.0)
            self._scene.addLine(cw, 0.0, 0.0, ch, pen).setZValue(4.0)
        if sym == SymmetryMode.ROTATE_4:
            self._scene.addLine(mid_x, 0.0, mid_x, ch, pen).setZValue(4.0)
            self._scene.addLine(0.0, mid_y, cw, mid_y, pen).setZValue(4.0)
            center = QGraphicsEllipseItem(mid_x - 4.0, mid_y - 4.0, 8.0, 8.0)
            center.setPen(pen)
            center.setBrush(QBrush(QColor(139, 92, 246, 90)))
            center.setZValue(4.5)
            self._scene.addItem(center)
        elif sym in (
            SymmetryMode.ROTATE_3,
            SymmetryMode.TRI_6,
            SymmetryMode.ROTATE_6,
            SymmetryMode.HEX_12,
        ):
            fam = self._state.geometry_family
            c_norm = (0.5, 2.0 / 3.0) if fam == "triangle" else (0.5, 0.5)
            cp = self._norm_to_scene(c_norm)
            for v in block_boundary_polygon(fam):
                vp = self._norm_to_scene(v)
                self._scene.addLine(cp.x(), cp.y(), vp.x(), vp.y(), pen).setZValue(4.0)
            center = QGraphicsEllipseItem(cp.x() - 4.0, cp.y() - 4.0, 8.0, 8.0)
            center.setPen(pen)
            center.setBrush(QBrush(QColor(139, 92, 246, 90)))
            center.setZValue(4.5)
            self._scene.addItem(center)

    def _update_hover_preview(
        self,
        norm_pt: Point,
        *,
        shift_held: bool = False,
        alt_held: bool = False,
    ) -> None:
        self._last_hover_norm = norm_pt
        anchor = (
            self._drag_start_norm
            if self.tool == BlockEditorTool.DRAW_SEAM
            else (
                self._curve_start
                if (
                    self.tool == BlockEditorTool.DRAW_CURVE
                    and self._curve_phase == "drag_endpoints"
                )
                else (self._cons_start if self.tool == BlockEditorTool.CONSTRUCTION else None)
            )
        )
        snap = self.resolve_snap(
            norm_pt, anchor_pt=anchor, shift_held=shift_held, alt_held=alt_held
        )
        snapped = snap.point
        self._clear_preview_items()
        self.hud_updated.emit(snapped, snap.kind, anchor, self._numeric.format_hud())

        if self._snap_marker is not None:
            self._snap_marker.setVisible(False)

        if self.tool in (
            BlockEditorTool.EDIT_VERTICES,
            BlockEditorTool.OFFSET_SEAM,
            BlockEditorTool.CONSTRUCTION,
        ):
            self._paint_precision_tool_preview(norm_pt, snap)
            return

        # 1. Straight seam drag preview (with auto-extend & symmetry ghosts!)
        if self.tool == BlockEditorTool.DRAW_SEAM and self._drag_start_norm is not None:
            p1, p2 = self._drag_start_norm, snapped
            if self.auto_extend:
                ext = auto_extend_block_segment(self._state, p1, p2)
                if ext is not None:
                    p1, p2 = ext
            sym_segs = apply_symmetry_to_segment(
                p1,
                p2,
                self._state.symmetry,
                geometry_family=self._state.geometry_family,
            )
            self._add_preview_segments(sym_segs, color_hex="#2563EB", width=2.4)
            self._paint_precision_tool_preview(norm_pt, snap)
            return

        if self.tool == BlockEditorTool.DRAW_SEAM:
            self._paint_precision_tool_preview(norm_pt, snap)
            return

        # 2. Curve drawing preview (Phase 1: chord, Phase 2: live bent Bezier + handle!)
        if self.tool == BlockEditorTool.DRAW_CURVE:
            if self._curve_phase == "drag_endpoints" and self._curve_start is not None:
                sym_segs = apply_symmetry_to_segment(
                    self._curve_start,
                    snapped,
                    self._state.symmetry,
                    geometry_family=self._state.geometry_family,
                )
                self._add_preview_segments(sym_segs, color_hex="#7C3AED", width=2.2, dashed=True)
                return
            if (
                self._curve_phase == "bend_control"
                and self._curve_start is not None
                and self._curve_end is not None
            ):
                ctrl = norm_pt
                self._curve_ctrl = ctrl
                arm_pen = QPen(QColor(124, 58, 237, 120), 1.2, Qt.PenStyle.DotLine)
                for anchor in (self._curve_start, self._curve_end):
                    arm = QGraphicsLineItem(
                        QLineF(self._norm_to_scene(anchor), self._norm_to_scene(ctrl))
                    )
                    arm.setPen(arm_pen)
                    arm.setZValue(21.0)
                    self._scene.addItem(arm)
                    self._preview_items.append(arm)
                handle_pos = self._norm_to_scene(ctrl)
                handle = QGraphicsEllipseItem(
                    handle_pos.x() - 5.0, handle_pos.y() - 5.0, 10.0, 10.0
                )
                handle.setPen(QPen(QColor("#5B21B6"), 2.0))
                handle.setBrush(QBrush(QColor("#DDD6FE")))
                handle.setZValue(26.0)
                self._scene.addItem(handle)
                self._preview_items.append(handle)

                sym_curve = apply_symmetry_to_curve(
                    self._curve_start,
                    ctrl,
                    self._curve_end,
                    self._state.symmetry,
                    steps=12,
                    geometry_family=self._state.geometry_family,
                )
                self._add_preview_segments(sym_curve, color_hex="#7C3AED", width=2.6)
                return

        # 3. Live Stamp Unit ghost preview (supports 1x1 hover AND span drag!)
        if self.tool == BlockEditorTool.STAMP_UNIT:
            cols, rows = self._state.grid_cols, self._state.grid_rows
            col = min(cols - 1, max(0, int(norm_pt[0] * cols)))
            row = min(rows - 1, max(0, int(norm_pt[1] * rows)))
            if self._stamp_start_cell is not None:
                c0, r0 = self._stamp_start_cell
                self._stamp_end_cell = (col, row)
                from gracie_blue.geometry.block_builder.primitives import subunit_segments

                base_segs = subunit_segments(
                    c0, r0, cols, rows, self.active_subunit,
                    rotation_deg=self.stamp_rotation_deg, col_end=col, row_end=row,
                )
                ghost_segs: list[Segment] = []
                for sa, sb in base_segs:
                    ghost_segs.extend(
                        apply_symmetry_to_segment(
                            sa, sb, self._state.symmetry,
                            geometry_family=self._state.geometry_family,
                        )
                    )
            else:
                ghost_segs = self._state.preview_subunit_segments(
                    col, row, self.active_subunit, rotation_deg=self.stamp_rotation_deg
                )
            self._add_preview_segments(ghost_segs, color_hex="#0D9488", width=2.4)
            return

        # 4. Erase Seam hover preview — highlight exact seam or ENTIRE curve in red!
        if self.tool == BlockEditorTool.ERASE_SEAM:
            targets = self._state.segments_to_erase_near(norm_pt)
            if targets:
                self._add_preview_segments(targets, color_hex="#DC2626", width=3.2)
            return

        # 5. Paint Slot / Eyedropper hover preview — outline on patch(es) under cursor
        if self.tool in (BlockEditorTool.PAINT_SLOT, BlockEditorTool.EYEDROPPER):
            idx = self._state.patch_index_at(norm_pt)
            if idx is not None:
                patch = next((p for p in self._state.patches if p.patch_index == idx), None)
                if patch is not None:
                    indices = {idx}
                    if (
                        self.tool == BlockEditorTool.PAINT_SLOT
                        and self._state.symmetry != SymmetryMode.NONE
                    ):
                        sample = polygon_interior_point(patch.points)
                        for sym_pt in apply_symmetry_to_point(
                            sample,
                            self._state.symmetry,
                            geometry_family=self._state.geometry_family,
                        ):
                            s_idx = self._state.patch_index_at(sym_pt)
                            if s_idx is not None:
                                indices.add(s_idx)
                    hi_pen = QPen(QColor("#2563EB"), 2.4)
                    sample_slot = (
                        patch.color_slot
                        if self.tool == BlockEditorTool.EYEDROPPER
                        else self.active_color_slot
                    )
                    active_fab = self._slot_fabrics.get(sample_slot)
                    hi_col = (
                        QColor(active_fab.color_hex)
                        if active_fab is not None
                        else slot_preview_color(sample_slot)
                    )
                    hi_col.setAlpha(75)
                    for p in self._state.patches:
                        if p.patch_index in indices:
                            poly = QPolygonF([self._norm_to_scene(pt) for pt in p.points])
                            hi = QGraphicsPolygonItem(poly)
                            hi.setPen(hi_pen)
                            hi.setBrush(QBrush(hi_col))
                            hi.setZValue(21.0)
                            self._scene.addItem(hi)
                            self._preview_items.append(hi)

    def draw_curve_norm(self, p0: Point, ctrl: Point, p1: Point) -> bool:
        """Programmatic helper for adding a curve seam in normalized [0, 1] coordinates."""
        if self._state.add_curve_seam(p0, ctrl, p1):
            self.rebuild_scene()
            self.state_changed.emit()
            return True
        return False

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta != 0:
            factor = 1.15 if delta > 0 else (1.0 / 1.15)
            self.set_zoom(self._zoom_factor * factor)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        # Numeric entry while dragging Draw Seam or Offset Seam
        if self._drag_start_norm is not None or self._offset_base_seg is not None:
            status = self._numeric.handle_key(event.key(), event.text())
            if status == "updated":
                if self._last_hover_norm is not None:
                    self._update_hover_preview(self._last_hover_norm)
                event.accept()
                return
            if status == "commit":
                if self._offset_base_seg is not None:
                    self._commit_offset_preview()
                elif self._drag_start_norm is not None and self._last_hover_norm is not None:
                    end_pt = self.resolve_snap(
                        self._last_hover_norm, anchor_pt=self._drag_start_norm
                    ).point
                    p1, p2 = self._drag_start_norm, end_pt
                    if self.auto_extend:
                        ext = auto_extend_block_segment(self._state, p1, p2)
                        if ext is not None:
                            p1, p2 = ext
                    self._drag_start_norm = None
                    self._numeric.reset()
                    self._clear_preview_items()
                    if self._state.add_seam(p1, p2):
                        self.rebuild_scene()
                        self.state_changed.emit()
                event.accept()
                return
            if status == "cancel":
                self.cancel_active_interaction()
                event.accept()
                return
        # Arrow-key nudging for selected vertex in EDIT_VERTICES
        if self.tool == BlockEditorTool.EDIT_VERTICES and self._selected_vertex is not None:
            step = 0.25 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 0.0625
            delta_map = {
                Qt.Key.Key_Left: (-step, 0.0),
                Qt.Key.Key_Right: (step, 0.0),
                Qt.Key.Key_Up: (0.0, -step),
                Qt.Key.Key_Down: (0.0, step),
            }
            if event.key() in delta_map:
                dx_in, dy_in = delta_map[event.key()]
                self._nudge_selected_vertex(dx_in, dy_in)
                event.accept()
                return
        if event.key() == Qt.Key.Key_Escape and (
            self._curve_phase is not None
            or self._drag_start_norm is not None
            or self._offset_base_seg is not None
            or self._cons_start is not None
            or self._stamp_start_cell is not None
        ):
            self.cancel_active_interaction()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = False
            if not self._is_panning:
                self.viewport().unsetCursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Middle-button or Space+Left pan
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_pressed
        ):
            self._is_panning = True
            self._pan_start_pos = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        scene_pos = self.mapToScene(event.position().toPoint())
        norm_pt = self._scene_to_norm(scene_pos)
        shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        alt_held = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)

        # Edit Vertices (select & drag shared vertices)
        if (
            self.tool == BlockEditorTool.EDIT_VERTICES
            and event.button() == Qt.MouseButton.LeftButton
        ):
            v = self._find_vertex_for_edit(norm_pt)
            self._selected_vertex = v
            if v is not None:
                self._dragging_vertex = True
                self._vertex_pre_snapshot = self._state._capture_snapshot()
            self._update_hover_preview(norm_pt, shift_held=shift_held, alt_held=alt_held)
            event.accept()
            return

        # Offset Seam (click seam to start drag or enter numeric distance)
        if self.tool == BlockEditorTool.OFFSET_SEAM and event.button() == Qt.MouseButton.LeftButton:
            if self._offset_base_seg is not None:
                self._commit_offset_preview()
            else:
                self._offset_base_seg = find_block_seam_near(self._state, norm_pt)
                self._numeric.reset()
            self._update_hover_preview(norm_pt, shift_held=shift_held, alt_held=alt_held)
            event.accept()
            return

        # Construction Line / Compass Circle
        if self.tool == BlockEditorTool.CONSTRUCTION:
            if event.button() == Qt.MouseButton.RightButton:
                self.cancel_active_interaction()
                event.accept()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                self._cons_start = self.resolve_snap(
                    norm_pt, shift_held=shift_held, alt_held=alt_held
                ).point
                self._cons_is_circle = shift_held
                self._update_hover_preview(norm_pt, shift_held=shift_held, alt_held=alt_held)
                event.accept()
                return

        # Draw Straight Seam
        if self.tool == BlockEditorTool.DRAW_SEAM and event.button() == Qt.MouseButton.LeftButton:
            self._numeric.reset()
            self._drag_start_norm = self.resolve_snap(
                norm_pt, shift_held=shift_held, alt_held=alt_held
            ).point
            self._update_hover_preview(norm_pt, shift_held=shift_held, alt_held=alt_held)
            event.accept()
            return

        # Draw Curve (2-step intuitive bend)
        if self.tool == BlockEditorTool.DRAW_CURVE:
            if event.button() == Qt.MouseButton.RightButton:
                self.cancel_active_interaction()
                event.accept()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                if (
                    self._curve_phase == "bend_control"
                    and self._curve_start is not None
                    and self._curve_end is not None
                ):
                    p0, p1, ctrl = self._curve_start, self._curve_end, norm_pt
                    self._curve_phase = None
                    self._curve_start = None
                    self._curve_end = None
                    self._curve_ctrl = None
                    self._clear_preview_items()
                    if self._state.add_curve_seam(p0, ctrl, p1):
                        self.rebuild_scene()
                        self.state_changed.emit()
                    self.status_hint_changed.emit(TOOL_HINTS[BlockEditorTool.DRAW_CURVE])
                else:
                    self._curve_phase = "drag_endpoints"
                    self._curve_start = self.snap_point(norm_pt)
                    self._curve_end = None
                    self._curve_ctrl = None
                    self._update_hover_preview(norm_pt)
                event.accept()
                return

        # Erase Seam / Whole Curve
        if self.tool == BlockEditorTool.ERASE_SEAM and event.button() == Qt.MouseButton.LeftButton:
            if self._state.erase_seam_near(norm_pt):
                self.rebuild_scene()
                self.state_changed.emit()
                self._update_hover_preview(norm_pt)
            event.accept()
            return

        # Stamp Sub-Unit (straight & curved!)
        if self.tool == BlockEditorTool.STAMP_UNIT:
            if event.button() == Qt.MouseButton.RightButton:
                self.stamp_rotation_deg = (self.stamp_rotation_deg + 90) % 360
                self.stamp_rotation_changed.emit(self.stamp_rotation_deg)
                self._update_hover_preview(norm_pt)
                event.accept()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                cols, rows = self._state.grid_cols, self._state.grid_rows
                col = min(cols - 1, max(0, int(norm_pt[0] * cols)))
                row = min(rows - 1, max(0, int(norm_pt[1] * rows)))
                self._stamp_start_cell = (col, row)
                self._stamp_end_cell = (col, row)
                self._update_hover_preview(norm_pt)
                event.accept()
                return

        # Eyedropper (or Alt+Click while Painting) samples the clicked patch's slot
        alt_sample = (
            self.tool == BlockEditorTool.PAINT_SLOT
            and bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        )
        if (
            self.tool == BlockEditorTool.EYEDROPPER or alt_sample
        ) and event.button() == Qt.MouseButton.LeftButton:
            patch_idx = self._state.patch_index_at(norm_pt)
            if patch_idx is not None:
                patch = next((p for p in self._state.patches if p.patch_index == patch_idx), None)
                if patch is not None:
                    self.slot_sampled.emit(patch.color_slot)
            event.accept()
            return

        # Paint Color Slot (supports click-and-drag across patches in 1 Undo step!)
        if self.tool == BlockEditorTool.PAINT_SLOT and event.button() == Qt.MouseButton.LeftButton:
            self._is_painting_slots = True
            self._paint_pre_snapshot = self._state._capture_snapshot()
            self._paint_stroke_changed = False
            patch_idx = self._state.patch_index_at(norm_pt)
            if patch_idx is not None and self._state.paint_patch_slot(
                patch_idx,
                self.active_color_slot,
                record_undo=False,
            ):
                self._paint_stroke_changed = True
                self.rebuild_scene()
                self.state_changed.emit()
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_panning and self._pan_start_pos is not None:
            cur = event.position().toPoint()
            delta = cur - self._pan_start_pos
            self._pan_start_pos = cur
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return

        scene_pos = self.mapToScene(event.position().toPoint())
        norm_pt = self._scene_to_norm(scene_pos)
        shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        alt_held = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)

        if self._dragging_vertex and self._selected_vertex is not None:
            snapped = self.resolve_snap(
                norm_pt, shift_held=shift_held, alt_held=alt_held
            ).point
            moved = move_block_vertex(
                self._state, self._selected_vertex, snapped, record_undo=False
            )
            if moved is not None:
                self._selected_vertex = moved
                self.rebuild_scene()
                self.state_changed.emit()
            self._update_hover_preview(norm_pt, shift_held=shift_held, alt_held=alt_held)
            event.accept()
            return

        if self._is_painting_slots and self.tool == BlockEditorTool.PAINT_SLOT:
            patch_idx = self._state.patch_index_at(norm_pt)
            if patch_idx is not None and self._state.paint_patch_slot(
                patch_idx,
                self.active_color_slot,
                record_undo=False,
            ):
                self._paint_stroke_changed = True
                self.rebuild_scene()
                self.state_changed.emit()
            event.accept()
            return

        self._update_hover_preview(norm_pt, shift_held=shift_held, alt_held=alt_held)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._is_panning and event.button() in (
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.LeftButton,
        ):
            self._is_panning = False
            self._pan_start_pos = None
            if self._space_pressed:
                self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.viewport().unsetCursor()
            event.accept()
            return

        if (
            self._is_painting_slots
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self._is_painting_slots = False
            if self._paint_stroke_changed and self._paint_pre_snapshot is not None:
                self._state.push_manual_undo_snapshot(self._paint_pre_snapshot)
                self.state_changed.emit()
            self._paint_pre_snapshot = None
            self._paint_stroke_changed = False
            event.accept()
            return

        if (
            self._curve_phase == "drag_endpoints"
            and self._curve_start is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            end_norm = self.snap_point(self._scene_to_norm(scene_pos))
            dx = end_norm[0] - self._curve_start[0]
            dy = end_norm[1] - self._curve_start[1]
            if (dx * dx + dy * dy) ** 0.5 <= 1e-4:
                self.cancel_active_interaction()
            else:
                self._curve_end = end_norm
                self._curve_phase = "bend_control"
                mid = (
                    (self._curve_start[0] + end_norm[0]) * 0.5,
                    (self._curve_start[1] + end_norm[1]) * 0.5,
                )
                self._update_hover_preview(mid)
                self.status_hint_changed.emit(
                    "Step 2 of 2: Move mouse to bend the curve, then click to place "
                    "(Esc or Right-click to cancel)."
                )
            event.accept()
            return

        if self._dragging_vertex and event.button() == Qt.MouseButton.LeftButton:
            self._dragging_vertex = False
            if self._vertex_pre_snapshot is not None:
                self._state.push_manual_undo_snapshot(self._vertex_pre_snapshot)  # type: ignore[arg-type]
                self.state_changed.emit()
            self._vertex_pre_snapshot = None
            event.accept()
            return

        if self._cons_start is not None and event.button() == Qt.MouseButton.LeftButton:
            scene_pos = self.mapToScene(event.position().toPoint())
            shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            alt_held = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
            end_pt = self.resolve_snap(
                self._scene_to_norm(scene_pos),
                anchor_pt=self._cons_start,
                shift_held=shift_held,
                alt_held=alt_held,
            ).point
            start_pt = self._cons_start
            is_circ = self._cons_is_circle or shift_held
            self._cons_start = None
            self._cons_is_circle = False
            self._clear_preview_items()
            if (end_pt[0] - start_pt[0]) ** 2 + (end_pt[1] - start_pt[1]) ** 2 > 1e-6:
                self.add_construction_item("circle" if is_circ else "line", start_pt, end_pt)
            event.accept()
            return

        if self._stamp_start_cell is not None and event.button() == Qt.MouseButton.LeftButton:
            c0, r0 = self._stamp_start_cell
            c1, r1 = self._stamp_end_cell or self._stamp_start_cell
            self._stamp_start_cell = None
            self._stamp_end_cell = None
            if c0 == c1 and r0 == r1:
                ok = self._state.stamp_subunit(
                    c0, r0, self.active_subunit, rotation_deg=self.stamp_rotation_deg
                )
            else:
                ok = stamp_subunit_span(
                    self._state, c0, r0, c1, r1, self.active_subunit,
                    rotation_deg=self.stamp_rotation_deg,
                )
            if ok:
                self.rebuild_scene()
                self.state_changed.emit()
            event.accept()
            return

        if (
            self._drag_start_norm is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            alt_held = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
            end_norm = self.resolve_snap(
                self._scene_to_norm(scene_pos),
                anchor_pt=self._drag_start_norm,
                shift_held=shift_held,
                alt_held=alt_held,
            ).point
            start_norm = self._drag_start_norm
            self._drag_start_norm = None
            self._numeric.reset()
            self._clear_preview_items()
            if self.auto_extend:
                ext = auto_extend_block_segment(self._state, start_norm, end_norm)
                if ext is not None:
                    start_norm, end_norm = ext
            if self._state.add_seam(start_norm, end_norm):
                self.rebuild_scene()
                self.state_changed.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: object) -> None:
        if self._drag_start_norm is None and self._curve_phase is None:
            self._clear_preview_items()
            if self._snap_marker is not None:
                self._snap_marker.setVisible(False)
        super().leaveEvent(event)  # type: ignore[arg-type]
