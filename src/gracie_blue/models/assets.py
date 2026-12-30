from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gracie_blue.models.layers import FPPPattern

Point = tuple[float, float]

FABRIC_TYPES: tuple[str, ...] = ("solid", "print", "batik", "blender", "wideback", "sketch")

BLOCK_GEOMETRY_FAMILIES: tuple[str, ...] = ("square", "hex", "triangle", "diamond")
BLOCK_GEOMETRY_ASPECT_RATIOS: dict[str, float] = {
    "hex": math.sqrt(3.0) / 2.0,
    "triangle": 2.0 / math.sqrt(3.0),
    "diamond": 1.0 / math.sqrt(3.0),
}
BLOCK_GEOMETRY_LABELS: dict[str, str] = {
    "square": "Square / Rectangle",
    "hex": "Hexagon",
    "triangle": "60° Triangle",
    "diamond": "60° Diamond",
}
BLOCK_GEOMETRY_BADGES: dict[str, str] = {
    "hex": "Hex",
    "triangle": "60° Tri",
    "diamond": "60° Dia",
}


def block_boundary_polygon(geometry_family: str = "square") -> list[Point]:
    """Return the canonical normalized [0, 1] x [0, 1] outer boundary for a block shape."""
    if geometry_family == "hex":
        return [
            (0.5, 0.0),
            (1.0, 0.25),
            (1.0, 0.75),
            (0.5, 1.0),
            (0.0, 0.75),
            (0.0, 0.25),
        ]
    if geometry_family == "triangle":
        return [(0.5, 0.0), (1.0, 1.0), (0.0, 1.0)]
    if geometry_family == "diamond":
        return [(0.5, 0.0), (1.0, 0.5), (0.5, 1.0), (0.0, 0.5)]
    return [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]


def normalize_hex_color(color_hex: str) -> str:
    """Normalize a CSS hex color string to uppercase ``#RRGGBB``."""
    cleaned = color_hex.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return "#CCCCCC"
    try:
        int(cleaned, 16)
    except ValueError:
        return "#CCCCCC"
    return f"#{cleaned.upper()}"


def is_sketch_fabric(fabric: Fabric | None) -> bool:
    """Return True when a fabric represents an ideal/concept sketch color."""
    return fabric is not None and fabric.fabric_type == "sketch"


def make_sketch_fabric(color_hex: str, name: str | None = None) -> Fabric:
    """Build a lightweight first-class Sketch Color fabric for concept design."""
    norm = normalize_hex_color(color_hex)
    label = (name or "").strip() or f"Sketch {norm}"
    return Fabric(
        name=label,
        color_hex=norm,
        manufacturer="Sketch Palette",
        fabric_type="sketch",
        notes="Ideal concept color — match to a real library or stash fabric anytime.",
    )


def _hex_to_hue_value(color_hex: str) -> tuple[float, float]:
    cleaned = color_hex.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        return (0.0, 50.0)
    try:
        r = int(cleaned[0:2], 16) / 255.0
        g = int(cleaned[2:4], 16) / 255.0
        b = int(cleaned[4:6], 16) / 255.0
    except ValueError:
        return (0.0, 50.0)
    h, _s, _v = colorsys.rgb_to_hsv(r, g, b)
    val = (0.299 * r + 0.587 * g + 0.114 * b) * 100.0
    return (round((h * 360.0) % 360.0, 2), round(val, 2))


@dataclass
class Fabric:
    name: str
    color_hex: str = "#CCCCCC"
    manufacturer: str | None = None
    image_path: str | None = None
    swatch_scale_in: float = 4.0
    width_in: float = 42.0
    notes: str | None = None
    source_library_id: int | None = None
    created_at: str | None = None
    collection: str | None = None
    fabric_type: str = "solid"
    swatch_hash: str | None = None
    thumb_path: str | None = None
    color_hue: float | None = None
    color_value: float | None = None
    is_favorite: bool = False
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Fabric name must not be empty.")
        if self.swatch_scale_in <= 0:
            raise ValueError("swatch_scale_in must be positive.")
        if self.width_in <= 0:
            raise ValueError("width_in must be positive.")
        if not self.fabric_type or not self.fabric_type.strip():
            self.fabric_type = "print" if self.image_path else "solid"
        if self.color_hue is None or self.color_value is None:
            hue_deg, val_pct = _hex_to_hue_value(self.color_hex)
            if self.color_hue is None:
                self.color_hue = hue_deg
            if self.color_value is None:
                self.color_value = val_pct
        self.tags = list(dict.fromkeys(t.strip() for t in self.tags if t and t.strip()))


