from __future__ import annotations

from gracie_blue.operations import (
    RecolorScope,
)
from gracie_blue.ui.canvas import CanvasTool

GRACIE_FILE_FILTER = "Gracie Blue Quilts (*.gracie);;All Files (*)"
BLOCK_PACK_FILE_FILTER = "Gracie Block Packs (*.gracieblock *.json);;All Files (*)"
FPP_PACK_FILE_FILTER = "Gracie FPP Packs (*.graciefpp *.json);;All Files (*)"

TOOL_HINTS: dict[CanvasTool, str] = {
    CanvasTool.PLACE_BLOCK: (
        "Place Block: Click cell to place; click again or right-click to rotate 90°"
    ),
    CanvasTool.ROTATE: (
        "Rotate / Flip: Left-click to rotate 90° (Shift: CCW); right-click to flip"
    ),
    CanvasTool.RECOLOR: (
        "Recolor: Left-click to paint with selected fabric; right-click to sample (Eyedropper)"
    ),
    CanvasTool.CLEAR_CELL: "Clear Cell: Click a cell to remove its block",
    CanvasTool.SELECT_CELLS: (
        "Select / Move: Drag marquee or shapes (corners scale, top rotates), or right-click menu"
    ),
    CanvasTool.DRAW_FREEFORM: (
        "Freeform / Appliqué: Stamp shapes, drop floating blocks, or click vertices to trace"
    ),
    CanvasTool.EYEDROPPER: (
        "Eyedropper: Left-click to sample fabric; right-click to paint (Recolor)"
    ),
    CanvasTool.PAN: "Hand / Pan: Drag anywhere on the canvas to pan; scroll wheel to zoom",
    CanvasTool.MEASURE: (
        "Tape Measure: Click and drag between two points to measure (Shift: 45° snap; Esc: clear)"
    ),
}

SCOPE_HINTS: dict[RecolorScope, str] = {
    RecolorScope.PATCH: "Recolor (Patch): Paints only the clicked patch",
    RecolorScope.BLOCK: "Recolor (Block): Paints all patches sharing that color slot in the block",
    RecolorScope.LAYER: "Recolor (Layer): Swaps clicked fabric across the active layer",
    RecolorScope.ALL_LAYERS: (
        "Recolor (All Layers): Swaps clicked fabric across all unlocked layers"
    ),
}

RECOLOR_SCOPE_LABELS: dict[RecolorScope, str] = {
    RecolorScope.PATCH: "Patch",
    RecolorScope.BLOCK: "Block",
    RecolorScope.LAYER: "Layer",
    RecolorScope.ALL_LAYERS: "All Layers",
}

TOOL_TOOLTIPS: dict[CanvasTool, str] = {
    CanvasTool.PLACE_BLOCK: (
        "Place Block (B) — click cells to stamp the active block; right-click to rotate 90°"
    ),
    CanvasTool.ROTATE: (
        "Rotate / Flip (R) — click blocks to rotate 90° (Shift reverses; right-click flips)"
    ),
    CanvasTool.RECOLOR: (
        "Recolor (G) — left-click to paint patches/fabrics; right-click to sample fabric "
        "(Eyedropper); Shift+Right-click for Fussy Cut"
    ),
    CanvasTool.EYEDROPPER: (
        "Eyedropper (I) — left-click to sample fabric & block; right-click to paint (Recolor)"
    ),
    CanvasTool.CLEAR_CELL: "Clear Cell (E) — click cells to remove placed blocks or fabric fills",
    CanvasTool.SELECT_CELLS: (
        "Select / Move (V) — drag marquee over grid cells or move/scale/rotate freeform shapes"
    ),
    CanvasTool.DRAW_FREEFORM: (
        "Freeform / Appliqué (P) — stamp shapes, place floating blocks, or trace custom polygons"
    ),
    CanvasTool.PAN: (
        "Hand / Pan (H) — click and drag to pan around large quilts (Space works from any tool)"
    ),
    CanvasTool.MEASURE: (
        "Tape Measure (M) — click and drag between any two points to read exact distance & angle"
    ),
}
