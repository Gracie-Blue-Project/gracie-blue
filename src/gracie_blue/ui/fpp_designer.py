from __future__ import annotations

import math
from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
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
    QGraphicsSimpleTextItem,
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

from gracie_blue.geometry.block_builder import polygon_interior_point
from gracie_blue.geometry.fpp import (
    FPPDesignerPiece,
    FPPDesignerState,
    FPPSectionValidation,
)
from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
    Point,
    is_sketch_fabric,
    make_sketch_fabric,
)
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog, MatchClosestFabricsDialog
from gracie_blue.ui.icons import (
    DEFAULT_SLOT_COLORS,
    render_fabric_icon,
    render_tool_icon,
    render_ui_icon,
    slot_preview_color,
)
from gracie_blue.ui.properties_panel import CollapsibleSection
from gracie_blue.ui.textures import build_fabric_brush, load_swatch_pixmap
from gracie_blue.ui.theme import get_studio_palette

FPP_CANVAS_PX = 460.0
MIN_FPP_ZOOM = 0.4
MAX_FPP_ZOOM = 6.0

SECTION_ACCENT_COLORS: dict[str, str] = {
    "A": "#2563EB",
    "B": "#059669",
    "C": "#D97706",
    "D": "#7C3AED",
    "E": "#DB2777",
    "F": "#0891B2",
    "G": "#EA580C",
    "H": "#4F46E5",
}


class FPPEditorTool(StrEnum):
    SPLIT_LINE = "split_line"
    ASSIGN_SECTION = "assign_section"
    PAINT_FABRIC = "paint_fabric"
    MERGE_PIECES = "merge_pieces"
    POSITION_PHOTO = "position_photo"


FPP_TOOL_TITLES: dict[FPPEditorTool, str] = {
    FPPEditorTool.SPLIT_LINE: "Split Line",
    FPPEditorTool.ASSIGN_SECTION: "Assign Section",
    FPPEditorTool.PAINT_FABRIC: "Paint Fabric",
    FPPEditorTool.MERGE_PIECES: "Merge Pieces",
    FPPEditorTool.POSITION_PHOTO: "Adjust Photo",
}

FPP_TOOL_HINTS: dict[FPPEditorTool, str] = {
    FPPEditorTool.SPLIT_LINE: (
        "Split Line (S): Drag a straight seam across pieces (snaps to vertices, edges & grid). "
        "Wheel zooms, Space+Drag pans."
    ),
    FPPEditorTool.ASSIGN_SECTION: (
        "Assign Section (A): Click or drag across pieces to group into the active section "
        "(keys 1–6 pick A–F)."
    ),
    FPPEditorTool.PAINT_FABRIC: (
        "Paint Fabric (P): Click or drag across pieces to paint with the active color slot / "
        "fabric (keys 1–6 pick slot)."
    ),
    FPPEditorTool.MERGE_PIECES: (
        "Merge Pieces (E): Click two adjacent pieces to merge them across their shared seam."
    ),
    FPPEditorTool.POSITION_PHOTO: (
        "Adjust Photo (M): Drag photo to move, drag corners or scroll to scale (Ctrl+Scroll zooms "
        "canvas), drag top handle to rotate — then click 'Set & Crop Photo'."
    ),
}


def _make_vsep(border_hex: str) -> QFrame:
    sep = QFrame()
    sep.setFixedWidth(1)
    sep.setFixedHeight(20)
    sep.setStyleSheet(f"background-color: {border_hex}; border: none;")
    return sep


def section_accent_qcolor(label: str) -> QColor:
    code = SECTION_ACCENT_COLORS.get(label.strip().upper())
    if code is not None:
        return QColor(code)
    palette = list(SECTION_ACCENT_COLORS.values())
    idx = abs(hash(label)) % len(palette)
    return QColor(palette[idx])