@dataclass
class SlotSpec:
    """Optional template-level metadata describing a color/fabric role slot."""

    label: str = ""
    default_hex: str = ""
    default_fabric_name: str = ""

    def __post_init__(self) -> None:
        self.label = str(self.label).strip()
        self.default_fabric_name = str(self.default_fabric_name).strip()
        raw_hex = str(self.default_hex).strip()
        if not raw_hex:
            self.default_hex = ""
        else:
            cleaned = raw_hex.lstrip("#")
            if len(cleaned) == 3:
                cleaned = "".join(ch * 2 for ch in cleaned)
            if len(cleaned) != 6:
                raise ValueError(f"Invalid SlotSpec hex color: {raw_hex!r}")
            try:
                int(cleaned, 16)
            except ValueError as exc:
                raise ValueError(f"Invalid SlotSpec hex color: {raw_hex!r}") from exc
            self.default_hex = f"#{cleaned.upper()}"


def serialize_slot_specs(specs: dict[int, SlotSpec]) -> dict[str, dict[str, str]]:
    """Serialize template slot specs to a compact JSON-friendly mapping."""
    out: dict[str, dict[str, str]] = {}
    for slot_num in sorted(specs):
        s = int(slot_num)
        if s < 1:
            continue
        spec = specs[slot_num]
        entry: dict[str, str] = {}
        if spec.label:
            entry["label"] = spec.label
        if spec.default_hex:
            entry["default_hex"] = spec.default_hex
        if spec.default_fabric_name:
            entry["default_fabric_name"] = spec.default_fabric_name
        if entry:
            out[str(s)] = entry
    return out


def deserialize_slot_specs(raw: object) -> dict[int, SlotSpec]:
    """Tolerantly deserialize template slot specs from JSON/dict input."""
    if not isinstance(raw, dict):
        return {}
    out: dict[int, SlotSpec] = {}
    for k, v in raw.items():
        if not isinstance(v, dict):
            continue
        try:
            slot_num = int(k)
        except (TypeError, ValueError):
            continue
        if slot_num < 1:
            continue
        try:
            spec = SlotSpec(
                label=str(v.get("label", "") or ""),
                default_hex=str(v.get("default_hex", "") or ""),
                default_fabric_name=str(v.get("default_fabric_name", "") or ""),
            )
        except ValueError:
            continue
        if spec.label or spec.default_hex or spec.default_fabric_name:
            out[slot_num] = spec
    return out


@dataclass
class Patch:
    patch_index: int
    points: list[Point]
    color_slot: int = 1
    shape_type: str = "polygon"
    fpp_section_label: str = ""
    fpp_piece_number: int | None = None
    fpp_label: str = ""

    def __post_init__(self) -> None:
        if self.patch_index < 0:
            raise ValueError("patch_index must be non-negative.")
        if self.color_slot < 1:
            raise ValueError("color_slot must be >= 1.")
        normalized: list[Point] = [(float(pt[0]), float(pt[1])) for pt in self.points]
        if self.shape_type == "polygon" and len(normalized) < 3:
            raise ValueError("Polygon patch must have at least 3 points.")
        self.points = normalized
        if self.fpp_piece_number is not None:
            self.fpp_piece_number = max(1, int(self.fpp_piece_number))

    def fpp_display_label(self) -> str:
        """Return FPP sewing label (e.g. 'A1') when this patch came from an FPP pattern."""
        if self.fpp_label:
            return self.fpp_label
        if self.fpp_section_label and self.fpp_piece_number is not None:
            return f"{self.fpp_section_label}{self.fpp_piece_number}"
        return ""


