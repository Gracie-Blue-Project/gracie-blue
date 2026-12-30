"""Smart rotary cutting & multi-unit speed-piecing recommendations.

Detects common quilting sub-units across placed blocks and recommends exact
rotary-cutting shortcuts instead of individual bias triangles:
- 2-at-a-time HSTs (with Magic 8 alternative when count >= 8)
- 4-at-a-time No-Waste Flying Geese
- Hourglass / 2-color QST pairs
- WOF Strip-Set piecing for parallel-strip blocks (e.g. Rail Fence)
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from gracie_blue.geometry.grid import create_grid_geometry, map_patch_to_cell
from gracie_blue.models import (
    Block,
    Fabric,
    FreeformLayer,
    GridLayer,
    Point,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations.recolor import (
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
)

RotarySubcutUnitKind = Literal["hst_2up", "qst_4up", "flying_geese_4up", "strip_set"]


@dataclass(frozen=True)
class RotarySubcutRecommendation:
    """Single grouped rotary-cutting shortcut recommendation across the quilt."""

    unit_kind: RotarySubcutUnitKind
    title: str
    block_names: tuple[str, ...]
    yield_count: int
    batches_needed: int
    total_yield: int
    # (fabric_id, fabric_name, color_hex, cut_count, cut_size_label)
    fabric_cuts: tuple[tuple[str, str, str, int, str], ...]
    trim_to_label: str
    instruction: str
    magic_8_note: str = ""


def _ceil_eighth(val: float) -> float:
    return math.ceil((float(val) - 1e-9) * 8.0) / 8.0


def _format_fraction_in(val: float) -> str:
    """Format an inch measurement rounded to 1/8\" cleanly (e.g. 4 7/8\", 5 1/4\", 4 1/2\")."""
    eighths = round(float(val) * 8.0)
    whole, rem = divmod(eighths, 8)
    if rem == 0:
        return f'{whole}"'
    g = math.gcd(rem, 8)
    num, den = rem // g, 8 // g
    if whole == 0:
        return f'{num}/{den}"'
    return f'{whole} {num}/{den}"'


def _poly_bbox(pts: Sequence[Point]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _poly_area(pts: Sequence[Point]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) * 0.5


def _edge_lengths(pts: Sequence[Point]) -> list[float]:
    n = len(pts)
    return [
        math.hypot(pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1])
        for i in range(n)
    ]


def _shares_edge(
    pts_a: Sequence[Point], pts_b: Sequence[Point], *, tol: float = 0.06
) -> tuple[Point, Point] | None:
    na, nb = len(pts_a), len(pts_b)
    for i in range(na):
        a1, a2 = pts_a[i], pts_a[(i + 1) % na]
        if math.hypot(a2[0] - a1[0], a2[1] - a1[1]) <= tol:
            continue
        for j in range(nb):
            b1, b2 = pts_b[j], pts_b[(j + 1) % nb]
            same = math.hypot(a1[0] - b1[0], a1[1] - b1[1]) <= tol and (
                math.hypot(a2[0] - b2[0], a2[1] - b2[1]) <= tol
            )
            rev = math.hypot(a1[0] - b2[0], a1[1] - b2[1]) <= tol and (
                math.hypot(a2[0] - b1[0], a2[1] - b1[1]) <= tol
            )
            if same or rev:
                return (a1, a2)
    return None


def _is_right_isosceles(pts: Sequence[Point], *, tol: float = 0.08) -> float | None:
    """Return leg length if ``pts`` is a right-isosceles triangle, else None."""
    if len(pts) != 3:
        return None
    lens = sorted(_edge_lengths(pts))
    if lens[0] <= 0.15:
        return None
    if abs(lens[1] - lens[0]) / lens[0] > tol:
        return None
    if abs(lens[2] - lens[0] * math.sqrt(2.0)) / lens[0] > tol:
        return None
    return (lens[0] + lens[1]) * 0.5


