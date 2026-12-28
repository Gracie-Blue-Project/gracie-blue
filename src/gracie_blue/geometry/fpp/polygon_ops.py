from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from gracie_blue.geometry.block_builder import (
    polygon_signed_area,
)
from gracie_blue.models import FPPPiece, FPPSection, Point


@dataclass(frozen=True)
class FPPTemplatePiece:
    """Single finished piece ready for FPP template rendering/printing."""

    piece_number: int
    label: str
    points_in: list[Point]
    label_pos_in: Point
    color_slot: int
    fabric_id: str | None


@dataclass(frozen=True)
class FPPTemplateGeometry:
    """Complete mirrored (or unmirrored) FPP template with outer seam-allowance cut line."""

    section_id: str
    section_label: str
    mirrored: bool
    seam_allowance_in: float
    width_in: float
    height_in: float
    pieces: list[FPPTemplatePiece]
    finished_outline_in: list[Point]
    cut_outline_in: list[Point]


@dataclass(frozen=True)
class FPPSectionValidation:
    """Result of validating whether an FPP section has a legal straight-line sewing order."""

    section_label: str
    is_valid: bool
    valid_order: list[int]  # Piece IDs or piece numbers in sewable 1..N order
    conflicting_ids: list[int]  # Piece IDs trapped in a Y-seam / pinwheel or disconnected group
    message: str


def _clean_polygon(pts: list[Point], eps: float = 1e-6) -> list[Point]:
    """Remove duplicate consecutive vertices and collinear redundant points."""
    dedup: list[Point] = []
    for pt in pts:
        if not dedup or math.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1]) > eps:
            dedup.append((round(pt[0], 6), round(pt[1], 6)))
    while (
        len(dedup) > 1
        and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) <= eps
    ):
        dedup.pop()
    if len(dedup) < 3:
        return []
    # Drop collinear middle vertices along straight edges
    cleaned: list[Point] = []
    n = len(dedup)
    for i in range(n):
        a = dedup[(i - 1) % n]
        b = dedup[i]
        c = dedup[(i + 1) % n]
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        dot = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
        if abs(cross) <= 1e-7 and dot > 0:
            continue
        cleaned.append(b)
    if len(cleaned) < 3 or abs(polygon_signed_area(cleaned)) <= 1e-6:
        return []
    if polygon_signed_area(cleaned) < 0:
        cleaned.reverse()
    return cleaned


def _clip_polygon_halfplane(
    polygon: list[Point],
    p1: Point,
    p2: Point,
    *,
    keep_positive: bool,
) -> list[Point]:
    """Clip a polygon to one side of the directed line p1 -> p2."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length <= 1e-9 or len(polygon) < 3:
        return []

    def signed_dist(pt: Point) -> float:
        val = (dx * (pt[1] - p1[1]) - dy * (pt[0] - p1[0])) / length
        return val if keep_positive else -val

    output: list[Point] = []
    eps = 1e-7
    n = len(polygon)
    for i in range(n):
        s = polygon[i]
        e = polygon[(i + 1) % n]
        ds = signed_dist(s)
        de = signed_dist(e)
        s_in = ds >= -eps
        e_in = de >= -eps
        if s_in and e_in:
            output.append(e)
        elif s_in and not e_in:
            denom = ds - de
            if abs(denom) > 1e-12:
                t = max(0.0, min(1.0, ds / denom))
                output.append((s[0] + t * (e[0] - s[0]), s[1] + t * (e[1] - s[1])))
        elif not s_in and e_in:
            denom = ds - de
            if abs(denom) > 1e-12:
                t = max(0.0, min(1.0, ds / denom))
                output.append((s[0] + t * (e[0] - s[0]), s[1] + t * (e[1] - s[1])))
            output.append(e)
    return _clean_polygon(output)


def split_polygon_by_line(
    polygon: list[Point],
    p1: Point,
    p2: Point,
    *,
    require_segment_overlap: bool = True,
) -> tuple[list[Point], list[Point]] | None:
    """Split a polygon cleanly along line p1 -> p2; return (side_a, side_b) or None."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    seg_len = math.hypot(dx, dy)
    if seg_len <= 1e-6 or len(polygon) < 3:
        return None

    side_a = _clip_polygon_halfplane(polygon, p1, p2, keep_positive=True)
    side_b = _clip_polygon_halfplane(polygon, p1, p2, keep_positive=False)
    if not side_a or not side_b:
        return None
    if abs(polygon_signed_area(side_a)) <= 1e-5 or abs(polygon_signed_area(side_b)) <= 1e-5:
        return None

    if require_segment_overlap:
        # Check where the infinite line p1->p2 crosses polygon edges (in parameter t along p1->p2)
        ts: list[float] = []
        n = len(polygon)
        for i in range(n):
            a = polygon[i]
            b = polygon[(i + 1) % n]
            da = (dx * (a[1] - p1[1]) - dy * (a[0] - p1[0])) / seg_len
            db = (dx * (b[1] - p1[1]) - dy * (b[0] - p1[0])) / seg_len
            if abs(da) <= 1e-6:
                ts.append(((a[0] - p1[0]) * dx + (a[1] - p1[1]) * dy) / (seg_len * seg_len))
            if (da > 1e-6 and db < -1e-6) or (da < -1e-6 and db > 1e-6):
                u = da / (da - db)
                ix = a[0] + u * (b[0] - a[0])
                iy = a[1] + u * (b[1] - a[1])
                ts.append(((ix - p1[0]) * dx + (iy - p1[1]) * dy) / (seg_len * seg_len))
        if len(ts) < 2:
            return None
        t_min, t_max = min(ts), max(ts)
        span = t_max - t_min
        if span <= 1e-6:
            return None
        overlap = min(1.0, t_max) - max(0.0, t_min)
        if overlap < 0.25 * span:
            return None

    return (side_a, side_b)


