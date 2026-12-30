"""Built-in quilting cotton Solid Color Cards, CSV/JSON importer & OKLab ΔE matcher."""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from gracie_blue.models import Fabric, normalize_hex_color


@dataclass(frozen=True)
class SolidCardSwatch:
    """Single solid quilting cotton swatch from a built-in or imported color card."""

    code: str
    name: str
    manufacturer: str
    collection: str
    color_hex: str

    def to_fabric(self, *, width_in: float = 42.0) -> Fabric:
        return Fabric(
            name=f"{self.name} ({self.code})" if self.code else self.name,
            color_hex=normalize_hex_color(self.color_hex),
            manufacturer=self.manufacturer,
            collection=self.collection,
            fabric_type="solid",
            width_in=width_in,
            swatch_scale_in=6.0,
        )


# Curated 126-swatch Studio Solid Cotton Color Card spanning all quilting value & hue families
_RAW_STUDIO_SOLIDS: tuple[tuple[str, str, str], ...] = (
    # Neutrals: Whites, Creams, Grays, Charcoal, Black (18)
    ("SC-001", "Bright White", "#FFFFFF"),
    ("SC-002", "Snow Cotton", "#F8F9FA"),
    ("SC-003", "Soft Ivory", "#F7F4EC"),
    ("SC-004", "Warm Linen", "#EDE6D6"),
    ("SC-005", "Natural Oat", "#E2D7C3"),
    ("SC-006", "Parchment", "#D8CCB8"),
    ("SC-007", "Putty Sand", "#C9BDA8"),
    ("SC-008", "Pearl Gray", "#E5E7EB"),
    ("SC-009", "Cloud Gray", "#D1D5DB"),
    ("SC-010", "Mist Gray", "#B4BCC8"),
    ("SC-011", "Pewter", "#94A3B8"),
    ("SC-012", "Storm Gray", "#7A8390"),
    ("SC-013", "Slate", "#64748B"),
    ("SC-014", "Graphite", "#4B5563"),
    ("SC-015", "Charcoal", "#374151"),
    ("SC-016", "Iron", "#272B33"),
    ("SC-017", "Soft Black", "#1A1D24"),
    ("SC-018", "Jet Black", "#0F1115"),
    # Pinks, Blushes, Roses & Magentas (18)
    ("SC-021", "Petal Blush", "#FCE7F3"),
    ("SC-022", "Baby Pink", "#FBCFE8"),
    ("SC-023", "Shell Pink", "#F9A8D4"),
    ("SC-024", "Peony", "#F472B6"),
    ("SC-025", "Carnation", "#EC4899"),
    ("SC-026", "Raspberry", "#DB2777"),
    ("SC-027", "Hibiscus", "#BE185D"),
    ("SC-028", "Wineberry", "#9D174D"),
    ("SC-029", "Dusty Rose", "#D8A4A8"),
    ("SC-030", "Antique Mauve", "#BA7E86"),
    ("SC-031", "Rosewood", "#9B5A64"),
    ("SC-032", "Mulberry", "#7B3A4B"),
    ("SC-033", "Blush Peach", "#FBD3C2"),
    ("SC-034", "Apricot Coral", "#F6A58A"),
    ("SC-035", "Salmon", "#F0806C"),
    ("SC-036", "Coral Reef", "#EA5F52"),
    ("SC-037", "Watermelon", "#E1445A"),
    ("SC-038", "Fuchsia Pop", "#C0267A"),
    # Reds, Scarlets, Crimsons & Burgundies (14)
    ("SC-041", "Poppy Red", "#EF4444"),
    ("SC-042", "Tomato", "#E53935"),
    ("SC-043", "Cherry Red", "#DC2626"),
    ("SC-044", "Barn Red", "#C62828"),
    ("SC-045", "Cardinal", "#B91C1C"),
    ("SC-046", "Ruby", "#991B1B"),
    ("SC-047", "Crimson", "#881337"),
    ("SC-048", "Garnet", "#7F1D1D"),
    ("SC-049", "Burgundy", "#641827"),
    ("SC-050", "Merlot", "#4C1120"),
    ("SC-051", "Brick", "#A63A2E"),
    ("SC-052", "Terracotta", "#C2593F"),
    ("SC-053", "Clay", "#B4654A"),
    ("SC-054", "Rust", "#9A3412"),
    # Oranges, Amber, Golds & Yellows (20)
    ("SC-061", "Buttercream", "#FEF9C3"),
    ("SC-062", "Lemon Ice", "#FEF08A"),
    ("SC-063", "Daffodil", "#FDE047"),
    ("SC-064", "Sunflower", "#FACC15"),
    ("SC-065", "Marigold", "#EAB308"),
    ("SC-066", "Mustard", "#CA8A04"),
    ("SC-067", "Ochre", "#B47A18"),
    ("SC-068", "Honey Gold", "#F59E0B"),
    ("SC-069", "Amber", "#D97706"),
    ("SC-070", "Bronze Gold", "#B45309"),
    ("SC-071", "Cantaloupe", "#FDBA74"),
    ("SC-072", "Tangerine", "#FB923C"),
    ("SC-073", "Citrus Orange", "#F97316"),
    ("SC-074", "Pumpkin", "#EA580C"),
    ("SC-075", "Persimmon", "#DC4A12"),
    ("SC-076", "Burnt Orange", "#C2410C"),
    ("SC-077", "Cinnamon", "#A1461D"),
    ("SC-078", "Peach", "#FED7AA"),
    ("SC-079", "Nectar", "#F6C28B"),
    ("SC-080", "Ginger", "#C87D44"),
    # Greens: Mints, Sages, Olives, Emeralds & Pine (20)
    ("SC-081", "Mint Tint", "#DCFCE7"),
    ("SC-082", "Seafoam", "#BBF7D0"),
    ("SC-083", "Pistachio", "#C7DC9B"),
    ("SC-084", "Spring Lime", "#A3E635"),
    ("SC-085", "Chartreuse", "#84CC16"),
    ("SC-086", "Fern", "#65A30D"),
    ("SC-087", "Moss", "#4D7C0F"),
    ("SC-088", "Olive", "#556B2F"),
    ("SC-089", "Sage", "#94A893"),
    ("SC-090", "Eucalyptus", "#6E9075"),
    ("SC-091", "Celadon", "#A7C4B5"),
    ("SC-092", "Jade", "#52A482"),
    ("SC-093", "Clover", "#22C55E"),
    ("SC-094", "Kelly Green", "#16A34A"),
    ("SC-095", "Emerald", "#059669"),
    ("SC-096", "Forest", "#15803D"),
    ("SC-097", "Hunter", "#166534"),
    ("SC-098", "Evergreen", "#14532D"),
    ("SC-099", "Pine Needle", "#1B4332"),
    ("SC-100", "Deep Spruce", "#064E3B"),
    # Teals, Aquas, Sky, Indigos & Navies (20)
    ("SC-101", "Ice Aqua", "#E0F2FE"),
    ("SC-102", "Robin Egg", "#A5F3FC"),
    ("SC-103", "Pool Aqua", "#67E8F9"),
    ("SC-104", "Lagoon", "#22D3EE"),
    ("SC-105", "Turquoise", "#06B6D4"),
    ("SC-106", "Teal", "#0D9488"),
    ("SC-107", "Peacock", "#0F766E"),
    ("SC-108", "Deep Teal", "#115E59"),
    ("SC-109", "Sky Blue", "#7DD3FC"),
    ("SC-110", "Cornflower", "#60A5FA"),
    ("SC-111", "Chambray", "#7D9EC0"),
    ("SC-112", "Periwinkle", "#818CF8"),
    ("SC-113", "Cobalt", "#2563EB"),
    ("SC-114", "Royal Blue", "#1D4ED8"),
    ("SC-115", "Gracie Indigo", "#2B5B9E"),
    ("SC-116", "Denim", "#3B5998"),
    ("SC-117", "Slate Blue", "#374E75"),
    ("SC-118", "Navy", "#1E3A8A"),
    ("SC-119", "Midnight", "#172554"),
    ("SC-120", "Abyss Navy", "#0F1E3D"),
    # Lavenders, Violets, Plums & Earth Browns (16)
    ("SC-121", "Wisteria", "#EDE9FE"),
    ("SC-122", "Lavender", "#DDD6FE"),
    ("SC-123", "Lilac", "#C4B5FD"),
    ("SC-124", "Orchid", "#A78BFA"),
    ("SC-125", "Amethyst", "#8B5CF6"),
    ("SC-126", "Violet", "#7C3AED"),
    ("SC-127", "Iris", "#6D28D9"),
    ("SC-128", "Plum", "#5B21B6"),
    ("SC-129", "Eggplant", "#4C1D95"),
    ("SC-130", "Grape", "#7E22CE"),
    ("SC-131", "Heather", "#9D8CA1"),
    ("SC-132", "Taupe", "#A89F91"),
    ("SC-133", "Driftwood", "#8D7B68"),
    ("SC-134", "Chestnut", "#784A2D"),
    ("SC-135", "Walnut", "#5C3A21"),
    ("SC-136", "Espresso", "#3B2618"),
)


