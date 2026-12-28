"""Inter-section Y-seam validation and binary sub-assembly solver for FPP patterns."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from gracie_blue.geometry.fpp.polygon_ops import (
    _segments_are_collinear,
    _shared_seam_segments,
)
from gracie_blue.models import Point


@dataclass(frozen=True)
class FPPAssemblyStep:
    """Single straight-seam join step between two FPP sections or sub-assemblies."""

    left_sections: tuple[str, ...]
    right_sections: tuple[str, ...]
    result_sections: tuple[str, ...]
    seam_segments: tuple[tuple[Point, Point], ...]
    description: str


@dataclass(frozen=True)
class FPPAssemblyConflict:
    """Inter-section Y-seam, bent-boundary, pinwheel, or disconnected conflict."""

    sections: tuple[str, ...]
    kind: str  # "bent_boundary" | "cycle_pinwheel" | "y_seam" | "disconnected"
    segments: tuple[tuple[Point, Point], ...]
    junction_points: tuple[Point, ...]
    message: str


@dataclass(frozen=True)
class FPPAssemblyValidation:
    """Result of validating inter-section FPP assembly across all sections."""

    is_valid: bool
    is_connected: bool
    sections: tuple[str, ...]
    steps: tuple[FPPAssemblyStep, ...]
    conflicts: tuple[FPPAssemblyConflict, ...]
    message: str


def _canonical_section_key(label: str) -> tuple[int, str]:
    clean = label.strip().upper()
    return (len(clean), clean)


def _format_group(sections: tuple[str, ...]) -> str:
    if len(sections) == 1:
        return sections[0]
    return "(" + "+".join(sections) + ")"


def _segments_are_collinear_and_contiguous(
    segments: Sequence[tuple[Point, Point]],
    tol: float = 2e-3,
) -> bool:
    """Return True if all seam segments lie on one straight line without interior gaps."""
    if not segments:
        return False
    seg_list = list(segments)
    if not _segments_are_collinear(seg_list, tol=tol):
        return False
    if len(seg_list) == 1:
        return True

    # Find longest segment as stable line basis
    longest = max(seg_list, key=lambda s: math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]))
    dx = longest[1][0] - longest[0][0]
    dy = longest[1][1] - longest[0][1]
    length = math.hypot(dx, dy)
    if length <= 1e-8:
        return True
    ux, uy = dx / length, dy / length
    ox, oy = longest[0]

    intervals: list[tuple[float, float]] = []
    for a, b in seg_list:
        ta = (a[0] - ox) * ux + (a[1] - oy) * uy
        tb = (b[0] - ox) * ux + (b[1] - oy) * uy
        lo, hi = (ta, tb) if ta <= tb else (tb, ta)
        intervals.append((lo, hi))
    intervals.sort()

    cur_lo, cur_hi = intervals[0]
    for lo, hi in intervals[1:]:
        if lo <= cur_hi + tol:
            cur_hi = max(cur_hi, hi)
        else:
            return False
    return True


def _line_key(a: Point, b: Point, tol: float = 2e-3) -> tuple[int, int, int] | None:
    """Quantized canonical line key (nx, ny, d) for grouping collinear seam lines."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    length = math.hypot(dx, dy)
    if length <= 1e-6:
        return None
    nx = -dy / length
    ny = dx / length
    if nx < -1e-6 or (abs(nx) <= 1e-6 and ny < 0):
        nx = -nx
        ny = -ny
    dist = nx * a[0] + ny * a[1]
    scale = 1.0 / max(tol, 1e-4)
    return (round(nx * scale), round(ny * scale), round(dist * scale))


def _point_key(pt: Point, tol: float = 2e-3) -> tuple[int, int]:
    inv = 1.0 / max(tol, 1e-4)
    return (round(pt[0] * inv), round(pt[1] * inv))


