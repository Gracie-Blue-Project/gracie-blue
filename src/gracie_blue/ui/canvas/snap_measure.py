from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPen,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
)

from gracie_blue.models import (
    FPPLayer,
    FreeformLayer,
    Point,
)
from gracie_blue.operations.units import format_length
from gracie_blue.ui.canvas.items import (
    SCENE_UNITS_PER_INCH,
    CanvasMeasurement,
)


class CanvasSnapMeasureMixin:
    """Alignment snap guides and interactive measurement overlay."""

    @property
    def snap_guides_enabled(self) -> bool:
        return self._snap_guides_enabled

    def set_snap_guides_enabled(self, enabled: bool) -> None:
        self._snap_guides_enabled = bool(enabled)
        if not self._snap_guides_enabled:
            self._clear_snap_guides()

    def active_snap_guides(self) -> list[tuple[str, float]]:
        """Return currently displayed alignment snap guides as ('v'|'h', pos_in)."""
        return list(self._active_snap_guides)

    def _clear_snap_guides(self) -> None:
        for item in self._snap_guide_items:
            if item.scene() is self._scene:
                self._scene.removeItem(item)
        self._snap_guide_items.clear()
        self._active_snap_guides.clear()

    def _apply_alignment_snap(
        self,
        new_x: float,
        new_y: float,
        *,
        exclude_item_id: str,
        tolerance_in: float = 0.6,
    ) -> tuple[float, float]:
        doc = self._document
        if doc is None or not self._snap_guides_enabled:
            self._clear_snap_guides()
            return (new_x, new_y)

        x_targets: list[float] = [0.0, doc.width_in / 2.0, doc.width_in]
        y_targets: list[float] = [0.0, doc.height_in / 2.0, doc.height_in]
        for layer in doc.layers:
            if not layer.visible:
                continue
            if isinstance(layer, FreeformLayer):
                for poly in layer.polygons:
                    if poly.id != exclude_item_id:
                        x_targets.append(poly.x_in)
                        y_targets.append(poly.y_in)
                for fb in layer.blocks:
                    if fb.id != exclude_item_id:
                        x_targets.append(fb.x_in)
                        y_targets.append(fb.y_in)
            elif isinstance(layer, FPPLayer):
                for sec in layer.sections:
                    x_targets.append(sec.x_in + sec.width_in / 2.0)
                    y_targets.append(sec.y_in + sec.height_in / 2.0)

        snapped_x = new_x
        snapped_y = new_y
        guides: list[tuple[str, float]] = []

        best_x = min(x_targets, key=lambda t: abs(new_x - t))
        if abs(new_x - best_x) <= tolerance_in:
            snapped_x = best_x
            guides.append(("v", best_x))

        best_y = min(y_targets, key=lambda t: abs(new_y - t))
        if abs(new_y - best_y) <= tolerance_in:
            snapped_y = best_y
            guides.append(("h", best_y))

        self._render_snap_guides(guides)
        return (snapped_x, snapped_y)

    def _render_snap_guides(self, guides: list[tuple[str, float]]) -> None:
        self._clear_snap_guides()
        doc = self._document
        if doc is None or not guides:
            return
        self._active_snap_guides = list(guides)
        pen = QPen(QColor("#EC4899"), 1.5, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        w = doc.width_in * SCENE_UNITS_PER_INCH
        h = doc.height_in * SCENE_UNITS_PER_INCH
        for axis, pos_in in guides:
            coord = pos_in * SCENE_UNITS_PER_INCH
            if axis == "v":
                line = QGraphicsLineItem(coord, -12.0, coord, h + 12.0)
            else:
                line = QGraphicsLineItem(-12.0, coord, w + 12.0, coord)
            line.setPen(pen)
            line.setZValue(995.0)
            self._scene.addItem(line)
            self._snap_guide_items.append(line)

    def current_measurement(self) -> CanvasMeasurement | None:
        """Return the active two-point measurement, or None if cleared."""
        if self._measure_start_in is None or self._measure_end_in is None:
            return None
        x0, y0 = self._measure_start_in
        x1, y1 = self._measure_end_in
        dx = x1 - x0
        dy = y1 - y0
        dist = math.hypot(dx, dy)
        angle = math.degrees(math.atan2(-dy, dx)) % 360.0
        return CanvasMeasurement(
            start_in=(x0, y0),
            end_in=(x1, y1),
            distance_in=dist,
            dx_in=abs(dx),
            dy_in=abs(dy),
            angle_deg=angle,
        )

    def measure_between(self, start_in: Point, end_in: Point) -> CanvasMeasurement:
        """Programmatically set a two-point measurement on the canvas."""
        self._measure_start_in = (float(start_in[0]), float(start_in[1]))
        self._measure_end_in = (float(end_in[0]), float(end_in[1]))
        self._rebuild_measurement_overlay()
        m = self.current_measurement()
        assert m is not None
        self.measurement_changed.emit(m)
        return m

    def clear_measurement(self) -> None:
        """Remove any active tape-measure overlay from the canvas."""
        self._is_measuring = False
        self._measure_start_in = None
        self._measure_end_in = None
        self._rebuild_measurement_overlay()
        self.measurement_changed.emit(None)

    def _clear_measurement_overlay_items(self) -> None:
        for item in self._measure_overlay_items:
            if item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._measure_overlay_items.clear()

    def _rebuild_measurement_overlay(self) -> None:
        self._clear_measurement_overlay_items()
        m = self.current_measurement()
        if m is None:
            return
        p0 = self.inches_to_scene(*m.start_in)
        p1 = self.inches_to_scene(*m.end_in)

        # Crisp high-contrast halo + amber tape line
        halo_pen = QPen(QColor(255, 255, 255, 210), 4.0)
        halo_pen.setCosmetic(True)
        halo_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        halo = QGraphicsLineItem(p0.x(), p0.y(), p1.x(), p1.y())
        halo.setPen(halo_pen)
        halo.setZValue(1005.0)
        self._scene.addItem(halo)
        self._measure_overlay_items.append(halo)

        line_pen = QPen(QColor("#D97706"), 2.0, Qt.PenStyle.DashLine)
        line_pen.setDashPattern([6.0, 4.0])
        line_pen.setCosmetic(True)
        line = QGraphicsLineItem(p0.x(), p0.y(), p1.x(), p1.y())
        line.setPen(line_pen)
        line.setZValue(1006.0)
        self._scene.addItem(line)
        self._measure_overlay_items.append(line)

        # Endpoint pins (screen-size invariant)
        pin_pen = QPen(QColor("#111827"), 1.3)
        pin_brush = QBrush(QColor("#FBBF24"))
        for pt in (p0, p1):
            pin = QGraphicsEllipseItem(-4.0, -4.0, 8.0, 8.0)
            pin.setPos(pt)
            pin.setPen(pin_pen)
            pin.setBrush(pin_brush)
            pin.setFlag(pin.GraphicsItemFlag.ItemIgnoresTransformations, True)
            pin.setZValue(1007.0)
            self._scene.addItem(pin)
            self._measure_overlay_items.append(pin)

        # Floating distance badge at midpoint (screen-size invariant)
        units = self._document.display_units if self._document is not None else "in"
        label_text = format_length(m.distance_in, units)
        mid = QPointF((p0.x() + p1.x()) * 0.5, (p0.y() + p1.y()) * 0.5)

        txt = QGraphicsSimpleTextItem(label_text)
        font = QFont("Sans Serif", 9)
        font.setBold(True)
        txt.setFont(font)
        txt.setBrush(QBrush(QColor("#FFFFFF")))
        br = txt.boundingRect()
        pad_x, pad_y = 6.0, 3.0
        pill = QGraphicsRectItem(
            -br.width() * 0.5 - pad_x,
            -br.height() - 10.0 - pad_y,
            br.width() + pad_x * 2.0,
            br.height() + pad_y * 2.0,
        )
        pill.setPos(mid)
        pill.setBrush(QBrush(QColor(17, 24, 39, 225)))
        pill.setPen(QPen(QColor("#FBBF24"), 1.2))
        pill.setFlag(pill.GraphicsItemFlag.ItemIgnoresTransformations, True)
        pill.setZValue(1008.0)
        self._scene.addItem(pill)
        self._measure_overlay_items.append(pill)

        txt.setParentItem(pill)
        txt.setPos(-br.width() * 0.5, -br.height() - 10.0)

    @staticmethod
    def _constrain_measure_point(
        start_in: Point,
        raw_end_in: Point,
        modifiers: Qt.KeyboardModifiers,
    ) -> Point:
        if not bool(modifiers & Qt.KeyboardModifier.ShiftModifier):
            return raw_end_in
        dx = raw_end_in[0] - start_in[0]
        dy = raw_end_in[1] - start_in[1]
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return raw_end_in
        ang = math.atan2(dy, dx)
        snapped = round(ang / (math.pi / 4.0)) * (math.pi / 4.0)
        return (start_in[0] + dist * math.cos(snapped), start_in[1] + dist * math.sin(snapped))