def _point_on_segment(pt: Point, a: Point, b: Point, tol: float = 1e-5) -> bool:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    seg_len = math.hypot(dx, dy)
    if seg_len <= tol:
        return math.hypot(pt[0] - a[0], pt[1] - a[1]) <= tol
    dist = abs(dx * (pt[1] - a[1]) - dy * (pt[0] - a[0])) / seg_len
    if dist > tol:
        return False
    proj = ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / (seg_len * seg_len)
    return -tol <= proj <= 1.0 + tol


def _collinear_overlap(
    a1: Point, a2: Point, b1: Point, b2: Point, tol: float = 1e-4
) -> tuple[Point, Point] | None:
    """Return overlapping sub-segment of two collinear segments if length > tol, else None."""
    dx = a2[0] - a1[0]
    dy = a2[1] - a1[1]
    len_a = math.hypot(dx, dy)
    if len_a <= tol:
        return None
    ux, uy = dx / len_a, dy / len_a
    # Check both endpoints of B lie on the infinite line of A
    d1 = abs(ux * (b1[1] - a1[1]) - uy * (b1[0] - a1[0]))
    d2 = abs(ux * (b2[1] - a1[1]) - uy * (b2[0] - a1[0]))
    if d1 > tol or d2 > tol:
        return None
    t1 = (b1[0] - a1[0]) * ux + (b1[1] - a1[1]) * uy
    t2 = (b2[0] - a1[0]) * ux + (b2[1] - a1[1]) * uy
    lo = max(0.0, min(t1, t2))
    hi = min(len_a, max(t1, t2))
    if hi - lo <= tol:
        return None
    return ((a1[0] + lo * ux, a1[1] + lo * uy), (a1[0] + hi * ux, a1[1] + hi * uy))


def _shared_seam_segments(
    poly_a: list[Point], poly_b: list[Point], tol: float = 1e-4
) -> list[tuple[Point, Point]]:
    """Return all non-trivial shared boundary segments between two polygons."""
    segs: list[tuple[Point, Point]] = []
    na, nb = len(poly_a), len(poly_b)
    for i in range(na):
        a1, a2 = poly_a[i], poly_a[(i + 1) % na]
        for j in range(nb):
            b1, b2 = poly_b[j], poly_b[(j + 1) % nb]
            ov = _collinear_overlap(a1, a2, b1, b2, tol=tol)
            if ov is not None:
                segs.append(ov)
    return segs


def _segments_are_collinear(segments: list[tuple[Point, Point]], tol: float = 2e-3) -> bool:
    """Return True if all given seam segments lie along one single straight infinite line."""
    if not segments:
        return False
    # Pick the longest segment as reference axis for numerical stability
    ref_a, ref_b = max(
        segments, key=lambda s: math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1])
    )
    dx = ref_b[0] - ref_a[0]
    dy = ref_b[1] - ref_a[1]
    length = math.hypot(dx, dy)
    if length <= 1e-6:
        return False
    ux, uy = dx / length, dy / length
    for s1, s2 in segments:
        d1 = abs(ux * (s1[1] - ref_a[1]) - uy * (s1[0] - ref_a[0]))
        d2 = abs(ux * (s2[1] - ref_a[1]) - uy * (s2[0] - ref_a[0]))
        if d1 > tol or d2 > tol:
            return False
    return True


