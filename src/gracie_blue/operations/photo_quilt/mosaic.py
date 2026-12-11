from __future__ import annotations

import copy
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw

from gracie_blue.models import (
    Block,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    Patch,
    QuiltDocument,
)
from gracie_blue.operations.photo_quilt.common import (
    MosaicCellStyle,
    PhotoFitMode,
    PhotoMosaicResult,
    _load_and_prepare_image,
    _nearest_palette_idx,
    _rgb_dist_sq,
    _rgb_luma,
    _select_best_fabric_subset,
)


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
