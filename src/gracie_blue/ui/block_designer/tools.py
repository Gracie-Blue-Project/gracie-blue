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
    EDIT_VERTICES = "edit_vertices"
    OFFSET_SEAM = "offset_seam"
    CONSTRUCTION = "construction"


BLOCK_TOOL_TITLES: dict[BlockEditorTool, str] = {
    BlockEditorTool.DRAW_SEAM: "Draw Seam",
    BlockEditorTool.DRAW_CURVE: "Draw Curve",
    BlockEditorTool.STAMP_UNIT: "Stamp Unit",
    BlockEditorTool.PAINT_SLOT: "Paint Slot",
    BlockEditorTool.EYEDROPPER: "Eyedropper",
    BlockEditorTool.ERASE_SEAM: "Erase Seam",
    BlockEditorTool.EDIT_VERTICES: "Edit Vertices",
    BlockEditorTool.OFFSET_SEAM: "Offset Seam",
    BlockEditorTool.CONSTRUCTION: "Guide Line",
}

TOOL_HINTS: dict[BlockEditorTool, str] = {
    BlockEditorTool.DRAW_SEAM: (
        "Draw Seam (S): Drag to slice patches (Shift=15° lock, Alt=suspend snap, "
        "type digits + Enter for exact length). Wheel zooms, Space+Drag pans."
    ),
    BlockEditorTool.DRAW_CURVE: (
        "Draw Curve (C): 1) Drag start → end point, 2) Move mouse to bend the curve, "
        "3) Click to commit (Esc or Right-click cancels)."
    ),
    BlockEditorTool.STAMP_UNIT: (
        "Stamp Unit (U): Click a cell or drag across a span (e.g. 2×1) to stamp; "
        "Right-click or R to rotate 90°."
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
    BlockEditorTool.EDIT_VERTICES: (
        "Edit Vertices (V): Drag shared vertices to adjust seams; click to select & nudge "
        'with Arrow keys (1/16", Shift+Arrow=1/4").'
    ),
    BlockEditorTool.OFFSET_SEAM: (
        "Offset Seam (O): Hover a seam/edge and drag (or type inches + Enter) to add a "
        "parallel seam."
    ),
    BlockEditorTool.CONSTRUCTION: (
        "Guide Line (G): Drag a non-cutting construction line (Shift+Drag = compass circle). "
        "Seams snap to guide intersections."
    ),
}
