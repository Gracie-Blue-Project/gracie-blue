from __future__ import annotations

import colorsys
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from gracie_blue.models import (
    Fabric,
    FreeformLayer,
    GridLayer,
    QuiltDocument,
    is_sketch_fabric,
    normalize_hex_color,
)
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


# ======================================================================
# 3. Artist Sketch Color Palette & CIELAB Closest-Fabric Matching
# ======================================================================

# 48 curated quilting sketch colors (6 rows x 8 columns: Neutrals + Warm-to-Cool spectrum)
SKETCH_COLOR_PALETTE: tuple[tuple[str, str], ...] = (
    # Row 1: Crisp Neutrals & Earth Tones
    ("Snow", "#FAF9F5"),
    ("Cream", "#F2EAD9"),
    ("Linen", "#DFD3BF"),
    ("Warm Gray", "#B7B1A8"),
    ("Pewter", "#7D828A"),
    ("Charcoal", "#3F454E"),
    ("Espresso", "#4E3829"),
    ("Ink Black", "#1C1F24"),
    # Row 2: Reds, Corals & Blushes
    ("Blush", "#F7D3D1"),
    ("Rose", "#E5989B"),
    ("Coral", "#E76F51"),
    ("Poppy", "#D63A32"),
    ("Crimson", "#A41E22"),
    ("Berry", "#8C274C"),
    ("Burgundy", "#5C1B2C"),
    ("Terracotta", "#B85D3B"),
    # Row 3: Apricots, Ochres & Golds
    ("Peach", "#FAD2B8"),
    ("Apricot", "#F4A261"),
    ("Tangerine", "#E87A24"),
    ("Buttercup", "#F8E18C"),
    ("Marigold", "#F2C14E"),
    ("Ochre", "#C88A2B"),
    ("Mustard", "#A9751D"),
    ("Rust", "#9B461F"),
    # Row 4: Greens, Sages & Olives
    ("Mint", "#CDE7D8"),
    ("Pistachio", "#B8D5A3"),
    ("Sage", "#8FA987"),
    ("Moss", "#6B8356"),
    ("Meadow", "#4C9A5A"),
    ("Emerald", "#1F7A54"),
    ("Pine", "#1E4D3B"),
    ("Olive", "#5F662E"),
    # Row 5: Aquas, Teals & Sky Blues
    ("Ice Blue", "#D9ECF5"),
    ("Aqua", "#9EDCE0"),
    ("Turquoise", "#46B3B9"),
    ("Teal", "#1F7E8A"),
    ("Deep Peacock", "#145365"),
    ("Sky", "#8CBCE8"),
    ("Cornflower", "#4B86C5"),
    ("Cerulean", "#2663A8"),
    # Row 6: Indigos, Navies & Violets
    ("Periwinkle", "#A3AEE0"),
    ("Denim", "#465E85"),
    ("Indigo", "#2B4C7E"),
    ("Midnight Navy", "#1B2A4A"),
    ("Lavender", "#D4C2E8"),
    ("Orchid", "#B07CC6"),
    ("Plum", "#6D3B78"),
    ("Aubergine", "#3E1E4A"),
)


def _srgb_to_lab(color_hex: str) -> tuple[float, float, float]:
    """Convert ``#RRGGBB`` sRGB into CIE L*a*b* (D65 illuminant)."""
    norm = normalize_hex_color(color_hex).lstrip("#")
    r_s = int(norm[0:2], 16) / 255.0
    g_s = int(norm[2:4], 16) / 255.0
    b_s = int(norm[4:6], 16) / 255.0

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = _lin(r_s), _lin(g_s), _lin(b_s)
    # sRGB to XYZ (D65)
    x = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) / 0.95047
    y = r * 0.2126729 + g * 0.7151522 + b * 0.0721750
    z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) / 1.08883

    def _f(t: float) -> float:
        return t ** (1.0 / 3.0) if t > 0.008856 else (7.787 * t) + (16.0 / 116.0)

    fx, fy, fz = _f(x), _f(y), _f(z)
    l_star = 116.0 * fy - 16.0
    a_star = 500.0 * (fx - fy)
    b_star = 200.0 * (fy - fz)
    return (l_star, a_star, b_star)


