from __future__ import annotations

import copy
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageOps

from gracie_blue.geometry.block_builder import polygon_interior_point, polygon_signed_area
from gracie_blue.geometry.fpp import (
    auto_number_fpp_section,
    convex_hull_polygon,
    split_polygon_by_line,
    validate_fpp_section_sewing_order,
)
from gracie_blue.models import (
    Block,
    CellPlacement,
    Fabric,
    FPPPattern,
    FPPPiece,
    FPPSection,
    GridLayer,
    GridSpec,
    Patch,
    Point,
    QuiltDocument,
)

MosaicCellStyle = Literal["square", "hst"]
FPPSectionLayout = Literal["1", "2v", "2h", "4"]
FPPSectionMode = Literal["grid", "organic"]
PhotoFitMode = Literal["crop", "fit"]


@dataclass(frozen=True)
class PhotoMosaicResult:
    """Output of Stage 1 Photo-to-Mosaic / Postage-Stamp Quilt generation."""

    document: QuiltDocument
    preview_image: Image.Image
    selected_fabrics: list[Fabric] = field(default_factory=list)
    cols: int = 0
    rows: int = 0
    hst_cell_count: int = 0
    square_cell_count: int = 0


@dataclass(frozen=True)
class PhotoFPPResult:
    """Output of Stage 2 Zero-Y-Seam BSP Photo-to-FPP generation."""

    pattern: FPPPattern
    preview_image: Image.Image
    selected_fabrics: list[Fabric] = field(default_factory=list)
    all_sections_valid: bool = True
    validation_messages: list[str] = field(default_factory=list)


def _hex_to_rgb(color_hex: str) -> tuple[int, int, int]:
    cleaned = color_hex.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        return (204, 204, 204)
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return (204, 204, 204)


