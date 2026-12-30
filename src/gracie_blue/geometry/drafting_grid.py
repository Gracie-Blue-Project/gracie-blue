"""Shared advanced drafting grids, ruler guides, construction geometry & layered snap engine.

Used by both the Block Designer and the FPP Designer so both workshops share identical
CAD-lite precision math with zero external dependencies beyond NumPy and Pillow.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from PIL import Image, ImageOps

from gracie_blue.geometry.block_builder.primitives import (
    _clip_segment_to_convex_polygon,
    polygon_grid_lines,
    polygon_snap_points,
)
from gracie_blue.models import BLOCK_GEOMETRY_ASPECT_RATIOS, Point, block_boundary_polygon

DraftingGridMode = Literal["rectangular", "inch", "octagonal", "polar", "isometric"]
SnapKind = Literal[
    "vertex",
    "intersection",
    "midpoint",
    "third",
    "guide",
    "edge",
    "grid",
    "border",
    "angle",
    "none",
]
Segment2D = tuple[Point, Point]
AlignmentGuideLine = tuple[Point, Point, str]  # (a, b, style: "h" | "v" | "perp" | "parallel")

DRAFTING_GRID_MODE_LABELS: dict[DraftingGridMode, str] = {
    "rectangular": "Rect",
    "inch": "Inch",
    "octagonal": "45° Oct",
    "polar": "Polar",
    "isometric": "60° Iso",
}


@dataclass(frozen=True)
class DraftingGridSpec:
    """Configuration for a Block or FPP Designer drafting grid."""

    mode: DraftingGridMode = "rectangular"
    cols: int = 4
    rows: int = 4
    inch_step: float = 0.5
    octagonal_divisions: int = 2
    polar_rings: int = 4
    polar_rays: int = 16
    polar_center: Point = (0.5, 0.5)
    iso_divisions: int = 6
    half_step: bool = False


@dataclass(frozen=True)
class RulerGuide:
    """Persistent horizontal or vertical draggable guide line in normalized [0, 1] space."""

    id: str
    orientation: Literal["h", "v"]
    pos_norm: float


@dataclass(frozen=True)
class ConstructionItem:
    """Non-cutting straightedge line or compass circle drawn for reference/snapping."""

    id: str
    kind: Literal["line", "circle"]
    p1: Point
    p2: Point


@dataclass(frozen=True)
class SnapSettings:
    """Granular per-target snap configuration for both designers."""

    enabled: bool = True
    snap_grid: bool = True
    snap_vertices: bool = True
    snap_midpoints: bool = True
    snap_intersections: bool = True
    snap_edge_thirds: bool = False
    snap_on_edge: bool = True
    snap_guides: bool = True
    smart_guides: bool = True
    angle_lock_deg: float = 0.0  # 0 = Shift-only 15°; otherwise always lock to this step


@dataclass(frozen=True)
class SnapResult:
    """Resolved snap point, target kind, and optional live smart alignment guide lines."""

    point: Point
    kind: SnapKind = "none"
    alignment_lines: tuple[AlignmentGuideLine, ...] = ()


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


def _clip_line_to_unit_box(p0: Point, dx: float, dy: float) -> Segment2D | None:
    """Clip an infinite line `p0 + t*(dx, dy)` to the unit square [0, 1]^2."""
    t_lo = -1e9
    t_hi = 1e9
    for coord, d in ((p0[0], dx), (p0[1], dy)):
        if abs(d) <= 1e-12:
            if coord < -1e-7 or coord > 1.0 + 1e-7:
                return None
            continue
        t0 = (0.0 - coord) / d
        t1 = (1.0 - coord) / d
        if t0 > t1:
            t0, t1 = t1, t0
        t_lo = max(t_lo, t0)
        t_hi = min(t_hi, t1)
    if t_hi <= t_lo + 1e-7:
        return None
    a = (_clamp01(p0[0] + t_lo * dx), _clamp01(p0[1] + t_lo * dy))
    b = (_clamp01(p0[0] + t_hi * dx), _clamp01(p0[1] + t_hi * dy))
    if math.hypot(b[0] - a[0], b[1] - a[1]) <= 1e-6:
        return None
    return (a, b)


def _clip_to_family(a: Point, b: Point, geometry_family: str) -> Segment2D | None:
    if geometry_family in BLOCK_GEOMETRY_ASPECT_RATIOS:
        return _clip_segment_to_convex_polygon(a, b, block_boundary_polygon(geometry_family))
    return (a, b)


def _octagonal_positions(divisions: int) -> list[float]:
    """Return sorted 1:sqrt(2) octagonal grid coordinates in [0, 1].

    At divisions=2: ``[0.0, 0.29289, 0.5, 0.70711, 1.0]`` (classic LeMoyne Star / Snowball).
    At divisions=4: adds midpoints of each octagonal span.
    """
    a = 1.0 / (2.0 + math.sqrt(2.0))  # ~0.2928932
    base = [0.0, a, 0.5, 1.0 - a, 1.0]
    if divisions <= 2:
        return base
    out: list[float] = []
    for i in range(len(base) - 1):
        out.append(base[i])
        out.append((base[i] + base[i + 1]) * 0.5)
    out.append(1.0)
    return out


def _dedupe_points(points: Sequence[Point], tol: float = 1e-4) -> list[Point]:
    seen: set[tuple[int, int]] = set()
    out: list[Point] = []
    for x, y in points:
        if x < -1e-5 or x > 1.0 + 1e-5 or y < -1e-5 or y > 1.0 + 1e-5:
            continue
        cx, cy = _clamp01(x), _clamp01(y)
        k = (round(cx / tol), round(cy / tol))
        if k not in seen:
            seen.add(k)
            out.append((round(cx, 5), round(cy, 5)))
    return out


def build_drafting_grid_geometry(
    spec: DraftingGridSpec,
    *,
    width_in: float = 12.0,
    height_in: float = 12.0,
    geometry_family: str = "square",
) -> tuple[list[Segment2D], list[tuple[Point, float, float]]]:
    """Return ``(lines, ellipses)`` in normalized [0, 1]^2 space for drawing any grid mode.

    Each ellipse is ``(center_norm, radius_x_norm, radius_y_norm)``.
    """
    w = max(0.1, float(width_in))
    h = max(0.1, float(height_in))
    lines: list[Segment2D] = []
    ellipses: list[tuple[Point, float, float]] = []

    if spec.mode == "rectangular":
        if geometry_family in BLOCK_GEOMETRY_ASPECT_RATIOS:
            lines.extend(
                polygon_grid_lines(geometry_family, spec.cols, half_step=spec.half_step)
            )
            return (lines, ellipses)
        mult = 2 if spec.half_step else 1
        cx = max(1, spec.cols) * mult
        ry = max(1, spec.rows) * mult
        for i in range(1, cx):
            x = i / cx
            lines.append(((x, 0.0), (x, 1.0)))
        for j in range(1, ry):
            y = j / ry
            lines.append(((0.0, y), (1.0, y)))
        return (lines, ellipses)

    if spec.mode == "inch":
        step = max(0.0625, float(spec.inch_step))
        n_x = int(math.floor((w - 1e-6) / step))
        n_y = int(math.floor((h - 1e-6) / step))
        for i in range(1, n_x + 1):
            x = (i * step) / w
            seg = _clip_to_family((x, 0.0), (x, 1.0), geometry_family)
            if seg is not None:
                lines.append(seg)
        for j in range(1, n_y + 1):
            y = (j * step) / h
            seg = _clip_to_family((0.0, y), (1.0, y), geometry_family)
            if seg is not None:
                lines.append(seg)
        return (lines, ellipses)

    if spec.mode == "octagonal":
        coords = _octagonal_positions(spec.octagonal_divisions)
        for t in coords:
            if 1e-4 < t < 1.0 - 1e-4:
                s1 = _clip_to_family((t, 0.0), (t, 1.0), geometry_family)
                s2 = _clip_to_family((0.0, t), (1.0, t), geometry_family)
                if s1 is not None:
                    lines.append(s1)
                if s2 is not None:
                    lines.append(s2)
        # True 45° diagonals through octagonal positions in physical inches
        for t in coords:
            for anchor in ((t, 0.5), (0.5, t)):
                for sign in (1.0, -1.0):
                    raw = _clip_line_to_unit_box(anchor, 1.0 / w, sign / h)
                    if raw is not None:
                        seg = _clip_to_family(raw[0], raw[1], geometry_family)
                        if seg is not None:
                            lines.append(seg)
        # Deduplicate overlapping diagonals
        seen: set[tuple[int, int, int, int]] = set()
        uniq: list[Segment2D] = []
        for a, b in lines:
            ka = (round(a[0] * 1000), round(a[1] * 1000))
            kb = (round(b[0] * 1000), round(b[1] * 1000))
            key = (*ka, *kb) if ka <= kb else (*kb, *ka)
            if key not in seen:
                seen.add(key)
                uniq.append((a, b))
        return (uniq, ellipses)

    if spec.mode == "polar":
        cx, cy = spec.polar_center
        max_r_in = max(w, h) * 0.5
        rings = max(1, int(spec.polar_rings))
        rays = max(4, int(spec.polar_rays))
        for k in range(1, rings + 1):
            r_in = (k / rings) * max_r_in
            ellipses.append(((cx, cy), r_in / w, r_in / h))
        diag_in = math.hypot(w, h)
        for i in range(rays):
            ang = (2.0 * math.pi * i) / rays
            end = (cx + (diag_in * math.cos(ang)) / w, cy + (diag_in * math.sin(ang)) / h)
            clipped = _clip_line_to_unit_box((cx, cy), end[0] - cx, end[1] - cy)
            if clipped is not None:
                # Emit only the ray starting at center toward end
                ray_dx = math.cos(ang) / w
                ray_dy = math.sin(ang) / h
                tx_hi = (
                    (1.0 - cx) / ray_dx
                    if ray_dx > 1e-12
                    else (-cx / ray_dx if ray_dx < -1e-12 else 1e9)
                )
                ty_hi = (
                    (1.0 - cy) / ray_dy
                    if ray_dy > 1e-12
                    else (-cy / ray_dy if ray_dy < -1e-12 else 1e9)
                )
                t_hi = min(tx_hi, ty_hi)
                end_pt = (_clamp01(cx + ray_dx * t_hi), _clamp01(cy + ray_dy * t_hi))
                seg = _clip_to_family((cx, cy), end_pt, geometry_family)
                if seg is not None:
                    lines.append(seg)
        return (lines, ellipses)

    # Isometric / 60° triangular grid in physical inches
    divs = max(2, int(spec.iso_divisions))
    step_in = h / divs
    n_h = divs
    for j in range(1, n_h):
        y = (j * step_in) / h
        seg = _clip_to_family((0.0, y), (1.0, y), geometry_family)
        if seg is not None:
            lines.append(seg)
    # 60° and 120° diagonal lines spaced by step_in perpendicularly
    slope = math.tan(math.radians(60.0))  # sqrt(3)
    dx_spacing_in = step_in / math.sin(math.radians(60.0))
    span_in = w + h
    n_diag = int(math.ceil(span_in / dx_spacing_in)) + 2
    for k in range(-n_diag, n_diag + 1):
        x0_in = k * dx_spacing_in
        for sign in (1.0, -1.0):
            dx_n = 1.0 / w
            dy_n = (sign * slope) / h
            raw = _clip_line_to_unit_box((x0_in / w, 0.0), dx_n, dy_n)
            if raw is not None:
                seg = _clip_to_family(raw[0], raw[1], geometry_family)
                if seg is not None:
                    lines.append(seg)
    return (lines, ellipses)


def build_drafting_grid_snap_points(
    spec: DraftingGridSpec,
    *,
    width_in: float = 12.0,
    height_in: float = 12.0,
    geometry_family: str = "square",
) -> list[Point]:
    """Return all exact normalized snap intersection points for the given grid mode."""
    w = max(0.1, float(width_in))
    h = max(0.1, float(height_in))
    pts: list[Point] = []

    if spec.mode == "rectangular":
        if geometry_family in BLOCK_GEOMETRY_ASPECT_RATIOS:
            return polygon_snap_points(geometry_family, spec.cols, half_step=spec.half_step)
        mult = 2 if spec.half_step else 1
        cx = max(1, spec.cols) * mult
        ry = max(1, spec.rows) * mult
        for i in range(cx + 1):
            for j in range(ry + 1):
                pts.append((i / cx, j / ry))
        return pts

    if spec.mode == "inch":
        step = max(0.0625, float(spec.inch_step))
        xs = [(i * step) / w for i in range(int(math.floor(w / step + 1e-6)) + 1)]
        ys = [(j * step) / h for j in range(int(math.floor(h / step + 1e-6)) + 1)]
        if xs[-1] < 0.9999:
            xs.append(1.0)
        if ys[-1] < 0.9999:
            ys.append(1.0)
        for x in xs:
            for y in ys:
                pts.append((x, y))
        return _dedupe_points(pts)

    if spec.mode == "octagonal":
        coords = _octagonal_positions(spec.octagonal_divisions)
        for x in coords:
            for y in coords:
                pts.append((x, y))
        lines, _ = build_drafting_grid_geometry(
            spec, width_in=w, height_in=h, geometry_family=geometry_family
        )
        pts.extend(compute_segment_intersections(lines))
        return _dedupe_points(pts)

    if spec.mode == "polar":
        cx, cy = spec.polar_center
        pts.append((cx, cy))
        max_r_in = max(w, h) * 0.5
        rings = max(1, int(spec.polar_rings))
        rays = max(4, int(spec.polar_rays))
        for k in range(1, rings + 1):
            r_in = (k / rings) * max_r_in
            for i in range(rays):
                ang = (2.0 * math.pi * i) / rays
                px = cx + (r_in * math.cos(ang)) / w
                py = cy + (r_in * math.sin(ang)) / h
                if -1e-5 <= px <= 1.0 + 1e-5 and -1e-5 <= py <= 1.0 + 1e-5:
                    pts.append((px, py))
        return _dedupe_points(pts)

    # Isometric: compute intersections of the 60° lattice lines directly
    lines, _ = build_drafting_grid_geometry(
        spec, width_in=w, height_in=h, geometry_family=geometry_family
    )
    pts.extend(compute_segment_intersections(lines))
    return _dedupe_points(pts)


def _dist_point_to_seg(pt: Point, a: Point, b: Point) -> tuple[float, Point]:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return (math.hypot(pt[0] - a[0], pt[1] - a[1]), a)
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / l2))
    proj = (a[0] + t * dx, a[1] + t * dy)
    return (math.hypot(pt[0] - proj[0], pt[1] - proj[1]), proj)


def _line_line_intersection(
    a1: Point, a2: Point, b1: Point, b2: Point, *, seg_only: bool = True
) -> Point | None:
    dax, day = a2[0] - a1[0], a2[1] - a1[1]
    dbx, dby = b2[0] - b1[0], b2[1] - b1[1]
    denom = dax * dby - day * dbx
    if abs(denom) <= 1e-10:
        return None
    t = ((b1[0] - a1[0]) * dby - (b1[1] - a1[1]) * dbx) / denom
    u = ((b1[0] - a1[0]) * day - (b1[1] - a1[1]) * dax) / denom
    if seg_only and (t < -1e-6 or t > 1.0 + 1e-6 or u < -1e-6 or u > 1.0 + 1e-6):
        return None
    ix = a1[0] + t * dax
    iy = a1[1] + t * day
    if -1e-5 <= ix <= 1.0 + 1e-5 and -1e-5 <= iy <= 1.0 + 1e-5:
        return (_clamp01(ix), _clamp01(iy))
    return None


def _line_circle_intersections(
    a1: Point, a2: Point, center: Point, radius_pt: Point, *, width_in: float, height_in: float
) -> list[Point]:
    w = max(0.1, width_in)
    h = max(0.1, height_in)
    cx, cy = center[0] * w, center[1] * h
    r = math.hypot((radius_pt[0] - center[0]) * w, (radius_pt[1] - center[1]) * h)
    if r <= 1e-6:
        return []
    x1, y1 = a1[0] * w - cx, a1[1] * h - cy
    dx, dy = (a2[0] - a1[0]) * w, (a2[1] - a1[1]) * h
    qa = dx * dx + dy * dy
    if qa <= 1e-10:
        return []
    qb = 2.0 * (x1 * dx + y1 * dy)
    qc = x1 * x1 + y1 * y1 - r * r
    disc = qb * qb - 4.0 * qa * qc
    if disc < 0.0:
        return []
    sqrt_d = math.sqrt(disc)
    hits: list[Point] = []
    for t in ((-qb - sqrt_d) / (2.0 * qa), (-qb + sqrt_d) / (2.0 * qa)):
        px = (x1 + t * dx + cx) / w
        py = (y1 + t * dy + cy) / h
        if -1e-5 <= px <= 1.0 + 1e-5 and -1e-5 <= py <= 1.0 + 1e-5:
            hits.append((_clamp01(px), _clamp01(py)))
    return hits


def compute_segment_intersections(
    segments: Sequence[Segment2D],
    constructions: Sequence[ConstructionItem] = (),
    guides: Sequence[RulerGuide] = (),
    *,
    width_in: float = 12.0,
    height_in: float = 12.0,
) -> list[Point]:
    """Compute bounding-box-filtered pairwise intersections across seams, guides & circles."""
    all_lines: list[Segment2D] = list(segments)
    for g in guides:
        if g.orientation == "h":
            all_lines.append(((0.0, g.pos_norm), (1.0, g.pos_norm)))
        else:
            all_lines.append(((g.pos_norm, 0.0), (g.pos_norm, 1.0)))
    circles: list[ConstructionItem] = []
    for c in constructions:
        if c.kind == "line":
            clipped = _clip_line_to_unit_box(c.p1, c.p2[0] - c.p1[0], c.p2[1] - c.p1[1])
            if clipped is not None:
                all_lines.append(clipped)
        else:
            circles.append(c)

    bboxes = [
        (
            min(a[0], b[0]) - 1e-6,
            min(a[1], b[1]) - 1e-6,
            max(a[0], b[0]) + 1e-6,
            max(a[1], b[1]) + 1e-6,
        )
        for a, b in all_lines
    ]
    raw_hits: list[Point] = []
    n = len(all_lines)
    for i in range(n):
        bi = bboxes[i]
        a1, a2 = all_lines[i]
        for j in range(i + 1, n):
            bj = bboxes[j]
            if bi[2] < bj[0] or bj[2] < bi[0] or bi[3] < bj[1] or bj[3] < bi[1]:
                continue
            hit = _line_line_intersection(a1, a2, all_lines[j][0], all_lines[j][1], seg_only=True)
            if hit is not None:
                raw_hits.append(hit)
        for circ in circles:
            raw_hits.extend(
                _line_circle_intersections(
                    a1, a2, circ.p1, circ.p2, width_in=width_in, height_in=height_in
                )
            )
    return _dedupe_points(raw_hits)


def _snap_angle_to_step(
    start: Point, end: Point, *, width_in: float, height_in: float, step_deg: float
) -> Point:
    w = max(0.1, width_in)
    h = max(0.1, height_in)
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
    t_max = 1.0
    if abs(ux) > 1e-9:
        bound_x = (1.0 - start[0]) / ux if ux > 0 else -start[0] / ux
        t_max = min(t_max, max(0.0, bound_x))
    if abs(uy) > 1e-9:
        bound_y = (1.0 - start[1]) / uy if uy > 0 else -start[1] / uy
        t_max = min(t_max, max(0.0, bound_y))
    return (round(_clamp01(start[0] + ux * t_max), 5), round(_clamp01(start[1] + uy * t_max), 5))


def snap_drafting_point(
    pt: Point,
    *,
    settings: SnapSettings,
    grid_spec: DraftingGridSpec,
    width_in: float = 12.0,
    height_in: float = 12.0,
    geometry_family: str = "square",
    vertices: Sequence[Point] = (),
    segments: Sequence[Segment2D] = (),
    guides: Sequence[RulerGuide] = (),
    constructions: Sequence[ConstructionItem] = (),
    anchor_pt: Point | None = None,
    force_angle_lock_deg: float = 0.0,
    suspend: bool = False,
    tolerance: float = 0.032,
) -> SnapResult:
    """Resolve layered snap priority + optional smart alignment guides & angle lock."""
    x, y = _clamp01(pt[0]), _clamp01(pt[1])
    if suspend or not settings.enabled:
        return SnapResult(point=(round(x, 5), round(y, 5)), kind="none")

    angle_step = force_angle_lock_deg if force_angle_lock_deg > 0 else settings.angle_lock_deg
    if anchor_pt is not None and angle_step > 0.0:
        ax_pt = _snap_angle_to_step(
            anchor_pt, (x, y), width_in=width_in, height_in=height_in, step_deg=angle_step
        )
        return SnapResult(
            point=ax_pt,
            kind="angle",
            alignment_lines=((anchor_pt, ax_pt, "parallel"),),
        )

    # Helper to attach lightweight horizontal/vertical smart alignment guides
    def _smart_guides_for(p: Point) -> tuple[AlignmentGuideLine, ...]:
        if not settings.smart_guides:
            return ()
        lines: list[AlignmentGuideLine] = []
        ref_pts = list(vertices)
        if anchor_pt is not None:
            ref_pts.append(anchor_pt)
        for rx, ry in ref_pts:
            if abs(rx - p[0]) < 1e-3 and abs(ry - p[1]) > 0.02:
                lines.append(((rx, 0.0), (rx, 1.0), "v"))
                break
        for rx, ry in ref_pts:
            if abs(ry - p[1]) < 1e-3 and abs(rx - p[0]) > 0.02:
                lines.append(((0.0, ry), (1.0, ry), "h"))
                break
        return tuple(lines)

    # 1. Existing vertices
    if settings.snap_vertices and vertices:
        best_v: Point | None = None
        best_d = tolerance
        for v in vertices:
            d = math.hypot(x - v[0], y - v[1])
            if d < best_d:
                best_d = d
                best_v = v
        if best_v is not None:
            return SnapResult(
                point=(round(best_v[0], 5), round(best_v[1], 5)),
                kind="vertex",
                alignment_lines=_smart_guides_for(best_v),
            )

    # 2. Intersections (seam x seam, guide x seam, construction line/circle x seam)
    if settings.snap_intersections and (segments or guides or constructions):
        hits = compute_segment_intersections(
            segments, constructions, guides, width_in=width_in, height_in=height_in
        )
        best_i: Point | None = None
        best_d = tolerance
        for h_pt in hits:
            d = math.hypot(x - h_pt[0], y - h_pt[1])
            if d < best_d:
                best_d = d
                best_i = h_pt
        if best_i is not None:
            return SnapResult(
                point=(round(best_i[0], 5), round(best_i[1], 5)),
                kind="intersection",
                alignment_lines=_smart_guides_for(best_i),
            )

    # 3. Edge midpoints
    if settings.snap_midpoints and segments:
        best_m: Point | None = None
        best_d = tolerance * 0.9
        for a, b in segments:
            mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
            d = math.hypot(x - mid[0], y - mid[1])
            if d < best_d:
                best_d = d
                best_m = mid
        if best_m is not None:
            return SnapResult(
                point=(round(best_m[0], 5), round(best_m[1], 5)),
                kind="midpoint",
                alignment_lines=_smart_guides_for(best_m),
            )

    # 4. Edge 1/3, 2/3, 1/4, 3/4 divisions
    if settings.snap_edge_thirds and segments:
        best_t: Point | None = None
        best_d = tolerance * 0.85
        for a, b in segments:
            for frac in (0.25, 1.0 / 3.0, 2.0 / 3.0, 0.75):
                dp = (a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac)
                d = math.hypot(x - dp[0], y - dp[1])
                if d < best_d:
                    best_d = d
                    best_t = dp
        if best_t is not None:
            return SnapResult(
                point=(round(best_t[0], 5), round(best_t[1], 5)),
                kind="third",
                alignment_lines=_smart_guides_for(best_t),
            )

    # 5. Ruler guides & construction lines/circles
    if settings.snap_guides and (guides or constructions):
        best_g: Point | None = None
        best_d = tolerance * 0.85
        for g in guides:
            if g.orientation == "h":
                d = abs(y - g.pos_norm)
                if d < best_d:
                    best_d = d
                    best_g = (x, g.pos_norm)
            else:
                d = abs(x - g.pos_norm)
                if d < best_d:
                    best_d = d
                    best_g = (g.pos_norm, y)
        for c in constructions:
            if c.kind == "line":
                clipped = _clip_line_to_unit_box(c.p1, c.p2[0] - c.p1[0], c.p2[1] - c.p1[1])
                if clipped is not None:
                    d, proj = _dist_point_to_seg((x, y), clipped[0], clipped[1])
                    if d < best_d:
                        best_d = d
                        best_g = proj
            else:
                cx_in, cy_in = c.p1[0] * width_in, c.p1[1] * height_in
                r_in = math.hypot((c.p2[0] - c.p1[0]) * width_in, (c.p2[1] - c.p1[1]) * height_in)
                dx_in, dy_in = x * width_in - cx_in, y * height_in - cy_in
                dist_in = math.hypot(dx_in, dy_in)
                if dist_in > 1e-6 and r_in > 1e-6:
                    px = (cx_in + dx_in * (r_in / dist_in)) / width_in
                    py = (cy_in + dy_in * (r_in / dist_in)) / height_in
                    d = math.hypot(x - px, y - py)
                    if d < best_d:
                        best_d = d
                        best_g = (_clamp01(px), _clamp01(py))
        if best_g is not None:
            return SnapResult(
                point=(round(best_g[0], 5), round(best_g[1], 5)),
                kind="guide",
                alignment_lines=_smart_guides_for(best_g),
            )

    # 6. Snap onto existing seam edge (T-junction)
    if settings.snap_on_edge and segments:
        best_e: Point | None = None
        best_d = tolerance * 0.72
        for a, b in segments:
            d, proj = _dist_point_to_seg((x, y), a, b)
            if d < best_d:
                best_d = d
                best_e = proj
        if best_e is not None:
            return SnapResult(
                point=(round(best_e[0], 5), round(best_e[1], 5)),
                kind="edge",
                alignment_lines=_smart_guides_for(best_e),
            )

    # 7. Drafting grid intersections
    if settings.snap_grid:
        g_pts = build_drafting_grid_snap_points(
            grid_spec,
            width_in=width_in,
            height_in=height_in,
            geometry_family=geometry_family,
        )
        best_gp: Point | None = None
        best_d = tolerance * 1.15
        for gp in g_pts:
            d = math.hypot(x - gp[0], y - gp[1])
            if d < best_d:
                best_d = d
                best_gp = gp
        if best_gp is not None:
            return SnapResult(
                point=(round(best_gp[0], 5), round(best_gp[1], 5)),
                kind="grid",
                alignment_lines=_smart_guides_for(best_gp),
            )

    # 8. Smart alignment guides to vertices (horizontal / vertical / perpendicular)
    if settings.smart_guides and vertices:
        align_lines: list[AlignmentGuideLine] = []
        sx, sy = x, y
        aligned = False
        for rx, _ry in vertices:
            if abs(x - rx) <= tolerance * 0.55:
                sx = rx
                align_lines.append(((rx, 0.0), (rx, 1.0), "v"))
                aligned = True
                break
        for _rx, ry in vertices:
            if abs(y - ry) <= tolerance * 0.55:
                sy = ry
                align_lines.append(((0.0, ry), (1.0, ry), "h"))
                aligned = True
                break
        if aligned:
            return SnapResult(
                point=(round(_clamp01(sx), 5), round(_clamp01(sy), 5)),
                kind="guide",
                alignment_lines=tuple(align_lines),
            )

    # 9. Canvas outer border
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
    return SnapResult(
        point=(round(x, 5), round(y, 5)),
        kind="border" if hit_border else "none",
    )


def parallel_offset_segment(
    a: Point,
    b: Point,
    offset_in: float,
    *,
    width_in: float = 12.0,
    height_in: float = 12.0,
    side: float = 1.0,
) -> Segment2D | None:
    """Return a unit-box-clipped segment parallel to ``(a, b)`` offset by ``offset_in`` inches."""
    w = max(0.1, float(width_in))
    h = max(0.1, float(height_in))
    dx_in = (b[0] - a[0]) * w
    dy_in = (b[1] - a[1]) * h
    length_in = math.hypot(dx_in, dy_in)
    if length_in <= 1e-6 or abs(offset_in) <= 1e-6:
        return None
    sgn = 1.0 if side >= 0 else -1.0
    nx_in = (-dy_in / length_in) * offset_in * sgn
    ny_in = (dx_in / length_in) * offset_in * sgn
    p0 = (a[0] + nx_in / w, a[1] + ny_in / h)
    return _clip_line_to_unit_box(p0, b[0] - a[0], b[1] - a[1])


def subdivide_segment_points(a: Point, b: Point, divisions: int) -> list[Point]:
    """Return interior division points splitting segment ``(a, b)`` into ``divisions`` parts."""
    n = max(2, int(divisions))
    return [
        (round(a[0] + (b[0] - a[0]) * (i / n), 5), round(a[1] + (b[1] - a[1]) * (i / n), 5))
        for i in range(1, n)
    ]


def radiate_fan_segments(
    origin: Point,
    edge_a: Point,
    edge_b: Point,
    count: int,
) -> list[Segment2D]:
    """Return ``count - 1`` interior radial segments fanning from ``origin`` across an edge."""
    return [(origin, pt) for pt in subdivide_segment_points(edge_a, edge_b, count)]


def apply_numeric_length_angle(
    start: Point,
    current_end: Point,
    *,
    length_in: float | None = None,
    angle_deg: float | None = None,
    width_in: float = 12.0,
    height_in: float = 12.0,
) -> Point:
    """Compute exact normalized endpoint from optional numeric length (in) and/or angle (deg)."""
    w = max(0.1, float(width_in))
    h = max(0.1, float(height_in))
    dx_in = (current_end[0] - start[0]) * w
    dy_in = (current_end[1] - start[1]) * h
    cur_len = max(1e-4, math.hypot(dx_in, dy_in))
    cur_ang = math.degrees(math.atan2(dy_in, dx_in))
    eff_len = max(0.05, float(length_in)) if length_in is not None else cur_len
    eff_ang = float(angle_deg) if angle_deg is not None else cur_ang
    rad = math.radians(eff_ang)
    ex = start[0] + (eff_len * math.cos(rad)) / w
    ey = start[1] + (eff_len * math.sin(rad)) / h
    return (round(_clamp01(ex), 5), round(_clamp01(ey), 5))


def edge_detect_image_to_rgba(
    image_path: str,
    *,
    strength: float = 1.0,
    max_dim: int = 800,
    line_rgb: tuple[int, int, int] = (14, 165, 233),
) -> tuple[int, int, bytes] | None:
    """Compute a crisp Sobel edge-detection RGBA overlay purely with NumPy & Pillow."""
    try:
        with Image.open(image_path) as raw:
            gray = ImageOps.exif_transpose(raw).convert("L")
            if max(gray.size) > max_dim:
                gray.thumbnail((max_dim, max_dim), Image.Resampling.BILINEAR)
            arr = np.asarray(gray, dtype=np.float32)
    except Exception:
        return None
    if arr.shape[0] < 3 or arr.shape[1] < 3:
        return None

    # Vectorized 3x3 Sobel gradients
    p = np.pad(arr, 1, mode="edge")
    gx = (
        -p[:-2, :-2] + p[:-2, 2:]
        - 2.0 * p[1:-1, :-2] + 2.0 * p[1:-1, 2:]
        - p[2:, :-2] + p[2:, 2:]
    )
    gy = (
        -p[:-2, :-2] - 2.0 * p[:-2, 1:-1] - p[:-2, 2:]
        + p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]
    )
    mag = np.hypot(gx, gy)
    peak = float(np.percentile(mag, 98.5))
    if peak <= 1e-4:
        peak = float(np.max(mag))
    if peak <= 1e-4:
        return None
    norm = np.clip((mag / peak) * max(0.25, float(strength)), 0.0, 1.0)
    alpha = np.where(norm > 0.22, (norm * 255.0), 0.0).astype(np.uint8)
    h, w = alpha.shape
    rgba = np.empty((h, w, 4), dtype=np.uint8)
    rgba[..., 0] = line_rgb[0]
    rgba[..., 1] = line_rgb[1]
    rgba[..., 2] = line_rgb[2]
    rgba[..., 3] = alpha
    return (w, h, rgba.tobytes())