def _section_polygons_by_label(
    pieces: Sequence[tuple[str, list[Point]]],
    section_order: Sequence[str] | None = None,
) -> tuple[tuple[str, ...], dict[str, list[list[Point]]]]:
    grouped: dict[str, list[list[Point]]] = {}
    for sec, pts in pieces:
        clean = sec.strip().upper()
        if not clean or len(pts) < 3:
            continue
        grouped.setdefault(clean, []).append(pts)

    if section_order:
        ordered: list[str] = []
        seen: set[str] = set()
        for raw in section_order:
            clean = raw.strip().upper()
            if clean in grouped and clean not in seen:
                ordered.append(clean)
                seen.add(clean)
        for rem in sorted(grouped.keys(), key=_canonical_section_key):
            if rem not in seen:
                ordered.append(rem)
    else:
        ordered = sorted(grouped.keys(), key=_canonical_section_key)
    return tuple(ordered), grouped


def inter_section_seam_segments(
    pieces: Sequence[tuple[str, list[Point]]],
    *,
    section_order: Sequence[str] | None = None,
    tol: float = 1e-4,
) -> dict[tuple[str, str], list[tuple[Point, Point]]]:
    """Return non-empty shared boundary seam segments keyed by ordered `(sec_a, sec_b)`."""
    sections, grouped = _section_polygons_by_label(pieces, section_order=section_order)
    bboxes_by_sec: dict[str, list[tuple[float, float, float, float]]] = {}
    for sec in sections:
        b_list: list[tuple[float, float, float, float]] = []
        for poly in grouped[sec]:
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            b_list.append((min(xs), min(ys), max(xs), max(ys)))
        bboxes_by_sec[sec] = b_list

    pad = max(1e-3, tol * 2.0)
    seams: dict[tuple[str, str], list[tuple[Point, Point]]] = {}
    for i in range(len(sections)):
        sa = sections[i]
        polys_a = grouped[sa]
        bbs_a = bboxes_by_sec[sa]
        for j in range(i + 1, len(sections)):
            sb = sections[j]
            polys_b = grouped[sb]
            bbs_b = bboxes_by_sec[sb]
            pair_segs: list[tuple[Point, Point]] = []
            for pa, ba in zip(polys_a, bbs_a, strict=True):
                for pb, bb in zip(polys_b, bbs_b, strict=True):
                    if (
                        ba[2] + pad < bb[0]
                        or bb[2] + pad < ba[0]
                        or ba[3] + pad < bb[1]
                        or bb[3] + pad < ba[1]
                    ):
                        continue
                    pair_segs.extend(_shared_seam_segments(pa, pb, tol=tol))
            if pair_segs:
                seams[(sa, sb)] = pair_segs
    return seams


def _pair_segments(
    pair_seams: dict[tuple[int, int], list[tuple[Point, Point]]],
    i: int,
    j: int,
) -> list[tuple[Point, Point]]:
    key = (i, j) if i < j else (j, i)
    return pair_seams.get(key, [])


def _connected_components_indices(
    nodes: Sequence[int],
    adj: dict[int, set[int]],
) -> list[tuple[int, ...]]:
    remaining = set(nodes)
    comps: list[tuple[int, ...]] = []
    for start in nodes:
        if start not in remaining:
            continue
        comp: list[int] = []
        q = deque([start])
        remaining.remove(start)
        while q:
            cur = q.popleft()
            comp.append(cur)
            for nxt in sorted(adj.get(cur, ())):
                if nxt in remaining:
                    remaining.remove(nxt)
                    q.append(nxt)
        comps.append(tuple(sorted(comp)))
    return comps


