from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from gracie_blue.geometry.block_builder import polygon_interior_point, polygon_signed_area
from gracie_blue.geometry.fpp import (
    auto_number_fpp_section,
    convex_hull_polygon,
    split_polygon_by_line,
    validate_fpp_section_sewing_order,
)
from gracie_blue.models import (
    Fabric,
    FPPPattern,
    FPPPiece,
    FPPSection,
    Point,
)
from gracie_blue.operations.photo_quilt.common import (
    FPPSectionLayout,
    FPPSectionMode,
    PhotoFitMode,
    PhotoFPPResult,
    _load_and_prepare_image,
    _nearest_palette_idx,
    _select_best_fabric_subset,
)

# ======================================================================
# Stage 2: Zero-Y-Seam BSP Photo-to-FPP Vectorizer
# ======================================================================


@dataclass
class _BSPLeaf:
    polygon: list[Point]
    pixels: list[tuple[float, float, float, float, float]]  # (u, v, r, g, b)
    sse: float
    mean_rgb: tuple[float, float, float]


@dataclass
class _MacroBSPNode:
    """Binary tree node representing an organic straight-line macro section decomposition."""

    leaf: _BSPLeaf
    left: _MacroBSPNode | None = None
    right: _MacroBSPNode | None = None
    label: str = ""

    @property
    def is_leaf(self) -> bool:
        return self.left is None and self.right is None


_ORGANIC_ANGLES: tuple[float, ...] = (
    0.0,
    15.0,
    30.0,
    45.0,
    60.0,
    75.0,
    90.0,
    105.0,
    120.0,
    135.0,
    150.0,
    165.0,
)
_GRID_ANGLES: tuple[float, ...] = (0.0, 22.5, 45.0, 67.5, 90.0, 112.5, 135.0, 157.5)


def _compute_leaf_stats(
    pixels: list[tuple[float, float, float, float, float]],
) -> tuple[float, tuple[float, float, float]]:
    n = len(pixels)
    if n == 0:
        return (0.0, (200.0, 200.0, 200.0))
    sr = sum(p[2] for p in pixels)
    sg = sum(p[3] for p in pixels)
    sb = sum(p[4] for p in pixels)
    mr, mg, mb = sr / n, sg / n, sb / n
    sse = sum(
        (p[2] - mr) ** 2 + (p[3] - mg) ** 2 + (p[4] - mb) ** 2
        for p in pixels
    )
    return (sse, (mr, mg, mb))


def section_index_to_label(index: int) -> str:
    """Convert 0-based section index to A..Z, AA..AZ, BA..BL (supports 64+ subsections)."""
    idx = max(0, int(index))
    chars: list[str] = []
    while True:
        chars.append(chr(ord("A") + (idx % 26)))
        idx = idx // 26 - 1
        if idx < 0:
            break
    return "".join(reversed(chars))


def _resolve_section_grid(
    layout: FPPSectionLayout,
    section_cols: int | None,
    section_rows: int | None,
) -> tuple[int, int]:
    if section_cols is not None and section_rows is not None:
        return (max(1, min(8, int(section_cols))), max(1, min(8, int(section_rows))))
    if layout == "2v":
        return (2, 1)
    if layout == "2h":
        return (1, 2)
    if layout == "4":
        return (2, 2)
    return (1, 1)


def _polygon_is_sewable(
    polygon: list[Point],
    *,
    width_in: float,
    height_in: float,
    min_piece_in: float,
) -> bool:
    """Return True if a normalized polygon is physically large & thick enough to FPP sew."""
    if len(polygon) < 3:
        return False
    pts_in = [(u * width_in, v * height_in) for (u, v) in polygon]
    area_sq_in = abs(polygon_signed_area(pts_in))
    min_area_sq_in = (min_piece_in * min_piece_in) * 0.45
    if area_sq_in < min_area_sq_in:
        return False
    n = len(pts_in)
    longest_edge = 0.0
    for i in range(n):
        a = pts_in[i]
        b = pts_in[(i + 1) % n]
        longest_edge = max(longest_edge, math.hypot(b[0] - a[0], b[1] - a[1]))
    if longest_edge <= 1e-5:
        return False
    # Altitude perpendicular to longest edge prevents unsewable hair-thin slivers
    min_altitude_in = (2.0 * area_sq_in) / longest_edge
    return min_altitude_in >= min_piece_in * 0.48


