from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Literal

from gracie_blue.models.assets import Block, Fabric
from gracie_blue.models.layers import Layer, LayerGroup

DisplayUnits = Literal["in", "mm", "cm"]
CanvasBackgroundMode = Literal["color", "fabric"]
CANVAS_BACKGROUND_MODES: tuple[CanvasBackgroundMode, ...] = ("color", "fabric")
DEFAULT_CANVAS_COLOR_HEX = "#FCFCFA"
QuiltingPattern = Literal["none", "matchstick", "crosshatch", "echo", "stipple"]
QUILTING_PATTERNS: tuple[QuiltingPattern, ...] = (
    "none",
    "matchstick",
    "crosshatch",
    "echo",
    "stipple",
)
QuiltingStitchStyle = Literal["running", "continuous", "triple_bean"]
QUILTING_STITCH_STYLES: tuple[QuiltingStitchStyle, ...] = (
    "running",
    "continuous",
    "triple_bean",
)
CURRENT_SCHEMA_VERSION = 1


@dataclass
class CanvasBackgroundSpec:
    """Document-level quilt canvas backdrop: solid display color or optional wholecloth fabric."""

    mode: CanvasBackgroundMode = "color"
    color_hex: str = DEFAULT_CANVAS_COLOR_HEX
    fabric_id: str | None = None
    include_in_yardage: bool = True

    def __post_init__(self) -> None:
        if self.mode not in CANVAS_BACKGROUND_MODES:
            raise ValueError(f"Unsupported canvas background mode: {self.mode!r}.")
        raw = (self.color_hex or "").strip()
        if not raw.startswith("#") or len(raw) not in (4, 7):
            raw = DEFAULT_CANVAS_COLOR_HEX
        self.color_hex = raw.upper()
        self.include_in_yardage = bool(self.include_in_yardage)


@dataclass
class QuiltingOverlaySpec:
    """Non-destructive quilting / stitching preview overlay parameters."""

    enabled: bool = False
    pattern: QuiltingPattern = "crosshatch"
    spacing_in: float = 2.0
    thread_color_hex: str = "#FFFFFF"
    opacity: float = 0.65
    angle_deg: float = 45.0
    stitch_style: QuiltingStitchStyle = "running"
    show_stitch_shadow: bool = True

    def __post_init__(self) -> None:
        if self.pattern not in QUILTING_PATTERNS:
            raise ValueError(f"Unsupported quilting pattern: {self.pattern!r}.")
        if self.stitch_style not in QUILTING_STITCH_STYLES:
            raise ValueError(f"Unsupported quilting stitch_style: {self.stitch_style!r}.")
        self.spacing_in = max(0.25, min(12.0, float(self.spacing_in)))
        self.opacity = max(0.05, min(1.0, float(self.opacity)))
        self.angle_deg = float(self.angle_deg) % 180.0
        self.show_stitch_shadow = bool(self.show_stitch_shadow)


@dataclass
class ColorwayVariation:
    """Saved fabric colorway variation inside a QuiltDocument (zero layout duplication)."""

    id: str
    name: str
    fabrics: dict[str, Fabric] = field(default_factory=dict)
    layer_fabric_state: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id or not self.id.strip():
            raise ValueError("Colorway id must not be empty.")
        if not self.name or not self.name.strip():
            raise ValueError("Colorway name must not be empty.")


@dataclass
class ProjectSpecCard:
    """Quilt project notes and sewing-room specification card stored inside .gracie files."""

    recipient: str = ""
    occasion: str = ""
    maker: str = ""
    batting: str = ""
    thread: str = ""
    backing_notes: str = ""
    start_date: str = ""
    finish_date: str = ""
    care_notes: str = ""
    assembly_notes: str = ""

    def has_content(self) -> bool:
        return any(
            bool(val.strip())
            for val in (
                self.recipient,
                self.occasion,
                self.maker,
                self.batting,
                self.thread,
                self.backing_notes,
                self.start_date,
                self.finish_date,
                self.care_notes,
                self.assembly_notes,
            )
        )

    def summary_pairs(self) -> list[tuple[str, str]]:
        """Return non-empty (label, value) pairs for Pattern Summary PDF and previews."""
        pairs: list[tuple[str, str]] = []
        fields = (
            ("Recipient", self.recipient),
            ("Occasion", self.occasion),
            ("Maker", self.maker),
            ("Batting", self.batting),
            ("Thread", self.thread),
            ("Backing / Binding", self.backing_notes),
            ("Started", self.start_date),
            ("Finished / Target", self.finish_date),
            ("Care", self.care_notes),
            ("Assembly Notes", self.assembly_notes),
        )
        for label, raw in fields:
            cleaned = raw.strip()
            if cleaned:
                pairs.append((label, cleaned))
        return pairs

    def quilt_label_text(self, quilt_name: str, width_in: float, height_in: float) -> str:
        """Format a concise ready-to-stitch quilt label text block."""
        lines: list[str] = [quilt_name.strip() or "Handmade Quilt"]
        if self.recipient.strip():
            occ = f" — {self.occasion.strip()}" if self.occasion.strip() else ""
            lines.append(f"Made for {self.recipient.strip()}{occ}")
        elif self.occasion.strip():
            lines.append(self.occasion.strip())
        if self.maker.strip():
            lines.append(f"Quilted by {self.maker.strip()}")
        date_str = self.finish_date.strip() or self.start_date.strip()
        size_str = f'{width_in:.0f}" × {height_in:.0f}"'
        if date_str:
            lines.append(f"{date_str}  |  {size_str}")
        else:
            lines.append(size_str)
        if self.care_notes.strip():
            lines.append(self.care_notes.strip())
        return "\n".join(lines)


