"""Precision CAD-lite FPP operations: seam slide, edge slide, offset, bisect, fan & sequencer."""

from __future__ import annotations

import copy
import math

from gracie_blue.geometry.block_builder.primitives import point_in_polygon, polygon_signed_area
from gracie_blue.geometry.drafting_grid import parallel_offset_segment, radiate_fan_segments
from gracie_blue.geometry.fpp.designer_state import (
    FPPDesignerPiece,
    FPPDesignerState,
    next_section_label,
)
from gracie_blue.geometry.fpp.drafting import (
    _dist_point_to_segment,
    extend_split_segment_to_bounds,
    validate_moved_vertex_pieces,
)
from gracie_blue.geometry.fpp.polygon_ops import (
    split_polygon_by_line,
    validate_fpp_section_sewing_order,
)
from gracie_blue.models import Point


def _point_to_line_signed(pt: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy)
    if ln <= 1e-10:
        return 0.0
    return ((pt[0] - a[0]) * (-dy) + (pt[1] - a[1]) * dx) / ln


def find_collinear_seam_vertices(
    state: FPPDesignerState,
    seam_a: Point,
    seam_b: Point,
    *,
    tol: float = 1e-3,
) -> list[Point]:
    """Return unique vertices lying on the straight line defined by ``(seam_a, seam_b)``."""
    seen: set[tuple[int, int]] = set()
    pts: list[Point] = []
    for p in state.pieces:
        for v in p.points:
            if abs(_point_to_line_signed(v, seam_a, seam_b)) <= tol:
                k = (round(v[0] * 1000), round(v[1] * 1000))
                if k not in seen:
                    seen.add(k)
                    pts.append(v)
    return pts


def move_shared_seam_parallel(
    state: FPPDesignerState,
    seam_a: Point,
    seam_b: Point,
    target_pt: Point,
    *,
    record_undo: bool = True,
) -> bool:
    """Translate an entire straight collinear seam parallel to itself without bending/Y-seams."""
    dx, dy = seam_b[0] - seam_a[0], seam_b[1] - seam_a[1]
    ln = math.hypot(dx, dy)
    if ln <= 1e-6:
        return False
    nx, ny = -dy / ln, dx / ln
    shift = (target_pt[0] - seam_a[0]) * nx + (target_pt[1] - seam_a[1]) * ny
    if abs(shift) <= 1e-5:
        return False

    verts = find_collinear_seam_vertices(state, seam_a, seam_b)
    if not verts:
        return False

    # Build a candidate updated piece list translating every vertex on the seam line
    cand_pieces = copy.deepcopy(state.pieces)
    v_keys = {(round(v[0] * 1000), round(v[1] * 1000)) for v in verts}
    touched_sections: set[str] = set()
    for p in cand_pieces:
        if state.is_section_locked(p.section_label):
            for v in p.points:
                if (round(v[0] * 1000), round(v[1] * 1000)) in v_keys:
                    return False
            continue
        new_pts: list[Point] = []
        changed = False
        for v in p.points:
            k = (round(v[0] * 1000), round(v[1] * 1000))
            if k in v_keys:
                # Keep vertices pinned on outer [0, 1] borders along the border edge
                vx, vy = v
                if abs(vx) <= 1e-4 or abs(vx - 1.0) <= 1e-4:
                    # Slide vertically along left/right border
                    if abs(ny) <= 1e-4:
                        return False
                    vy_new = vy + shift / ny
                    if not (0.01 <= vy_new <= 0.99):
                        return False
                    new_pts.append((round(vx, 5), round(vy_new, 5)))
                elif abs(vy) <= 1e-4 or abs(vy - 1.0) <= 1e-4:
                    # Slide horizontally along top/bottom border
                    if abs(nx) <= 1e-4:
                        return False
                    vx_new = vx + shift / nx
                    if not (0.01 <= vx_new <= 0.99):
                        return False
                    new_pts.append((round(vx_new, 5), round(vy, 5)))
                else:
                    px_new = vx + nx * shift
                    py_new = vy + ny * shift
                    if not (0.005 <= px_new <= 0.995 and 0.005 <= py_new <= 0.995):
                        return False
                    new_pts.append((round(px_new, 5), round(py_new, 5)))
                changed = True
            else:
                new_pts.append(v)
        if changed:
            area = abs(polygon_signed_area(new_pts))
            if area <= 1e-4:
                return False
            # Verify convexity
            n = len(new_pts)
            signs = set()
            for i in range(n):
                p0, p1, p2 = new_pts[i], new_pts[(i + 1) % n], new_pts[(i + 2) % n]
                cross = (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])
                if abs(cross) > 1e-6:
                    signs.add(1 if cross > 0 else -1)
            if len(signs) > 1:
                return False
            p.points = new_pts
            touched_sections.add(p.section_label)

    if not touched_sections:
        return False
    for sec_lbl in touched_sections:
        sec_pcs = [p for p in cand_pieces if p.section_label == sec_lbl]
        if len(sec_pcs) >= 2:
            val = validate_fpp_section_sewing_order(
                [(p.piece_id, p.points) for p in sec_pcs], section_label=sec_lbl
            )
            if not val.is_valid:
                return False

    if record_undo:
        state._push_undo()
    state.pieces = cand_pieces
    return True


