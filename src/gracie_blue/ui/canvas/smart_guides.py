"""Main-canvas smart alignment & physical-inch distance callout guides."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPen
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
)

from gracie_blue.models import Point, RectBounds


@dataclass(frozen=True)
class SmartGuideMatch:
    """Result of snapping a moving bounding box to quilt canvas & sibling items."""

    snapped_x_in: float
    snapped_y_in: float
    dx_in: float
    dy_in: float
    guide_lines_in: tuple[tuple[Point, Point], ...] = ()
    distance_labels: tuple[tuple[Point, Point, str], ...] = ()


def compute_canvas_smart_snap(
    moving_bounds: RectBounds,
    *,
    canvas_bounds: RectBounds,
    sibling_bounds: Sequence[RectBounds],
    tolerance_in: float = 0.35,
    suspend: bool = False,
) -> SmartGuideMatch:
    """Snap a moving rectangle's edges/center to canvas & siblings with distance labels."""
    if suspend:
        return SmartGuideMatch(
            snapped_x_in=moving_bounds.x,
            snapped_y_in=moving_bounds.y,
            dx_in=0.0,
            dy_in=0.0,
        )

    tol = max(0.05, float(tolerance_in))
    mx0, my0 = moving_bounds.x, moving_bounds.y
    mw, mh = moving_bounds.width, moving_bounds.height
    mx_c, my_c = mx0 + mw * 0.5, my0 + mh * 0.5
    mx1, my1 = mx0 + mw, my0 + mh

    x_targets: list[tuple[float, float, float]] = [
        (canvas_bounds.x, canvas_bounds.y, canvas_bounds.y + canvas_bounds.height),
        (
            canvas_bounds.x + canvas_bounds.width * 0.5,
            canvas_bounds.y,
            canvas_bounds.y + canvas_bounds.height,
        ),
        (
            canvas_bounds.x + canvas_bounds.width,
            canvas_bounds.y,
            canvas_bounds.y + canvas_bounds.height,
        ),
    ]
    y_targets: list[tuple[float, float, float]] = [
        (canvas_bounds.y, canvas_bounds.x, canvas_bounds.x + canvas_bounds.width),
        (
            canvas_bounds.y + canvas_bounds.height * 0.5,
            canvas_bounds.x,
            canvas_bounds.x + canvas_bounds.width,
        ),
        (
            canvas_bounds.y + canvas_bounds.height,
            canvas_bounds.x,
            canvas_bounds.x + canvas_bounds.width,
        ),
    ]

    for sb in sibling_bounds:
        sy0, sy1 = sb.y, sb.y + sb.height
        sx0, sx1 = sb.x, sb.x + sb.width
        x_targets.extend(
            [
                (sx0, min(sy0, my0), max(sy1, my1)),
                (sx0 + sb.width * 0.5, min(sy0, my0), max(sy1, my1)),
                (sx1, min(sy0, my0), max(sy1, my1)),
            ]
        )
        y_targets.extend(
            [
                (sy0, min(sx0, mx0), max(sx1, mx1)),
                (sy0 + sb.height * 0.5, min(sx0, mx0), max(sx1, mx1)),
                (sy1, min(sx0, mx0), max(sx1, mx1)),
            ]
        )

    best_dx = 0.0
    best_x_dist = tol + 1e-9
    best_x_line: tuple[Point, Point] | None = None
    for mv_x in (mx0, mx_c, mx1):
        for tx, span_y0, span_y1 in x_targets:
            d = abs(tx - mv_x)
            if d < best_x_dist:
                best_x_dist = d
                best_dx = tx - mv_x
                best_x_line = ((tx, span_y0), (tx, span_y1))

    best_dy = 0.0
    best_y_dist = tol + 1e-9
    best_y_line: tuple[Point, Point] | None = None
    for mv_y in (my0, my_c, my1):
        for ty, span_x0, span_x1 in y_targets:
            d = abs(ty - mv_y)
            if d < best_y_dist:
                best_y_dist = d
                best_dy = ty - mv_y
                best_y_line = ((span_x0, ty), (span_x1, ty))

    lines: list[tuple[Point, Point]] = []
    if best_x_line is not None:
        lines.append(best_x_line)
    if best_y_line is not None:
        lines.append(best_y_line)

    sn_x = mx0 + best_dx
    sn_y = my0 + best_dy
    sn_xc = sn_x + mw * 0.5
    sn_yc = sn_y + mh * 0.5
    sn_x1 = sn_x + mw
    sn_y1 = sn_y + mh

    # Distance callouts to nearest quilt edges
    dist_labels: list[tuple[Point, Point, str]] = []
    gap_left = sn_x - canvas_bounds.x
    gap_right = (canvas_bounds.x + canvas_bounds.width) - sn_x1
    if 0.05 < gap_left <= gap_right:
        dist_labels.append(((canvas_bounds.x, sn_yc), (sn_x, sn_yc), f'{gap_left:.2f}"'))
    elif gap_right > 0.05:
        dist_labels.append(
            ((sn_x1, sn_yc), (canvas_bounds.x + canvas_bounds.width, sn_yc), f'{gap_right:.2f}"')
        )

    gap_top = sn_y - canvas_bounds.y
    gap_bot = (canvas_bounds.y + canvas_bounds.height) - sn_y1
    if 0.05 < gap_top <= gap_bot:
        dist_labels.append(((sn_xc, canvas_bounds.y), (sn_xc, sn_y), f'{gap_top:.2f}"'))
    elif gap_bot > 0.05:
        dist_labels.append(
            ((sn_xc, sn_y1), (sn_xc, canvas_bounds.y + canvas_bounds.height), f'{gap_bot:.2f}"')
        )

    return SmartGuideMatch(
        snapped_x_in=sn_x,
        snapped_y_in=sn_y,
        dx_in=best_dx,
        dy_in=best_dy,
        guide_lines_in=tuple(lines),
        distance_labels=tuple(dist_labels),
    )