def builtin_solid_color_cards() -> list[SolidCardSwatch]:
    """Return the built-in Studio Solid Cotton Color Card (136 swatches)."""
    return [
        SolidCardSwatch(
            code=code,
            name=name,
            manufacturer="Studio Cotton",
            collection="Classic Solids",
            color_hex=hx,
        )
        for code, name, hx in _RAW_STUDIO_SOLIDS
    ]


def load_solid_color_card_file(path: Path | str) -> list[SolidCardSwatch]:
    """Load a custom solid color card from CSV or JSON."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    suffix = p.suffix.lower()
    swatches: list[SolidCardSwatch] = []

    if suffix == ".json":
        raw = json.loads(text)
        rows = raw.get("swatches", raw) if isinstance(raw, dict) else raw
        if not isinstance(rows, list):
            raise ValueError("JSON color card must be a list of swatch objects.")
        for i, item in enumerate(rows, start=1):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            hx = str(item.get("color_hex") or item.get("hex") or "").strip()
            if not name or not hx:
                continue
            swatches.append(
                SolidCardSwatch(
                    code=str(item.get("code", f"IMP-{i:03d}")).strip(),
                    name=name,
                    manufacturer=str(item.get("manufacturer", p.stem)).strip(),
                    collection=str(item.get("collection", "Imported Card")).strip(),
                    color_hex=normalize_hex_color(hx),
                )
            )
        return swatches

    reader = csv.DictReader(text.splitlines())
    for i, row in enumerate(reader, start=1):
        norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        name = norm.get("name") or norm.get("color_name") or ""
        hx = norm.get("color_hex") or norm.get("hex") or norm.get("color") or ""
        if not name or not hx:
            continue
        swatches.append(
            SolidCardSwatch(
                code=norm.get("code") or f"IMP-{i:03d}",
                name=name,
                manufacturer=norm.get("manufacturer") or norm.get("brand") or p.stem,
                collection=norm.get("collection") or "Imported Card",
                color_hex=normalize_hex_color(hx),
            )
        )
    return swatches


def _hex_to_rgb_array(hex_codes: Sequence[str]) -> np.ndarray:
    arr = np.empty((len(hex_codes), 3), dtype=np.float32)
    for i, raw in enumerate(hex_codes):
        hx = raw.strip().lstrip("#")
        if len(hx) == 3:
            hx = "".join(ch * 2 for ch in hx)
        if len(hx) != 6:
            arr[i] = (0.5, 0.5, 0.5)
        else:
            try:
                arr[i] = (
                    int(hx[0:2], 16) / 255.0,
                    int(hx[2:4], 16) / 255.0,
                    int(hx[4:6], 16) / 255.0,
                )
            except ValueError:
                arr[i] = (0.5, 0.5, 0.5)
    return arr


def _srgb_to_oklab_batch(srgb: np.ndarray) -> np.ndarray:
    lin = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    r, g, b = lin[:, 0], lin[:, 1], lin[:, 2]
    lms_l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    lms_m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    lms_s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_ = np.cbrt(np.maximum(0.0, lms_l))
    m_ = np.cbrt(np.maximum(0.0, lms_m))
    s_ = np.cbrt(np.maximum(0.0, lms_s))
    out = np.empty_like(lin)
    out[:, 0] = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    out[:, 1] = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    out[:, 2] = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return out


def rank_closest_fabrics_oklab(
    target_hex: str,
    candidates: Sequence[Fabric],
    *,
    top_k: int = 8,
) -> list[tuple[Fabric, float]]:
    """Rank ``candidates`` by perceptual OKLab ΔE distance (scaled 0..100)."""
    if not candidates:
        return []
    t_lab = _srgb_to_oklab_batch(_hex_to_rgb_array([target_hex]))[0]
    c_lab = _srgb_to_oklab_batch(_hex_to_rgb_array([f.color_hex for f in candidates]))
    dists = np.linalg.norm(c_lab - t_lab, axis=1) * 100.0
    order = np.argsort(dists)[: max(1, int(top_k))]
    return [(candidates[int(idx)], round(float(dists[int(idx)]), 2)) for idx in order]


def format_delta_e_badge(delta_e: float) -> str:
    if not math.isfinite(delta_e):
        return "ΔE ?"
    return f"ΔE {delta_e:.1f}"
