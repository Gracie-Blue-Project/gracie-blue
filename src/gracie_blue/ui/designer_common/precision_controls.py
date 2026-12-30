"""Shared compact precision drafting UI controls & scene painters for Block & FPP Designers."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import replace

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QBrush, QColor, QPen, QPolygonF
from PySide6.QtWidgets import (
    QComboBox,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsPolygonItem,
    QGraphicsScene,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QToolButton,
    QWidget,
)

from gracie_blue.geometry.drafting_grid import (
    DRAFTING_GRID_MODE_LABELS,
    ConstructionItem,
    DraftingGridMode,
    DraftingGridSpec,
    RulerGuide,
    SnapResult,
    SnapSettings,
    build_drafting_grid_geometry,
)
from gracie_blue.models import Point
from gracie_blue.ui.designer_common.chrome import configure_compact_combo


class SnapOptionsPopoverButton(QToolButton):
    """Compact 'Snap ▾' popover button exposing granular SnapSettings toggles & angle lock."""

    settings_changed = Signal(object)  # emits SnapSettings

    def __init__(
        self,
        initial: SnapSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings: SnapSettings = initial or SnapSettings()
        self.setText("Snap")
        self.setCheckable(True)
        self.setChecked(self._settings.enabled)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.setToolTip(
            "Toggle snapping (click) or open granular snap targets (dropdown). "
            "Hold Alt while dragging to suspend snapping temporarily."
        )
        self.clicked.connect(self._on_main_toggled)

        menu = QMenu(self)
        self._actions: dict[str, QAction] = {}
        for key, label in (
            ("enabled", "Enable Snapping"),
            ("snap_grid", "Grid Intersections"),
            ("snap_vertices", "Vertices"),
            ("snap_midpoints", "Edge Midpoints"),
            ("snap_intersections", "Seam Intersections"),
            ("snap_edge_thirds", "1/3 & 1/4 Edge Divisions"),
            ("snap_on_edge", "On-Edge (T-Junction)"),
            ("snap_guides", "Guides & Construction"),
            ("smart_guides", "Smart Alignment Guides"),
        ):
            if key == "snap_grid":
                menu.addSeparator()
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(bool(getattr(self._settings, key)))
            act.toggled.connect(lambda checked, k=key: self._set_flag(k, checked))
            self._actions[key] = act

        menu.addSeparator()
        ang_menu = menu.addMenu("Angle Lock")
        self._angle_group = QActionGroup(self)
        self._angle_group.setExclusive(True)
        self._angle_actions: dict[float, QAction] = {}
        for lbl, deg in (
            ("Shift = 15° (Off)", 0.0),
            ("15°", 15.0),
            ("22.5°", 22.5),
            ("30°", 30.0),
            ("45°", 45.0),
        ):
            a = ang_menu.addAction(lbl)
            a.setCheckable(True)
            a.setChecked(abs(self._settings.angle_lock_deg - deg) < 1e-4)
            a.triggered.connect(lambda _chk=False, d=deg: self._set_angle_lock(d))
            self._angle_group.addAction(a)
            self._angle_actions[deg] = a

        menu.addSeparator()
        note = menu.addAction("Hold Alt to suspend snap")
        note.setEnabled(False)
        self.setMenu(menu)

    @property
    def settings(self) -> SnapSettings:
        return self._settings

    def set_settings(self, settings: SnapSettings) -> None:
        self._settings = settings
        self.blockSignals(True)
        self.setChecked(settings.enabled)
        self.blockSignals(False)
        for key, act in self._actions.items():
            act.blockSignals(True)
            act.setChecked(bool(getattr(settings, key)))
            act.blockSignals(False)
        for deg, act in self._angle_actions.items():
            act.blockSignals(True)
            act.setChecked(abs(settings.angle_lock_deg - deg) < 1e-4)
            act.blockSignals(False)

    def _on_main_toggled(self, checked: bool) -> None:
        self._settings = replace(self._settings, enabled=bool(checked))
        self._actions["enabled"].blockSignals(True)
        self._actions["enabled"].setChecked(bool(checked))
        self._actions["enabled"].blockSignals(False)
        self.settings_changed.emit(self._settings)

    def _set_flag(self, key: str, checked: bool) -> None:
        self._settings = replace(self._settings, **{key: bool(checked)})
        if key == "enabled":
            self.blockSignals(True)
            self.setChecked(bool(checked))
            self.blockSignals(False)
        self.settings_changed.emit(self._settings)

    def _set_angle_lock(self, deg: float) -> None:
        self._settings = replace(self._settings, angle_lock_deg=float(deg))
        self.settings_changed.emit(self._settings)


class DraftingGridPicker(QWidget):
    """Compact grid-mode + contextual resolution selector shared by both designers."""

    grid_spec_changed = Signal(object)  # emits DraftingGridSpec

    def __init__(
        self,
        initial: DraftingGridSpec | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._spec: DraftingGridSpec = initial or DraftingGridSpec()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)

        self.mode_combo = QComboBox()
        configure_compact_combo(self.mode_combo, min_chars=6)
        self.mode_combo.setToolTip(
            "Switch drafting grid mode (Rect, Physical Inch, 45° Octagonal, Polar, or 60° Iso)"
        )
        for mode_key in ("rectangular", "inch", "octagonal", "polar", "isometric"):
            self.mode_combo.addItem(DRAFTING_GRID_MODE_LABELS[mode_key], mode_key)  # type: ignore[index]
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)

        self.param_combo = QComboBox()
        configure_compact_combo(self.param_combo, min_chars=5)
        self.param_combo.setToolTip("Adjust spacing / rays / divisions for the active grid mode")
        self.param_combo.currentIndexChanged.connect(self._on_param_changed)

        lay.addWidget(self.mode_combo)
        lay.addWidget(self.param_combo)
        self._populate_param_combo()

    @property
    def spec(self) -> DraftingGridSpec:
        return self._spec

    def set_spec(self, spec: DraftingGridSpec) -> None:
        self._spec = spec
        self.mode_combo.blockSignals(True)
        idx = self.mode_combo.findData(spec.mode)
        if idx >= 0:
            self.mode_combo.setCurrentIndex(idx)
        self.mode_combo.blockSignals(False)
        self._populate_param_combo()

    def _populate_param_combo(self) -> None:
        self.param_combo.blockSignals(True)
        self.param_combo.clear()
        mode = self._spec.mode
        if mode == "rectangular":
            self.param_combo.setVisible(False)
        elif mode == "inch":
            self.param_combo.setVisible(True)
            for lbl, val in (('1/8"', 0.125), ('1/4"', 0.25), ('1/2"', 0.5), ('1"', 1.0)):
                self.param_combo.addItem(lbl, val)
            idx = self.param_combo.findData(self._spec.inch_step)
            self.param_combo.setCurrentIndex(idx if idx >= 0 else 2)
        elif mode == "octagonal":
            self.param_combo.setVisible(True)
            for lbl, val in (("Oct 2×", 2), ("Oct 4×", 4)):
                self.param_combo.addItem(lbl, val)
            idx = self.param_combo.findData(self._spec.octagonal_divisions)
            self.param_combo.setCurrentIndex(idx if idx >= 0 else 0)
        elif mode == "polar":
            self.param_combo.setVisible(True)
            for lbl, val in (("8 Rays", 8), ("12 Rays", 12), ("16 Rays", 16), ("24 Rays", 24)):
                self.param_combo.addItem(lbl, val)
            idx = self.param_combo.findData(self._spec.polar_rays)
            self.param_combo.setCurrentIndex(idx if idx >= 0 else 2)
        else:  # isometric
            self.param_combo.setVisible(True)
            for lbl, val in (("Iso 4", 4), ("Iso 6", 6), ("Iso 8", 8)):
                self.param_combo.addItem(lbl, val)
            idx = self.param_combo.findData(self._spec.iso_divisions)
            self.param_combo.setCurrentIndex(idx if idx >= 0 else 1)
        self.param_combo.blockSignals(False)

    def _on_mode_changed(self) -> None:
        mode: DraftingGridMode = self.mode_combo.currentData() or "rectangular"
        self._spec = replace(self._spec, mode=mode)
        self._populate_param_combo()
        self.grid_spec_changed.emit(self._spec)

    def _on_param_changed(self) -> None:
        val = self.param_combo.currentData()
        if val is None:
            return
        mode = self._spec.mode
        if mode == "inch":
            self._spec = replace(self._spec, inch_step=float(val))
        elif mode == "octagonal":
            self._spec = replace(self._spec, octagonal_divisions=int(val))
        elif mode == "polar":
            self._spec = replace(self._spec, polar_rays=int(val))
        elif mode == "isometric":
            self._spec = replace(self._spec, iso_divisions=int(val))
        self.grid_spec_changed.emit(self._spec)


class NumericInputState:
    """Lightweight type-while-dragging numeric buffer for exact Length (in) / Angle (°)."""

    def __init__(self) -> None:
        self.active: bool = False
        self.field: str = "length"  # "length" | "angle"
        self.buffer: str = ""
        self.length_in: float | None = None
        self.angle_deg: float | None = None

    def reset(self) -> None:
        self.active = False
        self.field = "length"
        self.buffer = ""
        self.length_in = None
        self.angle_deg = None

    def handle_key(self, key: int, text: str) -> str:
        """Process a key event. Returns 'none' | 'updated' | 'commit' | 'cancel'."""
        if key == Qt.Key.Key_Escape and self.active:
            self.reset()
            return "cancel"
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            self.active or self.length_in is not None or self.angle_deg is not None
        ):
            self._commit_buffer()
            return "commit"
        if key == Qt.Key.Key_Tab and self.active:
            self._commit_buffer()
            self.field = "angle" if self.field == "length" else "length"
            self.buffer = ""
            return "updated"
        if key == Qt.Key.Key_Backspace and self.active:
            if self.buffer:
                self.buffer = self.buffer[:-1]
                return "updated"
            self.reset()
            return "updated"
        if text and text in "0123456789.-":
            if not self.active:
                self.active = True
                self.buffer = ""
            if text == "." and "." in self.buffer:
                return "none"
            if text == "-" and self.buffer:
                return "none"
            self.buffer += text
            return "updated"
        return "none"

    def _commit_buffer(self) -> None:
        if not self.buffer:
            return
        try:
            val = float(self.buffer)
        except ValueError:
            return
        if self.field == "length" and val > 0:
            self.length_in = val
        elif self.field == "angle":
            self.angle_deg = val

    def preview_values(self) -> tuple[float | None, float | None]:
        l_val = self.length_in
        a_val = self.angle_deg
        if self.active and self.buffer:
            try:
                cur = float(self.buffer)
                if self.field == "length" and cur > 0:
                    l_val = cur
                elif self.field == "angle":
                    a_val = cur
            except ValueError:
                pass
        return (l_val, a_val)

    def format_hud(self) -> str:
        if not self.active and self.length_in is None and self.angle_deg is None:
            return ""
        unit = '"' if self.field == "length" else "°"
        prefix = "L:" if self.field == "length" else "∠:"
        return f"  [{prefix} {self.buffer or '_'}{unit} — Enter to apply, Tab switch]"


class PrecisionHudLabel(QLabel):
    """Compact mono-spaced cursor & snap readout pill."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("precisionHudLabel")
        self.setStyleSheet(
            "font-family: monospace; font-size: 11px; padding: 1px 6px; border: none;"
        )
        self.setText('X: —  Y: —')

    def update_readout(
        self,
        pt_norm: Point | None,
        *,
        width_in: float,
        height_in: float,
        snap_kind: str = "none",
        anchor_norm: Point | None = None,
        numeric_hint: str = "",
    ) -> None:
        if pt_norm is None:
            self.setText("X: —  Y: —")
            return
        x_in = pt_norm[0] * width_in
        y_in = pt_norm[1] * height_in
        parts = [f'X: {x_in:.2f}"', f'Y: {y_in:.2f}"']
        if anchor_norm is not None:
            dx = (pt_norm[0] - anchor_norm[0]) * width_in
            dy = (pt_norm[1] - anchor_norm[1]) * height_in
            length = math.hypot(dx, dy)
            ang = math.degrees(math.atan2(dy, dx)) % 180.0
            parts.append(f'L: {length:.2f}"')
            parts.append(f"∠{ang:.1f}°")
        glyph_map = {
            "vertex": "● Vtx",
            "intersection": "✕ X",
            "midpoint": "◆ Mid",
            "third": "◆ 1/3",
            "guide": "┊ Guide",
            "edge": "⊥ Edge",
            "grid": "⊞ Grid",
            "angle": "∠ Lock",
            "border": "□ Edge",
        }
        badge = glyph_map.get(snap_kind, "")
        if badge:
            parts.append(f"[{badge}]")
        self.setText("  ".join(parts) + numeric_hint)