def merge_adjacent_polygons(poly_a: list[Point], poly_b: list[Point]) -> list[Point] | None:
    """Merge two adjacent simple polygons along their shared boundary into one clean polygon."""
    pa = _clean_polygon(poly_a)
    pb = _clean_polygon(poly_b)
    if not pa or not pb:
        return None
    if not _shared_seam_segments(pa, pb):
        return None

    # Subdivide each polygon's edges at any vertices of the other polygon that lie on them
    def subdivide(poly: list[Point], other_verts: list[Point]) -> list[tuple[Point, Point]]:
        edges: list[tuple[Point, Point]] = []
        n = len(poly)
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            if l2 <= 1e-12:
                continue
            cuts: list[tuple[float, Point]] = [(0.0, a), (1.0, b)]
            for v in other_verts:
                if _point_on_segment(v, a, b, tol=1e-4):
                    t = ((v[0] - a[0]) * dx + (v[1] - a[1]) * dy) / l2
                    if 1e-4 < t < 1.0 - 1e-4:
                        cuts.append((t, v))
            cuts.sort(key=lambda pair: pair[0])
            for k in range(len(cuts) - 1):
                p, q = cuts[k][1], cuts[k + 1][1]
                if math.hypot(q[0] - p[0], q[1] - p[1]) > 1e-5:
                    edges.append((p, q))
        return edges

    edges_a = subdivide(pa, pb)
    edges_b = subdivide(pb, pa)

    def pt_key(pt: Point) -> tuple[int, int]:
        return (round(pt[0] * 2000), round(pt[1] * 2000))

    # Cancel opposite shared directed edges (u -> v in A cancels v -> u in B)
    remaining: list[tuple[Point, Point]] = []
    used_b: set[int] = set()
    for u, v in edges_a:
        ku, kv = pt_key(u), pt_key(v)
        matched = -1
        for idx, (bu, bv) in enumerate(edges_b):
            if idx in used_b:
                continue
            if pt_key(bu) == kv and pt_key(bv) == ku:
                matched = idx
                break
        if matched >= 0:
            used_b.add(matched)
        else:
            remaining.append((u, v))
    for idx, edge in enumerate(edges_b):
        if idx not in used_b:
            remaining.append(edge)

    if len(remaining) < 3:
        return None

    # Chain directed edges into one closed loop
    adj: dict[tuple[int, int], list[tuple[Point, Point]]] = {}
    for u, v in remaining:
        adj.setdefault(pt_key(u), []).append((u, v))

    start_edge = remaining[0]
    loop: list[Point] = [start_edge[0]]
    cur_end = start_edge[1]
    adj[pt_key(start_edge[0])].remove(start_edge)
    guard = 0
    while pt_key(cur_end) != pt_key(loop[0]) and guard <= len(remaining) + 2:
        guard += 1
        loop.append(cur_end)
        nxt_list = adj.get(pt_key(cur_end), [])
        if not nxt_list:
            return None
        nxt = nxt_list.pop(0)
        cur_end = nxt[1]

    # Ensure all edges were consumed (no holes / disconnected loops)
    if any(bool(v) for v in adj.values()):
        return None
    return _clean_polygon(loop)


