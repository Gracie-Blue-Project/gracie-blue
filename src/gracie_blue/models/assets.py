from __future__ import annotations

import colorsys
from dataclasses import dataclass, field

Point = tuple[float, float]

FABRIC_TYPES: tuple[str, ...] = ("solid", "print", "batik", "blender", "wideback", "sketch")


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
class Patch:
    patch_index: int
    points: list[Point]
    color_slot: int = 1
    shape_type: str = "polygon"

    def __post_init__(self) -> None:
        if self.patch_index < 0:
            raise ValueError("patch_index must be non-negative.")
        if self.color_slot < 1:
            raise ValueError("color_slot must be >= 1.")
        normalized: list[Point] = [(float(pt[0]), float(pt[1])) for pt in self.points]
        if self.shape_type == "polygon" and len(normalized) < 3:
            raise ValueError("Polygon patch must have at least 3 points.")
        self.points = normalized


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