def _rgb_dist_sq(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    """Redmean-weighted perceptual RGB squared distance (fast, zero extra deps)."""
    rmean = 0.5 * (a[0] + b[0])
    dr = a[0] - b[0]
    dg = a[1] - b[1]
    db = a[2] - b[2]
    return (
        (2.0 + rmean / 256.0) * dr * dr
        + 4.0 * dg * dg
        + (2.0 + (255.0 - rmean) / 256.0) * db * db
    )


def _rgb_luma(rgb: tuple[float, float, float]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _load_and_prepare_image(
    source: Path | str | Image.Image,
    *,
    target_aspect: float,
    fit_mode: PhotoFitMode = "crop",
) -> Image.Image:
    if isinstance(source, Image.Image):
        img = source.convert("RGB")
    else:
        with Image.open(source) as raw:
            img = ImageOps.exif_transpose(raw).convert("RGB")

    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        raise ValueError("Source image has invalid dimensions.")
    src_aspect = iw / ih
    if fit_mode == "crop":
        if src_aspect > target_aspect:
            new_w = max(1, round(ih * target_aspect))
            left = (iw - new_w) // 2
            img = img.crop((left, 0, left + new_w, ih))
        elif src_aspect < target_aspect:
            new_h = max(1, round(iw / target_aspect))
            top = (ih - new_h) // 2
            img = img.crop((0, top, iw, top + new_h))
    return img


def _select_best_fabric_subset(
    img: Image.Image,
    fabric_pool: Sequence[Fabric],
    *,
    max_fabrics: int = 12,
    match_by_value: bool = False,
) -> list[tuple[Fabric, tuple[int, int, int], float]]:
    """Choose up to max_fabrics from fabric_pool that best cover the photo's dominant colors."""
    if not fabric_pool:
        raise ValueError("Fabric pool must contain at least one fabric.")
    limit = max(2, min(int(max_fabrics), len(fabric_pool)))

    pool_entries = [
        (fab, _hex_to_rgb(fab.color_hex), _rgb_luma(_hex_to_rgb(fab.color_hex)))
        for fab in fabric_pool
    ]

    if match_by_value:
        # Spread selected fabrics evenly across luminance quantiles of the photo
        pool_entries.sort(key=lambda e: e[2])
        if len(pool_entries) <= limit:
            return pool_entries
        step = (len(pool_entries) - 1) / max(1, limit - 1)
        chosen_idx = sorted({round(i * step) for i in range(limit)})
        return [pool_entries[i] for i in chosen_idx]

    # Quantize image to dominant target colors using Pillow MEDIANCUT
    small = img.copy()
    small.thumbnail((180, 180), Image.Resampling.BILINEAR)
    k = max(limit, min(limit * 2, 48))
    quant = small.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    pal = quant.getpalette() or []
    counts = quant.getcolors(maxcolors=k * 4) or []
    counts.sort(key=lambda pair: -pair[0])

    chosen: list[tuple[Fabric, tuple[int, int, int], float]] = []
    used_names: set[str] = set()
    for _cnt, pal_idx in counts:
        if len(chosen) >= limit:
            break
        base = int(pal_idx) * 3
        if base + 2 >= len(pal):
            continue
        target_rgb = (float(pal[base]), float(pal[base + 1]), float(pal[base + 2]))
        best_entry: tuple[Fabric, tuple[int, int, int], float] | None = None
        best_dist = float("inf")
        for entry in pool_entries:
            if entry[0].name in used_names:
                continue
            er_rgb = (float(entry[1][0]), float(entry[1][1]), float(entry[1][2]))
            d = _rgb_dist_sq(target_rgb, er_rgb)
            if d < best_dist:
                best_dist = d
                best_entry = entry
        if best_entry is not None:
            chosen.append(best_entry)
            used_names.add(best_entry[0].name)

    if len(chosen) < min(2, len(pool_entries)):
        for entry in pool_entries:
            if entry[0].name not in used_names:
                chosen.append(entry)
                used_names.add(entry[0].name)
                if len(chosen) >= min(limit, len(pool_entries)):
                    break
    return chosen


def _nearest_palette_idx(
    rgb: tuple[float, float, float],
    palette: list[tuple[Fabric, tuple[int, int, int], float]],
    *,
    match_by_value: bool = False,
) -> int:
    if match_by_value:
        lum = _rgb_luma(rgb)
        best_i = 0
        best_d = abs(lum - palette[0][2])
        for i in range(1, len(palette)):
            d = abs(lum - palette[i][2])
            if d < best_d:
                best_d = d
                best_i = i
        return best_i

    best_i = 0
    best_d = _rgb_dist_sq(
        rgb, (float(palette[0][1][0]), float(palette[0][1][1]), float(palette[0][1][2]))
    )
    for i in range(1, len(palette)):
        pr = palette[i][1]
        d = _rgb_dist_sq(rgb, (float(pr[0]), float(pr[1]), float(pr[2])))
        if d < best_d:
            best_d = d
            best_i = i
    return best_i


def _solid_square_block() -> Block:
    return Block(
        name="Solid Square",
        geometry_family="square",
        grid_cols=1,
        grid_rows=1,
        is_builtin=True,
        patches=[
            Patch(
                patch_index=0,
                points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                color_slot=1,
            )
        ],
    )


def _hst_block() -> Block:
    return Block(
        name="Half-Square Triangle",
        geometry_family="square",
        grid_cols=1,
        grid_rows=1,
        is_builtin=True,
        patches=[
            Patch(
                patch_index=0,
                points=[(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)],
                color_slot=1,
            ),
            Patch(
                patch_index=1,
                points=[(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                color_slot=2,
            ),
        ],
    )


# ======================================================================
# Stage 1: Photo-to-Mosaic / Postage-Stamp & HST Quilt Generator
# ======================================================================


def generate_photo_mosaic_quilt(
    source: Path | str | Image.Image,
    fabric_pool: Sequence[Fabric],
    *,
    name: str = "Photo Mosaic Quilt",
    cols: int = 24,
    rows: int = 24,
    cell_size_in: float = 2.0,
    max_fabrics: int = 12,
    cell_style: MosaicCellStyle = "square",
    dither: bool = False,
    match_by_value: bool = False,
    fit_mode: PhotoFitMode = "crop",
) -> PhotoMosaicResult:
    """Convert any photo into an editable Mosaic (Squares or HST) QuiltDocument."""
    cols = max(4, min(80, int(cols)))
    rows = max(4, min(80, int(rows)))
    cell_in = max(0.5, float(cell_size_in))
    target_aspect = cols / rows

    img = _load_and_prepare_image(source, target_aspect=target_aspect, fit_mode=fit_mode)
    palette = _select_best_fabric_subset(
        img, fabric_pool, max_fabrics=max_fabrics, match_by_value=match_by_value
    )

    doc_width = round(cols * cell_in, 2)
    doc_height = round(rows * cell_in, 2)
    doc = QuiltDocument(
        name=name.strip() or "Photo Mosaic Quilt",
        width_in=doc_width,
        height_in=doc_height,
    )
    solid_key = doc.add_block(_solid_square_block(), key="blk_solid")
    hst_key = doc.add_block(_hst_block(), key="blk_hst") if cell_style == "hst" else ""

    # Track which palette fabrics are actually used so doc.fabrics stays lean
    pal_to_doc_key: dict[int, str] = {}

    def _ensure_pal_key(p_idx: int) -> str:
        if p_idx not in pal_to_doc_key:
            pal_to_doc_key[p_idx] = doc.add_fabric(copy.deepcopy(palette[p_idx][0]))
        return pal_to_doc_key[p_idx]

    cells: dict[str, CellPlacement] = {}
    hst_count = 0
    sq_count = 0

    # Render crisp preview at ~14px per cell
    cell_px = max(6, min(18, 420 // max(cols, rows)))
    preview = Image.new("RGB", (cols * cell_px, rows * cell_px), (245, 245, 245))
    draw = ImageDraw.Draw(preview)

    if cell_style == "square":
        grid_img = img.resize((cols, rows), Image.Resampling.LANCZOS)
        sq_px = grid_img.load()
        assert sq_px is not None
        buf: list[list[list[float]]] = [
            [
                [
                    float(sq_px[c, r][0]),
                    float(sq_px[c, r][1]),
                    float(sq_px[c, r][2]),
                ]
                for c in range(cols)
            ]
            for r in range(rows)
        ]
        for r in range(rows):
            for c in range(cols):
                cur = (buf[r][c][0], buf[r][c][1], buf[r][c][2])
                p_idx = _nearest_palette_idx(cur, palette, match_by_value=match_by_value)
                chosen_rgb = palette[p_idx][1]
                fab_key = _ensure_pal_key(p_idx)
                cells[f"{c},{r}"] = CellPlacement(
                    block_key=solid_key,
                    slot_fabrics={1: fab_key},
                )
                sq_count += 1
                x0, y0 = c * cell_px, r * cell_px
                draw.rectangle([x0, y0, x0 + cell_px - 1, y0 + cell_px - 1], fill=chosen_rgb)

                if dither:
                    er = cur[0] - chosen_rgb[0]
                    eg = cur[1] - chosen_rgb[1]
                    eb = cur[2] - chosen_rgb[2]
                    dither_kernel = (
                        (1, 0, 7 / 16),
                        (-1, 1, 3 / 16),
                        (0, 1, 5 / 16),
                        (1, 1, 1 / 16),
                    )
                    for dc, dr_step, w in dither_kernel:
                        nc, nr = c + dc, r + dr_step
                        if 0 <= nc < cols and 0 <= nr < rows:
                            buf[nr][nc][0] = max(0.0, min(255.0, buf[nr][nc][0] + er * w))
                            buf[nr][nc][1] = max(0.0, min(255.0, buf[nr][nc][1] + eg * w))
                            buf[nr][nc][2] = max(0.0, min(255.0, buf[nr][nc][2] + eb * w))
    else:
        # HST mode: sample 4x4 sub-pixels per cell for exact diagonal triangle error comparison
        sub = 4
        hi_img = img.resize((cols * sub, rows * sub), Image.Resampling.LANCZOS)
        hi_px = hi_img.load()
        assert hi_px is not None

        def _mean_rgb(pts: list[tuple[int, int, int]]) -> tuple[float, float, float]:
            n = max(1, len(pts))
            return (
                sum(p[0] for p in pts) / n,
                sum(p[1] for p in pts) / n,
                sum(p[2] for p in pts) / n,
            )

        def _group_err(pts: list[tuple[int, int, int]], rgb: tuple[int, int, int]) -> float:
            fr = (float(rgb[0]), float(rgb[1]), float(rgb[2]))
            if match_by_value:
                fl = _rgb_luma(fr)
                return sum(
                    (_rgb_luma((float(p[0]), float(p[1]), float(p[2]))) - fl) ** 2
                    for p in pts
                )
            return sum(_rgb_dist_sq((float(p[0]), float(p[1]), float(p[2])), fr) for p in pts)

        for r in range(rows):
            for c in range(cols):
                all_p: list[tuple[int, int, int]] = []
                tl_slash: list[tuple[int, int, int]] = []
                br_slash: list[tuple[int, int, int]] = []
                tr_back: list[tuple[int, int, int]] = []
                bl_back: list[tuple[int, int, int]] = []
                for j in range(sub):
                    v = (j + 0.5) / sub
                    for i in range(sub):
                        u = (i + 0.5) / sub
                        px = hi_px[c * sub + i, r * sub + j]
                        rgb_t = (int(px[0]), int(px[1]), int(px[2]))
                        all_p.append(rgb_t)
                        if u + v < 1.0:
                            tl_slash.append(rgb_t)
                        else:
                            br_slash.append(rgb_t)
                        if u > v:
                            tr_back.append(rgb_t)
                        else:
                            bl_back.append(rgb_t)

                sq_idx = _nearest_palette_idx(
                    _mean_rgb(all_p), palette, match_by_value=match_by_value
                )
                sq_err = _group_err(all_p, palette[sq_idx][1])

                s1_idx = _nearest_palette_idx(
                    _mean_rgb(tl_slash), palette, match_by_value=match_by_value
                )
                s2_idx = _nearest_palette_idx(
                    _mean_rgb(br_slash), palette, match_by_value=match_by_value
                )
                slash_err = _group_err(tl_slash, palette[s1_idx][1]) + _group_err(
                    br_slash, palette[s2_idx][1]
                )

                b1_idx = _nearest_palette_idx(
                    _mean_rgb(tr_back), palette, match_by_value=match_by_value
                )
                b2_idx = _nearest_palette_idx(
                    _mean_rgb(bl_back), palette, match_by_value=match_by_value
                )
                back_err = _group_err(tr_back, palette[b1_idx][1]) + _group_err(
                    bl_back, palette[b2_idx][1]
                )

                x0, y0 = c * cell_px, r * cell_px
                x1, y1 = x0 + cell_px - 1, y0 + cell_px - 1
                best_hst_err = min(slash_err, back_err)
                use_slash = slash_err <= back_err
                chosen_pair = (s1_idx, s2_idx) if use_slash else (b1_idx, b2_idx)

                if chosen_pair[0] != chosen_pair[1] and best_hst_err < sq_err * 0.82:
                    f1 = _ensure_pal_key(chosen_pair[0])
                    f2 = _ensure_pal_key(chosen_pair[1])
                    rot = 0 if use_slash else 90
                    cells[f"{c},{r}"] = CellPlacement(
                        block_key=hst_key,
                        rotation_deg=rot,
                        slot_fabrics={1: f1, 2: f2},
                    )
                    hst_count += 1
                    c1 = palette[chosen_pair[0]][1]
                    c2 = palette[chosen_pair[1]][1]
                    if use_slash:
                        draw.polygon([(x0, y0), (x1, y0), (x0, y1)], fill=c1)
                        draw.polygon([(x1, y0), (x1, y1), (x0, y1)], fill=c2)
                    else:
                        draw.polygon([(x0, y0), (x1, y0), (x1, y1)], fill=c1)
                        draw.polygon([(x0, y0), (x1, y1), (x0, y1)], fill=c2)
                else:
                    fab_key = _ensure_pal_key(sq_idx)
                    cells[f"{c},{r}"] = CellPlacement(
                        block_key=solid_key,
                        slot_fabrics={1: fab_key},
                    )
                    sq_count += 1
                    draw.rectangle([x0, y0, x1, y1], fill=palette[sq_idx][1])

    grid_layer = GridLayer(
        id="layer_1",
        name="Photo Mosaic Top",
        grid_spec=GridSpec(
            grid_type="square",
            cols=cols,
            rows=rows,
            cell_width_in=cell_in,
            cell_height_in=cell_in,
            fit_to_canvas=True,
        ),
        cells=cells,
    )
    doc.add_layer(grid_layer)
    used_fabrics = [palette[i][0] for i in sorted(pal_to_doc_key.keys())]
    return PhotoMosaicResult(
        document=doc,
        preview_image=preview,
        selected_fabrics=used_fabrics,
        cols=cols,
        rows=rows,
        hst_cell_count=hst_count,
        square_cell_count=sq_count,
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
