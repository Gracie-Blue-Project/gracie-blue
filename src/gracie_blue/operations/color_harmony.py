from __future__ import annotations

import colorsys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from gracie_blue.models import Fabric, QuiltDocument
from gracie_blue.operations.stash_planner import perceptual_color_distance
from gracie_blue.operations.yardage import QuiltYardageReport, estimate_yardage
from gracie_blue.storage.swatches import analyze_hex_color

# ======================================================================
# 1. Live Light / Medium / Dark Value Distribution
# ======================================================================


@dataclass(frozen=True)
class ValueDistribution:
    """Area-weighted Light / Medium / Dark tonal value breakdown of a quilt."""

    light_pct: float
    medium_pct: float
    dark_pct: float
    total_area_sq_in: float
    fabric_count: int
    contrast_hint: str

    @property
    def is_empty(self) -> bool:
        return self.total_area_sq_in <= 1e-6


def compute_quilt_value_distribution(
    doc: QuiltDocument,
    *,
    include_hidden: bool = False,
    report: QuiltYardageReport | None = None,
) -> ValueDistribution:
    """Compute area-weighted Light / Medium / Dark percentages across all visible quilt pieces."""
    if report is None:
        report = estimate_yardage(doc, waste_factor=1.0, include_hidden=include_hidden)
    if not report.entries:
        return ValueDistribution(
            light_pct=0.0,
            medium_pct=0.0,
            dark_pct=0.0,
            total_area_sq_in=0.0,
            fabric_count=0,
            contrast_hint="Place blocks or paint fabrics to measure tonal value contrast",
        )

    light_area = 0.0
    med_area = 0.0
    dark_area = 0.0
    for entry in report.entries:
        area = max(0.0, entry.finished_area_sq_in)
        if area <= 1e-6:
            continue
        fab = doc.fabrics.get(entry.fabric_id)
        val = (
            fab.color_value
            if (fab is not None and fab.color_value is not None)
            else analyze_hex_color(entry.color_hex)[1]
        )
        if val >= 67.0:
            light_area += area
        elif val <= 33.0:
            dark_area += area
        else:
            med_area += area

    total = light_area + med_area + dark_area
    if total <= 1e-6:
        return ValueDistribution(
            light_pct=0.0,
            medium_pct=0.0,
            dark_pct=0.0,
            total_area_sq_in=0.0,
            fabric_count=0,
            contrast_hint="Place blocks or paint fabrics to measure tonal value contrast",
        )

    light_pct = round((light_area / total) * 100.0, 1)
    dark_pct = round((dark_area / total) * 100.0, 1)
    med_pct = round(max(0.0, 100.0 - light_pct - dark_pct), 1)

    if med_pct >= 70.0:
        hint = "Heavy medium values — add bright lights or deep darks for sparkle"
    elif light_pct >= 75.0:
        hint = "Mostly light / low-volume — add a dark accent for focal contrast"
    elif dark_pct >= 75.0:
        hint = "Mostly dark values — add a light accent to let seams pop"
    elif light_pct >= 15.0 and dark_pct >= 15.0:
        hint = "Balanced Light / Medium / Dark contrast"
    else:
        hint = "Moderate contrast — toggle Grayscale (Ctrl+Shift+G) to inspect focal zones"

    return ValueDistribution(
        light_pct=light_pct,
        medium_pct=med_pct,
        dark_pct=dark_pct,
        total_area_sq_in=round(total, 2),
        fabric_count=len(report.entries),
        contrast_hint=hint,
    )


# ======================================================================
# 2. Hero Print -> Matching Palette Extractor
# ======================================================================


@dataclass(frozen=True)
class ExtractedSwatchColor:
    """One dominant color extracted from a hero print (or harmony wheel for solids)."""

    color_hex: str
    coverage_pct: float
    value_pct: float
    role_label: str


@dataclass(frozen=True)
class HeroPaletteMatch:
    """A library fabric matched to one extracted hero print color."""

    extracted: ExtractedSwatchColor
    matched_fabric: Fabric
    color_distance: float
    in_stash: bool


