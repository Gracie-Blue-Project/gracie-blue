from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from gracie_blue.models.assets import Point

DEFAULT_SINGLE_GRID_LINE_COLOR: str = "#9AA3B0"
LAYER_GRID_LINE_PALETTE: tuple[str, ...] = (
    "#2563EB",  # Steel Blue
    "#D97706",  # Warm Amber
    "#0D9488",  # Teal
    "#9333EA",  # Plum
    "#E11D48",  # Rose
    "#65A30D",  # Olive Green
)

BorderEdge = Literal["top", "right", "bottom", "left"]
BorderCorner = Literal["top_left", "top_right", "bottom_right", "bottom_left"]
BackgroundYardageMode = Literal["whole_piece", "visual_only"]
CornerStyle = Literal["butt", "mitered", "cornerstone"]
BorderFillMode = Literal["solid", "pieced"]
BorderEdgeShape = Literal["straight", "scalloped", "rounded", "wavy", "sawtooth"]
BorderStripOrientation = Literal["top_bottom_full", "sides_full", "pinwheel_cw", "pinwheel_ccw"]
PiecedEdgeSymmetry = Literal["none", "mirror_inward", "mirror_outward"]
PiecedQuiltSymmetry = Literal["rotational", "mirror"]
PiecedCornerMode = Literal["cornerstone", "continuous", "dedicated_corner"]
StripStyle = Literal["jelly_roll", "brick", "bargello", "rail_fence", "variable"]
STRIP_STYLES: tuple[StripStyle, ...] = (
    "jelly_roll",
    "brick",
    "bargello",
    "rail_fence",
    "variable",
)
STRIP_STYLE_LABELS: dict[StripStyle, str] = {
    "jelly_roll": "Jelly Roll / Straight Strips",
    "brick": "Running-Bond Brick Strips",
    "bargello": "Bargello Wave",
    "rail_fence": "Rail Fence (Alternating H/V)",
    "variable": "Variable-Width Modern Strips",
}
STRIP_SYMMETRY_MODES: tuple[str, ...] = (
    "none",
    "mirror_h",
    "mirror_v",
    "mirror_4way",
    "wave_repeat",
)
STRIP_SYMMETRY_LABELS: dict[str, str] = {
    "none": "None",
    "mirror_h": "Mirror Left ↔ Right",
    "mirror_v": "Mirror Top ↕ Bottom",
    "mirror_4way": "4-Way Book-Fold Mirror",
    "wave_repeat": "Continuous Wave Repeat",
}
StripCutMode = Literal["pieced_wof", "continuous"]
STRIP_CUT_MODES: tuple[StripCutMode, ...] = ("pieced_wof", "continuous")
STRIP_CUT_MODE_LABELS: dict[StripCutMode, str] = {
    "pieced_wof": "Pieced WOF Strips (Default)",
    "continuous": "Continuous Lengthwise (No Seams)",
}
STRIP_WIDTH_PRESETS_IN: tuple[tuple[str, float, float], ...] = (
    ('2.5" Cut → 2.0" Fin. (Jelly Roll)', 2.5, 2.0),
    ('1.5" Cut → 1.0" Fin. (Honeybun)', 1.5, 1.0),
    ('3.5" Cut → 3.0" Fin.', 3.5, 3.0),
    ('4.5" Cut → 4.0" Fin.', 4.5, 4.0),
    ('5.0" Cut → 4.5" Fin. (Charm Strip)', 5.0, 4.5),
)
PiecedBorderStyle = Literal[
    "block",
    "piano_keys",
    "checkerboard",
    "sawtooth",
    "flying_geese",
    "chevron",
    "diamond_chain",
    "hourglass",
    "rail_fence",
    "braid",
]