def slide_vertex_along_host_edge(
    state: FPPDesignerState,
    old_pt: Point,
    target_pt: Point,
    *,
    record_undo: bool = True,
) -> Point | None:
    """Slide a T-junction vertex strictly along its host straight seam without bending it."""
    # Find an incident straight edge with at least 2 collinear neighbors (host line)
    best_line: tuple[Point, Point] | None = None
    best_d = 0.03
    for p in state.pieces:
        n = len(p.points)
        for i in range(n):
            a, b = p.points[i], p.points[(i + 1) % n]
            if (
                math.hypot(a[0] - old_pt[0], a[1] - old_pt[1]) <= 1e-3
                or math.hypot(b[0] - old_pt[0], b[1] - old_pt[1]) <= 1e-3
            ):
                continue
            d, _ = _dist_point_to_segment(old_pt, a, b)
            if d < best_d:
                best_d = d
                best_line = (a, b)
    if best_line is None:
        return state.move_shared_vertex(old_pt, target_pt, record_undo=record_undo)

    a, b = best_line
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-10:
        return None
    t = max(0.02, min(0.98, ((target_pt[0] - a[0]) * dx + (target_pt[1] - a[1]) * dy) / l2))
    proj = (round(a[0] + t * dx, 5), round(a[1] + t * dy, 5))
    updated = validate_moved_vertex_pieces(state.pieces, old_pt, proj)
    if updated is None:
        return None
    if record_undo:
        state._push_undo()
    for p in state.pieces:
        if p.piece_id in updated:
            p.points = updated[p.piece_id]
    return proj


def offset_fpp_seam(
    state: FPPDesignerState,
    seam_a: Point,
    seam_b: Point,
    offset_in: float,
    *,
    side: float = 1.0,
    auto_extend: bool = True,
) -> int:
    """Create a parallel FPP split seam offset by ``offset_in`` physical inches."""
    raw = parallel_offset_segment(
        seam_a,
        seam_b,
        offset_in,
        width_in=state.width_in,
        height_in=state.height_in,
        side=side,
    )
    if raw is None:
        return 0
    if auto_extend:
        unlocked = [
            p.points
            for p in state.pieces
            if state.is_section_visible(p.section_label)
            and not state.is_section_locked(p.section_label)
        ]
        p1, p2 = extend_split_segment_to_bounds(raw[0], raw[1], polygons=unlocked)
    else:
        p1, p2 = raw
    return state.add_split_line(p1, p2)