def paint_drafting_grid_items(
    scene: QGraphicsScene,
    spec: DraftingGridSpec,
    *,
    width_in: float,
    height_in: float,
    norm_to_scene: Callable[[Point], QPointF],
    canvas_w: float,
    canvas_h: float,
    geometry_family: str = "square",
    z_value: float = 2.0,
    dark_mode: bool = False,
) -> list[QGraphicsItem]:
    """Add grid guide lines & concentric ellipses for any DraftingGridSpec to a QGraphicsScene."""
    if spec.mode == "rectangular":
        return []
    lines, ellipses = build_drafting_grid_geometry(
        spec,
        width_in=width_in,
        height_in=height_in,
        geometry_family=geometry_family,
    )
    color_map = {
        "inch": QColor(37, 99, 235, 95) if not dark_mode else QColor(96, 165, 250, 95),
        "octagonal": QColor(124, 58, 237, 105) if not dark_mode else QColor(167, 139, 250, 105),
        "polar": QColor(8, 145, 178, 105) if not dark_mode else QColor(34, 211, 238, 95),
        "isometric": QColor(5, 150, 105, 95) if not dark_mode else QColor(52, 211, 153, 95),
    }
    pen = QPen(color_map.get(spec.mode, QColor(100, 116, 139, 90)), 1.0, Qt.PenStyle.DashLine)
    items: list[QGraphicsItem] = []
    for a, b in lines:
        item = QGraphicsLineItem(QLineF(norm_to_scene(a), norm_to_scene(b)))
        item.setPen(pen)
        item.setZValue(z_value)
        scene.addItem(item)
        items.append(item)
    for center, rx, ry in ellipses:
        cp = norm_to_scene(center)
        rx_px = rx * canvas_w
        ry_px = ry * canvas_h
        el = QGraphicsEllipseItem(QRectF(cp.x() - rx_px, cp.y() - ry_px, rx_px * 2.0, ry_px * 2.0))
        el.setPen(pen)
        el.setBrush(Qt.BrushStyle.NoBrush)
        el.setZValue(z_value)
        scene.addItem(el)
        items.append(el)
    return items


