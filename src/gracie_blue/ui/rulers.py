from __future__ import annotations

import math

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen, QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from gracie_blue.models.document import DisplayUnits
from gracie_blue.operations.units import display_to_inches, inches_to_display
from gracie_blue.ui.canvas import QuiltCanvasView
from gracie_blue.ui.theme import ThemeName, get_studio_palette

RULER_THICKNESS = 22


def _nice_major_step(min_units: float, units: DisplayUnits) -> float:
    """Pick a clean human-readable major ruler tick interval in display units."""
    if units == "in":
        candidates = (0.25, 0.5, 1.0, 2.0, 4.0, 6.0, 12.0, 24.0, 48.0, 96.0)
    else:
        candidates = (1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0)
    for step in candidates:
        if step >= min_units:
            return step
    return candidates[-1]


class CanvasRulerWidget(QWidget):
    """Synchronized horizontal or vertical edge ruler for QuiltCanvasView."""

    def __init__(
        self,
        orientation: Qt.Orientation,
        canvas: QuiltCanvasView,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._orientation = orientation
        self._canvas = canvas
        self._units: DisplayUnits = "in"
        self._cursor_pos_in: float | None = None
        self._theme: ThemeName = "light"

        if orientation == Qt.Orientation.Horizontal:
            self.setFixedHeight(RULER_THICKNESS)
        else:
            self.setFixedWidth(RULER_THICKNESS)

        self.setAutoFillBackground(False)

    @property
    def display_units(self) -> DisplayUnits:
        return self._units

    def set_display_units(self, units: DisplayUnits) -> None:
        if self._units != units:
            self._units = units
            self.update()

    def set_theme(self, theme: ThemeName) -> None:
        if self._theme != theme:
            self._theme = theme
            self.update()

    def set_cursor_position_in(self, pos_in: float | None) -> None:
        self._cursor_pos_in = pos_in
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        pal = get_studio_palette(self._theme)
        painter.fillRect(self.rect(), QColor(pal.ruler_bg))

        border_pen = QPen(QColor(pal.ruler_border), 1.0)
        painter.setPen(border_pen)
        w = self.width()
        h = self.height()
        if self._orientation == Qt.Orientation.Horizontal:
            painter.drawLine(0, h - 1, w, h - 1)
        else:
            painter.drawLine(w - 1, 0, w - 1, h)

        vp = self._canvas.viewport()
        if vp is None or vp.width() <= 0 or vp.height() <= 0:
            painter.end()
            return

        start_scene = self._canvas.mapToScene(QPoint(0, 0))
        end_scene = self._canvas.mapToScene(QPoint(vp.width(), vp.height()))
        start_x_in, start_y_in = self._canvas.scene_to_inches(start_scene)
        end_x_in, end_y_in = self._canvas.scene_to_inches(end_scene)

        if self._orientation == Qt.Orientation.Horizontal:
            span_px = max(1, w)
            min_in, max_in = start_x_in, end_x_in
        else:
            span_px = max(1, h)
            min_in, max_in = start_y_in, end_y_in

        span_in = max_in - min_in
        if span_in <= 1e-6:
            painter.end()
            return

        min_disp = inches_to_display(min_in, self._units)
        max_disp = inches_to_display(max_in, self._units)
        px_per_disp = span_px / max(1e-6, max_disp - min_disp)
        major_step = _nice_major_step(48.0 / max(1e-6, px_per_disp), self._units)
        subdivisions = 4 if self._units == "in" else 5
        minor_step = major_step / subdivisions

        font = QFont("Sans Serif", 7)
        painter.setFont(font)
        tick_pen = QPen(QColor(pal.ruler_tick), 1.0)
        minor_pen = QPen(QColor(pal.ruler_minor), 1.0)

        first_major = math.floor(min_disp / major_step) * major_step
        tick_val = first_major
        guard = 0
        while tick_val <= max_disp + major_step and guard < 2000:
            guard += 1
            tick_in = display_to_inches(tick_val, self._units)
            pos_px = (tick_in - min_in) / span_in * span_px

            # Draw minor ticks between major ticks
            painter.setPen(minor_pen)
            for s in range(1, subdivisions):
                sub_in = display_to_inches(tick_val + s * minor_step, self._units)
                sub_px = (sub_in - min_in) / span_in * span_px
                if 0 <= sub_px <= span_px:
                    if self._orientation == Qt.Orientation.Horizontal:
                        painter.drawLine(int(sub_px), h - 5, int(sub_px), h - 1)
                    else:
                        painter.drawLine(w - 5, int(sub_px), w - 1, int(sub_px))

            if -2 <= pos_px <= span_px + 2:
                painter.setPen(tick_pen)
                label = (
                    f"{int(round(tick_val))}"
                    if abs(tick_val - round(tick_val)) < 1e-4
                    else f"{tick_val:.2g}"
                )
                if self._orientation == Qt.Orientation.Horizontal:
                    painter.drawLine(int(pos_px), h - 10, int(pos_px), h - 1)
                    painter.drawText(int(pos_px) + 3, h - 11, label)
                else:
                    painter.drawLine(w - 10, int(pos_px), w - 1, int(pos_px))
                    painter.save()
                    painter.translate(10, int(pos_px) + 12)
                    painter.rotate(-90)
                    painter.drawText(0, 0, label)
                    painter.restore()

            tick_val += major_step

        # Highlight cursor tracking marker
        if self._cursor_pos_in is not None:
            c_px = (self._cursor_pos_in - min_in) / span_in * span_px
            if 0 <= c_px <= span_px:
                painter.setPen(QPen(QColor(pal.accent), 1.5))
                if self._orientation == Qt.Orientation.Horizontal:
                    painter.drawLine(int(c_px), 0, int(c_px), h - 1)
                else:
                    painter.drawLine(0, int(c_px), w - 1, int(c_px))

        painter.end()


class DesignWallOverlayBar(QFrame):
    """Floating bottom pill shown in Design Wall Mode for quick value & step-back checks."""

    grayscale_toggled = Signal(bool)
    realism_toggled = Signal(bool)
    grid_toggled = Signal(bool)
    fit_requested = Signal()
    step_back_requested = Signal()
    exit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DesignWallOverlayBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 10, 6)
        layout.setSpacing(6)

        self.title_label = QLabel("Design Wall")
        self.title_label.setProperty("role", "section")

        self.grayscale_btn = QPushButton("Grayscale")
        self.grayscale_btn.setCheckable(True)
        self.grayscale_btn.setProperty("compact", True)
        self.grayscale_btn.setToolTip("Toggle Grayscale / Value Check (Ctrl+Shift+G)")
        self.grayscale_btn.toggled.connect(self.grayscale_toggled.emit)

        self.realism_btn = QPushButton("Realism")
        self.realism_btn.setCheckable(True)
        self.realism_btn.setProperty("compact", True)
        self.realism_btn.setToolTip(
            "Toggle Fabric Cotton Weave & Pressed-Seam Realism (Ctrl+Shift+T)"
        )
        self.realism_btn.toggled.connect(self.realism_toggled.emit)

        self.grid_btn = QPushButton("Grid")
        self.grid_btn.setCheckable(True)
        self.grid_btn.setProperty("compact", True)
        self.grid_btn.setToolTip("Show or hide grid guide lines")
        self.grid_btn.toggled.connect(self.grid_toggled.emit)

        self.fit_btn = QPushButton("Fit")
        self.fit_btn.setProperty("compact", True)
        self.fit_btn.setToolTip("Fit entire quilt in view (Ctrl+0)")
        self.fit_btn.clicked.connect(self.fit_requested.emit)

        self.step_back_btn = QPushButton("Step Back")
        self.step_back_btn.setProperty("compact", True)
        self.step_back_btn.setToolTip(
            "Step back from the quilt (~65% of fit zoom) to judge overall balance and value"
        )
        self.step_back_btn.clicked.connect(self.step_back_requested.emit)

        self.exit_btn = QPushButton("Exit (Tab)")
        self.exit_btn.setProperty("compact", True)
        self.exit_btn.setProperty("primary", True)
        self.exit_btn.setToolTip("Exit Design Wall Mode and restore panels (Tab)")
        self.exit_btn.clicked.connect(self.exit_requested.emit)

        layout.addWidget(self.title_label)
        layout.addWidget(self.grayscale_btn)
        layout.addWidget(self.realism_btn)
        layout.addWidget(self.grid_btn)
        layout.addWidget(self.fit_btn)
        layout.addWidget(self.step_back_btn)
        layout.addWidget(self.exit_btn)
        self.set_theme("light")

    def set_theme(self, theme: ThemeName) -> None:
        pal = get_studio_palette(theme)
        self.setStyleSheet(
            f"#DesignWallOverlayBar {{ "
            f"background-color: {pal.surface_bg}; "
            f"border: 1px solid {pal.border_strong}; "
            f"border-radius: 14px; "
            f"}}"
        )

    def sync_state(
        self, *, grayscale: bool, grid_visible: bool, realism: bool = False
    ) -> None:
        self.grayscale_btn.blockSignals(True)
        self.realism_btn.blockSignals(True)
        self.grid_btn.blockSignals(True)
        try:
            self.grayscale_btn.setChecked(bool(grayscale))
            self.realism_btn.setChecked(bool(realism))
            self.grid_btn.setChecked(bool(grid_visible))
        finally:
            self.grayscale_btn.blockSignals(False)
            self.realism_btn.blockSignals(False)
            self.grid_btn.blockSignals(False)


