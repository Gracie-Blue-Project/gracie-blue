"""Precision drafting math helpers (snap types, angle lock, auto-extend, symmetry, seam hit)."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gracie_blue.geometry.block_builder import (
    SymmetryMode,
    apply_symmetry_to_segment,
    point_in_polygon,
    polygon_signed_area,
)
from gracie_blue.geometry.fpp.polygon_ops import (
    _shared_seam_segments,
    merge_adjacent_polygons,
)
from gracie_blue.models import Point

if TYPE_CHECKING:
    from gracie_blue.geometry.fpp.designer_state import FPPDesignerPiece


@dataclass(frozen=True)
class FPPSnapResult:
    """Result of snapping a normalized canvas point in the FPP Designer."""

    point: Point
    kind: str  # "vertex" | "midpoint" | "edge" | "grid" | "border" | "none"


def _dist_point_to_segment(pt: Point, a: Point, b: Point) -> tuple[float, Point]:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return (math.hypot(pt[0] - a[0], pt[1] - a[1]), a)
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / l2))
    proj = (a[0] + t * dx, a[1] + t * dy)
    return (math.hypot(pt[0] - proj[0], pt[1] - proj[1]), proj)


def snap_fpp_point(
    pieces: Sequence[FPPDesignerPiece],
    pt: Point,
    *,
    grid_divisions: int = 8,
    tolerance: float = 0.035,
) -> FPPSnapResult:
    """Snap a normalized point to vertices, edge midpoints, edges, grid, or border."""
    x = max(0.0, min(1.0, float(pt[0])))
    y = max(0.0, min(1.0, float(pt[1])))

    # 1. Existing piece vertices & edge midpoints (highest priority for clean seam joins)
    best_pt: Point | None = None
    best_kind = "none"
    best_d = tolerance
    for piece in pieces:
        n = len(piece.points)
        for i in range(n):
            v = piece.points[i]
            dv = math.hypot(x - v[0], y - v[1])
            if dv < best_d:
                best_d = dv
                best_pt = v
                best_kind = "vertex"
            nxt = piece.points[(i + 1) % n]
            mid = ((v[0] + nxt[0]) * 0.5, (v[1] + nxt[1]) * 0.5)
            dm = math.hypot(x - mid[0], y - mid[1])
            if dm < best_d * 0.85:
                best_d = dm
                best_pt = (round(mid[0], 5), round(mid[1], 5))
                best_kind = "midpoint"
    if best_pt is not None:
        return FPPSnapResult(point=best_pt, kind=best_kind)

    # 2. Snap onto any existing piece edge (T-junction clean join)
    edge_pt: Point | None = None
    edge_d = tolerance * 0.75
    for piece in pieces:
        n = len(piece.points)
        for i in range(n):
            a, b = piece.points[i], piece.points[(i + 1) % n]
            dp, proj = _dist_point_to_segment((x, y), a, b)
            if dp < edge_d:
                edge_d = dp
                edge_pt = (round(proj[0], 5), round(proj[1], 5))
    if edge_pt is not None:
        return FPPSnapResult(point=edge_pt, kind="edge")

    # 3. Optional snap grid
    if grid_divisions >= 2:
        gx = round(x * grid_divisions) / grid_divisions
        gy = round(y * grid_divisions) / grid_divisions
        if math.hypot(x - gx, y - gy) <= tolerance:
            return FPPSnapResult(point=(round(gx, 5), round(gy, 5)), kind="grid")

    # 4. Outer canvas edges
    hit_border = False
    if x < tolerance:
        x = 0.0
        hit_border = True
    elif 1.0 - x < tolerance:
        x = 1.0
        hit_border = True
    if y < tolerance:
        y = 0.0
        hit_border = True
    elif 1.0 - y < tolerance:
        y = 1.0
        hit_border = True
    return FPPSnapResult(
        point=(round(x, 5), round(y, 5)),
        kind="border" if hit_border else "none",
    )


def snap_line_angle(
    start: Point,
    end: Point,
    *,
    width_in: float = 12.0,
    height_in: float = 12.0,
    step_deg: float = 15.0,
) -> Point:
    """Snap drag endpoint `end` to the nearest `step_deg` angle in physical inches."""
    w = max(0.1, float(width_in))
    h = max(0.1, float(height_in))
    dx_in = (end[0] - start[0]) * w
    dy_in = (end[1] - start[1]) * h
    dist_in = math.hypot(dx_in, dy_in)
    if dist_in <= 1e-7 or step_deg <= 0.0:
        return end

    raw_deg = math.degrees(math.atan2(dy_in, dx_in))
    snapped_deg = round(raw_deg / step_deg) * step_deg
    rad = math.radians(snapped_deg)
    ux = (dist_in * math.cos(rad)) / w
    uy = (dist_in * math.sin(rad)) / h

    # Clamp factor t in [0, 1] so the snapped segment stays cleanly inside [0, 1]^2
    t_max = 1.0
    if abs(ux) > 1e-9:
        bound_x = (1.0 - start[0]) / ux if ux > 0 else -start[0] / ux
        t_max = min(t_max, max(0.0, bound_x))
    if abs(uy) > 1e-9:
        bound_y = (1.0 - start[1]) / uy if uy > 0 else -start[1] / uy
        t_max = min(t_max, max(0.0, bound_y))

    nx = max(0.0, min(1.0, start[0] + ux * t_max))
    ny = max(0.0, min(1.0, start[1] + uy * t_max))
    return (round(nx, 5), round(ny, 5))


def line_metrics_in(
    start: Point,
    end: Point,
    *,
    width_in: float = 12.0,
    height_in: float = 12.0,
) -> tuple[float, float]:
    """Return `(length_in, angle_deg_0_to_180)` for normalized segment `(start, end)`."""
    dx_in = (end[0] - start[0]) * max(0.1, float(width_in))
    dy_in = (end[1] - start[1]) * max(0.1, float(height_in))
    length_in = math.hypot(dx_in, dy_in)
    if length_in <= 1e-8:
        return (0.0, 0.0)
    deg = math.degrees(math.atan2(dy_in, dx_in)) % 180.0
    if abs(deg - 180.0) < 1e-4:
        deg = 0.0
    return (length_in, deg)


def _line_unit_box_t_bounds(start: Point, dx: float, dy: float) -> tuple[float, float]:
    """Return min/max line parameters `t` where `start + t*(dx, dy)` stays in [0, 1]^2."""
    t_lo = -1e9
    t_hi = 1e9
    for coord, d in ((start[0], dx), (start[1], dy)):
        if abs(d) <= 1e-10:
            if coord < -1e-6 or coord > 1.0 + 1e-6:
                return (0.0, 1.0)
            continue
        t0 = (0.0 - coord) / d
        t1 = (1.0 - coord) / d
        if t0 > t1:
            t0, t1 = t1, t0
        t_lo = max(t_lo, t0)
        t_hi = min(t_hi, t1)
    if t_lo > t_hi:
        return (0.0, 1.0)
    return (t_lo, t_hi)


def _line_polygon_t_interval(
    poly: list[Point],
    start: Point,
    dx: float,
    dy: float,
) -> tuple[float, float] | None:
    """Return parameter span `(t_min, t_max)` where the infinite line crosses `poly`."""
    seg_len = math.hypot(dx, dy)
    if seg_len <= 1e-8 or len(poly) < 3:
        return None
    ts: list[float] = []
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        da = (dx * (a[1] - start[1]) - dy * (a[0] - start[0])) / seg_len
        db = (dx * (b[1] - start[1]) - dy * (b[0] - start[0])) / seg_len
        if abs(da) <= 1e-6:
            ts.append(((a[0] - start[0]) * dx + (a[1] - start[1]) * dy) / (seg_len * seg_len))
        if (da > 1e-6 and db < -1e-6) or (da < -1e-6 and db > 1e-6):
            u = da / (da - db)
            ix = a[0] + u * (b[0] - a[0])
            iy = a[1] + u * (b[1] - a[1])
            ts.append(((ix - start[0]) * dx + (iy - start[1]) * dy) / (seg_len * seg_len))
    if len(ts) < 2:
        return None
    t_min, t_max = min(ts), max(ts)
    if t_max - t_min <= 1e-5:
        return None
    return (t_min, t_max)


def extend_split_segment_to_bounds(
    start: Point,
    end: Point,
    *,
    polygons: Sequence[list[Point]] | None = None,
) -> tuple[Point, Point]:
    """Extend a short segment wall-to-wall across all touched polygons (clamped to [0, 1]^2)."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    if math.hypot(dx, dy) <= 1e-6:
        return (start, end)

    box_lo, box_hi = _line_unit_box_t_bounds(start, dx, dy)
    mid = ((start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5)

    ext_lo: float | None = None
    ext_hi: float | None = None
    if polygons:
        for poly in polygons:
            span = _line_polygon_t_interval(poly, start, dx, dy)
            if span is None:
                continue
            p_lo, p_hi = span
            touches = (
                point_in_polygon(start, poly)
                or point_in_polygon(end, poly)
                or point_in_polygon(mid, poly)
                or (min(1.0, p_hi) - max(0.0, p_lo) > 1e-4)
            )
            if touches:
                ext_lo = p_lo if ext_lo is None else min(ext_lo, p_lo)
                ext_hi = p_hi if ext_hi is None else max(ext_hi, p_hi)

    if ext_lo is None or ext_hi is None:
        final_lo, final_hi = box_lo, box_hi
    else:
        final_lo = max(box_lo, min(0.0, ext_lo))
        final_hi = min(box_hi, max(1.0, ext_hi))

    p1 = (
        round(max(0.0, min(1.0, start[0] + final_lo * dx)), 5),
        round(max(0.0, min(1.0, start[1] + final_lo * dy)), 5),
    )
    p2 = (
        round(max(0.0, min(1.0, start[0] + final_hi * dx)), 5),
        round(max(0.0, min(1.0, start[1] + final_hi * dy)), 5),
    )
    if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-5:
        return (start, end)
    return (p1, p2)


def expand_symmetric_segments(
    p1: Point,
    p2: Point,
    symmetry: SymmetryMode,
) -> list[tuple[Point, Point]]:
    """Expand `(p1, p2)` across `[0, 1]^2` mirror symmetry modes."""
    if symmetry == SymmetryMode.NONE:
        return [(p1, p2)]
    segs = apply_symmetry_to_segment(p1, p2, symmetry, geometry_family="square")
    return list(segs) if segs else [(p1, p2)]


def find_shared_seam_at_point(
    pieces: Sequence[FPPDesignerPiece],
    pt: Point,
    *,
    tolerance: float = 0.025,
    visible_check: Callable[[str], bool] | None = None,
    locked_check: Callable[[str], bool] | None = None,
) -> tuple[int, int, tuple[Point, Point]] | None:
    """Find closest shared mergeable seam within `tolerance` of `pt`."""
    eligible = [
        p
        for p in pieces
        if (visible_check is None or visible_check(p.section_label))
        and (locked_check is None or not locked_check(p.section_label))
    ]
    best_dist = tolerance
    best_match: tuple[int, int, tuple[Point, Point]] | None = None

    for i in range(len(eligible)):
        pa = eligible[i]
        for j in range(i + 1, len(eligible)):
            pb = eligible[j]
            segs = _shared_seam_segments(pa.points, pb.points)
            if not segs:
                continue
            cand_dist = best_dist
            cand_seg: tuple[Point, Point] | None = None
            for a, b in segs:
                d, _proj = _dist_point_to_segment(pt, a, b)
                if d < cand_dist:
                    cand_dist = d
                    cand_seg = (a, b)
            if cand_seg is not None and merge_adjacent_polygons(pa.points, pb.points) is not None:
                best_dist = cand_dist
                best_match = (pa.piece_id, pb.piece_id, cand_seg)
    return best_match


@dataclass(frozen=True)
class FPPPieceWarning:
    """Sewability warning for tiny, narrow, or sharp-angled FPP pieces."""

    piece_id: int
    section_label: str
    piece_number: int
    min_angle_deg: float
    min_width_in: float
    area_sq_in: float
    reasons: tuple[str, ...]
    message: str


@dataclass(frozen=True)
class FPPEditableVertex:
    """Shared FPP seam vertex handle with movement constraint metadata."""

    point: Point
    constraint: str  # "free" | "border_x" | "border_y" | "edge_slide"
    slide_line: tuple[Point, Point] | None
    piece_ids: tuple[int, ...]


def analyze_fpp_sewability(
    pieces: Sequence[FPPDesignerPiece],
    *,
    width_in: float = 12.0,
    height_in: float = 12.0,
    min_angle_deg: float = 18.0,
    min_width_in: float = 0.50,
    min_area_sq_in: float = 0.15,
) -> list[FPPPieceWarning]:
    """Inspect pieces in physical inches and flag tiny widths, tiny areas, or sharp angles."""
    w = max(0.1, float(width_in))
    h = max(0.1, float(height_in))
    warnings: list[FPPPieceWarning] = []

    for piece in sorted(pieces, key=lambda p: (p.section_label, p.piece_number, p.piece_id)):
        if len(piece.points) < 3:
            continue
        poly_in = [(pt[0] * w, pt[1] * h) for pt in piece.points]
        area_sq = abs(polygon_signed_area(poly_in))
        n = len(poly_in)

        min_ang = 180.0
        for i in range(n):
            a = poly_in[i - 1]
            b = poly_in[i]
            c = poly_in[(i + 1) % n]
            ux, uy = a[0] - b[0], a[1] - b[1]
            vx, vy = c[0] - b[0], c[1] - b[1]
            lu = math.hypot(ux, uy)
            lv = math.hypot(vx, vy)
            if lu <= 1e-7 or lv <= 1e-7:
                continue
            cos_a = max(-1.0, min(1.0, (ux * vx + uy * vy) / (lu * lv)))
            ang = math.degrees(math.acos(cos_a))
            if ang < min_ang:
                min_ang = ang

        # Minimum caliper thickness perpendicular to any polygon edge
        min_w = float("inf")
        for i in range(n):
            p0 = poly_in[i]
            p1 = poly_in[(i + 1) % n]
            ex, ey = p1[0] - p0[0], p1[1] - p0[1]
            el = math.hypot(ex, ey)
            if el <= 1e-7:
                continue
            nx, ny = -ey / el, ex / el
            projs = [pt[0] * nx + pt[1] * ny for pt in poly_in]
            span = max(projs) - min(projs)
            if span < min_w:
                min_w = span
        if min_w == float("inf"):
            min_w = 0.0

        reasons: list[str] = []
        notes: list[str] = []
        if min_ang < min_angle_deg:
            reasons.append("sharp_angle")
            notes.append(f"sharp {min_ang:.0f}° corner (< {min_angle_deg:.0f}°)")
        if min_w < min_width_in or area_sq < min_area_sq_in:
            reasons.append("tiny_piece")
            notes.append(f'tiny {min_w:.2f}" wide / {area_sq:.2f} sq in')

        if reasons:
            lbl = f"{piece.section_label}{piece.piece_number}"
            warnings.append(
                FPPPieceWarning(
                    piece_id=piece.piece_id,
                    section_label=piece.section_label,
                    piece_number=piece.piece_number,
                    min_angle_deg=round(min_ang, 1),
                    min_width_in=round(min_w, 3),
                    area_sq_in=round(area_sq, 3),
                    reasons=tuple(reasons),
                    message=f"{lbl}: " + "; ".join(notes),
                )
            )
    return warnings


def find_editable_vertices(
    pieces: Sequence[FPPDesignerPiece],
    *,
    locked_check: Callable[[str], bool] | None = None,
    tol: float = 1e-4,
) -> list[FPPEditableVertex]:
    """Return shared seam/border vertices safe for nudging without unlocking sections."""
    scale = 1.0 / max(tol, 1e-5)
    groups: dict[tuple[int, int], tuple[Point, list[int], set[str]]] = {}

    for piece in pieces:
        for pt in piece.points:
            key = (round(pt[0] * scale), round(pt[1] * scale))
            if key not in groups:
                groups[key] = (pt, [piece.piece_id], {piece.section_label})
            else:
                if piece.piece_id not in groups[key][1]:
                    groups[key][1].append(piece.piece_id)
                groups[key][2].add(piece.section_label)

    editable: list[FPPEditableVertex] = []
    for _key, (pt, pids, secs) in sorted(groups.items()):
        x, y = pt
        on_x_border = x <= tol or x >= 1.0 - tol
        on_y_border = y <= tol or y >= 1.0 - tol
        # Outer corners cannot move without altering block bounds
        if on_x_border and on_y_border:
            continue
        if locked_check is not None and any(locked_check(s) for s in secs):
            continue

        if on_x_border:
            editable.append(
                FPPEditableVertex(
                    point=pt,
                    constraint="border_y",
                    slide_line=((x, 0.0), (x, 1.0)),
                    piece_ids=tuple(pids),
                )
            )
            continue
        if on_y_border:
            editable.append(
                FPPEditableVertex(
                    point=pt,
                    constraint="border_x",
                    slide_line=((0.0, y), (1.0, y)),
                    piece_ids=tuple(pids),
                )
            )
            continue

        # Check if interior vertex sits cleanly inside another piece's edge (T-junction slide)
        containing_edges: list[tuple[Point, Point]] = []
        locked_support = False
        for piece in pieces:
            n = len(piece.points)
            for i in range(n):
                a, b = piece.points[i], piece.points[(i + 1) % n]
                if math.hypot(x - a[0], y - a[1]) <= tol * 5:
                    continue
                if math.hypot(x - b[0], y - b[1]) <= tol * 5:
                    continue
                d, _proj = _dist_point_to_segment(pt, a, b)
                if d <= tol * 2.0:
                    containing_edges.append((a, b))
                    if locked_check is not None and locked_check(piece.section_label):
                        locked_support = True

        if locked_support:
            continue
        if len(containing_edges) >= 1:
            # Verify all supporting edges share one line; if not, lock vertex cleanly
            a0, b0 = containing_edges[0]
            l0 = math.hypot(b0[0] - a0[0], b0[1] - a0[1])
            if l0 <= 1e-6:
                continue
            ux, uy = (b0[0] - a0[0]) / l0, (b0[1] - a0[1]) / l0
            collinear = True
            for ae, be in containing_edges[1:]:
                cross_a = abs((ae[0] - a0[0]) * uy - (ae[1] - a0[1]) * ux)
                cross_b = abs((be[0] - a0[0]) * uy - (be[1] - a0[1]) * ux)
                if cross_a > 2e-3 or cross_b > 2e-3:
                    collinear = False
                    break
            if not collinear:
                continue
            editable.append(
                FPPEditableVertex(
                    point=pt,
                    constraint="edge_slide",
                    slide_line=(a0, b0),
                    piece_ids=tuple(pids),
                )
            )
        else:
            editable.append(
                FPPEditableVertex(
                    point=pt,
                    constraint="free",
                    slide_line=None,
                    piece_ids=tuple(pids),
                )
            )
    return editable


def _is_strictly_convex_same_orientation(pts: list[Point], orig_area: float) -> bool:
    if len(pts) < 3:
        return False
    new_area = polygon_signed_area(pts)
    if abs(new_area) <= 1e-4 or orig_area * new_area <= 0.0:
        return False
    n = len(pts)
    signs: int = 0
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        c = pts[(i + 2) % n]
        if math.hypot(b[0] - a[0], b[1] - a[1]) <= 1e-3:
            return False
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cross) <= 1e-7:
            return False
        s = 1 if cross > 0 else -1
        if signs == 0:
            signs = s
        elif signs != s:
            return False
    return True


def validate_moved_vertex_pieces(
    pieces: Sequence[FPPDesignerPiece],
    old_pt: Point,
    new_pt: Point,
    *,
    tol: float = 1e-4,
) -> dict[int, list[Point]] | None:
    """Validate moving `old_pt` -> `new_pt` across all touching pieces."""
    updated: dict[int, list[Point]] = {}
    rounded_new = (round(new_pt[0], 5), round(new_pt[1], 5))
    for piece in pieces:
        matched_idx = [
            idx
            for idx, v in enumerate(piece.points)
            if math.hypot(v[0] - old_pt[0], v[1] - old_pt[1]) <= tol
        ]
        if not matched_idx:
            continue
        orig_area = polygon_signed_area(piece.points)
        cand_pts = list(piece.points)
        for idx in matched_idx:
            cand_pts[idx] = rounded_new
        if not _is_strictly_convex_same_orientation(cand_pts, orig_area):
            return None
        updated[piece.piece_id] = cand_pts
    return updated if updated else None
