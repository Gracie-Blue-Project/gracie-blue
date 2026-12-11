from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QWidget,
)

from gracie_blue.geometry import (
    BlockDesignerState,
)
from gracie_blue.models import (
    BLOCK_GEOMETRY_ASPECT_RATIOS,
    Fabric,
    Point,
)
from gracie_blue.ui.icons import (
    slot_preview_color,
)
from gracie_blue.ui.textures import build_fabric_brush
from gracie_blue.ui.theme import get_studio_palette


class BlockRepeatPreview(QWidget):
    """Live 2x2 or 3x3 tiled preview showing secondary patterns formed by the block."""

    def __init__(
        self,
        state: BlockDesignerState,
        *,
        slot_fabrics: dict[int, Fabric] | None = None,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._state = state
        self._slot_fabrics: dict[int, Fabric] = slot_fabrics if slot_fabrics is not None else {}
        self._repeat_count: int = 2
        self._alternating_rotate: bool = False
        self._brick_offset: bool = False
        self._dark_mode: bool = dark_mode
        self.setFixedSize(216, 216)

    def set_slot_fabrics(self, slot_fabrics: dict[int, Fabric]) -> None:
        self._slot_fabrics = slot_fabrics
        self.update()

    @property
    def repeat_count(self) -> int:
        return self._repeat_count

    @property
    def alternating_rotate(self) -> bool:
        return self._alternating_rotate

    @property
    def brick_offset(self) -> bool:
        return self._brick_offset

    def set_dark_mode(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        self.update()

    def set_repeat_count(self, count: int) -> None:
        self._repeat_count = 3 if count >= 3 else 2
        self.update()

    def set_alternating_rotate(self, enabled: bool) -> None:
        self._alternating_rotate = bool(enabled)
        self.update()

    def set_brick_offset(self, enabled: bool) -> None:
        self._brick_offset = bool(enabled)
        self.update()

    @staticmethod
    def _rotate_norm(pt: Point, turns_90: int) -> Point:
        x, y = pt
        k = turns_90 % 4
        if k == 1:
            return (1.0 - y, x)
        if k == 2:
            return (1.0 - x, 1.0 - y)
        if k == 3:
            return (y, 1.0 - x)
        return (x, y)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p = get_studio_palette("dark" if self._dark_mode else "light")
        painter.fillRect(self.rect(), QColor(p.canvas_surround))

        margin = 6.0
        n = self._repeat_count
        avail_w = float(self.width()) - 2.0 * margin
        avail_h = float(self.height()) - 2.0 * margin
        fam = self._state.geometry_family

        seam_pen = QPen(QColor("#24272B"), 0.7)
        painter.setPen(seam_pen)

        def _brush_for(slot: int, ox: float, oy: float, scale_ref: float) -> QBrush:
            slot_fab = self._slot_fabrics.get(slot)
            if slot_fab is not None:
                return build_fabric_brush(
                    slot_fab,
                    units_per_inch=max(4.0, scale_ref / 12.0),
                    offset_x=ox,
                    offset_y=oy,
                )
            return QBrush(slot_preview_color(slot))

        if fam in BLOCK_GEOMETRY_ASPECT_RATIOS:
            ratio = BLOCK_GEOMETRY_ASPECT_RATIOS[fam]
            outer_rect = QRectF(margin, margin, avail_w, avail_h)
            painter.save()
            painter.setClipRect(outer_rect)
            if fam == "hex":
                # Pointy-top honeycomb tessellation: dx = tile_w, dy = 0.75 * tile_h
                tile_w = avail_w / (n + 0.5)
                tile_h = tile_w / ratio
                if tile_h * (0.25 + 0.75 * n) > avail_h:
                    tile_h = avail_h / (0.25 + 0.75 * n)
                    tile_w = tile_h * ratio
                total_w = tile_w * (n + 0.5)
                total_h = tile_h * (0.25 + 0.75 * n)
                sx = (float(self.width()) - total_w) / 2.0
                sy = (float(self.height()) - total_h) / 2.0
                for r in range(n):
                    shift = tile_w * 0.5 if (r % 2 == 1) else 0.0
                    for c in range(n):
                        ox = sx + c * tile_w + shift
                        oy = sy + r * (tile_h * 0.75)
                        for patch in self._state.patches:
                            poly = QPolygonF(
                                [QPointF(ox + x * tile_w, oy + y * tile_h) for x, y in patch.points]
                            )
                            painter.setBrush(_brush_for(patch.color_slot, ox, oy, tile_h))
                            painter.drawPolygon(poly)
            elif fam == "triangle":
                # Alternating upright & inverted 60° equilateral triangle rows
                cols_tri = n * 2 + 1
                tile_w = avail_w / (n + 0.5)
                tile_h = tile_w / ratio
                if tile_h * n > avail_h:
                    tile_h = avail_h / n
                    tile_w = tile_h * ratio
                total_w = tile_w * (n + 0.5)
                total_h = tile_h * n
                sx = (float(self.width()) - total_w) / 2.0
                sy = (float(self.height()) - total_h) / 2.0
                for r in range(n):
                    for c in range(cols_tri):
                        ox = sx + c * (tile_w * 0.5)
                        oy = sy + r * tile_h
                        inverted = (r + c) % 2 == 1
                        for patch in self._state.patches:
                            pts = (
                                [(1.0 - x, 1.0 - y) for x, y in patch.points]
                                if inverted
                                else patch.points
                            )
                            poly = QPolygonF(
                                [QPointF(ox + x * tile_w, oy + y * tile_h) for x, y in pts]
                            )
                            painter.setBrush(_brush_for(patch.color_slot, ox, oy, tile_w))
                            painter.drawPolygon(poly)
            else:
                # 60° Diamond tessellation: dx = tile_w, dy = 0.5 * tile_h
                rows_dia = n * 2 - 1
                tile_w = avail_w / (n + 0.5)
                tile_h = tile_w / ratio
                if tile_h * (0.5 + 0.5 * rows_dia) > avail_h:
                    tile_h = avail_h / (0.5 + 0.5 * rows_dia)
                    tile_w = tile_h * ratio
                total_w = tile_w * (n + 0.5)
                total_h = tile_h * (0.5 + 0.5 * rows_dia)
                sx = (float(self.width()) - total_w) / 2.0
                sy = (float(self.height()) - total_h) / 2.0
                for r in range(rows_dia):
                    shift = tile_w * 0.5 if (r % 2 == 1) else 0.0
                    for c in range(n):
                        ox = sx + c * tile_w + shift
                        oy = sy + r * (tile_h * 0.5)
                        for patch in self._state.patches:
                            poly = QPolygonF(
                                [QPointF(ox + x * tile_w, oy + y * tile_h) for x, y in patch.points]
                            )
                            painter.setBrush(_brush_for(patch.color_slot, ox, oy, tile_h))
                            painter.drawPolygon(poly)
            painter.restore()
            outer_pen = QPen(QColor(p.border_strong), 1.2)
            painter.setPen(outer_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(outer_rect)
            painter.end()
            return

        cols = max(1, self._state.grid_cols)
        rows = max(1, self._state.grid_rows)
        ratio = float(cols) / float(rows)

        if ratio >= 1.0:
            total_w = avail_w
            total_h = avail_w / ratio
            if total_h > avail_h:
                total_h = avail_h
                total_w = avail_h * ratio
        else:
            total_h = avail_h
            total_w = avail_h * ratio
            if total_w > avail_w:
                total_w = avail_w
                total_h = avail_w / ratio

        tile_w = total_w / float(n)
        tile_h = total_h / float(n)
        start_x = (float(self.width()) - total_w) / 2.0
        start_y = (float(self.height()) - total_h) / 2.0
        outer_rect = QRectF(start_x, start_y, total_w, total_h)

        painter.save()
        painter.setClipRect(outer_rect)
        is_rect = cols != rows
        for tile_row in range(n):
            shift_x = (tile_w * 0.5) if (self._brick_offset and tile_row % 2 == 1) else 0.0
            col_start = -1 if shift_x > 0.0 else 0
            for tile_col in range(col_start, n):
                ox = start_x + tile_col * tile_w + shift_x
                oy = start_y + tile_row * tile_h
                if self._alternating_rotate:
                    if is_rect:
                        turns = ((tile_row + tile_col) % 2) * 2
                    else:
                        turns = (tile_row + tile_col) % 4
                else:
                    turns = 0
                for patch in self._state.patches:
                    pts = [
                        self._rotate_norm(pt, turns) if turns else pt for pt in patch.points
                    ]
                    poly = QPolygonF(
                        [QPointF(ox + x * tile_w, oy + y * tile_h) for x, y in pts]
                    )
                    painter.setBrush(
                        _brush_for(patch.color_slot, ox, oy, max(tile_w, tile_h))
                    )
                    painter.drawPolygon(poly)
        painter.restore()

        outer_pen = QPen(QColor(p.border_strong), 1.2)
        painter.setPen(outer_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(outer_rect)
        painter.end()