def paint_guides_and_constructions(
    scene: QGraphicsScene,
    guides: Sequence[RulerGuide],
    constructions: Sequence[ConstructionItem],
    *,
    norm_to_scene: Callable[[Point], QPointF],
    canvas_w: float,
    canvas_h: float,
    width_in: float,
    height_in: float,
    z_value: float = 55.0,
) -> list[QGraphicsItem]:
    """Render persistent ruler guides and non-cutting construction lines/circles."""
    items: list[QGraphicsItem] = []
    guide_pen = QPen(QColor(13, 148, 136, 200), 1.3, Qt.PenStyle.DashLine)
    for g in guides:
        if g.orientation == "h":
            y_px = g.pos_norm * canvas_h
            ln = QGraphicsLineItem(-18.0, y_px, canvas_w + 18.0, y_px)
        else:
            x_px = g.pos_norm * canvas_w
            ln = QGraphicsLineItem(x_px, -18.0, x_px, canvas_h + 18.0)
        ln.setPen(guide_pen)
        ln.setZValue(z_value)
        scene.addItem(ln)
        items.append(ln)

    cons_pen = QPen(QColor(6, 182, 212, 210), 1.5, Qt.PenStyle.DashDotLine)
    for c in constructions:
        if c.kind == "line":
            ln = QGraphicsLineItem(QLineF(norm_to_scene(c.p1), norm_to_scene(c.p2)))
            ln.setPen(cons_pen)
            ln.setZValue(z_value)
            scene.addItem(ln)
            items.append(ln)
        else:
            r_in = math.hypot((c.p2[0] - c.p1[0]) * width_in, (c.p2[1] - c.p1[1]) * height_in)
            rx_px = (r_in / max(0.1, width_in)) * canvas_w
            ry_px = (r_in / max(0.1, height_in)) * canvas_h
            cp = norm_to_scene(c.p1)
            el = QGraphicsEllipseItem(
                QRectF(cp.x() - rx_px, cp.y() - ry_px, rx_px * 2.0, ry_px * 2.0)
            )
            el.setPen(cons_pen)
            el.setBrush(Qt.BrushStyle.NoBrush)
            el.setZValue(z_value)
            scene.addItem(el)
            items.append(el)
    return items


