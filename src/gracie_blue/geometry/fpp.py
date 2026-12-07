from __future__ import annotations

import copy
import math
from collections.abc import Sequence
from dataclasses import dataclass

from gracie_blue.geometry.block_builder import (
    point_in_polygon,
    polygon_interior_point,
    polygon_signed_area,
)
from gracie_blue.geometry.grid import map_patch_to_cell
from gracie_blue.models import Block, FPPPattern, FPPPiece, FPPSection, Point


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

    # Precompute pairwise shared seam segments
    pair_seams: dict[tuple[int, int], list[tuple[Point, Point]]] = {}
    adj: dict[int, set[int]] = {pid: set() for pid in ids}
    for i, id_a in enumerate(ids):
        for id_b in ids[i + 1 :]:
            seams = _shared_seam_segments(poly_by_id[id_a], poly_by_id[id_b])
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
        # Prefer peeling higher-numbered pieces first so user ordering is respected when valid
        peel_candidate: int | None = None
        for pid in reversed(remaining):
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


# ======================================================================
# FPP Designer Workshop Drafting State (with Undo/Redo)
# ======================================================================


@dataclass
class FPPDesignerPiece:
    """Mutable piece inside FPPDesignerState."""

    piece_id: int
    points: list[Point]
    section_label: str = "A"
    piece_number: int = 1
    color_slot: int = 1
    fabric_name: str = ""


