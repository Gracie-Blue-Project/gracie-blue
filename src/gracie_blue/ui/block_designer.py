from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygonF,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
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
    polygon_interior_point,
)
from gracie_blue.geometry.block_builder import _DesignerSnapshot
from gracie_blue.models import Block, Fabric, Point, is_sketch_fabric, make_sketch_fabric
from gracie_blue.storage import import_block_from_svg
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog, MatchClosestFabricsDialog
from gracie_blue.ui.icons import (
    DEFAULT_SLOT_COLORS,
    render_block_icon,
    render_fabric_icon,
    render_ui_icon,
    slot_preview_color,
)
from gracie_blue.ui.properties_panel import CollapsibleSection
from gracie_blue.ui.textures import build_fabric_brush, load_swatch_pixmap
from gracie_blue.ui.theme import get_studio_palette

BLOCK_CANVAS_SIZE = 440.0
SVG_FILE_FILTER = "SVG Vector Blocks (*.svg);;All Files (*)"
MIN_CANVAS_ZOOM = 0.4
MAX_CANVAS_ZOOM = 6.0


class BlockEditorTool(StrEnum):
    DRAW_SEAM = "draw_seam"
    DRAW_CURVE = "draw_curve"
    ERASE_SEAM = "erase_seam"
    STAMP_UNIT = "stamp_unit"
    PAINT_SLOT = "paint_slot"


BLOCK_TOOL_TITLES: dict[BlockEditorTool, str] = {
    BlockEditorTool.DRAW_SEAM: "Draw Seam",
    BlockEditorTool.DRAW_CURVE: "Draw Curve",
    BlockEditorTool.STAMP_UNIT: "Stamp Unit",
    BlockEditorTool.PAINT_SLOT: "Paint Slot",
    BlockEditorTool.ERASE_SEAM: "Erase Seam",
}

TOOL_HINTS: dict[BlockEditorTool, str] = {
    BlockEditorTool.DRAW_SEAM: (
        "Draw Seam (S): Click & drag between snap dots to split patches with a straight seam. "
        "Wheel zooms, Space+Drag pans."
    ),
    BlockEditorTool.DRAW_CURVE: (
        "Draw Curve (C): 1) Drag start → end point, 2) Move mouse to bend the curve, "
        "3) Click to commit (Esc or Right-click cancels)."
    ),
    BlockEditorTool.STAMP_UNIT: (
        "Stamp Unit (U): Hover a grid cell to preview straight or curved units; "
        "Left-click to stamp, Right-click or R to rotate 90°."
    ),
    BlockEditorTool.PAINT_SLOT: (
        "Paint Slot (P): Click or drag across patches to assign the active Color Slot (keys 1–6)."
    ),
    BlockEditorTool.ERASE_SEAM: (
        "Erase Seam (E): Hover a straight seam or curved arc (highlighted red) and click to remove."
    ),
}


def _make_vsep(border_hex: str) -> QFrame:
    sep = QFrame()
    sep.setFixedWidth(1)
    sep.setFixedHeight(20)
    sep.setStyleSheet(f"background-color: {border_hex}; border: none;")
    return sep


