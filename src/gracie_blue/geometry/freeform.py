from __future__ import annotations

import math
from enum import StrEnum

from gracie_blue.models import Point


class AppliqueShapeKind(StrEnum):
    CIRCLE = "circle"
    OVAL = "oval"
    HALF_CIRCLE = "half_circle"
    MELON = "melon"
    STAR = "star"
    HEART = "heart"
    DIAMOND = "diamond"
    LEAF = "leaf"
    PETAL = "petal"
    FLOWER = "flower"
    TULIP = "tulip"
    CURVED_STEM = "curved_stem"


APPLIQUE_SHAPE_LABELS: tuple[tuple[str, AppliqueShapeKind], ...] = (
    ("Star", AppliqueShapeKind.STAR),
    ("Circle", AppliqueShapeKind.CIRCLE),
    ("Oval", AppliqueShapeKind.OVAL),
    ("Half-Circle / Arch", AppliqueShapeKind.HALF_CIRCLE),
    ("Melon / Orange Peel", AppliqueShapeKind.MELON),
    ("Heart", AppliqueShapeKind.HEART),
    ("Diamond", AppliqueShapeKind.DIAMOND),
    ("Leaf", AppliqueShapeKind.LEAF),
    ("Teardrop / Petal", AppliqueShapeKind.PETAL),
    ("5-Petal Flower", AppliqueShapeKind.FLOWER),
    ("Folk Tulip", AppliqueShapeKind.TULIP),
    ("Curved Bias Stem", AppliqueShapeKind.CURVED_STEM),
)


def _center_points(pts: list[Point]) -> list[Point]:
    if not pts:
        return pts
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    cx = (min(xs) + max(xs)) * 0.5
    cy = (min(ys) + max(ys)) * 0.5
    return [(x - cx, y - cy) for x, y in pts]