class FPPDesignerState:
    """Interactive drafting state for the FPP Designer Workshop with Undo/Redo."""

    def __init__(
        self,
        *,
        name: str = "Custom FPP Pattern",
        width_in: float = 12.0,
        height_in: float = 12.0,
        notes: str = "",
    ) -> None:
        self.name: str = name
        self.width_in: float = max(1.0, float(width_in))
        self.height_in: float = max(1.0, float(height_in))
        self.notes: str = notes
        self._next_id: int = 2
        self.pieces: list[FPPDesignerPiece] = [
            FPPDesignerPiece(
                piece_id=1,
                points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                section_label="A",
                piece_number=1,
                color_slot=1,
            )
        ]
        self._undo_stack: list[tuple[list[FPPDesignerPiece], int]] = []
        self._redo_stack: list[tuple[list[FPPDesignerPiece], int]] = []

    def capture_snapshot(self) -> tuple[list[FPPDesignerPiece], int]:
        return (copy.deepcopy(self.pieces), self._next_id)

    def push_manual_undo_snapshot(self, snapshot: tuple[list[FPPDesignerPiece], int]) -> None:
        self._undo_stack.append(snapshot)
        if len(self._undo_stack) > 60:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def _push_undo(self) -> None:
        self.push_manual_undo_snapshot(self.capture_snapshot())

    def clear_to_blank(self) -> bool:
        """Reset all cuts back to a single blank square piece A1 (undoable)."""
        blank_pts: list[Point] = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        if (
            len(self.pieces) == 1
            and self.pieces[0].section_label == "A"
            and self.pieces[0].color_slot == 1
            and not self.pieces[0].fabric_name
            and self.pieces[0].points == blank_pts
        ):
            return False
        self._push_undo()
        self.pieces = [
            FPPDesignerPiece(
                piece_id=1,
                points=blank_pts,
                section_label="A",
                piece_number=1,
                color_slot=1,
            )
        ]
        self._next_id = 2
        return True

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append((copy.deepcopy(self.pieces), self._next_id))
        self.pieces, self._next_id = self._undo_stack.pop()
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append((copy.deepcopy(self.pieces), self._next_id))
        self.pieces, self._next_id = self._redo_stack.pop()
        return True

    @classmethod
    def from_pattern(cls, pattern: FPPPattern) -> FPPDesignerState:
        state = cls(
            name=pattern.name,
            width_in=pattern.width_in,
            height_in=pattern.height_in,
            notes=pattern.notes,
        )
        pieces: list[FPPDesignerPiece] = []
        pid = 1
        for sec in pattern.sections:
            for p in sorted(sec.pieces, key=lambda x: x.piece_number):
                pieces.append(
                    FPPDesignerPiece(
                        piece_id=pid,
                        points=list(p.points),
                        section_label=sec.label,
                        piece_number=p.piece_number,
                        color_slot=p.color_slot,
                        fabric_name=p.fabric_id or "",
                    )
                )
                pid += 1
        if pieces:
            state.pieces = pieces
            state._next_id = pid
        return state

    @classmethod
    def from_block(
        cls, block: Block, *, width_in: float = 12.0, height_in: float = 12.0
    ) -> FPPDesignerState:
        sec = fpp_section_from_block(block, width_in=width_in, height_in=height_in)
        pat = FPPPattern(
            name=f"{block.name} (FPP)",
            width_in=width_in,
            height_in=height_in,
            sections=[sec],
        )
        return cls.from_pattern(pat)

    def section_labels(self) -> list[str]:
        return sorted({p.section_label for p in self.pieces})

    def pieces_in_section(self, section_label: str) -> list[FPPDesignerPiece]:
        return sorted(
            [p for p in self.pieces if p.section_label == section_label],
            key=lambda p: (p.piece_number, p.piece_id),
        )

    def piece_at_point(self, pt: Point) -> FPPDesignerPiece | None:
        for p in self.pieces:
            if point_in_polygon(pt, p.points):
                return p
        return None

    def snap_point(
        self,
        pt: Point,
        *,
        grid_divisions: int = 8,
        tolerance: float = 0.035,
    ) -> Point:
        """Snap normalized point to existing piece vertices, edge midpoints, border, or grid."""
        x = max(0.0, min(1.0, float(pt[0])))
        y = max(0.0, min(1.0, float(pt[1])))

        # 1. Existing piece vertices & edge midpoints (highest priority for clean seam joins!)
        best_pt: Point | None = None
        best_d = tolerance
        for piece in self.pieces:
            n = len(piece.points)
            for i in range(n):
                v = piece.points[i]
                dv = math.hypot(x - v[0], y - v[1])
                if dv < best_d:
                    best_d = dv
                    best_pt = v
                nxt = piece.points[(i + 1) % n]
                mid = ((v[0] + nxt[0]) * 0.5, (v[1] + nxt[1]) * 0.5)
                dm = math.hypot(x - mid[0], y - mid[1])
                if dm < best_d * 0.85:
                    best_d = dm
                    best_pt = mid
        if best_pt is not None:
            return best_pt

        # 2. Snap onto any existing piece edge (T-junction clean join)
        edge_pt: Point | None = None
        edge_d = tolerance * 0.75
        for piece in self.pieces:
            n = len(piece.points)
            for i in range(n):
                a, b = piece.points[i], piece.points[(i + 1) % n]
                dx, dy = b[0] - a[0], b[1] - a[1]
                l2 = dx * dx + dy * dy
                if l2 <= 1e-10:
                    continue
                t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
                proj = (a[0] + t * dx, a[1] + t * dy)
                dp = math.hypot(x - proj[0], y - proj[1])
                if dp < edge_d:
                    edge_d = dp
                    edge_pt = (round(proj[0], 5), round(proj[1], 5))
        if edge_pt is not None:
            return edge_pt

        # 3. Optional snap grid
        if grid_divisions >= 2:
            gx = round(x * grid_divisions) / grid_divisions
            gy = round(y * grid_divisions) / grid_divisions
            if math.hypot(x - gx, y - gy) <= tolerance:
                return (round(gx, 5), round(gy, 5))

        # 4. Outer canvas edges
        if x < tolerance:
            x = 0.0
        elif 1.0 - x < tolerance:
            x = 1.0
        if y < tolerance:
            y = 0.0
        elif 1.0 - y < tolerance:
            y = 1.0
        return (round(x, 5), round(y, 5))

    def _renumber_section(self, section_label: str) -> None:
        sec_pieces = self.pieces_in_section(section_label)
        val = validate_fpp_section_sewing_order(
            [(p.piece_id, p.points) for p in sec_pieces],
            section_label=section_label,
        )
        if val.is_valid and val.valid_order:
            by_id = {p.piece_id: p for p in sec_pieces}
            for idx, pid in enumerate(val.valid_order, start=1):
                by_id[pid].piece_number = idx
        else:
            for idx, p in enumerate(sec_pieces, start=1):
                p.piece_number = idx

    def add_split_line(self, p1: Point, p2: Point) -> int:
        """Split every piece crossed by straight segment p1 -> p2; return count of splits."""
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-4:
            return 0
        new_pieces: list[FPPDesignerPiece] = []
        split_count = 0
        affected_sections: set[str] = set()
        next_id = self._next_id

        for piece in self.pieces:
            res = split_polygon_by_line(piece.points, p1, p2, require_segment_overlap=True)
            if res is None:
                new_pieces.append(piece)
                continue
            side_a, side_b = res
            split_count += 1
            affected_sections.add(piece.section_label)
            p_a = FPPDesignerPiece(
                piece_id=piece.piece_id,
                points=side_a,
                section_label=piece.section_label,
                piece_number=piece.piece_number,
                color_slot=piece.color_slot,
                fabric_name=piece.fabric_name,
            )
            p_b = FPPDesignerPiece(
                piece_id=next_id,
                points=side_b,
                section_label=piece.section_label,
                piece_number=piece.piece_number + 100,
                color_slot=piece.color_slot,
                fabric_name=piece.fabric_name,
            )
            next_id += 1
            new_pieces.extend([p_a, p_b])

        if split_count == 0:
            return 0

        self._push_undo()
        self.pieces = new_pieces
        self._next_id = next_id
        for sec_lbl in affected_sections:
            self._renumber_section(sec_lbl)
        return split_count

    def merge_pieces(self, id_a: int, id_b: int) -> bool:
        """Merge two adjacent pieces into one polygon."""
        if id_a == id_b:
            return False
        pa = next((p for p in self.pieces if p.piece_id == id_a), None)
        pb = next((p for p in self.pieces if p.piece_id == id_b), None)
        if pa is None or pb is None:
            return False
        merged_pts = merge_adjacent_polygons(pa.points, pb.points)
        if merged_pts is None:
            return False
        self._push_undo()
        affected = {pa.section_label, pb.section_label}
        pa.points = merged_pts
        self.pieces = [p for p in self.pieces if p.piece_id != id_b]
        for lbl in affected:
            self._renumber_section(lbl)
        return True

    def assign_section(
        self, piece_id: int, section_label: str, *, record_undo: bool = True
    ) -> bool:
        lbl = section_label.strip().upper() or "A"
        piece = next((p for p in self.pieces if p.piece_id == piece_id), None)
        if piece is None or piece.section_label == lbl:
            return False
        if record_undo:
            self._push_undo()
        old_lbl = piece.section_label
        piece.section_label = lbl
        piece.piece_number = 999
        self._renumber_section(old_lbl)
        self._renumber_section(lbl)
        return True

    def paint_piece(
        self,
        piece_id: int,
        *,
        color_slot: int,
        fabric_name: str = "",
        record_undo: bool = True,
    ) -> bool:
        piece = next((p for p in self.pieces if p.piece_id == piece_id), None)
        if piece is None:
            return False
        if piece.color_slot == color_slot and piece.fabric_name == fabric_name:
            return False
        if record_undo:
            self._push_undo()
        piece.color_slot = max(1, int(color_slot))
        piece.fabric_name = fabric_name
        return True

    def validate_all_sections(self) -> dict[str, FPPSectionValidation]:
        results: dict[str, FPPSectionValidation] = {}
        for lbl in self.section_labels():
            sec_pieces = self.pieces_in_section(lbl)
            results[lbl] = validate_fpp_section_sewing_order(
                [(p.piece_id, p.points) for p in sec_pieces],
                section_label=lbl,
            )
        return results

    def auto_number_all_sections(self) -> dict[str, FPPSectionValidation]:
        self._push_undo()
        for lbl in self.section_labels():
            self._renumber_section(lbl)
        return self.validate_all_sections()

    def to_pattern(self) -> FPPPattern:
        sections: list[FPPSection] = []
        for idx, lbl in enumerate(self.section_labels(), start=1):
            sec_pieces = self.pieces_in_section(lbl)
            fpp_pieces = [
                FPPPiece(
                    piece_number=i,
                    points=list(p.points),
                    color_slot=p.color_slot,
                    fabric_id=p.fabric_name or None,
                )
                for i, p in enumerate(sec_pieces, start=1)
            ]
            sections.append(
                FPPSection(
                    id=f"sec_{lbl.lower()}_{idx}",
                    label=lbl,
                    x_in=0.0,
                    y_in=0.0,
                    width_in=self.width_in,
                    height_in=self.height_in,
                    rotation_deg=0.0,
                    pieces=fpp_pieces,
                )
            )
        return FPPPattern(
            name=self.name.strip() or "Custom FPP Pattern",
            width_in=self.width_in,
            height_in=self.height_in,
            sections=sections,
            notes=self.notes.strip(),
        )


