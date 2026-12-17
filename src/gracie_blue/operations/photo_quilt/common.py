from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image, ImageOps

from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
    Patch,
    QuiltDocument,
    block_boundary_polygon,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    FocusRegion,
    PhotoAdjustments,
    apply_photo_adjustments,
    build_focus_weight_grid,
    kmeans_oklab_weighted,
    oklab_dist_sq,
    rgb_tuple_to_oklab,
    srgb_to_oklab,
)

MosaicCellStyle = Literal["square", "hst", "qst", "brick", "hex"]
FPPSectionLayout = Literal["1", "2v", "2h", "4"]
FPPSectionMode = Literal["grid", "organic"]
PhotoFitMode = Literal["crop", "fit"]


@dataclass(frozen=True)
class PhotoMosaicResult:
    """Output of Photo-to-Mosaic quilt generation."""

    document: QuiltDocument
    preview_image: Image.Image
    selected_fabrics: list[Fabric] = field(default_factory=list)
    cols: int = 0
    rows: int = 0
    hst_cell_count: int = 0
    square_cell_count: int = 0
    qst_cell_count: int = 0
    brick_cell_count: int = 0
    hex_cell_count: int = 0
    cell_style: MosaicCellStyle = "square"
    prepared_photo: Image.Image | None = None
    fabric_counts: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class PhotoFPPResult:
    """Output of Zero-Y-Seam BSP Photo-to-FPP generation."""

    pattern: FPPPattern
    preview_image: Image.Image
    selected_fabrics: list[Fabric] = field(default_factory=list)
    all_sections_valid: bool = True
    validation_messages: list[str] = field(default_factory=list)
    prepared_photo: Image.Image | None = None
    fabric_counts: dict[str, int] = field(default_factory=dict)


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
    """Redmean-weighted perceptual RGB squared distance (kept for backward compatibility)."""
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


def _palette_oklab_array(
    palette: Sequence[tuple[Fabric, tuple[int, int, int], float]],
) -> np.ndarray:
    """Return ``(K, 3)`` OKLab array corresponding to palette entries."""
    rgbs = np.array([entry[1] for entry in palette], dtype=np.float64)
    return srgb_to_oklab(rgbs)


def _load_and_prepare_image(
    source: Path | str | Image.Image,
    *,
    target_aspect: float,
    fit_mode: PhotoFitMode = "crop",
    adjustments: PhotoAdjustments | None = None,
) -> Image.Image:
    if isinstance(source, Image.Image):
        img = source.convert("RGB")
    else:
        with Image.open(source) as raw:
            img = ImageOps.exif_transpose(raw).convert("RGB")

    iw, ih = img.size
    if iw <= 0 or ih <= 0:
        raise ValueError("Source image has invalid dimensions.")

    if adjustments is not None and adjustments.crop_norm is not None:
        nx, ny, nw, nh = adjustments.crop_norm
        x0 = max(0, min(iw - 1, round(nx * iw)))
        y0 = max(0, min(ih - 1, round(ny * ih)))
        x1 = max(x0 + 1, min(iw, round((nx + nw) * iw)))
        y1 = max(y0 + 1, min(ih, round((ny + nh) * ih)))
        if (x0, y0, x1, y1) != (0, 0, iw, ih):
            img = img.crop((x0, y0, x1, y1))
            iw, ih = img.size

    src_aspect = iw / ih
    if fit_mode == "crop" and abs(src_aspect - target_aspect) > 1e-3:
        if src_aspect > target_aspect:
            new_w = max(1, round(ih * target_aspect))
            left = (iw - new_w) // 2
            img = img.crop((left, 0, left + new_w, ih))
        elif src_aspect < target_aspect:
            new_h = max(1, round(iw / target_aspect))
            top = (ih - new_h) // 2
            img = img.crop((0, top, iw, top + new_h))

    return apply_photo_adjustments(img, adjustments)