def cielab_distance(hex_a: str, hex_b: str) -> float:
    """Return perceptual CIE L*a*b* Delta-E (ΔE76) color distance."""
    l1, a1, b1 = _srgb_to_lab(hex_a)
    l2, a2, b2 = _srgb_to_lab(hex_b)
    return math.sqrt((l1 - l2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2)


def _match_quality_label(delta_e: float) -> str:
    if delta_e < 4.5:
        return "Near-Exact"
    if delta_e < 10.0:
        return "Very Close"
    if delta_e < 18.0:
        return "Close"
    if delta_e < 30.0:
        return "Similar"
    return "Approximate"


@dataclass(frozen=True)
class ClosestFabricMatch:
    """Ranked real-fabric candidate closest in color to a target swatch or sketch color."""

    fabric: Fabric
    delta_e: float
    similarity_pct: int
    match_label: str
    in_stash: bool


def find_closest_fabrics(
    target_hex: str,
    library_fabrics: Sequence[Fabric],
    *,
    limit: int = 8,
    stash_ids: set[int] | None = None,
    manufacturer: str | None = None,
    solids_only: bool = False,
    stash_only: bool = False,
    exclude_sketch: bool = True,
    exclude_name: str | None = None,
) -> list[ClosestFabricMatch]:
    """Rank real fabrics by CIE L*a*b* perceptual closeness to ``target_hex``."""
    owned_ids = stash_ids or set()
    mfr_norm = (manufacturer or "").strip().lower()
    target_lab = _srgb_to_lab(target_hex)

    scored: list[tuple[float, int, str, ClosestFabricMatch]] = []
    for fab in library_fabrics:
        if exclude_sketch and is_sketch_fabric(fab):
            continue
        if exclude_name and fab.name == exclude_name:
            continue
        if solids_only and fab.fabric_type not in ("solid", "blender"):
            continue
        in_stash = fab.source_library_id is not None and fab.source_library_id in owned_ids
        if stash_only and not in_stash:
            continue
        if mfr_norm and (fab.manufacturer or "").strip().lower() != mfr_norm:
            continue

        fl, fa, fb = _srgb_to_lab(fab.color_hex)
        de = math.sqrt(
            (target_lab[0] - fl) ** 2
            + (target_lab[1] - fa) ** 2
            + (target_lab[2] - fb) ** 2
        )
        sim = max(0, min(100, round(100.0 - de * 1.35)))
        match = ClosestFabricMatch(
            fabric=fab,
            delta_e=round(de, 2),
            similarity_pct=sim,
            match_label=_match_quality_label(de),
            in_stash=in_stash,
        )
        scored.append((de, 0 if in_stash else 1, fab.name.lower(), match))

    scored.sort(key=lambda row: (row[0], row[1], row[2]))
    return [row[3] for row in scored[: max(1, int(limit))]]


def find_sketch_fabrics_in_document(doc: QuiltDocument) -> list[tuple[str, Fabric]]:
    """Return ``(fabric_id, Fabric)`` pairs for all Sketch Colors actively used on the quilt."""
    report = estimate_yardage(doc, waste_factor=1.0, include_hidden=True)
    used_ids = {entry.fabric_id for entry in report.entries if entry.piece_count > 0}
    out: list[tuple[str, Fabric]] = []
    for fid, fab in doc.fabrics.items():
        if is_sketch_fabric(fab) and (fid in used_ids or not used_ids):
            if fid in used_ids:
                out.append((fid, fab))
    return out


# ======================================================================
# 4. Auto-Detected Quilt Block Color Variations & Slot Cycling
# ======================================================================


@dataclass(frozen=True)
class QuiltBlockVariant:
    """Unique color-slot variation of a block currently placed on a quilt."""

    block_name: str
    slot_fabrics: dict[int, Fabric]
    usage_count: int
    label: str


def cycle_slot_fabrics(
    slot_fabrics: dict[int, Fabric],
    slots: Sequence[int],
) -> dict[int, Fabric]:
    """Rotate assigned slot fabrics forward by one position (1->2->...->N->1).

    For 2-slot blocks this swaps Light <-> Dark for instant positive/negative blocks.
    """
    ordered = [s for s in slots if s in slot_fabrics]
    if len(ordered) < 2:
        return dict(slot_fabrics)
    rotated = dict(slot_fabrics)
    vals = [slot_fabrics[s] for s in ordered]
    shifted = vals[1:] + vals[:1]
    for s, fab in zip(ordered, shifted, strict=True):
        rotated[s] = fab
    return rotated


def _resolve_placement_slot_fabrics(
    doc: QuiltDocument,
    block_key: str,
    slot_fabrics: dict[int, str],
    patch_overrides: dict[int, str],
) -> dict[int, Fabric]:
    blk = doc.blocks.get(block_key)
    if blk is None:
        return {}
    resolved: dict[int, Fabric] = {}
    for slot in blk.color_slots():
        fid = slot_fabrics.get(slot)
        # If every patch in this slot shares the same override, reflect that override
        slot_patch_indices = [p.patch_index for p in blk.patches if p.color_slot == slot]
        override_fids = {
            patch_overrides[idx]
            for idx in slot_patch_indices
            if idx in patch_overrides
        }
        if len(override_fids) == 1 and all(idx in patch_overrides for idx in slot_patch_indices):
            fid = next(iter(override_fids))
        if fid and fid in doc.fabrics:
            resolved[slot] = doc.fabrics[fid]
    return resolved


def extract_quilt_block_variants(
    doc: QuiltDocument,
    block_name: str,
) -> list[QuiltBlockVariant]:
    """Return deduplicated colorings of ``block_name`` currently used anywhere on ``doc``."""
    if not block_name:
        return []
    counts: dict[tuple[tuple[int, str, str], ...], int] = {}
    samples: dict[tuple[tuple[int, str, str], ...], dict[int, Fabric]] = {}

    def _record(block_key: str, slot_fids: dict[int, str], overrides: dict[int, str]) -> None:
        blk = doc.blocks.get(block_key)
        if blk is None or blk.name != block_name:
            return
        mapping = _resolve_placement_slot_fabrics(doc, block_key, slot_fids, overrides)
        if not mapping:
            return
        sig = tuple(
            (slot, fab.name, fab.color_hex.upper())
            for slot, fab in sorted(mapping.items())
        )
        counts[sig] = counts.get(sig, 0) + 1
        samples.setdefault(sig, mapping)

    for layer in doc.layers:
        if isinstance(layer, GridLayer):
            for placement in layer.cells.values():
                _record(placement.block_key, placement.slot_fabrics, placement.patch_overrides)
            for fb in layer.modular_blocks:
                _record(fb.block_key, fb.slot_fabrics, fb.patch_overrides)
        elif isinstance(layer, FreeformLayer):
            for fb in layer.blocks:
                _record(fb.block_key, fb.slot_fabrics, fb.patch_overrides)

    variants: list[QuiltBlockVariant] = []
    for sig, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        mapping = samples[sig]
        names = [mapping[s].name for s in sorted(mapping)]
        short_names = [n.replace("Kona ", "").replace("Sketch: ", "") for n in names[:3]]
        summary = " / ".join(short_names)
        if len(names) > 3:
            summary += f" +{len(names) - 3}"
        label = f"{summary} ({count}×)"
        variants.append(
            QuiltBlockVariant(
                block_name=block_name,
                slot_fabrics=mapping,
                usage_count=count,
                label=label,
            )
        )
    return variants