# ======================================================================
# Template & Geometry Helpers
# ======================================================================


def offset_polygon_outward(polygon: list[Point], offset_in: float) -> list[Point]:
    """Expand a simple polygon outward by offset_in inches (with miter clamping)."""
    if len(polygon) < 3 or offset_in <= 0:
        return list(polygon)

    pts = list(polygon)
    # Normalize to clockwise in Y-down coordinates (positive signed area)
    if polygon_signed_area(pts) < 0:
        pts.reverse()

    n = len(pts)
    offset_lines: list[tuple[Point, Point]] = []
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        length = math.hypot(dx, dy)
        if length <= 1e-9:
            continue
        # Outward unit normal for clockwise polygon in Y-down coordinates: (dy, -dx) / len
        nx = dy / length
        ny = -dx / length
        offset_lines.append(
            (
                (a[0] + nx * offset_in, a[1] + ny * offset_in),
                (b[0] + nx * offset_in, b[1] + ny * offset_in),
            )
        )

    m = len(offset_lines)
    if m < 3:
        return list(polygon)

    result: list[Point] = []
    miter_limit = offset_in * 4.0
    for i in range(m):
        p1, p2 = offset_lines[(i - 1) % m]
        p3, p4 = offset_lines[i]
        ax, ay = p2[0] - p1[0], p2[1] - p1[1]
        bx, by = p4[0] - p3[0], p4[1] - p3[1]
        denom = ax * by - ay * bx
        if abs(denom) <= 1e-9:
            result.append(p3)
            continue
        t = ((p3[0] - p1[0]) * by - (p3[1] - p1[1]) * bx) / denom
        ix = p1[0] + t * ax
        iy = p1[1] + t * ay
        orig = pts[i % len(pts)]
        if math.hypot(ix - orig[0], iy - orig[1]) > miter_limit:
            result.append(p2)
            result.append(p3)
        else:
            result.append((ix, iy))
    return result