def cutting_strip_key(fabric_id: str, strip_index: int, strip_label: str) -> str:
    """Stable identifier for one WOF strip row in the interactive Cutting Mat Checklist."""
    return f"{fabric_id}::strip_{int(strip_index)}::{strip_label.strip()}"


@dataclass
class QuiltDocument:
    name: str = "Untitled Quilt"
    width_in: float = 56.0
    height_in: float = 56.0
    display_units: DisplayUnits = "in"
    seam_allowance_in: float = 0.25
    schema_version: int = CURRENT_SCHEMA_VERSION
    fabrics: dict[str, Fabric] = field(default_factory=dict)
    blocks: dict[str, Block] = field(default_factory=dict)
    layers: list[Layer] = field(default_factory=list)
    colorways: list[ColorwayVariation] = field(default_factory=list)
    active_colorway_id: str | None = None
    canvas_background: CanvasBackgroundSpec = field(default_factory=CanvasBackgroundSpec)
    quilting_overlay: QuiltingOverlaySpec = field(default_factory=QuiltingOverlaySpec)
    project_spec: ProjectSpecCard = field(default_factory=ProjectSpecCard)
    completed_cut_keys: list[str] = field(default_factory=list)
    layer_groups: list[LayerGroup] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.width_in <= 0 or self.height_in <= 0:
            raise ValueError("Quilt width_in and height_in must be positive.")
        if self.display_units not in ("in", "mm", "cm"):
            raise ValueError(f"Unsupported display_units: {self.display_units!r}.")
        if self.seam_allowance_in < 0:
            raise ValueError("seam_allowance_in must be non-negative.")
        layer_ids = [layer.id for layer in self.layers]
        if len(layer_ids) != len(set(layer_ids)):
            raise ValueError("Layer IDs within a QuiltDocument must be unique.")
        group_ids = [grp.id for grp in self.layer_groups]
        if len(group_ids) != len(set(group_ids)):
            raise ValueError("LayerGroup IDs within a QuiltDocument must be unique.")

    def get_group(self, group_id: str) -> LayerGroup:
        for grp in self.layer_groups:
            if grp.id == group_id:
                return grp
        raise KeyError(f"LayerGroup '{group_id}' not found in document '{self.name}'.")

    def group_layers(self, group_id: str) -> list[Layer]:
        """Return member layers of ``group_id`` in document bottom-to-top z-order."""
        return [layer for layer in self.layers if layer.group_id == group_id]

    def get_layer(self, layer_id: str) -> Layer:
        for layer in self.layers:
            if layer.id == layer_id:
                return layer
        raise KeyError(f"Layer '{layer_id}' not found in document '{self.name}'.")

    def add_layer(self, layer: Layer) -> None:
        if any(existing.id == layer.id for existing in self.layers):
            raise ValueError(f"Layer with id '{layer.id}' already exists.")
        self.layers.append(layer)

    def _next_key(self, prefix: str, existing: dict[str, object]) -> str:
        index = 1
        while f"{prefix}_{index}" in existing:
            index += 1
        return f"{prefix}_{index}"

    def add_fabric(self, fabric: Fabric, key: str | None = None) -> str:
        """Snapshot a fabric copy into the document and return its document key."""
        fabric_key = key or self._next_key("fab", self.fabrics)
        self.fabrics[fabric_key] = copy.deepcopy(fabric)
        return fabric_key

    def ensure_library_fabric(self, fabric: Fabric) -> str:
        """Return existing key for a library fabric if already snapshotted, else snapshot it."""
        if fabric.source_library_id is not None:
            for key, existing in self.fabrics.items():
                if existing.source_library_id == fabric.source_library_id:
                    return key
        return self.add_fabric(fabric)

    def add_block(self, block: Block, key: str | None = None) -> str:
        """Snapshot a block copy into the document and return its document key."""
        block_key = key or self._next_key("blk", self.blocks)
        self.blocks[block_key] = copy.deepcopy(block)
        return block_key

    def ensure_library_block(self, block: Block) -> str:
        """Return existing key for a library block if already snapshotted, else snapshot it."""
        if block.is_fpp and block.fpp_pattern is not None:
            lib_fpp_id = block.fpp_pattern.source_library_id
            for key, existing in self.blocks.items():
                if not existing.is_fpp or existing.fpp_pattern is None:
                    continue
                if lib_fpp_id is not None and existing.fpp_pattern.source_library_id == lib_fpp_id:
                    return key
                if (
                    lib_fpp_id is None
                    and existing.name == block.name
                    and existing.patches == block.patches
                ):
                    return key
            return self.add_block(block)
        if block.source_library_id is not None:
            for key, existing in self.blocks.items():
                if not existing.is_fpp and existing.source_library_id == block.source_library_id:
                    return key
        return self.add_block(block)

    def is_cut_completed(self, cut_key: str) -> bool:
        return cut_key in self.completed_cut_keys

    def set_cut_completed(self, cut_key: str, completed: bool) -> bool:
        """Mark or unmark a cutting strip key; returns True if the state changed."""
        currently = cut_key in self.completed_cut_keys
        if completed and not currently:
            self.completed_cut_keys.append(cut_key)
            return True
        if not completed and currently:
            self.completed_cut_keys = [k for k in self.completed_cut_keys if k != cut_key]
            return True
        return False

    def reset_cutting_checklist(self) -> int:
        """Clear all checked cutting-mat checklist entries and return how many were cleared."""
        count = len(self.completed_cut_keys)
        self.completed_cut_keys.clear()
        return count