class FPPEditorCanvas(QGraphicsView):
    """Interactive Foundation Paper Piecing vector drafting canvas with zoom/pan & drag-paint."""

    state_changed = Signal()
    ref_transform_changed = Signal()
    zoom_changed = Signal(float)

    def __init__(
        self,
        state: FPPDesignerState,
        *,
        fabrics_by_name: dict[str, Fabric] | None = None,
        slot_fabrics: dict[int, Fabric] | None = None,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._state = state
        self._fabrics_by_name: dict[str, Fabric] = (
            fabrics_by_name if fabrics_by_name is not None else {}
        )
        self._slot_fabrics: dict[int, Fabric] = slot_fabrics if slot_fabrics is not None else {}
        self._tool: FPPEditorTool = FPPEditorTool.SPLIT_LINE
        self._active_section: str = "A"
        self._active_slot: int = 1
        self._active_fabric_name: str = ""
        self._grid_divisions: int = 8
        self._snap_enabled: bool = True
        self._show_numbers: bool = True
        self._validations: dict[str, FPPSectionValidation] = {}
        self._step_preview_section: str | None = None
        self._step_preview_limit: int = 0

        # Zoom & Pan state
        self._zoom_factor: float = 1.0
        self._space_pressed: bool = False
        self._is_panning: bool = False
        self._pan_start_pos: QPoint | None = None

        # Reference photo state
        self._ref_image_path: str = ""
        self._ref_pixmap: QPixmap | None = None
        self._ref_cropped_pixmap: QPixmap | None = None
        self._ref_locked: bool = False
        self._ref_opacity: float = 0.50
        self._ref_visible: bool = True
        self._ref_offset_x: float = 0.0
        self._ref_offset_y: float = 0.0
        self._ref_scale: float = 1.0
        self._ref_rotation_deg: float = 0.0
        self._ref_flip_h: bool = False
        self._ref_handles: dict[str, QPointF] = {}
        self._ref_drag_mode: str | None = None  # "move" | "scale" | "rotate"
        self._ref_drag_start: QPointF = QPointF()
        self._ref_drag_orig: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 0.0)

        # Interactive tool state
        self._drag_start: Point | None = None
        self._drag_current: Point | None = None
        self._hover_pt: Point | None = None
        self._hover_piece_id: int | None = None
        self._merge_first_id: int | None = None
        self._overlay_items: list[object] = []
        self._piece_polys: dict[int, QPolygonF] = {}

        # Click-and-drag multi-piece stroke (1 Undo step for Assign Section or Paint Fabric)
        self._stroke_mode: str | None = None  # "section" | "paint"
        self._stroke_pre_snapshot: tuple[list[FPPDesignerPiece], int] | None = None
        self._stroke_changed: bool = False

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(460, 460)
        self.set_dark_mode(dark_mode)
        self.rebuild()

    @property
    def designer_state(self) -> FPPDesignerState:
        return self._state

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
        clamped = max(MIN_FPP_ZOOM, min(MAX_FPP_ZOOM, float(factor)))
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
            MIN_FPP_ZOOM, min(MAX_FPP_ZOOM, self.transform().m11())
        )
        self.zoom_changed.emit(self._zoom_factor)

    def set_state(self, state: FPPDesignerState) -> None:
        self._state = state
        self._drag_start = None
        self._drag_current = None
        self._merge_first_id = None
        self._hover_piece_id = None
        self._stroke_mode = None
        self.rebuild()

    def set_tool(self, tool: FPPEditorTool) -> None:
        self._tool = tool
        self._drag_start = None
        self._drag_current = None
        self._merge_first_id = None
        self._hover_piece_id = None
        self._stroke_mode = None
        self.rebuild()

    def set_active_section(self, label: str) -> None:
        self._active_section = label.strip().upper() or "A"
        self.rebuild()

    def set_active_paint(self, color_slot: int, fabric_name: str = "") -> None:
        self._active_slot = max(1, int(color_slot))
        self._active_fabric_name = fabric_name

    def set_grid_divisions(self, divisions: int) -> None:
        self._grid_divisions = max(0, int(divisions))
        self.rebuild()

    def set_snap_enabled(self, enabled: bool) -> None:
        self._snap_enabled = bool(enabled)

    def set_show_numbers(self, show: bool) -> None:
        self._show_numbers = bool(show)
        self.rebuild()

    @property
    def has_reference_photo(self) -> bool:
        return self._ref_pixmap is not None and not self._ref_pixmap.isNull()

    @property
    def reference_photo_locked(self) -> bool:
        return self._ref_locked

    @property
    def reference_cropped_pixmap(self) -> QPixmap | None:
        return self._ref_cropped_pixmap

    def load_reference_image(self, path: str, *, opacity: float | None = None) -> bool:
        """Load an unmodified reference photo (original size & aspect ratio) for positioning."""
        if not path:
            self.clear_reference_image()
            return False
        pix = load_swatch_pixmap(path)
        if pix is None or pix.isNull():
            return False
        self._ref_image_path = path
        self._ref_pixmap = pix
        self._ref_cropped_pixmap = None
        self._ref_locked = False
        self._ref_offset_x = 0.0
        self._ref_offset_y = 0.0
        self._ref_scale = 1.0
        self._ref_rotation_deg = 0.0
        self._ref_flip_h = False
        self._ref_visible = True
        if opacity is not None:
            self._ref_opacity = max(0.05, min(1.0, float(opacity)))
        self.rebuild()
        self.ref_transform_changed.emit()
        return True

    def clear_reference_image(self) -> None:
        self._ref_image_path = ""
        self._ref_pixmap = None
        self._ref_cropped_pixmap = None
        self._ref_locked = False
        self._ref_visible = False
        self._ref_handles.clear()
        self._ref_drag_mode = None
        self.rebuild()
        self.ref_transform_changed.emit()

    def set_reference_image(
        self, path: str, *, opacity: float | None = None, visible: bool | None = None
    ) -> None:
        """Backward-compatible helper to load or update reference image opacity/visibility."""
        if path != self._ref_image_path:
            if path:
                self.load_reference_image(path, opacity=opacity)
            else:
                self.clear_reference_image()
            return
        if opacity is not None:
            self._ref_opacity = max(0.05, min(1.0, float(opacity)))
        if visible is not None:
            self._ref_visible = bool(visible)
        self.rebuild()

    def set_reference_transform(
        self,
        *,
        offset_x: float | None = None,
        offset_y: float | None = None,
        scale: float | None = None,
        rotation_deg: float | None = None,
        flip_h: bool | None = None,
    ) -> None:
        if offset_x is not None:
            self._ref_offset_x = float(offset_x)
        if offset_y is not None:
            self._ref_offset_y = float(offset_y)
        if scale is not None:
            self._ref_scale = max(0.05, min(6.0, float(scale)))
        if rotation_deg is not None:
            rot = float(rotation_deg)
            while rot > 180.0:
                rot -= 360.0
            while rot < -180.0:
                rot += 360.0
            self._ref_rotation_deg = rot
        if flip_h is not None:
            self._ref_flip_h = bool(flip_h)
        if self._ref_locked:
            self._ref_cropped_pixmap = self._render_cropped_reference()
        self.rebuild()
        self.ref_transform_changed.emit()

    def fit_reference_photo_to_canvas(self) -> None:
        """Proportionally scale photo to fit inside the FPP frame without distorting aspect."""
        if not self.has_reference_photo or self._ref_pixmap is None:
            return
        rect = self._canvas_rect()
        pw = max(1.0, float(self._ref_pixmap.width()))
        ph = max(1.0, float(self._ref_pixmap.height()))
        fit_scale = min(rect.width() / pw, rect.height() / ph)
        self.set_reference_transform(offset_x=0.0, offset_y=0.0, scale=fit_scale, rotation_deg=0.0)

    def reset_reference_photo_transform(self) -> None:
        """Reset photo to exact unmodified native 100% scale, centered, zero rotation."""
        self.set_reference_transform(
            offset_x=0.0, offset_y=0.0, scale=1.0, rotation_deg=0.0, flip_h=False
        )

    def _reference_photo_transform(self, target_rect: QRectF) -> QTransform:
        """Build QTransform mapping native pixmap pixels into scene coordinates."""
        assert self._ref_pixmap is not None
        cx = target_rect.center().x() + self._ref_offset_x
        cy = target_rect.center().y() + self._ref_offset_y
        hw = self._ref_pixmap.width() * 0.5
        hh = self._ref_pixmap.height() * 0.5
        sx = -self._ref_scale if self._ref_flip_h else self._ref_scale
        sy = self._ref_scale
        t = QTransform()
        t.translate(cx, cy)
        t.rotate(self._ref_rotation_deg)
        t.scale(sx, sy)
        t.translate(-hw, -hh)
        return t

    def _render_cropped_reference(self) -> QPixmap | None:
        """Bake the currently transformed photo cropped cleanly to the FPP pattern rectangle."""
        if not self.has_reference_photo or self._ref_pixmap is None:
            return None
        rect = self._canvas_rect()
        hi_scale = 2.0
        out_w = max(1, round(rect.width() * hi_scale))
        out_h = max(1, round(rect.height() * hi_scale))
        cropped = QPixmap(out_w, out_h)
        cropped.fill(Qt.GlobalColor.transparent)
        painter = QPainter(cropped)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        local_tx = QTransform()
        local_tx.scale(hi_scale, hi_scale)
        local_tx.translate(-rect.left(), -rect.top())
        full_tx = self._reference_photo_transform(rect) * local_tx
        painter.setTransform(full_tx)
        painter.drawPixmap(0, 0, self._ref_pixmap)
        painter.end()
        return cropped

    def lock_and_crop_reference_photo(self) -> bool:
        """Commit the photo's position/transform and crop it cleanly to the FPP pattern frame."""
        if not self.has_reference_photo:
            return False
        self._ref_cropped_pixmap = self._render_cropped_reference()
        self._ref_locked = True
        self._ref_drag_mode = None
        self.rebuild()
        self.ref_transform_changed.emit()
        return self._ref_cropped_pixmap is not None

    def unlock_reference_photo(self) -> None:
        """Return to non-destructive free positioning of the original uncropped photo."""
        if not self.has_reference_photo:
            return
        self._ref_locked = False
        self._ref_cropped_pixmap = None
        self.rebuild()
        self.ref_transform_changed.emit()

    def set_step_preview(self, section_label: str | None, step_limit: int) -> None:
        self._step_preview_section = section_label
        self._step_preview_limit = max(0, int(step_limit))
        self.rebuild()

    def _canvas_rect(self) -> QRectF:
        aspect = self._state.width_in / max(0.1, self._state.height_in)
        if aspect >= 1.0:
            w = FPP_CANVAS_PX
            h = FPP_CANVAS_PX / aspect
        else:
            h = FPP_CANVAS_PX
            w = FPP_CANVAS_PX * aspect
        ox = (FPP_CANVAS_PX - w) * 0.5
        oy = (FPP_CANVAS_PX - h) * 0.5
        return QRectF(ox, oy, w, h)

    def _norm_to_scene(self, pt: Point) -> QPointF:
        r = self._canvas_rect()
        return QPointF(r.left() + pt[0] * r.width(), r.top() + pt[1] * r.height())

    def _scene_to_norm(self, pos: QPointF) -> Point:
        r = self._canvas_rect()
        u = (pos.x() - r.left()) / max(1.0, r.width())
        v = (pos.y() - r.top()) / max(1.0, r.height())
        return (max(0.0, min(1.0, u)), max(0.0, min(1.0, v)))

    def _fabric_for_piece(self, piece: FPPDesignerPiece) -> Fabric | None:
        if piece.fabric_name and piece.fabric_name in self._fabrics_by_name:
            return self._fabrics_by_name[piece.fabric_name]
        return self._slot_fabrics.get(piece.color_slot)

    def _fill_color_for_piece(self, piece: FPPDesignerPiece) -> QColor:
        fab = self._fabric_for_piece(piece)
        if fab is not None:
            col = QColor(fab.color_hex)
            if col.isValid():
                return col
        if piece.fabric_name:
            # Support persisted sketch names containing #RRGGBB
            import re

            m = re.search(r"#[0-9A-Fa-f]{6}", piece.fabric_name)
            if m:
                col = QColor(m.group(0))
                if col.isValid():
                    return col
        return slot_preview_color(piece.color_slot)

    def _active_paint_qcolor(self) -> QColor:
        if self._active_fabric_name and self._active_fabric_name in self._fabrics_by_name:
            col = QColor(self._fabrics_by_name[self._active_fabric_name].color_hex)
            if col.isValid():
                return col
        slot_fab = self._slot_fabrics.get(self._active_slot)
        if slot_fab is not None:
            col = QColor(slot_fab.color_hex)
            if col.isValid():
                return col
        return slot_preview_color(self._active_slot)

    def rebuild(self) -> None:
        self._validations = self._state.validate_all_sections()
        conflicting_ids: set[int] = set()
        for val in self._validations.values():
            if not val.is_valid:
                conflicting_ids.update(val.conflicting_ids)

        self._scene.clear()
        self._overlay_items.clear()
        self._piece_polys.clear()
        rect = self._canvas_rect()
        pad = 28.0
        self._scene.setSceneRect(
            QRectF(-pad, -pad, FPP_CANVAS_PX + 2 * pad, FPP_CANVAS_PX + 2 * pad)
        )

        # Canvas backdrop
        bg_item = QGraphicsRectItem(rect)
        bg_item.setBrush(QBrush(QColor("#FFFFFF")))
        bg_item.setPen(QPen(QColor("#1F2937"), 1.6))
        self._scene.addItem(bg_item)

        # Optional reference photo underlay (unscaled & uncropped until Set & Crop!)
        ref_has_img = False
        self._ref_handles.clear()
        is_adjusting_photo = (
            self._ref_visible and self.has_reference_photo and not self._ref_locked
        )
        if self._ref_visible and self.has_reference_photo and self._ref_pixmap is not None:
            if self._ref_locked and self._ref_cropped_pixmap is not None:
                pix_item = QGraphicsPixmapItem(self._ref_cropped_pixmap)
                pix_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
                pix_item.setPos(rect.topLeft())
                pix_item.setScale(rect.width() / max(1.0, float(self._ref_cropped_pixmap.width())))
                pix_item.setOpacity(self._ref_opacity)
                self._scene.addItem(pix_item)
                ref_has_img = True
            else:
                pix_item = QGraphicsPixmapItem(self._ref_pixmap)
                pix_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
                pix_item.setTransform(self._reference_photo_transform(rect))
                pix_item.setOpacity(
                    max(0.75, self._ref_opacity)
                    if self._tool == FPPEditorTool.POSITION_PHOTO
                    else self._ref_opacity
                )
                self._scene.addItem(pix_item)
                ref_has_img = True

                # Dimmed crop preview veil outside the FPP pattern rectangle
                scene_r = self._scene.sceneRect()
                outer_path = QPainterPath()
                outer_path.addRect(scene_r)
                inner_path = QPainterPath()
                inner_path.addRect(rect)
                veil = self._scene.addPath(
                    outer_path.subtracted(inner_path),
                    QPen(Qt.PenStyle.NoPen),
                    QBrush(QColor(17, 24, 39, 95)),
                )
                veil.setZValue(50.0)
                crop_border = QGraphicsRectItem(rect)
                crop_border.setPen(QPen(QColor("#2563EB"), 2.0, Qt.PenStyle.DashLine))
                crop_border.setBrush(Qt.BrushStyle.NoBrush)
                crop_border.setZValue(55.0)
                self._scene.addItem(crop_border)

        # Pieces
        label_font = QFont("Sans Serif", 9)
        label_font.setBold(True)
        for piece in self._state.pieces:
            is_step_mode = self._step_preview_section is not None
            in_step_sec = piece.section_label == self._step_preview_section
            hidden_by_step = (
                is_step_mode
                and in_step_sec
                and piece.piece_number > self._step_preview_limit
            )
            is_active_step = (
                is_step_mode
                and in_step_sec
                and piece.piece_number == self._step_preview_limit
            )
            is_conflict = piece.piece_id in conflicting_ids
            is_merge_sel = piece.piece_id == self._merge_first_id

            qpoly = QPolygonF([self._norm_to_scene(pt) for pt in piece.points])
            self._piece_polys[piece.piece_id] = qpoly
            poly_item = QGraphicsPolygonItem(qpoly)

            piece_fab = self._fabric_for_piece(piece)
            use_texture = (
                piece_fab is not None
                and bool(piece_fab.image_path)
                and not hidden_by_step
                and not is_conflict
                and not (self._tool == FPPEditorTool.POSITION_PHOTO and is_adjusting_photo)
            )
            if use_texture and piece_fab is not None:
                upi = FPP_CANVAS_PX / max(1.0, max(self._state.width_in, self._state.height_in))
                poly_item.setBrush(build_fabric_brush(piece_fab, units_per_inch=upi))
                if ref_has_img:
                    poly_item.setOpacity(125.0 / 255.0)
            else:
                fill = QColor(self._fill_color_for_piece(piece))
                if self._tool == FPPEditorTool.POSITION_PHOTO and is_adjusting_photo:
                    fill.setAlpha(32)
                elif hidden_by_step:
                    fill = QColor(229, 231, 235, 75)
                elif is_conflict:
                    fill = QColor(239, 68, 68, 175)
                elif ref_has_img:
                    fill.setAlpha(125)
                poly_item.setBrush(QBrush(fill))

            sec_col = section_accent_qcolor(piece.section_label)
            if is_active_step:
                pen = QPen(QColor("#F59E0B"), 3.2)
            elif is_merge_sel:
                pen = QPen(QColor("#EC4899"), 3.0, Qt.PenStyle.DashLine)
            elif is_conflict:
                pen = QPen(QColor("#B91C1C"), 2.4)
            else:
                pen = QPen(sec_col, 1.8)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            poly_item.setPen(pen)
            poly_item.setZValue(60.0)
            self._scene.addItem(poly_item)

            if (
                self._show_numbers
                and not hidden_by_step
                and self._tool != FPPEditorTool.POSITION_PHOTO
            ):
                cx, cy = polygon_interior_point(piece.points)
                pos = self._norm_to_scene((cx, cy))
                lbl = f"{piece.section_label}{piece.piece_number}"
                txt = QGraphicsSimpleTextItem(lbl)
                txt.setFont(label_font)
                lum = 0.299 * fill.red() + 0.587 * fill.green() + 0.114 * fill.blue()
                txt.setBrush(
                    QBrush(QColor("#FFFFFF" if (lum < 125 or is_conflict) else "#111827"))
                )
                br = txt.boundingRect()
                txt.setPos(pos.x() - br.width() * 0.5, pos.y() - br.height() * 0.5)
                txt.setZValue(65.0)
                self._scene.addItem(txt)

        # Photo transform handles (when positioning an unlocked reference photo)
        if (
            self._tool == FPPEditorTool.POSITION_PHOTO
            and is_adjusting_photo
            and self._ref_pixmap is not None
        ):
            tx = self._reference_photo_transform(rect)
            pw = float(self._ref_pixmap.width())
            ph = float(self._ref_pixmap.height())
            tl = tx.map(QPointF(0.0, 0.0))
            tr = tx.map(QPointF(pw, 0.0))
            br = tx.map(QPointF(pw, ph))
            bl = tx.map(QPointF(0.0, ph))
            top_mid = tx.map(QPointF(pw * 0.5, 0.0))
            up_vec = top_mid - tx.map(QPointF(pw * 0.5, ph * 0.5))
            up_len = max(1.0, math.hypot(up_vec.x(), up_vec.y()))
            rot_pt = QPointF(
                top_mid.x() + (up_vec.x() / up_len) * 24.0,
                top_mid.y() + (up_vec.y() / up_len) * 24.0,
            )

            frame_poly = QGraphicsPolygonItem(QPolygonF([tl, tr, br, bl]))
            frame_poly.setPen(QPen(QColor("#0284C7"), 1.6, Qt.PenStyle.SolidLine))
            frame_poly.setBrush(Qt.BrushStyle.NoBrush)
            frame_poly.setZValue(80.0)
            self._scene.addItem(frame_poly)

            stem = QGraphicsLineItem(QLineF(top_mid, rot_pt))
            stem.setPen(QPen(QColor("#0284C7"), 1.5))
            stem.setZValue(82.0)
            self._scene.addItem(stem)

            h_pen = QPen(QColor("#0284C7"), 1.8)
            for name, pt in (("tl", tl), ("tr", tr), ("br", br), ("bl", bl)):
                self._ref_handles[name] = pt
                h_rect = QGraphicsRectItem(pt.x() - 5.0, pt.y() - 5.0, 10.0, 10.0)
                h_rect.setPen(h_pen)
                h_rect.setBrush(QBrush(QColor("#FFFFFF")))
                h_rect.setZValue(85.0)
                self._scene.addItem(h_rect)
            self._ref_handles["rotate"] = rot_pt
            rot_ell = QGraphicsEllipseItem(rot_pt.x() - 5.5, rot_pt.y() - 5.5, 11.0, 11.0)
            rot_ell.setPen(h_pen)
            rot_ell.setBrush(QBrush(QColor("#BAE6FD")))
            rot_ell.setZValue(86.0)
            self._scene.addItem(rot_ell)

        # Subtle snap grid dots
        if self._grid_divisions >= 2 and self._tool == FPPEditorTool.SPLIT_LINE:
            dot_pen = QPen(Qt.PenStyle.NoPen)
            dot_brush = QBrush(QColor(75, 85, 99, 105))
            for i in range(self._grid_divisions + 1):
                u = i / self._grid_divisions
                for j in range(self._grid_divisions + 1):
                    v = j / self._grid_divisions
                    p = self._norm_to_scene((u, v))
                    d = QGraphicsEllipseItem(p.x() - 1.7, p.y() - 1.7, 3.4, 3.4)
                    d.setPen(dot_pen)
                    d.setBrush(dot_brush)
                    d.setZValue(66.0)
                    self._scene.addItem(d)

        self._update_interactive_overlay()

    def _clear_interactive_overlay(self) -> None:
        for item in self._overlay_items:
            if hasattr(item, "scene") and item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._overlay_items.clear()

    def _update_interactive_overlay(self) -> None:
        """Update only lightweight hover/rubber-band items without rebuilding the scene."""
        self._clear_interactive_overlay()

        # 1. Hover piece highlight (Assign Section, Paint Fabric, Merge Pieces)
        if self._hover_piece_id is not None and self._tool in (
            FPPEditorTool.ASSIGN_SECTION,
            FPPEditorTool.PAINT_FABRIC,
            FPPEditorTool.MERGE_PIECES,
        ):
            qpoly = self._piece_polys.get(self._hover_piece_id)
            if qpoly is not None:
                if self._tool == FPPEditorTool.ASSIGN_SECTION:
                    hi_border = section_accent_qcolor(self._active_section)
                    hi_fill = QColor(hi_border)
                    hi_fill.setAlpha(65)
                elif self._tool == FPPEditorTool.PAINT_FABRIC:
                    hi_border = QColor("#2563EB")
                    hi_fill = QColor(self._active_paint_qcolor())
                    hi_fill.setAlpha(85)
                else:
                    hi_border = QColor("#EC4899")
                    hi_fill = QColor(236, 72, 153, 55)
                hi_item = QGraphicsPolygonItem(qpoly)
                hi_item.setPen(QPen(hi_border, 2.6))
                hi_item.setBrush(QBrush(hi_fill))
                hi_item.setZValue(63.0)
                self._scene.addItem(hi_item)
                self._overlay_items.append(hi_item)

        # 2. Live split-line drag rubber band & snap indicator
        if self._tool == FPPEditorTool.SPLIT_LINE:
            if self._drag_start is not None and self._drag_current is not None:
                p1 = self._norm_to_scene(self._drag_start)
                p2 = self._norm_to_scene(self._drag_current)
                line_item = QGraphicsLineItem(QLineF(p1, p2))
                line_item.setPen(QPen(QColor("#2563EB"), 2.4, Qt.PenStyle.DashLine))
                line_item.setZValue(70.0)
                self._scene.addItem(line_item)
                self._overlay_items.append(line_item)
            if self._hover_pt is not None:
                hp = self._norm_to_scene(self._hover_pt)
                ring = QGraphicsEllipseItem(hp.x() - 4.5, hp.y() - 4.5, 9.0, 9.0)
                ring.setPen(QPen(QColor("#2563EB"), 1.8))
                ring.setBrush(QBrush(QColor(37, 99, 235, 90)))
                ring.setZValue(72.0)
                self._scene.addItem(ring)
                self._overlay_items.append(ring)

    def _resolve_norm_point(self, event: QMouseEvent) -> Point:
        raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
        if self._snap_enabled:
            return self._state.snap_point(raw, grid_divisions=self._grid_divisions)
        return (round(raw[0], 5), round(raw[1], 5))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and (
            self._drag_start is not None or self._merge_first_id is not None
        ):
            self._drag_start = None
            self._drag_current = None
            self._merge_first_id = None
            self.rebuild()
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

        if event.button() == Qt.MouseButton.RightButton:
            self._drag_start = None
            self._drag_current = None
            self._merge_first_id = None
            self.rebuild()
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        pt = self._resolve_norm_point(event)
        if self._tool == FPPEditorTool.POSITION_PHOTO:
            if self.has_reference_photo and not self._ref_locked:
                spos = self.mapToScene(event.position().toPoint())
                hit_handle: str | None = None
                best_d = 12.0 / max(0.4, self._zoom_factor)
                for hname, hpt in self._ref_handles.items():
                    d = math.hypot(spos.x() - hpt.x(), spos.y() - hpt.y())
                    if d <= best_d:
                        best_d = d
                        hit_handle = hname
                self._ref_drag_start = spos
                self._ref_drag_orig = (
                    self._ref_offset_x,
                    self._ref_offset_y,
                    self._ref_scale,
                    self._ref_rotation_deg,
                )
                if hit_handle == "rotate":
                    self._ref_drag_mode = "rotate"
                elif hit_handle is not None:
                    self._ref_drag_mode = "scale"
                else:
                    self._ref_drag_mode = "move"
            event.accept()
            return
        if self._tool == FPPEditorTool.SPLIT_LINE:
            self._drag_start = pt
            self._drag_current = pt
            self._update_interactive_overlay()
        elif self._tool == FPPEditorTool.ASSIGN_SECTION:
            self._stroke_mode = "section"
            self._stroke_pre_snapshot = self._state.capture_snapshot()
            self._stroke_changed = False
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if hit is not None and self._state.assign_section(
                hit.piece_id, self._active_section, record_undo=False
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
        elif self._tool == FPPEditorTool.PAINT_FABRIC:
            self._stroke_mode = "paint"
            self._stroke_pre_snapshot = self._state.capture_snapshot()
            self._stroke_changed = False
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if hit is not None and self._state.paint_piece(
                hit.piece_id,
                color_slot=self._active_slot,
                fabric_name=self._active_fabric_name,
                record_undo=False,
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
        elif self._tool == FPPEditorTool.MERGE_PIECES:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if hit is None:
                self._merge_first_id = None
                self.rebuild()
            elif self._merge_first_id is None:
                self._merge_first_id = hit.piece_id
                self.rebuild()
            elif self._merge_first_id == hit.piece_id:
                self._merge_first_id = None
                self.rebuild()
            else:
                first_id = self._merge_first_id
                self._merge_first_id = None
                if self._state.merge_pieces(first_id, hit.piece_id):
                    self.rebuild()
                    self.state_changed.emit()
                else:
                    self.rebuild()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_panning and self._pan_start_pos is not None:
            cur = event.position().toPoint()
            delta = cur - self._pan_start_pos
            self._pan_start_pos = cur
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return

        if self._tool == FPPEditorTool.POSITION_PHOTO and self._ref_drag_mode is not None:
            spos = self.mapToScene(event.position().toPoint())
            ox, oy, oscale, orot = self._ref_drag_orig
            rect = self._canvas_rect()
            center = QPointF(rect.center().x() + ox, rect.center().y() + oy)
            if self._ref_drag_mode == "move":
                dx = spos.x() - self._ref_drag_start.x()
                dy = spos.y() - self._ref_drag_start.y()
                self.set_reference_transform(offset_x=ox + dx, offset_y=oy + dy)
            elif self._ref_drag_mode == "scale":
                start_d = max(
                    8.0,
                    math.hypot(
                        self._ref_drag_start.x() - center.x(),
                        self._ref_drag_start.y() - center.y(),
                    ),
                )
                cur_d = max(4.0, math.hypot(spos.x() - center.x(), spos.y() - center.y()))
                self.set_reference_transform(scale=oscale * (cur_d / start_d))
            elif self._ref_drag_mode == "rotate":
                a0 = math.degrees(
                    math.atan2(
                        self._ref_drag_start.y() - center.y(),
                        self._ref_drag_start.x() - center.x(),
                    )
                )
                a1 = math.degrees(math.atan2(spos.y() - center.y(), spos.x() - center.x()))
                new_rot = orot + (a1 - a0)
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    new_rot = round(new_rot / 15.0) * 15.0
                self.set_reference_transform(rotation_deg=new_rot)
            event.accept()
            return

        # Click-and-drag multi-piece Assign Section or Paint Fabric
        if self._stroke_mode == "section" and self._tool == FPPEditorTool.ASSIGN_SECTION:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            self._hover_piece_id = hit.piece_id if hit is not None else None
            if hit is not None and self._state.assign_section(
                hit.piece_id, self._active_section, record_undo=False
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
            event.accept()
            return

        if self._stroke_mode == "paint" and self._tool == FPPEditorTool.PAINT_FABRIC:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            self._hover_piece_id = hit.piece_id if hit is not None else None
            if hit is not None and self._state.paint_piece(
                hit.piece_id,
                color_slot=self._active_slot,
                fabric_name=self._active_fabric_name,
                record_undo=False,
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
            event.accept()
            return

        if self._tool == FPPEditorTool.SPLIT_LINE:
            pt = self._resolve_norm_point(event)
            self._hover_pt = pt
            if self._drag_start is not None:
                self._drag_current = pt
            self._update_interactive_overlay()
        elif self._tool in (
            FPPEditorTool.ASSIGN_SECTION,
            FPPEditorTool.PAINT_FABRIC,
            FPPEditorTool.MERGE_PIECES,
        ):
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            new_hover = hit.piece_id if hit is not None else None
            if new_hover != self._hover_piece_id:
                self._hover_piece_id = new_hover
                self._update_interactive_overlay()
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

        if self._stroke_mode is not None and event.button() == Qt.MouseButton.LeftButton:
            self._stroke_mode = None
            if self._stroke_changed and self._stroke_pre_snapshot is not None:
                self._state.push_manual_undo_snapshot(self._stroke_pre_snapshot)
                self.state_changed.emit()
            self._stroke_pre_snapshot = None
            self._stroke_changed = False
            event.accept()
            return

        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._tool == FPPEditorTool.POSITION_PHOTO
            and self._ref_drag_mode is not None
        ):
            self._ref_drag_mode = None
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._tool == FPPEditorTool.SPLIT_LINE
            and self._drag_start is not None
        ):
            end_pt = self._resolve_norm_point(event)
            start_pt = self._drag_start
            self._drag_start = None
            self._drag_current = None
            splits = self._state.add_split_line(start_pt, end_pt)
            self.rebuild()
            if splits > 0:
                self.state_changed.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: object) -> None:
        if self._hover_piece_id is not None or (
            self._hover_pt is not None and self._drag_start is None
        ):
            self._hover_piece_id = None
            if self._drag_start is None:
                self._hover_pt = None
            self._update_interactive_overlay()
        super().leaveEvent(event)  # type: ignore[arg-type]

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        # In Adjust Photo mode (without Ctrl), wheel scales the reference photo directly
        if (
            self._tool == FPPEditorTool.POSITION_PHOTO
            and self.has_reference_photo
            and not self._ref_locked
            and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        ):
            factor = 1.08 if delta > 0 else (1.0 / 1.08)
            self.set_reference_transform(scale=self._ref_scale * factor)
            event.accept()
            return
        # Otherwise wheel zooms the drafting canvas smoothly
        factor = 1.15 if delta > 0 else (1.0 / 1.15)
        self.set_zoom(self._zoom_factor * factor)
        event.accept()


class FPPDesignerDialog(QDialog):
    """Studio-consistent Foundation Paper Piecing Designer Workshop."""

    def __init__(
        self,
        *,
        initial_pattern: FPPPattern | None = None,
        fabrics: list[Fabric] | None = None,
        blocks: list[Block] | None = None,
        stash_ids: set[int] | None = None,
        dark_mode: bool | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._fabrics = list(fabrics or [])
        self._blocks = list(blocks or [])
        self._stash_ids: set[int] = set(stash_ids or ())
        self._fabrics_by_name: dict[str, Fabric] = {f.name: f for f in self._fabrics}
        default_slot_names = ("Indigo", "Snow", "Ochre", "Sage", "Terracotta", "Slate")
        self._slot_fabrics: dict[int, Fabric] = {
            slot_num: make_sketch_fabric(
                hex_col,
                default_slot_names[(slot_num - 1) % len(default_slot_names)],
            )
            for slot_num, hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1)
        }
        self._active_fabric_override: Fabric | None = None
        self._dark_mode: bool = (
            bool(dark_mode)
            if dark_mode is not None
            else (getattr(parent, "current_theme", "light") == "dark")
        )
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        self._editing_library_id: int | None = (
            initial_pattern.source_library_id
            if (initial_pattern is not None and not initial_pattern.is_builtin)
            else None
        )
        self._place_after_save: bool = False

        if initial_pattern is not None:
            self._state = FPPDesignerState.from_pattern(initial_pattern)
            if initial_pattern.is_builtin:
                self._state.name = f"{initial_pattern.name} Copy"
        else:
            self._state = FPPDesignerState()

        self.setWindowTitle("FPP Designer Studio — Foundation Paper Piecing")
        self.resize(1060, 720)

        # ---- Left Vertical Icon-First Tool Rail (matches MainWindow & Block Designer) ----
        tool_rail = QWidget()
        tool_rail.setFixedWidth(46)
        tool_rail.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-right: 1px solid {palette.border};"
        )
        rail_layout = QVBoxLayout(tool_rail)
        rail_layout.setContentsMargins(6, 8, 6, 8)
        rail_layout.setSpacing(6)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)

        self.btn_split = self._make_tool_btn(
            render_ui_icon("draw_seam", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.SPLIT_LINE],
            FPPEditorTool.SPLIT_LINE,
        )
        self.btn_section = self._make_tool_btn(
            render_ui_icon("add_layer", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.ASSIGN_SECTION],
            FPPEditorTool.ASSIGN_SECTION,
        )
        self.btn_paint = self._make_tool_btn(
            render_ui_icon("paint_slot", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.PAINT_FABRIC],
            FPPEditorTool.PAINT_FABRIC,
        )
        self.btn_merge = self._make_tool_btn(
            render_ui_icon("erase", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.MERGE_PIECES],
            FPPEditorTool.MERGE_PIECES,
        )
        self.btn_photo = self._make_tool_btn(
            render_tool_icon("select_cells", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.POSITION_PHOTO],
            FPPEditorTool.POSITION_PHOTO,
        )
        self.btn_split.setChecked(True)
        self.btn_photo.setEnabled(False)

        for btn in (
            self.btn_split,
            self.btn_section,
            self.btn_paint,
            self.btn_merge,
            self.btn_photo,
        ):
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)

        # ---- Center Canvas ----
        self.canvas = FPPEditorCanvas(
            self._state,
            fabrics_by_name=self._fabrics_by_name,
            slot_fabrics=self._slot_fabrics,
            dark_mode=self._dark_mode,
            parent=self,
        )
        self.canvas.state_changed.connect(self._sync_ui_from_state)
        self.canvas.ref_transform_changed.connect(self._sync_ref_controls)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)

        # ---- Top Context-Sensitive Options Bar (matches MainWindow ToolOptionsBar) ----
        options_bar = QWidget()
        options_bar.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-bottom: 1px solid {palette.border};"
        )
        opt_layout = QHBoxLayout(options_bar)
        opt_layout.setContentsMargins(10, 5, 10, 5)
        opt_layout.setSpacing(6)

        self.tool_badge = QLabel(FPP_TOOL_TITLES[FPPEditorTool.SPLIT_LINE])
        self.tool_badge.setToolTip("Active FPP drafting tool — switch via left rail or shortcuts")
        badge_bg = "#323742" if self._dark_mode else "#E2E8F0"
        badge_fg = "#F3F4F6" if self._dark_mode else "#1E293B"
        self.tool_badge.setStyleSheet(
            f"font-weight: 600; padding: 3px 8px; border-radius: 3px; "
            f"background-color: {badge_bg}; color: {badge_fg}; border: none;"
        )
        opt_layout.addWidget(self.tool_badge)

        # Contextual: Split Line controls
        self.snap_check = QCheckBox("Snap")
        self.snap_check.setStyleSheet("border: none;")
        self.snap_check.setChecked(True)
        self.snap_check.setToolTip("Snap cut lines to existing vertices, edges, and grid")
        self.snap_check.toggled.connect(self._on_snap_toggled)

        self.grid_combo = QComboBox()
        for lbl, divs in (("Grid Off", 0), ("4×4", 4), ("8×8", 8), ("12×12", 12), ("16×16", 16)):
            self.grid_combo.addItem(lbl, divs)
        self.grid_combo.setCurrentIndex(2)  # 8x8
        self.grid_combo.currentIndexChanged.connect(self._on_grid_changed)

        # Contextual: Assign Section quick color-coded chips (A-F)
        self._lbl_quick_sec = QLabel("Section:")
        self._lbl_quick_sec.setStyleSheet("border: none;")
        self._section_chip_group = QButtonGroup(self)
        self._section_chip_group.setExclusive(True)
        self.section_chip_buttons: dict[str, QPushButton] = {}
        for idx, ch in enumerate(("A", "B", "C", "D", "E", "F"), start=1):
            hex_col = SECTION_ACCENT_COLORS[ch]
            cbtn = QPushButton(ch)
            cbtn.setCheckable(True)
            cbtn.setFixedSize(26, 24)
            cbtn.setToolTip(
                f"Section {ch} (Key {idx}) — click or drag pieces to assign to Section {ch}"
            )
            cbtn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; color: #FFFFFF; "
                f"padding: 0px; border: 1px solid {palette.border_strong}; "
                "border-radius: 3px; font-weight: 700; } "
                f"QPushButton:checked {{ border: 2.5px solid {palette.text_primary}; }}"
            )
            cbtn.clicked.connect(lambda _c=False, sec=ch: self._select_section_chip(sec))
            self._section_chip_group.addButton(cbtn)
            self.section_chip_buttons[ch] = cbtn
        self.section_chip_buttons["A"].setChecked(True)

        # Contextual: Paint Fabric quick color slot chips (1-6)
        self._lbl_quick_slot = QLabel("Slot:")
        self._lbl_quick_slot.setStyleSheet("border: none;")
        self._slot_chip_group = QButtonGroup(self)
        self._slot_chip_group.setExclusive(True)
        self.slot_chip_buttons: list[QPushButton] = []
        for slot_num, _hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1):
            sbtn = QPushButton(str(slot_num))
            sbtn.setCheckable(True)
            sbtn.setFixedSize(26, 24)
            sbtn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            sbtn.customContextMenuRequested.connect(
                lambda _pos, s=slot_num: self.pick_slot_fabric(s)
            )
            sbtn.clicked.connect(lambda _c=False, s=slot_num: self._select_slot_chip(s))
            self._slot_chip_group.addButton(sbtn, slot_num)
            self.slot_chip_buttons.append(sbtn)
        self.slot_chip_buttons[0].setChecked(True)

        self.btn_pick_fpp_fabric = QPushButton("Fabric / Color…")
        self.btn_pick_fpp_fabric.setIconSize(QSize(16, 16))
        self.btn_pick_fpp_fabric.setToolTip(
            "Choose any Library Fabric or ideal Sketch Color for painting pieces "
            "(right-click any slot chip 1–6 to assign that slot)"
        )
        self.btn_pick_fpp_fabric.clicked.connect(self.pick_active_fabric_or_color)

        # Contextual: Merge / Photo inline helpers
        self._merge_inline_label = QLabel(
            "Click two adjacent pieces to merge across their shared seam"
        )
        self._merge_inline_label.setStyleSheet(
            f"color: {palette.text_secondary}; border: none;"
        )

        self._quick_set_crop_btn = QPushButton("Set && Crop Photo")
        self._quick_set_crop_btn.setToolTip(
            "Commit photo transform and crop cleanly to the FPP frame"
        )
        self._quick_set_crop_btn.clicked.connect(self._on_toggle_set_crop_ref)
        self._quick_fit_photo_btn = QPushButton("Fit Photo")
        self._quick_fit_photo_btn.setToolTip("Scale photo proportionally to fit the FPP frame")
        self._quick_fit_photo_btn.clicked.connect(self.canvas.fit_reference_photo_to_canvas)
        self._quick_reset_photo_btn = QPushButton("100%")
        self._quick_reset_photo_btn.setToolTip("Reset photo to unmodified native 100% scale")
        self._quick_reset_photo_btn.clicked.connect(self.canvas.reset_reference_photo_transform)

        opt_layout.addWidget(self.snap_check)
        opt_layout.addWidget(self.grid_combo)
        opt_layout.addWidget(self._lbl_quick_sec)
        for cbtn in self.section_chip_buttons.values():
            opt_layout.addWidget(cbtn)
        opt_layout.addWidget(self._lbl_quick_slot)
        for sbtn in self.slot_chip_buttons:
            opt_layout.addWidget(sbtn)
        opt_layout.addWidget(self.btn_pick_fpp_fabric)
        opt_layout.addWidget(self._merge_inline_label)
        opt_layout.addWidget(self._quick_set_crop_btn)
        opt_layout.addWidget(self._quick_fit_photo_btn)
        opt_layout.addWidget(self._quick_reset_photo_btn)
        opt_layout.addStretch(1)

        # Global right-aligned studio actions
        self.undo_btn = self._make_icon_action_btn("undo", "Undo (Ctrl+Z) — undo last FPP edit")
        self.undo_btn.clicked.connect(self._on_undo)
        self.redo_btn = self._make_icon_action_btn("redo", "Redo (Ctrl+Y) — redo undone FPP edit")
        self.redo_btn.clicked.connect(self._on_redo)
        self.clear_btn = self._make_icon_action_btn(
            "trash", "Clear Canvas — reset all seams back to a single blank square (Undoable)"
        )
        self.clear_btn.clicked.connect(self._on_clear_canvas)

        self.show_numbers_check = QCheckBox("Numbers")
        self.show_numbers_check.setStyleSheet("border: none;")
        self.show_numbers_check.setChecked(True)
        self.show_numbers_check.setToolTip("Show or hide section/piece numbers (A1, A2…) on canvas")
        self.show_numbers_check.toggled.connect(self.canvas.set_show_numbers)

        self.btn_zoom_out = self._make_icon_action_btn(
            "zoom_out", "Zoom Out (Ctrl+-) — zoom out the FPP canvas"
        )
        self.btn_zoom_fit = self._make_icon_action_btn(
            "zoom_fit", "Fit Canvas (Ctrl+0) — fit entire FPP pattern in view"
        )
        self.btn_zoom_in = self._make_icon_action_btn(
            "zoom_in", "Zoom In (Ctrl++) — zoom in for detailed line splits"
        )
        self.btn_zoom_out.clicked.connect(self.canvas.zoom_out)
        self.btn_zoom_fit.clicked.connect(self.canvas.fit_view)
        self.btn_zoom_in.clicked.connect(self.canvas.zoom_in)

        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.undo_btn)
        opt_layout.addWidget(self.redo_btn)
        opt_layout.addWidget(self.clear_btn)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.show_numbers_check)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_zoom_out)
        opt_layout.addWidget(self.btn_zoom_fit)
        opt_layout.addWidget(self.btn_zoom_in)

        # ---- Right Scrollable Studio Inspector (CollapsibleSections) ----
        inspector_scroll = QScrollArea()
        inspector_scroll.setWidgetResizable(True)
        inspector_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inspector_scroll.setFixedWidth(352)
        inspector_scroll.setStyleSheet(
            f"QScrollArea {{ background-color: {palette.surface_bg}; "
            f"border: none; border-left: 1px solid {palette.border}; }}"
        )

        inspector_host = QWidget()
        inspector_host.setStyleSheet(f"background-color: {palette.surface_bg};")
        right_layout = QVBoxLayout(inspector_host)
        right_layout.setContentsMargins(10, 8, 10, 10)
        right_layout.setSpacing(10)

        # 1. Pattern Details
        self.details_section = CollapsibleSection("Pattern Details", expanded=True)
        self.details_section.set_dark_mode(self._dark_mode)
        info_form = QFormLayout(self.details_section.body)
        info_form.setContentsMargins(2, 6, 2, 4)
        info_form.setSpacing(6)

        self.name_edit = QLineEdit(self._state.name)
        self.name_edit.setCursorPosition(0)
        self.name_edit.textChanged.connect(self._on_meta_changed)
        dims_row = QHBoxLayout()
        dims_row.setSpacing(6)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 96.0)
        self.width_spin.setDecimals(2)
        self.width_spin.setSuffix('"')
        self.width_spin.setValue(self._state.width_in)
        self.width_spin.valueChanged.connect(self._on_meta_changed)
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(1.0, 96.0)
        self.height_spin.setDecimals(2)
        self.height_spin.setSuffix('"')
        self.height_spin.setValue(self._state.height_in)
        self.height_spin.valueChanged.connect(self._on_meta_changed)
        dims_row.addWidget(self.width_spin)
        dims_row.addWidget(QLabel("×"))
        dims_row.addWidget(self.height_spin)
        dims_row.addStretch(1)
        self.notes_edit = QLineEdit(self._state.notes)
        self.notes_edit.setCursorPosition(0)
        self.notes_edit.setPlaceholderText("Optional assembly or seam notes")
        self.notes_edit.textChanged.connect(self._on_meta_changed)
        info_form.addRow("Name:", self.name_edit)
        info_form.addRow("Finished Size:", dims_row)
        info_form.addRow("Notes:", self.notes_edit)
        right_layout.addWidget(self.details_section)

        # 2. Sections & Y-Seam Validator
        self.sections_section = CollapsibleSection("Sections & Y-Seam Validator", expanded=True)
        self.sections_section.set_dark_mode(self._dark_mode)
        sec_layout = QVBoxLayout(self.sections_section.body)
        sec_layout.setContentsMargins(2, 6, 2, 4)
        sec_layout.setSpacing(6)

        sec_row = QHBoxLayout()
        sec_row.addWidget(QLabel("Active:"))
        self.section_combo = QComboBox()
        for ch in ("A", "B", "C", "D", "E", "F"):
            self.section_combo.addItem(f"Section {ch}", ch)
        self.section_combo.currentIndexChanged.connect(self._on_section_combo_changed)
        self.auto_number_btn = QPushButton("Auto-Number")
        self.auto_number_btn.setToolTip(
            "Recompute guaranteed straight-line FPP sewing order (1..N) for every valid section"
        )
        self.auto_number_btn.clicked.connect(self._on_auto_number)
        sec_row.addWidget(self.section_combo, 1)
        sec_row.addWidget(self.auto_number_btn)
        sec_layout.addLayout(sec_row)

        self.validation_label = QLabel()
        self.validation_label.setWordWrap(True)
        self.validation_label.setStyleSheet("padding: 6px; border-radius: 4px;")
        sec_layout.addWidget(self.validation_label)

        step_row = QHBoxLayout()
        self.step_preview_check = QCheckBox("Step-Through Sewing:")
        self.step_preview_check.setToolTip(
            "Walk piece-by-piece through the active section's FPP sewing order"
        )
        self.step_preview_check.toggled.connect(self._sync_step_preview)
        self.step_label = QLabel("All")
        self.step_label.setStyleSheet(f"color: {palette.text_secondary};")
        step_row.addWidget(self.step_preview_check)
        step_row.addStretch(1)
        step_row.addWidget(self.step_label)
        sec_layout.addLayout(step_row)

        self.step_slider = QSlider(Qt.Orientation.Horizontal)
        self.step_slider.setRange(1, 1)
        self.step_slider.setEnabled(False)
        self.step_slider.valueChanged.connect(self._sync_step_preview)
        sec_layout.addWidget(self.step_slider)
        right_layout.addWidget(self.sections_section)

        # 3. Piece Color / Fabric
        self.paint_section = CollapsibleSection("Piece Color / Fabric", expanded=True)
        self.paint_section.set_dark_mode(self._dark_mode)
        paint_layout = QVBoxLayout(self.paint_section.body)
        paint_layout.setContentsMargins(2, 6, 2, 4)
        paint_layout.setSpacing(6)

        paint_form = QFormLayout()
        paint_form.setContentsMargins(0, 0, 0, 0)
        paint_form.setSpacing(6)

        self.slot_combo = QComboBox()
        for slot in range(1, 7):
            self.slot_combo.addItem(f"Color Slot {slot}", slot)
        self.slot_combo.currentIndexChanged.connect(self._on_paint_choice_changed)

        self.active_fabric_btn = QPushButton("Choose Fabric / Color…")
        self.active_fabric_btn.setIconSize(QSize(18, 18))
        self.active_fabric_btn.setStyleSheet("text-align: left; padding: 3px 6px;")
        self.active_fabric_btn.setToolTip(
            "Browse all Library Fabrics (with search & swatch grid) or pick an ideal Sketch Color"
        )
        self.active_fabric_btn.clicked.connect(self.pick_active_fabric_or_color)

        paint_form.addRow("Color Slot:", self.slot_combo)
        paint_form.addRow("Fill:", self.active_fabric_btn)
        paint_layout.addLayout(paint_form)

        fpp_paint_btns = QHBoxLayout()
        fpp_paint_btns.setSpacing(4)
        self.match_closest_fpp_btn = QPushButton("Find Closest Fabric…")
        self.match_closest_fpp_btn.setToolTip(
            "Find the closest real library or stash fabric for the active slot or sketch color"
        )
        self.match_closest_fpp_btn.setEnabled(bool(self._fabrics))
        self.match_closest_fpp_btn.clicked.connect(self._on_match_closest_fpp_fabric)
        self.clear_fabric_override_btn = QPushButton("Use Slot")
        self.clear_fabric_override_btn.setToolTip(
            "Paint pieces using only the slot number without a fixed fabric name override"
        )
        self.clear_fabric_override_btn.clicked.connect(self._on_clear_fabric_override)
        fpp_paint_btns.addWidget(self.match_closest_fpp_btn, 1)
        fpp_paint_btns.addWidget(self.clear_fabric_override_btn)
        paint_layout.addLayout(fpp_paint_btns)
        right_layout.addWidget(self.paint_section)

        # 4. Reference Tracing Photo (collapsed until used; auto-expands when loaded!)
        self.ref_section = CollapsibleSection("Reference Tracing Photo", expanded=False)
        self.ref_section.set_dark_mode(self._dark_mode)
        ref_layout = QVBoxLayout(self.ref_section.body)
        ref_layout.setContentsMargins(2, 6, 2, 4)
        ref_layout.setSpacing(6)

        ref_btns = QHBoxLayout()
        self.load_ref_btn = QPushButton("Load Photo…")
        self.load_ref_btn.setToolTip(
            "Load an unmodified photo to move, scale, and rotate before cropping to the FPP frame"
        )
        self.load_ref_btn.clicked.connect(self._on_load_ref_photo)
        self.set_crop_ref_btn = QPushButton("Set && Crop Photo")
        self.set_crop_ref_btn.setEnabled(False)
        self.set_crop_ref_btn.setToolTip(
            "Lock the photo position and crop it cleanly to the FPP pattern boundary"
        )
        self.set_crop_ref_btn.clicked.connect(self._on_toggle_set_crop_ref)
        self.clear_ref_btn = QPushButton("Clear")
        self.clear_ref_btn.setEnabled(False)
        self.clear_ref_btn.clicked.connect(self._on_clear_ref_photo)
        ref_btns.addWidget(self.load_ref_btn)
        ref_btns.addWidget(self.set_crop_ref_btn)
        ref_btns.addWidget(self.clear_ref_btn)
        ref_layout.addLayout(ref_btns)

        self._syncing_ref_ui = False
        ref_tx_row = QHBoxLayout()
        self.ref_scale_spin = QDoubleSpinBox()
        self.ref_scale_spin.setRange(5.0, 600.0)
        self.ref_scale_spin.setDecimals(0)
        self.ref_scale_spin.setSingleStep(10.0)
        self.ref_scale_spin.setSuffix("%")
        self.ref_scale_spin.setValue(100.0)
        self.ref_scale_spin.setToolTip("Reference photo scale (100% = unmodified native size)")
        self.ref_scale_spin.valueChanged.connect(self._on_ref_spin_changed)

        self.ref_rot_spin = QDoubleSpinBox()
        self.ref_rot_spin.setRange(-180.0, 180.0)
        self.ref_rot_spin.setDecimals(1)
        self.ref_rot_spin.setSingleStep(5.0)
        self.ref_rot_spin.setSuffix("°")
        self.ref_rot_spin.setValue(0.0)
        self.ref_rot_spin.setToolTip("Rotate reference photo to straighten before cropping")
        self.ref_rot_spin.valueChanged.connect(self._on_ref_spin_changed)

        self.ref_fit_btn = QPushButton("Fit")
        self.ref_fit_btn.setToolTip("Proportionally fit photo inside FPP frame (no distortion)")
        self.ref_fit_btn.clicked.connect(self.canvas.fit_reference_photo_to_canvas)
        self.ref_reset_btn = QPushButton("100%")
        self.ref_reset_btn.setToolTip("Reset to unmodified 100% scale, centered, 0° rotation")
        self.ref_reset_btn.clicked.connect(self.canvas.reset_reference_photo_transform)

        ref_tx_row.addWidget(QLabel("Scale:"))
        ref_tx_row.addWidget(self.ref_scale_spin)
        ref_tx_row.addWidget(QLabel("Rot:"))
        ref_tx_row.addWidget(self.ref_rot_spin)
        ref_tx_row.addWidget(self.ref_fit_btn)
        ref_tx_row.addWidget(self.ref_reset_btn)
        ref_layout.addLayout(ref_tx_row)

        ref_opt_row = QHBoxLayout()
        self.ref_flip_h_check = QCheckBox("Flip H")
        self.ref_flip_h_check.toggled.connect(self._on_ref_flip_toggled)
        self.ref_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.ref_opacity_slider.setRange(10, 95)
        self.ref_opacity_slider.setValue(50)
        self.ref_opacity_slider.setToolTip("Reference photo opacity")
        self.ref_opacity_slider.valueChanged.connect(self._on_ref_opacity_changed)
        ref_opt_row.addWidget(self.ref_flip_h_check)
        ref_opt_row.addWidget(QLabel("Opacity:"))
        ref_opt_row.addWidget(self.ref_opacity_slider, 1)
        ref_layout.addLayout(ref_opt_row)
        right_layout.addWidget(self.ref_section)

        # 5. Start From Existing Block (collapsed by default; hidden if no library blocks)
        self.template_section = CollapsibleSection("Start From Block", expanded=False)
        self.template_section.set_dark_mode(self._dark_mode)
        tmpl_layout = QVBoxLayout(self.template_section.body)
        tmpl_layout.setContentsMargins(2, 6, 2, 4)
        tmpl_layout.setSpacing(6)
        self.import_block_combo = QComboBox()
        self.import_block_combo.addItem("Choose a quilt block…", None)
        for blk in self._blocks:
            self.import_block_combo.addItem(blk.name, blk)
        self.import_block_combo.currentIndexChanged.connect(self._on_start_from_block)
        tmpl_layout.addWidget(self.import_block_combo)
        if not self._blocks:
            self.template_section.setVisible(False)
        right_layout.addWidget(self.template_section)
        right_layout.addStretch(1)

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
        self.hint_label = QLabel(FPP_TOOL_HINTS[FPPEditorTool.SPLIT_LINE])
        self.hint_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
        self.zoom_label = QLabel("Zoom: 100%")
        self.zoom_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
        status_row.addWidget(self.hint_label, 1)
        status_row.addWidget(self.zoom_label)
        footer_layout.addLayout(status_row)

        btn_row = QHBoxLayout()
        self.export_pdf_btn = QPushButton("Export Mirrored FPP PDF…")
        self.export_pdf_btn.setToolTip(
            "Export Page 1 Assembly Key + 1:1 mirrored printable FPP templates"
        )
        self.export_pdf_btn.clicked.connect(self._on_export_fpp_pdf)
        btn_row.addWidget(self.export_pdf_btn)
        btn_row.addStretch(1)

        self.save_btn = QPushButton("Save to FPP Library")
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._on_save_only)
        self.save_place_btn = QPushButton("Save && Place on Quilt")
        self.save_place_btn.clicked.connect(self._on_save_and_place)
        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.save_place_btn)
        btn_row.addWidget(self.cancel_btn)
        footer_layout.addLayout(btn_row)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(options_bar)
        root.addLayout(workspace_row, 1)
        root.addWidget(footer)

        # Guarded Shortcuts (never hijack typing in Name, Notes, or SpinBoxes!)
        QShortcut(
            QKeySequence("S"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.SPLIT_LINE),
        )
        QShortcut(
            QKeySequence("A"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.ASSIGN_SECTION),
        )
        QShortcut(
            QKeySequence("P"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.PAINT_FABRIC),
        )
        QShortcut(
            QKeySequence("E"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.MERGE_PIECES),
        )
        QShortcut(
            QKeySequence("M"),
            self,
            activated=lambda: (
                self._guarded_tool(FPPEditorTool.POSITION_PHOTO)
                if self.canvas.has_reference_photo and not self.canvas.reference_photo_locked
                else None
            ),
        )
        for num in range(1, 7):
            QShortcut(
                QKeySequence(str(num)),
                self,
                activated=lambda n=num: self._shortcut_digit(n),
            )
        QShortcut(QKeySequence("Ctrl+0"), self, activated=self.canvas.fit_view)
        QShortcut(QKeySequence("Ctrl++"), self, activated=self.canvas.zoom_in)
        QShortcut(QKeySequence("Ctrl+="), self, activated=self.canvas.zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self, activated=self.canvas.zoom_out)
        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self._on_undo)
        QShortcut(QKeySequence.StandardKey.Redo, self, activated=self._on_redo)

        self._sync_paint_ui()
        self._update_contextual_options(FPPEditorTool.SPLIT_LINE)
        self._sync_ui_from_state()
        self._sync_ref_controls()

    def _make_tool_btn(
        self,
        icon: object,
        tooltip: str,
        tool: FPPEditorTool,
    ) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setCheckable(True)
        btn.setIcon(icon)  # type: ignore[arg-type]
        btn.setIconSize(QSize(18, 18))
        btn.setFixedSize(34, 32)
        btn.setToolTip(tooltip)
        btn.clicked.connect(lambda _c=False, t=tool: self.set_tool(t))
        self.tool_group.addButton(btn)
        return btn

    def _make_icon_action_btn(self, icon_name: str, tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setIcon(render_ui_icon(icon_name, size=16, dark_mode=self._dark_mode))
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 26)
        btn.setToolTip(tooltip)
        return btn

    def _is_typing_in_input(self) -> bool:
        focus_w = self.focusWidget()
        return isinstance(focus_w, (QLineEdit, QDoubleSpinBox))

    def _guarded_tool(self, tool: FPPEditorTool) -> None:
        if self._is_typing_in_input():
            return
        self.set_tool(tool)

    def _shortcut_digit(self, num: int) -> None:
        if self._is_typing_in_input():
            return
        if self.canvas._tool == FPPEditorTool.ASSIGN_SECTION:
            letters = ("A", "B", "C", "D", "E", "F")
            if 1 <= num <= len(letters):
                self._select_section_chip(letters[num - 1])
        else:
            self._select_slot_chip(num)

    def _on_zoom_changed(self, factor: float) -> None:
        self.zoom_label.setText(f"Zoom: {round(factor * 100.0)}%")

    def _update_contextual_options(self, tool: FPPEditorTool) -> None:
        self.tool_badge.setText(FPP_TOOL_TITLES[tool])
        show_split = tool == FPPEditorTool.SPLIT_LINE
        show_sec = tool == FPPEditorTool.ASSIGN_SECTION
        show_paint = tool == FPPEditorTool.PAINT_FABRIC
        show_merge = tool == FPPEditorTool.MERGE_PIECES
        show_photo = tool == FPPEditorTool.POSITION_PHOTO

        self.snap_check.setVisible(show_split)
        self.grid_combo.setVisible(show_split)

        self._lbl_quick_sec.setVisible(show_sec)
        for cbtn in self.section_chip_buttons.values():
            cbtn.setVisible(show_sec)

        self._lbl_quick_slot.setVisible(show_paint)
        for sbtn in self.slot_chip_buttons:
            sbtn.setVisible(show_paint)
        self.btn_pick_fpp_fabric.setVisible(show_paint)

        self._merge_inline_label.setVisible(show_merge)
        self._quick_set_crop_btn.setVisible(show_photo)
        self._quick_fit_photo_btn.setVisible(show_photo)
        self._quick_reset_photo_btn.setVisible(show_photo)

    def _select_section_chip(self, sec_label: str) -> None:
        idx = self.section_combo.findData(sec_label)
        if idx >= 0:
            self.section_combo.setCurrentIndex(idx)
        btn = self.section_chip_buttons.get(sec_label)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        self.set_tool(FPPEditorTool.ASSIGN_SECTION)

    def _select_slot_chip(self, slot: int) -> None:
        idx = self.slot_combo.findData(slot)
        if idx >= 0:
            self.slot_combo.setCurrentIndex(idx)
        slot_fab = self._slot_fabrics.get(slot)
        if slot_fab is not None and not is_sketch_fabric(slot_fab):
            self._active_fabric_override = slot_fab
        else:
            self._active_fabric_override = None
        if 1 <= slot <= len(self.slot_chip_buttons):
            self.slot_chip_buttons[slot - 1].setChecked(True)
        self._sync_paint_ui()
        self.set_tool(FPPEditorTool.PAINT_FABRIC)

    def set_slot_fabric(self, slot: int, fabric: Fabric) -> None:
        """Assign a Library Fabric or Sketch Color to an FPP color slot."""
        self._slot_fabrics[slot] = fabric
        self._fabrics_by_name[fabric.name] = fabric
        if not is_sketch_fabric(fabric):
            self._active_fabric_override = fabric
        else:
            self._active_fabric_override = fabric
        idx = self.slot_combo.findData(slot)
        if idx >= 0:
            self.slot_combo.blockSignals(True)
            self.slot_combo.setCurrentIndex(idx)
            self.slot_combo.blockSignals(False)
        if 1 <= slot <= len(self.slot_chip_buttons):
            self.slot_chip_buttons[slot - 1].setChecked(True)
        self._sync_paint_ui()
        self.canvas.rebuild()

    def pick_slot_fabric(self, slot: int) -> bool:
        """Open the shared Fabrics | Colors picker for an FPP slot."""
        cur = self._slot_fabrics.get(slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._fabrics,
            current_fabric=cur,
            current_color_hex=(
                cur.color_hex
                if cur is not None
                else DEFAULT_SLOT_COLORS[(slot - 1) % len(DEFAULT_SLOT_COLORS)]
            ),
            stash_ids=self._stash_ids,
            title=f"FPP Slot {slot} — Choose Fabric or Sketch Color",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        chosen = dlg.selected_fabric()
        if chosen is None:
            return False
        self.set_slot_fabric(slot, chosen)
        self.set_tool(FPPEditorTool.PAINT_FABRIC)
        return True

    def pick_active_fabric_or_color(self) -> bool:
        slot = int(self.slot_combo.currentData() or 1)
        return self.pick_slot_fabric(slot)

    def _on_clear_fabric_override(self) -> None:
        self._active_fabric_override = None
        self._sync_paint_ui()

    def _on_match_closest_fpp_fabric(self) -> None:
        slot = int(self.slot_combo.currentData() or 1)
        cur = self._active_fabric_override or self._slot_fabrics.get(slot)
        if cur is None or not self._fabrics:
            return
        old_name = cur.name
        dlg = MatchClosestFabricsDialog(
            target_color_hex=cur.color_hex,
            target_label=cur.name,
            library_fabrics=self._fabrics,
            stash_ids=self._stash_ids,
            exclude_name=None if is_sketch_fabric(cur) else cur.name,
            accept_button_text="Assign Matched Fabric",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        matched = dlg.selected_fabric()
        if matched is None:
            return
        # Update pieces painted with the old sketch name as well as the active slot
        if is_sketch_fabric(cur):
            for piece in self._state.pieces:
                if piece.fabric_name == old_name or (
                    not piece.fabric_name and piece.color_slot == slot
                ):
                    piece.fabric_name = matched.name
        self.set_slot_fabric(slot, matched)

    def _sync_paint_ui(self) -> None:
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        slot = int(self.slot_combo.currentData() or 1)
        for s_num, sbtn in enumerate(self.slot_chip_buttons, start=1):
            sfab = self._slot_fabrics.get(s_num)
            hex_col = (
                sfab.color_hex
                if sfab is not None
                else DEFAULT_SLOT_COLORS[(s_num - 1) % len(DEFAULT_SLOT_COLORS)]
            )
            label = sfab.name if sfab is not None else f"Slot {s_num}"
            text_color = "#111827" if QColor(hex_col).lightness() > 150 else "#FFFFFF"
            sbtn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; color: {text_color}; "
                f"padding: 0px; border: 1px solid {palette.border_strong}; "
                "border-radius: 3px; font-weight: 600; } "
                f"QPushButton:checked {{ border: 2.5px solid {palette.accent}; }}"
            )
            sbtn.setToolTip(
                f"Slot {s_num}: {label} (Key {s_num}) — right-click to pick fabric/color"
            )

        active_fab = self._active_fabric_override or self._slot_fabrics.get(slot)
        if active_fab is not None:
            ico = render_fabric_icon(active_fab, 18)
            short = (
                active_fab.name
                if len(active_fab.name) <= 18
                else f"{active_fab.name[:17]}…"
            )
            suffix = " (sketch)" if is_sketch_fabric(active_fab) else ""
            self.active_fabric_btn.setIcon(ico)
            self.active_fabric_btn.setText(f"{short}{suffix} ▾")
            self.btn_pick_fpp_fabric.setIcon(render_fabric_icon(active_fab, 16))
            self.btn_pick_fpp_fabric.setText(f"{short} ▾")
        fab_name = (
            self._active_fabric_override.name
            if self._active_fabric_override is not None
            else ""
        )
        self.canvas.set_active_paint(slot, fab_name)

    @property
    def designer_state(self) -> FPPDesignerState:
        return self._state

    @property
    def editing_library_id(self) -> int | None:
        return self._editing_library_id

    @property
    def place_after_save(self) -> bool:
        return self._place_after_save

    def build_pattern(self) -> FPPPattern:
        self._state.name = self.name_edit.text().strip() or "Custom FPP Pattern"
        self._state.width_in = self.width_spin.value()
        self._state.height_in = self.height_spin.value()
        self._state.notes = self.notes_edit.text().strip()
        return self._state.to_pattern()

    def set_tool(self, tool: FPPEditorTool) -> None:
        self.canvas.set_tool(tool)
        btn_map = {
            FPPEditorTool.SPLIT_LINE: self.btn_split,
            FPPEditorTool.ASSIGN_SECTION: self.btn_section,
            FPPEditorTool.PAINT_FABRIC: self.btn_paint,
            FPPEditorTool.MERGE_PIECES: self.btn_merge,
            FPPEditorTool.POSITION_PHOTO: self.btn_photo,
        }
        btn_map[tool].setChecked(True)
        self._update_contextual_options(tool)
        self.hint_label.setText(FPP_TOOL_HINTS[tool])

    def _on_meta_changed(self) -> None:
        self._state.name = self.name_edit.text().strip() or "Custom FPP Pattern"
        self._state.width_in = self.width_spin.value()
        self._state.height_in = self.height_spin.value()
        self._state.notes = self.notes_edit.text().strip()
        self.canvas.rebuild()

    def _on_snap_toggled(self, checked: bool) -> None:
        self.canvas.set_snap_enabled(checked)

    def _on_grid_changed(self) -> None:
        divs = self.grid_combo.currentData()
        self.canvas.set_grid_divisions(int(divs) if divs is not None else 0)

    def _on_section_combo_changed(self) -> None:
        lbl = str(self.section_combo.currentData() or "A")
        chip = self.section_chip_buttons.get(lbl)
        if chip is not None and not chip.isChecked():
            chip.setChecked(True)
        self.canvas.set_active_section(lbl)
        self._sync_step_preview()

    def _on_paint_choice_changed(self) -> None:
        slot = int(self.slot_combo.currentData() or 1)
        if 1 <= slot <= len(self.slot_chip_buttons):
            self.slot_chip_buttons[slot - 1].setChecked(True)
        sfab = self._slot_fabrics.get(slot)
        self._active_fabric_override = (
            sfab if (sfab is not None and not is_sketch_fabric(sfab)) else None
        )
        self._sync_paint_ui()

    def _on_undo(self) -> None:
        if self._state.undo():
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_redo(self) -> None:
        if self._state.redo():
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_clear_canvas(self) -> None:
        if self._state.clear_to_blank():
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_auto_number(self) -> None:
        self._state.auto_number_all_sections()
        self.canvas.rebuild()
        self._sync_ui_from_state()

    def _on_start_from_block(self) -> None:
        blk = self.import_block_combo.currentData()
        if not isinstance(blk, Block):
            return
        self._state = FPPDesignerState.from_block(
            blk, width_in=self.width_spin.value(), height_in=self.height_spin.value()
        )
        self.name_edit.setText(self._state.name)
        self.canvas.set_state(self._state)
        self._sync_ui_from_state()
        self.import_block_combo.setCurrentIndex(0)

    def _on_load_ref_photo(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Reference Tracing Photo", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.load_reference_photo(selected)

    def load_reference_photo(self, path: str) -> bool:
        """Load an unmodified reference photo and enter free Adjust Photo mode before cropping."""
        ok = self.canvas.load_reference_image(
            path, opacity=self.ref_opacity_slider.value() / 100.0
        )
        if ok:
            self.ref_section.set_expanded(True)
            self._sync_ref_controls()
            self.set_tool(FPPEditorTool.POSITION_PHOTO)
        return ok

    def _on_toggle_set_crop_ref(self) -> None:
        if not self.canvas.has_reference_photo:
            return
        if not self.canvas.reference_photo_locked:
            self.canvas.lock_and_crop_reference_photo()
            self.set_tool(FPPEditorTool.SPLIT_LINE)
        else:
            self.canvas.unlock_reference_photo()
            self.set_tool(FPPEditorTool.POSITION_PHOTO)
        self._sync_ref_controls()

    def _on_clear_ref_photo(self) -> None:
        self.canvas.clear_reference_image()
        if self.canvas._tool == FPPEditorTool.POSITION_PHOTO:
            self.set_tool(FPPEditorTool.SPLIT_LINE)
        self._sync_ref_controls()

    def _on_ref_spin_changed(self) -> None:
        if self._syncing_ref_ui or not self.canvas.has_reference_photo:
            return
        self.canvas.set_reference_transform(
            scale=self.ref_scale_spin.value() / 100.0,
            rotation_deg=self.ref_rot_spin.value(),
        )

    def _on_ref_flip_toggled(self, checked: bool) -> None:
        if self._syncing_ref_ui or not self.canvas.has_reference_photo:
            return
        self.canvas.set_reference_transform(flip_h=checked)

    def _on_ref_opacity_changed(self, value: int) -> None:
        if self.canvas.has_reference_photo:
            self.canvas.set_reference_image(
                self.canvas._ref_image_path, opacity=value / 100.0, visible=True
            )

    def _sync_ref_controls(self) -> None:
        has_img = self.canvas.has_reference_photo
        locked = self.canvas.reference_photo_locked
        editable = has_img and not locked
        self.btn_photo.setEnabled(editable)
        self.set_crop_ref_btn.setEnabled(has_img)
        self.set_crop_ref_btn.setText("Re-Adjust Photo" if locked else "Set && Crop Photo")
        self._quick_set_crop_btn.setEnabled(has_img)
        self._quick_set_crop_btn.setText("Re-Adjust Photo" if locked else "Set && Crop Photo")
        self._quick_fit_photo_btn.setEnabled(editable)
        self._quick_reset_photo_btn.setEnabled(editable)
        self.clear_ref_btn.setEnabled(has_img)
        for w in (
            self.ref_scale_spin,
            self.ref_rot_spin,
            self.ref_fit_btn,
            self.ref_reset_btn,
            self.ref_flip_h_check,
        ):
            w.setEnabled(editable)
        self.ref_opacity_slider.setEnabled(has_img)
        self._syncing_ref_ui = True
        try:
            self.ref_scale_spin.setValue(round(self.canvas._ref_scale * 100.0, 1))
            self.ref_rot_spin.setValue(round(self.canvas._ref_rotation_deg, 1))
            self.ref_flip_h_check.setChecked(self.canvas._ref_flip_h)
        finally:
            self._syncing_ref_ui = False

    def _sync_step_preview(self) -> None:
        active_lbl = str(self.section_combo.currentData() or "A")
        sec_pieces = self._state.pieces_in_section(active_lbl)
        max_steps = max(1, len(sec_pieces))
        self.step_slider.blockSignals(True)
        self.step_slider.setRange(1, max_steps)
        if self.step_slider.value() > max_steps:
            self.step_slider.setValue(max_steps)
        self.step_slider.blockSignals(False)

        enabled = self.step_preview_check.isChecked() and bool(sec_pieces)
        self.step_slider.setEnabled(enabled)
        if enabled:
            step = self.step_slider.value()
            self.step_label.setText(f"{active_lbl}{step} / {len(sec_pieces)}")
            self.canvas.set_step_preview(active_lbl, step)
        else:
            self.step_label.setText("All")
            self.canvas.set_step_preview(None, 0)

    def _sync_ui_from_state(self) -> None:
        self.undo_btn.setEnabled(self._state.can_undo)
        self.redo_btn.setEnabled(self._state.can_redo)
        validations = self._state.validate_all_sections()
        invalid = [v for v in validations.values() if not v.is_valid]
        total_pcs = len(self._state.pieces)
        sec_summary = ", ".join(
            f"{lbl}({len(self._state.pieces_in_section(lbl))})"
            for lbl in self._state.section_labels()
        )
        if not invalid:
            self.validation_label.setText(
                f"✓ All sections valid FPP sewing order — {total_pcs} piece(s) [{sec_summary}]"
            )
            if self._dark_mode:
                self.validation_label.setStyleSheet(
                    "background: #14532D; color: #BBF7D0; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #166534;"
                )
            else:
                self.validation_label.setStyleSheet(
                    "background: #DCFCE7; color: #166534; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #BBF7D0;"
                )
        else:
            msgs = "\n".join(f"⚠ {v.message}" for v in invalid)
            self.validation_label.setText(msgs)
            if self._dark_mode:
                self.validation_label.setStyleSheet(
                    "background: #7F1D1D; color: #FECACA; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #991B1B;"
                )
            else:
                self.validation_label.setStyleSheet(
                    "background: #FEE2E2; color: #991B1B; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #FECACA;"
                )
        self._sync_step_preview()

    def _on_export_fpp_pdf(self) -> None:
        from gracie_blue.storage.export import export_fpp_pattern_pdf

        pat = self.build_pattern()
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Mirrored FPP Pattern & Assembly Key PDF",
            f"{pat.name}_fpp.pdf",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        pages = export_fpp_pattern_pdf(
            pat,
            selected,
            fabrics_by_name=self._fabrics_by_name,
        )
        if self.isVisible():
            QMessageBox.information(
                self,
                "FPP Pattern Exported",
                f"Exported {pages}-page FPP Assembly Key & 1:1 Mirrored PDF to "
                f"{Path(selected).name}.",
            )

    def _on_save_only(self) -> None:
        self._place_after_save = False
        self.accept()

    def _on_save_and_place(self) -> None:
        self._place_after_save = True
        self.accept()