def fpp_section_from_block(
    block: Block,
    *,
    section_id: str = "sec_1",
    label: str = "A",
    x_in: float = 0.0,
    y_in: float = 0.0,
    width_in: float = 12.0,
    height_in: float = 12.0,
    rotation_deg: float = 0.0,
    slot_fabrics: dict[int, str] | None = None,
) -> FPPSection:
    """Convert any reusable Block into a numbered FPPSection ordered from center outward."""
    slots = slot_fabrics or {}
    ordered_patches = sorted(
        block.patches,
        key=lambda p: (
            round(
                math.hypot(
                    polygon_interior_point(p.points)[0] - 0.5,
                    polygon_interior_point(p.points)[1] - 0.5,
                ),
                4,
            ),
            p.patch_index,
        ),
    )
    pieces = [
        FPPPiece(
            piece_number=idx + 1,
            points=list(patch.points),
            color_slot=patch.color_slot,
            fabric_id=slots.get(patch.color_slot),
        )
        for idx, patch in enumerate(ordered_patches)
    ]
    return FPPSection(
        id=section_id,
        label=label,
        x_in=x_in,
        y_in=y_in,
        width_in=width_in,
        height_in=height_in,
        rotation_deg=rotation_deg,
        pieces=pieces,
    )


def world_fpp_piece_polygons(section: FPPSection) -> list[tuple[FPPPiece, list[Point]]]:
    """Map every FPPPiece in a section into quilt-inch world coordinates."""
    quad = section.section_quad_in()
    result: list[tuple[FPPPiece, list[Point]]] = []
    for piece in sorted(section.pieces, key=lambda p: p.piece_number):
        pts = map_patch_to_cell(piece.points, quad)
        if len(pts) >= 3:
            result.append((piece, pts))
    return result


def swap_fpp_piece_order(section: FPPSection, piece_num_a: int, piece_num_b: int) -> bool:
    """Swap sewing-order piece_number between two pieces in an FPPSection."""
    if piece_num_a == piece_num_b:
        return False
    pa = section.get_piece(piece_num_a)
    pb = section.get_piece(piece_num_b)
    pa.piece_number, pb.piece_number = pb.piece_number, pa.piece_number
    section.pieces.sort(key=lambda p: p.piece_number)
    return True