def _best_bsp_split_for_leaf(
    leaf: _BSPLeaf,
    *,
    width_in: float,
    height_in: float,
    min_piece_in: float = 0.75,
    min_pixels: int = 6,
    angles: tuple[float, ...] = _GRID_ANGLES,
) -> tuple[_BSPLeaf, _BSPLeaf] | None:
    """Find the single straight cut line across leaf.polygon that minimizes color SSE."""
    if len(leaf.pixels) < min_pixels * 2:
        return None
    pts_in = [(u * width_in, v * height_in) for (u, v) in leaf.polygon]
    if abs(polygon_signed_area(pts_in)) < (min_piece_in * min_piece_in) * 0.9:
        return None

    # Require meaningful color reduction per pixel so solid flat areas stay clean
    best_gain = max(60.0, len(leaf.pixels) * 18.0)
    best_line: tuple[Point, Point] | None = None

    for deg in angles:
        rad = math.radians(deg)
        nx, ny = math.cos(rad), math.sin(rad)
        tx, ty = -ny, nx  # Tangent along the cut line
        projs = [pt[0] * nx + pt[1] * ny for pt in leaf.polygon]
        lo, hi = min(projs), max(projs)
        span = hi - lo
        if span <= 1e-4:
            continue

        # Project all interior pixels once along this normal
        px_proj = [(p[0] * nx + p[1] * ny, p[2], p[3], p[4]) for p in leaf.pixels]
        for frac in (0.25, 0.375, 0.5, 0.625, 0.75):
            thresh = lo + span * frac
            n1 = n2 = 0
            r1 = g1 = b1 = 0.0
            r2 = g2 = b2 = 0.0
            r1_sq = g1_sq = b1_sq = 0.0
            r2_sq = g2_sq = b2_sq = 0.0
            for d_val, rr, gg, bb in px_proj:
                if d_val <= thresh:
                    n1 += 1
                    r1 += rr
                    g1 += gg
                    b1 += bb
                    r1_sq += rr * rr
                    g1_sq += gg * gg
                    b1_sq += bb * bb
                else:
                    n2 += 1
                    r2 += rr
                    g2 += gg
                    b2 += bb
                    r2_sq += rr * rr
                    g2_sq += gg * gg
                    b2_sq += bb * bb
            if n1 < min_pixels or n2 < min_pixels:
                continue
            sse1 = (r1_sq - (r1 * r1) / n1) + (g1_sq - (g1 * g1) / n1) + (b1_sq - (b1 * b1) / n1)
            sse2 = (r2_sq - (r2 * r2) / n2) + (g2_sq - (g2 * g2) / n2) + (b2_sq - (b2 * b2) / n2)
            gain = leaf.sse - (sse1 + sse2)
            if gain > best_gain:
                p0 = (nx * thresh, ny * thresh)
                cand_p1 = (p0[0] - tx * 2.0, p0[1] - ty * 2.0)
                cand_p2 = (p0[0] + tx * 2.0, p0[1] + ty * 2.0)
                best_gain = gain
                best_line = (cand_p1, cand_p2)

    if best_line is None:
        return None
    halves = split_polygon_by_line(
        leaf.polygon, best_line[0], best_line[1], require_segment_overlap=False
    )
    if halves is None:
        return None
    poly_a, poly_b = halves
    if not _polygon_is_sewable(
        poly_a, width_in=width_in, height_in=height_in, min_piece_in=min_piece_in
    ) or not _polygon_is_sewable(
        poly_b, width_in=width_in, height_in=height_in, min_piece_in=min_piece_in
    ):
        return None

    # Partition pixels cleanly into the two new convex polygons
    dx = best_line[1][0] - best_line[0][0]
    dy = best_line[1][1] - best_line[0][1]
    px_a: list[tuple[float, float, float, float, float]] = []
    px_b: list[tuple[float, float, float, float, float]] = []
    for p in leaf.pixels:
        side = dx * (p[1] - best_line[0][1]) - dy * (p[0] - best_line[0][0])
        if side >= 0.0:
            px_a.append(p)
        else:
            px_b.append(p)
    if not px_a or not px_b:
        return None
    sse_a, mean_a = _compute_leaf_stats(px_a)
    sse_b, mean_b = _compute_leaf_stats(px_b)
    return (
        _BSPLeaf(polygon=poly_a, pixels=px_a, sse=sse_a, mean_rgb=mean_a),
        _BSPLeaf(polygon=poly_b, pixels=px_b, sse=sse_b, mean_rgb=mean_b),
    )