BORDER_EDGES: tuple[BorderEdge, ...] = ("top", "right", "bottom", "left")
BACKGROUND_YARDAGE_MODES: tuple[BackgroundYardageMode, ...] = ("whole_piece", "visual_only")
BACKGROUND_YARDAGE_MODE_LABELS: dict[BackgroundYardageMode, str] = {
    "whole_piece": "Count as Whole Fabric Piece (Appliqué / Negative Space)",
    "visual_only": "Visual Backdrop Only (Exclude from Yardage)",
}
BORDER_CORNERS: tuple[BorderCorner, ...] = (
    "top_left",
    "top_right",
    "bottom_right",
    "bottom_left",
)
CORNER_STYLES: tuple[CornerStyle, ...] = ("butt", "mitered", "cornerstone")
BORDER_FILL_MODES: tuple[BorderFillMode, ...] = ("solid", "pieced")
BORDER_EDGE_SHAPES: tuple[BorderEdgeShape, ...] = (
    "straight",
    "scalloped",
    "rounded",
    "wavy",
    "sawtooth",
)
BORDER_EDGE_SHAPE_LABELS: dict[BorderEdgeShape, str] = {
    "straight": "Straight (Classic)",
    "scalloped": "Scalloped",
    "rounded": "Rounded Corners",
    "wavy": "Wavy / Swag",
    "sawtooth": "Sawtooth / Prairie-Point",
}
BORDER_STRIP_ORIENTATIONS: tuple[BorderStripOrientation, ...] = (
    "top_bottom_full",
    "sides_full",
    "pinwheel_cw",
    "pinwheel_ccw",
)
BORDER_STRIP_ORIENTATION_LABELS: dict[BorderStripOrientation, str] = {
    "top_bottom_full": "Top & Bottom Full Width",
    "sides_full": "Sides Full Length",
    "pinwheel_cw": "Pinwheel / Partial Seam (CW)",
    "pinwheel_ccw": "Pinwheel / Partial Seam (CCW)",
}
PIECED_EDGE_SYMMETRIES: tuple[PiecedEdgeSymmetry, ...] = (
    "none",
    "mirror_inward",
    "mirror_outward",
)
PIECED_EDGE_SYMMETRY_LABELS: dict[PiecedEdgeSymmetry, str] = {
    "none": "None (Repeat)",
    "mirror_inward": "Mirror at Center (Inward)",
    "mirror_outward": "Mirror at Center (Outward)",
}
PIECED_QUILT_SYMMETRIES: tuple[PiecedQuiltSymmetry, ...] = ("rotational", "mirror")
PIECED_QUILT_SYMMETRY_LABELS: dict[PiecedQuiltSymmetry, str] = {
    "rotational": "Rotational (4-Fold)",
    "mirror": "Mirror Across Quilt",
}
PIECED_CORNER_MODES: tuple[PiecedCornerMode, ...] = (
    "cornerstone",
    "continuous",
    "dedicated_corner",
)
PIECED_CORNER_MODE_LABELS: dict[PiecedCornerMode, str] = {
    "cornerstone": "Cornerstone",
    "continuous": "Continuous (Auto-Turn)",
    "dedicated_corner": "Dedicated Corner Unit",
}
PIECED_BORDER_STYLES: tuple[PiecedBorderStyle, ...] = (
    "block",
    "piano_keys",
    "checkerboard",
    "sawtooth",
    "flying_geese",
    "chevron",
    "diamond_chain",
    "hourglass",
    "rail_fence",
    "braid",
)
PIECED_BORDER_STYLE_LABELS: dict[PiecedBorderStyle, str] = {
    "block": "Custom Block / FPP",
    "piano_keys": "Piano Keys (Strips)",
    "checkerboard": "2-Row Checkerboard",
    "sawtooth": "Sawtooth (HST)",
    "flying_geese": "Flying Geese",
    "chevron": "Chevron / Zigzag",
    "diamond_chain": "Diamond Chain",
    "hourglass": "Hourglass (QST)",
    "rail_fence": "Rail Fence (3-Strip)",
    "braid": "French Braid",
}


def border_patch_override_key(
    region_kind: str,
    region_name: str,
    unit_index: int | None,
    patch_index: int,
) -> str:
    """Stable lookup key for an individual pieced border or corner patch fabric override."""
    if region_kind == "cornerstone":
        return f"corner:{region_name}:{int(patch_index)}"
    return f"edge:{region_name}:{int(unit_index or 0)}:{int(patch_index)}"


@dataclass
class LayerGroup:
    """Named collapsible group uniting multiple layers for batch visibility, lock, and moves."""

    id: str
    name: str
    collapsed: bool = False
    color_hex: str | None = None

    def __post_init__(self) -> None:
        self.id = str(self.id).strip()
        if not self.id:
            raise ValueError("LayerGroup id must not be empty.")
        self.name = str(self.name).strip()
        if not self.name:
            raise ValueError("LayerGroup name must not be empty.")
        self.collapsed = bool(self.collapsed)
        if self.color_hex is not None:
            cleaned = str(self.color_hex).strip()
            if not cleaned:
                self.color_hex = None
            else:
                raw = cleaned.lstrip("#")
                if len(raw) == 3:
                    raw = "".join(ch * 2 for ch in raw)
                if len(raw) != 6:
                    raise ValueError(f"Invalid LayerGroup color_hex: {self.color_hex!r}")
                try:
                    int(raw, 16)
                except ValueError as exc:
                    raise ValueError(f"Invalid LayerGroup color_hex: {self.color_hex!r}") from exc
                self.color_hex = f"#{raw.upper()}"


