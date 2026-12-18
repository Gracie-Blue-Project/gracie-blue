from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget
from shapely.geometry import Point as ShapelyPoint

from gracie_blue.geometry.applique_motif import (
    piece_polygon_points,
    piece_to_shapely,
    translate_piece,
)
from gracie_blue.models import BezierAnchor, MotifPiece, Point
from gracie_blue.ui.designer_common import slot_default_color_hex
from gracie_blue.ui.theme import resolve_parent_palette


class MotifDesignerCanvas(QWidget):
    """Interactive normalized [0, 1] workshop canvas with Bezier handles and hole rendering."""

    selection_changed = Signal()
    pieces_edited = Signal()
    piece_slot_painted = Signal(str)
    zoom_changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(420, 420)
        self.setMouseTracking(True)
        self._pieces: list[MotifPiece] = []
        self._selected_ids: set[str] = set()
        self._active_tool: str = "select"  # select | node_edit | draw_bezier | paint_slot
        self._active_slot: int = 1
        self._symmetry_mode: str = "none"
        self._zoom: float = 1.0
        self._pan_px = QPointF(0.0, 0.0)
        self._draft_anchors: list[BezierAnchor] = []
        self._hover_norm: Point | None = None

        # Drag state
        self._drag_kind: str | None = None  # "move" | "anchor" | "in_handle" | "out_handle"
        self._drag_last_norm: Point | None = None
        self._drag_piece_id: str | None = None
        self._drag_anchor_idx: int = -1

    # ------------------------------------------------------------------
    # State API
    # ------------------------------------------------------------------

    def set_pieces(self, pieces: list[MotifPiece]) -> None:
        self._pieces = list(pieces)
        valid_ids = {p.id for p in self._pieces}
        self._selected_ids &= valid_ids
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
        self._active_tool = tool
        if tool != "draw_bezier" and len(self._draft_anchors) >= 3:
            self._commit_draft_bezier()
        elif tool != "draw_bezier":
            self._draft_anchors.clear()
        self.update()

    def set_active_slot(self, slot: int) -> None:
        self._active_slot = max(1, int(slot))

    def set_symmetry_mode(self, mode: str) -> None:
        self._symmetry_mode = mode
        self.update()

    def zoom_factor(self) -> float:
        return self._zoom

    def set_zoom(self, zoom: float) -> None:
        self._zoom = max(0.4, min(4.0, float(zoom)))
        self.zoom_changed.emit(self._zoom)
        self.update()

    def fit_view(self) -> None:
        self._zoom = 1.0
        self._pan_px = QPointF(0.0, 0.0)
        self.zoom_changed.emit(self._zoom)
        self.update()

    # ------------------------------------------------------------------
    # Coordinate mapping
    # ------------------------------------------------------------------

    def _board_rect(self) -> QRectF:
        margin = 36.0
        base = max(120.0, min(self.width(), self.height()) - 2.0 * margin)
        side = base * self._zoom
        cx = self.width() * 0.5 + self._pan_px.x()
        cy = self.height() * 0.5 + self._pan_px.y()
        return QRectF(cx - side * 0.5, cy - side * 0.5, side, side)

    def _norm_to_px(self, pt: Point) -> QPointF:
        r = self._board_rect()
        return QPointF(r.left() + pt[0] * r.width(), r.top() + pt[1] * r.height())

    def _px_to_norm(self, pos: QPointF) -> Point:
        r = self._board_rect()
        nx = (pos.x() - r.left()) / max(1.0, r.width())
        ny = (pos.y() - r.top()) / max(1.0, r.height())
        return (nx, ny)

    def _hit_piece(self, norm_pt: Point) -> MotifPiece | None:
        query = ShapelyPoint(norm_pt[0], norm_pt[1])
        for piece in sorted(self._pieces, key=lambda p: p.z_order, reverse=True):
            geom = piece_to_shapely(piece)
            if not geom.is_empty and geom.contains(query):
                return piece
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
        # Give gentle auto-smooth handles when straight
        smooth_anchors: list[BezierAnchor] = []
        n = len(self._draft_anchors)
        for i, cur in enumerate(self._draft_anchors):
            if abs(cur.in_dx) < 1e-6 and abs(cur.out_dx) < 1e-6:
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
        self.selection_changed.emit()
        self.pieces_edited.emit()
        self.update()

    # ------------------------------------------------------------------
    # Mouse & Wheel Events
    # ------------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        norm_pt = self._px_to_norm(pos)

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
                self._draft_anchors.append(
                    BezierAnchor(
                        max(0.0, min(1.0, norm_pt[0])),
                        max(0.0, min(1.0, norm_pt[1])),
                        smooth=True,
                    )
                )
                self.update()
                return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        if self._active_tool == "node_edit":
            kind, pid, aidx = self._hit_anchor_or_handle(pos)
            if kind is not None and pid is not None:
                self._drag_kind = kind
                self._drag_piece_id = pid
                self._drag_anchor_idx = aidx
                self._drag_last_norm = norm_pt
                return

        hit = self._hit_piece(norm_pt)
        if self._active_tool == "paint_slot" and hit is not None:
            hit.color_slot = self._active_slot
            self._selected_ids = {hit.id}
            self.piece_slot_painted.emit(hit.id)
            self.selection_changed.emit()
            self.pieces_edited.emit()
            self.update()
            return

        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if hit is not None:
            if shift:
                if hit.id in self._selected_ids:
                    self._selected_ids.remove(hit.id)
                else:
                    self._selected_ids.add(hit.id)
            elif hit.id not in self._selected_ids:
                self._selected_ids = {hit.id}
            self._drag_kind = "move"
            self._drag_last_norm = norm_pt
        elif not shift:
            self._selected_ids.clear()
        self.selection_changed.emit()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        norm_pt = self._px_to_norm(pos)
        self._hover_norm = norm_pt

        if self._drag_kind in ("anchor", "in_handle", "out_handle") and self._drag_piece_id:
            piece = next((p for p in self._pieces if p.id == self._drag_piece_id), None)
            if piece is not None and 0 <= self._drag_anchor_idx < len(piece.anchors):
                a = piece.anchors[self._drag_anchor_idx]
                cx = max(-0.2, min(1.2, norm_pt[0]))
                cy = max(-0.2, min(1.2, norm_pt[1]))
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
                self.update()
            return

        if self._drag_kind == "move" and self._drag_last_norm is not None and self._selected_ids:
            dx = norm_pt[0] - self._drag_last_norm[0]
            dy = norm_pt[1] - self._drag_last_norm[1]
            self._drag_last_norm = norm_pt
            self._pieces = [
                translate_piece(p, dx, dy) if p.id in self._selected_ids else p
                for p in self._pieces
            ]
            self.update()
            return

        if self._active_tool == "draw_bezier" and self._draft_anchors:
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_kind is not None:
            self._drag_kind = None
            self._drag_last_norm = None
            self._drag_piece_id = None
            self._drag_anchor_idx = -1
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

        # Subtle quarter grid
        grid_pen = QPen(QColor("#E2E8F0"), 1.0, Qt.PenStyle.DotLine)
        painter.setPen(grid_pen)
        for step in (0.25, 0.5, 0.75):
            px = self._norm_to_px((step, 0.0)).x()
            py = self._norm_to_px((0.0, step)).y()
            painter.drawLine(QPointF(px, board.top()), QPointF(px, board.bottom()))
            painter.drawLine(QPointF(board.left(), py), QPointF(board.right(), py))

        # Symmetry guide overlay
        if self._symmetry_mode in ("radial_4", "radial_8"):
            sym_pen = QPen(QColor("#93C5FD"), 1.0, Qt.PenStyle.DashLine)
            painter.setPen(sym_pen)
            ctr = self._norm_to_px((0.5, 0.5))
            folds = 8 if self._symmetry_mode == "radial_8" else 4
            rad = board.width() * 0.5
            for i in range(folds):
                ang = i * math.pi / (folds / 2.0)
                end = QPointF(ctr.x() + rad * math.cos(ang), ctr.y() + rad * math.sin(ang))
                painter.drawLine(ctr, end)

        # Pieces in Z-order
        for piece in sorted(self._pieces, key=lambda p: p.z_order):
            pts = piece_polygon_points(piece, samples_per_segment=12)
            if len(pts) < 3:
                continue
            hex_col = slot_default_color_hex(piece.color_slot)
            selected = piece.id in self._selected_ids
            pen = QPen(QColor("#2563EB" if selected else "#1F2937"), 2.2 if selected else 1.2)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(QBrush(QColor(hex_col)))

            if piece.holes:
                path = QPainterPath()
                path.setFillRule(Qt.FillRule.OddEvenFill)
                path.addPolygon(QPolygonF([self._norm_to_px(p) for p in pts]))
                for hole in piece.holes:
                    if len(hole) >= 3:
                        path.addPolygon(QPolygonF([self._norm_to_px(h) for h in hole]))
                painter.drawPath(path)
            else:
                painter.drawPolygon(QPolygonF([self._norm_to_px(p) for p in pts]))

        # Bezier handles overlay in Node Edit mode
        if self._active_tool == "node_edit":
            for piece in self._pieces:
                if piece.id not in self._selected_ids or not piece.anchors:
                    continue
                for a in piece.anchors:
                    ap = self._norm_to_px((a.x, a.y))
                    painter.setPen(QPen(QColor("#3B82F6"), 1.0))
                    if abs(a.in_dx) > 1e-6 or abs(a.in_dy) > 1e-6:
                        hp = self._norm_to_px((a.x + a.in_dx, a.y + a.in_dy))
                        painter.drawLine(ap, hp)
                        painter.setBrush(QBrush(QColor("#FFFFFF")))
                        painter.drawEllipse(hp, 4.0, 4.0)
                    if abs(a.out_dx) > 1e-6 or abs(a.out_dy) > 1e-6:
                        hp = self._norm_to_px((a.x + a.out_dx, a.y + a.out_dy))
                        painter.drawLine(ap, hp)
                        painter.setBrush(QBrush(QColor("#FFFFFF")))
                        painter.drawEllipse(hp, 4.0, 4.0)
                    painter.setPen(QPen(QColor("#1D4ED8"), 1.4))
                    painter.setBrush(QBrush(QColor("#DBEAFE")))
                    painter.drawRect(QRectF(ap.x() - 4.0, ap.y() - 4.0, 8.0, 8.0))

        # Draft Bezier contour preview
        if self._active_tool == "draw_bezier" and self._draft_anchors:
            painter.setPen(QPen(QColor("#2563EB"), 1.6, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            pts_px = [self._norm_to_px((a.x, a.y)) for a in self._draft_anchors]
            if self._hover_norm is not None:
                pts_px.append(self._norm_to_px(self._hover_norm))
            painter.drawPolyline(QPolygonF(pts_px))
            painter.setBrush(QBrush(QColor("#2563EB")))
            for pt in pts_px[:-1]:
                painter.drawEllipse(pt, 4.0, 4.0)

        painter.end()
