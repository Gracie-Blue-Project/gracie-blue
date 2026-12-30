"""Precision CAD-lite editing & sewability helpers for BlockDesignerState."""

from __future__ import annotations

import math
from dataclasses import dataclass

from gracie_blue.geometry.block_builder.primitives import (
    EPS,
    Segment,
    SubUnitKind,
    _boundary_segments,
    _clamp01,
    _clip_segment_to_boundary,
    _dist,
    _point_key,
    _point_to_segment_distance,
    apply_symmetry_to_segment,
    polygon_signed_area,
    subunit_segments,
)
from gracie_blue.geometry.block_builder.state import BlockDesignerState, _seg_key
from gracie_blue.geometry.drafting_grid import (
    _clip_line_to_unit_box,
    parallel_offset_segment,
    subdivide_segment_points,
)
from gracie_blue.models import Point


@dataclass(frozen=True)
class BlockPatchWarning:
    """Warning for a patch that is too small or too acute at the block's finished size."""

    patch_index: int
    min_dim_in: float
    min_angle_deg: float
    reason: str


def collect_block_vertices(state: BlockDesignerState) -> list[Point]:
    """Return unique normalized vertices across all segments & boundary corners."""
    seen: set[tuple[int, int]] = set()
    pts: list[Point] = []
    for a, b in list(state.segments) + list(_boundary_segments(state.geometry_family)):
        for p in (a, b):
            k = _point_key(p, tol=1e-4)
            if k not in seen:
                seen.add(k)
                pts.append(p)
    return pts


def find_block_vertex_near(
    state: BlockDesignerState,
    pt: Point,
    *,
    tolerance: float = 0.035,
) -> Point | None:
    """Return the closest interior/boundary segment endpoint within tolerance."""
    best_p: Point | None = None
    best_d = tolerance
    for a, b in state.segments:
        for p in (a, b):
            d = _dist(pt, p)
            if d < best_d:
                best_d = d
                best_p = p
    return best_p


def find_block_seam_near(
    state: BlockDesignerState,
    pt: Point,
    *,
    tolerance: float = 0.035,
    include_boundary: bool = True,
) -> Segment | None:
    """Return the closest seam (or boundary edge) segment to ``pt`` within tolerance."""
    candidates: list[Segment] = list(state.segments)
    if include_boundary:
        candidates.extend(_boundary_segments(state.geometry_family))
    best_seg: Segment | None = None
    best_d = tolerance
    for seg in candidates:
        d = _point_to_segment_distance(pt, seg[0], seg[1])
        if d < best_d:
            best_d = d
            best_seg = seg
    return best_seg


def move_block_vertex(
    state: BlockDesignerState,
    old_pt: Point,
    new_pt: Point,
    *,
    record_undo: bool = True,
) -> Point | None:
    """Move all segment endpoints matching ``old_pt`` to ``new_pt`` and rebuild patches."""
    nx = _clamp01(new_pt[0])
    ny = _clamp01(new_pt[1])
    target = (round(nx, 5), round(ny, 5))
    if _dist(old_pt, target) <= 1e-6:
        return None

    old_key = _point_key(old_pt, tol=1e-3)
    new_segs: list[Segment] = []
    new_groups: dict[tuple[tuple[int, int], tuple[int, int]], int] = {}
    moved = False
    for a, b in state.segments:
        ma = target if _point_key(a, tol=1e-3) == old_key else a
        mb = target if _point_key(b, tol=1e-3) == old_key else b
        if ma != a or mb != b:
            moved = True
        if _dist(ma, mb) <= EPS:
            continue
        old_gid = state._segment_groups.get(_seg_key(a, b))
        new_segs.append((ma, mb))
        if old_gid is not None:
            new_groups[_seg_key(ma, mb)] = old_gid

    if not moved:
        return None
    if record_undo:
        state._push_undo()
    state.segments = new_segs
    state._segment_groups = new_groups
    state._rebuild_patches_preserving_slots()
    return target


def auto_extend_block_segment(
    state: BlockDesignerState,
    p1: Point,
    p2: Point,
) -> Segment | None:
    """Extend a short seam drag to the block outer boundary cleanly."""
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    if math.hypot(dx, dy) <= 1e-5:
        return None
    raw = _clip_line_to_unit_box(p1, dx, dy)
    if raw is None:
        return None
    return _clip_segment_to_boundary(raw[0], raw[1], state.geometry_family)


def offset_block_seam(
    state: BlockDesignerState,
    seg_a: Point,
    seg_b: Point,
    offset_in: float,
    *,
    block_width_in: float = 12.0,
    block_height_in: float = 12.0,
    side: float = 1.0,
) -> bool:
    """Create a parallel seam offset by ``offset_in`` physical inches (honoring symmetry)."""
    raw = parallel_offset_segment(
        seg_a,
        seg_b,
        offset_in,
        width_in=block_width_in,
        height_in=block_height_in,
        side=side,
    )
    if raw is None:
        return False
    clipped = _clip_segment_to_boundary(raw[0], raw[1], state.geometry_family)
    if clipped is None:
        return False
    return state.add_seam(clipped[0], clipped[1])