def render_canvas_smart_guides(
    scene: QGraphicsScene,
    match: SmartGuideMatch,
    *,
    units_per_inch: float,
    z_value: float = 1050.0,
) -> list[QGraphicsItem]:
    """Paint crisp magenta alignment lines & physical-inch distance pills onto the canvas."""
    items: list[QGraphicsItem] = []
    guide_pen = QPen(QColor("#DB2777"), 1.3, Qt.PenStyle.DashLine)
    guide_pen.setCosmetic(True)

    for (ax, ay), (bx, by) in match.guide_lines_in:
        ln = QGraphicsLineItem(
            QLineF(
                ax * units_per_inch,
                ay * units_per_inch,
                bx * units_per_inch,
                by * units_per_inch,
            )
        )
        ln.setPen(guide_pen)
        ln.setZValue(z_value)
        scene.addItem(ln)
        items.append(ln)

    dist_pen = QPen(QColor("#0284C7"), 1.0, Qt.PenStyle.DotLine)
    dist_pen.setCosmetic(True)
    font = QFont("Sans Serif", 8)
    font.setBold(True)
    for (ax, ay), (bx, by), label in match.distance_labels:
        pa_x, pa_y = ax * units_per_inch, ay * units_per_inch
        pb_x, pb_y = bx * units_per_inch, by * units_per_inch
        dln = QGraphicsLineItem(QLineF(pa_x, pa_y, pb_x, pb_y))
        dln.setPen(dist_pen)
        dln.setZValue(z_value - 0.5)
        scene.addItem(dln)
        items.append(dln)

        txt = QGraphicsSimpleTextItem(label)
        txt.setFont(font)
        txt.setBrush(QBrush(QColor("#FFFFFF")))
        txt.setFlag(
            QGraphicsSimpleTextItem.GraphicsItemFlag.ItemIgnoresTransformations,
            True,
        )
        br = txt.boundingRect()
        pill = QGraphicsRectItem(QRectF(-2.0, -1.0, br.width() + 4.0, br.height() + 2.0))
        pill.setBrush(QBrush(QColor(15, 23, 42, 210)))
        pill.setPen(QPen(QColor("#0284C7"), 0.8))
        pill.setFlag(
            QGraphicsRectItem.GraphicsItemFlag.ItemIgnoresTransformations,
            True,
        )
        mx, my = (pa_x + pb_x) * 0.5, (pa_y + pb_y) * 0.5
        pill.setPos(mx - br.width() * 0.5, my - br.height() * 0.5)
        txt.setPos(mx - br.width() * 0.5, my - br.height() * 0.5)
        pill.setZValue(z_value + 0.5)
        txt.setZValue(z_value + 1.0)
        scene.addItem(pill)
        scene.addItem(txt)
        items.extend([pill, txt])

    return items
