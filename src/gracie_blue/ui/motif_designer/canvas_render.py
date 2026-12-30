"""Pure QPainter rendering helpers for the Appliqué Motif Precision Studio canvas."""

from __future__ import annotations

import math
from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

from gracie_blue.geometry.applique_motif import piece_polygon_points
from gracie_blue.geometry.applique_precision import build_turn_under_preview_polygons
from gracie_blue.geometry.drafting_grid import (
    ConstructionItem,
    DraftingGridSpec,
    RulerGuide,
    SnapResult,
    build_drafting_grid_geometry,
)
from gracie_blue.models import BezierAnchor, Fabric, MotifPiece, Point
from gracie_blue.ui.designer_common import slot_default_color_hex
from gracie_blue.ui.textures import build_fabric_brush


def _n2p(board: QRectF, pt: Point) -> QPointF:
    return QPointF(board.left() + pt[0] * board.width(), board.top() + pt[1] * board.height())


def paint_motif_reference_underlay(
    painter: QPainter,
    board: QRectF,
    *,
    ref_pixmap: QPixmap | None,
    edge_pixmap: QPixmap | None,
    opacity: float,
    hidden: bool,
    edges_only: bool,
) -> None:
    """Draw the fitted reference photo/PDF or Sobel edge overlay inside ``board``."""
    if hidden:
        return
    pm = edge_pixmap if (edges_only and edge_pixmap is not None) else ref_pixmap
    if pm is None or pm.isNull():
        return
    painter.save()
    painter.setOpacity(max(0.05, min(1.0, opacity)))
    target = QRectF(board)
    scaled = pm.scaled(
        max(16, int(round(target.width()))),
        max(16, int(round(target.height()))),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    dx = target.left() + (target.width() - scaled.width()) * 0.5
    dy = target.top() + (target.height() - scaled.height()) * 0.5
    painter.drawPixmap(QPointF(dx, dy), scaled)
    painter.restore()


def paint_motif_drafting_grid(
    painter: QPainter,
    board: QRectF,
    grid_spec: DraftingGridSpec,
    *,
    width_in: float,
    height_in: float,
    symmetry_mode: str,
) -> None:
    """Paint any of the 5 shared drafting grids + active symmetry guide axes."""
    painter.save()
    painter.setClipRect(board)

    lines, ellipses = build_drafting_grid_geometry(
        grid_spec, width_in=width_in, height_in=height_in, geometry_family="square"
    )
    grid_pen = QPen(QColor("#CBD5E1"), 1.0, Qt.PenStyle.DotLine)
    painter.setPen(grid_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for a, b in lines:
        painter.drawLine(_n2p(board, a), _n2p(board, b))
    for ctr, rx_n, ry_n in ellipses:
        cp = _n2p(board, ctr)
        painter.drawEllipse(cp, rx_n * board.width(), ry_n * board.height())

    if symmetry_mode in ("radial_4", "radial_8", "mirror_h", "mirror_v"):
        sym_pen = QPen(QColor("#60A5FA"), 1.15, Qt.PenStyle.DashLine)
        painter.setPen(sym_pen)
        ctr = _n2p(board, (0.5, 0.5))
        if symmetry_mode == "mirror_h":
            painter.drawLine(QPointF(ctr.x(), board.top()), QPointF(ctr.x(), board.bottom()))
        elif symmetry_mode == "mirror_v":
            painter.drawLine(QPointF(board.left(), ctr.y()), QPointF(board.right(), ctr.y()))
        else:
            folds = 8 if symmetry_mode == "radial_8" else 4
            rad = max(board.width(), board.height()) * 0.72
            for i in range(folds):
                ang = i * math.pi / (folds / 2.0)
                end = QPointF(ctr.x() + rad * math.cos(ang), ctr.y() + rad * math.sin(ang))
                painter.drawLine(ctr, end)

    painter.restore()


def paint_motif_guides_and_constructions(
    painter: QPainter,
    board: QRectF,
    guides: Sequence[RulerGuide],
    constructions: Sequence[ConstructionItem],
    *,
    draft_construction: ConstructionItem | None = None,
) -> None:
    """Paint ruler guides and non-cutting teal construction lines/circles."""
    painter.save()
    guide_pen = QPen(QColor("#0284C7"), 1.2, Qt.PenStyle.DashDotLine)
    painter.setPen(guide_pen)
    for g in guides:
        if g.orientation == "v":
            px = board.left() + g.pos_norm * board.width()
            painter.drawLine(QPointF(px, board.top() - 18), QPointF(px, board.bottom() + 18))
        else:
            py = board.top() + g.pos_norm * board.height()
            painter.drawLine(QPointF(board.left() - 18, py), QPointF(board.right() + 18, py))

    const_pen = QPen(QColor("#0D9488"), 1.25, Qt.PenStyle.DashLine)
    painter.setPen(const_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    all_items = list(constructions)
    if draft_construction is not None:
        all_items.append(draft_construction)
    for item in all_items:
        if item.kind == "circle":
            cp = _n2p(board, item.p1)
            rad = math.hypot(item.p2[0] - item.p1[0], item.p2[1] - item.p1[1])
            rx = rad * board.width()
            ry = rad * board.height()
            painter.drawEllipse(cp, rx, ry)
        else:
            painter.drawLine(_n2p(board, item.p1), _n2p(board, item.p2))
    painter.restore()


def paint_motif_pieces(
    painter: QPainter,
    board: QRectF,
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
    *,
    slot_fabrics: dict[int, Fabric],
    width_in: float,
    height_in: float,
    show_turn_under: bool,
    turn_under_in: float,
) -> None:
    """Paint motif pieces in Z-order with real fabric swatches, holes & turn-under outlines."""
    ordered = sorted(pieces, key=lambda p: p.z_order)
    if show_turn_under and ordered:
        allow_polys = build_turn_under_preview_polygons(
            ordered, turn_under_in, width_in=width_in, height_in=height_in
        )
        if allow_polys:
            painter.save()
            a_pen = QPen(QColor("#D97706"), 1.2, Qt.PenStyle.DashLine)
            painter.setPen(a_pen)
            painter.setBrush(QBrush(QColor(217, 119, 6, 26)))
            for ring in allow_polys:
                painter.drawPolygon(QPolygonF([_n2p(board, pt) for pt in ring]))
            painter.restore()

    upi = max(4.0, board.width() / max(0.5, width_in))
    brush_cache: dict[int, QBrush] = {}

    for piece in ordered:
        pts = piece_polygon_points(piece, samples_per_segment=12)
        if len(pts) < 3:
            continue
        selected = piece.id in selected_ids
        if piece.color_slot in slot_fabrics:
            if piece.color_slot not in brush_cache:
                brush_cache[piece.color_slot] = build_fabric_brush(
                    slot_fabrics[piece.color_slot], units_per_inch=upi
                )
            brush = brush_cache[piece.color_slot]
        else:
            brush = QBrush(QColor(slot_default_color_hex(piece.color_slot)))

        pen = QPen(QColor("#2563EB" if selected else "#1F2937"), 2.2 if selected else 1.2)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(brush)

        if piece.holes:
            path = QPainterPath()
            path.setFillRule(Qt.FillRule.OddEvenFill)
            path.addPolygon(QPolygonF([_n2p(board, p) for p in pts]))
            for hole in piece.holes:
                if len(hole) >= 3:
                    path.addPolygon(QPolygonF([_n2p(board, h) for h in hole]))
            painter.drawPath(path)
        else:
            painter.drawPolygon(QPolygonF([_n2p(board, p) for p in pts]))


def paint_selection_transform_box(
    painter: QPainter,
    board: QRectF,
    bounds_norm: tuple[float, float, float, float],
) -> dict[str, QPointF]:
    """Paint bounding box + 8 resize handles + top rotate knob; return handle px centers."""
    bx0, by0, bx1, by1 = bounds_norm
    p_tl = _n2p(board, (bx0, by0))
    p_br = _n2p(board, (bx1, by1))
    rect = QRectF(p_tl, p_br).normalized()
    cx = rect.center().x()
    cy = rect.center().y()
    rot_pt = QPointF(cx, rect.top() - 22.0)

    handles: dict[str, QPointF] = {
        "nw": QPointF(rect.left(), rect.top()),
        "n": QPointF(cx, rect.top()),
        "ne": QPointF(rect.right(), rect.top()),
        "e": QPointF(rect.right(), cy),
        "se": QPointF(rect.right(), rect.bottom()),
        "s": QPointF(cx, rect.bottom()),
        "sw": QPointF(rect.left(), rect.bottom()),
        "w": QPointF(rect.left(), cy),
        "rot": rot_pt,
    }

    painter.save()
    box_pen = QPen(QColor("#2563EB"), 1.2, Qt.PenStyle.DashLine)
    painter.setPen(box_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(rect)
    painter.drawLine(QPointF(cx, rect.top()), rot_pt)

    painter.setPen(QPen(QColor("#1D4ED8"), 1.4))
    painter.setBrush(QBrush(QColor("#FFFFFF")))
    for key, pt in handles.items():
        if key == "rot":
            painter.setBrush(QBrush(QColor("#DBEAFE")))
            painter.drawEllipse(pt, 5.0, 5.0)
        else:
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawRect(QRectF(pt.x() - 4.0, pt.y() - 4.0, 8.0, 8.0))
    painter.restore()
    return handles


def paint_bezier_handles(
    painter: QPainter,
    board: QRectF,
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
    active_anchor: tuple[str | None, int] = (None, -1),
) -> None:
    """Paint anchor squares & tangent handles in Node Edit mode."""
    act_pid, act_idx = active_anchor
    painter.save()
    for piece in pieces:
        if piece.id not in selected_ids or not piece.anchors:
            continue
        for i, a in enumerate(piece.anchors):
            ap = _n2p(board, (a.x, a.y))
            painter.setPen(QPen(QColor("#3B82F6"), 1.0))
            if abs(a.in_dx) > 1e-6 or abs(a.in_dy) > 1e-6:
                hp = _n2p(board, (a.x + a.in_dx, a.y + a.in_dy))
                painter.drawLine(ap, hp)
                painter.setBrush(QBrush(QColor("#FFFFFF")))
                painter.drawEllipse(hp, 4.0, 4.0)
            if abs(a.out_dx) > 1e-6 or abs(a.out_dy) > 1e-6:
                hp = _n2p(board, (a.x + a.out_dx, a.y + a.out_dy))
                painter.drawLine(ap, hp)
                painter.setBrush(QBrush(QColor("#FFFFFF")))
                painter.drawEllipse(hp, 4.0, 4.0)
            is_active = piece.id == act_pid and i == act_idx
            painter.setPen(QPen(QColor("#DC2626" if is_active else "#1D4ED8"), 1.6))
            painter.setBrush(QBrush(QColor("#FEE2E2" if is_active else "#DBEAFE")))
            if a.smooth:
                painter.drawEllipse(ap, 4.5, 4.5)
            else:
                painter.drawRect(QRectF(ap.x() - 4.0, ap.y() - 4.0, 8.0, 8.0))
    painter.restore()


def paint_draft_bezier_curve(
    painter: QPainter,
    board: QRectF,
    draft_anchors: Sequence[BezierAnchor],
    hover_norm: Point | None,
) -> None:
    """Paint live cubic Bezier path & tangent handles while drawing."""
    if not draft_anchors:
        return
    painter.save()
    path = QPainterPath()
    first = draft_anchors[0]
    path.moveTo(_n2p(board, (first.x, first.y)))
    for i in range(1, len(draft_anchors)):
        a0 = draft_anchors[i - 1]
        a1 = draft_anchors[i]
        path.cubicTo(
            _n2p(board, (a0.x + a0.out_dx, a0.y + a0.out_dy)),
            _n2p(board, (a1.x + a1.in_dx, a1.y + a1.in_dy)),
            _n2p(board, (a1.x, a1.y)),
        )
    if hover_norm is not None:
        last = draft_anchors[-1]
        path.cubicTo(
            _n2p(board, (last.x + last.out_dx, last.y + last.out_dy)),
            _n2p(board, hover_norm),
            _n2p(board, hover_norm),
        )
    painter.setPen(QPen(QColor("#2563EB"), 1.8, Qt.PenStyle.DashLine))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)

    for a in draft_anchors:
        ap = _n2p(board, (a.x, a.y))
        if (
            abs(a.in_dx) > 1e-6
            or abs(a.in_dy) > 1e-6
            or abs(a.out_dx) > 1e-6
            or abs(a.out_dy) > 1e-6
        ):
            p_in = _n2p(board, (a.x + a.in_dx, a.y + a.in_dy))
            p_out = _n2p(board, (a.x + a.out_dx, a.y + a.out_dy))
            painter.setPen(QPen(QColor("#60A5FA"), 1.0))
            painter.drawLine(p_in, p_out)
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawEllipse(p_in, 3.5, 3.5)
            painter.drawEllipse(p_out, 3.5, 3.5)
        painter.setPen(QPen(QColor("#1D4ED8"), 1.4))
        painter.setBrush(QBrush(QColor("#2563EB")))
        painter.drawEllipse(ap, 4.0, 4.0)
    painter.restore()


def paint_snap_feedback(
    painter: QPainter,
    board: QRectF,
    snap_result: SnapResult | None,
) -> None:
    """Paint magnetic snap glyph and smart alignment guide hairlines."""
    if snap_result is None or snap_result.kind == "none":
        return
    painter.save()
    if snap_result.alignment_lines:
        g_pen = QPen(QColor("#EC4899"), 1.1, Qt.PenStyle.DashLine)
        painter.setPen(g_pen)
        for a, b, _kind in snap_result.alignment_lines:
            painter.drawLine(_n2p(board, a), _n2p(board, b))
    sp = _n2p(board, snap_result.point)
    painter.setPen(QPen(QColor("#DB2777"), 1.8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if snap_result.kind == "vertex":
        painter.drawEllipse(sp, 6.0, 6.0)
    elif snap_result.kind in ("midpoint", "third"):
        poly = QPolygonF(
            [
                QPointF(sp.x(), sp.y() - 6.0),
                QPointF(sp.x() + 6.0, sp.y()),
                QPointF(sp.x(), sp.y() + 6.0),
                QPointF(sp.x() - 6.0, sp.y()),
            ]
        )
        painter.drawPolygon(poly)
    elif snap_result.kind == "intersection":
        painter.drawLine(QPointF(sp.x() - 5, sp.y() - 5), QPointF(sp.x() + 5, sp.y() + 5))
        painter.drawLine(QPointF(sp.x() + 5, sp.y() - 5), QPointF(sp.x() - 5, sp.y() + 5))
    else:
        painter.drawRect(QRectF(sp.x() - 4.5, sp.y() - 4.5, 9.0, 9.0))
    painter.restore()