def _build_organic_bsp_sections(
    all_pixels: list[tuple[float, float, float, float, float]],
    *,
    width_in: float,
    height_in: float,
    target_sections: int,
    min_sew_in: float,
) -> tuple[list[tuple[str, _BSPLeaf]], list[str]]:
    """Build an organic (non-grid) BSP tree of odd polygonal sections + zero-Y-seam join steps."""
    init_poly: list[Point] = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    init_sse, init_mean = _compute_leaf_stats(all_pixels)
    root = _MacroBSPNode(
        leaf=_BSPLeaf(polygon=init_poly, pixels=all_pixels, sse=init_sse, mean_rgb=init_mean)
    )
    leaves: list[_MacroBSPNode] = [root]
    exhausted: set[int] = set()
    # Keep each macro section slightly larger than min piece size so it stays cleanly sewable
    macro_min_in = max(min_sew_in * 1.15, 0.85)
    max_secs = max(1, min(64, int(target_sections)))

    while len(leaves) < max_secs:
        candidates = [
            (idx, node.leaf.sse)
            for idx, node in enumerate(leaves)
            if id(node) not in exhausted and node.leaf.sse > 160.0
        ]
        if not candidates:
            break
        best_idx = max(candidates, key=lambda pair: pair[1])[0]
        target_node = leaves[best_idx]
        split_res = _best_bsp_split_for_leaf(
            target_node.leaf,
            width_in=width_in,
            height_in=height_in,
            min_piece_in=macro_min_in,
            min_pixels=10,
            angles=_ORGANIC_ANGLES,
        )
        if split_res is None:
            exhausted.add(id(target_node))
            continue
        lf_a, lf_b = split_res
        left_child = _MacroBSPNode(leaf=lf_a)
        right_child = _MacroBSPNode(leaf=lf_b)
        target_node.left = left_child
        target_node.right = right_child
        leaves[best_idx] = left_child
        leaves.append(right_child)

    # Assign spatial top-to-bottom, left-to-right labels (A..Z, AA..BL)
    def _sort_key(node: _MacroBSPNode) -> tuple[int, float]:
        cx, cy = polygon_interior_point(node.leaf.polygon)
        return (round(cy * 6.0), cx)

    sorted_leaves = sorted(leaves, key=_sort_key)
    for idx, node in enumerate(sorted_leaves):
        node.label = section_index_to_label(idx)

    # Walk binary tree bottom-up to generate guaranteed zero-Y-seam straight-line join steps!
    join_steps: list[str] = []
    unit_counter = 0

    def _walk_join(node: _MacroBSPNode, *, is_root: bool) -> str:
        nonlocal unit_counter
        if node.is_leaf:
            return f"Section {node.label}"
        assert node.left is not None and node.right is not None
        left_name = _walk_join(node.left, is_root=False)
        right_name = _walk_join(node.right, is_root=False)
        if is_root:
            out_name = "Finished Quilt Top"
        else:
            unit_counter += 1
            out_name = f"Unit {unit_counter}"
        join_steps.append(
            f"Join {left_name} + {right_name} right-sides-together along their straight seam "
            f"→ {out_name}."
        )
        return out_name

    if len(sorted_leaves) > 1:
        _walk_join(root, is_root=True)

    return ([(node.label, node.leaf) for node in sorted_leaves], join_steps)


