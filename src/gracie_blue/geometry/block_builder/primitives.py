from __future__ import annotations

import math
from collections.abc import Sequence
from enum import StrEnum

from gracie_blue.models import Point, block_boundary_polygon

EPS = 1e-6
Segment = tuple[Point, Point]


class SymmetryMode(StrEnum):
    NONE = "none"
    MIRROR_H = "mirror_h"
    MIRROR_V = "mirror_v"
    MIRROR_4 = "mirror_4"
    ROTATE_4 = "rotate_4"
    OCTAGONAL_8 = "octagonal_8"
    ROTATE_3 = "rotate_3"
    TRI_6 = "tri_6"
    ROTATE_6 = "rotate_6"
    HEX_12 = "hex_12"


class SubUnitKind(StrEnum):
    SQUARE = "square"
    HST = "hst"
    QST = "qst"
    FLYING_GEESE = "flying_geese"
    HALF_SPLIT = "half_split"
    SQUARE_IN_SQUARE = "square_in_square"
    HOURGLASS = "hourglass"
    STRIP_SET = "strip_set"
    DRUNKARDS_PATH = "drunkards_path"
    ORANGE_PEEL = "orange_peel"
    ARCH = "arch"
    CIRCLE = "circle"


UNIT_SQUARE_BOUNDARY: tuple[Segment, ...] = (
    ((0.0, 0.0), (1.0, 0.0)),
    ((1.0, 0.0), (1.0, 1.0)),
    ((1.0, 1.0), (0.0, 1.0)),
    ((0.0, 1.0), (0.0, 0.0)),
)


def _clamp01(v: float) -> float:
    if abs(v) <= EPS:
        return 0.0
    if abs(v - 1.0) <= EPS:
        return 1.0
    return max(0.0, min(1.0, v))


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _point_key(p: Point, tol: float = 1e-5) -> tuple[int, int]:
    return (round(p[0] / tol), round(p[1] / tol))


def _boundary_segments(geometry_family: str = "square") -> tuple[Segment, ...]:
    poly = block_boundary_polygon(geometry_family)
    n = len(poly)
    return tuple((poly[i], poly[(i + 1) % n]) for i in range(n))


def _is_boundary_segment(a: Point, b: Point, geometry_family: str = "square") -> bool:
    if geometry_family == "square":
        return (
            (abs(a[0]) <= EPS and abs(b[0]) <= EPS)
            or (abs(a[0] - 1.0) <= EPS and abs(b[0] - 1.0) <= EPS)
            or (abs(a[1]) <= EPS and abs(b[1]) <= EPS)
            or (abs(a[1] - 1.0) <= EPS and abs(b[1] - 1.0) <= EPS)
        )
    for e0, e1 in _boundary_segments(geometry_family):
        ex, ey = e1[0] - e0[0], e1[1] - e0[1]
        elen = math.hypot(ex, ey)
        if elen <= 1e-12:
            continue
        da = abs((a[0] - e0[0]) * ey - (a[1] - e0[1]) * ex) / elen
        db = abs((b[0] - e0[0]) * ey - (b[1] - e0[1]) * ex) / elen
        if da <= 1e-4 and db <= 1e-4:
            return True
    return False


def _clip_segment_to_convex_polygon(
    a: Point,
    b: Point,
    polygon: Sequence[Point],
) -> Segment | None:
    """Cyrus-Beck clip of segment a->b against any convex polygon (CW or CCW)."""
    n = len(polygon)
    if n < 3:
        return None
    # Determine polygon orientation (positive signed area in screen coords -> clockwise)
    signed2 = sum(
        polygon[i][0] * polygon[(i + 1) % n][1] - polygon[(i + 1) % n][0] * polygon[i][1]
        for i in range(n)
    )
    orient = 1.0 if signed2 >= 0.0 else -1.0

    dx = b[0] - a[0]
    dy = b[1] - a[1]
    t0, t1 = 0.0, 1.0

    for i in range(n):
        p0 = polygon[i]
        p1 = polygon[(i + 1) % n]
        ex = p1[0] - p0[0]
        ey = p1[1] - p0[1]
        # Inward normal for screen-space CW polygon is (-ey, ex)
        nx = -ey * orient
        ny = ex * orient
        denom = nx * dx + ny * dy
        num = nx * (a[0] - p0[0]) + ny * (a[1] - p0[1])
        if abs(denom) <= 1e-12:
            if num < -1e-5:
                return None
        else:
            t = -num / denom
            if denom > 0.0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1 + EPS:
                return None

    if t1 < t0 - EPS:
        return None
    c0 = (_clamp01(a[0] + t0 * dx), _clamp01(a[1] + t0 * dy))
    c1 = (_clamp01(a[0] + t1 * dx), _clamp01(a[1] + t1 * dy))
    if _dist(c0, c1) <= EPS:
        return None
    return (c0, c1)


