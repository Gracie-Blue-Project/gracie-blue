from __future__ import annotations

import copy
import math
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from gracie_blue.geometry.block_builder import polygon_interior_point
from gracie_blue.geometry.grid import create_grid_geometry
from gracie_blue.models import (
    CellPlacement,
    Fabric,
    FloatingBlock,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    FocusRegion,
    GenerationCancelledError,
    PhotoAdjustments,
    nearest_palette_indices_oklab,
    srgb_to_oklab,
)
from gracie_blue.operations.photo_quilt.common import (
    MosaicCellStyle,
    PhotoFitMode,
    PhotoMosaicResult,
    _hex_to_rgb,
    _load_and_prepare_image,
    _nearest_palette_idx,
    _palette_oklab_array,
    _select_best_fabric_subset,
)
from gracie_blue.operations.photo_quilt.common import _hst_block as _hst_block
from gracie_blue.operations.photo_quilt.common import _qst_block as _qst_block
from gracie_blue.operations.photo_quilt.common import _solid_hex_block as _solid_hex_block
from gracie_blue.operations.photo_quilt.common import _solid_square_block as _solid_square_block


def _group_error_per_cell(
    pts_lab: np.ndarray,  # shape (N_cells, N_sub, 3)
    chosen_lab: np.ndarray,  # shape (N_cells, 3)
    *,
    match_by_value: bool,
) -> np.ndarray:
    if match_by_value:
        diff_l = pts_lab[:, :, 0] - chosen_lab[:, 0:1]
        return np.sum(diff_l * diff_l, axis=1)
    diff = pts_lab - chosen_lab[:, None, :]
    return np.sum(diff * diff, axis=(1, 2))


def _fit_subpixel_mask(
    cell_labs: np.ndarray,
    mask: np.ndarray,
    palette_oklab: np.ndarray,
    *,
    match_by_value: bool,
) -> tuple[np.ndarray, np.ndarray]:
    sub_pts = cell_labs[:, mask, :]
    means = sub_pts.mean(axis=1)
    idx = nearest_palette_indices_oklab(means, palette_oklab, match_by_value=match_by_value)
    err = _group_error_per_cell(sub_pts, palette_oklab[idx], match_by_value=match_by_value)
    return (idx, err)


