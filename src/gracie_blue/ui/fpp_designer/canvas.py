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

from gracie_blue.geometry.block_builder import SymmetryMode, polygon_interior_point
from gracie_blue.geometry.fpp import (
    FPPAssemblyValidation,
    FPPDesignerPiece,
    FPPDesignerState,
    FPPEditableVertex,
    FPPPieceWarning,
    FPPSectionValidation,
    FPPSnapResult,
    convex_hull_polygon,
    offset_polygon_outward,
)
from gracie_blue.models import (
    Fabric,
    Point,
)
from gracie_blue.ui.fpp_designer.canvas_input import FPPInputMixin
from gracie_blue.ui.fpp_designer.canvas_precision import FPPPrecisionMixin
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


class FPPEditorCanvas(FPPReferenceMixin, FPPInputMixin, FPPPrecisionMixin, QGraphicsView):
    """Interactive Foundation Paper Piecing vector drafting canvas with zoom/pan & drag-paint."""

    state_changed = Signal()
    ref_transform_changed = Signal()
    zoom_changed = Signal(float)
    piece_sampled = Signal(int, bool)  # piece_id, sample_section
    hud_updated = Signal(object, str, object, str)  # pt_norm, snap_kind, anchor_norm, numeric_hint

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
        self._auto_extend: bool = False
        self._symmetry_mode: SymmetryMode = SymmetryMode.NONE
        self._show_numbers: bool = True
        self._mirrored_preview: bool = False
        self._wireframe_mode: bool = False
        self._show_seam_allowance: bool = False
        self._validations: dict[str, FPPSectionValidation] = {}
        self._assembly_validation: FPPAssemblyValidation | None = None
        self._sewability_warnings: list[FPPPieceWarning] = []
        self._highlighted_piece_id: int | None = None
        self._step_preview_section: str | None = None
        self._step_preview_limit: int = 0
        self._step_preview_mode: str = "section"  # "section" | "assembly"
        self._step_preview_assembly_step: int = 0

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
        self._hover_snap: FPPSnapResult | None = None
        self._hover_piece_id: int | None = None
        self._hover_seam: tuple[int, int, tuple[Point, Point]] | None = None
        self._angle_snapped: bool = False
        self._merge_first_id: int | None = None
        self._hover_vertex: FPPEditableVertex | None = None
        self._vertex_drag_origin: Point | None = None
        self._vertex_drag_current: Point | None = None
        self._vertex_drag_snapshot: tuple[list[FPPDesignerPiece], int] | None = None
        self._vertex_drag_changed: bool = False
        self._vertex_drag_sections: set[str] = set()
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
        self._dark_mode: bool = bool(dark_mode)
        self._init_fpp_precision_state()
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
        self._dark_mode = bool(dark_mode)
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
        self._offset_base_seg = None
        self._cons_start = None
        self._sequence_chosen_ids.clear()
        self._numeric.reset()
        self.rebuild()

    def set_tool(self, tool: FPPEditorTool) -> None:
        self._tool = tool
        self._drag_start = None
        self._drag_current = None
        self._hover_snap = None
        self._hover_seam = None
        self._hover_vertex = None
        self._vertex_drag_origin = None
        self._vertex_drag_current = None
        self._vertex_drag_snapshot = None
        self._vertex_drag_changed = False
        self._angle_snapped = False
        self._merge_first_id = None
        self._hover_piece_id = None
        self._stroke_mode = None
        self._offset_base_seg = None
        self._cons_start = None
        self._sequence_chosen_ids.clear()
        self._numeric.reset()
        self.rebuild()

    def set_mirrored_preview(self, enabled: bool) -> None:
        self._mirrored_preview = bool(enabled)
        self.rebuild()

    def set_wireframe_mode(self, enabled: bool) -> None:
        self._wireframe_mode = bool(enabled)
        self.rebuild()

    def set_show_seam_allowance(self, enabled: bool) -> None:
        self._show_seam_allowance = bool(enabled)
        self.rebuild()

    def set_auto_extend(self, enabled: bool) -> None:
        self._auto_extend = bool(enabled)
        self._update_interactive_overlay()

    def set_symmetry_mode(self, mode: SymmetryMode) -> None:
        self._symmetry_mode = mode
        self.rebuild()

    def set_active_section(self, label: str) -> None:
        self._active_section = label.strip().upper() or "A"
        self._sequence_chosen_ids.clear()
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
        self._step_preview_mode = "section"
        self._step_preview_section = section_label
        self._step_preview_limit = max(0, int(step_limit))
        self.rebuild()

    def set_assembly_step_preview(self, step_index: int) -> None:
        self._step_preview_mode = "assembly"
        self._step_preview_section = None
        self._step_preview_assembly_step = max(0, int(step_index))
        self.rebuild()

    def set_highlighted_piece(self, piece_id: int | None) -> None:
        if self._highlighted_piece_id == piece_id:
            return
        self._highlighted_piece_id = piece_id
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
        u = (1.0 - pt[0]) if self._mirrored_preview else pt[0]
        return QPointF(r.left() + u * r.width(), r.top() + pt[1] * r.height())

    def _scene_to_norm(self, pos: QPointF) -> Point:
        r = self._canvas_rect()
        u = (pos.x() - r.left()) / max(1.0, r.width())
        v = (pos.y() - r.top()) / max(1.0, r.height())
        u = max(0.0, min(1.0, u))
        if self._mirrored_preview:
            u = 1.0 - u
        return (u, max(0.0, min(1.0, v)))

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
        self._assembly_validation = self._state.validate_assembly()
        self._sewability_warnings = self._state.sewability_warnings()
        warn_by_id = {w.piece_id: w for w in self._sewability_warnings}
        conflicting_ids: set[int] = set()
        for val in self._validations.values():
            if not val.is_valid:
                conflicting_ids.update(val.conflicting_ids)

        assembly_active_secs: set[str] = set()
        assembly_joined_secs: set[str] = set()
        assembly_seam_segs: tuple[tuple[Point, Point], ...] = ()
        is_assembly_step_mode = (
            self._step_preview_mode == "assembly"
            and self._step_preview_assembly_step > 0
            and self._assembly_validation is not None
            and len(self._assembly_validation.steps) > 0
        )
        if is_assembly_step_mode and self._assembly_validation is not None:
            idx = min(
                self._step_preview_assembly_step - 1,
                len(self._assembly_validation.steps) - 1,
            )
            cur_step = self._assembly_validation.steps[idx]
            assembly_active_secs = set(cur_step.left_sections) | set(cur_step.right_sections)
            for prev in self._assembly_validation.steps[: idx + 1]:
                assembly_joined_secs.update(prev.result_sections)
            assembly_seam_segs = cur_step.seam_segments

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

        # Optional Sobel edge-detection contour overlay over reference photo
        if (
            self._ref_visible
            and self._ref_edge_detect_enabled
            and self._ref_edge_pixmap is not None
        ):
            edge_item = QGraphicsPixmapItem(self._ref_edge_pixmap)
            edge_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
            if self._ref_locked and self._ref_cropped_pixmap is not None:
                edge_item.setPos(rect.topLeft())
                edge_item.setScale(rect.width() / max(1.0, float(self._ref_edge_pixmap.width())))
            elif self._ref_pixmap is not None:
                sx = self._ref_pixmap.width() / max(1.0, float(self._ref_edge_pixmap.width()))
                sy = self._ref_pixmap.height() / max(1.0, float(self._ref_edge_pixmap.height()))
                edge_tx = self._reference_photo_transform(rect)
                edge_tx.scale(sx, sy)
                edge_item.setTransform(edge_tx)
            edge_item.setOpacity(0.85)
            edge_item.setZValue(51.0)
            self._scene.addItem(edge_item)

        # Advanced drafting grids (Inch/Oct/Polar/Iso), ruler guides & construction geometry
        self._paint_fpp_precision_scene_layers()

        # Pieces
        label_font = QFont("Sans Serif", 9)
        label_font.setBold(True)
        for piece in self._state.pieces:
            is_sec_visible = self._state.is_section_visible(piece.section_label)
            is_step_mode = (
                self._step_preview_mode == "section"
                and self._step_preview_section is not None
            )
            in_step_sec = piece.section_label == self._step_preview_section
            hidden_by_step = (
                is_step_mode
                and in_step_sec
                and piece.piece_number > self._step_preview_limit
            )
            hidden_by_assembly = (
                is_assembly_step_mode
                and piece.section_label not in assembly_joined_secs
            )
            dimmed_by_visibility = not is_sec_visible
            is_dimmed = hidden_by_step or hidden_by_assembly or dimmed_by_visibility
            is_active_step = (
                is_step_mode
                and in_step_sec
                and piece.piece_number == self._step_preview_limit
            )
            is_active_assembly_sec = (
                is_assembly_step_mode
                and piece.section_label in assembly_active_secs
            )
            is_conflict = piece.piece_id in conflicting_ids
            is_merge_sel = piece.piece_id == self._merge_first_id
            is_tree_sel = piece.piece_id == self._highlighted_piece_id

            qpoly = QPolygonF([self._norm_to_scene(pt) for pt in piece.points])
            self._piece_polys[piece.piece_id] = qpoly
            poly_item = QGraphicsPolygonItem(qpoly)

            fill = QColor(self._fill_color_for_piece(piece))
            piece_fab = self._fabric_for_piece(piece)
            use_texture = (
                piece_fab is not None
                and bool(piece_fab.image_path)
                and not is_dimmed
                and not is_conflict
                and not self._wireframe_mode
                and not (self._tool == FPPEditorTool.POSITION_PHOTO and is_adjusting_photo)
            )
            if use_texture and piece_fab is not None:
                upi = FPP_CANVAS_PX / max(1.0, max(self._state.width_in, self._state.height_in))
                poly_item.setBrush(build_fabric_brush(piece_fab, units_per_inch=upi))
                if ref_has_img:
                    poly_item.setOpacity(125.0 / 255.0)
            else:
                if self._wireframe_mode:
                    fill = (
                        QColor(239, 68, 68, 55)
                        if (is_conflict and is_sec_visible)
                        else QColor(0, 0, 0, 0)
                    )
                elif self._tool == FPPEditorTool.POSITION_PHOTO and is_adjusting_photo:
                    fill.setAlpha(32)
                elif dimmed_by_visibility:
                    fill.setAlpha(38)
                elif hidden_by_step or hidden_by_assembly:
                    fill = QColor(229, 231, 235, 70)
                elif is_conflict:
                    fill = QColor(239, 68, 68, 175)
                elif ref_has_img:
                    fill.setAlpha(125)
                poly_item.setBrush(QBrush(fill))

            sec_col = section_accent_qcolor(piece.section_label)
            if is_active_step:
                pen = QPen(QColor("#F59E0B"), 3.2)
            elif is_tree_sel:
                pen = QPen(QColor("#0EA5E9"), 3.0)
            elif is_merge_sel:
                pen = QPen(QColor("#EC4899"), 3.0, Qt.PenStyle.DashLine)
            elif is_conflict and is_sec_visible:
                pen = QPen(QColor("#B91C1C"), 2.4)
            elif dimmed_by_visibility:
                muted_col = QColor(sec_col)
                muted_col.setAlpha(60)
                pen = QPen(muted_col, 1.0)
            else:
                internal_col = QColor(sec_col)
                base_alpha = 190 if not is_active_assembly_sec else 225
                internal_col.setAlpha(215 if self._wireframe_mode else base_alpha)
                pen = QPen(internal_col, 1.7 if self._wireframe_mode else 1.3)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            poly_item.setPen(pen)
            poly_item.setZValue(60.0)
            self._scene.addItem(poly_item)

            if (
                self._show_numbers
                and not is_dimmed
                and self._tool != FPPEditorTool.POSITION_PHOTO
            ):
                cx, cy = polygon_interior_point(piece.points)
                pos = self._norm_to_scene((cx, cy))
                lbl = f"{piece.section_label}{piece.piece_number}"
                txt = QGraphicsSimpleTextItem(lbl)
                txt.setFont(label_font)
                if self._wireframe_mode:
                    txt_col = QColor("#B91C1C" if is_conflict else "#0F172A")
                else:
                    lum = 0.299 * fill.red() + 0.587 * fill.green() + 0.114 * fill.blue()
                    txt_col = QColor("#FFFFFF" if (lum < 125 or is_conflict) else "#111827")
                txt.setBrush(QBrush(txt_col))
                br = txt.boundingRect()
                if self._wireframe_mode:
                    halo = QGraphicsRectItem(
                        QRectF(
                            pos.x() - br.width() * 0.5 - 3.0,
                            pos.y() - br.height() * 0.5 - 1.0,
                            br.width() + 6.0,
                            br.height() + 2.0,
                        )
                    )
                    halo.setBrush(QBrush(QColor(255, 255, 255, 200)))
                    halo.setPen(QPen(Qt.PenStyle.NoPen))
                    halo.setZValue(64.8)
                    self._scene.addItem(halo)
                txt.setPos(pos.x() - br.width() * 0.5, pos.y() - br.height() * 0.5)
                txt.setZValue(65.0)
                self._scene.addItem(txt)

            # Tiny-piece / sharp-angle warning badge
            if (
                piece.piece_id in warn_by_id
                and not is_dimmed
                and self._tool != FPPEditorTool.POSITION_PHOTO
            ):
                cx, cy = polygon_interior_point(piece.points)
                pos = self._norm_to_scene((cx, cy))
                badge_y = pos.y() + 10.0
                warn_tri = QPolygonF(
                    [
                        QPointF(pos.x(), badge_y - 4.0),
                        QPointF(pos.x() + 4.5, badge_y + 3.5),
                        QPointF(pos.x() - 4.5, badge_y + 3.5),
                    ]
                )
                w_item = QGraphicsPolygonItem(warn_tri)
                w_item.setPen(QPen(QColor("#92400E"), 1.2))
                w_item.setBrush(QBrush(QColor("#FBBF24")))
                w_item.setZValue(65.5)
                self._scene.addItem(w_item)

        # Optional 1/4" Seam Allowance dashed cut outline per visible section
        if self._show_seam_allowance and self._tool != FPPEditorTool.POSITION_PHOTO:
            w_in = max(0.1, float(self._state.width_in))
            h_in = max(0.1, float(self._state.height_in))
            for lbl in self._state.section_labels():
                if not self._state.is_section_visible(lbl):
                    continue
                sec_pcs = self._state.pieces_in_section(lbl)
                pts_in = [(pt[0] * w_in, pt[1] * h_in) for p in sec_pcs for pt in p.points]
                hull = convex_hull_polygon(pts_in)
                if len(hull) < 3:
                    continue
                sa_poly = offset_polygon_outward(hull, 0.25)
                if len(sa_poly) < 3:
                    continue
                qsa = QPolygonF(
                    [self._norm_to_scene((pt[0] / w_in, pt[1] / h_in)) for pt in sa_poly]
                )
                sa_item = QGraphicsPolygonItem(qsa)
                sa_col = section_accent_qcolor(lbl)
                sa_col.setAlpha(200)
                sa_item.setPen(QPen(sa_col, 1.6, Qt.PenStyle.DashLine))
                sa_item.setBrush(Qt.BrushStyle.NoBrush)
                sa_item.setZValue(61.2)
                self._scene.addItem(sa_item)

        # Bold inter-section boundary lines so sections read cleanly apart from internal seams
        if self._tool != FPPEditorTool.POSITION_PHOTO:
            for (sa, sb), segs in self._state.inter_section_seams().items():
                vis_a = self._state.is_section_visible(sa)
                vis_b = self._state.is_section_visible(sb)
                if not (vis_a or vis_b):
                    continue
                b_col = QColor("#1E293B")
                b_col.setAlpha(215 if (vis_a and vis_b) else 110)
                b_pen = QPen(b_col, 2.8)
                b_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                for a, b in segs:
                    pa = self._norm_to_scene(a)
                    pb = self._norm_to_scene(b)
                    seg_item = QGraphicsLineItem(QLineF(pa, pb))
                    seg_item.setPen(b_pen)
                    seg_item.setZValue(62.0)
                    self._scene.addItem(seg_item)

        # Highlight active join seam in Section Assembly step-through mode
        if is_assembly_step_mode and assembly_seam_segs:
            step_pen = QPen(QColor("#0284C7"), 4.0)
            step_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            for a, b in assembly_seam_segs:
                line_item = QGraphicsLineItem(
                    QLineF(self._norm_to_scene(a), self._norm_to_scene(b))
                )
                line_item.setPen(step_pen)
                line_item.setZValue(63.5)
                self._scene.addItem(line_item)

        # Inter-section Y-seam / pinwheel conflict highlights (amber dashed + junction dots)
        if self._assembly_validation is not None and self._assembly_validation.conflicts:
            warn_pen = QPen(QColor("#D97706"), 3.6, Qt.PenStyle.DashLine)
            warn_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            dot_pen = QPen(QColor("#92400E"), 1.6)
            dot_brush = QBrush(QColor("#F59E0B"))
            for conflict in self._assembly_validation.conflicts:
                for a, b in conflict.segments:
                    w_line = QGraphicsLineItem(
                        QLineF(self._norm_to_scene(a), self._norm_to_scene(b))
                    )
                    w_line.setPen(warn_pen)
                    w_line.setZValue(64.0)
                    self._scene.addItem(w_line)
                for jpt in conflict.junction_points:
                    sp = self._norm_to_scene(jpt)
                    j_dot = QGraphicsEllipseItem(sp.x() - 6.0, sp.y() - 6.0, 12.0, 12.0)
                    j_dot.setPen(dot_pen)
                    j_dot.setBrush(dot_brush)
                    j_dot.setZValue(64.5)
                    self._scene.addItem(j_dot)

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

        # Subtle snap grid dots (only for rectangular grid mode)
        if (
            self._grid_spec.mode == "rectangular"
            and self._grid_divisions >= 2
            and self._tool in (FPPEditorTool.SPLIT_LINE, FPPEditorTool.CONSTRUCTION)
        ):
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

        # Symmetry mirror axis guides when drafting with symmetry active
        if (
            self._tool == FPPEditorTool.SPLIT_LINE
            and self._symmetry_mode != SymmetryMode.NONE
        ):
            axis_pen = QPen(QColor(124, 58, 237, 150), 1.4, Qt.PenStyle.DashDotLine)
            if self._symmetry_mode in (
                SymmetryMode.MIRROR_H,
                SymmetryMode.MIRROR_4,
                SymmetryMode.ROTATE_4,
                SymmetryMode.OCTAGONAL_8,
            ):
                ax_h = QGraphicsLineItem(
                    QLineF(self._norm_to_scene((0.5, 0.0)), self._norm_to_scene((0.5, 1.0)))
                )
                ax_h.setPen(axis_pen)
                ax_h.setZValue(61.5)
                self._scene.addItem(ax_h)
            if self._symmetry_mode in (
                SymmetryMode.MIRROR_V,
                SymmetryMode.MIRROR_4,
                SymmetryMode.ROTATE_4,
                SymmetryMode.OCTAGONAL_8,
            ):
                ax_v = QGraphicsLineItem(
                    QLineF(self._norm_to_scene((0.0, 0.5)), self._norm_to_scene((1.0, 0.5)))
                )
                ax_v.setPen(axis_pen)
                ax_v.setZValue(61.5)
                self._scene.addItem(ax_v)
            if self._symmetry_mode == SymmetryMode.OCTAGONAL_8:
                for p1, p2 in (((0.0, 0.0), (1.0, 1.0)), ((1.0, 0.0), (0.0, 1.0))):
                    ax_d = QGraphicsLineItem(
                        QLineF(self._norm_to_scene(p1), self._norm_to_scene(p2))
                    )
                    ax_d.setPen(axis_pen)
                    ax_d.setZValue(61.5)
                    self._scene.addItem(ax_d)

        # Editable vertex handles in Edit Vertices mode
        if self._tool == FPPEditorTool.EDIT_VERTICES:
            for vert in self._state.editable_vertices():
                sp = self._norm_to_scene(vert.point)
                v_col = QColor("#0284C7" if vert.constraint == "free" else "#7C3AED")
                v_item = QGraphicsEllipseItem(sp.x() - 4.8, sp.y() - 4.8, 9.6, 9.6)
                v_item.setPen(QPen(v_col, 2.0))
                v_item.setBrush(QBrush(QColor("#FFFFFF")))
                v_item.setZValue(68.0)
                self._scene.addItem(v_item)

        # Mirrored preview watermark pill
        if self._mirrored_preview:
            m_txt = QGraphicsSimpleTextItem("MIRRORED (PAPER SIDE)")
            mf = QFont("Sans Serif", 8)
            mf.setBold(True)
            m_txt.setFont(mf)
            m_txt.setBrush(QBrush(QColor("#FFFFFF")))
            mbr = m_txt.boundingRect()
            bx = rect.right() - mbr.width() - 16.0
            by = rect.top() + 6.0
            badge = QGraphicsRectItem(QRectF(bx, by, mbr.width() + 10.0, mbr.height() + 4.0))
            badge.setBrush(QBrush(QColor(124, 58, 237, 215)))
            badge.setPen(QPen(Qt.PenStyle.NoPen))
            badge.setZValue(75.5)
            m_txt.setPos(bx + 5.0, by + 2.0)
            m_txt.setZValue(76.0)
            self._scene.addItem(badge)
            self._scene.addItem(m_txt)

        self._update_interactive_overlay()