def applique_shape_points(kind: AppliqueShapeKind, *, size_in: float = 8.0) -> list[Point]:
    """Generate centered local-inch polygon vertices for classic quilting appliqué shapes."""
    r = max(0.5, size_in / 2.0)

    if kind == AppliqueShapeKind.CIRCLE:
        steps = 32
        return [
            (r * math.cos(2.0 * math.pi * i / steps), r * math.sin(2.0 * math.pi * i / steps))
            for i in range(steps)
        ]

    if kind == AppliqueShapeKind.OVAL:
        steps = 32
        return [
            (
                r * math.cos(2.0 * math.pi * i / steps),
                r * 0.65 * math.sin(2.0 * math.pi * i / steps),
            )
            for i in range(steps)
        ]

    if kind == AppliqueShapeKind.HALF_CIRCLE:
        steps = 20
        pts = [
            (
                r * math.cos(math.pi + math.pi * i / steps),
                r * math.sin(math.pi + math.pi * i / steps),
            )
            for i in range(steps + 1)
        ]
        return _center_points(pts)

    if kind == AppliqueShapeKind.MELON:
        # True circular-arc orange peel / melon lens (vertical axis, length 2r, width ~0.72r)
        steps = 16
        half_span = math.radians(52.0)
        arc_r = r / math.sin(half_span)
        x_off = arc_r * math.cos(half_span)
        pts = []
        # Right curved edge (top to bottom)
        for i in range(steps):
            ang = -half_span + (2.0 * half_span * i / steps)
            pts.append((arc_r * math.cos(ang) - x_off, arc_r * math.sin(ang)))
        # Left curved edge (bottom to top)
        for i in range(steps):
            ang = math.pi - half_span + (2.0 * half_span * i / steps)
            pts.append((arc_r * math.cos(ang) + x_off, arc_r * math.sin(ang)))
        return _center_points(pts)

    if kind == AppliqueShapeKind.STAR:
        pts = []
        inner_r = r * 0.42
        for i in range(10):
            angle = math.radians(-90.0 + i * 36.0)
            rad = r if i % 2 == 0 else inner_r
            pts.append((rad * math.cos(angle), rad * math.sin(angle)))
        return pts

    if kind == AppliqueShapeKind.DIAMOND:
        return [(0.0, -r), (r * 0.72, 0.0), (0.0, r), (-r * 0.72, 0.0)]

    if kind == AppliqueShapeKind.LEAF:
        # Classic botanical quilting leaf: plump curved sides tapering to a crisp top tip
        # and gentle stemmed base
        steps = 16
        pts = []
        # Right edge from tip (0, -r) through full lower-middle belly to base (0, r)
        for i in range(steps + 1):
            t = i / steps
            y = -r + 2.0 * r * t
            # Asymmetric botanical width profile (widest slightly below center, sharp top tip)
            w = r * 0.62 * math.sin(math.pi * t) * (0.72 + 0.48 * math.sin(math.pi * (t**0.75)))
            pts.append((w, y))
        for i in range(steps - 1, 0, -1):
            t = i / steps
            y = -r + 2.0 * r * t
            w = r * 0.62 * math.sin(math.pi * t) * (0.72 + 0.48 * math.sin(math.pi * (t**0.75)))
            pts.append((-w, y))
        return _center_points(pts)

    if kind == AppliqueShapeKind.PETAL:
        # Plump rounded top tapering to a pointed base (classic teardrop / Dresden petal)
        pts = []
        top_steps = 16
        top_r = r * 0.48
        cy_top = -r + top_r
        # Rounded top arc from left (-pi) across top (-pi/2) to right (0)
        for i in range(top_steps + 1):
            ang = math.pi + math.pi * i / top_steps
            pts.append((top_r * math.cos(ang), cy_top + top_r * math.sin(ang)))
        # Smoothly tapered sides to pointed bottom (0, r)
        side_steps = 8
        for i in range(1, side_steps + 1):
            t = i / side_steps
            mt = 1.0 - t
            x = (mt**2) * top_r + 2.0 * mt * t * (top_r * 0.65)
            y = (mt**2) * cy_top + 2.0 * mt * t * (r * 0.45) + (t**2) * r
            pts.append((x, y))
        for i in range(1, side_steps):
            t = i / side_steps
            mt = 1.0 - t
            x = -(2.0 * mt * t * (top_r * 0.65) + (t**2) * top_r)
            y = (mt**2) * r + 2.0 * mt * t * (r * 0.45) + (t**2) * cy_top
            pts.append((x, y))
        return _center_points(pts)

    if kind == AppliqueShapeKind.FLOWER:
        # 5-petal quilted blossom with crisp pinched notches between plump petals
        steps = 60
        pts = []
        for i in range(steps):
            theta = -math.pi / 2.0 + 2.0 * math.pi * i / steps
            lobe = abs(math.cos(2.5 * (theta + math.pi / 2.0)))
            rad = r * (0.46 + 0.54 * (lobe**0.65))
            pts.append((rad * math.cos(theta), rad * math.sin(theta)))
        return _center_points(pts)

    if kind == AppliqueShapeKind.TULIP:
        # Classic folk-art 3-lobe quilt tulip
        ctrl: list[Point] = [
            (0.0, -r),  # center peak
            (r * 0.24, -r * 0.42),  # right inner valley
            (r * 0.66, -r * 0.82),  # right outer petal peak
            (r * 0.78, -r * 0.05),  # right cheek
            (r * 0.46, r * 0.78),  # right lower bowl
            (0.0, r * 0.96),  # bottom base
            (-r * 0.46, r * 0.78),  # left lower bowl
            (-r * 0.78, -r * 0.05),  # left cheek
            (-r * 0.66, -r * 0.82),  # left outer petal peak
            (-r * 0.24, -r * 0.42),  # left inner valley
        ]
        # Keep the 3 tips crisp while curving the bowl cleanly via piecewise quadratic sampling
        pts = [
            (0.0, -r),
            (r * 0.22, -r * 0.46),
            (r * 0.66, -r * 0.82),
        ]
        # Right curved bowl: (0.66r, -0.82r) -> (0.86r, 0.15r) -> (0, r)
        for i in range(1, 13):
            t = i / 12.0
            mt = 1.0 - t
            x = (mt**2) * (r * 0.66) + 2.0 * mt * t * (r * 0.96)
            y = (mt**2) * (-r * 0.82) + 2.0 * mt * t * (r * 0.62) + (t**2) * r
            pts.append((x, y))
        # Left curved bowl: (0, r) -> (-0.86r, 0.15r) -> (-0.66r, -0.82r)
        for i in range(1, 13):
            t = i / 12.0
            mt = 1.0 - t
            x = 2.0 * mt * t * (-r * 0.96) + (t**2) * (-r * 0.66)
            y = (mt**2) * r + 2.0 * mt * t * (r * 0.62) + (t**2) * (-r * 0.82)
            pts.append((x, y))
        pts.append((-r * 0.22, -r * 0.46))
        del ctrl
        return _center_points(pts)

    if kind == AppliqueShapeKind.CURVED_STEM:
        # Graceful S-curve bias appliqué stem strip of uniform width (~0.14 * size_in)
        half_w = max(0.14, r * 0.14)
        steps = 20
        centerline: list[Point] = []
        for i in range(steps + 1):
            t = i / steps
            y = -r + 2.0 * r * t
            x = r * 0.34 * math.sin(math.pi * (t - 0.5) * 1.35)
            centerline.append((x, y))
        left_side: list[Point] = []
        right_side: list[Point] = []
        for i, (cx, cy) in enumerate(centerline):
            p_prev = centerline[max(0, i - 1)]
            p_next = centerline[min(steps, i + 1)]
            tx = p_next[0] - p_prev[0]
            ty = p_next[1] - p_prev[1]
            tlen = math.hypot(tx, ty) or 1.0
            nx = -ty / tlen
            ny = tx / tlen
            right_side.append((cx + nx * half_w, cy + ny * half_w))
            left_side.append((cx - nx * half_w, cy - ny * half_w))
        return _center_points([*right_side, *reversed(left_side)])

    if kind == AppliqueShapeKind.HEART:
        pts = []
        steps = 48
        scale = r / 16.0
        for i in range(steps):
            t = 2.0 * math.pi * i / steps
            x = 16.0 * (math.sin(t) ** 3)
            y = -(
                13.0 * math.cos(t)
                - 5.0 * math.cos(2.0 * t)
                - 2.0 * math.cos(3.0 * t)
                - math.cos(4.0 * t)
            )
            pts.append((x * scale, y * scale))
        return _center_points(pts)

    raise ValueError(f"Unsupported applique shape kind: {kind!r}.")


def smooth_closed_polygon(
    points: list[Point],
    *,
    subdivisions: int = 6,
) -> list[Point]:
    """Smooth a closed control polygon using closed Catmull-Rom spline interpolation."""
    n = len(points)
    if n < 3:
        return list(points)
    subs = max(2, min(16, int(subdivisions)))
    out: list[Point] = []
    for i in range(n):
        p0 = points[(i - 1) % n]
        p1 = points[i]
        p2 = points[(i + 1) % n]
        p3 = points[(i + 2) % n]
        for step in range(subs):
            t = step / subs
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    return out


def flip_polygon_points(
    points: list[Point],
    *,
    horizontal: bool = True,
) -> list[Point]:
    """Mirror local polygon points across X (horizontal) or Y (vertical), keeping winding."""
    if not points:
        return []
    flipped = [(-x, y) if horizontal else (x, -y) for x, y in points]
    flipped.reverse()
    return flipped
