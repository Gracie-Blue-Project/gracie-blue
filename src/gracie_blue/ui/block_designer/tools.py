from __future__ import annotations

from enum import StrEnum

BLOCK_CANVAS_SIZE = 440.0
SVG_FILE_FILTER = "SVG Vector Blocks (*.svg);;All Files (*)"
MIN_CANVAS_ZOOM = 0.4
MAX_CANVAS_ZOOM = 6.0


class BlockEditorTool(StrEnum):
    DRAW_SEAM = "draw_seam"
    DRAW_CURVE = "draw_curve"
    ERASE_SEAM = "erase_seam"
    STAMP_UNIT = "stamp_unit"
    PAINT_SLOT = "paint_slot"
    EYEDROPPER = "eyedropper"


BLOCK_TOOL_TITLES: dict[BlockEditorTool, str] = {
    BlockEditorTool.DRAW_SEAM: "Draw Seam",
    BlockEditorTool.DRAW_CURVE: "Draw Curve",
    BlockEditorTool.STAMP_UNIT: "Stamp Unit",
    BlockEditorTool.PAINT_SLOT: "Paint Slot",
    BlockEditorTool.EYEDROPPER: "Eyedropper",
    BlockEditorTool.ERASE_SEAM: "Erase Seam",
}

TOOL_HINTS: dict[BlockEditorTool, str] = {
    BlockEditorTool.DRAW_SEAM: (
        "Draw Seam (S): Click & drag between snap dots to split patches with a straight seam. "
        "Wheel zooms, Space+Drag pans."
    ),
    BlockEditorTool.DRAW_CURVE: (
        "Draw Curve (C): 1) Drag start → end point, 2) Move mouse to bend the curve, "
        "3) Click to commit (Esc or Right-click cancels)."
    ),
    BlockEditorTool.STAMP_UNIT: (
        "Stamp Unit (U): Hover a grid cell to preview straight or curved units; "
        "Left-click to stamp, Right-click or R to rotate 90°."
    ),
    BlockEditorTool.PAINT_SLOT: (
        "Paint Slot (P): Click or drag across patches to assign the active Color Slot "
        "(keys 1–9; Alt+Click samples a patch's slot)."
    ),
    BlockEditorTool.EYEDROPPER: (
        "Eyedropper (I): Click any patch to sample its Color Slot and switch to Paint."
    ),
    BlockEditorTool.ERASE_SEAM: (
        "Erase Seam (E): Hover a straight seam or curved arc (highlighted red) and click to remove."
    ),
}