def _select_best_fabric_subset(
    img: Image.Image,
    fabric_pool: Sequence[Fabric],
    *,
    max_fabrics: int = 12,
    match_by_value: bool = False,
    locked_fabrics: Sequence[str] = (),
    excluded_fabrics: Sequence[str] = (),
    focus_region: FocusRegion | None = None,
    fabric_swaps: dict[str, str] | None = None,
) -> list[tuple[Fabric, tuple[int, int, int], float]]:
    """Choose up to max_fabrics from fabric_pool using perceptual OKLab clustering & constraints."""
    if not fabric_pool:
        raise ValueError("Fabric pool must contain at least one fabric.")

    locked_set = set(locked_fabrics)
    excluded_set = set(excluded_fabrics) - locked_set
    filtered_pool = [f for f in fabric_pool if f.name not in excluded_set]
    if not filtered_pool:
        filtered_pool = list(fabric_pool)

    pool_entries: list[tuple[Fabric, tuple[int, int, int], float]] = []
    pool_oklab_list: list[tuple[float, float, float]] = []
    for fab in filtered_pool:
        rgb = _hex_to_rgb(fab.color_hex)
        lab = rgb_tuple_to_oklab((float(rgb[0]), float(rgb[1]), float(rgb[2])))
        pool_entries.append((fab, rgb, lab[0] * 100.0))
        pool_oklab_list.append(lab)
    pool_oklab = np.array(pool_oklab_list, dtype=np.float64)

    locked_entries: list[tuple[Fabric, tuple[int, int, int], float]] = []
    used_names: set[str] = set()
    for entry in pool_entries:
        if entry[0].name in locked_set and entry[0].name not in used_names:
            locked_entries.append(entry)
            used_names.add(entry[0].name)

    min_limit = min(2, len(pool_entries))
    limit = max(min_limit, len(locked_entries), min(int(max_fabrics), len(pool_entries)))

    chosen: list[tuple[Fabric, tuple[int, int, int], float]] = list(locked_entries)

    if len(chosen) < limit:
        small = img.copy()
        small.thumbnail((120, 120), Image.Resampling.BILINEAR)
        arr_rgb = np.asarray(small, dtype=np.float64)
        sh, sw, _ = arr_rgb.shape
        arr_lab = srgb_to_oklab(arr_rgb).reshape(-1, 3)
        weights = build_focus_weight_grid(sw, sh, focus_region).reshape(-1)

        if match_by_value:
            # Spread across weighted OKLab L quantiles of the photo, picking closest unused fabrics
            remaining = limit - len(chosen)
            if len(pool_entries) <= limit:
                for entry in pool_entries:
                    if entry[0].name not in used_names:
                        chosen.append(entry)
                        used_names.add(entry[0].name)
            else:
                l_vals = arr_lab[:, 0]
                order = np.argsort(l_vals)
                sorted_l = l_vals[order]
                sorted_w = weights[order]
                cum_w = np.cumsum(sorted_w)
                total_w = float(cum_w[-1]) if len(cum_w) > 0 else 1.0
                q_targets = (
                    np.linspace(0.05, 0.95, remaining) * total_w
                    if remaining > 1
                    else np.array([0.5 * total_w])
                )
                for qt in q_targets:
                    if len(chosen) >= limit:
                        break
                    pos = min(len(sorted_l) - 1, int(np.searchsorted(cum_w, qt)))
                    target_l = float(sorted_l[pos])
                    best_entry: tuple[Fabric, tuple[int, int, int], float] | None = None
                    best_dl = float("inf")
                    for idx, entry in enumerate(pool_entries):
                        if entry[0].name in used_names:
                            continue
                        dl = abs(float(pool_oklab[idx, 0]) - target_l)
                        if dl < best_dl:
                            best_dl = dl
                            best_entry = entry
                    if best_entry is not None:
                        chosen.append(best_entry)
                        used_names.add(best_entry[0].name)
        else:
            k = max(limit, min(limit * 2, 32))
            centers, _cluster_w = kmeans_oklab_weighted(arr_lab, weights, k, max_iter=10, seed=0)
            for center in centers:
                if len(chosen) >= limit:
                    break
                c_tup = (float(center[0]), float(center[1]), float(center[2]))
                best_entry = None
                best_dist = float("inf")
                for idx, entry in enumerate(pool_entries):
                    if entry[0].name in used_names:
                        continue
                    p_tup = (
                        float(pool_oklab[idx, 0]),
                        float(pool_oklab[idx, 1]),
                        float(pool_oklab[idx, 2]),
                    )
                    d = oklab_dist_sq(c_tup, p_tup)
                    if d < best_dist:
                        best_dist = d
                        best_entry = entry
                if best_entry is not None:
                    chosen.append(best_entry)
                    used_names.add(best_entry[0].name)

    if len(chosen) < min_limit:
        for entry in pool_entries:
            if entry[0].name not in used_names:
                chosen.append(entry)
                used_names.add(entry[0].name)
                if len(chosen) >= min(limit, len(pool_entries)):
                    break

    if fabric_swaps:
        full_by_name = {f.name: f for f in fabric_pool}
        swapped: list[tuple[Fabric, tuple[int, int, int], float]] = []
        seen_swap: set[str] = set()
        for entry in chosen:
            target_name = fabric_swaps.get(entry[0].name)
            if target_name and target_name in full_by_name:
                rep = full_by_name[target_name]
                if rep.name not in seen_swap:
                    rgb = _hex_to_rgb(rep.color_hex)
                    lab = rgb_tuple_to_oklab((float(rgb[0]), float(rgb[1]), float(rgb[2])))
                    swapped.append((rep, rgb, lab[0] * 100.0))
                    seen_swap.add(rep.name)
            elif entry[0].name not in seen_swap:
                swapped.append(entry)
                seen_swap.add(entry[0].name)
        chosen = swapped

    return chosen


