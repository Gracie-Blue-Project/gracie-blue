from __future__ import annotations

from enum import StrEnum

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QWidget,
)

from gracie_blue.ui.canvas import CanvasTool


class RotateClickAction(StrEnum):
    ROTATE_CW = "rotate_cw"
    ROTATE_CCW = "rotate_ccw"
    FLIP_H = "flip_h"
    FLIP_V = "flip_v"


class FreeformDrawMode(StrEnum):
    DRAW_POLYGON = "draw_polygon"
    STAMP_APPLIQUE = "stamp_applique"
    FLOATING_BLOCK = "floating_block"


TOOL_TITLES: dict[CanvasTool, str] = {
    CanvasTool.PLACE_BLOCK: "Place Block",
    CanvasTool.ROTATE: "Rotate / Flip",
    CanvasTool.RECOLOR: "Recolor",
    CanvasTool.CLEAR_CELL: "Clear Cell",
    CanvasTool.SELECT_CELLS: "Select / Move",
    CanvasTool.DRAW_FREEFORM: "Freeform / Appliqué",
    CanvasTool.EYEDROPPER: "Eyedropper",
    CanvasTool.PAN: "Hand / Pan",
    CanvasTool.MEASURE: "Tape Measure",
}


class _BoundedComboBox(QComboBox):
    """QComboBox whose scrollable dropdown never exceeds ~48% of monitor height."""

    def __init__(self, parent: QWidget | None = None, *, max_screen_fraction: float = 0.48) -> None:
        super().__init__(parent)
        self._max_screen_fraction = max(0.25, min(0.75, float(max_screen_fraction)))
        self.setMaxVisibleItems(14)

    def _compute_popup_bounds(self) -> tuple[int, int]:
        screen = self.screen() or QApplication.primaryScreen()
        avail_h = screen.availableGeometry().height() if screen is not None else 900
        max_px = max(200, int(avail_h * self._max_screen_fraction))
        row_h = max(24, self.iconSize().height() + 8, self.fontMetrics().height() + 10)
        max_items = max(6, min(18, max_px // row_h))
        return (max_px, max_items)

    def showPopup(self) -> None:
        max_px, max_items = self._compute_popup_bounds()
        self.setMaxVisibleItems(max_items)
        view = self.view()
        if view is not None:
            view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            view.setMaximumHeight(max_px)
        super().showPopup()