@dataclass(frozen=True)
class HeroPaletteResult:
    """Complete extracted palette and library/stash solid suggestions for a hero fabric."""

    source_fabric_name: str
    used_image: bool
    extracted_colors: list[ExtractedSwatchColor] = field(default_factory=list)
    matches: list[HeroPaletteMatch] = field(default_factory=list)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def _extract_dominant_colors_from_image(
    img: Image.Image,
    *,
    num_colors: int = 5,
) -> list[ExtractedSwatchColor]:
    k = max(2, min(8, int(num_colors)))
    small = img.convert("RGB")
    small.thumbnail((160, 160), Image.Resampling.BILINEAR)
    quantized = small.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    counts = quantized.getcolors(maxcolors=k * 4) or []
    total_px = max(1, sum(c for c, _idx in counts))
    counts.sort(key=lambda pair: -pair[0])

    extracted: list[ExtractedSwatchColor] = []
    for count, pal_idx in counts[:k]:
        base = int(pal_idx) * 3
        if base + 2 >= len(palette):
            continue
        hex_str = _rgb_to_hex(palette[base], palette[base + 1], palette[base + 2])
        _hue, val = analyze_hex_color(hex_str)
        pct = round((count / total_px) * 100.0, 1)
        role = "Light" if val >= 67.0 else ("Dark" if val <= 33.0 else "Medium")
        extracted.append(
            ExtractedSwatchColor(
                color_hex=hex_str,
                coverage_pct=pct,
                value_pct=val,
                role_label=role,
            )
        )
    return extracted


def _solid_harmony_colors(color_hex: str) -> list[ExtractedSwatchColor]:
    cleaned = color_hex.strip().lstrip("#")
    if len(cleaned) != 6:
        cleaned = "2B4C7E"
    r = int(cleaned[0:2], 16) / 255.0
    g = int(cleaned[2:4], 16) / 255.0
    b = int(cleaned[4:6], 16) / 255.0
    h, s, v = colorsys.rgb_to_hsv(r, g, b)

    specs = (
        ("Base", h, s, v, 30.0),
        ("Light Tint", h, max(0.08, s * 0.35), min(0.96, max(v + 0.30, 0.85)), 25.0),
        ("Deep Shade", h, min(1.0, s * 1.15), max(0.18, v * 0.48), 20.0),
        ("Complement", (h + 0.5) % 1.0, max(0.25, s * 0.85), max(0.35, min(0.85, v)), 15.0),
        ("Analogous", (h + 0.09) % 1.0, max(0.20, s * 0.90), max(0.35, min(0.88, v)), 10.0),
    )
    out: list[ExtractedSwatchColor] = []
    for role, hh, ss, vv, pct in specs:
        rr, gg, bb = colorsys.hsv_to_rgb(hh, ss, vv)
        hx = _rgb_to_hex(round(rr * 255), round(gg * 255), round(bb * 255))
        _hd, val = analyze_hex_color(hx)
        out.append(
            ExtractedSwatchColor(
                color_hex=hx,
                coverage_pct=pct,
                value_pct=val,
                role_label=role,
            )
        )
    return out


def extract_hero_print_palette(
    fabric: Fabric,
    library_fabrics: Sequence[Fabric],
    *,
    num_colors: int = 5,
    stash_ids: set[int] | None = None,
    solids_only: bool = True,
) -> HeroPaletteResult:
    """Extract 4–6 dominant colors from a hero print and match coordinating library/stash solids."""
    img_path_str = fabric.image_path or fabric.thumb_path
    used_image = False
    extracted: list[ExtractedSwatchColor] = []

    if img_path_str:
        p = Path(img_path_str)
        if p.is_file():
            try:
                with Image.open(p) as img:
                    extracted = _extract_dominant_colors_from_image(img, num_colors=num_colors)
                    used_image = bool(extracted)
            except Exception:
                extracted = []

    if not extracted:
        extracted = _solid_harmony_colors(fabric.color_hex)

    owned_ids = stash_ids or set()
    pool = [
        f
        for f in library_fabrics
        if f.name != fabric.name
        and (not solids_only or f.fabric_type in ("solid", "blender"))
    ]
    if not pool:
        pool = [f for f in library_fabrics if f.name != fabric.name]

    matches: list[HeroPaletteMatch] = []
    used_names: set[str] = set()
    for col in extracted:
        if not pool:
            break
        unused = [f for f in pool if f.name not in used_names]
        candidates = unused or pool
        best = min(
            candidates,
            key=lambda f: (
                perceptual_color_distance(col.color_hex, f.color_hex)
                - (18.0 if (f.source_library_id in owned_ids) else 0.0)
            ),
        )
        used_names.add(best.name)
        dist = perceptual_color_distance(col.color_hex, best.color_hex)
        matches.append(
            HeroPaletteMatch(
                extracted=col,
                matched_fabric=best,
                color_distance=round(dist, 2),
                in_stash=best.source_library_id in owned_ids,
            )
        )

    return HeroPaletteResult(
        source_fabric_name=fabric.name,
        used_image=used_image,
        extracted_colors=extracted,
        matches=matches,
    )