def convex_hull_polygon(points: Sequence[Point]) -> list[Point]:
    """Compute the clean clockwise (Y-down) convex hull polygon of 2D points."""
    uniq = sorted({(round(float(p[0]), 6), round(float(p[1]), 6)) for p in points})
    if len(uniq) < 3:
        return list(uniq)

    def _cross(o: Point, a: Point, b: Point) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[Point] = []
    for p in uniq:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 1e-9:
            lower.pop()
        lower.append(p)
    upper: list[Point] = []
    for p in reversed(uniq):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 1e-9:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    cleaned = _clean_polygon(hull)
    if len(cleaned) < 4:
        return cleaned
    # Scale-invariant collinearity simplification (drops <0.1° rounding kinks on long edges)
    simplified: list[Point] = []
    n = len(cleaned)
    for i in range(n):
        a = cleaned[(i - 1) % n]
        b = cleaned[i]
        c = cleaned[(i + 1) % n]
        abx, aby = b[0] - a[0], b[1] - a[1]
        bcx, bcy = c[0] - b[0], c[1] - b[1]
        lab = math.hypot(abx, aby)
        lbc = math.hypot(bcx, bcy)
        if lab > 1e-9 and lbc > 1e-9:
            sin_ang = abs(abx * bcy - aby * bcx) / (lab * lbc)
            dot = abx * bcx + aby * bcy
            if sin_ang < 2e-3 and dot > 0:
                continue
        simplified.append(b)
    return simplified if len(simplified) >= 3 else cleaned


def build_fpp_template(
    section: FPPSection,
    *,
    seam_allowance_in: float = 0.25,
    mirror: bool = True,
) -> FPPTemplateGeometry:
    """Build a 1:1 printable FPP template (mirrored by default) with seam-allowance cut outline.

    Automatically computes a tight polygonal boundary (exact convex hull for irregular organic
    sections, exact rectangle for rectangular sections) so triangular and trapezoidal sections
    print with true angled 1/4" seam allowances without blank margin waste.
    """
    sa = max(0.0, float(seam_allowance_in))
    full_w = section.width_in
    full_h = section.height_in

    if section.pieces:
        raw_pts = [
            (((1.0 - u) if mirror else u) * full_w, v * full_h)
            for piece in section.pieces
            for (u, v) in piece.points
        ]
        min_x = min(pt[0] for pt in raw_pts)
        max_x = max(pt[0] for pt in raw_pts)
        min_y = min(pt[1] for pt in raw_pts)
        max_y = max(pt[1] for pt in raw_pts)
        w = max(0.25, max_x - min_x)
        h = max(0.25, max_y - min_y)
        shifted_raw = [(sa + pt[0] - min_x, sa + pt[1] - min_y) for pt in raw_pts]
        hull = convex_hull_polygon(shifted_raw)
    else:
        min_x = 0.0
        min_y = 0.0
        w = full_w
        h = full_h
        hull = []

    finished_outline: list[Point] = (
        hull
        if len(hull) >= 3
        else [
            (sa, sa),
            (sa + w, sa),
            (sa + w, sa + h),
            (sa, sa + h),
        ]
    )
    cut_outline = offset_polygon_outward(finished_outline, sa)

    # Shift if any acute angled miter protrudes past x=0 or y=0 so nothing clips on PDF tiles
    shift_x = -min(0.0, min(pt[0] for pt in cut_outline)) if cut_outline else 0.0
    shift_y = -min(0.0, min(pt[1] for pt in cut_outline)) if cut_outline else 0.0
    if shift_x > 1e-6 or shift_y > 1e-6:
        finished_outline = [(pt[0] + shift_x, pt[1] + shift_y) for pt in finished_outline]
        cut_outline = [(pt[0] + shift_x, pt[1] + shift_y) for pt in cut_outline]

    template_pieces: list[FPPTemplatePiece] = []
    for piece in sorted(section.pieces, key=lambda p: p.piece_number):
        pts_in: list[Point] = []
        for u, v in piece.points:
            mu = (1.0 - u) if mirror else u
            pts_in.append((sa + shift_x + mu * full_w - min_x, sa + shift_y + v * full_h - min_y))
        if polygon_signed_area(pts_in) < 0:
            pts_in.reverse()
        label_pos = polygon_interior_point(pts_in)
        template_pieces.append(
            FPPTemplatePiece(
                piece_number=piece.piece_number,
                label=section.piece_display_label(piece),
                points_in=pts_in,
                label_pos_in=label_pos,
                color_slot=piece.color_slot,
                fabric_id=piece.fabric_id,
            )
        )

    tmpl_w = max(w + 2.0 * sa, max((pt[0] for pt in cut_outline), default=w + 2.0 * sa))
    tmpl_h = max(h + 2.0 * sa, max((pt[1] for pt in cut_outline), default=h + 2.0 * sa))

    return FPPTemplateGeometry(
        section_id=section.id,
        section_label=section.label,
        mirrored=mirror,
        seam_allowance_in=sa,
        width_in=tmpl_w,
        height_in=tmpl_h,
        pieces=template_pieces,
        finished_outline_in=finished_outline,
        cut_outline_in=cut_outline,
    )
