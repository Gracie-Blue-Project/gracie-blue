from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QPainter,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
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
)
from gracie_blue.models import (
    GridLayer,
    Point,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.ui.canvas.freeform_edit import CanvasFreeformEditMixin
from gracie_blue.ui.canvas.fussy_loupe import CanvasFussyLoupeMixin
from gracie_blue.ui.canvas.input import CanvasInputMixin
from gracie_blue.ui.canvas.items import (
    MAX_ZOOM,
    MIN_ZOOM,
    SCENE_UNITS_PER_INCH,
    BorderGraphicsItem,
    CanvasTool,
    FloatingBlockPatchGraphicsItem,
    FPPPieceGraphicsItem,
    FreeformPolygonGraphicsItem,
    PatchGraphicsItem,
    SashingGraphicsItem,
)
from gracie_blue.ui.canvas.render import CanvasRenderMixin
from gracie_blue.ui.canvas.selection import CanvasSelectionMixin
from gracie_blue.ui.canvas.snap_measure import CanvasSnapMeasureMixin


class QuiltCanvasView(
    CanvasSnapMeasureMixin,
    CanvasSelectionMixin,
    CanvasRenderMixin,
    CanvasFussyLoupeMixin,
    CanvasInputMixin,
    CanvasFreeformEditMixin,
    QGraphicsView,
):
    """Interactive 2D quilt canvas with smooth zoom/pan and grid/patch hit-testing."""

    cell_clicked = Signal(str, object, object)  # cell_key, Qt.MouseButton, Qt.KeyboardModifiers
    cell_painted = Signal(str)  # cell_key painted during a fabric paint stroke
    paint_stroke_finished = Signal()
    patch_clicked = Signal(
        str, str, int, object, object
    )  # layer_id, cell_key, patch_index, button, modifiers
    border_clicked = Signal(
        str, str, str, object, object, object, object
    )  # layer_id, region_kind, region_name, color_slot, unit_index, button, modifiers
    border_patch_clicked = Signal(
        str, str, str, object, object, object, object, object
    )  # layer_id, region_kind, region_name, color_slot, unit_index, patch_index, btn, mods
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
    freeform_block_resized = Signal(
        str, str, float, float, float, float, float
    )  # layer_id, item_id, x_in, y_in, width_in, height_in, rotation_deg
    cell_transform_changed = Signal(
        str, str, float, float, float, float, float
    )  # layer_id, cell_key, custom_w_in, custom_h_in, offset_x_in, offset_y_in, free_rot_deg
    cell_transform_finished = Signal()
    freeform_item_delete_requested = Signal(str, str, str)  # layer_id, item_kind, item_id
    freeform_multi_delete_requested = Signal(str, list)  # layer_id, list[tuple[str, str]]
    grid_cells_delete_requested = Signal(str, list)  # layer_id, list[str] cell_keys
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
    fussy_loupe_updated = Signal(object, object, bool)  # target_dict, FussyCutTransform, commit
    fussy_loupe_dialog_requested = Signal(object)  # target_dict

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
        self._fabric_realism: bool = False
        self._show_seam_lines: bool = True
        self._show_fpp_numbers: bool = True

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
        self._selection_items: list[object] = []
        self._select_anchor_cell: str | None = None
        self._is_selecting_cells: bool = False
        self._cell_transform_handles_in: dict[str, Point] = {}
        self._cell_drag_mode: str | None = None  # "move" | "scale" | "rotate"
        self._cell_drag_handle: str | None = None
        self._cell_drag_layer_id: str | None = None
        self._cell_drag_key: str | None = None
        self._cell_drag_start_in: Point = (0.0, 0.0)
        self._cell_drag_orig: tuple[float, float, float, float, float, float, float] = (
            0.0,
            0.0,
            12.0,
            12.0,
            0.0,
            0.0,
            0.0,
        )
        self._transform_hud_item: QGraphicsSimpleTextItem | None = None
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
        self._ff_drag_handle: str | None = None
        self._ff_drag_orig_size: tuple[float, float] = (12.0, 12.0)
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
        self._init_fussy_loupe()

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
    def fabric_realism(self) -> bool:
        return self._fabric_realism

    @property
    def show_seam_lines(self) -> bool:
        return self._show_seam_lines

    @property
    def show_fpp_numbers(self) -> bool:
        return self._show_fpp_numbers

    def set_grayscale_mode(self, enabled: bool) -> None:
        if self._grayscale_mode != enabled:
            self._grayscale_mode = enabled
            self.rebuild_scene()

    def set_fabric_realism(self, enabled: bool) -> None:
        if self._fabric_realism != bool(enabled):
            self._fabric_realism = bool(enabled)
            self.rebuild_scene()

    def set_show_seam_lines(self, visible: bool) -> None:
        if self._show_seam_lines != visible:
            self._show_seam_lines = visible
            self.rebuild_scene()

    def set_show_fpp_numbers(self, visible: bool) -> None:
        if self._show_fpp_numbers != visible:
            self._show_fpp_numbers = visible
            self.rebuild_scene()

    def set_canvas_surround_color(self, color_hex: str) -> None:
        """Update the neutral viewport surround behind the quilt canvas."""
        self.setBackgroundBrush(QBrush(QColor(color_hex)))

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