def _prepare_subpixel_cells(
    img: Image.Image,
    cols: int,
    rows: int,
    sub: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    hi_img = img.resize((cols * sub, rows * sub), Image.Resampling.LANCZOS)
    hi_lab = srgb_to_oklab(np.asarray(hi_img, dtype=np.float64))
    cell_labs = (
        hi_lab.reshape(rows, sub, cols, sub, 3)
        .transpose(0, 2, 1, 3, 4)
        .reshape(rows * cols, sub * sub, 3)
    )
    us = (np.arange(sub, dtype=np.float64) + 0.5) / sub
    vs = (np.arange(sub, dtype=np.float64) + 0.5) / sub
    uu, vv = np.meshgrid(us, vs)
    u_flat, v_flat = uu.reshape(-1), vv.reshape(-1)
    m_tl = (u_flat + v_flat) < 1.0
    m_tr = u_flat > v_flat
    return (cell_labs, u_flat, v_flat, m_tl, ~m_tl, m_tr, ~m_tr)


def _point_in_convex_mask(
    xs: np.ndarray,
    ys: np.ndarray,
    poly: Sequence[tuple[float, float]],
) -> np.ndarray:
    """Vectorized point-in-convex-polygon test over 2D coordinate grids ``xs, ys``."""
    n = len(poly)
    pos = np.ones(xs.shape, dtype=bool)
    neg = np.ones(xs.shape, dtype=bool)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cross = (x1 - x0) * (ys - y0) - (y1 - y0) * (xs - x0)
        pos &= cross >= -1e-9
        neg &= cross <= 1e-9
    return pos | neg


def _render_mosaic_preview(
    doc: QuiltDocument,
    layer: GridLayer,
    cell_style: MosaicCellStyle,
    *,
    cols: int,
    rows: int,
) -> Image.Image:
    """Render a crisp preview image directly from the generated mosaic QuiltDocument."""
    max_side = 420
    aspect = max(0.15, doc.width_in / max(0.1, doc.height_in))
    if aspect >= 1.0:
        pw = max_side
        ph = max(120, round(max_side / aspect))
    else:
        ph = max_side
        pw = max(120, round(max_side * aspect))

    if cell_style in ("square", "hst", "qst"):
        cell_px = max(6, min(18, 420 // max(cols, rows)))
        pw, ph = cols * cell_px, rows * cell_px

    preview = Image.new("RGB", (pw, ph), (245, 245, 245))
    draw = ImageDraw.Draw(preview)
    sx = (pw - 1) / max(0.01, doc.width_in)
    sy = (ph - 1) / max(0.01, doc.height_in)

    def _fab_rgb(fab_key: str | None) -> tuple[int, int, int]:
        if fab_key and fab_key in doc.fabrics:
            return _hex_to_rgb(doc.fabrics[fab_key].color_hex)
        return (204, 204, 204)

    if layer.grid_spec.grid_type == "modular":
        for fb in layer.modular_blocks:
            hw = (fb.width_in * fb.scale) * 0.5
            hh = (fb.height_in * fb.scale) * 0.5
            x0 = (fb.x_in - hw) * sx
            y0 = (fb.y_in - hh) * sy
            x1 = (fb.x_in + hw) * sx
            y1 = (fb.y_in + hh) * sy
            draw.rectangle([x0, y0, x1, y1], fill=_fab_rgb(fb.slot_fabrics.get(1)))
        return preview

    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
    for cell_key, placement in layer.cells.items():
        blk = doc.blocks.get(placement.block_key)
        if blk is None:
            continue
        if layer.grid_spec.grid_type == "hex":
            poly_in = geom.cell_polygon(cell_key)
            pts_px = [(pt[0] * sx, pt[1] * sy) for pt in poly_in]
            if len(pts_px) >= 3:
                draw.polygon(pts_px, fill=_fab_rgb(placement.slot_fabrics.get(1)))
            continue

        parts = cell_key.split(",")
        c, r = int(parts[0]), int(parts[1])
        cell_px = pw // max(1, cols)
        x0, y0 = c * cell_px, r * cell_px
        x1, y1 = x0 + cell_px - 1, y0 + cell_px - 1
        if len(blk.patches) == 1:
            draw.rectangle([x0, y0, x1, y1], fill=_fab_rgb(placement.slot_fabrics.get(1)))
        elif len(blk.patches) == 2:
            c1 = _fab_rgb(placement.slot_fabrics.get(1))
            c2 = _fab_rgb(placement.slot_fabrics.get(2))
            if placement.rotation_deg % 180 == 0:
                draw.polygon([(x0, y0), (x1, y0), (x0, y1)], fill=c1)
                draw.polygon([(x1, y0), (x1, y1), (x0, y1)], fill=c2)
            else:
                draw.polygon([(x0, y0), (x1, y0), (x1, y1)], fill=c1)
                draw.polygon([(x0, y0), (x1, y1), (x0, y1)], fill=c2)
        elif len(blk.patches) == 4:
            cx = (x0 + x1) * 0.5
            cy = (y0 + y1) * 0.5
            c1 = _fab_rgb(placement.slot_fabrics.get(1))
            c2 = _fab_rgb(placement.slot_fabrics.get(2))
            c3 = _fab_rgb(placement.slot_fabrics.get(3))
            c4 = _fab_rgb(placement.slot_fabrics.get(4))
            draw.polygon([(x0, y0), (x1, y0), (cx, cy)], fill=c1)
            draw.polygon([(x1, y0), (x1, y1), (cx, cy)], fill=c2)
            draw.polygon([(x1, y1), (x0, y1), (cx, cy)], fill=c3)
            draw.polygon([(x0, y1), (x0, y0), (cx, cy)], fill=c4)
    return preview


def _collect_mosaic_fabric_stats(
    doc: QuiltDocument,
    layer: GridLayer,
) -> tuple[list[Fabric], dict[str, int]]:
    counts: dict[str, int] = {}
    used_fabrics: dict[str, Fabric] = {}

    def _count_key(fab_key: str | None) -> None:
        if fab_key and fab_key in doc.fabrics:
            fab = doc.fabrics[fab_key]
            used_fabrics[fab.name] = fab
            counts[fab.name] = counts.get(fab.name, 0) + 1

    if layer.grid_spec.grid_type == "modular":
        for fb in layer.modular_blocks:
            _count_key(fb.slot_fabrics.get(1))
    else:
        for placement in layer.cells.values():
            blk = doc.blocks.get(placement.block_key)
            if blk is None:
                continue
            for patch in blk.patches:
                fkey = placement.patch_overrides.get(
                    patch.patch_index, placement.slot_fabrics.get(patch.color_slot)
                )
                _count_key(fkey)

    return ([used_fabrics[name] for name in used_fabrics], counts)


def apply_mosaic_region_override(
    result: PhotoMosaicResult,
    region_key: str,
    fabric: Fabric,
) -> PhotoMosaicResult:
    """Return an updated PhotoMosaicResult with a single cell/patch/brick reassigned."""
    doc = copy.deepcopy(result.document)
    if not doc.layers or not isinstance(doc.layers[0], GridLayer):
        return result
    layer = doc.layers[0]

    existing_key = next(
        (k for k, f in doc.fabrics.items() if f.name == fabric.name),
        None,
    )
    if existing_key is None:
        existing_key = doc.add_fabric(copy.deepcopy(fabric))

    base_key, _, slot_str = region_key.partition(":")
    slot_num = int(slot_str) if slot_str.isdigit() else 1

    if layer.grid_spec.grid_type == "modular":
        for fb in layer.modular_blocks:
            if fb.id == base_key:
                fb.slot_fabrics[1] = existing_key
                break
    elif base_key in layer.cells:
        placement = layer.cells[base_key]
        placement.slot_fabrics[slot_num] = existing_key

    selected_fabrics, fabric_counts = _collect_mosaic_fabric_stats(doc, layer)
    preview = _render_mosaic_preview(
        doc,
        layer,
        result.cell_style,
        cols=result.cols,
        rows=result.rows,
    )
    return PhotoMosaicResult(
        document=doc,
        preview_image=preview,
        selected_fabrics=selected_fabrics,
        cols=result.cols,
        rows=result.rows,
        hst_cell_count=result.hst_cell_count,
        square_cell_count=result.square_cell_count,
        qst_cell_count=result.qst_cell_count,
        brick_cell_count=result.brick_cell_count,
        hex_cell_count=result.hex_cell_count,
        cell_style=result.cell_style,
        prepared_photo=result.prepared_photo,
        fabric_counts=fabric_counts,
    )


# ======================================================================
# Stage 1: Photo-to-Mosaic (Squares, HST, QST, Brick, Hex)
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
    adjustments: PhotoAdjustments | None = None,
    focus_region: FocusRegion | None = None,
    locked_fabrics: Sequence[str] = (),
    excluded_fabrics: Sequence[str] = (),
    fabric_swaps: dict[str, str] | None = None,
    region_fabric_overrides: dict[str, str] | None = None,
    progress_callback: Callable[[int, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> PhotoMosaicResult:
    """Convert any photo into an editable Mosaic QuiltDocument (Square/HST/QST/Brick/Hex)."""
    if cancel_check is not None and cancel_check():
        raise GenerationCancelledError("Mosaic generation cancelled.")

    cols = max(4, min(80, int(cols)))
    rows = max(4, min(80, int(rows)))
    cell_in = max(0.5, float(cell_size_in))

    if cell_style == "brick":
        brick_w = cell_in * 2.0
        brick_h = cell_in
        doc_width = round(cols * brick_w, 2)
        doc_height = round(rows * brick_h, 2)
        target_aspect = doc_width / max(0.1, doc_height)
    elif cell_style == "hex":
        radius_in = cell_in / math.sqrt(3.0)
        doc_width = round(cols * cell_in, 2)
        doc_height = round((rows * 1.5 + 0.5) * radius_in, 2)
        target_aspect = doc_width / max(0.1, doc_height)
    else:
        doc_width = round(cols * cell_in, 2)
        doc_height = round(rows * cell_in, 2)
        target_aspect = cols / rows

    if progress_callback is not None:
        progress_callback(10, "Preparing photo & OKLab palette…")

    img = _load_and_prepare_image(
        source, target_aspect=target_aspect, fit_mode=fit_mode, adjustments=adjustments
    )
    if cancel_check is not None and cancel_check():
        raise GenerationCancelledError("Mosaic generation cancelled.")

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

    doc = QuiltDocument(
        name=name.strip() or "Photo Mosaic Quilt",
        width_in=doc_width,
        height_in=doc_height,
    )

    solid_key = doc.add_block(_solid_square_block(), key="blk_solid")
    hst_key = doc.add_block(_hst_block(), key="blk_hst") if cell_style in ("hst", "qst") else ""
    qst_key = doc.add_block(_qst_block(), key="blk_qst") if cell_style == "qst" else ""
    hex_key = doc.add_block(_solid_hex_block(), key="blk_hex") if cell_style == "hex" else ""

    pal_to_doc_key: dict[int, str] = {}
    extra_doc_keys: dict[str, str] = {}

    def _ensure_pal_key(p_idx: int) -> str:
        if p_idx not in pal_to_doc_key:
            fab = palette[p_idx][0]
            if fabric_swaps and fab.name in fabric_swaps:
                swapped = pool_by_name.get(fabric_swaps[fab.name])
                if swapped is not None:
                    fab = swapped
            existing = next((k for k, f in doc.fabrics.items() if f.name == fab.name), None)
            pal_to_doc_key[p_idx] = (
                existing if existing is not None else doc.add_fabric(copy.deepcopy(fab))
            )
        return pal_to_doc_key[p_idx]

    def _resolve_override_key(region_keys: Sequence[str], default_p_idx: int) -> str:
        if region_fabric_overrides:
            for rkey in region_keys:
                ov_name = region_fabric_overrides.get(rkey)
                if ov_name and ov_name in pool_by_name:
                    if ov_name not in extra_doc_keys:
                        # Check if already added via palette
                        existing = next(
                            (
                                k
                                for k, f in doc.fabrics.items()
                                if f.name == ov_name
                            ),
                            None,
                        )
                        if existing is None:
                            existing = doc.add_fabric(copy.deepcopy(pool_by_name[ov_name]))
                        extra_doc_keys[ov_name] = existing
                    return extra_doc_keys[ov_name]
        return _ensure_pal_key(default_p_idx)

    cells: dict[str, CellPlacement] = {}
    modular_bricks: list[FloatingBlock] = []
    hst_count = 0
    sq_count = 0
    qst_count = 0
    brick_count = 0
    hex_count = 0

    if progress_callback is not None:
        progress_callback(35, f"Mapping photo to {cell_style.upper()} mosaic…")

    if cell_style == "square":
        grid_img = img.resize((cols, rows), Image.Resampling.LANCZOS)
        arr_rgb = np.asarray(grid_img, dtype=np.float64)
        if not dither:
            flat_lab = srgb_to_oklab(arr_rgb.reshape(-1, 3))
            matched = nearest_palette_indices_oklab(
                flat_lab, palette_oklab, match_by_value=match_by_value
            ).reshape(rows, cols)
            for r in range(rows):
                if cancel_check is not None and r % 8 == 0 and cancel_check():
                    raise GenerationCancelledError("Mosaic generation cancelled.")
                for c in range(cols):
                    p_idx = int(matched[r, c])
                    fab_key = _resolve_override_key((f"{c},{r}", f"{c},{r}:1"), p_idx)
                    cells[f"{c},{r}"] = CellPlacement(
                        block_key=solid_key,
                        slot_fabrics={1: fab_key},
                    )
                    sq_count += 1
        else:
            buf = arr_rgb.copy()
            dither_kernel = (
                (1, 0, 7 / 16),
                (-1, 1, 3 / 16),
                (0, 1, 5 / 16),
                (1, 1, 1 / 16),
            )
            for r in range(rows):
                if cancel_check is not None and r % 8 == 0 and cancel_check():
                    raise GenerationCancelledError("Mosaic generation cancelled.")
                for c in range(cols):
                    cur = (float(buf[r, c, 0]), float(buf[r, c, 1]), float(buf[r, c, 2]))
                    p_idx = _nearest_palette_idx(cur, palette, match_by_value=match_by_value)
                    chosen_rgb = palette[p_idx][1]
                    fab_key = _resolve_override_key((f"{c},{r}", f"{c},{r}:1"), p_idx)
                    cells[f"{c},{r}"] = CellPlacement(
                        block_key=solid_key,
                        slot_fabrics={1: fab_key},
                    )
                    sq_count += 1
                    er = cur[0] - chosen_rgb[0]
                    eg = cur[1] - chosen_rgb[1]
                    eb = cur[2] - chosen_rgb[2]
                    for dc, dr_step, w in dither_kernel:
                        nc, nr = c + dc, r + dr_step
                        if 0 <= nc < cols and 0 <= nr < rows:
                            buf[nr, nc, 0] = max(0.0, min(255.0, buf[nr, nc, 0] + er * w))
                            buf[nr, nc, 1] = max(0.0, min(255.0, buf[nr, nc, 1] + eg * w))
                            buf[nr, nc, 2] = max(0.0, min(255.0, buf[nr, nc, 2] + eb * w))

    elif cell_style in ("hst", "qst"):
        enable_qst = cell_style == "qst"
        sub = 6 if enable_qst else 4
        cell_labs, u_flat, v_flat, m_tl, m_br, m_tr, m_bl = _prepare_subpixel_cells(
            img, cols, rows, sub
        )
        sq_idx_arr, sq_err_arr = _fit_subpixel_mask(
            cell_labs, np.ones(sub * sub, dtype=bool), palette_oklab, match_by_value=match_by_value
        )
        s1_arr, s1_err = _fit_subpixel_mask(
            cell_labs, m_tl, palette_oklab, match_by_value=match_by_value
        )
        s2_arr, s2_err = _fit_subpixel_mask(
            cell_labs, m_br, palette_oklab, match_by_value=match_by_value
        )
        b1_arr, b1_err = _fit_subpixel_mask(
            cell_labs, m_tr, palette_oklab, match_by_value=match_by_value
        )
        b2_arr, b2_err = _fit_subpixel_mask(
            cell_labs, m_bl, palette_oklab, match_by_value=match_by_value
        )
        slash_err = s1_err + s2_err
        back_err = b1_err + b2_err

        if enable_qst:
            m_q_top = (v_flat < u_flat) & (u_flat + v_flat < 1.0)
            m_q_right = (u_flat >= v_flat) & (u_flat + v_flat >= 1.0)
            m_q_bottom = (v_flat > u_flat) & (u_flat + v_flat >= 1.0)
            m_q_left = (u_flat <= v_flat) & (u_flat + v_flat < 1.0)
            qt_arr, qt_err = _fit_subpixel_mask(
                cell_labs, m_q_top, palette_oklab, match_by_value=match_by_value
            )
            qr_arr, qr_err = _fit_subpixel_mask(
                cell_labs, m_q_right, palette_oklab, match_by_value=match_by_value
            )
            qb_arr, qb_err = _fit_subpixel_mask(
                cell_labs, m_q_bottom, palette_oklab, match_by_value=match_by_value
            )
            ql_arr, ql_err = _fit_subpixel_mask(
                cell_labs, m_q_left, palette_oklab, match_by_value=match_by_value
            )
            qst_err_arr = qt_err + qr_err + qb_err + ql_err

        for cell_i in range(rows * cols):
            r, c = divmod(cell_i, cols)
            if cancel_check is not None and c == 0 and r % 8 == 0 and cancel_check():
                raise GenerationCancelledError("Mosaic generation cancelled.")
            use_slash = float(slash_err[cell_i]) <= float(back_err[cell_i])
            best_hst_err = float(slash_err[cell_i] if use_slash else back_err[cell_i])
            p1 = int(s1_arr[cell_i] if use_slash else b1_arr[cell_i])
            p2 = int(s2_arr[cell_i] if use_slash else b2_arr[cell_i])
            sq_i = int(sq_idx_arr[cell_i])
            sq_e = float(sq_err_arr[cell_i])

            if enable_qst:
                q0 = int(qt_arr[cell_i])
                q1 = int(qr_arr[cell_i])
                q2 = int(qb_arr[cell_i])
                q3 = int(ql_arr[cell_i])
                qst_e = float(qst_err_arr[cell_i])
                is_true_qst = not (
                    (q0 == q1 == q2 == q3)
                    or (q0 == q3 and q1 == q2)
                    or (q0 == q1 and q2 == q3)
                )
                if is_true_qst and qst_e < min(sq_e, best_hst_err) * 0.78:
                    cells[f"{c},{r}"] = CellPlacement(
                        block_key=qst_key,
                        slot_fabrics={
                            1: _resolve_override_key((f"{c},{r}:1",), q0),
                            2: _resolve_override_key((f"{c},{r}:2",), q1),
                            3: _resolve_override_key((f"{c},{r}:3",), q2),
                            4: _resolve_override_key((f"{c},{r}:4",), q3),
                        },
                    )
                    qst_count += 1
                    continue

            if p1 != p2 and best_hst_err < sq_e * 0.82:
                f1 = _resolve_override_key((f"{c},{r}:1",), p1)
                f2 = _resolve_override_key((f"{c},{r}:2",), p2)
                cells[f"{c},{r}"] = CellPlacement(
                    block_key=hst_key,
                    rotation_deg=0 if use_slash else 90,
                    slot_fabrics={1: f1, 2: f2},
                )
                hst_count += 1
            else:
                fab_key = _resolve_override_key((f"{c},{r}", f"{c},{r}:1"), sq_i)
                cells[f"{c},{r}"] = CellPlacement(
                    block_key=solid_key,
                    slot_fabrics={1: fab_key},
                )
                sq_count += 1

    elif cell_style == "brick":
        brick_w = cell_in * 2.0
        brick_h = cell_in
        sam_w = max(cols * 8, 64)
        sam_h = max(rows * 4, 32)
        sam_img = img.resize((sam_w, sam_h), Image.Resampling.LANCZOS)
        sam_lab = srgb_to_oklab(np.asarray(sam_img, dtype=np.float64))

        brick_specs: list[tuple[str, float, float, float, float]] = []
        for r in range(rows):
            cy = (r + 0.5) * brick_h
            if r % 2 == 0:
                for c in range(cols):
                    brick_specs.append(
                        (f"brick_{r}_{c}", (c + 0.5) * brick_w, cy, brick_w, brick_h)
                    )
            else:
                brick_specs.append(
                    (f"brick_{r}_0", 0.25 * brick_w, cy, 0.5 * brick_w, brick_h)
                )
                for c in range(cols - 1):
                    brick_specs.append(
                        (
                            f"brick_{r}_{c + 1}",
                            (c + 1.0) * brick_w,
                            cy,
                            brick_w,
                            brick_h,
                        )
                    )
                brick_specs.append(
                    (
                        f"brick_{r}_{cols}",
                        (cols - 0.25) * brick_w,
                        cy,
                        0.5 * brick_w,
                        brick_h,
                    )
                )

        means_lab = np.empty((len(brick_specs), 3), dtype=np.float64)
        for bi, (_bid, cx, cy, bw, bh) in enumerate(brick_specs):
            x0_px = max(0, min(sam_w - 1, math.floor(((cx - bw * 0.5) / doc_width) * sam_w)))
            x1_px = max(
                x0_px + 1, min(sam_w, math.ceil(((cx + bw * 0.5) / doc_width) * sam_w))
            )
            y0_px = max(0, min(sam_h - 1, math.floor(((cy - bh * 0.5) / doc_height) * sam_h)))
            y1_px = max(
                y0_px + 1, min(sam_h, math.ceil(((cy + bh * 0.5) / doc_height) * sam_h))
            )
            means_lab[bi] = sam_lab[y0_px:y1_px, x0_px:x1_px].mean(axis=(0, 1))

        matched = nearest_palette_indices_oklab(
            means_lab, palette_oklab, match_by_value=match_by_value
        )
        for bi, (bid, cx, cy, bw, bh) in enumerate(brick_specs):
            if cancel_check is not None and bi % 256 == 0 and cancel_check():
                raise GenerationCancelledError("Mosaic generation cancelled.")
            fab_key = _resolve_override_key((bid, f"{bid}:1"), int(matched[bi]))
            modular_bricks.append(
                FloatingBlock(
                    id=bid,
                    block_key=solid_key,
                    x_in=cx,
                    y_in=cy,
                    width_in=bw,
                    height_in=bh,
                    slot_fabrics={1: fab_key},
                )
            )
            brick_count += 1

    elif cell_style == "hex":
        sam_w = max(cols * 6, 96)
        sam_h = max(rows * 6, 96)
        sam_img = img.resize((sam_w, sam_h), Image.Resampling.LANCZOS)
        sam_lab = srgb_to_oklab(np.asarray(sam_img, dtype=np.float64))

        hex_spec = GridSpec(
            grid_type="hex",
            cols=cols,
            rows=rows,
            cell_width_in=cell_in,
            cell_height_in=cell_in,
            fit_to_canvas=True,
            orientation="pointy",
        )
        hex_geom = create_grid_geometry(
            hex_spec, canvas_bounds=RectBounds(0.0, 0.0, doc_width, doc_height)
        )
        hex_keys = hex_geom.all_cell_keys()
        means_lab = np.empty((len(hex_keys), 3), dtype=np.float64)

        for hi, hkey in enumerate(hex_keys):
            if cancel_check is not None and hi % 128 == 0 and cancel_check():
                raise GenerationCancelledError("Mosaic generation cancelled.")
            poly_in = hex_geom.cell_polygon(hkey)
            poly_px = [
                (pt[0] / doc_width * sam_w, pt[1] / doc_height * sam_h) for pt in poly_in
            ]
            xs_p = [p[0] for p in poly_px]
            ys_p = [p[1] for p in poly_px]
            px0 = max(0, min(sam_w - 1, math.floor(min(xs_p))))
            px1 = max(px0, min(sam_w - 1, math.ceil(max(xs_p))))
            py0 = max(0, min(sam_h - 1, math.floor(min(ys_p))))
            py1 = max(py0, min(sam_h - 1, math.ceil(max(ys_p))))
            gx, gy = np.meshgrid(
                np.arange(px0, px1 + 1, dtype=np.float64) + 0.5,
                np.arange(py0, py1 + 1, dtype=np.float64) + 0.5,
            )
            mask = _point_in_convex_mask(gx, gy, poly_px)
            if np.any(mask):
                patch_lab = sam_lab[py0 : py1 + 1, px0 : px1 + 1][mask]
                means_lab[hi] = patch_lab.mean(axis=0)
            else:
                cx_px, cy_px = polygon_interior_point(poly_px)
                sx_i = max(0, min(sam_w - 1, round(cx_px)))
                sy_i = max(0, min(sam_h - 1, round(cy_px)))
                means_lab[hi] = sam_lab[sy_i, sx_i]

        matched = nearest_palette_indices_oklab(
            means_lab, palette_oklab, match_by_value=match_by_value
        )
        for hi, hkey in enumerate(hex_keys):
            fab_key = _resolve_override_key((hkey, f"{hkey}:1"), int(matched[hi]))
            cells[hkey] = CellPlacement(
                block_key=hex_key,
                slot_fabrics={1: fab_key},
            )
            hex_count += 1

    if cell_style == "brick":
        grid_spec = GridSpec(
            grid_type="modular",
            cols=cols,
            rows=rows,
            cell_width_in=cell_in * 2.0,
            cell_height_in=cell_in,
            fit_to_canvas=True,
            snap_blocks_together=True,
            snap_increment_in=cell_in,
        )
    elif cell_style == "hex":
        grid_spec = GridSpec(
            grid_type="hex",
            cols=cols,
            rows=rows,
            cell_width_in=cell_in,
            cell_height_in=cell_in,
            fit_to_canvas=True,
            orientation="pointy",
        )
    else:
        grid_spec = GridSpec(
            grid_type="square",
            cols=cols,
            rows=rows,
            cell_width_in=cell_in,
            cell_height_in=cell_in,
            fit_to_canvas=True,
        )

    grid_layer = GridLayer(
        id="layer_1",
        name="Photo Mosaic Top",
        grid_spec=grid_spec,
        cells=cells,
        modular_blocks=modular_bricks,
    )
    doc.add_layer(grid_layer)

    if progress_callback is not None:
        progress_callback(92, "Rendering mosaic preview…")

    preview = _render_mosaic_preview(doc, grid_layer, cell_style, cols=cols, rows=rows)
    used_fabrics, fabric_counts = _collect_mosaic_fabric_stats(doc, grid_layer)

    if progress_callback is not None:
        progress_callback(100, "Done")

    return PhotoMosaicResult(
        document=doc,
        preview_image=preview,
        selected_fabrics=used_fabrics,
        cols=cols,
        rows=rows,
        hst_cell_count=hst_count,
        square_cell_count=sq_count,
        qst_cell_count=qst_count,
        brick_cell_count=brick_count,
        hex_cell_count=hex_count,
        cell_style=cell_style,
        prepared_photo=img,
        fabric_counts=fabric_counts,
    )
