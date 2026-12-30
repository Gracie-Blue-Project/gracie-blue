from __future__ import annotations

import copy
import math
import uuid
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget
from shapely.geometry import Point as ShapelyPoint

from gracie_blue.geometry.applique_motif import (
    piece_to_shapely,
    translate_piece,
)
from gracie_blue.geometry.applique_precision import (
    delete_bezier_anchor,
    insert_bezier_anchor,
    piece_vertices_and_segments,
    rotate_pieces_around_anchor,
    scale_pieces_around_anchor,
    selection_bounds_norm,
    toggle_anchor_smooth,
)
from gracie_blue.geometry.drafting_grid import (
    ConstructionItem,
    DraftingGridSpec,
    RulerGuide,
    SnapResult,
    SnapSettings,
    edge_detect_image_to_rgba,
    snap_drafting_point,
)
from gracie_blue.models import BezierAnchor, Fabric, MotifPiece, Point
from gracie_blue.ui.motif_designer.canvas_render import (
    paint_bezier_handles,
    paint_draft_bezier_curve,
    paint_motif_drafting_grid,
    paint_motif_guides_and_constructions,
    paint_motif_pieces,
    paint_motif_reference_underlay,
    paint_selection_transform_box,
    paint_snap_feedback,
)
from gracie_blue.ui.theme import resolve_parent_palette