def _is_isosceles_fg_goose(
    pts: Sequence[Point], *, tol: float = 0.08
) -> tuple[float, float] | None:
    """Return ``(width, height)`` if ``pts`` is a 2:1 Flying Geese center triangle."""
    if len(pts) != 3:
        return None
    x0, y0, x1, y1 = _poly_bbox(pts)
    w, h = x1 - x0, y1 - y0
    if w <= 0.25 or h <= 0.25:
        return None
    # Horizontal or vertical 2:1 rectangle
    if w > h:
        if abs((w / h) - 2.0) > tol * 2.5:
            return None
        area = _poly_area(pts)
        if abs(area - 0.5 * w * h) / (0.5 * w * h) > tol:
            return None
        # Longest side must match w
        if abs(max(_edge_lengths(pts)) - w) / w > tol:
            return None
        return (w, h)
    if abs((h / w) - 2.0) > tol * 2.5:
        return None
    area = _poly_area(pts)
    if abs(area - 0.5 * w * h) / (0.5 * w * h) > tol:
        return None
    if abs(max(_edge_lengths(pts)) - h) / h > tol:
        return None
    return (h, w)


def _is_axis_aligned_rect(pts: Sequence[Point], *, tol: float = 0.04) -> tuple[float, float] | None:
    if len(pts) != 4:
        return None
    x0, y0, x1, y1 = _poly_bbox(pts)
    w, h = x1 - x0, y1 - y0
    if w <= 0.2 or h <= 0.2:
        return None
    area = _poly_area(pts)
    if abs(area - w * h) / (w * h) > tol:
        return None
    return (w, h)


def _fab_info(doc: QuiltDocument, fid: str) -> tuple[str, str, str]:
    fab: Fabric | None = doc.fabrics.get(fid)
    if fab is None:
        return (fid, fid, "#E5E7EB")
    return (fid, fab.name, fab.color_hex)


def _detect_strip_set_signature(
    patches: list[tuple[int, list[Point], str]],
) -> tuple[float, float, tuple[str, ...]] | None:
    """Detect a pure parallel-strip block (K >= 3 equal-length strips)."""
    if len(patches) < 3:
        return None
    rects: list[tuple[float, float, float, float, str]] = []
    for _idx, pts, fid in patches:
        r = _is_axis_aligned_rect(pts)
        if r is None:
            return None
        x0, y0, x1, y1 = _poly_bbox(pts)
        rects.append((x0, y0, x1, y1, fid))

    # Check horizontal bands (same width, stacked in Y)
    widths = [r[2] - r[0] for r in rects]
    heights = [r[3] - r[1] for r in rects]
    if max(widths) - min(widths) <= 0.08:
        ordered = sorted(rects, key=lambda r: r[1])
        seg_len = sum(widths) / len(widths)
        strip_w = sum(heights) / len(heights)
        if max(heights) - min(heights) <= 0.08 and seg_len >= strip_w * 1.4:
            return (seg_len, strip_w, tuple(r[4] for r in ordered))

    # Check vertical bands (same height, stacked in X)
    if max(heights) - min(heights) <= 0.08:
        ordered = sorted(rects, key=lambda r: r[0])
        seg_len = sum(heights) / len(heights)
        strip_w = sum(widths) / len(widths)
        if max(widths) - min(widths) <= 0.08 and seg_len >= strip_w * 1.4:
            return (seg_len, strip_w, tuple(r[4] for r in ordered))

    return None