def generate_photo_fpp_pattern(
    source: Path | str | Image.Image,
    fabric_pool: Sequence[Fabric],
    *,
    name: str = "Photo FPP Pattern",
    width_in: float = 12.0,
    height_in: float = 12.0,
    section_mode: FPPSectionMode = "grid",
    target_sections: int = 12,
    section_layout: FPPSectionLayout = "2v",
    section_cols: int | None = None,
    section_rows: int | None = None,
    pieces_per_section: int | None = 12,
    min_piece_in: float = 0.75,
    max_fabrics: int = 12,
    match_by_value: bool = False,
    fit_mode: PhotoFitMode = "crop",
) -> PhotoFPPResult:
    """Vectorize a photo into a guaranteed zero-Y-seam straight-line multi-section FPPPattern.

    Supports two section styles:
      - ``section_mode="organic"``: Non-grid two-level BSP tree producing natural odd-shaped
        polygonal sections (triangles, trapezoids, pentagons, wedges up to 64 sections) with
        adaptive detail and exact tree-ordered zero-Y-seam assembly steps.
      - ``section_mode="grid"``: Regular subsection grid up to 8×8 = 64 sections (`A..BL`).
    """
    w_in = max(2.0, float(width_in))
    h_in = max(2.0, float(height_in))
    max_pcs = 64 if pieces_per_section is None else max(2, min(64, int(pieces_per_section)))
    min_sew_in = max(0.30, min(4.0, float(min_piece_in)))
    target_aspect = w_in / h_in

    img = _load_and_prepare_image(source, target_aspect=target_aspect, fit_mode=fit_mode)
    palette = _select_best_fabric_subset(
        img, fabric_pool, max_fabrics=max_fabrics, match_by_value=match_by_value
    )

    macro_sections: list[tuple[str, _BSPLeaf]] = []
    assembly_steps: list[str] = []

    if section_mode == "organic":
        t_secs = max(1, min(64, int(target_sections)))
        base_res = max(84, min(140, round(math.sqrt(t_secs) * 24)))
        if target_aspect >= 1.0:
            gw = base_res
            gh = max(40, round(base_res / target_aspect))
        else:
            gh = base_res
            gw = max(40, round(base_res * target_aspect))
        work_img = img.resize((gw, gh), Image.Resampling.BILINEAR)
        px_access = work_img.load()
        assert px_access is not None
        all_pixels: list[tuple[float, float, float, float, float]] = []
        for j in range(gh):
            v = (j + 0.5) / gh
            for i in range(gw):
                u = (i + 0.5) / gw
                r_v, g_v, b_v = px_access[i, j]
                all_pixels.append((u, v, float(r_v), float(g_v), float(b_v)))

        macro_sections, assembly_steps = _build_organic_bsp_sections(
            all_pixels,
            width_in=w_in,
            height_in=h_in,
            target_sections=t_secs,
            min_sew_in=min_sew_in,
        )
        mode_note = (
            f"Organic non-grid BSP FPP ({len(macro_sections)} odd-shaped section(s), "
            f'min piece {min_sew_in:g}").'
        )
        micro_angles = _ORGANIC_ANGLES
    else:
        scols, srows = _resolve_section_grid(section_layout, section_cols, section_rows)
        gw = max(64, min(160, scols * 20))
        gh = max(64, min(160, srows * 20))
        work_img = img.resize((gw, gh), Image.Resampling.BILINEAR)
        px_access = work_img.load()
        assert px_access is not None

        buckets: dict[tuple[int, int], list[tuple[float, float, float, float, float]]] = {
            (c, r): [] for r in range(srows) for c in range(scols)
        }
        for j in range(gh):
            v = (j + 0.5) / gh
            sr = min(srows - 1, int(v * srows))
            for i in range(gw):
                u = (i + 0.5) / gw
                sc = min(scols - 1, int(u * scols))
                r_v, g_v, b_v = px_access[i, j]
                buckets[(sc, sr)].append((u, v, float(r_v), float(g_v), float(b_v)))

        sec_idx = 0
        for r in range(srows):
            y0, y1 = r / srows, (r + 1) / srows
            for c in range(scols):
                x0, x1 = c / scols, (c + 1) / scols
                sec_label = section_index_to_label(sec_idx)
                sec_idx += 1
                init_poly: list[Point] = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                sec_pixels = buckets[(c, r)]
                init_sse, init_mean = _compute_leaf_stats(sec_pixels)
                macro_sections.append(
                    (
                        sec_label,
                        _BSPLeaf(
                            polygon=init_poly,
                            pixels=sec_pixels,
                            sse=init_sse,
                            mean_rgb=init_mean,
                        ),
                    )
                )
        mode_note = (
            f"Auto-generated zero-Y-seam FPP ({scols}×{srows} = {len(macro_sections)} section(s), "
            f'min piece {min_sew_in:g}").'
        )
        micro_angles = _GRID_ANGLES

    sections: list[FPPSection] = []
    used_pal_indices: set[int] = set()
    validation_msgs: list[str] = []
    all_valid = True

    for sec_idx, (sec_label, macro_leaf) in enumerate(macro_sections, start=1):
        # Level 2 — Sequential (caterpillar) BSP inside each section -> 100% zero Y-seams!
        peeled_leaves: list[_BSPLeaf] = []
        active_leaf = macro_leaf

        while len(peeled_leaves) + 1 < max_pcs and active_leaf.sse > 120.0:
            split_res = _best_bsp_split_for_leaf(
                active_leaf,
                width_in=w_in,
                height_in=h_in,
                min_piece_in=min_sew_in,
                angles=micro_angles,
            )
            if split_res is None:
                break
            lf_a, lf_b = split_res
            if lf_a.sse <= lf_b.sse:
                peeled_leaves.append(lf_a)
                active_leaf = lf_b
            else:
                peeled_leaves.append(lf_b)
                active_leaf = lf_a

        ordered_leaves = [active_leaf, *reversed(peeled_leaves)]
        fpp_pieces: list[FPPPiece] = []
        for p_num, lf in enumerate(ordered_leaves, start=1):
            p_idx = _nearest_palette_idx(lf.mean_rgb, palette, match_by_value=match_by_value)
            used_pal_indices.add(p_idx)
            fab = palette[p_idx][0]
            fpp_pieces.append(
                FPPPiece(
                    piece_number=p_num,
                    points=list(lf.polygon),
                    color_slot=(p_idx % 6) + 1,
                    fabric_id=fab.name,
                )
            )

        sec = FPPSection(
            id=f"sec_{sec_label.lower()}_{sec_idx}",
            label=sec_label,
            x_in=0.0,
            y_in=0.0,
            width_in=w_in,
            height_in=h_in,
            pieces=fpp_pieces,
        )
        val = auto_number_fpp_section(sec)
        recheck = validate_fpp_section_sewing_order(
            [(p.piece_number, p.points) for p in sec.pieces],
            section_label=sec.label,
        )
        all_valid = all_valid and val.is_valid and recheck.is_valid
        validation_msgs.append(recheck.message)
        sections.append(sec)

    pattern = FPPPattern(
        name=name.strip() or "Photo FPP Pattern",
        width_in=w_in,
        height_in=h_in,
        sections=sections,
        notes=mode_note,
        assembly_steps=assembly_steps,
    )

    # Render crisp FPP preview image with colored pieces + exact polygonal section outlines
    prev_max = 420
    if target_aspect >= 1.0:
        pw, ph = prev_max, max(120, round(prev_max / target_aspect))
    else:
        ph, pw = prev_max, max(120, round(prev_max * target_aspect))
    preview = Image.new("RGB", (pw, ph), (255, 255, 255))
    draw = ImageDraw.Draw(preview)
    fab_rgb = {f.name: rgb for f, rgb, _ in palette}
    sec_colors = ((37, 99, 235), (5, 150, 105), (217, 119, 6), (124, 58, 237))
    for s_idx, sec in enumerate(sections):
        outline_rgb = sec_colors[s_idx % len(sec_colors)]
        sec_pts_norm: list[Point] = []
        for piece in sec.pieces:
            sec_pts_norm.extend(piece.points)
            pts_px = [(pt[0] * (pw - 1), pt[1] * (ph - 1)) for pt in piece.points]
            fill_rgb = fab_rgb.get(piece.fabric_id or "", (200, 200, 200))
            draw.polygon(pts_px, fill=fill_rgb, outline=(55, 65, 81))
        hull = convex_hull_polygon(sec_pts_norm)
        if len(hull) >= 3:
            hull_px = [(pt[0] * (pw - 1), pt[1] * (ph - 1)) for pt in hull]
            draw.line([*hull_px, hull_px[0]], fill=outline_rgb, width=2)

    used_fabrics = [palette[i][0] for i in sorted(used_pal_indices)]
    return PhotoFPPResult(
        pattern=pattern,
        preview_image=preview,
        selected_fabrics=used_fabrics,
        all_sections_valid=all_valid,
        validation_messages=validation_msgs,
    )