class MotifDesignerCanvas(QWidget):
    """Interactive normalized [0, 1] workshop canvas with precision grids, snaps & Bezier tools."""

    selection_changed = Signal()
    pieces_edited = Signal()
    piece_slot_painted = Signal(str)
    slot_sampled = Signal(int)
    zoom_changed = Signal(float)
    cursor_hud_changed = Signal(object, str, object)  # pt_norm, snap_kind, anchor_norm
    guides_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(420, 420)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._pieces: list[MotifPiece] = []
        self._selected_ids: set[str] = set()
        self._active_tool: str = "select"
        self._active_slot: int = 1
        self._symmetry_mode: str = "none"
        self._motif_width_in: float = 8.0
        self._motif_height_in: float = 8.0
        self._zoom: float = 1.0
        self._pan_px = QPointF(0.0, 0.0)
        self._space_pressed: bool = False
        self._is_panning: bool = False
        self._pan_last_px = QPointF(0.0, 0.0)

        # Precision drafting state
        self._grid_spec = DraftingGridSpec(mode="rectangular", cols=4, rows=4)
        self._snap_settings = SnapSettings()
        self._guides: list[RulerGuide] = []
        self._constructions: list[ConstructionItem] = []
        self._draft_construction: ConstructionItem | None = None
        self._last_snap: SnapResult | None = None
        self._show_turn_under: bool = False
        self._turn_under_in: float = 0.1875

        # Reference tracing underlay
        self._ref_path: str | None = None
        self._ref_pixmap: QPixmap | None = None
        self._ref_edge_pixmap: QPixmap | None = None
        self._ref_opacity: float = 0.45
        self._ref_hidden: bool = False
        self._ref_edges_only: bool = False

        # Real fabric audition map
        self._slot_fabrics: dict[int, Fabric] = {}

        # Draft Bezier & selection transform state
        self._draft_anchors: list[BezierAnchor] = []
        self._pulling_draft_handle: bool = False
        self._hover_norm: Point | None = None
        self._active_anchor: tuple[str | None, int] = (None, -1)
        self._last_handles_px: dict[str, QPointF] = {}

        # Drag state
        self._drag_kind: str | None = None
        self._drag_last_norm: Point | None = None
        self._drag_piece_id: str | None = None
        self._drag_anchor_idx: int = -1
        self._drag_handle_name: str = ""
        self._drag_origin_pieces: list[MotifPiece] = []
        self._drag_origin_bounds: tuple[float, float, float, float] | None = None
        self._drag_origin_angle: float = 0.0
        self._drag_moved: bool = False

    # ------------------------------------------------------------------
    # State API
    # ------------------------------------------------------------------

    def set_pieces(self, pieces: list[MotifPiece]) -> None:
        self._pieces = list(pieces)
        valid_ids = {p.id for p in self._pieces}
        self._selected_ids &= valid_ids
        if self._active_anchor[0] not in valid_ids:
            self._active_anchor = (None, -1)
        self.update()

    def pieces(self) -> list[MotifPiece]:
        return list(self._pieces)

    def selected_ids(self) -> set[str]:
        return set(self._selected_ids)

    def set_selected_ids(self, ids: set[str]) -> None:
        valid = {p.id for p in self._pieces}
        self._selected_ids = set(ids) & valid
        self.selection_changed.emit()
        self.update()

    def set_active_tool(self, tool: str) -> None:
        if tool != "draw_bezier" and len(self._draft_anchors) >= 3:
            self._commit_draft_bezier()
        elif tool != "draw_bezier":
            self._draft_anchors.clear()
        self._pulling_draft_handle = False
        self._draft_construction = None
        self._active_tool = tool
        self.update()

    def set_active_slot(self, slot: int) -> None:
        self._active_slot = max(1, int(slot))

    def set_symmetry_mode(self, mode: str) -> None:
        self._symmetry_mode = mode
        self.update()

    def set_motif_size_in(self, width_in: float, height_in: float) -> None:
        self._motif_width_in = max(0.5, float(width_in))
        self._motif_height_in = max(0.5, float(height_in))
        self.update()

    def set_grid_spec(self, spec: DraftingGridSpec) -> None:
        self._grid_spec = spec
        self.update()

    def set_snap_settings(self, settings: SnapSettings) -> None:
        self._snap_settings = settings
        self.update()

    def add_ruler_guide(self, guide: RulerGuide) -> None:
        self._guides.append(guide)
        self.guides_changed.emit()
        self.update()

    def clear_guides_and_constructions(self) -> None:
        self._guides.clear()
        self._constructions.clear()
        self._draft_construction = None
        self.guides_changed.emit()
        self.update()

    def set_turn_under_preview(self, enabled: bool, allowance_in: float = 0.1875) -> None:
        self._show_turn_under = bool(enabled)
        self._turn_under_in = max(0.0, float(allowance_in))
        self.update()

    def set_slot_fabrics(self, slot_fabrics: dict[int, Fabric]) -> None:
        self._slot_fabrics = dict(slot_fabrics)
        self.update()

    def set_reference_image(self, path: str | Path | None, *, opacity: float = 0.45) -> bool:
        self._ref_opacity = max(0.05, min(1.0, float(opacity)))
        if not path:
            self._ref_path = None
            self._ref_pixmap = None
            self._ref_edge_pixmap = None
            self.update()
            return False
        pm = QPixmap(str(path))
        if pm.isNull():
            return False
        self._ref_path = str(path)
        self._ref_pixmap = pm
        self._ref_edge_pixmap = None
        self._ref_hidden = False
        if self._ref_edges_only:
            self._rebuild_ref_edges()
        self.update()
        return True

    def _rebuild_ref_edges(self) -> None:
        if not self._ref_path:
            self._ref_edge_pixmap = None
            return
        res = edge_detect_image_to_rgba(self._ref_path, max_dim=800)
        if res is None:
            self._ref_edge_pixmap = None
            return
        w, h, raw = res
        qimg = QImage(raw, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
        self._ref_edge_pixmap = QPixmap.fromImage(qimg)

    def set_reference_opacity(self, opacity: float) -> None:
        self._ref_opacity = max(0.05, min(1.0, float(opacity)))
        self.update()

    def set_reference_hidden(self, hidden: bool) -> None:
        self._ref_hidden = bool(hidden)
        self.update()

    def set_reference_edges_only(self, edges_only: bool) -> None:
        self._ref_edges_only = bool(edges_only)
        if self._ref_edges_only and self._ref_edge_pixmap is None:
            self._rebuild_ref_edges()
        self.update()

    @property
    def has_reference_image(self) -> bool:
        return self._ref_pixmap is not None and not self._ref_pixmap.isNull()

    def zoom_factor(self) -> float:
        return self._zoom

    def set_zoom(self, zoom: float) -> None:
        self._zoom = max(0.4, min(6.0, float(zoom)))
        self.zoom_changed.emit(self._zoom)
        self.update()

    def fit_view(self) -> None:
        self._zoom = 1.0
        self._pan_px = QPointF(0.0, 0.0)
        self.zoom_changed.emit(self._zoom)
        self.update()

    def nudge_selected(self, dx_in: float, dy_in: float) -> bool:
        """Micro-nudge selected motif pieces by physical inches."""
        if not self._selected_ids:
            return False
        dx = dx_in / max(0.5, self._motif_width_in)
        dy = dy_in / max(0.5, self._motif_height_in)
        self._pieces = [
            translate_piece(p, dx, dy) if p.id in self._selected_ids else p
            for p in self._pieces
        ]
        self.pieces_edited.emit()
        self.update()
        return True

    def toggle_active_anchor_smooth(self) -> bool:
        pid, idx = self._active_anchor
        if pid is None or idx < 0:
            return False
        for i, p in enumerate(self._pieces):
            if p.id == pid and p.anchors and 0 <= idx < len(p.anchors):
                self._pieces[i] = toggle_anchor_smooth(p, idx)
                self.pieces_edited.emit()
                self.update()
                return True
        return False

    # ------------------------------------------------------------------
    # Coordinate mapping & snapping
    # ------------------------------------------------------------------

    def _board_rect(self) -> QRectF:
        margin = 36.0
        avail_w = max(120.0, self.width() - 2.0 * margin)
        avail_h = max(120.0, self.height() - 2.0 * margin)
        aspect = self._motif_width_in / max(0.5, self._motif_height_in)
        if avail_w / avail_h >= aspect:
            base_h = avail_h
            base_w = avail_h * aspect
        else:
            base_w = avail_w
            base_h = avail_w / aspect
        bw = base_w * self._zoom
        bh = base_h * self._zoom
        cx = self.width() * 0.5 + self._pan_px.x()
        cy = self.height() * 0.5 + self._pan_px.y()
        return QRectF(cx - bw * 0.5, cy - bh * 0.5, bw, bh)

    def _norm_to_px(self, pt: Point) -> QPointF:
        r = self._board_rect()
        return QPointF(r.left() + pt[0] * r.width(), r.top() + pt[1] * r.height())

    def _px_to_norm(self, pos: QPointF) -> Point:
        r = self._board_rect()
        return (
            (pos.x() - r.left()) / max(1.0, r.width()),
            (pos.y() - r.top()) / max(1.0, r.height()),
        )

    def _snap_point(
        self,
        raw_norm: Point,
        *,
        modifiers: Qt.KeyboardModifiers,
        anchor_norm: Point | None = None,
        exclude_ids: set[str] | None = None,
    ) -> SnapResult:
        verts, segs = piece_vertices_and_segments(self._pieces, exclude_ids=exclude_ids)
        suspend = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        res = snap_drafting_point(
            raw_norm,
            settings=self._snap_settings,
            grid_spec=self._grid_spec,
            width_in=self._motif_width_in,
            height_in=self._motif_height_in,
            geometry_family="square",
            vertices=verts,
            segments=segs,
            guides=self._guides,
            constructions=self._constructions,
            anchor_pt=anchor_norm,
            force_angle_lock_deg=15.0 if shift_held else 0.0,
            suspend=suspend,
        )
        return res

    def _hit_piece(self, norm_pt: Point) -> MotifPiece | None:
        query = ShapelyPoint(norm_pt[0], norm_pt[1])
        for piece in sorted(self._pieces, key=lambda p: p.z_order, reverse=True):
            geom = piece_to_shapely(piece)
            if not geom.is_empty and geom.contains(query):
                return piece
        return None

    def _hit_transform_handle(self, px_pos: QPointF) -> str | None:
        for name, pt in self._last_handles_px.items():
            if math.hypot(px_pos.x() - pt.x(), px_pos.y() - pt.y()) <= 8.5:
                return name
        return None

    def _hit_anchor_or_handle(self, px_pos: QPointF) -> tuple[str | None, str | None, int]:
        tol = 9.0
        for piece in sorted(self._pieces, key=lambda p: p.z_order, reverse=True):
            if piece.id not in self._selected_ids or not piece.anchors:
                continue
            for i, a in enumerate(piece.anchors):
                ap = self._norm_to_px((a.x, a.y))
                if math.hypot(px_pos.x() - ap.x(), px_pos.y() - ap.y()) <= tol:
                    return ("anchor", piece.id, i)
                if abs(a.in_dx) > 1e-6 or abs(a.in_dy) > 1e-6:
                    hp = self._norm_to_px((a.x + a.in_dx, a.y + a.in_dy))
                    if math.hypot(px_pos.x() - hp.x(), px_pos.y() - hp.y()) <= tol:
                        return ("in_handle", piece.id, i)
                if abs(a.out_dx) > 1e-6 or abs(a.out_dy) > 1e-6:
                    hp = self._norm_to_px((a.x + a.out_dx, a.y + a.out_dy))
                    if math.hypot(px_pos.x() - hp.x(), px_pos.y() - hp.y()) <= tol:
                        return ("out_handle", piece.id, i)
        return (None, None, -1)

    def _commit_draft_bezier(self) -> None:
        if len(self._draft_anchors) < 3:
            self._draft_anchors.clear()
            return
        max_z = max((p.z_order for p in self._pieces), default=-1) + 1
        smooth_anchors: list[BezierAnchor] = []
        n = len(self._draft_anchors)
        for i, cur in enumerate(self._draft_anchors):
            if (
                cur.smooth
                and abs(cur.in_dx) < 1e-6
                and abs(cur.in_dy) < 1e-6
                and abs(cur.out_dx) < 1e-6
                and abs(cur.out_dy) < 1e-6
            ):
                prev_a = self._draft_anchors[(i - 1) % n]
                next_a = self._draft_anchors[(i + 1) % n]
                tx = (next_a.x - prev_a.x) * 0.18
                ty = (next_a.y - prev_a.y) * 0.18
                smooth_anchors.append(
                    BezierAnchor(cur.x, cur.y, -tx, -ty, tx, ty, smooth=True)
                )
            else:
                smooth_anchors.append(cur)
        piece = MotifPiece(
            id=f"bezier_{len(self._pieces) + 1}_{abs(hash(smooth_anchors[0].x)) % 9999}",
            name=f"Custom Curve {len(self._pieces) + 1}",
            anchors=smooth_anchors,
            color_slot=self._active_slot,
            z_order=max_z,
        )
        self._pieces.append(piece)
        self._selected_ids = {piece.id}
        self._draft_anchors.clear()
        self._pulling_draft_handle = False
        self.selection_changed.emit()
        self.pieces_edited.emit()
        self.update()

    # ------------------------------------------------------------------
    # Mouse, Wheel & Key Events
    # ------------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if self._active_tool == "draw_bezier":
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._commit_draft_bezier()
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape:
                self._draft_anchors.clear()
                self._pulling_draft_handle = False
                self.update()
                event.accept()
                return
        if self._active_tool == "node_edit" and event.key() in (
            Qt.Key.Key_Delete,
            Qt.Key.Key_Backspace,
        ):
            pid, idx = self._active_anchor
            if pid is not None and idx >= 0:
                for i, p in enumerate(self._pieces):
                    if p.id == pid and len(p.anchors) > 3:
                        self._pieces[i] = delete_bezier_anchor(p, idx)
                        self._active_anchor = (pid, max(0, idx - 1))
                        self.pieces_edited.emit()
                        self.update()
                        event.accept()
                        return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = False
            self._is_panning = False
            self.unsetCursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_pressed
        ):
            self._is_panning = True
            self._pan_last_px = pos
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        mods = event.modifiers()
        raw_norm = self._px_to_norm(pos)
        anchor = (
            (self._draft_anchors[-1].x, self._draft_anchors[-1].y)
            if self._active_tool == "draw_bezier" and self._draft_anchors
            else None
        )
        snap = self._snap_point(raw_norm, modifiers=mods, anchor_norm=anchor)
        norm_pt = snap.point if self._active_tool in ("draw_bezier", "construction") else raw_norm
        self._last_snap = snap

        if self._active_tool == "eyedropper" or (
            self._active_tool == "select" and bool(mods & Qt.KeyboardModifier.AltModifier)
        ):
            hit = self._hit_piece(raw_norm)
            if hit is not None:
                self.slot_sampled.emit(hit.color_slot)
            return

        if self._active_tool == "construction" and event.button() == Qt.MouseButton.LeftButton:
            self._draft_construction = ConstructionItem(
                id=uuid.uuid4().hex[:8],
                kind="circle" if (mods & Qt.KeyboardModifier.ShiftModifier) else "line",
                p1=norm_pt,
                p2=norm_pt,
            )
            self._drag_kind = "construction"
            self.update()
            return

        if self._active_tool == "draw_bezier":
            if event.button() == Qt.MouseButton.RightButton:
                self._commit_draft_bezier()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                if len(self._draft_anchors) >= 3:
                    first = self._draft_anchors[0]
                    first_px = self._norm_to_px((first.x, first.y))
                    if math.hypot(pos.x() - first_px.x(), pos.y() - first_px.y()) <= 10.0:
                        self._commit_draft_bezier()
                        return
                self._draft_anchors.append(BezierAnchor(norm_pt[0], norm_pt[1], smooth=True))
                self._pulling_draft_handle = True
                self._drag_kind = "draft_pull"
                self.update()
                return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        if self._active_tool == "node_edit":
            kind, pid, aidx = self._hit_anchor_or_handle(pos)
            if kind is not None and pid is not None:
                self._active_anchor = (pid, aidx)
                self._drag_kind = kind
                self._drag_piece_id = pid
                self._drag_anchor_idx = aidx
                self._drag_last_norm = raw_norm
                self._drag_moved = False
                self.update()
                return
            if mods & Qt.KeyboardModifier.ShiftModifier and len(self._selected_ids) == 1:
                sel_id = next(iter(self._selected_ids))
                for i, p in enumerate(self._pieces):
                    if p.id == sel_id and p.anchors:
                        updated, ins = insert_bezier_anchor(p, raw_norm)
                        if ins >= 0:
                            self._pieces[i] = updated
                            self._active_anchor = (sel_id, ins)
                            self.pieces_edited.emit()
                            self.update()
                            return

        hit = self._hit_piece(raw_norm)
        if self._active_tool == "paint_slot" and hit is not None:
            hit.color_slot = self._active_slot
            self._selected_ids = {hit.id}
            self.piece_slot_painted.emit(hit.id)
            self.selection_changed.emit()
            self.pieces_edited.emit()
            self.update()
            return

        # Bounding-box scale/rotate handles in select mode
        if self._active_tool == "select" and self._selected_ids:
            hname = self._hit_transform_handle(pos)
            if hname is not None:
                bounds = selection_bounds_norm(self._pieces, self._selected_ids)
                if bounds is not None:
                    self._drag_origin_pieces = copy.deepcopy(self._pieces)
                    self._drag_origin_bounds = bounds
                    self._drag_handle_name = hname
                    self._drag_moved = False
                    if hname == "rot":
                        cx = (bounds[0] + bounds[2]) * 0.5
                        cy = (bounds[1] + bounds[3]) * 0.5
                        self._drag_origin_angle = math.degrees(
                            math.atan2(raw_norm[1] - cy, raw_norm[0] - cx)
                        )
                        self._drag_kind = "rotate"
                    else:
                        self._drag_kind = "scale"
                    return

        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if hit is not None:
            if shift:
                if hit.id in self._selected_ids:
                    self._selected_ids.remove(hit.id)
                else:
                    self._selected_ids.add(hit.id)
            elif hit.id not in self._selected_ids:
                self._selected_ids = {hit.id}
            self._drag_kind = "move"
            self._drag_last_norm = raw_norm
            self._drag_moved = False
        elif not shift:
            self._selected_ids.clear()
        self.selection_changed.emit()
        self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self._active_tool == "node_edit" and event.button() == Qt.MouseButton.LeftButton:
            kind, pid, aidx = self._hit_anchor_or_handle(event.position())
            if kind == "anchor" and pid is not None and aidx >= 0:
                self._active_anchor = (pid, aidx)
                self.toggle_active_anchor_smooth()
                return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._is_panning:
            delta = pos - self._pan_last_px
            self._pan_last_px = pos
            self._pan_px += delta
            self.update()
            return

        mods = event.modifiers()
        raw_norm = self._px_to_norm(pos)
        anchor = (
            self._draft_construction.p1
            if self._drag_kind == "construction" and self._draft_construction is not None
            else (
                (self._draft_anchors[-1].x, self._draft_anchors[-1].y)
                if self._active_tool == "draw_bezier" and self._draft_anchors
                else None
            )
        )
        snap = self._snap_point(
            raw_norm,
            modifiers=mods,
            anchor_norm=anchor,
            exclude_ids=self._selected_ids if self._drag_kind == "move" else None,
        )
        self._last_snap = snap
        self._hover_norm = (
            snap.point if self._active_tool in ("draw_bezier", "construction") else raw_norm
        )
        self.cursor_hud_changed.emit(self._hover_norm, snap.kind, anchor)

        if self._drag_kind == "draft_pull" and self._pulling_draft_handle and self._draft_anchors:
            cur = self._draft_anchors[-1]
            dx = raw_norm[0] - cur.x
            dy = raw_norm[1] - cur.y
            if math.hypot(dx, dy) > 0.008:
                cur.out_dx, cur.out_dy = dx, dy
                cur.in_dx, cur.in_dy = -dx, -dy
                cur.smooth = True
            self.update()
            return

        if self._drag_kind == "construction" and self._draft_construction is not None:
            dc = self._draft_construction
            self._draft_construction = ConstructionItem(
                id=dc.id,
                kind=dc.kind,
                p1=dc.p1,
                p2=snap.point,
            )
            self.update()
            return

        if self._drag_kind == "scale" and self._drag_origin_bounds is not None:
            bx0, by0, bx1, by1 = self._drag_origin_bounds
            cx, cy = (bx0 + bx1) * 0.5, (by0 + by1) * 0.5
            h = self._drag_handle_name
            ax = bx1 if "w" in h else (bx0 if "e" in h else cx)
            ay = by1 if "n" in h else (by0 if "s" in h else cy)
            ow = max(0.02, bx1 - bx0)
            oh = max(0.02, by1 - by0)
            sx = ((raw_norm[0] - ax) / (-ow if "w" in h else ow)) if ("w" in h or "e" in h) else 1.0
            sy = ((raw_norm[1] - ay) / (-oh if "n" in h else oh)) if ("n" in h or "s" in h) else 1.0
            if mods & Qt.KeyboardModifier.ShiftModifier:
                uni = max(abs(sx), abs(sy))
                sx = math.copysign(uni, sx if sx != 0 else 1.0)
                sy = math.copysign(uni, sy if sy != 0 else 1.0)
            self._pieces = scale_pieces_around_anchor(
                self._drag_origin_pieces, self._selected_ids, sx, sy, (ax, ay)
            )
            self._drag_moved = True
            self.update()
            return

        if self._drag_kind == "rotate" and self._drag_origin_bounds is not None:
            bx0, by0, bx1, by1 = self._drag_origin_bounds
            cx, cy = (bx0 + bx1) * 0.5, (by0 + by1) * 0.5
            cur_ang = math.degrees(math.atan2(raw_norm[1] - cy, raw_norm[0] - cx))
            delta = cur_ang - self._drag_origin_angle
            if mods & Qt.KeyboardModifier.ShiftModifier:
                delta = round(delta / 15.0) * 15.0
            self._pieces = rotate_pieces_around_anchor(
                self._drag_origin_pieces, self._selected_ids, delta, (cx, cy)
            )
            self._drag_moved = True
            self.update()
            return

        if self._drag_kind in ("anchor", "in_handle", "out_handle") and self._drag_piece_id:
            piece = next((p for p in self._pieces if p.id == self._drag_piece_id), None)
            if piece is not None and 0 <= self._drag_anchor_idx < len(piece.anchors):
                a = piece.anchors[self._drag_anchor_idx]
                pt = snap.point if self._drag_kind == "anchor" else raw_norm
                cx = max(-0.2, min(1.2, pt[0]))
                cy = max(-0.2, min(1.2, pt[1]))
                if self._drag_kind == "anchor":
                    a.x, a.y = cx, cy
                elif self._drag_kind == "in_handle":
                    a.in_dx, a.in_dy = cx - a.x, cy - a.y
                    if a.smooth:
                        a.out_dx, a.out_dy = -a.in_dx, -a.in_dy
                else:
                    a.out_dx, a.out_dy = cx - a.x, cy - a.y
                    if a.smooth:
                        a.in_dx, a.in_dy = -a.out_dx, -a.out_dy
                self._drag_moved = True
                self.update()
            return

        if self._drag_kind == "move" and self._drag_last_norm is not None and self._selected_ids:
            dx = raw_norm[0] - self._drag_last_norm[0]
            dy = raw_norm[1] - self._drag_last_norm[1]
            self._drag_last_norm = raw_norm
            self._pieces = [
                translate_piece(p, dx, dy) if p.id in self._selected_ids else p
                for p in self._pieces
            ]
            self._drag_moved = True
            self.update()
            return

        if self._active_tool in ("draw_bezier", "construction"):
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._is_panning:
            self._is_panning = False
            self.setCursor(
                Qt.CursorShape.OpenHandCursor if self._space_pressed else Qt.CursorShape.ArrowCursor
            )
            return
        if self._drag_kind == "draft_pull":
            self._pulling_draft_handle = False
            self._drag_kind = None
            self.update()
            return
        if self._drag_kind == "construction":
            if self._draft_construction is not None:
                dc = self._draft_construction
                if math.hypot(dc.p2[0] - dc.p1[0], dc.p2[1] - dc.p1[1]) > 0.01:
                    self._constructions.append(dc)
                    self.guides_changed.emit()
                self._draft_construction = None
            self._drag_kind = None
            self.update()
            return
        if self._drag_kind is not None:
            moved = self._drag_moved
            self._drag_kind = None
            self._drag_last_norm = None
            self._drag_piece_id = None
            self._drag_anchor_idx = -1
            self._drag_origin_pieces.clear()
            self._drag_origin_bounds = None
            self._drag_moved = False
            if moved:
                self.pieces_edited.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta > 0:
            self.set_zoom(self._zoom * 1.12)
        elif delta < 0:
            self.set_zoom(self._zoom / 1.12)

    # ------------------------------------------------------------------
    # Paint Event
    # ------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: ARG002
        pal = resolve_parent_palette(self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(pal.canvas_surround))

        board = self._board_rect()
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.setPen(QPen(QColor(pal.border_strong), 1.5))
        painter.drawRect(board)

        paint_motif_reference_underlay(
            painter,
            board,
            ref_pixmap=self._ref_pixmap,
            edge_pixmap=self._ref_edge_pixmap,
            opacity=self._ref_opacity,
            hidden=self._ref_hidden,
            edges_only=self._ref_edges_only,
        )
        paint_motif_drafting_grid(
            painter,
            board,
            self._grid_spec,
            width_in=self._motif_width_in,
            height_in=self._motif_height_in,
            symmetry_mode=self._symmetry_mode,
        )
        paint_motif_guides_and_constructions(
            painter,
            board,
            self._guides,
            self._constructions,
            draft_construction=self._draft_construction,
        )
        paint_motif_pieces(
            painter,
            board,
            self._pieces,
            self._selected_ids,
            slot_fabrics=self._slot_fabrics,
            width_in=self._motif_width_in,
            height_in=self._motif_height_in,
            show_turn_under=self._show_turn_under,
            turn_under_in=self._turn_under_in,
        )

        self._last_handles_px = {}
        if self._active_tool == "select" and self._selected_ids:
            bounds = selection_bounds_norm(self._pieces, self._selected_ids)
            if bounds is not None:
                self._last_handles_px = paint_selection_transform_box(painter, board, bounds)

        if self._active_tool == "node_edit":
            paint_bezier_handles(
                painter, board, self._pieces, self._selected_ids, self._active_anchor
            )

        if self._active_tool == "draw_bezier" and self._draft_anchors:
            paint_draft_bezier_curve(painter, board, self._draft_anchors, self._hover_norm)

        if self._active_tool in ("draw_bezier", "construction") or self._drag_kind in (
            "move",
            "anchor",
        ):
            paint_snap_feedback(painter, board, self._last_snap)

        painter.end()
