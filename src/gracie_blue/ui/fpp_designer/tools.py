from __future__ import annotations

from enum import StrEnum

from PySide6.QtGui import (
    QColor,
)

from gracie_blue.ui.icons import EXTENDED_SLOT_COLORS as EXTENDED_SLOT_COLORS

FPP_CANVAS_PX = 460.0
MIN_FPP_ZOOM = 0.4
MAX_FPP_ZOOM = 6.0

SECTION_ACCENT_COLORS: dict[str, str] = {
    "A": "#2563EB",
    "B": "#059669",
    "C": "#D97706",
    "D": "#7C3AED",
    "E": "#DB2777",
    "F": "#0891B2",
    "G": "#EA580C",
    "H": "#4F46E5",
}

SECTION_ACCENT_PALETTE: tuple[str, ...] = (
    "#2563EB",  # A - Blue
    "#059669",  # B - Emerald
    "#D97706",  # C - Amber
    "#7C3AED",  # D - Violet
    "#DB2777",  # E - Pink
    "#0891B2",  # F - Cyan
    "#EA580C",  # G - Orange
    "#4F46E5",  # H - Indigo
    "#16A34A",  # I - Green
    "#DC2626",  # J - Red
    "#0D9488",  # K - Teal
    "#9333EA",  # L - Purple
    "#CA8A04",  # M - Gold
    "#E11D48",  # N - Rose
    "#0284C7",  # O - Sky
    "#65A30D",  # P - Lime
)


class FPPEditorTool(StrEnum):
    SPLIT_LINE = "split_line"
    ASSIGN_SECTION = "assign_section"
    PAINT_FABRIC = "paint_fabric"
    MERGE_PIECES = "merge_pieces"
    EYEDROPPER = "eyedropper"
    EDIT_VERTICES = "edit_vertices"
    POSITION_PHOTO = "position_photo"
    OFFSET_SEAM = "offset_seam"
    SPLIT_SECTION = "split_section"
    ORDER_PIECES = "order_pieces"
    CONSTRUCTION = "construction"


FPP_TOOL_TITLES: dict[FPPEditorTool, str] = {
    FPPEditorTool.SPLIT_LINE: "Split Line",
    FPPEditorTool.ASSIGN_SECTION: "Assign Section",
    FPPEditorTool.PAINT_FABRIC: "Paint Fabric",
    FPPEditorTool.MERGE_PIECES: "Merge Pieces",
    FPPEditorTool.EYEDROPPER: "Eyedropper",
    FPPEditorTool.EDIT_VERTICES: "Edit Vertices",
    FPPEditorTool.POSITION_PHOTO: "Adjust Photo",
    FPPEditorTool.OFFSET_SEAM: "Offset Seam",
    FPPEditorTool.SPLIT_SECTION: "Split Section",
    FPPEditorTool.ORDER_PIECES: "Order Pieces",
    FPPEditorTool.CONSTRUCTION: "Guide Line",
}

FPP_TOOL_HINTS: dict[FPPEditorTool, str] = {
    FPPEditorTool.SPLIT_LINE: (
        "Split Line (S): Drag a straight seam (Shift=15° lock, Alt=suspend snap, "
        "type digits + Enter for exact length). Wheel zooms, Space+Drag pans."
    ),
    FPPEditorTool.ASSIGN_SECTION: (
        "Assign Section (A): Click or drag across pieces to group into the active section "
        "(keys 1–9 pick sections; Alt+Click samples a piece's section; + adds A–Z, AA…)."
    ),
    FPPEditorTool.PAINT_FABRIC: (
        "Paint Fabric (P): Click or drag across pieces to paint with active color slot / "
        "fabric (keys 1–6 pick slot; Alt+Click samples a piece)."
    ),
    FPPEditorTool.MERGE_PIECES: (
        "Merge Pieces (E): Click any highlighted seam to dissolve it in one click, or click "
        "two adjacent pieces to merge."
    ),
    FPPEditorTool.EYEDROPPER: (
        "Eyedropper (I): Click a piece to sample its fabric/color slot (Shift+Click also "
        "picks its section)."
    ),
    FPPEditorTool.EDIT_VERTICES: (
        "Edit Vertices (V): Drag vertex handles (Ctrl+Drag slides along host seam; "
        "drag seam midpoint to slide whole seam parallel). Locked sections stay fixed."
    ),
    FPPEditorTool.POSITION_PHOTO: (
        "Adjust Photo (M): Drag photo to move, drag corners or scroll to scale (Ctrl+Scroll zooms "
        "canvas), drag top handle to rotate — then click 'Set & Crop Photo'."
    ),
    FPPEditorTool.OFFSET_SEAM: (
        "Offset Seam (O): Hover a seam/border and drag (or type inches + Enter) to add a "
        "parallel split seam."
    ),
    FPPEditorTool.SPLIT_SECTION: (
        "Split Section (B): Hover any wall-to-wall straight seam inside a section "
        "(highlighted emerald) and click to split into two sections."
    ),
    FPPEditorTool.ORDER_PIECES: (
        "Order Pieces (N): Click pieces 1→2→3… to set sewing order manually "
        "(green = valid straight join, red = Y-seam conflict)."
    ),
    FPPEditorTool.CONSTRUCTION: (
        "Guide Line (G): Drag a non-cutting construction line (Shift+Drag = compass circle). "
        "Split lines snap to guide intersections."
    ),
}





def _section_label_index(label: str) -> int:
    cleaned = label.strip().upper()
    if not cleaned or not cleaned.isalpha():
        return sum(ord(ch) for ch in cleaned)
    val = 0
    for ch in cleaned:
        val = val * 26 + (ord(ch) - ord("A") + 1)
    return max(0, val - 1)


def section_accent_hex(label: str) -> str:
    """Return a deterministic high-contrast accent hex color for any section label."""
    cleaned = label.strip().upper()
    code = SECTION_ACCENT_COLORS.get(cleaned)
    if code is not None:
        return code
    idx = _section_label_index(cleaned)
    return SECTION_ACCENT_PALETTE[idx % len(SECTION_ACCENT_PALETTE)]


def section_accent_qcolor(label: str) -> QColor:
    return QColor(section_accent_hex(label))