def _analyze_block_patches(
    block_name: str,
    patches: list[tuple[int, list[Point], str]],
    fg_counts: dict[tuple[float, float, str, str], list[str]],
    qst_counts: dict[tuple[float, str, str], list[str]],
    hst_counts: dict[tuple[float, str, str], list[str]],
    strip_counts: dict[tuple[float, float, tuple[str, ...]], list[str]],
) -> None:
    """Inspect a single placed block's world-scale patches and record matched subunits."""
    # 0. Check pure parallel-strip block (e.g. Rail Fence) first
    strip_sig = _detect_strip_set_signature(patches)
    if strip_sig is not None:
        seg_len, strip_w, fids = strip_sig
        strip_counts[(round(seg_len, 2), round(strip_w, 2), fids)].append(block_name)
        return

    consumed: set[int] = set()
    by_idx = {idx: (pts, fid) for idx, pts, fid in patches}

    # 1. Detect 4-at-a-Time No-Waste Flying Geese (1 goose tri + 2 corner right tris = 2:1 rect)
    for idx_g, pts_g, fid_g in patches:
        if idx_g in consumed:
            continue
        goose_wh = _is_isosceles_fg_goose(pts_g)
        if goose_wh is None:
            continue
        gw, gh = goose_wh
        if _poly_area(pts_g) <= 0.1:
            continue
        gx0, gy0, gx1, gy1 = _poly_bbox(pts_g)
        # Find two unconsumed sky triangles of half area inside the same bbox
        sky_matches: list[tuple[int, str]] = []
        for idx_s, pts_s, fid_s in patches:
            if idx_s == idx_g or idx_s in consumed or fid_s == fid_g:
                continue
            if len(pts_s) != 3:
                continue
            if _shares_edge(pts_g, pts_s) is None:
                continue
            sx0, sy0, sx1, sy1 = _poly_bbox(pts_s)
            if (
                sx0 >= gx0 - 0.08
                and sy0 >= gy0 - 0.08
                and sx1 <= gx1 + 0.08
                and sy1 <= gy1 + 0.08
            ):
                if abs(_poly_area(pts_s) - 0.5 * _poly_area(pts_g)) / _poly_area(pts_g) <= 0.12:
                    sky_matches.append((idx_s, fid_s))
        if len(sky_matches) == 2 and sky_matches[0][1] == sky_matches[1][1]:
            fid_sky = sky_matches[0][1]
            consumed.add(idx_g)
            consumed.add(sky_matches[0][0])
            consumed.add(sky_matches[1][0])
            fg_counts[(round(gw, 2), round(gh, 2), fid_g, fid_sky)].append(block_name)

    # 2. Detect 4-triangle square QST / Hourglass subunits meeting at a shared center point
    rem_tris = [
        (idx, pts, fid)
        for idx, pts, fid in patches
        if idx not in consumed and len(pts) == 3
    ]
    center_buckets: dict[tuple[int, int], list[tuple[int, list[Point], str]]] = defaultdict(list)
    for idx, pts, fid in rem_tris:
        for v in pts:
            center_buckets[(round(v[0] * 10.0), round(v[1] * 10.0))].append((idx, pts, fid))

    for group in center_buckets.values():
        group_live = [g for g in group if g[0] not in consumed]
        if len(group_live) != 4:
            continue
        all_pts = [p for _, pts, _ in group_live for p in pts]
        x0, y0, x1, y1 = _poly_bbox(all_pts)
        bw, bh = x1 - x0, y1 - y0
        if bw <= 0.4 or bh <= 0.4 or abs(bw - bh) / max(bw, bh) > 0.08:
            continue
        total_area = sum(_poly_area(pts) for _, pts, _ in group_live)
        if abs(total_area - bw * bh) / (bw * bh) > 0.10:
            continue
        # Require equal triangle areas (all 4 quarter-square triangles)
        areas = [_poly_area(pts) for _, pts, _ in group_live]
        if max(areas) - min(areas) > 0.12 * max(areas):
            continue
        fids = [fid for _, _, fid in group_live]
        uniq = sorted(set(fids))
        if len(uniq) == 2 and fids.count(uniq[0]) == 2 and fids.count(uniq[1]) == 2:
            # Verify opposite triangles match (hourglass) rather than adjacent halves
            cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
            side_fids: dict[str, str] = {}
            for _idx, pts, fid in group_live:
                mx = sum(p[0] for p in pts) / 3.0
                my = sum(p[1] for p in pts) / 3.0
                if abs(mx - cx) >= abs(my - cy):
                    key = "R" if mx > cx else "L"
                else:
                    key = "B" if my > cy else "T"
                side_fids[key] = fid
            if (
                len(side_fids) == 4
                and side_fids["L"] == side_fids["R"]
                and side_fids["T"] == side_fids["B"]
            ):
                side = (bw + bh) * 0.5
                for idx, _, _ in group_live:
                    consumed.add(idx)
                qst_counts[(round(side, 2), uniq[0], uniq[1])].append(block_name)

    # 3. Detect remaining 2-at-a-Time HST pairs (congruent right-isosceles triangles)
    iso_tris: list[tuple[int, float, list[Point], str]] = []
    for idx, pts, fid in patches:
        if idx in consumed:
            continue
        leg = _is_right_isosceles(pts)
        if leg is not None:
            iso_tris.append((idx, leg, pts, fid))

    for i, (idx_a, leg_a, pts_a, fid_a) in enumerate(iso_tris):
        if idx_a in consumed:
            continue
        for idx_b, leg_b, pts_b, fid_b in iso_tris[i + 1 :]:
            if idx_b in consumed or fid_a == fid_b:
                continue
            if abs(leg_a - leg_b) / max(leg_a, leg_b) > 0.08:
                continue
            shared = _shares_edge(pts_a, pts_b)
            if shared is None:
                continue
            # Shared edge must be the hypotenuse (longest side ≈ leg * sqrt(2))
            sh_len = math.hypot(shared[1][0] - shared[0][0], shared[1][1] - shared[0][1])
            hyp_exp = ((leg_a + leg_b) * 0.5) * math.sqrt(2.0)
            if abs(sh_len - hyp_exp) / hyp_exp > 0.10:
                continue
            side = (leg_a + leg_b) * 0.5
            consumed.add(idx_a)
            consumed.add(idx_b)
            fa, fb = sorted((fid_a, fid_b))
            hst_counts[(round(side, 2), fa, fb)].append(block_name)
            break

    _ = by_idx  # silence unused helper ref if refactored