def validate_fpp_section_assembly(
    pieces: Sequence[tuple[str, list[Point]]],
    *,
    section_order: Sequence[str] | None = None,
) -> FPPAssemblyValidation:
    """Validate whether FPP sections can be sewn together using only straight seams.

    Models section-level assembly as a binary tree of straight-line joins `(left + right)`
    so offset quadrant seams like `(A + B) + (C + D)` and T-junctions like `A + (B + C)`
    succeed while bent L-boundaries, Y-junctions, and 4-way pinwheels are flagged.
    """
    sections, grouped = _section_polygons_by_label(pieces, section_order=section_order)
    n = len(sections)
    if n == 0:
        return FPPAssemblyValidation(
            is_valid=True,
            is_connected=True,
            sections=(),
            steps=(),
            conflicts=(),
            message="No FPP sections.",
        )
    if n == 1:
        return FPPAssemblyValidation(
            is_valid=True,
            is_connected=True,
            sections=sections,
            steps=(),
            conflicts=(),
            message=f"Single section {sections[0]} — no inter-section seams.",
        )

    raw_seams = inter_section_seam_segments(pieces, section_order=sections)
    sec_to_idx = {s: idx for idx, s in enumerate(sections)}

    pair_seams: dict[tuple[int, int], list[tuple[Point, Point]]] = {}
    adj: dict[int, set[int]] = {i: set() for i in range(n)}
    for (sa, sb), segs in raw_seams.items():
        ia, ib = sec_to_idx[sa], sec_to_idx[sb]
        key = (ia, ib) if ia < ib else (ib, ia)
        pair_seams[key] = segs
        adj[ia].add(ib)
        adj[ib].add(ia)

    all_nodes = tuple(range(n))
    comps = _connected_components_indices(all_nodes, adj)
    is_connected = len(comps) == 1

    conflicts: list[FPPAssemblyConflict] = []

    # 1. Flag disconnected section groups
    if not is_connected:
        comp_labels = ", ".join("+".join(sections[i] for i in c) for c in comps)
        conflicts.append(
            FPPAssemblyConflict(
                sections=sections,
                kind="disconnected",
                segments=(),
                junction_points=(),
                message=f"Disconnected section groups ({comp_labels}) — sections must touch.",
            )
        )

    # 2. Check pairwise bent boundaries (never resolvable by any assembly order)
    bent_pairs: set[tuple[int, int]] = set()
    for (ia, ib), segs in sorted(pair_seams.items()):
        if not _segments_are_collinear_and_contiguous(segs):
            bent_pairs.add((ia, ib))
            corner_pts = _find_bend_or_gap_points(segs)
            conflicts.append(
                FPPAssemblyConflict(
                    sections=(sections[ia], sections[ib]),
                    kind="bent_boundary",
                    segments=tuple(segs),
                    junction_points=corner_pts,
                    message=(
                        f"Sections {sections[ia]} & {sections[ib]} share a bent/non-collinear "
                        "boundary (Y-seam). Split a section so boundaries are straight lines."
                    ),
                )
            )

    # 3. Solve binary straight-seam assembly tree per connected component
    all_steps: list[FPPAssemblyStep] = []
    unsolved_comps: list[tuple[int, ...]] = []
    for comp in comps:
        if len(comp) == 1:
            continue
        solved = _solve_component_assembly(comp, sections, pair_seams)
        if solved is None:
            unsolved_comps.append(comp)
        else:
            all_steps.extend(solved)

    # 4. If any connected component had no binary straight-seam tree (3-way Y / pinwheel),
    # locate the junction vertices and segments if not already explained solely by bent pairs.
    for comp in unsolved_comps:
        comp_secs = tuple(sections[i] for i in comp)
        comp_bent = [(ia, ib) for (ia, ib) in bent_pairs if ia in comp and ib in comp]
        pinwheel_segs, junction_pts = _find_inter_section_junction_conflicts(
            comp, sections, pair_seams
        )
        # Avoid emitting duplicate noise if a single bent pair already explains a 2-section comp
        if len(comp) == 2 and comp_bent:
            continue
        if not comp_bent or len(junction_pts) > 0:
            kind = "cycle_pinwheel" if len(comp) >= 4 else "y_seam"
            label_str = ", ".join(comp_secs)
            conflicts.append(
                FPPAssemblyConflict(
                    sections=comp_secs,
                    kind=kind,
                    segments=pinwheel_segs,
                    junction_points=junction_pts,
                    message=(
                        f"Sections ({label_str}) form an inter-section "
                        f"{'pinwheel/cycle' if kind == 'cycle_pinwheel' else 'Y-seam'} "
                        "with no straight-seam joining order."
                    ),
                )
            )

    is_valid = is_connected and len(conflicts) == 0 and len(unsolved_comps) == 0
    if is_valid:
        if all_steps:
            step_str = "; ".join(s.description for s in all_steps)
            msg = f"Valid assembly ({len(all_steps)} join(s)): {step_str}"
        else:
            msg = "All sections assemble cleanly with straight seams."
    else:
        msg = conflicts[0].message if conflicts else "Inter-section Y-seam conflict detected."

    return FPPAssemblyValidation(
        is_valid=is_valid,
        is_connected=is_connected,
        sections=sections,
        steps=tuple(all_steps),
        conflicts=tuple(conflicts),
        message=msg,
    )


