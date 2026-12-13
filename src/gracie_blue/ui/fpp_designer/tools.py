from __future__ import annotations

from enum import StrEnum

from PySide6.QtGui import (
    QColor,
)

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


EXTENDED_SLOT_COLORS: tuple[str, ...] = (
    "#15803D",  # 7 - Forest
    "#9333EA",  # 8 - Violet
    "#E11D48",  # 9 - Crimson
    "#0284C7",  # 10 - Azure
    "#CA8A04",  # 11 - Mustard
    "#0D9488",  # 12 - Teal
    "#EA580C",  # 13 - Tangerine
    "#4F46E5",  # 14 - Cobalt
    "#65A30D",  # 15 - Olive
    "#BE185D",  # 16 - Berry
    "#334155",  # 17 - Charcoal
    "#D97706",  # 18 - Marigold
)


class FPPEditorTool(StrEnum):
    SPLIT_LINE = "split_line"
    ASSIGN_SECTION = "assign_section"
    PAINT_FABRIC = "paint_fabric"
    MERGE_PIECES = "merge_pieces"
    EYEDROPPER = "eyedropper"
    EDIT_VERTICES = "edit_vertices"
    POSITION_PHOTO = "position_photo"


FPP_TOOL_TITLES: dict[FPPEditorTool, str] = {
    FPPEditorTool.SPLIT_LINE: "Split Line",
    FPPEditorTool.ASSIGN_SECTION: "Assign Section",
    FPPEditorTool.PAINT_FABRIC: "Paint Fabric",
    FPPEditorTool.MERGE_PIECES: "Merge Pieces",
    FPPEditorTool.EYEDROPPER: "Eyedropper",
    FPPEditorTool.EDIT_VERTICES: "Edit Vertices",
    FPPEditorTool.POSITION_PHOTO: "Adjust Photo",
}

FPP_TOOL_HINTS: dict[FPPEditorTool, str] = {
    FPPEditorTool.SPLIT_LINE: (
        "Split Line (S): Drag a straight seam across pieces (hold Shift for 15° snap; "
        "Auto-Extend & Symmetry options above). Wheel zooms, Space+Drag pans."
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
        "Edit Vertices (V): Drag any interior or border vertex handle to nudge seams smoothly "
        "(hold Shift to snap to grid). Locked sections stay fixed."
    ),
    FPPEditorTool.POSITION_PHOTO: (
        "Adjust Photo (M): Drag photo to move, drag corners or scroll to scale (Ctrl+Scroll zooms "
        "canvas), drag top handle to rotate — then click 'Set & Crop Photo'."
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