def validate_fpp_section_sewing_order(
    pieces: Sequence[tuple[int, list[Point]]],
    *,
    section_label: str = "A",
    preferred_first_id: int | None = None,
) -> FPPSectionValidation:
    """Validate if a section's pieces have a legal straight-line FPP sewing order (no Y-seams).

    Accepts a sequence of ``(piece_id, polygon_points)`` pairs. Uses backward straight-line
    peeling: piece ``p`` can be sewn last onto ``remaining \\ {p}`` iff all shared boundary
    segments between ``p`` and ``remaining \\ {p}`` lie along a single straight line.
    """
    if not pieces:
        return FPPSectionValidation(
            section_label=section_label,
            is_valid=True,
            valid_order=[],
            conflicting_ids=[],
            message=f"Section {section_label}: empty",
        )
    if len(pieces) == 1:
        pid = pieces[0][0]
        return FPPSectionValidation(
            section_label=section_label,
            is_valid=True,
            valid_order=[pid],
            conflicting_ids=[],
            message=f"Section {section_label}: valid (1 piece)",
        )

    poly_by_id: dict[int, list[Point]] = {pid: pts for pid, pts in pieces}
    ids = [pid for pid, _pts in pieces]
    bbox_by_id: dict[int, tuple[float, float, float, float]] = {}
    for pid, pts in pieces:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bbox_by_id[pid] = (min(xs), min(ys), max(xs), max(ys))

    # Precompute pairwise shared seam segments with bbox pre-filtering
    pair_seams: dict[tuple[int, int], list[tuple[Point, Point]]] = {}
    adj: dict[int, set[int]] = {pid: set() for pid in ids}
    pad = 1e-3
    for i, id_a in enumerate(ids):
        ba = bbox_by_id[id_a]
        pa = poly_by_id[id_a]
        for id_b in ids[i + 1 :]:
            bb = bbox_by_id[id_b]
            if (
                ba[2] + pad < bb[0]
                or bb[2] + pad < ba[0]
                or ba[3] + pad < bb[1]
                or bb[3] + pad < ba[1]
            ):
                continue
            seams = _shared_seam_segments(pa, poly_by_id[id_b])
            if seams:
                pair_seams[(id_a, id_b)] = seams
                pair_seams[(id_b, id_a)] = seams
                adj[id_a].add(id_b)
                adj[id_b].add(id_a)

    # Check connectivity first (an FPP section must be one connected piece group)
    visited: set[int] = set()
    stack = [ids[0]]
    while stack:
        cur = stack.pop()
        if cur in visited:
            continue
        visited.add(cur)
        stack.extend(adj[cur] - visited)
    if len(visited) < len(ids):
        disconnected = [pid for pid in ids if pid not in visited]
        return FPPSectionValidation(
            section_label=section_label,
            is_valid=False,
            valid_order=[],
            conflicting_ids=disconnected,
            message=(
                f"Section {section_label}: disconnected pieces detected — "
                "assign separate islands to their own section."
            ),
        )

    # Backward straight-line peeling from piece N down to piece 1
    remaining = list(ids)
    peeled_reversed: list[int] = []

    while len(remaining) > 1:
        # Prefer peeling higher-numbered pieces first so user ordering is respected when valid.
        # When `preferred_first_id` is set, hold it back until last so it stays Piece #1 if valid.
        peel_candidate: int | None = None
        candidates_iter = [
            pid for pid in reversed(remaining) if pid != preferred_first_id
        ]
        if preferred_first_id is not None and preferred_first_id in remaining:
            candidates_iter.append(preferred_first_id)
        for pid in candidates_iter:
            shared_with_rest: list[tuple[Point, Point]] = []
            for other in remaining:
                if other == pid:
                    continue
                seams = pair_seams.get((pid, other))
                if seams:
                    shared_with_rest.extend(seams)
            if shared_with_rest and _segments_are_collinear(shared_with_rest):
                # Also confirm remaining \ {pid} stays connected so we don't bridge-split!
                rest = [o for o in remaining if o != pid]
                seen: set[int] = set()
                q = [rest[0]]
                rest_set = set(rest)
                while q:
                    c = q.pop()
                    if c in seen:
                        continue
                    seen.add(c)
                    q.extend((adj[c] & rest_set) - seen)
                if len(seen) == len(rest):
                    peel_candidate = pid
                    break

        if peel_candidate is None:
            return FPPSectionValidation(
                section_label=section_label,
                is_valid=False,
                valid_order=[],
                conflicting_ids=list(remaining),
                message=(
                    f"Section {section_label}: Y-seam conflict among {len(remaining)} pieces — "
                    "move one highlighted piece to a new section (e.g. Section B) to make it "
                    "straight-line sewable."
                ),
            )
        peeled_reversed.append(peel_candidate)
        remaining.remove(peel_candidate)

    peeled_reversed.append(remaining[0])
    valid_order = list(reversed(peeled_reversed))
    return FPPSectionValidation(
        section_label=section_label,
        is_valid=True,
        valid_order=valid_order,
        conflicting_ids=[],
        message=f"Section {section_label}: valid straight-line FPP order ({len(valid_order)} pcs)",
    )


def auto_number_fpp_section(section: FPPSection) -> FPPSectionValidation:
    """Validate and re-number an FPPSection in a guaranteed valid straight-line sewing order."""
    ordered = sorted(section.pieces, key=lambda x: x.piece_number)
    pairs = [(p.piece_number, p.points) for p in ordered]
    val = validate_fpp_section_sewing_order(pairs, section_label=section.label)
    if val.is_valid and val.valid_order:
        by_old = {p.piece_number: p for p in section.pieces}
        reordered: list[FPPPiece] = []
        for idx, old_num in enumerate(val.valid_order, start=1):
            piece = by_old[old_num]
            piece.piece_number = idx
            reordered.append(piece)
        section.pieces = reordered
    return val