def _find_bend_or_gap_points(segments: Sequence[tuple[Point, Point]]) -> tuple[Point, ...]:
    """Identify bend corner vertices or gap endpoints along a non-collinear seam."""
    if len(segments) <= 1:
        return ()
    pt_dirs: dict[tuple[int, int], list[tuple[Point, float, float]]] = {}
    for a, b in segments:
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        length = math.hypot(dx, dy)
        if length <= 1e-7:
            continue
        ux, uy = dx / length, dy / length
        for pt in (a, b):
            pt_dirs.setdefault(_point_key(pt), []).append((pt, ux, uy))

    corners: list[Point] = []
    for entries in pt_dirs.values():
        if len(entries) < 2:
            continue
        p0, u0x, u0y = entries[0]
        for _, ux, uy in entries[1:]:
            cross = abs(u0x * uy - u0y * ux)
            if cross > 1e-2:
                corners.append(p0)
                break
    return tuple(corners)


def _find_inter_section_junction_conflicts(
    comp: tuple[int, ...],
    sections: tuple[str, ...],
    pair_seams: dict[tuple[int, int], list[tuple[Point, Point]]],
) -> tuple[tuple[tuple[Point, Point], ...], tuple[Point, ...]]:
    """Find vertices shared by >=3 sections in an unsolvable component and incident seams."""
    pt_sections: dict[tuple[int, int], tuple[Point, set[int]]] = {}
    pt_segs: dict[tuple[int, int], list[tuple[Point, Point]]] = {}
    comp_set = set(comp)

    for (ia, ib), segs in pair_seams.items():
        if ia not in comp_set or ib not in comp_set:
            continue
        for a, b in segs:
            for pt in (a, b):
                pk = _point_key(pt)
                if pk not in pt_sections:
                    pt_sections[pk] = (pt, {ia, ib})
                    pt_segs[pk] = [(a, b)]
                else:
                    pt_sections[pk][1].update((ia, ib))
                    pt_segs[pk].append((a, b))

    junction_pts: list[Point] = []
    conflict_segs: list[tuple[Point, Point]] = []
    seen_segs: set[tuple[tuple[int, int], tuple[int, int]]] = set()

    for pk, (pt, secs) in pt_sections.items():
        if len(secs) >= 3:
            junction_pts.append(pt)
            for a, b in pt_segs.get(pk, ()):
                ka, kb = _point_key(a), _point_key(b)
                edge_key = (ka, kb) if ka <= kb else (kb, ka)
                if edge_key not in seen_segs:
                    seen_segs.add(edge_key)
                    conflict_segs.append((a, b))

    return tuple(conflict_segs), tuple(junction_pts)