class BlockRepeatPreview(QWidget):
    """Live 2x2 or 3x3 tiled preview showing secondary patterns formed by the block."""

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
        self._repeat_count: int = 2
        self._alternating_rotate: bool = False
        self._dark_mode: bool = dark_mode
        self.setFixedSize(216, 216)

    def set_slot_fabrics(self, slot_fabrics: dict[int, Fabric]) -> None:
        self._slot_fabrics = slot_fabrics
        self.update()

    @property
    def repeat_count(self) -> int:
        return self._repeat_count

    @property
    def alternating_rotate(self) -> bool:
        return self._alternating_rotate

    def set_dark_mode(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        self.update()

    def set_repeat_count(self, count: int) -> None:
        self._repeat_count = 3 if count >= 3 else 2
        self.update()

    def set_alternating_rotate(self, enabled: bool) -> None:
        self._alternating_rotate = bool(enabled)
        self.update()

    @staticmethod
    def _rotate_norm(pt: Point, turns_90: int) -> Point:
        x, y = pt
        k = turns_90 % 4
        if k == 1:
            return (1.0 - y, x)
        if k == 2:
            return (1.0 - x, 1.0 - y)
        if k == 3:
            return (y, 1.0 - x)
        return (x, y)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p = get_studio_palette("dark" if self._dark_mode else "light")
        painter.fillRect(self.rect(), QColor(p.canvas_surround))

        margin = 6.0
        n = self._repeat_count
        tile_size = (min(self.width(), self.height()) - 2.0 * margin) / float(n)
        seam_pen = QPen(QColor("#24272B"), 0.7)
        painter.setPen(seam_pen)

        for tile_row in range(n):
            for tile_col in range(n):
                ox = margin + tile_col * tile_size
                oy = margin + tile_row * tile_size
                turns = (tile_row + tile_col) % 4 if self._alternating_rotate else 0
                for patch in self._state.patches:
                    pts = [
                        self._rotate_norm(pt, turns) if turns else pt for pt in patch.points
                    ]
                    poly = QPolygonF(
                        [QPointF(ox + x * tile_size, oy + y * tile_size) for x, y in pts]
                    )
                    slot_fab = self._slot_fabrics.get(patch.color_slot)
                    if slot_fab is not None:
                        brush = build_fabric_brush(
                            slot_fab,
                            units_per_inch=max(4.0, tile_size / 12.0),
                            offset_x=ox,
                            offset_y=oy,
                        )
                    else:
                        brush = QBrush(slot_preview_color(patch.color_slot))
                    painter.setBrush(brush)
                    painter.drawPolygon(poly)

        outer_pen = QPen(QColor(p.border_strong), 1.2)
        painter.setPen(outer_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(margin, margin, tile_size * n, tile_size * n))
        painter.end()


class BlockEditorCanvas(QGraphicsView):
    """Interactive unit-square editor with zoom/pan, straight seams, curves & drag-paint."""

    state_changed = Signal()
    status_hint_changed = Signal(str)
    stamp_rotation_changed = Signal(int)
    zoom_changed = Signal(float)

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

    @staticmethod
    def _norm_to_scene(pt: Point) -> QPointF:
        return QPointF(pt[0] * BLOCK_CANVAS_SIZE, pt[1] * BLOCK_CANVAS_SIZE)

    @staticmethod
    def _scene_to_norm(pos: QPointF) -> Point:
        return (
            max(0.0, min(1.0, pos.x() / BLOCK_CANVAS_SIZE)),
            max(0.0, min(1.0, pos.y() / BLOCK_CANVAS_SIZE)),
        )

    def snap_point(self, pt: Point) -> Point:
        if self.freehand_mode:
            return (max(0.0, min(1.0, pt[0])), max(0.0, min(1.0, pt[1])))
        mult = 2 if self.half_step_snap else 1
        sx = self._state.grid_cols * mult
        sy = self._state.grid_rows * mult
        nx = round(pt[0] * sx) / sx
        ny = round(pt[1] * sy) / sy
        return (max(0.0, min(1.0, nx)), max(0.0, min(1.0, ny)))

    def cancel_active_interaction(self) -> None:
        """Cancel any in-progress seam drag or curve bend cleanly."""
        self._drag_start_norm = None
        self._curve_phase = None
        self._curve_start = None
        self._curve_end = None
        self._curve_ctrl = None
        self._clear_preview_items()
        self.status_hint_changed.emit(TOOL_HINTS[self.tool])

    def set_reference_image(self, image_path: str | None, *, opacity: float | None = None) -> None:
        self.reference_image_path = image_path
        if opacity is not None:
            self.reference_opacity = max(0.0, min(1.0, opacity))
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

        # Unit square backing
        backing = QGraphicsRectItem(QRectF(0.0, 0.0, BLOCK_CANVAS_SIZE, BLOCK_CANVAS_SIZE))
        backing.setBrush(QBrush(QColor("#FFFFFF")))
        backing.setPen(QPen(QColor("#1F2937"), 1.6))
        backing.setZValue(-10.0)
        self._scene.addItem(backing)

        # Optional translucent reference image underlay
        ref_pixmap = load_swatch_pixmap(self.reference_image_path)
        has_ref = ref_pixmap is not None and ref_pixmap.width() > 0 and ref_pixmap.height() > 0
        if has_ref and ref_pixmap is not None:
            from PySide6.QtGui import QTransform

            scale = min(
                BLOCK_CANVAS_SIZE / float(ref_pixmap.width()),
                BLOCK_CANVAS_SIZE / float(ref_pixmap.height()),
            )
            dw = ref_pixmap.width() * scale
            dh = ref_pixmap.height() * scale
            ox = (BLOCK_CANVAS_SIZE - dw) / 2.0
            oy = (BLOCK_CANVAS_SIZE - dh) / 2.0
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
                        units_per_inch=BLOCK_CANVAS_SIZE / 12.0,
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

        # Snap grid lines
        grid_pen = QPen(QColor(31, 41, 55, 65), 1.0, Qt.PenStyle.DotLine)
        for c in range(1, self._state.grid_cols):
            x = (c / self._state.grid_cols) * BLOCK_CANVAS_SIZE
            self._scene.addLine(x, 0.0, x, BLOCK_CANVAS_SIZE, grid_pen).setZValue(5.0)
        for r in range(1, self._state.grid_rows):
            y = (r / self._state.grid_rows) * BLOCK_CANVAS_SIZE
            self._scene.addLine(0.0, y, BLOCK_CANVAS_SIZE, y, grid_pen).setZValue(5.0)

        # Snap dots (hidden in Freehand mode)
        if not self.freehand_mode:
            mult = 2 if self.half_step_snap else 1
            sx = self._state.grid_cols * mult
            sy = self._state.grid_rows * mult
            dot_brush = QBrush(QColor(37, 99, 235, 130))
            dot_pen = QPen(Qt.PenStyle.NoPen)
            for r in range(sy + 1):
                for c in range(sx + 1):
                    px = (c / sx) * BLOCK_CANVAS_SIZE
                    py = (r / sy) * BLOCK_CANVAS_SIZE
                    radius = 2.5 if (c % mult == 0 and r % mult == 0) else 1.7
                    dot = QGraphicsEllipseItem(px - radius, py - radius, radius * 2, radius * 2)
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
        mid = BLOCK_CANVAS_SIZE * 0.5
        if sym in (SymmetryMode.MIRROR_H, SymmetryMode.MIRROR_4, SymmetryMode.OCTAGONAL_8):
            self._scene.addLine(mid, 0.0, mid, BLOCK_CANVAS_SIZE, pen).setZValue(4.0)
        if sym in (SymmetryMode.MIRROR_V, SymmetryMode.MIRROR_4, SymmetryMode.OCTAGONAL_8):
            self._scene.addLine(0.0, mid, BLOCK_CANVAS_SIZE, mid, pen).setZValue(4.0)
        if sym == SymmetryMode.OCTAGONAL_8:
            self._scene.addLine(0.0, 0.0, BLOCK_CANVAS_SIZE, BLOCK_CANVAS_SIZE, pen).setZValue(4.0)
            self._scene.addLine(BLOCK_CANVAS_SIZE, 0.0, 0.0, BLOCK_CANVAS_SIZE, pen).setZValue(4.0)
        if sym == SymmetryMode.ROTATE_4:
            self._scene.addLine(mid, 0.0, mid, BLOCK_CANVAS_SIZE, pen).setZValue(4.0)
            self._scene.addLine(0.0, mid, BLOCK_CANVAS_SIZE, mid, pen).setZValue(4.0)
            center = QGraphicsEllipseItem(mid - 4.0, mid - 4.0, 8.0, 8.0)
            center.setPen(pen)
            center.setBrush(QBrush(QColor(139, 92, 246, 90)))
            center.setZValue(4.5)
            self._scene.addItem(center)

    def _update_hover_preview(self, norm_pt: Point) -> None:
        self._last_hover_norm = norm_pt
        snapped = self.snap_point(norm_pt)
        self._clear_preview_items()

        if self._snap_marker is not None:
            show_snap = self.tool in (BlockEditorTool.DRAW_SEAM, BlockEditorTool.DRAW_CURVE)
            if show_snap and self._curve_phase != "bend_control":
                self._snap_marker.setPos(self._norm_to_scene(snapped))
                self._snap_marker.setVisible(True)
            else:
                self._snap_marker.setVisible(False)

        # 1. Straight seam drag preview (with symmetry ghosts!)
        if self.tool == BlockEditorTool.DRAW_SEAM and self._drag_start_norm is not None:
            sym_segs = apply_symmetry_to_segment(
                self._drag_start_norm, snapped, self._state.symmetry
            )
            self._add_preview_segments(sym_segs, color_hex="#2563EB", width=2.4)
            return

        # 2. Curve drawing preview (Phase 1: chord, Phase 2: live bent Bezier + handle!)
        if self.tool == BlockEditorTool.DRAW_CURVE:
            if self._curve_phase == "drag_endpoints" and self._curve_start is not None:
                sym_segs = apply_symmetry_to_segment(
                    self._curve_start, snapped, self._state.symmetry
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
                    self._curve_start, ctrl, self._curve_end, self._state.symmetry, steps=12
                )
                self._add_preview_segments(sym_curve, color_hex="#7C3AED", width=2.6)
                return

        # 3. Live Stamp Unit ghost preview (with symmetry + current rotation!)
        if self.tool == BlockEditorTool.STAMP_UNIT:
            cols, rows = self._state.grid_cols, self._state.grid_rows
            col = min(cols - 1, max(0, int(norm_pt[0] * cols)))
            row = min(rows - 1, max(0, int(norm_pt[1] * rows)))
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

        # 5. Paint Slot hover preview — subtle outline on patch(es) under cursor
        if self.tool == BlockEditorTool.PAINT_SLOT:
            idx = self._state.patch_index_at(norm_pt)
            if idx is not None:
                patch = next((p for p in self._state.patches if p.patch_index == idx), None)
                if patch is not None:
                    indices = {idx}
                    if self._state.symmetry != SymmetryMode.NONE:
                        sample = polygon_interior_point(patch.points)
                        for sym_pt in apply_symmetry_to_point(sample, self._state.symmetry):
                            s_idx = self._state.patch_index_at(sym_pt)
                            if s_idx is not None:
                                indices.add(s_idx)
                    hi_pen = QPen(QColor("#2563EB"), 2.4)
                    active_fab = self._slot_fabrics.get(self.active_color_slot)
                    hi_col = (
                        QColor(active_fab.color_hex)
                        if active_fab is not None
                        else slot_preview_color(self.active_color_slot)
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
        if event.key() == Qt.Key.Key_Escape and (
            self._curve_phase is not None or self._drag_start_norm is not None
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

        # Draw Straight Seam
        if self.tool == BlockEditorTool.DRAW_SEAM and event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_norm = self.snap_point(norm_pt)
            self._update_hover_preview(norm_pt)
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
                if self._state.stamp_subunit(
                    col,
                    row,
                    self.active_subunit,
                    rotation_deg=self.stamp_rotation_deg,
                ):
                    self.rebuild_scene()
                    self.state_changed.emit()
                    self._update_hover_preview(norm_pt)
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

        self._update_hover_preview(norm_pt)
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

        if (
            self._drag_start_norm is not None
            and event.button() == Qt.MouseButton.LeftButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            end_norm = self.snap_point(self._scene_to_norm(scene_pos))
            start_norm = self._drag_start_norm
            self._drag_start_norm = None
            self._clear_preview_items()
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


class BlockDesignerDialog(QDialog):
    """Studio-consistent Block Designer with left tool rail, options bar, zoom/pan & inspector."""

    def __init__(
        self,
        *,
        initial_block: Block | None = None,
        edit_in_place: bool = False,
        library_blocks: list[Block] | None = None,
        fabrics: list[Fabric] | None = None,
        stash_ids: set[int] | None = None,
        dark_mode: bool | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Block Designer Studio")
        self.resize(1060, 720)

        self._edit_source_id: int | None = (
            initial_block.source_library_id
            if (edit_in_place and initial_block is not None and not initial_block.is_builtin)
            else None
        )
        self._library_blocks: list[Block] = list(library_blocks or [])
        self._library_fabrics: list[Fabric] = list(fabrics or [])
        self._stash_ids: set[int] = set(stash_ids or ())
        default_slot_names = ("Indigo", "Snow", "Ochre", "Sage", "Terracotta", "Slate")
        self._slot_fabrics: dict[int, Fabric] = {
            slot_num: make_sketch_fabric(
                hex_col,
                default_slot_names[(slot_num - 1) % len(default_slot_names)],
            )
            for slot_num, hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1)
        }
        self._dark_mode: bool = (
            bool(dark_mode)
            if dark_mode is not None
            else (getattr(parent, "current_theme", "light") == "dark")
        )
        palette = get_studio_palette("dark" if self._dark_mode else "light")

        self.state = BlockDesignerState(grid_cols=4, grid_rows=4)
        if initial_block is not None:
            self.state.load_from_block(initial_block)

        self.canvas = BlockEditorCanvas(
            self.state,
            slot_fabrics=self._slot_fabrics,
            dark_mode=self._dark_mode,
            parent=self,
        )
        self.repeat_preview = BlockRepeatPreview(
            self.state,
            slot_fabrics=self._slot_fabrics,
            dark_mode=self._dark_mode,
            parent=self,
        )

        # ---- Left Vertical Icon-First Tool Rail (matches MainWindow) ----
        tool_rail = QWidget()
        tool_rail.setFixedWidth(46)
        tool_rail.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-right: 1px solid {palette.border};"
        )
        rail_layout = QVBoxLayout(tool_rail)
        rail_layout.setContentsMargins(6, 8, 6, 8)
        rail_layout.setSpacing(6)

        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        self.btn_draw = self._make_tool_btn(
            "draw_seam",
            "Draw Seam (S) — drag between snap dots to slice patches with a straight seam",
            BlockEditorTool.DRAW_SEAM,
        )
        self.btn_curve = self._make_tool_btn(
            "draw_curve",
            "Draw Curve (C) — drag endpoints, then move mouse and click to bend a curved seam",
            BlockEditorTool.DRAW_CURVE,
        )
        self.btn_stamp = self._make_tool_btn(
            "stamp_unit",
            "Stamp Sub-Unit (U) — click a grid cell to stamp HST, QST, Flying Geese, or curves",
            BlockEditorTool.STAMP_UNIT,
        )
        self.btn_paint = self._make_tool_btn(
            "paint_slot",
            "Paint Color Slot (P) — click or drag across patches to assign the active fabric slot",
            BlockEditorTool.PAINT_SLOT,
        )
        self.btn_erase = self._make_tool_btn(
            "erase",
            "Erase Seam (E) — click any seam or curved path to remove it",
            BlockEditorTool.ERASE_SEAM,
        )
        self.btn_draw.setChecked(True)

        for btn in (self.btn_draw, self.btn_curve, self.btn_stamp, self.btn_paint, self.btn_erase):
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)

        # ---- Top Context-Sensitive Options Bar (matches MainWindow ToolOptionsBar) ----
        options_bar = QWidget()
        options_bar.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-bottom: 1px solid {palette.border};"
        )
        opt_layout = QHBoxLayout(options_bar)
        opt_layout.setContentsMargins(10, 5, 10, 5)
        opt_layout.setSpacing(6)

        self.tool_badge = QLabel(BLOCK_TOOL_TITLES[BlockEditorTool.DRAW_SEAM])
        self.tool_badge.setToolTip("Active drafting tool — switch using the left rail or shortcuts")
        badge_bg = "#323742" if self._dark_mode else "#E2E8F0"
        badge_fg = "#F3F4F6" if self._dark_mode else "#1E293B"
        self.tool_badge.setStyleSheet(
            f"font-weight: 600; padding: 3px 8px; border-radius: 3px; "
            f"background-color: {badge_bg}; color: {badge_fg}; border: none;"
        )
        opt_layout.addWidget(self.tool_badge)

        # Contextual Draw / Stamp / Paint widgets
        self._lbl_grid = QLabel("Grid:")
        self._lbl_grid.setStyleSheet("border: none;")
        self.grid_combo = QComboBox()
        self.grid_combo.setToolTip("Set the snap grid subdivisions (e.g. 4×4 for Four-Patch/Stars)")
        for n in (2, 3, 4, 5, 6, 8):
            self.grid_combo.addItem(f"{n}×{n}", n)
        grid_idx = self.grid_combo.findData(self.state.grid_cols)
        self.grid_combo.setCurrentIndex(grid_idx if grid_idx >= 0 else 2)
        self.grid_combo.currentIndexChanged.connect(self._on_grid_changed)

        self.half_step_check = QCheckBox("Half-Step")
        self.half_step_check.setStyleSheet("border: none;")
        self.half_step_check.setToolTip("Add midpoint snap dots between every grid intersection")
        self.half_step_check.toggled.connect(self._on_half_step_toggled)

        self.freehand_check = QCheckBox("Freehand")
        self.freehand_check.setStyleSheet("border: none;")
        self.freehand_check.setToolTip("Disable grid snapping to trace organic/improv shapes")
        self.freehand_check.toggled.connect(self._on_freehand_toggled)

        self._lbl_unit = QLabel("Unit:")
        self._lbl_unit.setStyleSheet("border: none;")
        self.subunit_combo = QComboBox()
        for label, kind in (
            ("Square", SubUnitKind.SQUARE),
            ("Half-Square Triangle (HST)", SubUnitKind.HST),
            ("Quarter-Square Triangle (QST)", SubUnitKind.QST),
            ("Flying Geese", SubUnitKind.FLYING_GEESE),
            ("Half Split", SubUnitKind.HALF_SPLIT),
            ("Curved: Drunkard's Path", SubUnitKind.DRUNKARDS_PATH),
            ("Curved: Orange Peel / Melon", SubUnitKind.ORANGE_PEEL),
            ("Curved: Arch / Clamshell", SubUnitKind.ARCH),
            ("Curved: Circle in Square", SubUnitKind.CIRCLE),
        ):
            self.subunit_combo.addItem(label, kind)
        self.subunit_combo.setCurrentIndex(1)
        self.subunit_combo.currentIndexChanged.connect(self._on_subunit_changed)

        self.stamp_rot_combo = QComboBox()
        for deg in (0, 90, 180, 270):
            self.stamp_rot_combo.addItem(f"{deg}°", deg)
        self.stamp_rot_combo.currentIndexChanged.connect(self._on_stamp_rot_changed)

        self.btn_rot_stamp = self._make_icon_action_btn(
            "rotate_cw", "Rotate Stamp Unit 90° Clockwise (R)"
        )
        self.btn_rot_stamp.clicked.connect(self._on_cycle_stamp_rotation)

        self._lbl_slot = QLabel("Slot:")
        self._lbl_slot.setStyleSheet("border: none;")
        self._slot_group = QButtonGroup(self)
        self._slot_group.setExclusive(True)
        self.slot_buttons: list[QPushButton] = []
        for slot_num, _hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1):
            sbtn = QPushButton(str(slot_num))
            sbtn.setCheckable(True)
            sbtn.setFixedSize(26, 24)
            sbtn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            sbtn.customContextMenuRequested.connect(
                lambda _pos, s=slot_num: self.pick_slot_fabric(s)
            )
            sbtn.clicked.connect(lambda _c=False, s=slot_num: self._set_active_slot(s))
            self._slot_group.addButton(sbtn, slot_num)
            self.slot_buttons.append(sbtn)
        self.slot_buttons[0].setChecked(True)

        self.btn_pick_slot_fabric = QPushButton("Fabric / Color…")
        self.btn_pick_slot_fabric.setToolTip(
            "Assign any Library Fabric or custom Sketch Color to the active slot "
            "(you can also right-click any slot chip 1–6)"
        )
        self.btn_pick_slot_fabric.setIconSize(QSize(16, 16))
        self.btn_pick_slot_fabric.clicked.connect(
            lambda: self.pick_slot_fabric(self.canvas.active_color_slot)
        )

        self._lbl_sym = QLabel("Symmetry:")
        self._lbl_sym.setStyleSheet("border: none;")
        self.symmetry_combo = QComboBox()
        self.symmetry_combo.setToolTip(
            "Mirror or rotate drawn seams automatically across the block"
        )
        for label, mode in (
            ("No Symmetry", SymmetryMode.NONE),
            ("Mirror H", SymmetryMode.MIRROR_H),
            ("Mirror V", SymmetryMode.MIRROR_V),
            ("4-Way Mirror", SymmetryMode.MIRROR_4),
            ("4-Way Rotate", SymmetryMode.ROTATE_4),
            ("8-Way Octagonal", SymmetryMode.OCTAGONAL_8),
        ):
            self.symmetry_combo.addItem(label, mode)
        self.symmetry_combo.currentIndexChanged.connect(self._on_symmetry_changed)

        self._erase_inline_label = QLabel(
            "Click any highlighted straight seam or curved arc to remove"
        )
        self._erase_inline_label.setStyleSheet(
            f"color: {palette.text_secondary}; border: none;"
        )

        # Assemble contextual controls into top bar
        opt_layout.addWidget(self._lbl_unit)
        opt_layout.addWidget(self.subunit_combo)
        opt_layout.addWidget(self.stamp_rot_combo)
        opt_layout.addWidget(self.btn_rot_stamp)
        opt_layout.addWidget(self._lbl_slot)
        for sbtn in self.slot_buttons:
            opt_layout.addWidget(sbtn)
        opt_layout.addWidget(self.btn_pick_slot_fabric)
        opt_layout.addWidget(self._lbl_grid)
        opt_layout.addWidget(self.grid_combo)
        opt_layout.addWidget(self.half_step_check)
        opt_layout.addWidget(self.freehand_check)
        opt_layout.addWidget(self._lbl_sym)
        opt_layout.addWidget(self.symmetry_combo)
        opt_layout.addWidget(self._erase_inline_label)
        opt_layout.addStretch(1)

        # Global action buttons on the right of the top options bar
        self.btn_undo = self._make_icon_action_btn(
            "undo", "Undo (Ctrl+Z) — undo the last block edit"
        )
        self.btn_redo = self._make_icon_action_btn(
            "redo", "Redo (Ctrl+Shift+Z) — redo the undone block edit"
        )
        self.btn_clear = self._make_icon_action_btn(
            "trash", "Clear Canvas — reset the block canvas back to a single blank square"
        )
        self.btn_undo.clicked.connect(self._on_undo)
        self.btn_redo.clicked.connect(self._on_redo)
        self.btn_clear.clicked.connect(self._on_clear)

        self.btn_rotate_block = self._make_icon_action_btn(
            "rotate_cw", "Rotate Whole Block 90° Clockwise"
        )
        self.btn_rotate_block.clicked.connect(self._on_rotate_block)
        self.btn_flip_h = self._make_icon_action_btn(
            "flip_h", "Flip Whole Block Horizontally"
        )
        self.btn_flip_h.clicked.connect(lambda: self._on_flip_block(vertical=False))
        self.btn_flip_v = self._make_icon_action_btn(
            "flip_v", "Flip Whole Block Vertically"
        )
        self.btn_flip_v.clicked.connect(lambda: self._on_flip_block(vertical=True))

        self.btn_zoom_out = self._make_icon_action_btn(
            "zoom_out", "Zoom Out (Ctrl+-) — zoom out the block canvas"
        )
        self.btn_zoom_fit = self._make_icon_action_btn(
            "zoom_fit", "Fit Canvas (Ctrl+0) — fit the entire block in view"
        )
        self.btn_zoom_in = self._make_icon_action_btn(
            "zoom_in", "Zoom In (Ctrl++) — zoom in for precise drafting"
        )
        self.btn_zoom_out.clicked.connect(self.canvas.zoom_out)
        self.btn_zoom_fit.clicked.connect(self.canvas.fit_view)
        self.btn_zoom_in.clicked.connect(self.canvas.zoom_in)

        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_undo)
        opt_layout.addWidget(self.btn_redo)
        opt_layout.addWidget(self.btn_clear)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_rotate_block)
        opt_layout.addWidget(self.btn_flip_h)
        opt_layout.addWidget(self.btn_flip_v)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_zoom_out)
        opt_layout.addWidget(self.btn_zoom_fit)
        opt_layout.addWidget(self.btn_zoom_in)

        # ---- Right Scrollable Studio Inspector (CollapsibleSections, matches PropertiesPanel) ----
        inspector_scroll = QScrollArea()
        inspector_scroll.setWidgetResizable(True)
        inspector_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inspector_scroll.setFixedWidth(298)
        inspector_scroll.setStyleSheet(
            f"QScrollArea {{ background-color: {palette.surface_bg}; "
            f"border: none; border-left: 1px solid {palette.border}; }}"
        )

        inspector_host = QWidget()
        inspector_host.setStyleSheet(f"background-color: {palette.surface_bg};")
        right_col = QVBoxLayout(inspector_host)
        right_col.setContentsMargins(10, 8, 10, 10)
        right_col.setSpacing(10)

        # 1. Block Details
        self.details_section = CollapsibleSection("Block Details", expanded=True)
        self.details_section.set_dark_mode(self._dark_mode)
        details_layout = QVBoxLayout(self.details_section.body)
        details_layout.setContentsMargins(2, 6, 2, 4)
        details_layout.setSpacing(6)

        default_name = ""
        if initial_block is not None:
            default_name = (
                initial_block.name if edit_in_place else f"{initial_block.name} Copy"
            )
        self.name_edit = QLineEdit(default_name)
        self.name_edit.setCursorPosition(0)
        self.name_edit.setPlaceholderText("e.g. Curved Star")
        meta_form = QFormLayout()
        meta_form.setContentsMargins(0, 0, 0, 0)
        meta_form.setSpacing(5)
        meta_form.addRow("Name:", self.name_edit)

        self.suggested_size_spin = QDoubleSpinBox()
        self.suggested_size_spin.setRange(0.0, 48.0)
        self.suggested_size_spin.setDecimals(2)
        self.suggested_size_spin.setSingleStep(1.0)
        self.suggested_size_spin.setSuffix(" in")
        self.suggested_size_spin.setSpecialValueText("None")
        self.suggested_size_spin.setToolTip(
            "Optional recommended finished block size (e.g. 12 in for a 4×4 star). "
            "Used as the default size on Modular grids and shown in library tooltips."
        )
        if initial_block is not None and initial_block.suggested_size_in is not None:
            self.suggested_size_spin.setValue(initial_block.suggested_size_in)
        self.suggested_size_spin.valueChanged.connect(self._on_size_guide_changed)

        self.min_size_spin = QDoubleSpinBox()
        self.min_size_spin.setRange(0.0, 48.0)
        self.min_size_spin.setDecimals(2)
        self.min_size_spin.setSingleStep(0.5)
        self.min_size_spin.setSuffix(" in")
        self.min_size_spin.setSpecialValueText("None")
        self.min_size_spin.setToolTip(
            "Optional advisory minimum sewable size — warns gently (never blocks) "
            "when placed smaller than this size."
        )
        if initial_block is not None and initial_block.min_size_in is not None:
            self.min_size_spin.setValue(initial_block.min_size_in)
        self.min_size_spin.valueChanged.connect(self._on_size_guide_changed)

        self.btn_auto_sizes = QPushButton("Auto")
        self.btn_auto_sizes.setFixedWidth(48)
        self.btn_auto_sizes.setToolTip(
            "Auto-calculate ruler-friendly Suggested & Minimum sizes from this block's "
            "grid and smallest patch"
        )
        self.btn_auto_sizes.clicked.connect(self._on_auto_fill_sizes)

        min_row = QWidget()
        min_lay = QHBoxLayout(min_row)
        min_lay.setContentsMargins(0, 0, 0, 0)
        min_lay.setSpacing(4)
        min_lay.addWidget(self.min_size_spin, 1)
        min_lay.addWidget(self.btn_auto_sizes)

        meta_form.addRow("Suggested Size:", self.suggested_size_spin)
        meta_form.addRow("Min Size:", min_row)
        details_layout.addLayout(meta_form)

        self.stats_label = QLabel()
        self.stats_label.setStyleSheet(f"color: {palette.text_secondary};")
        details_layout.addWidget(self.stats_label)

        self.sewability_label = QLabel()
        self.sewability_label.setWordWrap(True)
        self.sewability_label.setStyleSheet(
            f"color: {palette.text_secondary}; font-size: 11px;"
        )
        details_layout.addWidget(self.sewability_label)
        right_col.addWidget(self.details_section)

        # 2. Live Quilt Repeat Preview
        self.preview_section = CollapsibleSection("Live Quilt Repeat Preview", expanded=True)
        self.preview_section.set_dark_mode(self._dark_mode)
        prev_layout = QVBoxLayout(self.preview_section.body)
        prev_layout.setContentsMargins(2, 6, 2, 4)
        prev_layout.setSpacing(6)

        prev_controls = QHBoxLayout()
        self.preview_grid_combo = QComboBox()
        self.preview_grid_combo.addItem("2×2", 2)
        self.preview_grid_combo.addItem("3×3", 3)
        self.preview_grid_combo.currentIndexChanged.connect(self._on_preview_options_changed)
        self.preview_alt_rotate_check = QCheckBox("Alt. Rotate")
        self.preview_alt_rotate_check.setToolTip(
            "Rotate adjacent preview tiles 90° to spot secondary pinwheel & curved patterns"
        )
        self.preview_alt_rotate_check.toggled.connect(self._on_preview_options_changed)
        prev_controls.addWidget(self.preview_grid_combo)
        prev_controls.addWidget(self.preview_alt_rotate_check)
        prev_controls.addStretch(1)
        prev_layout.addLayout(prev_controls)
        prev_layout.addWidget(self.repeat_preview, alignment=Qt.AlignmentFlag.AlignCenter)
        right_col.addWidget(self.preview_section)

        # 2b. Slot Fabrics & Sketch Colors (live preview palette for slots 1-6)
        self.slot_palette_section = CollapsibleSection("Slot Fabrics & Colors", expanded=True)
        self.slot_palette_section.set_dark_mode(self._dark_mode)
        sp_layout = QVBoxLayout(self.slot_palette_section.body)
        sp_layout.setContentsMargins(2, 6, 2, 4)
        sp_layout.setSpacing(4)

        sp_hint = QLabel(
            "Assign any library fabric or ideal color to preview each block slot live."
        )
        sp_hint.setWordWrap(True)
        sp_hint.setStyleSheet(f"color: {palette.text_secondary}; font-size: 11px;")
        sp_layout.addWidget(sp_hint)

        self._slot_row_buttons: dict[int, QPushButton] = {}
        for slot_num in range(1, len(DEFAULT_SLOT_COLORS) + 1):
            row_btn = QPushButton()
            row_btn.setIconSize(QSize(18, 18))
            row_btn.setStyleSheet("text-align: left; padding: 3px 6px;")
            row_btn.setToolTip(
                f"Click to choose a Library Fabric or Sketch Color for Slot {slot_num}"
            )
            row_btn.clicked.connect(lambda _c=False, s=slot_num: self.pick_slot_fabric(s))
            sp_layout.addWidget(row_btn)
            self._slot_row_buttons[slot_num] = row_btn

        sp_actions = QHBoxLayout()
        sp_actions.setSpacing(4)
        self.btn_match_slot_fabric = QPushButton("Match Closest…")
        self.btn_match_slot_fabric.setToolTip(
            "Find the closest real library or stash fabric for the active slot's color"
        )
        self.btn_match_slot_fabric.setEnabled(bool(self._library_fabrics))
        self.btn_match_slot_fabric.clicked.connect(self._on_match_active_slot_fabric)
        self.btn_reset_slots = QPushButton("Reset")
        self.btn_reset_slots.setToolTip("Reset slots 1–6 to default preview colors")
        self.btn_reset_slots.clicked.connect(self._on_reset_slot_fabrics)
        sp_actions.addWidget(self.btn_match_slot_fabric, 1)
        sp_actions.addWidget(self.btn_reset_slots)
        sp_layout.addLayout(sp_actions)
        right_col.addWidget(self.slot_palette_section)

        # 3. Start From Existing Block (collapsed by default to keep inspector clean!)
        self.template_section = CollapsibleSection("Start From Existing Block", expanded=False)
        self.template_section.set_dark_mode(self._dark_mode)
        tmpl_layout = QVBoxLayout(self.template_section.body)
        tmpl_layout.setContentsMargins(2, 6, 2, 4)
        tmpl_layout.setSpacing(6)

        self.template_search_edit = QLineEdit()
        self.template_search_edit.setPlaceholderText("Filter blocks (e.g. star, drunkard)…")
        self.template_search_edit.setClearButtonEnabled(True)
        self.template_search_edit.textChanged.connect(self._populate_template_combo)

        self.template_combo = QComboBox()
        self.load_template_btn = QPushButton("Load as Starting Point")
        self.load_template_btn.setToolTip(
            "Load the chosen block's seams and color slots into the canvas (Undoable)"
        )
        self.load_template_btn.clicked.connect(self._on_load_template_clicked)

        tmpl_layout.addWidget(self.template_search_edit)
        tmpl_layout.addWidget(self.template_combo)
        tmpl_layout.addWidget(self.load_template_btn)
        self._populate_template_combo()
        if not self._library_blocks:
            self.template_section.setVisible(False)
        right_col.addWidget(self.template_section)

        # 4. Import & Tracing (collapsed by default; auto-expands on tracing load)
        self.import_section = CollapsibleSection("Import & Tracing", expanded=False)
        self.import_section.set_dark_mode(self._dark_mode)
        extras_layout = QVBoxLayout(self.import_section.body)
        extras_layout.setContentsMargins(2, 6, 2, 4)
        extras_layout.setSpacing(6)

        self.import_svg_btn = QPushButton("Import SVG…")
        self.import_svg_btn.clicked.connect(self._on_import_svg)

        ref_btn_row = QHBoxLayout()
        self.load_ref_btn = QPushButton("Tracing Image…")
        self.load_ref_btn.clicked.connect(self._on_load_reference_image)
        self.clear_ref_btn = QPushButton("Clear")
        self.clear_ref_btn.setEnabled(False)
        self.clear_ref_btn.clicked.connect(self._on_clear_reference_image)
        ref_btn_row.addWidget(self.load_ref_btn, 1)
        ref_btn_row.addWidget(self.clear_ref_btn)

        ref_op_row = QHBoxLayout()
        self.ref_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.ref_opacity_slider.setRange(0, 100)
        self.ref_opacity_slider.setValue(55)
        self.ref_opacity_slider.setEnabled(False)
        self.ref_opacity_slider.valueChanged.connect(self._on_ref_opacity_changed)
        ref_op_row.addWidget(QLabel("Opacity:"))
        ref_op_row.addWidget(self.ref_opacity_slider, 1)

        extras_layout.addWidget(self.import_svg_btn)
        extras_layout.addLayout(ref_btn_row)
        extras_layout.addLayout(ref_op_row)
        right_col.addWidget(self.import_section)
        right_col.addStretch(1)

        inspector_scroll.setWidget(inspector_host)

        # ---- Main Workspace Row (Tool Rail | Canvas | Inspector) ----
        workspace_row = QHBoxLayout()
        workspace_row.setContentsMargins(0, 0, 0, 0)
        workspace_row.setSpacing(0)
        workspace_row.addWidget(tool_rail)
        workspace_row.addWidget(self.canvas, 1)
        workspace_row.addWidget(inspector_scroll)

        # ---- Bottom Studio Status Bar & Action Footer ----
        footer = QWidget()
        footer.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-top: 1px solid {palette.border};"
        )
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(10, 6, 10, 8)
        footer_layout.setSpacing(6)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        self.hint_label = QLabel(TOOL_HINTS[BlockEditorTool.DRAW_SEAM])
        self.hint_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
        self.zoom_label = QLabel("Zoom: 100%")
        self.zoom_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
        status_row.addWidget(self.hint_label, 1)
        status_row.addWidget(self.zoom_label)
        footer_layout.addLayout(status_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self._save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer_layout.addWidget(buttons)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(options_bar)
        root.addLayout(workspace_row, 1)
        root.addWidget(footer)

        # Shortcuts (single-letter/digit shortcuts guarded against text inputs!)
        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self._on_undo)
        QShortcut(QKeySequence.StandardKey.Redo, self, activated=self._on_redo)
        QShortcut(QKeySequence("Ctrl+0"), self, activated=self.canvas.fit_view)
        QShortcut(QKeySequence("Ctrl++"), self, activated=self.canvas.zoom_in)
        QShortcut(QKeySequence("Ctrl+="), self, activated=self.canvas.zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self, activated=self.canvas.zoom_out)
        QShortcut(QKeySequence("S"), self, activated=lambda: self._select_tool_btn(self.btn_draw))
        QShortcut(QKeySequence("C"), self, activated=lambda: self._select_tool_btn(self.btn_curve))
        QShortcut(QKeySequence("U"), self, activated=lambda: self._select_tool_btn(self.btn_stamp))
        QShortcut(QKeySequence("P"), self, activated=lambda: self._select_tool_btn(self.btn_paint))
        QShortcut(QKeySequence("E"), self, activated=lambda: self._select_tool_btn(self.btn_erase))
        QShortcut(QKeySequence("R"), self, activated=self._on_cycle_stamp_rotation)
        for slot_num in range(1, len(DEFAULT_SLOT_COLORS) + 1):
            QShortcut(
                QKeySequence(str(slot_num)),
                self,
                activated=lambda s=slot_num: self._shortcut_select_slot(s),
            )

        self.canvas.state_changed.connect(self._sync_ui)
        self.canvas.status_hint_changed.connect(self.hint_label.setText)
        self.canvas.stamp_rotation_changed.connect(self._sync_stamp_rot_combo)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.name_edit.textChanged.connect(self._sync_ui)

        self._refresh_slot_palette_ui()
        self._update_contextual_options(BlockEditorTool.DRAW_SEAM)
        self._sync_ui()

    def _is_typing_in_input(self) -> bool:
        return self.name_edit.hasFocus() or self.template_search_edit.hasFocus()

    def _make_tool_btn(
        self,
        icon_name: str,
        tooltip: str,
        tool: BlockEditorTool,
    ) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setCheckable(True)
        btn.setIcon(render_ui_icon(icon_name, size=18, dark_mode=self._dark_mode))
        btn.setIconSize(QSize(18, 18))
        btn.setFixedSize(34, 32)
        btn.setToolTip(tooltip)
        btn.clicked.connect(lambda _c=False, t=tool: self.set_tool(t))
        self._tool_group.addButton(btn)
        return btn

    def _make_icon_action_btn(self, icon_name: str, tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setIcon(render_ui_icon(icon_name, size=16, dark_mode=self._dark_mode))
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 26)
        btn.setToolTip(tooltip)
        return btn

    def _select_tool_btn(self, btn: QPushButton) -> None:
        if self._is_typing_in_input():
            return
        btn.click()

    def _shortcut_select_slot(self, slot: int) -> None:
        if self._is_typing_in_input():
            return
        if 1 <= slot <= len(self.slot_buttons):
            self.slot_buttons[slot - 1].setChecked(True)
        self._set_active_slot(slot)

    def _on_zoom_changed(self, factor: float) -> None:
        self.zoom_label.setText(f"Zoom: {round(factor * 100.0)}%")

    def _update_contextual_options(self, tool: BlockEditorTool) -> None:
        self.tool_badge.setText(BLOCK_TOOL_TITLES[tool])
        show_grid = tool in (
            BlockEditorTool.DRAW_SEAM,
            BlockEditorTool.DRAW_CURVE,
            BlockEditorTool.STAMP_UNIT,
        )
        show_snap_opts = tool in (BlockEditorTool.DRAW_SEAM, BlockEditorTool.DRAW_CURVE)
        show_stamp = tool == BlockEditorTool.STAMP_UNIT
        show_slots = tool == BlockEditorTool.PAINT_SLOT
        show_sym = tool != BlockEditorTool.ERASE_SEAM
        show_erase_hint = tool == BlockEditorTool.ERASE_SEAM

        self._lbl_grid.setVisible(show_grid)
        self.grid_combo.setVisible(show_grid)
        self.half_step_check.setVisible(show_snap_opts)
        self.freehand_check.setVisible(show_snap_opts)

        self._lbl_unit.setVisible(show_stamp)
        self.subunit_combo.setVisible(show_stamp)
        self.stamp_rot_combo.setVisible(show_stamp)
        self.btn_rot_stamp.setVisible(show_stamp)

        self._lbl_slot.setVisible(show_slots)
        for sbtn in self.slot_buttons:
            sbtn.setVisible(show_slots)
        self.btn_pick_slot_fabric.setVisible(show_slots)

        self._lbl_sym.setVisible(show_sym)
        self.symmetry_combo.setVisible(show_sym)
        self._erase_inline_label.setVisible(show_erase_hint)

    def set_tool(self, tool: BlockEditorTool) -> None:
        self.canvas.cancel_active_interaction()
        self.canvas.tool = tool
        self.hint_label.setText(TOOL_HINTS[tool])
        self._update_contextual_options(tool)
        btn_map = {
            BlockEditorTool.DRAW_SEAM: self.btn_draw,
            BlockEditorTool.DRAW_CURVE: self.btn_curve,
            BlockEditorTool.STAMP_UNIT: self.btn_stamp,
            BlockEditorTool.PAINT_SLOT: self.btn_paint,
            BlockEditorTool.ERASE_SEAM: self.btn_erase,
        }
        target_btn = btn_map.get(tool)
        if target_btn is not None and not target_btn.isChecked():
            target_btn.setChecked(True)

    def _set_active_slot(self, slot: int) -> None:
        self.canvas.active_color_slot = slot
        self._refresh_slot_palette_ui()
        self.set_tool(BlockEditorTool.PAINT_SLOT)

    def slot_fabric(self, slot: int) -> Fabric | None:
        return self._slot_fabrics.get(slot)

    def set_slot_fabric(self, slot: int, fabric: Fabric) -> None:
        """Assign a Library Fabric or Sketch Color to a block slot and update previews."""
        self._slot_fabrics[slot] = fabric
        self._refresh_slot_palette_ui()
        self.canvas.rebuild_scene()
        self.repeat_preview.update()

    def pick_slot_fabric(self, slot: int) -> bool:
        """Open the shared Fabrics | Colors picker for the given slot."""
        current = self._slot_fabrics.get(slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._library_fabrics,
            current_fabric=current,
            current_color_hex=(
                current.color_hex
                if current is not None
                else DEFAULT_SLOT_COLORS[(slot - 1) % len(DEFAULT_SLOT_COLORS)]
            ),
            stash_ids=self._stash_ids,
            title=f"Slot {slot} — Choose Fabric or Sketch Color",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        chosen = dlg.selected_fabric()
        if chosen is None:
            return False
        self.set_slot_fabric(slot, chosen)
        if 1 <= slot <= len(self.slot_buttons):
            self.slot_buttons[slot - 1].setChecked(True)
            self.canvas.active_color_slot = slot
            self._refresh_slot_palette_ui()
        return True

    def _on_match_active_slot_fabric(self) -> None:
        slot = self.canvas.active_color_slot
        cur = self._slot_fabrics.get(slot)
        if cur is None or not self._library_fabrics:
            return
        dlg = MatchClosestFabricsDialog(
            target_color_hex=cur.color_hex,
            target_label=f"Slot {slot}: {cur.name}",
            library_fabrics=self._library_fabrics,
            stash_ids=self._stash_ids,
            exclude_name=None if is_sketch_fabric(cur) else cur.name,
            accept_button_text=f"Assign to Slot {slot}",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            matched = dlg.selected_fabric()
            if matched is not None:
                self.set_slot_fabric(slot, matched)

    def _on_reset_slot_fabrics(self) -> None:
        default_slot_names = ("Indigo", "Snow", "Ochre", "Sage", "Terracotta", "Slate")
        for slot_num, hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1):
            self._slot_fabrics[slot_num] = make_sketch_fabric(
                hex_col,
                default_slot_names[(slot_num - 1) % len(default_slot_names)],
            )
        self._refresh_slot_palette_ui()
        self.canvas.rebuild_scene()
        self.repeat_preview.update()

    def _refresh_slot_palette_ui(self) -> None:
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        for slot_num, sbtn in enumerate(self.slot_buttons, start=1):
            fab = self._slot_fabrics.get(slot_num)
            hex_col = (
                fab.color_hex
                if fab is not None
                else DEFAULT_SLOT_COLORS[(slot_num - 1) % len(DEFAULT_SLOT_COLORS)]
            )
            label = fab.name if fab is not None else f"Slot {slot_num}"
            text_color = "#111827" if QColor(hex_col).lightness() > 150 else "#FFFFFF"
            sbtn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; color: {text_color}; "
                f"padding: 0px; border: 1px solid {palette.border_strong}; "
                "border-radius: 3px; font-weight: 600; } "
                f"QPushButton:checked {{ border: 2.5px solid {palette.accent}; }}"
            )
            sbtn.setToolTip(
                f"Slot {slot_num}: {label} (Key {slot_num}) — right-click to change fabric/color"
            )
            row_btn = self._slot_row_buttons.get(slot_num)
            if row_btn is not None and fab is not None:
                row_btn.setIcon(render_fabric_icon(fab, 18))
                short = label if len(label) <= 22 else f"{label[:21]}…"
                suffix = " (sketch)" if is_sketch_fabric(fab) else ""
                row_btn.setText(f"Slot {slot_num}: {short}{suffix}")

        active_fab = self._slot_fabrics.get(self.canvas.active_color_slot)
        if active_fab is not None:
            self.btn_pick_slot_fabric.setIcon(render_fabric_icon(active_fab, 16))
            short = (
                active_fab.name
                if len(active_fab.name) <= 18
                else f"{active_fab.name[:17]}…"
            )
            self.btn_pick_slot_fabric.setText(f"{short} ▾")

    def _populate_template_combo(self) -> None:
        query = self.template_search_edit.text().strip().lower()
        self.template_combo.clear()
        self.template_combo.addItem("— Blank Canvas —", None)
        for blk in self._library_blocks:
            if query and query not in blk.name.lower():
                continue
            self.template_combo.addItem(render_block_icon(blk, 20), blk.name, blk)

    def load_template_block(self, block: Block | None) -> bool:
        """Load an existing library block as an Undoable starting point (or reset to blank)."""
        self.canvas.cancel_active_interaction()
        if block is None:
            self.state.clear()
            self.canvas.rebuild_scene()
            self._sync_ui()
            return True

        self.state.load_from_block(block, push_undo=True)
        # Never accidentally overwrite a built-in block when starting from a template
        if self._edit_source_id is None and not self.name_edit.text().strip():
            self.name_edit.setText(f"{block.name} Variant")
        self.suggested_size_spin.setValue(block.suggested_size_in or 0.0)
        self.min_size_spin.setValue(block.min_size_in or 0.0)
        idx = self.grid_combo.findData(self.state.grid_cols)
        if idx >= 0:
            self.grid_combo.blockSignals(True)
            self.grid_combo.setCurrentIndex(idx)
            self.grid_combo.blockSignals(False)
        self.canvas.rebuild_scene()
        self._sync_ui()
        return True

    def _on_load_template_clicked(self) -> None:
        data = self.template_combo.currentData()
        self.load_template_block(data if isinstance(data, Block) else None)

    def _on_preview_options_changed(self) -> None:
        count = int(self.preview_grid_combo.currentData() or 2)
        self.repeat_preview.set_repeat_count(count)
        self.repeat_preview.set_alternating_rotate(self.preview_alt_rotate_check.isChecked())

    def _on_grid_changed(self) -> None:
        size = int(self.grid_combo.currentData())
        self.state.grid_cols = size
        self.state.grid_rows = size
        self.canvas.rebuild_scene()

    def _on_half_step_toggled(self, checked: bool) -> None:
        self.canvas.half_step_snap = checked
        self.canvas.rebuild_scene()

    def _on_freehand_toggled(self, checked: bool) -> None:
        self.canvas.freehand_mode = checked
        self.canvas.rebuild_scene()

    def _on_rotate_block(self) -> None:
        self.state.rotate_block_90(ccw=False)
        self.canvas.rebuild_scene()
        self._sync_ui()

    def _on_flip_block(self, *, vertical: bool) -> None:
        self.state.flip_block(vertical=vertical)
        self.canvas.rebuild_scene()
        self._sync_ui()

    def load_reference_image(self, path: Path | str) -> bool:
        file_path = Path(path)
        if not file_path.is_file():
            return False
        self.canvas.set_reference_image(
            str(file_path), opacity=self.ref_opacity_slider.value() / 100.0
        )
        self.clear_ref_btn.setEnabled(True)
        self.ref_opacity_slider.setEnabled(True)
        self.import_section.set_expanded(True)
        return True

    def _on_load_reference_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Tracing Reference Image", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.load_reference_image(selected)

    def _on_clear_reference_image(self) -> None:
        self.canvas.set_reference_image(None)
        self.clear_ref_btn.setEnabled(False)
        self.ref_opacity_slider.setEnabled(False)

    def _on_ref_opacity_changed(self, value: int) -> None:
        self.canvas.set_reference_opacity(value / 100.0)

    def _on_symmetry_changed(self) -> None:
        mode = self.symmetry_combo.currentData()
        if isinstance(mode, SymmetryMode):
            self.state.symmetry = mode
        elif isinstance(mode, str):
            self.state.symmetry = SymmetryMode(mode)
        self.canvas.rebuild_scene()

    def _on_subunit_changed(self) -> None:
        kind = self.subunit_combo.currentData()
        if isinstance(kind, SubUnitKind):
            self.canvas.active_subunit = kind
            self.set_tool(BlockEditorTool.STAMP_UNIT)
        elif isinstance(kind, str):
            self.canvas.active_subunit = SubUnitKind(kind)
            self.set_tool(BlockEditorTool.STAMP_UNIT)

    def _on_stamp_rot_changed(self) -> None:
        self.canvas.stamp_rotation_deg = int(self.stamp_rot_combo.currentData())

    def _sync_stamp_rot_combo(self, deg: int) -> None:
        idx = self.stamp_rot_combo.findData(deg % 360)
        if idx >= 0:
            self.stamp_rot_combo.blockSignals(True)
            self.stamp_rot_combo.setCurrentIndex(idx)
            self.stamp_rot_combo.blockSignals(False)

    def _on_cycle_stamp_rotation(self) -> None:
        if self._is_typing_in_input():
            return
        new_rot = (self.canvas.stamp_rotation_deg + 90) % 360
        self.canvas.stamp_rotation_deg = new_rot
        self._sync_stamp_rot_combo(new_rot)
        if self.canvas._last_hover_norm is not None:
            self.canvas._update_hover_preview(self.canvas._last_hover_norm)

    def _on_undo(self) -> None:
        self.canvas.cancel_active_interaction()
        if self.state.undo():
            self.canvas.rebuild_scene()
            self._sync_ui()

    def _on_redo(self) -> None:
        self.canvas.cancel_active_interaction()
        if self.state.redo():
            self.canvas.rebuild_scene()
            self._sync_ui()

    def _on_clear(self) -> None:
        self.canvas.cancel_active_interaction()
        self.state.clear()
        self.canvas.rebuild_scene()
        self._sync_ui()

    def load_svg_file(self, path: Path | str) -> bool:
        try:
            imported = import_block_from_svg(path)
        except Exception as exc:
            QMessageBox.critical(self, "SVG Import Failed", f"Could not import SVG:\n{exc}")
            return False
        self.state.load_from_block(imported, push_undo=True)
        if not self.name_edit.text().strip():
            self.name_edit.setText(imported.name)
        self.canvas.rebuild_scene()
        self._sync_ui()
        return True

    def _on_import_svg(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Import Block from SVG",
            "",
            SVG_FILE_FILTER,
        )
        if selected:
            self.load_svg_file(selected)

    def _preview_block_for_sizing(self) -> Block:
        return self.state.to_block(name=self.name_edit.text().strip() or "Preview")

    def _on_auto_fill_sizes(self) -> None:
        blk = self._preview_block_for_sizing()
        min_in, sugg_in = blk.recommended_sizes_in()
        self.suggested_size_spin.blockSignals(True)
        self.min_size_spin.blockSignals(True)
        try:
            self.suggested_size_spin.setValue(sugg_in)
            self.min_size_spin.setValue(min_in)
        finally:
            self.suggested_size_spin.blockSignals(False)
            self.min_size_spin.blockSignals(False)
        self._update_sewability_readout()

    def _on_size_guide_changed(self) -> None:
        sugg = self.suggested_size_spin.value()
        min_s = self.min_size_spin.value()
        if sugg > 0.0 and min_s > sugg:
            self.min_size_spin.blockSignals(True)
            try:
                self.min_size_spin.setValue(sugg)
            finally:
                self.min_size_spin.blockSignals(False)
        self._update_sewability_readout()

    def _update_sewability_readout(self) -> None:
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        blk = self._preview_block_for_sizing()
        auto_min, auto_sugg = blk.recommended_sizes_in()
        sugg = self.suggested_size_spin.value()
        min_s = self.min_size_spin.value()
        ref_size = sugg if sugg > 0.0 else auto_sugg
        smallest_in = blk.smallest_piece_at_size_in(ref_size)
        is_tight = smallest_in < 0.75
        if is_tight:
            color = "#F59E0B" if self._dark_mode else "#B45309"
            note = "very small — consider a larger block size"
        else:
            color = palette.text_secondary
            note = "comfortable to piece"
        prefix = (
            f'At {ref_size:.1f}"'
            if sugg > 0.0
            else f'Auto guide ~{auto_sugg:.0f}" (min {auto_min:g}")'
        )
        if min_s > 0.0 and sugg > 0.0:
            min_piece = blk.smallest_piece_at_size_in(min_s)
            self.sewability_label.setText(
                f'{prefix}: smallest piece ≈ {smallest_in:.2f}" ({note}); '
                f'at min {min_s:g}": {min_piece:.2f}"'
            )
        else:
            self.sewability_label.setText(
                f'{prefix}: smallest piece ≈ {smallest_in:.2f}" ({note})'
            )
        self.sewability_label.setStyleSheet(f"color: {color}; font-size: 11px;")

    def _sync_ui(self) -> None:
        self.btn_undo.setEnabled(self.state.can_undo)
        self.btn_redo.setEnabled(self.state.can_redo)
        slots = sorted({p.color_slot for p in self.state.patches})
        self.stats_label.setText(
            f"Patches: {len(self.state.patches)}  •  Color Slots: {len(slots)}"
        )
        self._update_sewability_readout()
        if self._save_btn is not None:
            self._save_btn.setEnabled(
                bool(self.name_edit.text().strip()) and bool(self.state.patches)
            )
        self.repeat_preview.update()

    def build_block(self) -> Block:
        blk = self.state.to_block(
            name=self.name_edit.text().strip(),
            source_library_id=self._edit_source_id,
        )
        sugg = self.suggested_size_spin.value()
        min_s = self.min_size_spin.value()
        blk.suggested_size_in = sugg if sugg > 0.0 else None
        blk.min_size_in = min_s if min_s > 0.0 else None
        if (
            blk.suggested_size_in is not None
            and blk.min_size_in is not None
            and blk.min_size_in > blk.suggested_size_in
        ):
            blk.min_size_in = blk.suggested_size_in
        return blk
