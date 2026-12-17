from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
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
from gracie_blue.operations.photo_quilt.color_ops import (
    FocusRegion,
    GenerationCancelledError,
    PhotoAdjustments,
    build_focus_weight_grid,
    nearest_palette_indices_oklab,
    srgb_to_oklab,
)
from gracie_blue.operations.photo_quilt.common import (
    FPPSectionLayout,
    FPPSectionMode,
    PhotoFitMode,
    PhotoFPPResult,
    _hex_to_rgb,
    _load_and_prepare_image,
    _palette_oklab_array,
    _select_best_fabric_subset,
)

# ======================================================================
# Stage 2: Zero-Y-Seam OKLab Prefix-Sum BSP Photo-to-FPP Vectorizer
# ======================================================================


@dataclass
class _BSPLeaf:
    polygon: list[Point]
    uv: np.ndarray  # shape (N, 2)
    oklab: np.ndarray  # shape (N, 3)
    rgb: np.ndarray  # shape (N, 3)
    weights: np.ndarray  # shape (N,)
    sse: float
    weight_sum: float
    mean_oklab: tuple[float, float, float]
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


_ORGANIC_ANGLES: tuple[float, ...] = tuple(float(a) for a in range(0, 180, 10))
_GRID_ANGLES: tuple[float, ...] = tuple(float(a) for a in range(0, 180, 15))


def _compute_leaf_stats_arrays(
    oklab: np.ndarray,
    rgb: np.ndarray,
    weights: np.ndarray,
) -> tuple[float, float, tuple[float, float, float], tuple[float, float, float]]:
    n = int(oklab.shape[0])
    if n == 0:
        return (0.0, 0.0, (0.8, 0.0, 0.0), (200.0, 200.0, 200.0))
    w_sum = float(np.sum(weights))
    if w_sum <= 1e-12:
        return (0.0, 0.0, (0.8, 0.0, 0.0), (200.0, 200.0, 200.0))
    w_col = weights[:, None]
    s_lab = np.sum(w_col * oklab, axis=0)
    m_lab = s_lab / w_sum
    q_lab = float(np.sum(weights * np.sum(oklab * oklab, axis=1)))
    sse = max(0.0, q_lab - float(np.dot(s_lab, s_lab)) / w_sum)
    m_rgb = np.sum(w_col * rgb, axis=0) / w_sum
    return (
        sse,
        w_sum,
        (float(m_lab[0]), float(m_lab[1]), float(m_lab[2])),
        (float(m_rgb[0]), float(m_rgb[1]), float(m_rgb[2])),
    )


def _compute_leaf_stats(
    pixels: Sequence[tuple[float, float, float, float, float]],
) -> tuple[float, tuple[float, float, float]]:
    """Legacy helper returning ``(rgb_sse, mean_rgb)`` for ``(u, v, r, g, b)`` tuples."""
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