class CanvasRulerContainer(QWidget):
    """Wraps QuiltCanvasView with synchronized top/left edge rulers and unit button."""

    unit_cycle_requested = Signal()

    def __init__(self, canvas: QuiltCanvasView, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.canvas = canvas
        self._rulers_visible = True

        self.unit_button = QPushButton("in", self)
        self.unit_button.setFixedSize(RULER_THICKNESS, RULER_THICKNESS)
        self.unit_button.setToolTip("Click to cycle display units (in / mm / cm)")
        self.unit_button.setStyleSheet(
            "QPushButton { background: #E2E8F0; border: none; border-right: 1px solid #CBD5E1; "
            "border-bottom: 1px solid #CBD5E1; font-size: 9px; font-weight: 600; color: #334155; "
            "padding: 0px; } QPushButton:hover { background: #CBD5E1; }"
        )
        self.unit_button.clicked.connect(self.unit_cycle_requested.emit)

        self.h_ruler = CanvasRulerWidget(Qt.Orientation.Horizontal, canvas, self)
        self.v_ruler = CanvasRulerWidget(Qt.Orientation.Vertical, canvas, self)

        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        grid.addWidget(self.unit_button, 0, 0)
        grid.addWidget(self.h_ruler, 0, 1)
        grid.addWidget(self.v_ruler, 1, 0)
        grid.addWidget(canvas, 1, 1)

        self.design_wall_bar = DesignWallOverlayBar(self)
        self.design_wall_bar.hide()

        canvas.viewport_changed.connect(self.refresh_rulers)
        canvas.cursor_moved_in.connect(self._on_cursor_moved)

    def _reposition_design_wall_bar(self) -> None:
        self.design_wall_bar.adjustSize()
        bw = self.design_wall_bar.width()
        bh = self.design_wall_bar.height()
        x = max(8, (self.width() - bw) // 2)
        y = max(8, self.height() - bh - 16)
        self.design_wall_bar.move(x, y)

    def set_design_wall_overlay_visible(self, visible: bool) -> None:
        self.design_wall_bar.setVisible(visible)
        if visible:
            self._reposition_design_wall_bar()
            self.design_wall_bar.raise_()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.design_wall_bar.isVisible():
            self._reposition_design_wall_bar()

    @property
    def rulers_visible(self) -> bool:
        return self._rulers_visible

    def set_rulers_visible(self, visible: bool) -> None:
        self._rulers_visible = visible
        self.unit_button.setVisible(visible)
        self.h_ruler.setVisible(visible)
        self.v_ruler.setVisible(visible)
        if visible:
            self.refresh_rulers()

    def set_theme(self, theme: ThemeName) -> None:
        pal = get_studio_palette(theme)
        self.h_ruler.set_theme(theme)
        self.v_ruler.set_theme(theme)
        self.design_wall_bar.set_theme(theme)
        self.unit_button.setStyleSheet(
            f"QPushButton {{ background: {pal.ruler_corner_bg}; border: none; "
            f"border-right: 1px solid {pal.ruler_border}; "
            f"border-bottom: 1px solid {pal.ruler_border}; "
            f"font-size: 9px; font-weight: 600; color: {pal.ruler_tick}; padding: 0px; }} "
            f"QPushButton:hover {{ background: {pal.ruler_corner_hover}; }}"
        )

    def set_display_units(self, units: DisplayUnits) -> None:
        self.unit_button.setText(units)
        self.h_ruler.set_display_units(units)
        self.v_ruler.set_display_units(units)

    def refresh_rulers(self) -> None:
        if self._rulers_visible:
            self.h_ruler.update()
            self.v_ruler.update()

    def _on_cursor_moved(self, x_in: float, y_in: float, _cell_key: str) -> None:
        if self._rulers_visible:
            self.h_ruler.set_cursor_position_in(x_in)
            self.v_ruler.set_cursor_position_in(y_in)
