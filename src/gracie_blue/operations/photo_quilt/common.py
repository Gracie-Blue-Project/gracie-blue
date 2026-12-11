from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps

from gracie_blue.models import (
    Fabric,
    FPPPattern,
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