def _solve_component_assembly(
    comp: tuple[int, ...],
    sections: tuple[str, ...],
    pair_seams: dict[tuple[int, int], list[tuple[Point, Point]]],
) -> list[FPPAssemblyStep] | None:
    """Search for a valid binary straight-seam assembly tree over `comp`."""
    full_mask = 0
    for idx in comp:
        full_mask |= 1 << idx

    memo_fail: set[int] = set()
    memo_ok: dict[int, list[FPPAssemblyStep]] = {}

    def solve(mask: int) -> list[FPPAssemblyStep] | None:
        if mask.bit_count() <= 1:
            return []
        if mask in memo_ok:
            return memo_ok[mask]
        if mask in memo_fail:
            return None

        nodes = [i for i in comp if (mask >> i) & 1]
        # Candidate guillotine lines present inside this subset
        line_edges: dict[tuple[int, int, int], list[tuple[int, int]]] = {}
        mask_adj: dict[int, set[int]] = {i: set() for i in nodes}
        for pos_a in range(len(nodes)):
            ia = nodes[pos_a]
            for pos_b in range(pos_a + 1, len(nodes)):
                ib = nodes[pos_b]
                segs = _pair_segments(pair_seams, ia, ib)
                if not segs:
                    continue
                mask_adj[ia].add(ib)
                mask_adj[ib].add(ia)
                for a, b in segs:
                    lk = _line_key(a, b)
                    if lk is not None:
                        line_edges.setdefault(lk, []).append((ia, ib))

        # Build candidate cuts induced by removing each straight seam line
        candidate_splits: list[tuple[int, int, tuple[tuple[Point, Point], ...]]] = []
        seen_splits: set[tuple[int, int]] = set()

        for lk in sorted(line_edges.keys()):
            # Check if removing edges that lie EXCLUSIVELY on `lk` disconnects `mask`
            cut_adj: dict[int, set[int]] = {i: set() for i in nodes}
            for pos_a in range(len(nodes)):
                ia = nodes[pos_a]
                for pos_b in range(pos_a + 1, len(nodes)):
                    ib = nodes[pos_b]
                    segs = _pair_segments(pair_seams, ia, ib)
                    if not segs:
                        continue
                    # Edge stays in cut_adj if any segment is NOT on candidate line lk
                    off_line = any(_line_key(a, b) != lk for a, b in segs)
                    if off_line:
                        cut_adj[ia].add(ib)
                        cut_adj[ib].add(ia)

            sub_comps = _connected_components_indices(nodes, cut_adj)
            if len(sub_comps) < 2:
                continue

            # If exactly 2 connected components, there is a unique bipartition;
            # if >2 connected components, test keeping component containing min node vs rest,
            # plus side-of-line partition if needed.
            part_masks: list[tuple[int, int]] = []
            if len(sub_comps) == 2:
                m1 = 0
                for idx in sub_comps[0]:
                    m1 |= 1 << idx
                m2 = mask ^ m1
                if m1 and m2:
                    part_masks.append((m1, m2))
            else:
                # Group first component vs rest, and each single component vs union of others
                for c in sub_comps:
                    m1 = 0
                    for idx in c:
                        m1 |= 1 << idx
                    m2 = mask ^ m1
                    if m1 and m2:
                        part_masks.append((m1, m2))

            for m_a, m_b in part_masks:
                # Put subset containing the lowest-indexed section on the left
                low_a = (m_a & -m_a).bit_length()
                low_b = (m_b & -m_b).bit_length()
                left_mask, right_mask = (m_a, m_b) if low_a < low_b else (m_b, m_a)
                if (left_mask, right_mask) in seen_splits:
                    continue
                seen_splits.add((left_mask, right_mask))

                # Both halves must be internally connected
                left_nodes = [i for i in nodes if (left_mask >> i) & 1]
                right_nodes = [i for i in nodes if (right_mask >> i) & 1]
                if len(_connected_components_indices(left_nodes, mask_adj)) != 1:
                    continue
                if len(_connected_components_indices(right_nodes, mask_adj)) != 1:
                    continue

                # Gather all inter-subset seam segments and verify collinear + contiguous
                bridge_segs: list[tuple[Point, Point]] = []
                for ia in left_nodes:
                    for ib in right_nodes:
                        bridge_segs.extend(_pair_segments(pair_seams, ia, ib))
                if not bridge_segs:
                    continue
                if _segments_are_collinear_and_contiguous(bridge_segs):
                    candidate_splits.append((left_mask, right_mask, tuple(bridge_segs)))

        # Prefer natural order: smaller or earlier left child, or balanced merges cleanly
        candidate_splits.sort(key=lambda item: (item[0].bit_count() == 1, item[0]))

        for left_mask, right_mask, bridge_segs in candidate_splits:
            left_steps = solve(left_mask)
            if left_steps is None:
                continue
            right_steps = solve(right_mask)
            if right_steps is None:
                continue

            left_secs = tuple(sections[i] for i in nodes if (left_mask >> i) & 1)
            right_secs = tuple(sections[i] for i in nodes if (right_mask >> i) & 1)
            merged_secs = tuple(sections[i] for i in nodes)
            desc = f"Join {_format_group(left_secs)} + {_format_group(right_secs)}"
            step = FPPAssemblyStep(
                left_sections=left_secs,
                right_sections=right_secs,
                result_sections=merged_secs,
                seam_segments=bridge_segs,
                description=desc,
            )
            result = [*left_steps, *right_steps, step]
            memo_ok[mask] = result
            return result

        memo_fail.add(mask)
        return None

    return solve(full_mask)