def _clip_segment_to_boundary(
    a: Point,
    b: Point,
    geometry_family: str = "square",
) -> Segment | None:
    if geometry_family == "square":
        return _clip_segment_to_unit_square(a, b)
    return _clip_segment_to_convex_polygon(a, b, block_boundary_polygon(geometry_family))


def _rotate_norm_aspect(
    pt: Point,
    deg: float,
    *,
    aspect: float,
    center: Point,
) -> Point:
    rad = math.radians(deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    sx = (pt[0] - center[0]) * aspect
    sy = pt[1] - center[1]
    rx = sx * cos_a - sy * sin_a
    ry = sx * sin_a + sy * cos_a
    return (center[0] + rx / aspect, center[1] + ry)


def polygon_snap_points(
    geometry_family: str,
    subdivisions: int = 2,
    *,
    half_step: bool = False,
) -> list[Point]:
    """Generate exact isometric / triangular / diamond snap lattice points inside a polygon."""
    n = max(1, int(subdivisions)) * (2 if half_step else 1)
    pts: list[Point] = []
    seen: set[tuple[int, int]] = set()

    def _add(p: Point) -> None:
        cp = (_clamp01(p[0]), _clamp01(p[1]))
        key = _point_key(cp)
        if key not in seen:
            seen.add(key)
            pts.append(cp)

    if geometry_family == "hex":
        verts = block_boundary_polygon("hex")
        center = (0.5, 0.5)
        for i in range(6):
            v1 = verts[i]
            v2 = verts[(i + 1) % 6]
            for a in range(n + 1):
                for b in range(n + 1 - a):
                    c = n - a - b
                    px = (a * center[0] + b * v1[0] + c * v2[0]) / float(n)
                    py = (a * center[1] + b * v1[1] + c * v2[1]) / float(n)
                    _add((px, py))
        return pts

    if geometry_family == "triangle":
        v0, v1, v2 = block_boundary_polygon("triangle")
        for a in range(n + 1):
            for b in range(n + 1 - a):
                c = n - a - b
                px = (a * v0[0] + b * v1[0] + c * v2[0]) / float(n)
                py = (a * v0[1] + b * v1[1] + c * v2[1]) / float(n)
                _add((px, py))
        return pts

    if geometry_family == "diamond":
        top, right, _bot, left = block_boundary_polygon("diamond")
        for i in range(n + 1):
            u = i / float(n)
            for j in range(n + 1):
                v = j / float(n)
                px = top[0] + u * (right[0] - top[0]) + v * (left[0] - top[0])
                py = top[1] + u * (right[1] - top[1]) + v * (left[1] - top[1])
                _add((px, py))
        return pts

    return pts


def polygon_grid_lines(geometry_family: str, subdivisions: int = 2) -> list[Segment]:
    """Generate crisp interior isometric / triangular / diamond guide lines for drafting."""
    n = max(1, int(subdivisions))
    segs: list[Segment] = []
    seen: set[tuple[tuple[int, int], tuple[int, int]]] = set()

    def _add_seg(a: Point, b: Point) -> None:
        if _dist(a, b) <= EPS or _is_boundary_segment(a, b, geometry_family):
            return
        ka, kb = _point_key(a), _point_key(b)
        ek = (ka, kb) if ka <= kb else (kb, ka)
        if ek not in seen:
            seen.add(ek)
            segs.append((a, b))

    if geometry_family == "hex":
        verts = block_boundary_polygon("hex")
        center = (0.5, 0.5)
        # 6 radial spokes
        for v in verts:
            _add_seg(center, v)
        # Concentric rings + wedge subdivisions
        for i in range(6):
            v1 = verts[i]
            v2 = verts[(i + 1) % 6]
            for k in range(1, n):
                t = k / float(n)
                # Parallel to outer edge v1-v2
                p_a = (center[0] + t * (v1[0] - center[0]), center[1] + t * (v1[1] - center[1]))
                p_b = (center[0] + t * (v2[0] - center[0]), center[1] + t * (v2[1] - center[1]))
                _add_seg(p_a, p_b)
                # Parallel to radial spoke center-v1
                q_a = (center[0] + t * (v2[0] - center[0]), center[1] + t * (v2[1] - center[1]))
                q_b = (v1[0] + t * (v2[0] - v1[0]), v1[1] + t * (v2[1] - v1[1]))
                _add_seg(q_a, q_b)
                # Parallel to radial spoke center-v2
                r_a = (center[0] + t * (v1[0] - center[0]), center[1] + t * (v1[1] - center[1]))
                r_b = (v2[0] + t * (v1[0] - v2[0]), v2[1] + t * (v1[1] - v2[1]))
                _add_seg(r_a, r_b)
        return segs

    if geometry_family == "triangle":
        v0, v1, v2 = block_boundary_polygon("triangle")
        for k in range(1, n):
            t = k / float(n)
            # Horizontal parallel to base v1-v2
            _add_seg(
                (v0[0] + t * (v2[0] - v0[0]), v0[1] + t * (v2[1] - v0[1])),
                (v0[0] + t * (v1[0] - v0[0]), v0[1] + t * (v1[1] - v0[1])),
            )
            # Parallel to left edge v0-v2
            _add_seg(
                (v0[0] + t * (v1[0] - v0[0]), v0[1] + t * (v1[1] - v0[1])),
                (v2[0] + t * (v1[0] - v2[0]), v2[1] + t * (v1[1] - v2[1])),
            )
            # Parallel to right edge v0-v1
            _add_seg(
                (v0[0] + t * (v2[0] - v0[0]), v0[1] + t * (v2[1] - v0[1])),
                (v1[0] + t * (v2[0] - v1[0]), v1[1] + t * (v2[1] - v1[1])),
            )
        return segs

    if geometry_family == "diamond":
        top, right, bot, left = block_boundary_polygon("diamond")
        for k in range(1, n):
            t = k / float(n)
            _add_seg(
                (top[0] + t * (right[0] - top[0]), top[1] + t * (right[1] - top[1])),
                (left[0] + t * (bot[0] - left[0]), left[1] + t * (bot[1] - left[1])),
            )
            _add_seg(
                (top[0] + t * (left[0] - top[0]), top[1] + t * (left[1] - top[1])),
                (right[0] + t * (bot[0] - right[0]), right[1] + t * (bot[1] - right[1])),
            )
        # Central horizontal & vertical diagonals
        _add_seg(left, right)
        _add_seg(top, bot)
        return segs

    return segs


def _clip_segment_to_unit_square(a: Point, b: Point) -> Segment | None:
    """Liang-Barsky clip of segment a->b against [0, 1] x [0, 1]."""
    x0, y0 = a
    x1, y1 = b
    dx = x1 - x0
    dy = y1 - y0
    t0, t1 = 0.0, 1.0

    for p, q in (
        (-dx, x0),
        (dx, 1.0 - x0),
        (-dy, y0),
        (dy, 1.0 - y0),
    ):
        if abs(p) <= 1e-12:
            if q < -EPS:
                return None
        else:
            r = q / p
            if p < 0:
                if r > t1 + EPS:
                    return None
                t0 = max(t0, r)
            else:
                if r < t0 - EPS:
                    return None
                t1 = min(t1, r)

    if t1 < t0 - EPS:
        return None
    p0 = (_clamp01(x0 + t0 * dx), _clamp01(y0 + t0 * dy))
    p1 = (_clamp01(x0 + t1 * dx), _clamp01(y0 + t1 * dy))
    if _dist(p0, p1) <= EPS:
        return None
    return (p0, p1)


def apply_symmetry_to_point(
    point: Point,
    mode: SymmetryMode,
    *,
    geometry_family: str = "square",
) -> list[Point]:
    """Return all symmetric images of a normalized [0, 1] point."""
    candidates = _transform_point_symmetry_list(point, mode, geometry_family=geometry_family)
    unique: list[Point] = []
    seen: set[tuple[int, int]] = set()
    for pt in candidates:
        clamped = (_clamp01(pt[0]), _clamp01(pt[1]))
        key = _point_key(clamped)
        if key not in seen:
            seen.add(key)
            unique.append(clamped)
    return unique


def apply_symmetry_to_segment(
    a: Point,
    b: Point,
    mode: SymmetryMode,
    *,
    geometry_family: str = "square",
) -> list[Segment]:
    """Return all symmetric images of a line segment inside the block boundary."""
    pts_a = _transform_point_symmetry_list(a, mode, geometry_family=geometry_family)
    pts_b = _transform_point_symmetry_list(b, mode, geometry_family=geometry_family)

    results: list[Segment] = []
    seen_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    for pa, pb in zip(pts_a, pts_b, strict=True):
        clipped = _clip_segment_to_boundary(pa, pb, geometry_family)
        if clipped is None:
            continue
        ka, kb = _point_key(clipped[0]), _point_key(clipped[1])
        edge_key = (ka, kb) if ka <= kb else (kb, ka)
        if edge_key not in seen_edges:
            seen_edges.add(edge_key)
            results.append(clipped)
    return results


def _transform_point_symmetry_list(
    point: Point,
    mode: SymmetryMode,
    *,
    geometry_family: str = "square",
) -> list[Point]:
    x, y = point
    if mode == SymmetryMode.NONE:
        return [(x, y)]
    if mode == SymmetryMode.MIRROR_H:
        return [(x, y), (1.0 - x, y)]
    if mode == SymmetryMode.MIRROR_V:
        return [(x, y), (x, 1.0 - y)]
    if mode == SymmetryMode.MIRROR_4:
        return [(x, y), (1.0 - x, y), (x, 1.0 - y), (1.0 - x, 1.0 - y)]
    if mode == SymmetryMode.ROTATE_4:
        return [(x, y), (1.0 - y, x), (1.0 - x, 1.0 - y), (y, 1.0 - x)]
    if mode == SymmetryMode.OCTAGONAL_8:
        return [
            (x, y),
            (1.0 - x, y),
            (x, 1.0 - y),
            (1.0 - x, 1.0 - y),
            (y, x),
            (1.0 - y, x),
            (y, 1.0 - x),
            (1.0 - y, 1.0 - x),
        ]
    if mode in (SymmetryMode.ROTATE_3, SymmetryMode.TRI_6):
        aspect = (
            2.0 / math.sqrt(3.0) if geometry_family == "triangle" else math.sqrt(3.0) / 2.0
        )
        center = (0.5, 2.0 / 3.0) if geometry_family == "triangle" else (0.5, 0.5)
        base = [
            _rotate_norm_aspect((x, y), deg, aspect=aspect, center=center)
            for deg in (0.0, 120.0, 240.0)
        ]
        if mode == SymmetryMode.ROTATE_3:
            return base
        mirrored = [
            _rotate_norm_aspect((1.0 - x, y), deg, aspect=aspect, center=center)
            for deg in (0.0, 120.0, 240.0)
        ]
        return base + mirrored
    if mode in (SymmetryMode.ROTATE_6, SymmetryMode.HEX_12):
        aspect = math.sqrt(3.0) / 2.0
        center = (0.5, 0.5)
        base = [
            _rotate_norm_aspect((x, y), deg, aspect=aspect, center=center)
            for deg in (0.0, 60.0, 120.0, 180.0, 240.0, 300.0)
        ]
        if mode == SymmetryMode.ROTATE_6:
            return base
        mirrored = [
            _rotate_norm_aspect((1.0 - x, y), deg, aspect=aspect, center=center)
            for deg in (0.0, 60.0, 120.0, 180.0, 240.0, 300.0)
        ]
        return base + mirrored
    return [(x, y)]


def quadratic_bezier_segments(
    p0: Point,
    ctrl: Point,
    p1: Point,
    *,
    steps: int = 12,
    geometry_family: str = "square",
) -> list[Segment]:
    """Sample a quadratic Bezier curve into smooth piecewise segments inside the block boundary."""
    n = max(4, int(steps))
    pts: list[Point] = []
    for k in range(n + 1):
        t = k / float(n)
        mt = 1.0 - t
        bx = mt * mt * p0[0] + 2.0 * mt * t * ctrl[0] + t * t * p1[0]
        by = mt * mt * p0[1] + 2.0 * mt * t * ctrl[1] + t * t * p1[1]
        pts.append((bx, by))
    segs: list[Segment] = []
    for i in range(n):
        clipped = _clip_segment_to_boundary(pts[i], pts[i + 1], geometry_family)
        if clipped is not None and not _is_boundary_segment(
            clipped[0], clipped[1], geometry_family
        ):
            segs.append(clipped)
    return segs


def apply_symmetry_to_curve(
    p0: Point,
    ctrl: Point,
    p1: Point,
    mode: SymmetryMode,
    *,
    steps: int = 12,
    geometry_family: str = "square",
) -> list[Segment]:
    """Return all symmetric piecewise-linear segments of a quadratic Bezier curve."""
    p0_list = _transform_point_symmetry_list(p0, mode, geometry_family=geometry_family)
    ctrl_list = _transform_point_symmetry_list(ctrl, mode, geometry_family=geometry_family)
    p1_list = _transform_point_symmetry_list(p1, mode, geometry_family=geometry_family)

    results: list[Segment] = []
    seen_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    for a, c, b in zip(p0_list, ctrl_list, p1_list, strict=True):
        for seg in quadratic_bezier_segments(
            a, c, b, steps=steps, geometry_family=geometry_family
        ):
            ka, kb = _point_key(seg[0]), _point_key(seg[1])
            edge_key = (ka, kb) if ka <= kb else (kb, ka)
            if edge_key not in seen_edges:
                seen_edges.add(edge_key)
                results.append(seg)
    return results


def _segment_intersection_params(
    a1: Point,
    a2: Point,
    b1: Point,
    b2: Point,
) -> list[tuple[float, float]]:
    """Return parameter pairs (t, u) in [0, 1] where segments a and b intersect or overlap."""
    ax, ay = a2[0] - a1[0], a2[1] - a1[1]
    bx, by = b2[0] - b1[0], b2[1] - b1[1]
    denom = ax * by - ay * bx
    dx, dy = b1[0] - a1[0], b1[1] - a1[1]

    if abs(denom) > 1e-10:
        t = (dx * by - dy * bx) / denom
        u = (dx * ay - dy * ax) / denom
        if -EPS <= t <= 1.0 + EPS and -EPS <= u <= 1.0 + EPS:
            return [(max(0.0, min(1.0, t)), max(0.0, min(1.0, u)))]
        return []

    # Parallel: check collinearity
    cross = dx * ay - dy * ax
    a_len_sq = ax * ax + ay * ay
    if a_len_sq <= 1e-14 or abs(cross) > 1e-6 * math.sqrt(a_len_sq):
        return []

    # Project b1, b2 onto a and a1, a2 onto b
    params: list[tuple[float, float]] = []
    b_len_sq = bx * bx + by * by
    if b_len_sq <= 1e-14:
        return []

    for pt, u_val in ((b1, 0.0), (b2, 1.0)):
        t_val = ((pt[0] - a1[0]) * ax + (pt[1] - a1[1]) * ay) / a_len_sq
        if -EPS <= t_val <= 1.0 + EPS:
            params.append((max(0.0, min(1.0, t_val)), u_val))
    for pt, t_val in ((a1, 0.0), (a2, 1.0)):
        u_val = ((pt[0] - b1[0]) * bx + (pt[1] - b1[1]) * by) / b_len_sq
        if -EPS <= u_val <= 1.0 + EPS:
            params.append((t_val, max(0.0, min(1.0, u_val))))
    return params


def polygon_signed_area(points: list[Point]) -> float:
    """Signed area (positive for clockwise in Y-down coordinates)."""
    area2 = 0.0
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        area2 += x0 * y1 - x1 * y0
    return 0.5 * area2


def _simplify_collinear(points: list[Point]) -> list[Point]:
    """Remove redundant strictly collinear intermediate vertices from a closed polygon."""
    pts = list(points)
    changed = True
    while changed and len(pts) > 3:
        changed = False
        n = len(pts)
        next_pts: list[Point] = []
        for i in range(n):
            prev_p = pts[(i - 1) % n]
            curr_p = pts[i]
            next_p = pts[(i + 1) % n]
            dx1, dy1 = curr_p[0] - prev_p[0], curr_p[1] - prev_p[1]
            dx2, dy2 = next_p[0] - curr_p[0], next_p[1] - curr_p[1]
            cross = abs(dx1 * dy2 - dy1 * dx2)
            dot = dx1 * dx2 + dy1 * dy2
            if cross <= 1e-7 and dot > 0:
                changed = True
                continue
            next_pts.append(curr_p)
        pts = next_pts
    return pts


def point_in_polygon(point: Point, polygon: list[Point]) -> bool:
    """Ray-casting point-in-polygon test."""
    px, py = point
    inside = False
    n = len(polygon)
    for i in range(n):
        x0, y0 = polygon[i]
        x1, y1 = polygon[(i + 1) % n]
        if (y0 > py) != (y1 > py):
            x_intersect = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
            if px < x_intersect:
                inside = not inside
    return inside


def polygon_interior_point(polygon: list[Point]) -> Point:
    """Return a point guaranteed to lie inside a simple polygon (centroid or ear midpoint)."""
    cx = sum(p[0] for p in polygon) / len(polygon)
    cy = sum(p[1] for p in polygon) / len(polygon)
    if point_in_polygon((cx, cy), polygon):
        return (cx, cy)

    # Fallback for concave polygons: find a convex ear triangle and take its centroid
    n = len(polygon)
    for i in range(n):
        a = polygon[(i - 1) % n]
        b = polygon[i]
        c = polygon[(i + 1) % n]
        tri_centroid = ((a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0)
        if point_in_polygon(tri_centroid, polygon):
            return tri_centroid
    return (cx, cy)


def extract_planar_faces(
    interior_segments: list[Segment],
    *,
    geometry_family: str = "square",
) -> list[list[Point]]:
    """Split the block boundary by interior_segments into minimal non-overlapping polygons."""
    all_segments: list[Segment] = list(_boundary_segments(geometry_family))
    for seg_a, seg_b in interior_segments:
        clipped = _clip_segment_to_boundary(seg_a, seg_b, geometry_family)
        if clipped is not None:
            all_segments.append(clipped)

    # 1. Collect split parameters on every segment
    split_params: list[list[float]] = [[0.0, 1.0] for _ in all_segments]
    n_segs = len(all_segments)
    for i in range(n_segs):
        a1, a2 = all_segments[i]
        for j in range(i + 1, n_segs):
            b1, b2 = all_segments[j]
            for t, u in _segment_intersection_params(a1, a2, b1, b2):
                split_params[i].append(t)
                split_params[j].append(u)

    # 2. Build merged vertex table and deduplicated elementary edges
    vertex_coords: list[Point] = []
    vertex_map: dict[tuple[int, int], int] = {}

    def get_vertex_id(pt: Point) -> int:
        clamped = (_clamp01(pt[0]), _clamp01(pt[1]))
        key = _point_key(clamped)
        existing = vertex_map.get(key)
        if existing is not None:
            return existing
        vid = len(vertex_coords)
        vertex_coords.append(clamped)
        vertex_map[key] = vid
        return vid

    edges: set[tuple[int, int]] = set()
    for seg_idx, (p1, p2) in enumerate(all_segments):
        params = sorted(split_params[seg_idx])
        dedup_t: list[float] = [params[0]]
        for t in params[1:]:
            if t - dedup_t[-1] > 1e-6:
                dedup_t.append(t)
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        for k in range(len(dedup_t) - 1):
            t0, t1 = dedup_t[k], dedup_t[k + 1]
            v0 = get_vertex_id((p1[0] + t0 * dx, p1[1] + t0 * dy))
            v1 = get_vertex_id((p1[0] + t1 * dx, p1[1] + t1 * dy))
            if v0 != v1:
                edges.add((v0, v1) if v0 < v1 else (v1, v0))

    # 3. Iteratively prune degree < 2 vertices (dangling unfinished seams)
    adj: dict[int, set[int]] = {}
    for u, v in edges:
        adj.setdefault(u, set()).add(v)
        adj.setdefault(v, set()).add(u)

    pruning = True
    while pruning:
        pruning = False
        for v in list(adj):
            if len(adj[v]) < 2:
                for nb in list(adj[v]):
                    adj[nb].discard(v)
                del adj[v]
                pruning = True

    # 4. Sort outgoing neighbors by angle around each vertex
    sorted_neighbors: dict[int, list[int]] = {}
    for v, nbs in adj.items():
        vx, vy = vertex_coords[v]
        sorted_neighbors[v] = sorted(
            nbs,
            key=lambda nb: math.atan2(vertex_coords[nb][1] - vy, vertex_coords[nb][0] - vx),
        )

    # 5. Half-edge face walk
    visited: set[tuple[int, int]] = set()
    faces: list[list[Point]] = []

    for u, nbs in sorted_neighbors.items():
        for v in nbs:
            if (u, v) in visited:
                continue
            cycle: list[int] = []
            curr_u, curr_v = u, v
            while (curr_u, curr_v) not in visited:
                visited.add((curr_u, curr_v))
                cycle.append(curr_u)
                v_nbs = sorted_neighbors[curr_v]
                idx = v_nbs.index(curr_u)
                next_v = v_nbs[(idx - 1) % len(v_nbs)]
                curr_u, curr_v = curr_v, next_v
                if len(cycle) > len(edges) * 2 + 4:
                    break

            if len(cycle) < 3:
                continue
            poly = [vertex_coords[vid] for vid in cycle]
            area = polygon_signed_area(poly)
            # In Y-down coordinates, interior minimal faces have positive signed area;
            # the outer boundary has area -1.0.
            if area > 1e-6:
                simplified = _simplify_collinear(poly)
                if len(simplified) >= 3:
                    faces.append(simplified)

    # Deterministic reading order: top-to-bottom, left-to-right by interior centroid
    faces.sort(
        key=lambda poly: (
            round(polygon_interior_point(poly)[1], 4),
            round(polygon_interior_point(poly)[0], 4),
        )
    )
    return faces


def subunit_segments(
    col: int,
    row: int,
    grid_cols: int,
    grid_rows: int,
    kind: SubUnitKind,
    *,
    rotation_deg: int = 0,
    col_end: int | None = None,
    row_end: int | None = None,
) -> list[Segment]:
    """Return normalized [0, 1] seam segments for stamping a quilting sub-unit into a cell/span."""
    c0, c1 = min(col, col_end if col_end is not None else col), max(
        col, col_end if col_end is not None else col
    )
    r0, r1 = min(row, row_end if row_end is not None else row), max(
        row, row_end if row_end is not None else row
    )
    x0 = c0 / grid_cols
    x1 = (c1 + 1) / grid_cols
    y0 = r0 / grid_rows
    y1 = (r1 + 1) / grid_rows
    w = x1 - x0
    h = y1 - y0

    rot = rotation_deg % 360

    def local_to_block(u: float, v: float) -> Point:
        if rot == 90:
            ru, rv = 1.0 - v, u
        elif rot == 180:
            ru, rv = 1.0 - u, 1.0 - v
        elif rot == 270:
            ru, rv = v, 1.0 - u
        else:
            ru, rv = u, v
        return (_clamp01(x0 + ru * w), _clamp01(y0 + rv * h))

    # Sub-cell outline
    segs: list[Segment] = [
        ((x0, y0), (x1, y0)),
        ((x1, y0), (x1, y1)),
        ((x1, y1), (x0, y1)),
        ((x0, y1), (x0, y0)),
    ]

    if kind == SubUnitKind.SQUARE:
        pass
    elif kind == SubUnitKind.HST:
        # Diagonal from top-right to bottom-left in local space (rotatable 0/90/180/270)
        segs.append((local_to_block(1.0, 0.0), local_to_block(0.0, 1.0)))
    elif kind == SubUnitKind.QST:
        segs.append((local_to_block(0.0, 0.0), local_to_block(1.0, 1.0)))
        segs.append((local_to_block(1.0, 0.0), local_to_block(0.0, 1.0)))
    elif kind == SubUnitKind.FLYING_GEESE:
        # Goose pointing up (north) at rotation 0: apex (0.5, 0.0) to bottom corners
        segs.append((local_to_block(0.5, 0.0), local_to_block(0.0, 1.0)))
        segs.append((local_to_block(0.5, 0.0), local_to_block(1.0, 1.0)))
    elif kind == SubUnitKind.HALF_SPLIT:
        # Horizontal split at rotation 0, vertical split at rotation 90
        segs.append((local_to_block(0.0, 0.5), local_to_block(1.0, 0.5)))
    elif kind == SubUnitKind.SQUARE_IN_SQUARE:
        segs.append((local_to_block(0.5, 0.0), local_to_block(1.0, 0.5)))
        segs.append((local_to_block(1.0, 0.5), local_to_block(0.5, 1.0)))
        segs.append((local_to_block(0.5, 1.0), local_to_block(0.0, 0.5)))
        segs.append((local_to_block(0.0, 0.5), local_to_block(0.5, 0.0)))
    elif kind == SubUnitKind.HOURGLASS:
        segs.append((local_to_block(0.0, 0.0), local_to_block(1.0, 1.0)))
        segs.append((local_to_block(1.0, 0.0), local_to_block(0.0, 1.0)))
        segs.append((local_to_block(0.0, 0.5), local_to_block(1.0, 0.5)))
    elif kind == SubUnitKind.STRIP_SET:
        # 4 equal parallel bars (rotate 90° for vertical strips)
        for frac in (0.25, 0.5, 0.75):
            segs.append((local_to_block(0.0, frac), local_to_block(1.0, frac)))
    elif kind == SubUnitKind.DRUNKARDS_PATH:
        # Classic 90-degree quarter-circle arc anchored at corner (0, 0)
        radius = 0.72
        arc_steps = 12
        arc_pts = [
            local_to_block(
                radius * math.cos(math.pi * 0.5 * k / arc_steps),
                radius * math.sin(math.pi * 0.5 * k / arc_steps),
            )
            for k in range(arc_steps + 1)
        ]
        for i in range(arc_steps):
            segs.append((arc_pts[i], arc_pts[i + 1]))
    elif kind == SubUnitKind.ORANGE_PEEL:
        # Symmetric curved melon/lens spanning (0, 0) -> (1, 1)
        p_a = local_to_block(0.0, 0.0)
        p_b = local_to_block(1.0, 1.0)
        c1 = local_to_block(0.78, 0.22)
        c2 = local_to_block(0.22, 0.78)
        segs.extend(quadratic_bezier_segments(p_a, c1, p_b, steps=12))
        segs.extend(quadratic_bezier_segments(p_a, c2, p_b, steps=12))
    elif kind == SubUnitKind.ARCH:
        # Smooth semicircular arch/clamshell spanning bottom edge (0, 1) -> (1, 1)
        arch_steps = 14
        arch_pts = [
            local_to_block(
                0.5 - 0.5 * math.cos(math.pi * k / arch_steps),
                1.0 - 0.85 * math.sin(math.pi * k / arch_steps),
            )
            for k in range(arch_steps + 1)
        ]
        for i in range(arch_steps):
            segs.append((arch_pts[i], arch_pts[i + 1]))
    elif kind == SubUnitKind.CIRCLE:
        # Inscribed circle + 4 cardinal seam tabs (simple gap-free patchwork polygons)
        radius = 0.36
        circ_steps = 16
        circ_pts = [
            local_to_block(
                0.5 + radius * math.cos(2.0 * math.pi * k / circ_steps),
                0.5 + radius * math.sin(2.0 * math.pi * k / circ_steps),
            )
            for k in range(circ_steps)
        ]
        for i in range(circ_steps):
            segs.append((circ_pts[i], circ_pts[(i + 1) % circ_steps]))
        # 4 cardinal bridge seams so surrounding corners are simple non-overlapping patches
        segs.append((local_to_block(0.5, 0.0), local_to_block(0.5, 0.5 - radius)))
        segs.append((local_to_block(1.0, 0.5), local_to_block(0.5 + radius, 0.5)))
        segs.append((local_to_block(0.5, 1.0), local_to_block(0.5, 0.5 + radius)))
        segs.append((local_to_block(0.0, 0.5), local_to_block(0.5 - radius, 0.5)))

    return [s for s in segs if not _is_boundary_segment(s[0], s[1])]


def _point_to_segment_distance(pt: Point, a: Point, b: Point) -> float:
    px, py = pt
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-14:
        return _dist(pt, a)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len_sq))
    proj = (ax + t * dx, ay + t * dy)
    return _dist(pt, proj)