@dataclass
class Block:
    name: str
    patches: list[Patch] = field(default_factory=list)
    geometry_family: str = "square"
    grid_cols: int = 3
    grid_rows: int = 3
    is_builtin: bool = False
    source_library_id: int | None = None
    created_at: str | None = None
    suggested_size_in: float | None = None
    min_size_in: float | None = None
    suggested_height_in: float | None = None
    min_height_in: float | None = None
    fpp_pattern: FPPPattern | None = None
    slot_specs: dict[int, SlotSpec] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("Block name must not be empty.")
        if self.grid_cols < 1 or self.grid_rows < 1:
            raise ValueError("grid_cols and grid_rows must be >= 1.")
        indices = [p.patch_index for p in self.patches]
        if len(indices) != len(set(indices)):
            raise ValueError("Block patches must have unique patch_index values.")
        if self.suggested_size_in is not None:
            self.suggested_size_in = float(self.suggested_size_in)
            if self.suggested_size_in <= 0:
                raise ValueError("suggested_size_in must be positive.")
        if self.min_size_in is not None:
            self.min_size_in = float(self.min_size_in)
            if self.min_size_in <= 0:
                raise ValueError("min_size_in must be positive.")
        if self.suggested_height_in is not None:
            self.suggested_height_in = float(self.suggested_height_in)
            if self.suggested_height_in <= 0:
                raise ValueError("suggested_height_in must be positive.")
        if self.min_height_in is not None:
            self.min_height_in = float(self.min_height_in)
            if self.min_height_in <= 0:
                raise ValueError("min_height_in must be positive.")
        if self.slot_specs:
            self.slot_specs = {
                int(k): v for k, v in self.slot_specs.items() if int(k) >= 1
            }

    @property
    def is_fpp(self) -> bool:
        """Return True when this Block is backed by a multi-section FPPPattern."""
        return self.fpp_pattern is not None

    @property
    def is_polygon_block(self) -> bool:
        """Return True for non-rectangular polygon blocks (Hexagon, 60° Triangle, 60° Diamond)."""
        return self.geometry_family in BLOCK_GEOMETRY_ASPECT_RATIOS

    @property
    def aspect_ratio(self) -> float:
        """Natural width / height aspect ratio for drafting, icons, and Modular placement."""
        if self.geometry_family in BLOCK_GEOMETRY_ASPECT_RATIOS:
            return BLOCK_GEOMETRY_ASPECT_RATIOS[self.geometry_family]
        if self.suggested_size_in is not None and self.suggested_height_in is not None:
            return self.suggested_size_in / self.suggested_height_in
        return float(self.grid_cols) / float(self.grid_rows)

    @property
    def is_rectangular(self) -> bool:
        """Return True when this block has a non-square width:height aspect ratio."""
        return (not self.is_polygon_block) and abs(self.aspect_ratio - 1.0) > 1e-3

    def aspect_label(self) -> str:
        """Return a shape badge (``Hex``, ``60° Tri``, ``60° Dia``) or simplified ``W:H`` ratio."""
        if self.geometry_family in BLOCK_GEOMETRY_BADGES:
            return BLOCK_GEOMETRY_BADGES[self.geometry_family]
        g = math.gcd(self.grid_cols, self.grid_rows)
        return f"{self.grid_cols // g}:{self.grid_rows // g}"

    def effective_suggested_size_in(self) -> tuple[float, float] | None:
        """Return ``(width_in, height_in)`` suggested finished size, or ``None`` if unset."""
        if self.suggested_size_in is None:
            return None
        if self.suggested_height_in is not None:
            return (self.suggested_size_in, self.suggested_height_in)
        if self.is_polygon_block:
            h = round((self.suggested_size_in / self.aspect_ratio) * 4.0) / 4.0
            return (self.suggested_size_in, max(0.5, h))
        if self.grid_cols == self.grid_rows:
            return (self.suggested_size_in, self.suggested_size_in)
        h = round(self.suggested_size_in * (self.grid_rows / self.grid_cols) * 4.0) / 4.0
        return (self.suggested_size_in, max(0.5, h))

    def effective_min_size_in(self) -> tuple[float, float] | None:
        """Return ``(min_width_in, min_height_in)`` advisory minimum size, or ``None``."""
        if self.min_size_in is None:
            return None
        if self.min_height_in is not None:
            return (self.min_size_in, self.min_height_in)
        if self.is_polygon_block:
            h = round((self.min_size_in / self.aspect_ratio) * 4.0) / 4.0
            return (self.min_size_in, max(0.5, h))
        if self.grid_cols == self.grid_rows:
            return (self.min_size_in, self.min_size_in)
        h = round(self.min_size_in * (self.grid_rows / self.grid_cols) * 4.0) / 4.0
        return (self.min_size_in, max(0.5, h))

    def color_slots(self) -> list[int]:
        return sorted({patch.color_slot for patch in self.patches})

    def smallest_patch_span_norm(self) -> float:
        """Return the smallest normalized patch bounding dimension in [0, 1] space."""
        smallest = 1.0
        found = False
        for patch in self.patches:
            if not patch.points:
                continue
            xs = [pt[0] for pt in patch.points]
            ys = [pt[1] for pt in patch.points]
            span = min(max(xs) - min(xs), max(ys) - min(ys))
            if span > 1e-5:
                smallest = min(smallest, span)
                found = True
        if not found:
            return 1.0 / max(1, self.grid_cols, self.grid_rows)
        return smallest

    def smallest_piece_at_size_in(self, finished_size_in: float) -> float:
        """Return the smallest finished patch dimension in inches at ``finished_size_in``."""
        return max(0.0, float(finished_size_in)) * self.smallest_patch_span_norm()

    def smallest_piece_at_rect_in(self, width_in: float, height_in: float) -> float:
        """Return the smallest finished patch dimension (in inches) on a W x H block."""
        w = max(0.0, float(width_in))
        h = max(0.0, float(height_in))
        if w <= 0.0 or h <= 0.0:
            return 0.0
        smallest = min(w, h)
        found = False
        for patch in self.patches:
            if not patch.points:
                continue
            xs = [pt[0] for pt in patch.points]
            ys = [pt[1] for pt in patch.points]
            dx = (max(xs) - min(xs)) * w
            dy = (max(ys) - min(ys)) * h
            span = min(dx, dy)
            if span > 1e-5:
                smallest = min(smallest, span)
                found = True
        if not found:
            return min(w / max(1, self.grid_cols), h / max(1, self.grid_rows))
        return smallest

    def recommended_rect_sizes_in(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """Compute ruler-friendly ``((min_w, min_h), (sugg_w, sugg_h))`` honoring aspect ratio."""
        if self.is_polygon_block:
            aspect = self.aspect_ratio
            span = max(0.05, self.smallest_patch_span_norm())
            raw_min_w = max(2.0, 0.75 / span, 2.0 * aspect)
            min_w = min(24.0, round(raw_min_w * 2.0 + 0.4999) / 2.0)
            min_h = max(0.5, round((min_w / aspect) * 4.0) / 4.0)
            raw_sugg_w = max(min_w, 6.0, 1.5 / span)
            sugg_w = max(min_w, min(24.0, float(round(raw_sugg_w))))
            sugg_h = max(min_h, round((sugg_w / aspect) * 4.0) / 4.0)
            return ((min_w, min_h), (sugg_w, sugg_h))
        if self.grid_cols == self.grid_rows:
            min_s, sugg_s = self.recommended_sizes_in()
            return ((min_s, min_s), (sugg_s, sugg_s))

        # Find smallest patch span expressed in grid-unit coordinates (cols x rows)
        unit_span = 1.0
        found = False
        for patch in self.patches:
            if not patch.points:
                continue
            xs = [pt[0] * self.grid_cols for pt in patch.points]
            ys = [pt[1] * self.grid_rows for pt in patch.points]
            dx = max(xs) - min(xs)
            dy = max(ys) - min(ys)
            span = min(dx, dy)
            if span > 1e-5:
                unit_span = min(unit_span, span)
                found = True
        if not found:
            unit_span = 1.0
        unit_span = max(0.1, unit_span)

        # Inches per grid unit: keep smallest piece >= 0.75" and short side >= 2"
        min_side_units = min(self.grid_cols, self.grid_rows)
        raw_u_min = max(0.75 / unit_span, 2.0 / min_side_units)
        # Snap grid-unit size to 0.5" increments so W and H stay ruler-friendly
        u_min = min(12.0, round(raw_u_min * 2.0 + 0.4999) / 2.0)
        min_w = round(u_min * self.grid_cols * 4.0) / 4.0
        min_h = round(u_min * self.grid_rows * 4.0) / 4.0

        # Suggested: comfortable >= 1.5" smallest piece, long side >= 6", snapped to integer units
        max_side_units = max(self.grid_cols, self.grid_rows)
        raw_u_sugg = max(u_min, 1.5 / unit_span, 6.0 / max_side_units)
        u_sugg = max(u_min, float(math.ceil(raw_u_sugg - 1e-6)))
        # Keep suggested long side clean and <= 24" when possible
        while u_sugg * max_side_units > 24.0 and u_sugg > u_min + 0.5:
            u_sugg = max(u_min, u_sugg - 0.5)
        sugg_w = round(u_sugg * self.grid_cols * 4.0) / 4.0
        sugg_h = round(u_sugg * self.grid_rows * 4.0) / 4.0
        return ((min_w, min_h), (sugg_w, sugg_h))

    def recommended_sizes_in(self) -> tuple[float, float]:
        """Compute ruler-friendly ``(min_size_in, suggested_size_in)`` from patch geometry."""
        span = max(0.05, self.smallest_patch_span_norm())
        grid_n = max(1, self.grid_cols, self.grid_rows)
        # Keep smallest finished piece >= 0.75" for practical 1/4" seam allowance piecing
        raw_min = max(2.0, 0.75 / span)
        min_in = min(24.0, round(raw_min * 2.0 + 0.4999) / 2.0)

        # Target comfortable >= 1.5" smallest piece snapped to a ruler-friendly grid multiple
        target_sugg = max(min_in, 6.0, 1.5 / span)
        if grid_n <= 6:
            mult = max(1, int((target_sugg + grid_n - 0.01) // grid_n))
            sugg_in = float(mult * grid_n)
            # Cap at clean 12" when grid_n divides 12 cleanly and raw target is close
            if sugg_in > 12.0 and target_sugg <= 12.5 and 12 % grid_n == 0:
                sugg_in = 12.0
        else:
            sugg_in = round(target_sugg)
        sugg_in = max(min_in, min(36.0, float(sugg_in)))
        return (min_in, sugg_in)

    def patch_by_index(self, patch_index: int) -> Patch:
        for patch in self.patches:
            if patch.patch_index == patch_index:
                return patch
        raise KeyError(f"Patch index {patch_index} not found in block '{self.name}'.")


PALETTE_SOURCES: tuple[str, ...] = (
    "custom",
    "quilt",
    "stash",
    "photo",
    "harmony",
    "compare_board",
    "builtin",
)


@dataclass
class ColorPaletteEntry:
    """One fabric/color slot inside a reusable ColorPalette."""

    fabric_library_id: int | None = None
    color_hex: str = "#CCCCCC"
    name: str = ""
    role: str = ""

    def __post_init__(self) -> None:
        self.color_hex = normalize_hex_color(self.color_hex)
        self.name = self.name.strip()
        self.role = self.role.strip()


@dataclass
class ColorPalette:
    """First-class reusable color palette stored in the SQLite asset library."""

    name: str
    entries: list[ColorPaletteEntry] = field(default_factory=list)
    source: str = "custom"
    notes: str = ""
    tags: list[str] = field(default_factory=list)
    is_builtin: bool = False
    source_library_id: int | None = None
    created_at: str | None = None

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("ColorPalette name must not be empty.")
        if self.source not in PALETTE_SOURCES:
            self.source = "custom"
        self.notes = self.notes.strip()
        cleaned_tags: list[str] = []
        seen_tags: set[str] = set()
        for t in self.tags:
            ct = str(t).strip()
            if ct and ct.lower() not in seen_tags:
                seen_tags.add(ct.lower())
                cleaned_tags.append(ct)
        self.tags = cleaned_tags

    def fabric_ids(self) -> list[int]:
        """Return ordered non-null linked library fabric IDs."""
        return [
            e.fabric_library_id for e in self.entries if e.fabric_library_id is not None
        ]

    def hex_colors(self) -> list[str]:
        """Return ordered normalized hex colors for preview rendering."""
        return [e.color_hex for e in self.entries]


MOTIF_SYMMETRY_MODES: tuple[str, ...] = (
    "none",
    "radial_4",
    "radial_8",
    "mirror_h",
    "mirror_v",
)


@dataclass
class BezierAnchor:
    """One closed-contour Bezier node in normalized [0, 1] motif coordinates."""

    x: float
    y: float
    in_dx: float = 0.0
    in_dy: float = 0.0
    out_dx: float = 0.0
    out_dy: float = 0.0
    smooth: bool = True

    def __post_init__(self) -> None:
        self.x = float(self.x)
        self.y = float(self.y)
        self.in_dx = float(self.in_dx)
        self.in_dy = float(self.in_dy)
        self.out_dx = float(self.out_dx)
        self.out_dy = float(self.out_dy)
        self.smooth = bool(self.smooth)


@dataclass
class MotifPiece:
    """One layered appliqué shape piece inside an AppliqueMotif (normalized [0, 1] coords)."""

    id: str
    name: str = "Piece"
    anchors: list[BezierAnchor] = field(default_factory=list)
    points: list[Point] = field(default_factory=list)
    holes: list[list[Point]] = field(default_factory=list)
    color_slot: int = 1
    group_id: str | None = None
    z_order: int = 0

    def __post_init__(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("MotifPiece id must not be empty.")
        self.name = self.name.strip() or "Piece"
        self.points = [(float(px), float(py)) for px, py in self.points]
        self.holes = [
            [(float(px), float(py)) for px, py in ring]
            for ring in self.holes
            if len(ring) >= 3
        ]
        if len(self.anchors) < 3 and len(self.points) < 3:
            raise ValueError("MotifPiece must have at least 3 anchors or 3 points.")
        if self.color_slot < 1:
            raise ValueError("MotifPiece color_slot must be >= 1.")
        self.z_order = int(self.z_order)


@dataclass
class AppliqueMotif:
    """Reusable multi-piece appliqué motif template stored in the SQLite library."""

    name: str
    pieces: list[MotifPiece] = field(default_factory=list)
    default_width_in: float = 8.0
    default_height_in: float = 8.0
    symmetry_mode: str = "none"
    tags: list[str] = field(default_factory=list)
    is_builtin: bool = False
    source_library_id: int | None = None
    created_at: str | None = None
    slot_specs: dict[int, SlotSpec] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("AppliqueMotif name must not be empty.")
        self.default_width_in = float(self.default_width_in)
        self.default_height_in = float(self.default_height_in)
        if self.default_width_in <= 0 or self.default_height_in <= 0:
            raise ValueError("AppliqueMotif dimensions must be positive.")
        if self.symmetry_mode not in MOTIF_SYMMETRY_MODES:
            self.symmetry_mode = "none"
        cleaned_tags: list[str] = []
        seen_tags: set[str] = set()
        for t in self.tags:
            ct = str(t).strip()
            if ct and ct.lower() not in seen_tags:
                seen_tags.add(ct.lower())
                cleaned_tags.append(ct)
        self.tags = cleaned_tags
        if self.slot_specs:
            self.slot_specs = {
                int(k): v for k, v in self.slot_specs.items() if int(k) >= 1
            }

    def color_slots(self) -> list[int]:
        """Return sorted distinct color slot indices referenced by this motif."""
        return sorted({p.color_slot for p in self.pieces})