@dataclass
class Layer:
    id: str
    name: str
    type: str = "layer"
    visible: bool = True
    locked: bool = False
    opacity: float = 1.0
    group_id: str | None = None

    def __post_init__(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("Layer id must not be empty.")
        if not self.name or not self.name.strip():
            raise ValueError("Layer name must not be empty.")
        if not 0.0 <= self.opacity <= 1.0:
            raise ValueError("Layer opacity must be between 0.0 and 1.0.")
        if self.group_id is not None:
            cleaned_gid = str(self.group_id).strip()
            self.group_id = cleaned_gid if cleaned_gid else None


@dataclass
class GridSpec:
    grid_type: str = "square"
    cols: int = 4
    rows: int = 4
    cell_width_in: float = 12.0
    cell_height_in: float = 12.0
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    clip_width_in: float | None = None
    clip_height_in: float | None = None
    fit_to_canvas: bool = True
    sashing_width_in: float = 0.0
    sashing_fabric_id: str | None = None
    sashing_cornerstones: bool = False
    sashing_cornerstone_fabric_id: str | None = None
    sashing_outer_edges: bool = False
    snap_blocks_together: bool = True
    snap_increment_in: float = 1.0
    grid_line_color: str | None = None
    orientation: str = "default"
    strip_style: StripStyle = "jelly_roll"
    strip_width_in: float = 2.0
    strip_segment_length_in: float = 10.0
    strip_variable_widths_in: list[float] = field(default_factory=list)
    strip_variable_lengths_in: list[float] = field(default_factory=list)
    strip_stagger_ratio: float = 0.5
    strip_bargello_amplitude: int = 3
    strip_rail_count: int = 3
    strip_symmetry_mode: str = "none"
    strip_cut_mode: StripCutMode = "pieced_wof"

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("Grid cols and rows must be >= 1.")
        if self.cell_width_in <= 0 or self.cell_height_in <= 0:
            raise ValueError("Grid cell dimensions must be positive.")
        if self.clip_width_in is not None and self.clip_width_in <= 0:
            raise ValueError("Grid clip_width_in must be positive when set.")
        if self.clip_height_in is not None and self.clip_height_in <= 0:
            raise ValueError("Grid clip_height_in must be positive when set.")
        if self.sashing_width_in < 0:
            raise ValueError("Grid sashing_width_in must be non-negative.")
        if self.snap_increment_in <= 0:
            raise ValueError("Grid snap_increment_in must be positive.")
        if self.orientation not in ("default", "pointy", "flat", "horizontal", "vertical"):
            raise ValueError(f"Unsupported grid orientation: {self.orientation!r}.")
        if self.strip_style not in STRIP_STYLES:
            raise ValueError(f"Unsupported strip_style: {self.strip_style!r}.")
        self.strip_width_in = float(self.strip_width_in)
        if not (0.25 <= self.strip_width_in <= 24.0):
            raise ValueError("strip_width_in must be between 0.25 and 24.0.")
        self.strip_segment_length_in = float(self.strip_segment_length_in)
        if self.strip_segment_length_in < 0.0:
            raise ValueError("strip_segment_length_in must be non-negative.")
        self.strip_variable_widths_in = [float(v) for v in self.strip_variable_widths_in]
        if any(v <= 0.0 for v in self.strip_variable_widths_in):
            raise ValueError("strip_variable_widths_in values must be positive.")
        self.strip_variable_lengths_in = [float(v) for v in self.strip_variable_lengths_in]
        if any(v <= 0.0 for v in self.strip_variable_lengths_in):
            raise ValueError("strip_variable_lengths_in values must be positive.")
        self.strip_stagger_ratio = max(0.0, min(1.0, float(self.strip_stagger_ratio)))
        self.strip_bargello_amplitude = max(1, min(12, int(self.strip_bargello_amplitude)))
        self.strip_rail_count = max(2, min(6, int(self.strip_rail_count)))
        if self.strip_symmetry_mode not in STRIP_SYMMETRY_MODES:
            raise ValueError(f"Unsupported strip_symmetry_mode: {self.strip_symmetry_mode!r}.")
        if self.strip_cut_mode not in STRIP_CUT_MODES:
            raise ValueError(f"Unsupported strip_cut_mode: {self.strip_cut_mode!r}.")
        if self.grid_line_color is not None:
            cleaned = str(self.grid_line_color).strip()
            if not cleaned:
                self.grid_line_color = None
            else:
                raw = cleaned.lstrip("#")
                if len(raw) == 3:
                    raw = "".join(ch * 2 for ch in raw)
                if len(raw) != 6:
                    raise ValueError(f"Invalid grid_line_color: {self.grid_line_color!r}")
                try:
                    int(raw, 16)
                except ValueError as exc:
                    raise ValueError(f"Invalid grid_line_color: {self.grid_line_color!r}") from exc
                self.grid_line_color = f"#{raw.upper()}"


@dataclass
class FussyCutTransform:
    """Per-patch fabric print positioning for fussy cutting (offsets in quilt inches)."""

    offset_x_in: float = 0.0
    offset_y_in: float = 0.0
    rotation_deg: float = 0.0
    scale: float = 1.0
    flip_h: bool = False

    def __post_init__(self) -> None:
        self.offset_x_in = float(self.offset_x_in)
        self.offset_y_in = float(self.offset_y_in)
        self.rotation_deg = float(self.rotation_deg) % 360.0
        self.scale = max(0.1, min(6.0, float(self.scale)))
        self.flip_h = bool(self.flip_h)

    def is_identity(self) -> bool:
        return (
            abs(self.offset_x_in) <= 1e-6
            and abs(self.offset_y_in) <= 1e-6
            and (abs(self.rotation_deg) <= 1e-6 or abs(self.rotation_deg - 360.0) <= 1e-6)
            and abs(self.scale - 1.0) <= 1e-6
            and not self.flip_h
        )


@dataclass
class CellPlacement:
    block_key: str
    rotation_deg: int = 0
    flip_h: bool = False
    flip_v: bool = False
    slot_fabrics: dict[int, str] = field(default_factory=dict)
    patch_overrides: dict[int, str] = field(default_factory=dict)
    fussy_cuts: dict[int, FussyCutTransform] = field(default_factory=dict)
    custom_width_in: float | None = None
    custom_height_in: float | None = None
    offset_x_in: float = 0.0
    offset_y_in: float = 0.0
    free_rotation_deg: float | None = None

    def __post_init__(self) -> None:
        if not self.block_key:
            raise ValueError("block_key must not be empty.")
        self.rotation_deg = int(self.rotation_deg) % 360
        self.slot_fabrics = {int(k): v for k, v in self.slot_fabrics.items()}
        self.patch_overrides = {int(k): v for k, v in self.patch_overrides.items()}
        self.fussy_cuts = {int(k): v for k, v in self.fussy_cuts.items()}
        if self.custom_width_in is not None:
            self.custom_width_in = float(self.custom_width_in)
            if self.custom_width_in <= 0:
                raise ValueError("CellPlacement custom_width_in must be positive.")
        if self.custom_height_in is not None:
            self.custom_height_in = float(self.custom_height_in)
            if self.custom_height_in <= 0:
                raise ValueError("CellPlacement custom_height_in must be positive.")
        self.offset_x_in = float(self.offset_x_in)
        self.offset_y_in = float(self.offset_y_in)
        if self.free_rotation_deg is not None:
            self.free_rotation_deg = float(self.free_rotation_deg) % 360.0

    def has_custom_transform(self) -> bool:
        """Return True when the cell uses custom size, offset, or free rotation."""
        return (
            self.custom_width_in is not None
            or self.custom_height_in is not None
            or abs(self.offset_x_in) > 1e-6
            or abs(self.offset_y_in) > 1e-6
            or (self.free_rotation_deg is not None and abs(self.free_rotation_deg % 360.0) > 1e-6)
        )

    def effective_size_in(self, cell_width_in: float, cell_height_in: float) -> tuple[float, float]:
        """Return ``(width_in, height_in)``, honoring any custom placement dimensions."""
        return (
            self.custom_width_in if self.custom_width_in is not None else cell_width_in,
            self.custom_height_in if self.custom_height_in is not None else cell_height_in,
        )

    def effective_rotation_deg(self) -> float:
        """Return total clockwise rotation angle in degrees."""
        return (float(self.rotation_deg) + float(self.free_rotation_deg or 0.0)) % 360.0

    def reset_custom_transform(self) -> None:
        """Clear any custom physical size, offset, or free rotation overrides."""
        self.custom_width_in = None
        self.custom_height_in = None
        self.offset_x_in = 0.0
        self.offset_y_in = 0.0
        self.free_rotation_deg = None


@dataclass
class GridLayer(Layer):
    type: str = "grid"
    grid_spec: GridSpec = field(default_factory=GridSpec)
    cells: dict[str, CellPlacement] = field(default_factory=dict)
    modular_blocks: list[FloatingBlock] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.type != "grid":
            raise ValueError(f"GridLayer must have type='grid', got {self.type!r}.")
        mod_ids = [b.id for b in self.modular_blocks]
        if len(mod_ids) != len(set(mod_ids)):
            raise ValueError("Modular FloatingBlock IDs within a GridLayer must be unique.")

    def get_modular_block(self, item_id: str) -> FloatingBlock:
        for fb in self.modular_blocks:
            if fb.id == item_id:
                return fb
        raise KeyError(f"Modular block {item_id!r} not found on layer '{self.id}'.")


@dataclass
class RectBounds:
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0
    height: float = 0.0

    def __post_init__(self) -> None:
        if self.width < 0 or self.height < 0:
            raise ValueError("RectBounds width and height must be non-negative.")


@dataclass
class BorderWidths:
    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0
    left: float = 0.0

    def __post_init__(self) -> None:
        if any(w < 0 for w in (self.top, self.right, self.bottom, self.left)):
            raise ValueError("Border widths must be non-negative.")

    @classmethod
    def uniform(cls, width_in: float) -> BorderWidths:
        return cls(top=width_in, right=width_in, bottom=width_in, left=width_in)


@dataclass
class BorderSpec:
    inner_bounds_in: RectBounds = field(default_factory=RectBounds)
    widths_in: BorderWidths = field(default_factory=BorderWidths)
    corner_style: CornerStyle = "butt"
    fill_mode: BorderFillMode = "solid"
    edge_fabrics: dict[str, str] = field(default_factory=dict)
    cornerstone_fabrics: dict[str, str] = field(default_factory=dict)
    pieced_block_key: str | None = None
    pieced_unit_length_in: float = 4.0
    pieced_slot_fabrics: dict[int, str] = field(default_factory=dict)
    cornerstone_block_key: str | None = None
    fit_to_canvas: bool = True
    edge_shape: BorderEdgeShape = "straight"
    edge_repeat_in: float = 6.0
    edge_depth_in: float = 1.5
    strip_orientation: BorderStripOrientation = "top_bottom_full"
    pieced_lock_unit_size: bool = False
    pieced_base_rotation_deg: int = 0
    pieced_alternate_rotation_deg: int = 0
    pieced_edge_symmetry: PiecedEdgeSymmetry = "none"
    pieced_center_block_key: str | None = None
    pieced_quilt_symmetry: PiecedQuiltSymmetry = "rotational"
    pieced_corner_mode: PiecedCornerMode = "cornerstone"
    pieced_unit_overrides: dict[str, dict[int, int]] = field(default_factory=dict)
    pieced_style: PiecedBorderStyle = "block"
    pieced_start_offset_in: float = 0.0
    pieced_patch_overrides: dict[str, str] = field(default_factory=dict)
    pieced_rows: int = 1
    pieced_row_alt_rotation_deg: int = 0
    pieced_row_mirror: bool = False
    pieced_row_half_offset: bool = False
    pieced_center_half_offset: bool = False
    target_layer_id: str | None = None
    strip_cut_mode: StripCutMode = "pieced_wof"

    def __post_init__(self) -> None:
        if self.corner_style not in CORNER_STYLES:
            raise ValueError(f"Unsupported corner_style: {self.corner_style!r}.")
        if self.fill_mode not in BORDER_FILL_MODES:
            raise ValueError(f"Unsupported fill_mode: {self.fill_mode!r}.")
        if self.edge_shape not in BORDER_EDGE_SHAPES:
            raise ValueError(f"Unsupported edge_shape: {self.edge_shape!r}.")
        if self.strip_orientation not in BORDER_STRIP_ORIENTATIONS:
            raise ValueError(f"Unsupported strip_orientation: {self.strip_orientation!r}.")
        if self.pieced_edge_symmetry not in PIECED_EDGE_SYMMETRIES:
            raise ValueError(f"Unsupported pieced_edge_symmetry: {self.pieced_edge_symmetry!r}.")
        if self.pieced_quilt_symmetry not in PIECED_QUILT_SYMMETRIES:
            raise ValueError(f"Unsupported pieced_quilt_symmetry: {self.pieced_quilt_symmetry!r}.")
        if self.pieced_corner_mode not in PIECED_CORNER_MODES:
            raise ValueError(f"Unsupported pieced_corner_mode: {self.pieced_corner_mode!r}.")
        if self.pieced_style not in PIECED_BORDER_STYLES:
            raise ValueError(f"Unsupported pieced_style: {self.pieced_style!r}.")
        self.pieced_start_offset_in = float(self.pieced_start_offset_in)
        if self.pieced_start_offset_in < 0:
            raise ValueError("pieced_start_offset_in must be non-negative.")
        if self.edge_repeat_in <= 0:
            raise ValueError("edge_repeat_in must be positive.")
        if self.edge_depth_in <= 0:
            raise ValueError("edge_depth_in must be positive.")
        if self.pieced_unit_length_in <= 0:
            raise ValueError("pieced_unit_length_in must be positive.")
        self.pieced_base_rotation_deg = int(self.pieced_base_rotation_deg) % 360
        if self.pieced_base_rotation_deg not in (0, 90, 180, 270):
            raise ValueError("pieced_base_rotation_deg must be one of 0, 90, 180, 270.")
        self.pieced_alternate_rotation_deg = int(self.pieced_alternate_rotation_deg) % 360
        if self.pieced_alternate_rotation_deg not in (0, 90, 180, 270):
            raise ValueError("pieced_alternate_rotation_deg must be one of 0, 90, 180, 270.")
        for edge in self.edge_fabrics:
            if edge not in BORDER_EDGES:
                raise ValueError(f"Invalid border edge key: {edge!r}.")
        for corner in self.cornerstone_fabrics:
            if corner not in BORDER_CORNERS:
                raise ValueError(f"Invalid cornerstone key: {corner!r}.")
        self.pieced_slot_fabrics = {int(k): v for k, v in self.pieced_slot_fabrics.items()}
        normalized_overrides: dict[str, dict[int, int]] = {}
        for edge, unit_map in self.pieced_unit_overrides.items():
            if edge not in BORDER_EDGES:
                raise ValueError(f"Invalid pieced_unit_overrides edge key: {edge!r}.")
            cleaned_map: dict[int, int] = {}
            for raw_idx, raw_rot in unit_map.items():
                uidx = int(raw_idx)
                if uidx < 0:
                    raise ValueError(f"Unit index must be non-negative, got {uidx}.")
                urot = int(raw_rot) % 360
                if urot not in (0, 90, 180, 270):
                    raise ValueError(f"Unit rotation override must be 0/90/180/270, got {urot}.")
                if urot != 0:
                    cleaned_map[uidx] = urot
            if cleaned_map:
                normalized_overrides[edge] = cleaned_map
        self.pieced_unit_overrides = normalized_overrides
        self.pieced_patch_overrides = {
            str(k): str(v) for k, v in self.pieced_patch_overrides.items() if k and v
        }
        self.pieced_rows = int(self.pieced_rows)
        if not (1 <= self.pieced_rows <= 6):
            raise ValueError("pieced_rows must be between 1 and 6.")
        self.pieced_row_alt_rotation_deg = int(self.pieced_row_alt_rotation_deg) % 360
        if self.pieced_row_alt_rotation_deg not in (0, 90, 180, 270):
            raise ValueError("pieced_row_alt_rotation_deg must be one of 0, 90, 180, 270.")
        self.pieced_row_mirror = bool(self.pieced_row_mirror)
        self.pieced_row_half_offset = bool(self.pieced_row_half_offset)
        self.pieced_center_half_offset = bool(self.pieced_center_half_offset)
        if self.target_layer_id is not None:
            cleaned_tid = str(self.target_layer_id).strip()
            self.target_layer_id = cleaned_tid if cleaned_tid else None
        if self.strip_cut_mode not in STRIP_CUT_MODES:
            raise ValueError(f"Unsupported strip_cut_mode: {self.strip_cut_mode!r}.")

    def outer_bounds_in(self) -> RectBounds:
        return RectBounds(
            x=self.inner_bounds_in.x - self.widths_in.left,
            y=self.inner_bounds_in.y - self.widths_in.top,
            width=self.inner_bounds_in.width + self.widths_in.left + self.widths_in.right,
            height=self.inner_bounds_in.height + self.widths_in.top + self.widths_in.bottom,
        )


@dataclass
class BorderLayer(Layer):
    type: str = "border"
    border_spec: BorderSpec = field(default_factory=BorderSpec)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.type != "border":
            raise ValueError(f"BorderLayer must have type='border', got {self.type!r}.")


@dataclass
class FreeformPolygon:
    """Freely placed vector polygon (appliqué / improv shape) in quilt inches."""

    id: str
    points: list[Point]
    x_in: float = 0.0
    y_in: float = 0.0
    scale: float = 1.0
    rotation_deg: float = 0.0
    fabric_id: str | None = None
    name: str = "Shape"
    fussy_cut: FussyCutTransform | None = None
    holes: list[list[Point]] = field(default_factory=list)
    motif_group_id: str | None = None

    def __post_init__(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("FreeformPolygon id must not be empty.")
        if self.scale <= 0:
            raise ValueError("FreeformPolygon scale must be positive.")
        normalized: list[Point] = [(float(pt[0]), float(pt[1])) for pt in self.points]
        if len(normalized) < 3:
            raise ValueError("FreeformPolygon must have at least 3 points.")
        self.points = normalized
        self.holes = [
            [(float(pt[0]), float(pt[1])) for pt in ring]
            for ring in self.holes
            if len(ring) >= 3
        ]
        self.rotation_deg = float(self.rotation_deg) % 360.0

    def _local_to_world(self, pts: list[Point]) -> list[Point]:
        rad = math.radians(self.rotation_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        result: list[Point] = []
        for lx, ly in pts:
            sx, sy = lx * self.scale, ly * self.scale
            rx = sx * cos_a - sy * sin_a
            ry = sx * sin_a + sy * cos_a
            result.append((self.x_in + rx, self.y_in + ry))
        return result

    def world_points(self) -> list[Point]:
        """Return polygon vertices transformed into quilt-inch coordinates."""
        return self._local_to_world(self.points)

    def world_holes(self) -> list[list[Point]]:
        """Return interior hole contours transformed into quilt-inch coordinates."""
        return [self._local_to_world(ring) for ring in self.holes if len(ring) >= 3]


@dataclass
class FloatingBlock:
    """Freely positioned, scaled, and rotated reusable Block on a FreeformLayer."""

    id: str
    block_key: str
    x_in: float = 0.0
    y_in: float = 0.0
    width_in: float = 12.0
    height_in: float = 12.0
    scale: float = 1.0
    rotation_deg: float = 0.0
    flip_h: bool = False
    flip_v: bool = False
    slot_fabrics: dict[int, str] = field(default_factory=dict)
    patch_overrides: dict[int, str] = field(default_factory=dict)
    name: str = ""
    fussy_cuts: dict[int, FussyCutTransform] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("FloatingBlock id must not be empty.")
        if not self.block_key:
            raise ValueError("FloatingBlock block_key must not be empty.")
        if self.width_in <= 0 or self.height_in <= 0:
            raise ValueError("FloatingBlock width_in and height_in must be positive.")
        if self.scale <= 0:
            raise ValueError("FloatingBlock scale must be positive.")
        self.rotation_deg = float(self.rotation_deg) % 360.0
        self.slot_fabrics = {int(k): v for k, v in self.slot_fabrics.items()}
        self.patch_overrides = {int(k): v for k, v in self.patch_overrides.items()}
        self.fussy_cuts = {int(k): v for k, v in self.fussy_cuts.items()}

    def cell_polygon(self) -> list[Point]:
        """Return the 4 rotated/scaled corners of this floating block in quilt inches."""
        hw = (self.width_in * self.scale) / 2.0
        hh = (self.height_in * self.scale) / 2.0
        rad = math.radians(self.rotation_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
        return [
            (self.x_in + cx * cos_a - cy * sin_a, self.y_in + cx * sin_a + cy * cos_a)
            for cx, cy in corners
        ]

    def footprint_size_in(self) -> tuple[float, float]:
        """Return world axis-aligned ``(width_in, height_in)`` accounting for scale & rotation."""
        pts = self.cell_polygon()
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (max(xs) - min(xs), max(ys) - min(ys))


@dataclass
class FreeformLayer(Layer):
    """Vector layer holding freely placed appliqué polygons and floating blocks."""

    type: str = "freeform"
    polygons: list[FreeformPolygon] = field(default_factory=list)
    blocks: list[FloatingBlock] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.type != "freeform":
            raise ValueError(f"FreeformLayer must have type='freeform', got {self.type!r}.")
        poly_ids = [p.id for p in self.polygons]
        block_ids = [b.id for b in self.blocks]
        if len(poly_ids) != len(set(poly_ids)):
            raise ValueError("FreeformPolygon IDs within a FreeformLayer must be unique.")
        if len(block_ids) != len(set(block_ids)):
            raise ValueError("FloatingBlock IDs within a FreeformLayer must be unique.")

    def get_polygon(self, item_id: str) -> FreeformPolygon:
        for poly in self.polygons:
            if poly.id == item_id:
                return poly
        raise KeyError(f"FreeformPolygon {item_id!r} not found on layer '{self.id}'.")

    def get_block(self, item_id: str) -> FloatingBlock:
        for fb in self.blocks:
            if fb.id == item_id:
                return fb
        raise KeyError(f"FloatingBlock {item_id!r} not found on layer '{self.id}'.")


@dataclass
class ReferenceLayer(Layer):
    """Background photo/sketch layer with adjustable opacity for tracing."""

    type: str = "reference"
    locked: bool = True
    opacity: float = 0.45
    image_path: str = ""
    x_in: float = 0.0
    y_in: float = 0.0
    width_in: float = 48.0
    height_in: float = 48.0
    rotation_deg: float = 0.0

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.type != "reference":
            raise ValueError(f"ReferenceLayer must have type='reference', got {self.type!r}.")
        if self.width_in <= 0 or self.height_in <= 0:
            raise ValueError("ReferenceLayer width_in and height_in must be positive.")
        self.rotation_deg = float(self.rotation_deg) % 360.0


@dataclass
class BackgroundLayer(Layer):
    """Solid color or fabric background layer sitting behind other quilt layers."""

    type: str = "background"
    fabric_id: str | None = None
    fit_to_canvas: bool = True
    x_in: float = 0.0
    y_in: float = 0.0
    width_in: float = 48.0
    height_in: float = 48.0
    yardage_mode: BackgroundYardageMode = "whole_piece"

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.type != "background":
            raise ValueError(f"BackgroundLayer must have type='background', got {self.type!r}.")
        if self.width_in <= 0 or self.height_in <= 0:
            raise ValueError("BackgroundLayer width_in and height_in must be positive.")
        if self.yardage_mode not in BACKGROUND_YARDAGE_MODES:
            raise ValueError(f"Unsupported BackgroundLayer yardage_mode: {self.yardage_mode!r}.")

    def effective_bounds_in(self, quilt_width_in: float, quilt_height_in: float) -> RectBounds:
        """Return effective bounds in quilt inches (full quilt when fit_to_canvas is True)."""
        if self.fit_to_canvas:
            return RectBounds(0.0, 0.0, float(quilt_width_in), float(quilt_height_in))
        return RectBounds(self.x_in, self.y_in, self.width_in, self.height_in)

    def polygon_points(self, quilt_width_in: float, quilt_height_in: float) -> list[Point]:
        """Return clockwise corner points of this background layer in quilt inches."""
        b = self.effective_bounds_in(quilt_width_in, quilt_height_in)
        return [
            (b.x, b.y),
            (b.x + b.width, b.y),
            (b.x + b.width, b.y + b.height),
            (b.x, b.y + b.height),
        ]


@dataclass
class FPPPiece:
    """Single numbered piece inside a Foundation Paper Piecing section (normalized [0, 1])."""

    piece_number: int
    points: list[Point]
    color_slot: int = 1
    fabric_id: str | None = None
    label: str = ""
    fussy_cut: FussyCutTransform | None = None

    def __post_init__(self) -> None:
        if self.piece_number < 1:
            raise ValueError("FPPPiece piece_number must be >= 1.")
        if self.color_slot < 1:
            raise ValueError("FPPPiece color_slot must be >= 1.")
        normalized: list[Point] = [(float(pt[0]), float(pt[1])) for pt in self.points]
        if len(normalized) < 3:
            raise ValueError("FPPPiece must have at least 3 points.")
        self.points = normalized


@dataclass
class FPPSection:
    """Foundation Paper Piecing section with sewing-order pieces and physical dimensions."""

    id: str
    label: str = "A"
    x_in: float = 0.0
    y_in: float = 0.0
    width_in: float = 12.0
    height_in: float = 12.0
    rotation_deg: float = 0.0
    pieces: list[FPPPiece] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("FPPSection id must not be empty.")
        if not self.label or not self.label.strip():
            self.label = "A"
        if self.width_in <= 0 or self.height_in <= 0:
            raise ValueError("FPPSection width_in and height_in must be positive.")
        self.rotation_deg = float(self.rotation_deg) % 360.0
        nums = [p.piece_number for p in self.pieces]
        if len(nums) != len(set(nums)):
            raise ValueError("FPPPiece piece_number values within a section must be unique.")

    def get_piece(self, piece_number: int) -> FPPPiece:
        for piece in self.pieces:
            if piece.piece_number == piece_number:
                return piece
        raise KeyError(f"Piece #{piece_number} not found in FPP section '{self.label}'.")

    def piece_display_label(self, piece: FPPPiece) -> str:
        return piece.label if piece.label else f"{self.label}{piece.piece_number}"

    def section_quad_in(self) -> list[Point]:
        """Return the 4 rotated corners of this FPP section in quilt inches."""
        cx = self.x_in + self.width_in / 2.0
        cy = self.y_in + self.height_in / 2.0
        hw = self.width_in / 2.0
        hh = self.height_in / 2.0
        rad = math.radians(self.rotation_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
        return [
            (cx + dx * cos_a - dy * sin_a, cy + dx * sin_a + dy * cos_a)
            for dx, dy in corners
        ]


@dataclass
class FPPLayer(Layer):
    """Foundation Paper Piecing layer holding numbered sections for template export."""

    type: str = "fpp"
    sections: list[FPPSection] = field(default_factory=list)
    show_numbers: bool = True

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.type != "fpp":
            raise ValueError(f"FPPLayer must have type='fpp', got {self.type!r}.")
        sec_ids = [s.id for s in self.sections]
        if len(sec_ids) != len(set(sec_ids)):
            raise ValueError("FPPSection IDs within an FPPLayer must be unique.")

    def get_section(self, section_id: str) -> FPPSection:
        for section in self.sections:
            if section.id == section_id:
                return section
        raise KeyError(f"FPPSection {section_id!r} not found on layer '{self.id}'.")


@dataclass
class FPPPattern:
    """Reusable multi-section Foundation Paper Piecing pattern stored in the FPP Library."""

    name: str
    width_in: float = 12.0
    height_in: float = 12.0
    sections: list[FPPSection] = field(default_factory=list)
    notes: str = ""
    assembly_steps: list[str] = field(default_factory=list)
    is_builtin: bool = False
    source_library_id: int | None = None
    created_at: str | None = None

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError("FPPPattern name must not be empty.")
        if self.width_in <= 0 or self.height_in <= 0:
            raise ValueError("FPPPattern width_in and height_in must be positive.")
        sec_ids = [s.id for s in self.sections]
        if len(sec_ids) != len(set(sec_ids)):
            raise ValueError("FPPSection IDs within an FPPPattern must be unique.")

    @property
    def total_piece_count(self) -> int:
        return sum(len(sec.pieces) for sec in self.sections)

    @property
    def section_labels(self) -> list[str]:
        return [sec.label for sec in self.sections]

    def color_slots(self) -> list[int]:
        return sorted({p.color_slot for sec in self.sections for p in sec.pieces})


def resolve_grid_line_color(
    layers: Sequence[Layer],
    target_layer: GridLayer,
) -> str:
    """Resolve the display hex color for a GridLayer's guide lines.

    - If the layer specifies an explicit ``grid_line_color``, always honor it.
    - If there is only a single GridLayer in the quilt, keep neutral studio gray
      (``DEFAULT_SINGLE_GRID_LINE_COLOR``) so simple quilts stay color-neutral.
    - When 2+ GridLayers exist, automatically assign each GridLayer a distinct
      studio guide color from ``LAYER_GRID_LINE_PALETTE`` in bottom-to-top order.
    """
    explicit = target_layer.grid_spec.grid_line_color
    if explicit is not None:
        return explicit

    grid_layers = [layer for layer in layers if isinstance(layer, GridLayer)]
    if len(grid_layers) <= 1:
        return DEFAULT_SINGLE_GRID_LINE_COLOR

    for idx, layer in enumerate(grid_layers):
        if layer.id == target_layer.id:
            return LAYER_GRID_LINE_PALETTE[idx % len(LAYER_GRID_LINE_PALETTE)]
    return LAYER_GRID_LINE_PALETTE[0]


def should_show_grid_color_badge(
    layers: Sequence[Layer],
    target_layer: GridLayer,
) -> bool:
    """Return True when the Layers panel should show a grid-line color dot for ``target_layer``."""
    if target_layer.grid_spec.grid_line_color is not None:
        return True
    grid_count = sum(1 for layer in layers if isinstance(layer, GridLayer))
    return grid_count >= 2