def subdivide_block_seam(
    state: BlockDesignerState,
    seg_a: Point,
    seg_b: Point,
    count: int,
    *,
    pivot: Point | None = None,
    length_frac: float = 1.0,
) -> int:
    """Add ``count - 1`` interior radial or perpendicular division seams along a segment."""
    pts = subdivide_segment_points(seg_a, seg_b, count)
    if not pts:
        return 0
    dx, dy = seg_b[0] - seg_a[0], seg_b[1] - seg_a[1]
    elen = math.hypot(dx, dy)
    if elen <= 1e-6:
        return 0
    nx, ny = -dy / elen, dx / elen
    added = 0
    batch: list[Segment] = []
    for p in pts:
        if pivot is not None:
            seg = _clip_segment_to_boundary(pivot, p, state.geometry_family)
        else:
            raw = _clip_line_to_unit_box(p, nx * length_frac, ny * length_frac)
            seg = (
                _clip_segment_to_boundary(raw[0], raw[1], state.geometry_family)
                if raw is not None
                else None
            )
        if seg is not None:
            batch.extend(
                apply_symmetry_to_segment(
                    seg[0], seg[1], state.symmetry, geometry_family=state.geometry_family
                )
            )
    if batch and state._add_segments_internal(batch):
        added = len(pts)
    return added


def stamp_subunit_span(
    state: BlockDesignerState,
    col0: int,
    row0: int,
    col1: int,
    row1: int,
    kind: SubUnitKind,
    *,
    rotation_deg: int = 0,
) -> bool:
    """Stamp a quilting sub-unit across a rectangular ``[col0..col1] x [row0..row1]`` span."""
    c0, c1 = max(0, min(col0, col1)), min(state.grid_cols - 1, max(col0, col1))
    r0, r1 = max(0, min(row0, row1)), min(state.grid_rows - 1, max(row0, row1))
    if c0 > c1 or r0 > r1:
        return False
    base_segs = subunit_segments(
        c0,
        r0,
        state.grid_cols,
        state.grid_rows,
        kind,
        rotation_deg=rotation_deg,
        col_end=c1,
        row_end=r1,
    )
    all_segs: list[Segment] = []
    seen: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    for a, b in base_segs:
        for sa, sb in apply_symmetry_to_segment(
            a, b, state.symmetry, geometry_family=state.geometry_family
        ):
            k = _seg_key(sa, sb)
            if k not in seen:
                seen.add(k)
                all_segs.append((sa, sb))
    if not all_segs:
        return False
    is_curved = kind in (
        SubUnitKind.DRUNKARDS_PATH,
        SubUnitKind.ORANGE_PEEL,
        SubUnitKind.ARCH,
        SubUnitKind.CIRCLE,
    )
    return state._add_segments_internal(all_segs, group_as_stroke=is_curved)


def block_sewability_warnings(
    state: BlockDesignerState,
    *,
    width_in: float = 12.0,
    height_in: float = 12.0,
    min_piece_in: float = 0.50,
    min_angle_deg: float = 18.0,
) -> list[BlockPatchWarning]:
    """Inspect patches at physical finished dimensions and report tiny/acute warnings."""
    w = max(0.5, float(width_in))
    h = max(0.5, float(height_in))
    warnings: list[BlockPatchWarning] = []
    for patch in state.patches:
        pts = [(x * w, y * h) for x, y in patch.points]
        if len(pts) < 3:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        min_dim = min(max(xs) - min(xs), max(ys) - min(ys))
        area = abs(polygon_signed_area(pts))
        min_ang = 180.0
        n = len(pts)
        for i in range(n):
            a = pts[(i - 1) % n]
            b = pts[i]
            c = pts[(i + 1) % n]
            v1 = (a[0] - b[0], a[1] - b[1])
            v2 = (c[0] - b[0], c[1] - b[1])
            l1, l2 = math.hypot(*v1), math.hypot(*v2)
            if l1 <= 1e-6 or l2 <= 1e-6:
                continue
            cos_t = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)))
            ang = math.degrees(math.acos(cos_t))
            if ang < min_ang:
                min_ang = ang
        reasons: list[str] = []
        if min_dim < min_piece_in or area < (min_piece_in * min_piece_in * 0.45):
            reasons.append(f'narrow ({min_dim:.2f}")')
        if min_ang < min_angle_deg:
            reasons.append(f"sharp ({min_ang:.0f}°)")
        if reasons:
            warnings.append(
                BlockPatchWarning(
                    patch_index=patch.patch_index,
                    min_dim_in=min_dim,
                    min_angle_deg=min_ang,
                    reason=", ".join(reasons),
                )
            )
    return warnings
