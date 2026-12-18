from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QPainter,
    QPainterPath,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGraphicsPolygonItem,
    QStyleOptionGraphicsItem,
    QWidget,
)

from gracie_blue.models import (
    Point,
)

SCENE_UNITS_PER_INCH = 24.0
MIN_ZOOM = 0.1
MAX_ZOOM = 20.0


class CanvasTool(StrEnum):
    PLACE_BLOCK = "place_block"
    ROTATE = "rotate"
    RECOLOR = "recolor"
    CLEAR_CELL = "clear_cell"
    SELECT_CELLS = "select_cells"
    DRAW_FREEFORM = "draw_freeform"
    EYEDROPPER = "eyedropper"
    PAN = "pan"
    MEASURE = "measure"


@dataclass(frozen=True)
class CanvasMeasurement:
    """Two-point ruler measurement in quilt inches."""

    start_in: Point
    end_in: Point
    distance_in: float
    dx_in: float
    dy_in: float
    angle_deg: float


class PatchGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a single quilt patch polygon."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        cell_key: str,
        patch_index: int,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.cell_key = cell_key
        self.patch_index = patch_index


class BorderGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a border edge strip, pieced unit, or cornerstone."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        region_kind: str,
        region_name: str,
        color_slot: int | None = None,
        unit_index: int | None = None,
        patch_index: int | None = None,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.region_kind = region_kind
        self.region_name = region_name
        self.color_slot = color_slot
        self.unit_index = unit_index
        self.patch_index = patch_index


class FreeformPolygonGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a freely placed appliqué/improv polygon."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        item_id: str,
        holes: list[QPolygonF] | None = None,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.item_id = item_id
        self._holes: list[QPolygonF] = list(holes) if holes else []
        self._hole_path: QPainterPath | None = None
        if self._holes:
            path = QPainterPath()
            path.setFillRule(Qt.FillRule.OddEvenFill)
            path.addPolygon(polygon)
            for hole in self._holes:
                if hole.size() >= 3:
                    path.addPolygon(hole)
            self._hole_path = path

    def shape(self) -> QPainterPath:  # noqa: D102
        if self._hole_path is not None:
            return self._hole_path
        return super().shape()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        if self._hole_path is not None:
            painter.save()
            painter.setBrush(self.brush())
            painter.setPen(self.pen())
            painter.drawPath(self._hole_path)
            painter.restore()
            return
        super().paint(painter, option, widget)


class FloatingBlockPatchGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing one patch of a floating block on a FreeformLayer."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        item_id: str,
        patch_index: int,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.item_id = item_id
        self.patch_index = patch_index


class FPPPieceGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a numbered Foundation Paper Piecing piece."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        section_id: str,
        piece_number: int,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.section_id = section_id
        self.piece_number = piece_number


class SashingGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a SquareGrid sashing strip or cornerstone."""

    def __init__(
        self,
        polygon: QPolygonF,
        *,
        layer_id: str,
        part: str,
    ) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
        self.part = part  # "strip" | "cornerstone"


class BackgroundGraphicsItem(QGraphicsPolygonItem):
    """Graphics item representing a solid color or fabric BackgroundLayer."""

    def __init__(self, polygon: QPolygonF, *, layer_id: str) -> None:
        super().__init__(polygon)
        self.layer_id = layer_id