def paint_snap_glyph_and_guides(
    scene: QGraphicsScene,
    snap: SnapResult,
    *,
    norm_to_scene: Callable[[Point], QPointF],
    z_value: float = 92.0,
) -> list[QGraphicsItem]:
    """Draw smart alignment guide lines and a distinct glyph for the active snap target."""
    items: list[QGraphicsItem] = []
    align_pen = QPen(QColor(14, 165, 233, 180), 1.1, Qt.PenStyle.DotLine)
    for a, b, _style in snap.alignment_lines:
        ln = QGraphicsLineItem(QLineF(norm_to_scene(a), norm_to_scene(b)))
        ln.setPen(align_pen)
        ln.setZValue(z_value - 1.0)
        scene.addItem(ln)
        items.append(ln)

    if snap.kind == "none":
        return items
    pt = norm_to_scene(snap.point)
    r = 5.5
    color_map = {
        "vertex": QColor("#2563EB"),
        "intersection": QColor("#DB2777"),
        "midpoint": QColor("#059669"),
        "third": QColor("#0D9488"),
        "guide": QColor("#0891B2"),
        "edge": QColor("#D97706"),
        "grid": QColor("#4F46E5"),
        "angle": QColor("#7C3AED"),
        "border": QColor("#475569"),
    }
    col = color_map.get(snap.kind, QColor("#2563EB"))
    pen = QPen(col, 2.0)

    if snap.kind == "intersection":
        for d1, d2 in (((-r, -r), (r, r)), ((-r, r), (r, -r))):
            ln = QGraphicsLineItem(
                pt.x() + d1[0], pt.y() + d1[1], pt.x() + d2[0], pt.y() + d2[1]
            )
            ln.setPen(pen)
            ln.setZValue(z_value)
            scene.addItem(ln)
            items.append(ln)
    elif snap.kind in ("midpoint", "third"):
        diamond = QPolygonF(
            [
                QPointF(pt.x(), pt.y() - r),
                QPointF(pt.x() + r, pt.y()),
                QPointF(pt.x(), pt.y() + r),
                QPointF(pt.x() - r, pt.y()),
            ]
        )
        poly_item = QGraphicsPolygonItem(diamond)
        poly_item.setPen(pen)
        poly_item.setBrush(QBrush(QColor(col.red(), col.green(), col.blue(), 80)))
        poly_item.setZValue(z_value)
        scene.addItem(poly_item)
        items.append(poly_item)
    else:
        dot = QGraphicsEllipseItem(QRectF(pt.x() - r, pt.y() - r, r * 2.0, r * 2.0))
        dot.setPen(pen)
        dot.setBrush(QBrush(QColor(col.red(), col.green(), col.blue(), 75)))
        dot.setZValue(z_value)
        scene.addItem(dot)
        items.append(dot)
    return items


def prompt_add_ruler_guide(
    parent: QWidget,
    *,
    width_in: float,
    height_in: float,
    orientation: str = "h",
) -> RulerGuide | None:
    """Prompt the user for an exact physical-inch position to create a RulerGuide."""
    import uuid

    is_h = orientation == "h"
    max_in = height_in if is_h else width_in
    axis_lbl = "Y (inches from top)" if is_h else "X (inches from left)"
    val, ok = QInputDialog.getDouble(
        parent,
        "Add Ruler Guide",
        f"{axis_lbl} [0.1 – {max_in - 0.1:.2f}]:",
        max_in * 0.5,
        0.05,
        max(0.1, max_in - 0.05),
        3,
    )
    if not ok:
        return None
    return RulerGuide(
        id=uuid.uuid4().hex[:8],
        orientation="h" if is_h else "v",
        pos_norm=max(0.0, min(1.0, float(val) / max(0.1, max_in))),
    )