def _nearest_palette_idx(
    rgb: tuple[float, float, float],
    palette: list[tuple[Fabric, tuple[int, int, int], float]],
    *,
    match_by_value: bool = False,
) -> int:
    target_lab = rgb_tuple_to_oklab(rgb)
    if match_by_value:
        lum_pct = target_lab[0] * 100.0
        best_i = 0
        best_d = abs(lum_pct - palette[0][2])
        for i in range(1, len(palette)):
            d = abs(lum_pct - palette[i][2])
            if d < best_d:
                best_d = d
                best_i = i
        return best_i

    best_i = 0
    p0 = palette[0][1]
    best_d = oklab_dist_sq(
        target_lab, rgb_tuple_to_oklab((float(p0[0]), float(p0[1]), float(p0[2])))
    )
    for i in range(1, len(palette)):
        pr = palette[i][1]
        d = oklab_dist_sq(
            target_lab, rgb_tuple_to_oklab((float(pr[0]), float(pr[1]), float(pr[2])))
        )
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


def _qst_block() -> Block:
    return Block(
        name="Quarter-Square Triangle",
        geometry_family="square",
        grid_cols=1,
        grid_rows=1,
        is_builtin=True,
        patches=[
            Patch(
                patch_index=0,
                points=[(0.0, 0.0), (1.0, 0.0), (0.5, 0.5)],
                color_slot=1,
            ),
            Patch(
                patch_index=1,
                points=[(1.0, 0.0), (1.0, 1.0), (0.5, 0.5)],
                color_slot=2,
            ),
            Patch(
                patch_index=2,
                points=[(1.0, 1.0), (0.0, 1.0), (0.5, 0.5)],
                color_slot=3,
            ),
            Patch(
                patch_index=3,
                points=[(0.0, 1.0), (0.0, 0.0), (0.5, 0.5)],
                color_slot=4,
            ),
        ],
    )


def _solid_hex_block() -> Block:
    return Block(
        name="Solid Hexagon",
        geometry_family="hex",
        grid_cols=1,
        grid_rows=1,
        is_builtin=True,
        patches=[
            Patch(
                patch_index=0,
                points=block_boundary_polygon("hex"),
                color_slot=1,
            )
        ],
    )
