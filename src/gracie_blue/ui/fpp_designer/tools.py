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


class FPPEditorTool(StrEnum):
    SPLIT_LINE = "split_line"
    ASSIGN_SECTION = "assign_section"
    PAINT_FABRIC = "paint_fabric"
    MERGE_PIECES = "merge_pieces"
    POSITION_PHOTO = "position_photo"


FPP_TOOL_TITLES: dict[FPPEditorTool, str] = {
    FPPEditorTool.SPLIT_LINE: "Split Line",
    FPPEditorTool.ASSIGN_SECTION: "Assign Section",
    FPPEditorTool.PAINT_FABRIC: "Paint Fabric",
    FPPEditorTool.MERGE_PIECES: "Merge Pieces",
    FPPEditorTool.POSITION_PHOTO: "Adjust Photo",
}

FPP_TOOL_HINTS: dict[FPPEditorTool, str] = {
    FPPEditorTool.SPLIT_LINE: (
        "Split Line (S): Drag a straight seam across pieces (snaps to vertices, edges & grid). "
        "Wheel zooms, Space+Drag pans."
    ),
    FPPEditorTool.ASSIGN_SECTION: (
        "Assign Section (A): Click or drag across pieces to group into the active section "
        "(keys 1–6 pick A–F)."
    ),
    FPPEditorTool.PAINT_FABRIC: (
        "Paint Fabric (P): Click or drag across pieces to paint with the active color slot / "
        "fabric (keys 1–6 pick slot)."
    ),
    FPPEditorTool.MERGE_PIECES: (
        "Merge Pieces (E): Click two adjacent pieces to merge them across their shared seam."
    ),
    FPPEditorTool.POSITION_PHOTO: (
        "Adjust Photo (M): Drag photo to move, drag corners or scroll to scale (Ctrl+Scroll zooms "
        "canvas), drag top handle to rotate — then click 'Set & Crop Photo'."
    ),
}





def section_accent_qcolor(label: str) -> QColor:
    code = SECTION_ACCENT_COLORS.get(label.strip().upper())
    if code is not None:
        return QColor(code)
    palette = list(SECTION_ACCENT_COLORS.values())
    idx = abs(hash(label)) % len(palette)
    return QColor(palette[idx])