def _make_bsp_leaf(
    polygon: list[Point],
    uv: np.ndarray,
    oklab: np.ndarray,
    rgb: np.ndarray,
    weights: np.ndarray,
) -> _BSPLeaf:
    sse, w_sum, mean_lab, mean_rgb = _compute_leaf_stats_arrays(oklab, rgb, weights)
    return _BSPLeaf(
        polygon=polygon,
        uv=uv,
        oklab=oklab,
        rgb=rgb,
        weights=weights,
        sse=sse,
        weight_sum=w_sum,
        mean_oklab=mean_lab,
        mean_rgb=mean_rgb,
    )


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
    """Find the optimal straight cut line across leaf.polygon via sorted OKLab prefix-sum sweep."""
    n = int(leaf.uv.shape[0])
    if n < min_pixels * 2 or leaf.weight_sum <= 1e-9:
        return None
    pts_in = [(u * width_in, v * height_in) for (u, v) in leaf.polygon]
    if abs(polygon_signed_area(pts_in)) < (min_piece_in * min_piece_in) * 0.9:
        return None

    # Require meaningful perceptual OKLab SSE reduction per weighted pixel
    min_gain = max(0.004, leaf.weight_sum * 0.00035)
    w_arr = leaf.weights
    lab_arr = leaf.oklab
    lab_sq = np.sum(lab_arr * lab_arr, axis=1)
    s_tot = np.sum(w_arr[:, None] * lab_arr, axis=0)
    q_tot = float(np.sum(w_arr * lab_sq))

    candidates: list[tuple[float, float, float, float, float, float]] = []

    for deg in angles:
        rad = math.radians(deg)
        nx, ny = math.cos(rad), math.sin(rad)
        tx, ty = -ny, nx
        d = leaf.uv[:, 0] * nx + leaf.uv[:, 1] * ny
        order = np.argsort(d, kind="mergesort")
        d_s = d[order]
        if float(d_s[-1] - d_s[0]) <= 1e-4:
            continue

        w_s = w_arr[order]
        c_s = lab_arr[order]
        q_s = lab_sq[order]

        w1 = np.cumsum(w_s)[:-1]
        w2 = leaf.weight_sum - w1
        s1 = np.cumsum(w_s[:, None] * c_s, axis=0)[:-1]
        s2 = s_tot - s1
        q1 = np.cumsum(w_s * q_s)[:-1]
        q2 = q_tot - q1

        valid = (d_s[1:] > d_s[:-1] + 1e-6) & (w1 > 1e-9) & (w2 > 1e-9)
        if min_pixels > 1:
            valid[: min_pixels - 1] = False
            valid[n - min_pixels :] = False
        if not np.any(valid):
            continue

        safe_w1 = np.where(valid, w1, 1.0)
        safe_w2 = np.where(valid, w2, 1.0)
        sse1 = np.maximum(0.0, q1 - np.sum(s1 * s1, axis=1) / safe_w1)
        sse2 = np.maximum(0.0, q2 - np.sum(s2 * s2, axis=1) / safe_w2)
        gains = np.where(valid, leaf.sse - (sse1 + sse2), -1.0)

        best_idx = int(np.argmax(gains))
        best_angle_gain = float(gains[best_idx])
        if best_angle_gain > min_gain:
            thresh = 0.5 * (float(d_s[best_idx]) + float(d_s[best_idx + 1]))
            candidates.append((best_angle_gain, thresh, nx, ny, tx, ty))

    if not candidates:
        return None

    candidates.sort(key=lambda item: -item[0])

    for _gain, thresh, nx, ny, tx, ty in candidates[:10]:
        p0 = (nx * thresh, ny * thresh)
        cand_p1 = (p0[0] - tx * 2.0, p0[1] - ty * 2.0)
        cand_p2 = (p0[0] + tx * 2.0, p0[1] + ty * 2.0)

        halves = split_polygon_by_line(
            leaf.polygon, cand_p1, cand_p2, require_segment_overlap=False
        )
        if halves is None:
            continue
        poly_a, poly_b = halves
        if not _polygon_is_sewable(
            poly_a, width_in=width_in, height_in=height_in, min_piece_in=min_piece_in
        ) or not _polygon_is_sewable(
            poly_b, width_in=width_in, height_in=height_in, min_piece_in=min_piece_in
        ):
            continue

        dx = cand_p2[0] - cand_p1[0]
        dy = cand_p2[1] - cand_p1[1]
        cx_a, cy_a = polygon_interior_point(poly_a)
        side_a_sign = dx * (cy_a - cand_p1[1]) - dy * (cx_a - cand_p1[0])
        side = dx * (leaf.uv[:, 1] - cand_p1[1]) - dy * (leaf.uv[:, 0] - cand_p1[0])
        mask_a = side >= 0.0 if side_a_sign >= 0.0 else side < 0.0
        mask_b = ~mask_a
        min_side = max(2, min_pixels // 2)
        if int(np.count_nonzero(mask_a)) < min_side or int(np.count_nonzero(mask_b)) < min_side:
            continue

        return (
            _make_bsp_leaf(
                poly_a,
                leaf.uv[mask_a],
                leaf.oklab[mask_a],
                leaf.rgb[mask_a],
                leaf.weights[mask_a],
            ),
            _make_bsp_leaf(
                poly_b,
                leaf.uv[mask_b],
                leaf.oklab[mask_b],
                leaf.rgb[mask_b],
                leaf.weights[mask_b],
            ),
        )

    return None


def _build_organic_bsp_sections(
    uv: np.ndarray,
    oklab: np.ndarray,
    rgb: np.ndarray,
    weights: np.ndarray,
    *,
    width_in: float,
    height_in: float,
    target_sections: int,
    min_sew_in: float,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[list[tuple[str, _BSPLeaf]], list[str]]:
    """Build an organic (non-grid) BSP tree of odd polygonal sections + zero-Y-seam join steps."""
    init_poly: list[Point] = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    root = _MacroBSPNode(leaf=_make_bsp_leaf(init_poly, uv, oklab, rgb, weights))
    leaves: list[_MacroBSPNode] = [root]
    exhausted: set[int] = set()
    # Keep each macro section slightly larger than min piece size so it stays cleanly sewable
    macro_min_in = max(min_sew_in * 1.15, 0.85)
    max_secs = max(1, min(64, int(target_sections)))

    while len(leaves) < max_secs:
        if cancel_check is not None and cancel_check():
            raise GenerationCancelledError("FPP generation cancelled.")
        candidates = [
            (idx, node.leaf.sse)
            for idx, node in enumerate(leaves)
            if id(node) not in exhausted and node.leaf.sse > 0.008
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


def _render_fpp_preview(
    pattern: FPPPattern,
    fabrics: Sequence[Fabric],
    *,
    target_aspect: float,
) -> Image.Image:
    prev_max = 420
    if target_aspect >= 1.0:
        pw, ph = prev_max, max(120, round(prev_max / target_aspect))
    else:
        ph, pw = prev_max, max(120, round(prev_max * target_aspect))
    preview = Image.new("RGB", (pw, ph), (255, 255, 255))
    draw = ImageDraw.Draw(preview)
    fab_rgb = {f.name: _hex_to_rgb(f.color_hex) for f in fabrics}
    sec_colors = ((37, 99, 235), (5, 150, 105), (217, 119, 6), (124, 58, 237))
    for s_idx, sec in enumerate(pattern.sections):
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
    return preview


def apply_fpp_piece_override(
    result: PhotoFPPResult,
    section_label: str,
    piece_number: int,
    fabric: Fabric,
    *,
    fabric_pool: Sequence[Fabric] = (),
) -> PhotoFPPResult:
    """Return an updated PhotoFPPResult with a single piece reassigned to ``fabric``."""
    updated_sections: list[FPPSection] = []
    used_names: set[str] = set()
    counts: dict[str, int] = {}

    for sec in result.pattern.sections:
        new_pieces: list[FPPPiece] = []
        for piece in sec.pieces:
            if sec.label == section_label and piece.piece_number == piece_number:
                new_piece = FPPPiece(
                    piece_number=piece.piece_number,
                    points=list(piece.points),
                    color_slot=piece.color_slot,
                    fabric_id=fabric.name,
                )
            else:
                new_piece = piece
            new_pieces.append(new_piece)
            if new_piece.fabric_id:
                used_names.add(new_piece.fabric_id)
                counts[new_piece.fabric_id] = counts.get(new_piece.fabric_id, 0) + 1
        updated_sections.append(
            FPPSection(
                id=sec.id,
                label=sec.label,
                x_in=sec.x_in,
                y_in=sec.y_in,
                width_in=sec.width_in,
                height_in=sec.height_in,
                pieces=new_pieces,
            )
        )

    pat = result.pattern
    new_pattern = FPPPattern(
        name=pat.name,
        width_in=pat.width_in,
        height_in=pat.height_in,
        sections=updated_sections,
        notes=pat.notes,
        assembly_steps=list(pat.assembly_steps),
        source_library_id=pat.source_library_id,
        created_at=pat.created_at,
    )
    by_name: dict[str, Fabric] = {f.name: f for f in result.selected_fabrics}
    for f in fabric_pool:
        by_name.setdefault(f.name, f)
    by_name[fabric.name] = fabric
    selected = [by_name[name] for name in by_name if name in used_names]
    preview = _render_fpp_preview(
        new_pattern,
        selected,
        target_aspect=max(0.1, pat.width_in / max(0.1, pat.height_in)),
    )
    return PhotoFPPResult(
        pattern=new_pattern,
        preview_image=preview,
        selected_fabrics=selected,
        all_sections_valid=result.all_sections_valid,
        validation_messages=list(result.validation_messages),
        prepared_photo=result.prepared_photo,
        fabric_counts=counts,
    )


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
    adjustments: PhotoAdjustments | None = None,
    focus_region: FocusRegion | None = None,
    locked_fabrics: Sequence[str] = (),
    excluded_fabrics: Sequence[str] = (),
    fabric_swaps: dict[str, str] | None = None,
    piece_fabric_overrides: dict[tuple[str, int], str] | None = None,
    progress_callback: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> PhotoFPPResult:
    """Vectorize a photo into a guaranteed zero-Y-seam straight-line multi-section FPPPattern."""
    if cancel_check is not None and cancel_check():
        raise GenerationCancelledError("FPP generation cancelled.")

    w_in = max(2.0, float(width_in))
    h_in = max(2.0, float(height_in))
    max_pcs = 64 if pieces_per_section is None else max(2, min(64, int(pieces_per_section)))
    min_sew_in = max(0.30, min(4.0, float(min_piece_in)))
    target_aspect = w_in / h_in

    if progress_callback is not None:
        progress_callback(5, "Preparing photo & perceptual palette…")

    img = _load_and_prepare_image(
        source, target_aspect=target_aspect, fit_mode=fit_mode, adjustments=adjustments
    )
    if cancel_check is not None and cancel_check():
        raise GenerationCancelledError("FPP generation cancelled.")

    palette = _select_best_fabric_subset(
        img,
        fabric_pool,
        max_fabrics=max_fabrics,
        match_by_value=match_by_value,
        locked_fabrics=locked_fabrics,
        excluded_fabrics=excluded_fabrics,
        focus_region=focus_region,
    )
    palette_oklab = _palette_oklab_array(palette)
    pool_by_name = {f.name: f for f in fabric_pool}
    for fab, _, _ in palette:
        pool_by_name.setdefault(fab.name, fab)

    macro_sections: list[tuple[str, _BSPLeaf]] = []
    assembly_steps: list[str] = []

    if progress_callback is not None:
        progress_callback(18, "Analyzing OKLab gradients & section layout…")

    if section_mode == "organic":
        t_secs = max(1, min(64, int(target_sections)))
        base_res = max(100, min(168, round(math.sqrt(t_secs) * 28)))
        if target_aspect >= 1.0:
            gw = base_res
            gh = max(48, round(base_res / target_aspect))
        else:
            gh = base_res
            gw = max(48, round(base_res * target_aspect))
        work_img = img.resize((gw, gh), Image.Resampling.BILINEAR)
        arr_rgb = np.asarray(work_img, dtype=np.float64).reshape(-1, 3)
        arr_lab = srgb_to_oklab(arr_rgb)
        us = (np.arange(gw, dtype=np.float64) + 0.5) / float(gw)
        vs = (np.arange(gh, dtype=np.float64) + 0.5) / float(gh)
        uu, vv = np.meshgrid(us, vs)
        uv = np.stack((uu.reshape(-1), vv.reshape(-1)), axis=1)
        weights = build_focus_weight_grid(gw, gh, focus_region).reshape(-1)

        macro_sections, assembly_steps = _build_organic_bsp_sections(
            uv,
            arr_lab,
            arr_rgb,
            weights,
            width_in=w_in,
            height_in=h_in,
            target_sections=t_secs,
            min_sew_in=min_sew_in,
            cancel_check=cancel_check,
        )
        mode_note = (
            f"Organic non-grid BSP FPP ({len(macro_sections)} odd-shaped section(s), "
            f'min piece {min_sew_in:g}").'
        )
        micro_angles = _ORGANIC_ANGLES
    else:
        scols, srows = _resolve_section_grid(section_layout, section_cols, section_rows)
        gw = max(72, min(180, scols * 24))
        gh = max(72, min(180, srows * 24))
        work_img = img.resize((gw, gh), Image.Resampling.BILINEAR)
        arr_rgb_2d = np.asarray(work_img, dtype=np.float64)
        arr_lab_2d = srgb_to_oklab(arr_rgb_2d)
        weights_2d = build_focus_weight_grid(gw, gh, focus_region)

        us = (np.arange(gw, dtype=np.float64) + 0.5) / float(gw)
        vs = (np.arange(gh, dtype=np.float64) + 0.5) / float(gh)
        uu, vv = np.meshgrid(us, vs)
        col_idx = np.minimum(scols - 1, (uu * scols).astype(np.intp))
        row_idx = np.minimum(srows - 1, (vv * srows).astype(np.intp))

        sec_idx = 0
        for r in range(srows):
            y0, y1 = r / srows, (r + 1) / srows
            for c in range(scols):
                x0, x1 = c / scols, (c + 1) / scols
                sec_label = section_index_to_label(sec_idx)
                sec_idx += 1
                init_poly: list[Point] = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                mask = (col_idx == c) & (row_idx == r)
                sec_uv = np.stack((uu[mask], vv[mask]), axis=1)
                sec_lab = arr_lab_2d[mask]
                sec_rgb = arr_rgb_2d[mask]
                sec_w = weights_2d[mask]
                macro_sections.append(
                    (sec_label, _make_bsp_leaf(init_poly, sec_uv, sec_lab, sec_rgb, sec_w))
                )
        mode_note = (
            f"Auto-generated zero-Y-seam FPP ({scols}×{srows} = {len(macro_sections)} section(s), "
            f'min piece {min_sew_in:g}").'
        )
        micro_angles = _GRID_ANGLES

    sections: list[FPPSection] = []
    used_fabrics_map: dict[str, Fabric] = {}
    fabric_counts: dict[str, int] = {}
    validation_msgs: list[str] = []
    all_valid = True
    total_secs = max(1, len(macro_sections))

    for sec_idx, (sec_label, macro_leaf) in enumerate(macro_sections, start=1):
        if cancel_check is not None and cancel_check():
            raise GenerationCancelledError("FPP generation cancelled.")
        if progress_callback is not None:
            pct = 30 + round(60 * (sec_idx - 1) / total_secs)
            progress_callback(pct, f"Vectorizing Section {sec_label} ({sec_idx}/{total_secs})…")

        # Level 2 — Sequential (caterpillar) BSP inside each section -> 100% zero Y-seams!
        peeled_leaves: list[_BSPLeaf] = []
        active_leaf = macro_leaf

        while len(peeled_leaves) + 1 < max_pcs and active_leaf.sse > 0.006:
            if cancel_check is not None and cancel_check():
                raise GenerationCancelledError("FPP generation cancelled.")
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
        leaf_labs = np.array([lf.mean_oklab for lf in ordered_leaves], dtype=np.float64)
        matched_indices = nearest_palette_indices_oklab(
            leaf_labs, palette_oklab, match_by_value=match_by_value
        )

        fpp_pieces: list[FPPPiece] = []
        for p_num, (lf, p_idx_np) in enumerate(
            zip(ordered_leaves, matched_indices, strict=True), 1
        ):
            p_idx = int(p_idx_np)
            fab = palette[p_idx][0]
            if fabric_swaps and fab.name in fabric_swaps:
                fab = pool_by_name.get(fabric_swaps[fab.name], fab)
            slot = (p_idx % 6) + 1
            if piece_fabric_overrides:
                ov_name = piece_fabric_overrides.get((sec_label, p_num))
                if ov_name and ov_name in pool_by_name:
                    fab = pool_by_name[ov_name]
            used_fabrics_map[fab.name] = fab
            fabric_counts[fab.name] = fabric_counts.get(fab.name, 0) + 1
            fpp_pieces.append(
                FPPPiece(
                    piece_number=p_num,
                    points=list(lf.polygon),
                    color_slot=slot,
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

    if progress_callback is not None:
        progress_callback(95, "Rendering FPP preview…")

    pattern = FPPPattern(
        name=name.strip() or "Photo FPP Pattern",
        width_in=w_in,
        height_in=h_in,
        sections=sections,
        notes=mode_note,
        assembly_steps=assembly_steps,
    )

    selected_fabrics = [fab for fab, _, _ in palette if fab.name in used_fabrics_map]
    for fab_name, fab in used_fabrics_map.items():
        if all(f.name != fab_name for f in selected_fabrics):
            selected_fabrics.append(fab)

    preview = _render_fpp_preview(pattern, selected_fabrics, target_aspect=target_aspect)

    if progress_callback is not None:
        progress_callback(100, "Done")

    return PhotoFPPResult(
        pattern=pattern,
        preview_image=preview,
        selected_fabrics=selected_fabrics,
        all_sections_valid=all_valid,
        validation_messages=validation_msgs,
        prepared_photo=img,
        fabric_counts=fabric_counts,
    )