def analyze_rotary_subcuts(
    doc: QuiltDocument,
    *,
    include_hidden: bool = False,
) -> list[RotarySubcutRecommendation]:
    """Scan placed blocks across ``doc`` and return grouped rotary speed-piecing shortcuts."""
    sa = max(0.0, float(doc.seam_allowance_in))
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)

    fg_counts: dict[tuple[float, float, str, str], list[str]] = defaultdict(list)
    qst_counts: dict[tuple[float, str, str], list[str]] = defaultdict(list)
    hst_counts: dict[tuple[float, str, str], list[str]] = defaultdict(list)
    strip_counts: dict[tuple[float, float, tuple[str, ...]], list[str]] = defaultdict(list)

    def _collect_block(
        blk: Block,
        poly: list[Point],
        *,
        rot_deg: int,
        flip_h: bool,
        flip_v: bool,
        fab_resolver,
    ) -> None:
        mapped: list[tuple[int, list[Point], str]] = []
        for patch in blk.patches:
            fid = fab_resolver(patch.patch_index)
            if not fid:
                continue
            pts = map_patch_to_cell(
                patch.points,
                poly,
                rotation_deg=rot_deg,
                flip_h=flip_h,
                flip_v=flip_v,
                geometry_family=blk.geometry_family,
            )
            if len(pts) >= 3:
                mapped.append((patch.patch_index, pts, fid))
        if mapped:
            _analyze_block_patches(
                blk.name, mapped, fg_counts, qst_counts, hst_counts, strip_counts
            )

    for layer in doc.layers:
        if not include_hidden and not layer.visible:
            continue
        if isinstance(layer, GridLayer):
            geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
            for cell_key, placement in layer.cells.items():
                blk = doc.blocks.get(placement.block_key)
                if blk is None or blk.is_fpp:
                    continue
                if cell_key not in geom.all_cell_keys():
                    continue
                poly = (
                    geom.unclipped_cell_polygon(cell_key)
                    if hasattr(geom, "unclipped_cell_polygon")
                    else geom.cell_polygon(cell_key)
                )
                if len(poly) != 4:
                    continue
                _collect_block(
                    blk,
                    poly,
                    rot_deg=placement.rotation_deg,
                    flip_h=placement.flip_h,
                    flip_v=placement.flip_v,
                    fab_resolver=lambda pi, lyr=layer, ck=cell_key: resolve_patch_fabric(
                        doc, lyr, ck, pi
                    ),
                )
            for fb in layer.modular_blocks:
                blk = doc.blocks.get(fb.block_key)
                if blk is None or blk.is_fpp:
                    continue
                _collect_block(
                    blk,
                    fb.cell_polygon(),
                    rot_deg=0,
                    flip_h=fb.flip_h,
                    flip_v=fb.flip_v,
                    fab_resolver=lambda pi, b_obj=fb: resolve_floating_patch_fabric(
                        doc, b_obj, pi
                    ),
                )
        elif isinstance(layer, FreeformLayer):
            for fb in layer.blocks:
                blk = doc.blocks.get(fb.block_key)
                if blk is None or blk.is_fpp:
                    continue
                _collect_block(
                    blk,
                    fb.cell_polygon(),
                    rot_deg=0,
                    flip_h=fb.flip_h,
                    flip_v=fb.flip_v,
                    fab_resolver=lambda pi, b_obj=fb: resolve_floating_patch_fabric(
                        doc, b_obj, pi
                    ),
                )

    recs: list[RotarySubcutRecommendation] = []

    # 1. Flying Geese (4-at-a-Time No-Waste)
    for (gw, gh, fid_goose, fid_sky), names in sorted(fg_counts.items()):
        count = len(names)
        batches = math.ceil(count / 4)
        total_yield = batches * 4
        lg_cut = _ceil_eighth(gw + 5.0 * sa)
        sm_cut = _ceil_eighth(gh + 3.5 * sa)
        trim_w = _ceil_eighth(gw + 2.0 * sa)
        trim_h = _ceil_eighth(gh + 2.0 * sa)
        g_info = _fab_info(doc, fid_goose)
        s_info = _fab_info(doc, fid_sky)
        recs.append(
            RotarySubcutRecommendation(
                unit_kind="flying_geese_4up",
                title=f"4-at-a-Time Flying Geese ({_format_fraction_in(gw)} × "
                f"{_format_fraction_in(gh)} fin.)",
                block_names=tuple(sorted(set(names))),
                yield_count=count,
                batches_needed=batches,
                total_yield=total_yield,
                fabric_cuts=(
                    (g_info[0], g_info[1], g_info[2], batches, _format_fraction_in(lg_cut)),
                    (s_info[0], s_info[1], s_info[2], batches * 4, _format_fraction_in(sm_cut)),
                ),
                trim_to_label=f"{_format_fraction_in(trim_w)} × {_format_fraction_in(trim_h)}",
                instruction=(
                    f"Cut {batches} large {g_info[1]} square(s) at {_format_fraction_in(lg_cut)} "
                    f"and {batches * 4} small {s_info[1]} square(s) at "
                    f"{_format_fraction_in(sm_cut)}. Use No-Waste 4-at-a-time method → "
                    f"{total_yield} geese; trim to "
                    f"{_format_fraction_in(trim_w)} × {_format_fraction_in(trim_h)}."
                ),
            )
        )

    # 2. Hourglass / QST (2-up per square pair)
    for (side, fid_a, fid_b), names in sorted(qst_counts.items()):
        count = len(names)
        batches = math.ceil(count / 2)
        total_yield = batches * 2
        cut_sq = _ceil_eighth(side + 5.0 * sa)
        trim_sq = _ceil_eighth(side + 2.0 * sa)
        a_info = _fab_info(doc, fid_a)
        b_info = _fab_info(doc, fid_b)
        recs.append(
            RotarySubcutRecommendation(
                unit_kind="qst_4up",
                title=f"Hourglass / QST ({_format_fraction_in(side)} fin.)",
                block_names=tuple(sorted(set(names))),
                yield_count=count,
                batches_needed=batches,
                total_yield=total_yield,
                fabric_cuts=(
                    (a_info[0], a_info[1], a_info[2], batches, _format_fraction_in(cut_sq)),
                    (b_info[0], b_info[1], b_info[2], batches, _format_fraction_in(cut_sq)),
                ),
                trim_to_label=f"{_format_fraction_in(trim_sq)} sq.",
                instruction=(
                    f"Cut {batches} {a_info[1]} and {batches} {b_info[1]} square(s) at "
                    f"{_format_fraction_in(cut_sq)}. Make 2 HSTs per pair, align RST "
                    f"perpendicular, sew ¼\" on both sides of diagonal & cut → "
                    f"{total_yield} Hourglass units; trim to {_format_fraction_in(trim_sq)} sq."
                ),
            )
        )

    # 3. 2-at-a-Time HST (plus Magic 8 alternative when count >= 8)
    for (side, fid_a, fid_b), names in sorted(hst_counts.items()):
        count = len(names)
        batches = math.ceil(count / 2)
        total_yield = batches * 2
        cut_sq = _ceil_eighth(side + 3.5 * sa)
        trim_sq = _ceil_eighth(side + 2.0 * sa)
        a_info = _fab_info(doc, fid_a)
        b_info = _fab_info(doc, fid_b)
        m8_note = ""
        if count >= 8:
            m8_batches = math.ceil(count / 8)
            m8_cut = _ceil_eighth(2.0 * side + 7.0 * sa)
            m8_note = (
                f"Magic 8-at-a-time: cut {m8_batches} pair(s) of "
                f"{_format_fraction_in(m8_cut)} squares → {m8_batches * 8} HSTs."
            )
        recs.append(
            RotarySubcutRecommendation(
                unit_kind="hst_2up",
                title=f"2-at-a-Time HST ({_format_fraction_in(side)} fin.)",
                block_names=tuple(sorted(set(names))),
                yield_count=count,
                batches_needed=batches,
                total_yield=total_yield,
                fabric_cuts=(
                    (a_info[0], a_info[1], a_info[2], batches, _format_fraction_in(cut_sq)),
                    (b_info[0], b_info[1], b_info[2], batches, _format_fraction_in(cut_sq)),
                ),
                trim_to_label=f"{_format_fraction_in(trim_sq)} sq.",
                instruction=(
                    f"Pair {batches} {a_info[1]} and {batches} {b_info[1]} square(s) cut at "
                    f"{_format_fraction_in(cut_sq)} RST, sew ¼\" on both sides of diagonal "
                    f"& cut → {total_yield} HSTs; trim to {_format_fraction_in(trim_sq)} sq."
                ),
                magic_8_note=m8_note,
            )
        )

    # 4. WOF Strip-Set Piecing (placed >= 4 times)
    for (seg_len, strip_w, fids), names in sorted(strip_counts.items()):
        count = len(names)
        if count < 4:
            continue
        cut_strip_w = _ceil_eighth(strip_w + 2.0 * sa)
        cut_seg = _ceil_eighth(seg_len + 2.0 * sa)
        usable_wof = min(
            (doc.fabrics[fid].width_in - 2.0 for fid in fids if fid in doc.fabrics),
            default=40.0,
        )
        segs_per_set = max(1, int(math.floor(max(1.0, usable_wof) / max(0.5, cut_seg))))
        sets_needed = math.ceil(count / segs_per_set)
        fab_counts: dict[str, int] = defaultdict(int)
        for fid in fids:
            fab_counts[fid] += sets_needed
        cuts = tuple(
            (
                _fab_info(doc, fid)[0],
                _fab_info(doc, fid)[1],
                _fab_info(doc, fid)[2],
                cnt,
                f'{_format_fraction_in(cut_strip_w)} × WOF',
            )
            for fid, cnt in fab_counts.items()
        )
        recs.append(
            RotarySubcutRecommendation(
                unit_kind="strip_set",
                title=f"WOF Strip-Set ({len(fids)}-strip, {_format_fraction_in(seg_len)} seg.)",
                block_names=tuple(sorted(set(names))),
                yield_count=count,
                batches_needed=sets_needed,
                total_yield=sets_needed * segs_per_set,
                fabric_cuts=cuts,
                trim_to_label=f"Sub-cut {_format_fraction_in(cut_seg)} wide",
                instruction=(
                    f"Sew {sets_needed} WOF strip-set(s) of {len(fids)} strips cut at "
                    f"{_format_fraction_in(cut_strip_w)} × WOF, press, then cross-cut "
                    f"{count} segment(s) at {_format_fraction_in(cut_seg)} "
                    f"({segs_per_set} segments per strip-set)."
                ),
            )
        )

    return recs


def format_rotary_subcuts_text(recs: Sequence[RotarySubcutRecommendation]) -> str:
    """Format rotary sub-cut recommendations as readable plain text for summaries/clipboard."""
    if not recs:
        return ""
    lines = ["", "Smart Rotary Sub-Cut & Speed-Piecing Shortcuts:"]
    for rec in recs:
        lines.append(
            f"  • {rec.title} — Need {rec.yield_count} (makes {rec.total_yield}): "
            f"{rec.instruction}"
        )
        if rec.magic_8_note:
            lines.append(f"      ↳ {rec.magic_8_note}")
    return "\n".join(lines)
