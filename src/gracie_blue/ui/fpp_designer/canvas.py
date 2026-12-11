from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QWidget,
)

from gracie_blue.geometry.block_builder import polygon_interior_point
from gracie_blue.geometry.fpp import (
    FPPDesignerPiece,
    FPPDesignerState,
    FPPSectionValidation,
)
from gracie_blue.models import (
    Fabric,
    Point,
)
from gracie_blue.ui.fpp_designer.canvas_input import FPPInputMixin
from gracie_blue.ui.fpp_designer.canvas_reference import FPPReferenceMixin
from gracie_blue.ui.fpp_designer.tools import (
    FPP_CANVAS_PX,
    MAX_FPP_ZOOM,
    MIN_FPP_ZOOM,
    FPPEditorTool,
    section_accent_qcolor,
)
from gracie_blue.ui.icons import (
    slot_preview_color,
)
from gracie_blue.ui.textures import build_fabric_brush
from gracie_blue.ui.theme import get_studio_palette


class FPPEditorCanvas(FPPReferenceMixin, FPPInputMixin, QGraphicsView):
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
