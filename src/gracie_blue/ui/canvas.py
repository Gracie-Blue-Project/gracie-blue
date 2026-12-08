from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QWidget,
)

from gracie_blue.geometry import (
    GridGeometry,
    build_border_pieces,
    build_quilting_paths,
    build_sashing_pieces,
    build_shaped_outer_silhouette,
    create_grid_geometry,
    document_outer_silhouette_in,
    is_fabric_only_grid,
    is_modular_grid,
    map_patch_to_cell,
    polygon_interior_point,
    smooth_closed_polygon,
    snap_modular_block_position,
    snap_modular_block_size,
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
    item_bounds_in,
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
    selection_bounds_in,
)
from gracie_blue.operations.units import format_length
from gracie_blue.ui.textures import (
    build_fabric_brush,
    load_swatch_pixmap,
    polygon_bounds_center,
)

SCENE_UNITS_PER_INCH = 24.0
MIN_ZOOM = 0.1
MAX_ZOOM = 20.0


class CanvasTool(StrEnum):
    PLACE_BLOCK = "place_block"
    ROTATE = "rotate"
    RECOLOR = "recolor"
    CLEAR_CELL = "clear_cell"
    SELECT_CELLS = "select_cells"
    DRAW_FREEFORM = "draw_freeform"
    EYEDROPPER = "eyedropper"
    PAN = "pan"
    MEASURE = "measure"


@dataclass(frozen=True)
class CanvasMeasurement:
    """Two-point ruler measurement in quilt inches."""

    start_in: Point
    end_in: Point
    distance_in: float
    dx_in: float
    dy_in: float
    angle_deg: float


class PatchGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a single quilt patch polygon."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        cell_key: str,
        patch_index: int,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.cell_key = cell_key
        self.patch_index = patch_index


class BorderGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a border edge strip, pieced unit, or cornerstone."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        region_kind: str,
        region_name: str,
        color_slot: int | None = None,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.region_kind = region_kind
        self.region_name = region_name
        self.color_slot = color_slot


class FreeformPolygonGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a freely placed appliqué/improv polygon."""

    def __init__(self, polygon: QPolygonF, *, layer_id: str, item_id: str) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.item_id = item_id


class FloatingBlockPatchGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing one patch of a floating block on a FreeformLayer."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        item_id: str,
        patch_index: int,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.item_id = item_id
        self.patch_index = patch_index


class FPPPieceGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a numbered Foundation Paper Piecing piece."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        section_id: str,
        piece_number: int,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.section_id = section_id
        self.piece_number = piece_number


class SashingGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a SquareGrid sashing strip or cornerstone."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        part: str,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.part = part  # "strip" | "cornerstone"


class QuiltCanvasView(QGraphicsView):
    """Interactive 2D quilt canvas with smooth zoom/pan and grid/patch hit-testing."""

    cell_clicked = Signal(str, object, object)  # cell_key, Qt.MouseButton, Qt.KeyboardModifiers
    cell_painted = Signal(str)  # cell_key painted during a fabric paint stroke
    paint_stroke_finished = Signal()
    patch_clicked = Signal(
        str, str, int, object, object
    )  # layer_id, cell_key, patch_index, button, modifiers
    border_clicked = Signal(
        str, str, str, object, object, object
    )  # layer_id, region_kind, region_name, color_slot, button, modifiers
    freeform_item_clicked = Signal(
        str, str, str, object, object, object
    )  # layer_id, item_kind ("polygon"|"block"), item_id, patch_index|None, button, modifiers
    fpp_piece_clicked = Signal(
        str, str, int, object, object
    )  # layer_id, section_id, piece_number, button, modifiers
    sashing_clicked = Signal(
        str, str, object, object
    )  # layer_id, part ("strip"|"cornerstone"), button, modifiers
    freeform_item_selected = Signal(str, str, str)  # layer_id, item_kind, item_id (empty = none)
    freeform_multi_selection_changed = Signal(list)  # list[tuple[str, str, str]]
    freeform_item_transformed = Signal(
        str, str, str, float, float, float, float
    )  # layer_id, item_kind, item_id, x_in, y_in, scale, rotation_deg
    freeform_group_moved = Signal(str, object)  # layer_id, list[tuple[str, str, float, float]]
    freeform_polygon_points_changed = Signal(str, str, list)  # layer_id, poly_id, list[Point]
    freeform_node_edit_toggled = Signal(bool)
    freeform_drag_finished = Signal()
    freeform_item_delete_requested = Signal(str, str, str)  # layer_id, item_kind, item_id
    freeform_multi_delete_requested = Signal(str, list)  # layer_id, list[tuple[str, str]]
    canvas_point_clicked = Signal(
        float, float, object, object
    )  # x_in, y_in, button, modifiers
    canvas_context_menu_requested = Signal(object, object)  # QPoint global_pos, dict hit_info
    freeform_polygon_finished = Signal(list)  # list[Point] in quilt inches
    cursor_moved_in = Signal(float, float, str)  # x_in, y_in, cell_key (or "")
    zoom_changed = Signal(float)
    selection_changed = Signal(list)  # list[str] selected cell keys
    eyedropper_sampled = Signal(str, str)  # fabric_key (or ""), block_key (or "")
    eyedropper_block_coloring_sampled = Signal(
        str, object
    )  # block_key, dict[int, str] (slot -> fabric_key)
    measurement_changed = Signal(object)  # CanvasMeasurement | None
    viewport_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self._document: QuiltDocument | None = None
        self._active_layer_id: str | None = None
        self._active_geometry: GridGeometry | None = None
        self._active_tool: CanvasTool = CanvasTool.PLACE_BLOCK
        self._show_grid_lines: bool = True
        self._grayscale_mode: bool = False
        self._show_seam_lines: bool = True

        self._space_pressed: bool = False
        self._is_panning: bool = False
        self._pan_start_pos: QPoint = QPoint()
        self._pending_fit: bool = False

        self._hover_item: QGraphicsPolygonItem | None = None
        self._patch_items: list[PatchGraphicsItem] = []
        self._border_items: list[BorderGraphicsItem] = []
        self._freeform_items: list[
            FreeformPolygonGraphicsItem | FloatingBlockPatchGraphicsItem
        ] = []
        self._fpp_items: list[FPPPieceGraphicsItem] = []
        self._sashing_items: list[SashingGraphicsItem] = []
        self._reference_items: list[QGraphicsPixmapItem] = []
        self._quilting_items: list[QGraphicsPathItem] = []
        self._selected_cells: list[str] = []
        self._selection_items: list[QGraphicsPolygonItem] = []
        self._select_anchor_cell: str | None = None
        self._is_selecting_cells: bool = False
        self._is_painting_cells: bool = False
        self._last_painted_cell: str | None = None
        self._paint_stroke_any: bool = False
        self._paint_drag_on_recolor: bool = True
        self._polygon_block_placement_active: bool = False
        self._polygon_draw_mode: bool = False
        self._draft_polygon_smooth: bool = False
        self._draft_polygon_pts: list[Point] = []
        self._draft_preview_items: list[object] = []

        # Selected freeform/modular item(s) & direct-manipulation handle state
        self._selected_freeform: tuple[str, str, str] | None = None
        self._selected_freeform_items: list[tuple[str, str, str]] = []
        self._freeform_overlay_items: list[object] = []
        self._freeform_handles_in: dict[str, Point] = {}
        self._ff_drag_mode: str | None = None  # "move" | "group_move" | "scale" | "rotate" | "node"
        self._ff_drag_start_in: Point = (0.0, 0.0)
        self._ff_drag_orig: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 0.0)
        self._ff_group_drag_origins: list[tuple[str, str, float, float]] = []
        self._ff_group_drag_bounds: RectBounds | None = None
        self._ff_node_edit_mode: bool = False
        self._ff_drag_node_index: int | None = None
        self._is_marquee_selecting: bool = False
        self._marquee_start_in: Point = (0.0, 0.0)
        self._marquee_end_in: Point = (0.0, 0.0)
        self._marquee_rect_item: QGraphicsRectItem | None = None
        self._fpp_last_scale: float = 1.0
        self._snap_guides_enabled: bool = True
        self._snap_guide_items: list[QGraphicsLineItem] = []
        self._is_measuring: bool = False
        self._measure_start_in: Point | None = None
        self._measure_end_in: Point | None = None
        self._measure_overlay_items: list[object] = []
        self._active_snap_guides: list[tuple[str, float]] = []

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setBackgroundBrush(QBrush(QColor("#D8DCE3")))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.horizontalScrollBar().valueChanged.connect(
            lambda _val=0: self.viewport_changed.emit()
        )
        self.verticalScrollBar().valueChanged.connect(
            lambda _val=0: self.viewport_changed.emit()
        )

    # ------------------------------------------------------------------
    # Properties & document binding
    # ------------------------------------------------------------------

    @property
    def document(self) -> QuiltDocument | None:
        return self._document

    @property
    def active_layer_id(self) -> str | None:
        return self._active_layer_id

    @property
    def active_tool(self) -> CanvasTool:
        return self._active_tool

    @property
    def show_grid_lines(self) -> bool:
        return self._show_grid_lines

    @property
    def grayscale_mode(self) -> bool:
        return self._grayscale_mode

    @property
    def show_seam_lines(self) -> bool:
        return self._show_seam_lines

    def set_grayscale_mode(self, enabled: bool) -> None:
        if self._grayscale_mode != enabled:
            self._grayscale_mode = enabled
            self.rebuild_scene()

    def set_show_seam_lines(self, visible: bool) -> None:
        if self._show_seam_lines != visible:
            self._show_seam_lines = visible
            self.rebuild_scene()

    def set_canvas_surround_color(self, color_hex: str) -> None:
        """Update the neutral viewport surround behind the quilt canvas."""
        self.setBackgroundBrush(QBrush(QColor(color_hex)))

    @property
    def snap_guides_enabled(self) -> bool:
        return self._snap_guides_enabled

    def set_snap_guides_enabled(self, enabled: bool) -> None:
        self._snap_guides_enabled = bool(enabled)
        if not self._snap_guides_enabled:
            self._clear_snap_guides()

    def active_snap_guides(self) -> list[tuple[str, float]]:
        """Return currently displayed alignment snap guides as ('v'|'h', pos_in)."""
        return list(self._active_snap_guides)

    def _clear_snap_guides(self) -> None:
        for item in self._snap_guide_items:
            if item.scene() is self._scene:
                self._scene.removeItem(item)
        self._snap_guide_items.clear()
        self._active_snap_guides.clear()

    def _apply_alignment_snap(
        self,
        new_x: float,
        new_y: float,
        *,
        exclude_item_id: str,
        tolerance_in: float = 0.6,
    ) -> tuple[float, float]:
        doc = self._document
        if doc is None or not self._snap_guides_enabled:
            self._clear_snap_guides()
            return (new_x, new_y)

        x_targets: list[float] = [0.0, doc.width_in / 2.0, doc.width_in]
        y_targets: list[float] = [0.0, doc.height_in / 2.0, doc.height_in]
        for layer in doc.layers:
            if not layer.visible:
                continue
            if isinstance(layer, FreeformLayer):
                for poly in layer.polygons:
                    if poly.id != exclude_item_id:
                        x_targets.append(poly.x_in)
                        y_targets.append(poly.y_in)
                for fb in layer.blocks:
                    if fb.id != exclude_item_id:
                        x_targets.append(fb.x_in)
                        y_targets.append(fb.y_in)
            elif isinstance(layer, FPPLayer):
                for sec in layer.sections:
                    x_targets.append(sec.x_in + sec.width_in / 2.0)
                    y_targets.append(sec.y_in + sec.height_in / 2.0)

        snapped_x = new_x
        snapped_y = new_y
        guides: list[tuple[str, float]] = []

        best_x = min(x_targets, key=lambda t: abs(new_x - t))
        if abs(new_x - best_x) <= tolerance_in:
            snapped_x = best_x
            guides.append(("v", best_x))

        best_y = min(y_targets, key=lambda t: abs(new_y - t))
        if abs(new_y - best_y) <= tolerance_in:
            snapped_y = best_y
            guides.append(("h", best_y))

        self._render_snap_guides(guides)
        return (snapped_x, snapped_y)

    def _render_snap_guides(self, guides: list[tuple[str, float]]) -> None:
        self._clear_snap_guides()
        doc = self._document
        if doc is None or not guides:
            return
        self._active_snap_guides = list(guides)
        pen = QPen(QColor("#EC4899"), 1.5, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        w = doc.width_in * SCENE_UNITS_PER_INCH
        h = doc.height_in * SCENE_UNITS_PER_INCH
        for axis, pos_in in guides:
            coord = pos_in * SCENE_UNITS_PER_INCH
            if axis == "v":
                line = QGraphicsLineItem(coord, -12.0, coord, h + 12.0)
            else:
                line = QGraphicsLineItem(-12.0, coord, w + 12.0, coord)
            line.setPen(pen)
            line.setZValue(995.0)
            self._scene.addItem(line)
            self._snap_guide_items.append(line)

    def set_tool(self, tool: CanvasTool) -> None:
        self._active_tool = tool
        if tool != CanvasTool.DRAW_FREEFORM:
            self.cancel_draft_polygon()
        if tool != CanvasTool.MEASURE and self._measure_start_in is not None:
            self.clear_measurement()
        if tool != CanvasTool.SELECT_CELLS and self._ff_node_edit_mode:
            self.set_freeform_node_edit_mode(False)
        self._clear_hover()
        self._update_cursor()

    def current_measurement(self) -> CanvasMeasurement | None:
        """Return the active two-point measurement, or None if cleared."""
        if self._measure_start_in is None or self._measure_end_in is None:
            return None
        x0, y0 = self._measure_start_in
        x1, y1 = self._measure_end_in
        dx = x1 - x0
        dy = y1 - y0
        dist = math.hypot(dx, dy)
        angle = math.degrees(math.atan2(-dy, dx)) % 360.0
        return CanvasMeasurement(
            start_in=(x0, y0),
            end_in=(x1, y1),
            distance_in=dist,
            dx_in=abs(dx),
            dy_in=abs(dy),
            angle_deg=angle,
        )

    def measure_between(self, start_in: Point, end_in: Point) -> CanvasMeasurement:
        """Programmatically set a two-point measurement on the canvas."""
        self._measure_start_in = (float(start_in[0]), float(start_in[1]))
        self._measure_end_in = (float(end_in[0]), float(end_in[1]))
        self._rebuild_measurement_overlay()
        m = self.current_measurement()
        assert m is not None
        self.measurement_changed.emit(m)
        return m

    def clear_measurement(self) -> None:
        """Remove any active tape-measure overlay from the canvas."""
        self._is_measuring = False
        self._measure_start_in = None
        self._measure_end_in = None
        self._rebuild_measurement_overlay()
        self.measurement_changed.emit(None)

    def _clear_measurement_overlay_items(self) -> None:
        for item in self._measure_overlay_items:
            if item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._measure_overlay_items.clear()

    def _rebuild_measurement_overlay(self) -> None:
        self._clear_measurement_overlay_items()
        m = self.current_measurement()
        if m is None:
            return
        p0 = self.inches_to_scene(*m.start_in)
        p1 = self.inches_to_scene(*m.end_in)

        # Crisp high-contrast halo + amber tape line
        halo_pen = QPen(QColor(255, 255, 255, 210), 4.0)
        halo_pen.setCosmetic(True)
        halo_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        halo = QGraphicsLineItem(p0.x(), p0.y(), p1.x(), p1.y())
        halo.setPen(halo_pen)
        halo.setZValue(1005.0)
        self._scene.addItem(halo)
        self._measure_overlay_items.append(halo)

        line_pen = QPen(QColor("#D97706"), 2.0, Qt.PenStyle.DashLine)
        line_pen.setDashPattern([6.0, 4.0])
        line_pen.setCosmetic(True)
        line = QGraphicsLineItem(p0.x(), p0.y(), p1.x(), p1.y())
        line.setPen(line_pen)
        line.setZValue(1006.0)
        self._scene.addItem(line)
        self._measure_overlay_items.append(line)

        # Endpoint pins (screen-size invariant)
        pin_pen = QPen(QColor("#111827"), 1.3)
        pin_brush = QBrush(QColor("#FBBF24"))
        for pt in (p0, p1):
            pin = QGraphicsEllipseItem(-4.0, -4.0, 8.0, 8.0)
            pin.setPos(pt)
            pin.setPen(pin_pen)
            pin.setBrush(pin_brush)
            pin.setFlag(pin.GraphicsItemFlag.ItemIgnoresTransformations, True)
            pin.setZValue(1007.0)
            self._scene.addItem(pin)
            self._measure_overlay_items.append(pin)

        # Floating distance badge at midpoint (screen-size invariant)
        units = self._document.display_units if self._document is not None else "in"
        label_text = format_length(m.distance_in, units)
        mid = QPointF((p0.x() + p1.x()) * 0.5, (p0.y() + p1.y()) * 0.5)

        txt = QGraphicsSimpleTextItem(label_text)
        font = QFont("Sans Serif", 9)
        font.setBold(True)
        txt.setFont(font)
        txt.setBrush(QBrush(QColor("#FFFFFF")))
        br = txt.boundingRect()
        pad_x, pad_y = 6.0, 3.0
        pill = QGraphicsRectItem(
            -br.width() * 0.5 - pad_x,
            -br.height() - 10.0 - pad_y,
            br.width() + pad_x * 2.0,
            br.height() + pad_y * 2.0,
        )
        pill.setPos(mid)
        pill.setBrush(QBrush(QColor(17, 24, 39, 225)))
        pill.setPen(QPen(QColor("#FBBF24"), 1.2))
        pill.setFlag(pill.GraphicsItemFlag.ItemIgnoresTransformations, True)
        pill.setZValue(1008.0)
        self._scene.addItem(pill)
        self._measure_overlay_items.append(pill)

        txt.setParentItem(pill)
        txt.setPos(-br.width() * 0.5, -br.height() - 10.0)

    @staticmethod
    def _constrain_measure_point(
        start_in: Point,
        raw_end_in: Point,
        modifiers: Qt.KeyboardModifiers,
    ) -> Point:
        if not bool(modifiers & Qt.KeyboardModifier.ShiftModifier):
            return raw_end_in
        dx = raw_end_in[0] - start_in[0]
        dy = raw_end_in[1] - start_in[1]
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return raw_end_in
        ang = math.atan2(dy, dx)
        snapped = round(ang / (math.pi / 4.0)) * (math.pi / 4.0)
        return (start_in[0] + dist * math.cos(snapped), start_in[1] + dist * math.sin(snapped))

    def set_paint_drag_on_recolor(self, enabled: bool) -> None:
        """Enable click-and-drag fabric painting with RECOLOR tool (typically Patch scope)."""
        self._paint_drag_on_recolor = enabled

    def set_polygon_block_placement_active(self, enabled: bool) -> None:
        """Disable solid-fabric drag paint when placing matching pieced polygon blocks."""
        self._polygon_block_placement_active = bool(enabled)

    def _is_active_fabric_grid(self) -> bool:
        layer = self.active_grid_layer()
        return layer is not None and is_fabric_only_grid(layer.grid_spec.grid_type)

    def _should_start_paint_stroke(
        self,
        scene_pos: QPointF,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> bool:
        if (
            button != Qt.MouseButton.LeftButton
            or self._space_pressed
            or bool(modifiers & Qt.KeyboardModifier.AltModifier)
            or self._active_geometry is None
        ):
            return False
        layer = self.active_grid_layer()
        if layer is None or layer.locked or not is_fabric_only_grid(layer.grid_spec.grid_type):
            return False
        if self._active_tool == CanvasTool.PLACE_BLOCK:
            return not self._polygon_block_placement_active
        if self._active_tool == CanvasTool.RECOLOR:
            target = self._recolor_item_at_scene_pos(scene_pos)
            if self._paint_drag_on_recolor:
                return target is None or (
                    isinstance(target, PatchGraphicsItem) and target.layer_id == layer.id
                )
            return target is None
        return False

    def _paint_cell_at(self, x_in: float, y_in: float) -> None:
        if self._active_geometry is None:
            return
        cell_key = self._active_geometry.cell_at_point(x_in, y_in)
        if cell_key is not None and cell_key != self._last_painted_cell:
            self._last_painted_cell = cell_key
            self._paint_stroke_any = True
            self.cell_painted.emit(cell_key)

    def set_polygon_draw_mode(self, enabled: bool) -> None:
        self._polygon_draw_mode = enabled
        if not enabled:
            self.cancel_draft_polygon()

    def set_polygon_smooth_mode(self, enabled: bool) -> None:
        self._draft_polygon_smooth = bool(enabled)
        self._rebuild_draft_polygon_preview()

    def cancel_draft_polygon(self) -> None:
        self._draft_polygon_pts.clear()
        self._rebuild_draft_polygon_preview()

    def finish_draft_polygon(self) -> bool:
        if len(self._draft_polygon_pts) < 3:
            self.cancel_draft_polygon()
            return False
        pts = list(self._draft_polygon_pts)
        if self._draft_polygon_smooth:
            pts = smooth_closed_polygon(pts, subdivisions=6)
        self._draft_polygon_pts.clear()
        self._rebuild_draft_polygon_preview()
        self.freeform_polygon_finished.emit(pts)
        return True

    def _rebuild_draft_polygon_preview(self) -> None:
        for item in self._draft_preview_items:
            if hasattr(item, "scene") and item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._draft_preview_items.clear()
        if not self._draft_polygon_pts:
            return
        if self._draft_polygon_smooth and len(self._draft_polygon_pts) >= 3:
            smoothed = smooth_closed_polygon(self._draft_polygon_pts, subdivisions=6)
            curve_pen = QPen(QColor("#2563EB"), 2.0)
            curve_pen.setCosmetic(True)
            curve_item = QGraphicsPolygonItem(self._polygon_from_inches(smoothed))
            curve_item.setPen(curve_pen)
            curve_item.setBrush(QBrush(QColor(37, 99, 235, 34)))
            curve_item.setZValue(979.0)
            self._scene.addItem(curve_item)
            self._draft_preview_items.append(curve_item)
        line_pen = QPen(
            QColor("#93C5FD" if self._draft_polygon_smooth else "#2563EB"),
            1.4 if self._draft_polygon_smooth else 2.0,
            Qt.PenStyle.DashLine,
        )
        line_pen.setCosmetic(True)
        for i in range(len(self._draft_polygon_pts) - 1):
            p0 = self.inches_to_scene(*self._draft_polygon_pts[i])
            p1 = self.inches_to_scene(*self._draft_polygon_pts[i + 1])
            seg = QGraphicsLineItem(p0.x(), p0.y(), p1.x(), p1.y())
            seg.setPen(line_pen)
            seg.setZValue(980.0)
            self._scene.addItem(seg)
            self._draft_preview_items.append(seg)
        dot_pen = QPen(QColor("#1D4ED8"), 1.5)
        dot_pen.setCosmetic(True)
        dot_brush = QBrush(QColor("#FFFFFF"))
        for idx, pt in enumerate(self._draft_polygon_pts):
            sp = self.inches_to_scene(*pt)
            r = 5.0 if idx == 0 else 3.5
            dot = QGraphicsEllipseItem(sp.x() - r, sp.y() - r, r * 2, r * 2)
            dot.setPen(dot_pen)
            dot.setBrush(dot_brush)
            dot.setZValue(985.0)
            self._scene.addItem(dot)
            self._draft_preview_items.append(dot)

    def set_show_grid_lines(self, visible: bool) -> None:
        if self._show_grid_lines != visible:
            self._show_grid_lines = visible
            self.rebuild_scene()

    def set_document(
        self,
        document: QuiltDocument,
        *,
        active_layer_id: str | None = None,
        fit_view: bool = True,
    ) -> None:
        self._document = document
        if active_layer_id is not None:
            self._active_layer_id = active_layer_id
        else:
            first_grid = next(
                (layer.id for layer in reversed(document.layers) if isinstance(layer, GridLayer)),
                None,
            )
            self._active_layer_id = first_grid
        self.rebuild_scene()
        if fit_view:
            self.fit_quilt_in_view()

    def set_active_layer(self, layer_id: str | None) -> None:
        """Select the active layer for editing and grid guides without altering zoom/pan."""
        if self._active_layer_id != layer_id:
            self._active_layer_id = layer_id
            self._clear_hover()
            self.rebuild_scene()

    def active_grid_layer(self) -> GridLayer | None:
        if self._document is None or self._active_layer_id is None:
            return None
        try:
            layer = self._document.get_layer(self._active_layer_id)
        except KeyError:
            return None
        return layer if isinstance(layer, GridLayer) else None

    def patch_items(self) -> list[PatchGraphicsItem]:
        """Return currently rendered PatchGraphicsItems (useful for inspection/tests)."""
        return list(self._patch_items)

    def border_items(self) -> list[BorderGraphicsItem]:
        """Return currently rendered BorderGraphicsItems (useful for inspection/tests)."""
        return list(self._border_items)

    def freeform_items(
        self,
    ) -> list[FreeformPolygonGraphicsItem | FloatingBlockPatchGraphicsItem]:
        """Return currently rendered freeform polygons and floating block patches."""
        return list(self._freeform_items)

    def reference_items(self) -> list[QGraphicsPixmapItem]:
        """Return currently rendered ReferenceLayer pixmap items."""
        return list(self._reference_items)

    def fpp_items(self) -> list[FPPPieceGraphicsItem]:
        """Return currently rendered FPPPieceGraphicsItems."""
        return list(self._fpp_items)

    def sashing_items(self) -> list[SashingGraphicsItem]:
        """Return currently rendered SquareGrid SashingGraphicsItems."""
        return list(self._sashing_items)

    def quilting_overlay_items(self) -> list[QGraphicsPathItem]:
        """Return currently rendered non-destructive quilting stitch overlay items."""
        return list(self._quilting_items)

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

        # Stem + rotate handle above top center
        zoom = max(0.15, self.current_zoom())
        stem_len_in = max(1.2, 24.0 / (SCENE_UNITS_PER_INCH * zoom))
        rot_pt = (mid_x, min_y - stem_len_in)

        stem_pen = QPen(QColor("#2563EB"), 1.5)
        stem_pen.setCosmetic(True)
        p_top = self.inches_to_scene(mid_x, min_y)
        p_rot = self.inches_to_scene(*rot_pt)
        stem = QGraphicsLineItem(p_top.x(), p_top.y(), p_rot.x(), p_rot.y())
        stem.setPen(stem_pen)
        stem.setZValue(962.0)
        self._scene.addItem(stem)
        self._freeform_overlay_items.append(stem)

        # Corner scale handles + top rotate handle (fixed crisp screen size)
        handle_pen = QPen(QColor("#2563EB"), 1.8)
        handle_brush = QBrush(QColor("#FFFFFF"))
        corners = {
            "tl": (min_x, min_y),
            "tr": (max_x, min_y),
            "br": (max_x, max_y),
            "bl": (min_x, max_y),
        }
        for name, pt in corners.items():
            self._freeform_handles_in[name] = pt
            sp = self.inches_to_scene(*pt)
            h_item = QGraphicsRectItem(-5.0, -5.0, 10.0, 10.0)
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

    def _rebuild_selection_overlay(self) -> None:
        for item in self._selection_items:
            if item.scene() is self._scene:
                self._scene.removeItem(item)
        self._selection_items.clear()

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
        self._border_items.clear()
        self._freeform_items.clear()
        self._fpp_items.clear()
        self._sashing_items.clear()
        self._reference_items.clear()
        self._quilting_items.clear()
        self._selection_items.clear()
        self._freeform_overlay_items.clear()
        self._draft_preview_items.clear()
        self._snap_guide_items.clear()
        self._measure_overlay_items.clear()
        self._active_snap_guides.clear()
        self._active_geometry = None

        doc = self._document
        if doc is None:
            return

        quilt_w = doc.width_in * SCENE_UNITS_PER_INCH
        quilt_h = doc.height_in * SCENE_UNITS_PER_INCH
        pad = 12.0 * SCENE_UNITS_PER_INCH
        self._scene.setSceneRect(QRectF(-pad, -pad, quilt_w + 2 * pad, quilt_h + 2 * pad))

        # Subtle drop shadow & backing behind the quilt (shaped when outer border is non-straight)
        outer_sil = document_outer_silhouette_in(doc)
        if outer_sil is not None and len(outer_sil) >= 3:
            sil_qpoly = self._polygon_from_inches(outer_sil)
            shadow_poly = QGraphicsPolygonItem(sil_qpoly)
            shadow_poly.setPos(6.0, 6.0)
            shadow_poly.setBrush(QBrush(QColor(0, 0, 0, 38)))
            shadow_poly.setPen(Qt.PenStyle.NoPen)
            shadow_poly.setZValue(-20.0)
            self._scene.addItem(shadow_poly)

            backing_poly = QGraphicsPolygonItem(sil_qpoly)
            backing_poly.setBrush(QBrush(QColor("#FCFCFA")))
            backing_pen = QPen(QColor("#5C6370"), 1.5)
            backing_pen.setCosmetic(True)
            backing_poly.setPen(backing_pen)
            backing_poly.setZValue(-10.0)
            self._scene.addItem(backing_poly)
        else:
            shadow = QGraphicsRectItem(QRectF(6.0, 6.0, quilt_w, quilt_h))
            shadow.setBrush(QBrush(QColor(0, 0, 0, 38)))
            shadow.setPen(Qt.PenStyle.NoPen)
            shadow.setZValue(-20.0)
            self._scene.addItem(shadow)

            backing = QGraphicsRectItem(QRectF(0.0, 0.0, quilt_w, quilt_h))
            backing.setBrush(QBrush(QColor("#FCFCFA")))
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

    def _render_quilting_overlay(self, doc: QuiltDocument) -> None:
        spec = doc.quilting_overlay
        paths = build_quilting_paths(doc.width_in, doc.height_in, spec)
        if not paths:
            return
        thread_col = QColor(spec.thread_color_hex)
        if not thread_col.isValid():
            thread_col = QColor("#FFFFFF")
        pen = QPen(thread_col, 1.25, Qt.PenStyle.DashLine)
        pen.setDashPattern([4.0, 3.0])
        pen.setCosmetic(True)

        qpath = QPainterPath()
        for poly in paths:
            if len(poly) < 2:
                continue
            qpath.moveTo(self.inches_to_scene(*poly[0]))
            for pt in poly[1:]:
                qpath.lineTo(self.inches_to_scene(*pt))

        item = QGraphicsPathItem(qpath)
        item.setPen(pen)
        item.setBrush(Qt.BrushStyle.NoBrush)
        item.setOpacity(spec.opacity)
        item.setZValue(900.0)
        self._scene.addItem(item)
        self._quilting_items.append(item)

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
            return

        is_fast_square = layer.grid_spec.grid_type == "square" and clip_poly is None
        unit_patch_cache: dict[
            tuple[str, int, bool, bool], list[tuple[int, list[Point]]]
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
                if is_fast_square:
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

                    for pidx, norm_pts in transformed_patches:
                        if len(norm_pts) < 3:
                            continue
                        fabric_id = resolve_patch_fabric(doc, layer, cell_key, pidx)
                        fc = fussy_map.get(pidx) if fussy_map else None
                        if fc is not None:
                            patch_poly_in = [
                                (x0_in + u * cw_in, y0_in + v * ch_in) for u, v in norm_pts
                            ]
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
                else:
                    unclipped_poly_in = (
                        geom.unclipped_cell_polygon(cell_key)
                        if hasattr(geom, "unclipped_cell_polygon")
                        else cell_poly_in
                    )
                    for patch in block.patches:
                        patch_poly_in = map_patch_to_cell(
                            patch.points,
                            unclipped_poly_in,
                            rotation_deg=placement.rotation_deg,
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
                )
                item.setBrush(brush)
                item.setPen(seam_pen)
                item.setOpacity(layer.opacity)
                item.setZValue(z_base + 1.0)
                self._scene.addItem(item)
                self._border_items.append(item)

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
            item = FreeformPolygonGraphicsItem(
                self._polygon_from_inches(world_pts),
                layer_id=layer.id,
                item_id=poly.id,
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

    # ------------------------------------------------------------------
    # Zoom & pan
    # ------------------------------------------------------------------

    def current_zoom(self) -> float:
        return float(self.transform().m11())

    def set_zoom(self, zoom: float) -> None:
        clamped = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        current = self.current_zoom()
        if current <= 0:
            return
        factor = clamped / current
        self.scale(factor, factor)
        self._rebuild_freeform_selection_overlay()
        self.zoom_changed.emit(self.current_zoom())
        self.viewport_changed.emit()

    def zoom_in(self) -> None:
        self.set_zoom(self.current_zoom() * 1.2)

    def zoom_out(self) -> None:
        self.set_zoom(self.current_zoom() / 1.2)

    def fit_quilt_in_view(self) -> None:
        if self._document is None:
            return
        vp = self.viewport()
        if not self.isVisible() or vp.width() < 64 or vp.height() < 64:
            self._pending_fit = True
            self.resetTransform()
            self.zoom_changed.emit(self.current_zoom())
            return
        self._pending_fit = False
        quilt_w = self._document.width_in * SCENE_UNITS_PER_INCH
        quilt_h = self._document.height_in * SCENE_UNITS_PER_INCH
        margin = 1.5 * SCENE_UNITS_PER_INCH
        target = QRectF(-margin, -margin, quilt_w + 2 * margin, quilt_h + 2 * margin)
        self.fitInView(target, Qt.AspectRatioMode.KeepAspectRatio)
        self.zoom_changed.emit(self.current_zoom())
        self.viewport_changed.emit()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._pending_fit:
            self.fit_quilt_in_view()
        self.viewport_changed.emit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.viewport_changed.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        factor = 1.15 ** (delta / 120.0)
        self.set_zoom(self.current_zoom() * factor)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self._update_cursor()
            event.accept()
            return
        if self._ff_node_edit_mode and event.key() == Qt.Key.Key_Escape:
            self.set_freeform_node_edit_mode(False)
            event.accept()
            return
        if self._active_tool == CanvasTool.MEASURE and event.key() == Qt.Key.Key_Escape:
            if self._measure_start_in is not None:
                self.clear_measurement()
                event.accept()
                return
        if self._active_tool == CanvasTool.DRAW_FREEFORM and self._polygon_draw_mode:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.finish_draft_polygon()
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape:
                self.cancel_draft_polygon()
                event.accept()
                return
        if self._selected_freeform is not None and self._active_tool == CanvasTool.SELECT_CELLS:
            info = self._get_selected_freeform_model()
            if info is not None:
                layer, kind, item_id, cx, cy, scale, rot, _pts = info
                if not layer.locked:
                    if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                        if len(self._selected_freeform_items) > 1:
                            pairs = [(k, iid) for _lid, k, iid in self._selected_freeform_items]
                            self.freeform_multi_delete_requested.emit(layer.id, pairs)
                        else:
                            self.freeform_item_delete_requested.emit(layer.id, kind, item_id)
                        event.accept()
                        return
                    step = 1.0 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 0.25
                    dx, dy = 0.0, 0.0
                    if event.key() == Qt.Key.Key_Left:
                        dx = -step
                    elif event.key() == Qt.Key.Key_Right:
                        dx = step
                    elif event.key() == Qt.Key.Key_Up:
                        dy = -step
                    elif event.key() == Qt.Key.Key_Down:
                        dy = step
                    if dx != 0.0 or dy != 0.0:
                        if len(self._selected_freeform_items) > 1:
                            moved_updates: list[tuple[str, str, float, float]] = []
                            for _lid, k, iid in self._selected_freeform_items:
                                pos = self._get_item_xy(layer, k, iid)
                                if pos is not None:
                                    moved_updates.append((k, iid, pos[0] + dx, pos[1] + dy))
                            if moved_updates:
                                self.freeform_group_moved.emit(layer.id, moved_updates)
                                self.freeform_drag_finished.emit()
                        else:
                            self.freeform_item_transformed.emit(
                                layer.id, kind, item_id, cx + dx, cy + dy, scale, rot
                            )
                        event.accept()
                        return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = False
            if not self._is_panning:
                self._update_cursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    # ------------------------------------------------------------------
    # Mouse interaction & hit-testing
    # ------------------------------------------------------------------

    def _update_cursor(self) -> None:
        if self._is_panning:
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self._space_pressed or self._active_tool == CanvasTool.PAN:
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        elif self._active_tool in (
            CanvasTool.PLACE_BLOCK,
            CanvasTool.RECOLOR,
            CanvasTool.DRAW_FREEFORM,
            CanvasTool.EYEDROPPER,
            CanvasTool.MEASURE,
        ):
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)

    def _clear_hover(self) -> None:
        if self._hover_item is not None:
            self._hover_item.setVisible(False)

    def _recolor_item_at_scene_pos(
        self,
        scene_pos: QPointF,
    ) -> (
        PatchGraphicsItem
        | BorderGraphicsItem
        | FreeformPolygonGraphicsItem
        | FloatingBlockPatchGraphicsItem
        | FPPPieceGraphicsItem
        | SashingGraphicsItem
        | None
    ):
        items = self._scene.items(scene_pos)
        fallback: (
            PatchGraphicsItem
            | BorderGraphicsItem
            | FreeformPolygonGraphicsItem
            | FloatingBlockPatchGraphicsItem
            | FPPPieceGraphicsItem
            | SashingGraphicsItem
            | None
        ) = None
        for item in items:
            if isinstance(
                item,
                (
                    PatchGraphicsItem,
                    BorderGraphicsItem,
                    FreeformPolygonGraphicsItem,
                    FloatingBlockPatchGraphicsItem,
                    FPPPieceGraphicsItem,
                    SashingGraphicsItem,
                ),
            ):
                if item.layer_id == self._active_layer_id:
                    return item
                if fallback is None:
                    fallback = item
        return fallback

    def _update_hover(self, scene_pos: QPointF) -> str:
        x_in, y_in = self.scene_to_inches(scene_pos)
        cell_key = (
            self._active_geometry.cell_at_point(x_in, y_in)
            if self._active_geometry is not None
            else None
        )

        if self._hover_item is None:
            return cell_key or ""

        if self._active_tool in (CanvasTool.PAN, CanvasTool.MEASURE):
            self._hover_item.setVisible(False)
            return cell_key or ""

        if self._active_tool in (CanvasTool.RECOLOR, CanvasTool.EYEDROPPER):
            target_item = self._recolor_item_at_scene_pos(scene_pos)
            if target_item is not None:
                self._hover_item.setPolygon(target_item.polygon())
                self._hover_item.setVisible(True)
            elif (
                self._active_tool in (CanvasTool.RECOLOR, CanvasTool.EYEDROPPER)
                and self._is_active_fabric_grid()
                and cell_key is not None
                and self._active_geometry is not None
            ):
                poly_in = self._active_geometry.cell_polygon(cell_key)
                self._hover_item.setPolygon(self._polygon_from_inches(poly_in))
                self._hover_item.setVisible(True)
            else:
                self._hover_item.setVisible(False)
        elif cell_key is not None and self._active_geometry is not None:
            poly_in = self._active_geometry.cell_polygon(cell_key)
            self._hover_item.setPolygon(self._polygon_from_inches(poly_in))
            self._hover_item.setVisible(True)
        else:
            self._hover_item.setVisible(False)

        return cell_key or ""

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton
            and (self._space_pressed or self._active_tool == CanvasTool.PAN)
        ):
            self._is_panning = True
            self._pan_start_pos = event.position().toPoint()
            self._update_cursor()
            event.accept()
            return

        if self._active_tool == CanvasTool.MEASURE:
            if event.button() == Qt.MouseButton.RightButton:
                self.clear_measurement()
                event.accept()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                scene_pos = self.mapToScene(event.position().toPoint())
                pt_in = self.scene_to_inches(scene_pos)
                self._is_measuring = True
                self.measure_between(pt_in, pt_in)
                event.accept()
                return

        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and self._ff_node_edit_mode
            and event.button() == Qt.MouseButton.RightButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            x_in, y_in = self.scene_to_inches(scene_pos)
            handle = self._hit_freeform_handle(x_in, y_in)
            if handle is not None and handle.startswith("node:"):
                idx = int(handle.split(":", 1)[1])
                if self.delete_selected_polygon_vertex(idx):
                    event.accept()
                    return

        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and event.button() == Qt.MouseButton.RightButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            self._emit_select_context_menu(scene_pos, event.globalPosition().toPoint())
            event.accept()
            return

        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and event.button() == Qt.MouseButton.LeftButton
            and not bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            self._begin_select_press(scene_pos, event.modifiers())
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            scene_pos = self.mapToScene(event.position().toPoint())
            if self._should_start_paint_stroke(scene_pos, event.button(), event.modifiers()):
                self._is_painting_cells = True
                self._last_painted_cell = None
                self._paint_stroke_any = False
                x_in, y_in = self.scene_to_inches(scene_pos)
                self._paint_cell_at(x_in, y_in)
                event.accept()
                return

        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            scene_pos = self.mapToScene(event.position().toPoint())
            self._handle_canvas_click(scene_pos, event.button(), event.modifiers())
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_panning:
            current_pos = event.position().toPoint()
            delta = current_pos - self._pan_start_pos
            self._pan_start_pos = current_pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return

        scene_pos = self.mapToScene(event.position().toPoint())
        x_in, y_in = self.scene_to_inches(scene_pos)
        if self._is_measuring and self._measure_start_in is not None:
            end_in = self._constrain_measure_point(
                self._measure_start_in, (x_in, y_in), event.modifiers()
            )
            self.measure_between(self._measure_start_in, end_in)
            self.cursor_moved_in.emit(end_in[0], end_in[1], "")
            event.accept()
            return
        if self._ff_drag_mode is not None:
            self._update_freeform_drag(x_in, y_in, event.modifiers())
            event.accept()
            return
        if self._is_marquee_selecting:
            self._marquee_end_in = (x_in, y_in)
            self._update_marquee_overlay()
            self.cursor_moved_in.emit(x_in, y_in, "")
            event.accept()
            return
        if self._is_painting_cells:
            self._paint_cell_at(x_in, y_in)
            cell_key = self._update_hover(scene_pos)
            self.cursor_moved_in.emit(x_in, y_in, cell_key)
            event.accept()
            return
        if self._is_selecting_cells and self._select_anchor_cell is not None:
            if self._active_geometry is not None:
                cell_key = self._active_geometry.cell_at_point(x_in, y_in)
                if cell_key is not None:
                    self.set_selected_cells(
                        self._rect_cells_between(self._select_anchor_cell, cell_key)
                    )
        cell_key = self._update_hover(scene_pos)
        self.cursor_moved_in.emit(x_in, y_in, cell_key)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._is_measuring and event.button() == Qt.MouseButton.LeftButton:
            self._is_measuring = False
            event.accept()
            return
        if self._ff_drag_mode is not None and event.button() == Qt.MouseButton.LeftButton:
            self._ff_drag_mode = None
            self._ff_drag_node_index = None
            self._ff_group_drag_origins.clear()
            self._ff_group_drag_bounds = None
            self._clear_snap_guides()
            self._update_cursor()
            self.freeform_drag_finished.emit()
            event.accept()
            return
        if self._is_marquee_selecting and event.button() == Qt.MouseButton.LeftButton:
            self._is_marquee_selecting = False
            self._clear_marquee_overlay()
            x0, y0 = self._marquee_start_in
            x1, y1 = self._marquee_end_in
            if abs(x1 - x0) > 0.15 or abs(y1 - y0) > 0.15:
                marquee_rect = RectBounds(
                    min(x0, x1),
                    min(y0, y1),
                    abs(x1 - x0),
                    abs(y1 - y0),
                )
                self.select_items_in_rect(
                    marquee_rect,
                    additive=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
                )
            event.accept()
            return
        if self._is_painting_cells and event.button() == Qt.MouseButton.LeftButton:
            self._is_painting_cells = False
            self._last_painted_cell = None
            if self._paint_stroke_any:
                self._paint_stroke_any = False
                self.paint_stroke_finished.emit()
            event.accept()
            return
        if self._is_selecting_cells and event.button() == Qt.MouseButton.LeftButton:
            self._is_selecting_cells = False
            event.accept()
            return
        if self._is_panning and event.button() in (
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.LeftButton,
        ):
            self._is_panning = False
            self._update_cursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: object) -> None:
        self._clear_hover()
        super().leaveEvent(event)  # type: ignore[arg-type]

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if (
            self._active_tool == CanvasTool.DRAW_FREEFORM
            and self._polygon_draw_mode
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.finish_draft_polygon()
            event.accept()
            return
        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and event.button() == Qt.MouseButton.LeftButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            x_in, y_in = self.scene_to_inches(scene_pos)
            if self._ff_node_edit_mode and self.insert_selected_polygon_vertex_at(x_in, y_in):
                event.accept()
                return
            ff_item = self._freeform_item_at_scene_pos(scene_pos)
            if isinstance(ff_item, FreeformPolygonGraphicsItem):
                self.set_selected_freeform_item(ff_item.layer_id, "polygon", ff_item.item_id)
                self.set_freeform_node_edit_mode(not self._ff_node_edit_mode)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def _sample_at_scene_pos(self, scene_pos: QPointF) -> tuple[str, str]:
        """Resolve (fabric_key, block_key) underneath scene_pos for Eyedropper / Alt+Click."""
        doc = self._document
        if doc is None:
            return ("", "")
        target = self._recolor_item_at_scene_pos(scene_pos)
        if isinstance(target, PatchGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, GridLayer) and target.cell_key in layer.cells:
                fab = resolve_patch_fabric(doc, layer, target.cell_key, target.patch_index) or ""
                blk = layer.cells[target.cell_key].block_key
                return (fab, blk)
        elif isinstance(target, BorderGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, BorderLayer):
                spec = layer.border_spec
                if target.color_slot is not None and spec.fill_mode == "pieced":
                    fab = spec.pieced_slot_fabrics.get(target.color_slot, "")
                    return (fab, spec.pieced_block_key or "")
                if target.region_kind == "edge":
                    return (spec.edge_fabrics.get(target.region_name, ""), "")
                return (spec.cornerstone_fabrics.get(target.region_name, ""), "")
        elif isinstance(target, FreeformPolygonGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, FreeformLayer):
                poly = layer.get_polygon(target.item_id)
                return (poly.fabric_id or "", "")
        elif isinstance(target, FloatingBlockPatchGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, (FreeformLayer, GridLayer)):
                fab = (
                    resolve_floating_patch_fabric(
                        doc, layer, target.item_id, target.patch_index
                    )
                    or ""
                )
                fb = (
                    layer.get_block(target.item_id)
                    if isinstance(layer, FreeformLayer)
                    else layer.get_modular_block(target.item_id)
                )
                return (fab, fb.block_key)
        elif isinstance(target, FPPPieceGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, FPPLayer):
                sec = layer.get_section(target.section_id)
                piece = sec.get_piece(target.piece_number)
                return (piece.fabric_id or "", "")
        elif isinstance(target, SashingGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, GridLayer):
                spec = layer.grid_spec
                if target.part == "cornerstone":
                    return (spec.sashing_cornerstone_fabric_id or spec.sashing_fabric_id or "", "")
                return (spec.sashing_fabric_id or "", "")
        return ("", "")

    def _sample_block_coloring_at_scene_pos(
        self, scene_pos: QPointF
    ) -> tuple[str, dict[int, str]]:
        """Resolve ``(block_key, {slot: fabric_key})`` for full-block Eyedropper cloning."""
        doc = self._document
        if doc is None:
            return ("", {})
        target = self._recolor_item_at_scene_pos(scene_pos)
        block_key = ""
        slot_map: dict[int, str] = {}
        overrides: dict[int, str] = {}
        if isinstance(target, PatchGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, GridLayer) and target.cell_key in layer.cells:
                cell = layer.cells[target.cell_key]
                block_key = cell.block_key
                slot_map = dict(cell.slot_fabrics)
                overrides = dict(cell.patch_overrides)
        elif isinstance(target, FloatingBlockPatchGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, (FreeformLayer, GridLayer)):
                fb = (
                    layer.get_block(target.item_id)
                    if isinstance(layer, FreeformLayer)
                    else layer.get_modular_block(target.item_id)
                )
                block_key = fb.block_key
                slot_map = dict(fb.slot_fabrics)
                overrides = dict(fb.patch_overrides)
        elif isinstance(target, BorderGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, BorderLayer) and layer.border_spec.fill_mode == "pieced":
                block_key = layer.border_spec.pieced_block_key or ""
                slot_map = dict(layer.border_spec.pieced_slot_fabrics)

        if not block_key or block_key not in doc.blocks:
            return ("", {})
        blk = doc.blocks[block_key]
        resolved: dict[int, str] = {}
        for slot in blk.color_slots():
            fid = slot_map.get(slot, "")
            slot_patches = [p.patch_index for p in blk.patches if p.color_slot == slot]
            ov_fids = {overrides[idx] for idx in slot_patches if idx in overrides}
            if len(ov_fids) == 1 and all(idx in overrides for idx in slot_patches):
                fid = next(iter(ov_fids))
            if fid:
                resolved[slot] = fid
        return (block_key, resolved)

    def _handle_canvas_click(
        self,
        scene_pos: QPointF,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        # Eyedropper tool (LeftClick), Recolor quick-sample (RightClick), or Alt+LeftClick
        is_quick_sample = (
            button == Qt.MouseButton.LeftButton
            and (
                self._active_tool == CanvasTool.EYEDROPPER
                or bool(modifiers & Qt.KeyboardModifier.AltModifier)
            )
        ) or (
            button == Qt.MouseButton.RightButton
            and self._active_tool == CanvasTool.RECOLOR
            and not bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        )
        if is_quick_sample:
            fab_key, blk_key = self._sample_at_scene_pos(scene_pos)
            sampled_blk, sampled_slots = self._sample_block_coloring_at_scene_pos(scene_pos)
            if fab_key or blk_key:
                self.eyedropper_sampled.emit(fab_key, blk_key)
            if sampled_blk and sampled_slots:
                self.eyedropper_block_coloring_sampled.emit(sampled_blk, sampled_slots)
            return

        x_in, y_in = self.scene_to_inches(scene_pos)

        if self._active_tool == CanvasTool.DRAW_FREEFORM:
            if self._polygon_draw_mode:
                if button == Qt.MouseButton.LeftButton:
                    if len(self._draft_polygon_pts) >= 3:
                        first_x, first_y = self._draft_polygon_pts[0]
                        if ((x_in - first_x) ** 2 + (y_in - first_y) ** 2) ** 0.5 <= 0.75:
                            self.finish_draft_polygon()
                            return
                    self._draft_polygon_pts.append((x_in, y_in))
                    self._rebuild_draft_polygon_preview()
                elif button == Qt.MouseButton.RightButton:
                    self.finish_draft_polygon()
                return
            self.canvas_point_clicked.emit(x_in, y_in, button, modifiers)
            return

        target_item = self._recolor_item_at_scene_pos(scene_pos)
        if isinstance(target_item, PatchGraphicsItem):
            self.patch_clicked.emit(
                target_item.layer_id,
                target_item.cell_key,
                target_item.patch_index,
                button,
                modifiers,
            )
        elif isinstance(target_item, BorderGraphicsItem):
            self.border_clicked.emit(
                target_item.layer_id,
                target_item.region_kind,
                target_item.region_name,
                target_item.color_slot,
                button,
                modifiers,
            )
        elif isinstance(target_item, FreeformPolygonGraphicsItem):
            self.freeform_item_clicked.emit(
                target_item.layer_id,
                "polygon",
                target_item.item_id,
                None,
                button,
                modifiers,
            )
        elif isinstance(target_item, FloatingBlockPatchGraphicsItem):
            self.freeform_item_clicked.emit(
                target_item.layer_id,
                "block",
                target_item.item_id,
                target_item.patch_index,
                button,
                modifiers,
            )
        elif isinstance(target_item, FPPPieceGraphicsItem):
            self.fpp_piece_clicked.emit(
                target_item.layer_id,
                target_item.section_id,
                target_item.piece_number,
                button,
                modifiers,
            )
        elif isinstance(target_item, SashingGraphicsItem):
            self.sashing_clicked.emit(
                target_item.layer_id,
                target_item.part,
                button,
                modifiers,
            )

        if self._active_geometry is not None:
            cell_key = self._active_geometry.cell_at_point(x_in, y_in)
            if cell_key is not None:
                self.cell_clicked.emit(cell_key, button, modifiers)
        active_grid = self.active_grid_layer()
        if (
            self._active_tool == CanvasTool.PLACE_BLOCK
            and active_grid is not None
            and is_modular_grid(active_grid.grid_spec.grid_type)
            and not isinstance(target_item, FloatingBlockPatchGraphicsItem)
        ):
            self.canvas_point_clicked.emit(x_in, y_in, button, modifiers)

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

    def _emit_select_context_menu(self, scene_pos: QPointF, global_pos: QPoint) -> None:
        """Inspect the item under right-click in Select / Move mode and emit context menu info."""
        x_in, y_in = self.scene_to_inches(scene_pos)
        hit: dict[str, object] = {
            "x_in": x_in,
            "y_in": y_in,
            "kind": "empty",
            "layer_id": self._active_layer_id or "",
            "item_id": "",
            "cell_key": "",
            "patch_index": None,
        }

        ff_item = self._freeform_item_at_scene_pos(scene_pos)
        if ff_item is not None:
            if isinstance(ff_item, FPPPieceGraphicsItem):
                kind = "fpp_layer"
                target_id = "__all__"
            elif isinstance(ff_item, FreeformPolygonGraphicsItem):
                kind = "polygon"
                target_id = ff_item.item_id
            else:
                kind = "block"
                target_id = ff_item.item_id
                hit["patch_index"] = ff_item.patch_index
            entry = (ff_item.layer_id, kind, target_id)
            if entry not in self._selected_freeform_items:
                self.set_selected_cells([])
                self.set_selected_freeform_item(ff_item.layer_id, kind, target_id)
            hit["kind"] = kind
            hit["layer_id"] = ff_item.layer_id
            hit["item_id"] = target_id
            self.canvas_context_menu_requested.emit(global_pos, hit)
            return

        # Check top-most grid patch or border item under cursor
        for item in self._scene.items(scene_pos):
            if isinstance(item, PatchGraphicsItem):
                if item.cell_key not in self._selected_cells:
                    self.clear_freeform_selection()
                    self.set_selected_cells([item.cell_key])
                hit["kind"] = "grid_cell"
                hit["layer_id"] = item.layer_id
                hit["cell_key"] = item.cell_key
                hit["patch_index"] = item.patch_index
                self.canvas_context_menu_requested.emit(global_pos, hit)
                return
            if isinstance(item, BorderGraphicsItem):
                hit["kind"] = "border"
                hit["layer_id"] = item.layer_id
                self.canvas_context_menu_requested.emit(global_pos, hit)
                return

        if self._active_geometry is not None:
            cell_key = self._active_geometry.cell_at_point(x_in, y_in)
            if cell_key is not None:
                if cell_key not in self._selected_cells:
                    self.clear_freeform_selection()
                    self.set_selected_cells([cell_key])
                hit["kind"] = "grid_cell"
                hit["cell_key"] = cell_key
                self.canvas_context_menu_requested.emit(global_pos, hit)
                return

        self.canvas_context_menu_requested.emit(global_pos, hit)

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

    def _begin_select_press(
        self,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        x_in, y_in = self.scene_to_inches(scene_pos)
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)

        # 1. Check active freeform/modular/FPP selection handles first (node / scale / rotate)
        handle = self._hit_freeform_handle(x_in, y_in)
        if handle is not None:
            info = self._get_selected_freeform_model()
            if info is not None and not info[0].locked:
                if handle.startswith("node:"):
                    self._ff_drag_mode = "node"
                    self._ff_drag_node_index = int(handle.split(":", 1)[1])
                    self._ff_drag_start_in = (x_in, y_in)
                    self._ff_drag_orig = (info[3], info[4], info[5], info[6])
                    self._rebuild_freeform_selection_overlay()
                    return
                self._ff_drag_mode = "rotate" if handle == "rotate" else "scale"
                self._ff_drag_start_in = (x_in, y_in)
                self._ff_drag_orig = (info[3], info[4], info[5], info[6])
                self._fpp_last_scale = 1.0
                return

        if (
            self._ff_node_edit_mode
            and shift_held
            and self.insert_selected_polygon_vertex_at(x_in, y_in)
        ):
            return

        # 1b. Clicking anywhere inside an active multi-select marquee box drags the whole group
        # as a single connected unit (unless Shift is held to add/remove individual items).
        if not shift_held and len(self._selected_freeform_items) > 1:
            group_info = self._current_group_selection_bounds()
            if group_info is not None:
                g_layer_id, gb = group_info
                if (
                    gb.x <= x_in <= gb.x + gb.width
                    and gb.y <= y_in <= gb.y + gb.height
                ):
                    self._begin_group_drag(g_layer_id, x_in, y_in)
                    return

        # 2. Check clicking directly on any freeform polygon, modular block, or FPP section
        ff_item = self._freeform_item_at_scene_pos(scene_pos)
        if ff_item is not None:
            if isinstance(ff_item, FPPPieceGraphicsItem):
                kind = "fpp_layer"
                target_id = "__all__"
            elif isinstance(ff_item, FreeformPolygonGraphicsItem):
                kind = "polygon"
                target_id = ff_item.item_id
            else:
                kind = "block"
                target_id = ff_item.item_id
            entry = (ff_item.layer_id, kind, target_id)
            self.set_selected_cells([])
            if shift_held and kind != "fpp_layer":
                current = list(self._selected_freeform_items)
                if entry in current:
                    current.remove(entry)
                else:
                    current = [e for e in current if e[0] == ff_item.layer_id]
                    current.append(entry)
                self.set_selected_freeform_items(current)
                return

            if len(self._selected_freeform_items) > 1 and entry in self._selected_freeform_items:
                self._begin_group_drag(ff_item.layer_id, x_in, y_in)
                return

            self.set_selected_freeform_item(ff_item.layer_id, kind, target_id)
            info = self._get_selected_freeform_model()
            if info is not None and not info[0].locked:
                self._ff_drag_mode = "move"
                self._ff_drag_start_in = (x_in, y_in)
                self._ff_drag_orig = (info[3], info[4], info[5], info[6])
                self._fpp_last_scale = 1.0
            return

        # 3. Empty canvas click: start marquee selection on Modular / Freeform layers
        active_layer = None
        if self._document is not None and self._active_layer_id is not None:
            try:
                active_layer = self._document.get_layer(self._active_layer_id)
            except KeyError:
                active_layer = None
        is_marquee_layer = isinstance(active_layer, FreeformLayer) or (
            isinstance(active_layer, GridLayer)
            and is_modular_grid(active_layer.grid_spec.grid_type)
        )
        if is_marquee_layer:
            self.set_selected_cells([])
            if not shift_held:
                self.clear_freeform_selection()
            self._is_marquee_selecting = True
            self._marquee_start_in = (x_in, y_in)
            self._marquee_end_in = (x_in, y_in)
            self._update_marquee_overlay()
            return

        # Otherwise clear freeform selection and select grid cells
        self.clear_freeform_selection()
        cell_key = (
            self._active_geometry.cell_at_point(x_in, y_in)
            if self._active_geometry is not None
            else None
        )
        if cell_key is None:
            self.set_selected_cells([])
            self._select_anchor_cell = None
        elif (
            modifiers & Qt.KeyboardModifier.ShiftModifier
            and self._select_anchor_cell is not None
        ):
            self.set_selected_cells(
                self._rect_cells_between(self._select_anchor_cell, cell_key)
            )
        else:
            self._select_anchor_cell = cell_key
            self._is_selecting_cells = True
            self.set_selected_cells([cell_key])

    def _update_freeform_drag(
        self,
        x_in: float,
        y_in: float,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        if self._selected_freeform is None or self._ff_drag_mode is None:
            return
        layer_id, kind, item_id = self._selected_freeform
        orig_x, orig_y, orig_scale, orig_rot = self._ff_drag_orig
        start_x, start_y = self._ff_drag_start_in

        if self._ff_drag_mode == "node" and self._ff_drag_node_index is not None:
            self.move_selected_polygon_vertex(self._ff_drag_node_index, x_in, y_in)
            return

        if self._ff_drag_mode == "group_move" and self._ff_group_drag_origins:
            dx = x_in - start_x
            dy = y_in - start_y
            bypass_snap = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            saved_guides: list[tuple[str, float]] = []
            if (
                self._document is not None
                and self._ff_group_drag_bounds is not None
            ):
                try:
                    layer_obj = self._document.get_layer(layer_id)
                except KeyError:
                    layer_obj = None
                gb = self._ff_group_drag_bounds
                orig_cx = gb.x + gb.width * 0.5
                orig_cy = gb.y + gb.height * 0.5
                selected_ids = {iid for _k, iid, _ox, _oy in self._ff_group_drag_origins}
                if isinstance(layer_obj, GridLayer) and is_modular_grid(
                    layer_obj.grid_spec.grid_type
                ):
                    others = [
                        b for b in layer_obj.modular_blocks if b.id not in selected_ids
                    ]
                    spec = layer_obj.grid_spec
                    canvas_b = RectBounds(
                        spec.origin_x_in,
                        spec.origin_y_in,
                        spec.clip_width_in or self._document.width_in,
                        spec.clip_height_in or self._document.height_in,
                    )
                    snapped_cx, snapped_cy, mod_guides = snap_modular_block_position(
                        orig_cx + dx,
                        orig_cy + dy,
                        gb.width,
                        gb.height,
                        others,
                        bounds=canvas_b,
                        snap_enabled=(
                            spec.snap_blocks_together and not bypass_snap
                        ),
                        snap_increment_in=spec.snap_increment_in,
                    )
                    dx = snapped_cx - orig_cx
                    dy = snapped_cy - orig_cy
                    saved_guides = [(g.orientation, g.pos_in) for g in mod_guides]
                elif isinstance(layer_obj, FreeformLayer) and (
                    self._snap_guides_enabled and not bypass_snap
                ):
                    # Snap the unified group bounding box edges/center against canvas & unselected
                    x_targets: list[float] = [
                        0.0,
                        self._document.width_in * 0.5,
                        self._document.width_in,
                    ]
                    y_targets: list[float] = [
                        0.0,
                        self._document.height_in * 0.5,
                        self._document.height_in,
                    ]
                    for lyr in self._document.layers:
                        if not lyr.visible or not isinstance(lyr, FreeformLayer):
                            continue
                        for p in lyr.polygons:
                            if lyr.id == layer_id and p.id in selected_ids:
                                continue
                            pb = item_bounds_in(lyr, "polygon", p.id)
                            if pb is not None:
                                x_targets.extend([pb.x, pb.x + pb.width * 0.5, pb.x + pb.width])
                                y_targets.extend([pb.y, pb.y + pb.height * 0.5, pb.y + pb.height])
                        for fb_other in lyr.blocks:
                            if lyr.id == layer_id and fb_other.id in selected_ids:
                                continue
                            fb_b = item_bounds_in(lyr, "block", fb_other.id)
                            if fb_b is not None:
                                x_targets.extend(
                                    [fb_b.x, fb_b.x + fb_b.width * 0.5, fb_b.x + fb_b.width]
                                )
                                y_targets.extend(
                                    [fb_b.y, fb_b.y + fb_b.height * 0.5, fb_b.y + fb_b.height]
                                )
                    tol = 0.6
                    best_x_adj: float | None = None
                    best_x_guide: float | None = None
                    cand_cx = orig_cx + dx
                    cand_cy = orig_cy + dy
                    hw = gb.width * 0.5
                    hh = gb.height * 0.5
                    for edge in (cand_cx - hw, cand_cx, cand_cx + hw):
                        for tgt in x_targets:
                            adj = tgt - edge
                            if abs(adj) <= tol and (
                                best_x_adj is None or abs(adj) < abs(best_x_adj)
                            ):
                                best_x_adj = adj
                                best_x_guide = tgt
                    best_y_adj: float | None = None
                    best_y_guide: float | None = None
                    for edge in (cand_cy - hh, cand_cy, cand_cy + hh):
                        for tgt in y_targets:
                            adj = tgt - edge
                            if abs(adj) <= tol and (
                                best_y_adj is None or abs(adj) < abs(best_y_adj)
                            ):
                                best_y_adj = adj
                                best_y_guide = tgt
                    if best_x_adj is not None and best_x_guide is not None:
                        dx += best_x_adj
                        saved_guides.append(("v", best_x_guide))
                    if best_y_adj is not None and best_y_guide is not None:
                        dy += best_y_adj
                        saved_guides.append(("h", best_y_guide))
            moved = [
                (k, iid, round(ox + dx, 4), round(oy + dy, 4))
                for k, iid, ox, oy in self._ff_group_drag_origins
            ]
            self.freeform_group_moved.emit(layer_id, moved)
            if saved_guides:
                self._render_snap_guides(saved_guides)
            else:
                self._clear_snap_guides()
            return

        if self._ff_drag_mode == "move":
            new_x = orig_x + (x_in - start_x)
            new_y = orig_y + (y_in - start_y)
            bypass_snap = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            layer_obj = (
                self._document.get_layer(layer_id) if self._document is not None else None
            )
            if isinstance(layer_obj, GridLayer) and is_modular_grid(layer_obj.grid_spec.grid_type):
                try:
                    fb = layer_obj.get_modular_block(item_id)
                except KeyError:
                    fb = None
                if fb is not None:
                    spec = layer_obj.grid_spec
                    canvas_b = (
                        RectBounds(
                            spec.origin_x_in,
                            spec.origin_y_in,
                            spec.clip_width_in or self._document.width_in,
                            spec.clip_height_in or self._document.height_in,
                        )
                        if self._document is not None
                        else None
                    )
                    fw, fh = fb.footprint_size_in()
                    snapped_x, snapped_y, mod_guides = snap_modular_block_position(
                        new_x,
                        new_y,
                        fw,
                        fh,
                        layer_obj.modular_blocks,
                        bounds=canvas_b,
                        snap_enabled=(layer_obj.grid_spec.snap_blocks_together and not bypass_snap),
                        snap_increment_in=layer_obj.grid_spec.snap_increment_in,
                        ignore_block_id=item_id,
                    )
                    new_x, new_y = snapped_x, snapped_y
                    saved_guides = [(g.orientation, g.pos_in) for g in mod_guides]
                else:
                    saved_guides = []
            elif not bypass_snap:
                new_x, new_y = self._apply_alignment_snap(
                    new_x, new_y, exclude_item_id=item_id
                )
                saved_guides = list(self._active_snap_guides)
            else:
                self._clear_snap_guides()
                saved_guides = []
            self.freeform_item_transformed.emit(
                layer_id, kind, item_id, new_x, new_y, orig_scale, orig_rot
            )
            if saved_guides:
                self._render_snap_guides(saved_guides)
        elif self._ff_drag_mode == "scale":
            start_dist = max(0.25, math.hypot(start_x - orig_x, start_y - orig_y))
            cur_dist = max(0.1, math.hypot(x_in - orig_x, y_in - orig_y))
            new_scale = max(0.1, min(10.0, orig_scale * (cur_dist / start_dist)))
            emit_scale = new_scale
            layer_obj = (
                self._document.get_layer(layer_id) if self._document is not None else None
            )
            if isinstance(layer_obj, FPPLayer) and kind == "fpp_layer":
                emit_scale = new_scale / max(0.05, self._fpp_last_scale)
                self._fpp_last_scale = new_scale
            elif (
                isinstance(layer_obj, GridLayer)
                and is_modular_grid(layer_obj.grid_spec.grid_type)
                and layer_obj.grid_spec.snap_blocks_together
                and not bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            ):
                try:
                    fb = layer_obj.get_modular_block(item_id)
                    sw, _sh = snap_modular_block_size(
                        fb.width_in * new_scale,
                        fb.height_in * new_scale,
                        snap_enabled=True,
                        snap_increment_in=layer_obj.grid_spec.snap_increment_in,
                    )
                    emit_scale = max(0.1, sw / max(0.5, fb.width_in))
                except KeyError:
                    pass
            self.freeform_item_transformed.emit(
                layer_id, kind, item_id, orig_x, orig_y, emit_scale, orig_rot
            )
        elif self._ff_drag_mode == "rotate":
            start_ang = math.degrees(math.atan2(start_y - orig_y, start_x - orig_x))
            cur_ang = math.degrees(math.atan2(y_in - orig_y, x_in - orig_x))
            new_rot = (orig_rot + (cur_ang - start_ang)) % 360.0
            if modifiers & Qt.KeyboardModifier.ShiftModifier:
                new_rot = (round(new_rot / 15.0) * 15.0) % 360.0
            self.freeform_item_transformed.emit(
                layer_id, kind, item_id, orig_x, orig_y, orig_scale, new_rot
            )

    @staticmethod
    def _world_to_polygon_local(
        wx: float,
        wy: float,
        *,
        cx: float,
        cy: float,
        scale: float,
        rotation_deg: float,
    ) -> Point:
        dx = wx - cx
        dy = wy - cy
        rad = math.radians(rotation_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        inv_scale = 1.0 / max(1e-6, scale)
        lx = (dx * cos_a + dy * sin_a) * inv_scale
        ly = (-dx * sin_a + dy * cos_a) * inv_scale
        return (lx, ly)

    def move_selected_polygon_vertex(self, vertex_index: int, wx_in: float, wy_in: float) -> bool:
        """Move one vertex of the currently selected FreeformPolygon to world ``(wx_in, wy_in)``."""
        if self._document is None or self._selected_freeform is None:
            return False
        layer_id, kind, item_id = self._selected_freeform
        if kind != "polygon":
            return False
        try:
            layer = self._document.get_layer(layer_id)
            if not isinstance(layer, FreeformLayer) or layer.locked:
                return False
            poly = layer.get_polygon(item_id)
        except KeyError:
            return False
        if not (0 <= vertex_index < len(poly.points)):
            return False
        new_pts = list(poly.points)
        new_pts[vertex_index] = self._world_to_polygon_local(
            wx_in,
            wy_in,
            cx=poly.x_in,
            cy=poly.y_in,
            scale=poly.scale,
            rotation_deg=poly.rotation_deg,
        )
        self.freeform_polygon_points_changed.emit(layer_id, item_id, new_pts)
        return True

    def delete_selected_polygon_vertex(self, vertex_index: int) -> bool:
        """Delete a vertex from the selected FreeformPolygon (keeping at least 3 vertices)."""
        if self._document is None or self._selected_freeform is None:
            return False
        layer_id, kind, item_id = self._selected_freeform
        if kind != "polygon":
            return False
        try:
            layer = self._document.get_layer(layer_id)
            if not isinstance(layer, FreeformLayer) or layer.locked:
                return False
            poly = layer.get_polygon(item_id)
        except KeyError:
            return False
        if len(poly.points) <= 3 or not (0 <= vertex_index < len(poly.points)):
            return False
        new_pts = [pt for i, pt in enumerate(poly.points) if i != vertex_index]
        self.freeform_polygon_points_changed.emit(layer_id, item_id, new_pts)
        self.freeform_drag_finished.emit()
        return True

    def insert_selected_polygon_vertex_at(
        self,
        wx_in: float,
        wy_in: float,
        *,
        max_dist_in: float | None = None,
    ) -> bool:
        """Insert a new vertex onto the closest edge of the selected FreeformPolygon."""
        if self._document is None or self._selected_freeform is None:
            return False
        layer_id, kind, item_id = self._selected_freeform
        if kind != "polygon":
            return False
        try:
            layer = self._document.get_layer(layer_id)
            if not isinstance(layer, FreeformLayer) or layer.locked:
                return False
            poly = layer.get_polygon(item_id)
        except KeyError:
            return False

        world_pts = poly.world_points()
        n = len(world_pts)
        if n < 3:
            return False
        zoom = max(0.15, self.current_zoom())
        tol = (
            max_dist_in
            if max_dist_in is not None
            else max(0.35, 10.0 / (SCENE_UNITS_PER_INCH * zoom))
        )

        best_idx = -1
        best_dist = tol
        best_proj: Point = (wx_in, wy_in)
        for i in range(n):
            ax, ay = world_pts[i]
            bx, by = world_pts[(i + 1) % n]
            abx, aby = bx - ax, by - ay
            ab_len2 = abx * abx + aby * aby
            if ab_len2 <= 1e-9:
                continue
            t = max(0.05, min(0.95, ((wx_in - ax) * abx + (wy_in - ay) * aby) / ab_len2))
            px, py = ax + t * abx, ay + t * aby
            d = math.hypot(wx_in - px, wy_in - py)
            if d < best_dist:
                best_dist = d
                best_idx = i + 1
                best_proj = (px, py)

        if best_idx < 0:
            return False
        local_pt = self._world_to_polygon_local(
            best_proj[0],
            best_proj[1],
            cx=poly.x_in,
            cy=poly.y_in,
            scale=poly.scale,
            rotation_deg=poly.rotation_deg,
        )
        new_pts = list(poly.points)
        new_pts.insert(best_idx, local_pt)
        self.freeform_polygon_points_changed.emit(layer_id, item_id, new_pts)
        self.freeform_drag_finished.emit()
        return True

    def paint_drag_inch_points(self, points: list[Point]) -> None:
        """Programmatic press-drag-release helper for fabric paint strokes in tests."""
        if not points or not self._is_active_fabric_grid():
            return
        first_scene = self.inches_to_scene(*points[0])
        if not self._should_start_paint_stroke(
            first_scene, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        ):
            return
        self._is_painting_cells = True
        self._last_painted_cell = None
        self._paint_stroke_any = False
        for x_in, y_in in points:
            self._paint_cell_at(x_in, y_in)
        self._is_painting_cells = False
        self._last_painted_cell = None
        if self._paint_stroke_any:
            self._paint_stroke_any = False
            self.paint_stroke_finished.emit()

    def drag_inch_points(
        self,
        start_in: Point,
        end_in: Point,
        *,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        """Programmatic press-drag-release helper in quilt inches for deterministic testing."""
        self._begin_select_press(self.inches_to_scene(*start_in), modifiers)
        if self._ff_drag_mode is not None:
            self._update_freeform_drag(end_in[0], end_in[1], modifiers)
            self._ff_drag_mode = None
            self.freeform_drag_finished.emit()

    def click_inch_point(
        self,
        x_in: float,
        y_in: float,
        *,
        button: Qt.MouseButton = Qt.MouseButton.LeftButton,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        """Programmatic click helper in quilt inches for clean deterministic testing."""
        scene_pos = self.inches_to_scene(x_in, y_in)
        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and button == Qt.MouseButton.LeftButton
            and not bool(modifiers & Qt.KeyboardModifier.AltModifier)
        ):
            self._begin_select_press(scene_pos, modifiers)
            self._ff_drag_mode = None
            self._is_selecting_cells = False
            return
        self._handle_canvas_click(scene_pos, button, modifiers)