def partition_section_by_seam(
    state: FPPDesignerState,
    seam_a: Point,
    seam_b: Point,
    *,
    new_section_label: str | None = None,
) -> str | None:
    """Bisect a section along a shared wall-to-wall seam into two sections (e.g. A -> A + B)."""
    match = state.find_shared_seam_at_point(
        ((seam_a[0] + seam_b[0]) * 0.5, (seam_a[1] + seam_b[1]) * 0.5),
        tolerance=0.03,
    )
    if match is None:
        return None
    id_a, id_b, (sa, sb) = match
    by_id = {p.piece_id: p for p in state.pieces}
    pa, pb = by_id.get(id_a), by_id.get(id_b)
    if pa is None or pb is None or pa.section_label != pb.section_label:
        return None

    target_sec = pa.section_label
    sec_pieces = state.pieces_in_section(target_sec)
    if len(sec_pieces) < 2:
        return None

    pos_side: list[FPPDesignerPiece] = []
    neg_side: list[FPPDesignerPiece] = []
    for p in sec_pieces:
        cx = sum(pt[0] for pt in p.points) / len(p.points)
        cy = sum(pt[1] for pt in p.points) / len(p.points)
        s = _point_to_line_signed((cx, cy), sa, sb)
        if s >= 0:
            pos_side.append(p)
        else:
            neg_side.append(p)
    if not pos_side or not neg_side:
        return None

    next_label = new_section_label or next_section_label(state.section_labels())
    state._push_undo()
    move_list = neg_side if len(neg_side) <= len(pos_side) else pos_side
    for p in move_list:
        p.section_label = next_label
    state._renumber_section(target_sec)
    state._renumber_section(next_label)
    return next_label


def split_piece_radial_fan(
    state: FPPDesignerState,
    piece_id: int,
    origin_pt: Point,
    edge_a: Point,
    edge_b: Point,
    count: int,
) -> int:
    """Split a piece into ``count`` sewable radiating wedges from ``origin_pt``."""
    target = next((p for p in state.pieces if p.piece_id == piece_id), None)
    if target is None or state.is_section_locked(target.section_label):
        return 0
    rays = radiate_fan_segments(origin_pt, edge_a, edge_b, count)
    if not rays:
        return 0
    state._push_undo()
    splits = 0
    for ra, rb in rays:
        affected_id = None
        for p in state.pieces:
            if p.section_label != target.section_label:
                continue
            mid = ((ra[0] + rb[0]) * 0.5, (ra[1] + rb[1]) * 0.5)
            if point_in_polygon(mid, p.points) or split_polygon_by_line(
                p.points, ra, rb, require_segment_overlap=True
            ):
                affected_id = p.piece_id
                break
        if affected_id is not None:
            cnt, _ = state._apply_split_line_no_undo(ra, rb)
            splits += cnt
    if splits > 0:
        state._renumber_section(target.section_label)
    return splits


def valid_next_sequence_pieces(
    state: FPPDesignerState,
    section_label: str,
    chosen_piece_ids: list[int],
) -> tuple[set[int], set[int]]:
    """Return ``(valid_next_ids, blocked_ids)`` for interactive click-to-order sequencing."""
    sec_pieces = state.pieces_in_section(section_label)
    chosen_set = set(chosen_piece_ids)
    remaining = [p for p in sec_pieces if p.piece_id not in chosen_set]
    if not remaining:
        return (set(), set())
    if not chosen_piece_ids:
        return ({p.piece_id for p in remaining}, set())

    chosen_polys = {p.piece_id: p.points for p in sec_pieces if p.piece_id in chosen_set}
    valid_ids: set[int] = set()
    blocked_ids: set[int] = set()

    for cand in remaining:
        # Check if appending `cand` after `chosen_piece_ids` stays valid via straight-line join
        subset = [(pid, chosen_polys[pid]) for pid in chosen_piece_ids] + [
            (cand.piece_id, cand.points)
        ]
        val = validate_fpp_section_sewing_order(subset, section_label=section_label)
        if val.is_valid:
            valid_ids.add(cand.piece_id)
        else:
            blocked_ids.add(cand.piece_id)
    return (valid_ids, blocked_ids)


def apply_manual_sequence_order(
    state: FPPDesignerState,
    section_label: str,
    ordered_piece_ids: list[int],
) -> bool:
    """Apply a user-clicked piece sewing order to ``section_label`` (undoable)."""
    sec_pieces = state.pieces_in_section(section_label)
    by_id = {p.piece_id: p for p in sec_pieces}
    ordered = [by_id[pid] for pid in ordered_piece_ids if pid in by_id]
    remaining = [p for p in sec_pieces if p.piece_id not in set(ordered_piece_ids)]
    final_list = ordered + remaining
    if not final_list:
        return False
    state._push_undo()
    for idx, p in enumerate(final_list, start=1):
        p.piece_number = idx
    return True
