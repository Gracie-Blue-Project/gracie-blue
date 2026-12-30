from __future__ import annotations

import copy
import math
from enum import StrEnum

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry.fpp import offset_polygon_outward
from gracie_blue.models import Fabric, FussyCutTransform, Point
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.textures import (
    average_image_hex,
    build_fabric_brush,
    load_swatch_pixmap,
    polygon_bounds_center,
)
from gracie_blue.ui.theme import get_studio_palette


class FussyCutApplyScope(StrEnum):
    PATCH = "patch"
    SAME_BLOCK_PATCH = "same_block_patch"
    FABRIC_LAYER = "fabric_layer"


class FussyCutWindowCanvas(QWidget):
    """Interactive acrylic-window preview showing the exact patch cutout over the fabric print."""

    transform_changed = Signal()

    def __init__(
        self,
        fabric: Fabric,
        patch_points_in: list[Point],
        *,
        initial_transform: FussyCutTransform | None = None,
        seam_allowance_in: float = 0.25,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._fabric = fabric
        self._seam_allowance_in = max(0.0, float(seam_allowance_in))
        self._dark_mode = dark_mode
        self._show_seam_allowance: bool = True
        self._show_crosshair: bool = True
        self._kaleidoscope_mode: str = "single"

        # Center the patch polygon around local (0, 0) in inches
        cx, cy = polygon_bounds_center(patch_points_in)
        self._local_poly_in: list[Point] = [(x - cx, y - cy) for x, y in patch_points_in]
        xs = [p[0] for p in self._local_poly_in] or [-1.0, 1.0]
        ys = [p[1] for p in self._local_poly_in] or [-1.0, 1.0]
        self._patch_w_in = max(0.25, max(xs) - min(xs))
        self._patch_h_in = max(0.25, max(ys) - min(ys))
        self._seam_poly_in: list[Point] = (
            offset_polygon_outward(self._local_poly_in, self._seam_allowance_in)
            if self._seam_allowance_in > 1e-4 and len(self._local_poly_in) >= 3
            else list(self._local_poly_in)
        )

        self._transform = (
            copy.deepcopy(initial_transform)
            if initial_transform is not None
            else FussyCutTransform()
        )
        self._dragging: bool = False
        self._drag_last_pos: QPoint = QPoint()

        self.setMinimumSize(410, 410)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setMouseTracking(True)

    @property
    def transform(self) -> FussyCutTransform:
        return self._transform

    def set_fabric(self, fabric: Fabric) -> None:
        self._fabric = fabric
        self.update()

    def set_transform(self, fc: FussyCutTransform) -> None:
        self._transform = copy.deepcopy(fc)
        self.update()
        self.transform_changed.emit()

    def set_show_seam_allowance(self, visible: bool) -> None:
        self._show_seam_allowance = bool(visible)
        self.update()

    def set_show_crosshair(self, visible: bool) -> None:
        self._show_crosshair = bool(visible)
        self.update()

    def set_kaleidoscope_mode(self, mode: str) -> None:
        """Set live repeat preview: single | mirror_4 | spin_4 | kaleid_6 | kaleid_8."""
        self._kaleidoscope_mode = mode if mode in (
            "single",
            "mirror_4",
            "spin_4",
            "kaleid_6",
            "kaleid_8",
        ) else "single"
        self.update()

    def _paint_kaleidoscope_preview(
        self, painter: QPainter, cx: float, cy: float, ppi: float, brush: QBrush
    ) -> None:
        from gracie_blue.ui.canvas.fussy_loupe import build_kaleidoscope_wedge_points

        mode = self._kaleidoscope_mode
        if mode == "single":
            return
        center = QPointF(cx, cy)
        radius = min(self.width(), self.height()) * 0.42
        # Dark matte backdrop behind radial block preview
        painter.fillRect(QRectF(self.rect()), QColor(17, 24, 39, 215))
        if mode in ("mirror_4", "spin_4"):
            half = radius * 0.72
            quad = QRectF(0.0, 0.0, half, half)
            for idx in range(4):
                painter.save()
                painter.translate(cx, cy)
                if mode == "spin_4":
                    painter.rotate(idx * 90.0)
                else:
                    sx = -1.0 if idx in (1, 2) else 1.0
                    sy = -1.0 if idx in (2, 3) else 1.0
                    painter.scale(sx, sy)
                painter.setClipRect(quad)
                painter.translate(-cx * 0.0, -cy * 0.0)
                painter.setBrush(brush)
                painter.setPen(QPen(QColor(255, 255, 255, 160), 1.2))
                painter.drawRect(quad)
                painter.restore()
            return
        sides = 6 if mode == "kaleid_6" else 8
        for i in range(sides):
            wedge = build_kaleidoscope_wedge_points(center, radius, sides, i)
            painter.save()
            painter.translate(cx, cy)
            if i % 2 == 1:
                step_deg = 360.0 / sides
                painter.rotate((i + 0.5) * step_deg)
                painter.scale(-1.0, 1.0)
                painter.rotate(-(i + 0.5) * step_deg)
            painter.translate(-cx, -cy)
            painter.setClipPolygon(wedge)
            painter.setBrush(brush)
            painter.fillRect(QRectF(self.rect()), brush)
            painter.restore()
            painter.setPen(QPen(QColor(255, 255, 255, 150), 1.0))
            painter.setBrush(QColor(0, 0, 0, 0))
            painter.drawPolygon(wedge)

    def _px_per_inch(self) -> float:
        span_in = max(self._patch_w_in, self._patch_h_in) + 2.0 * self._seam_allowance_in
        avail_px = min(self.width(), self.height()) * 0.56
        return max(8.0, avail_px / max(0.5, span_in))

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = QRectF(self.rect())
        cx = rect.center().x()
        cy = rect.center().y()
        ppi = self._px_per_inch()

        # 1. Paint tiled fabric print using the exact same build_fabric_brush math as the quilt!
        anchor_in = (cx / ppi, cy / ppi)
        brush = build_fabric_brush(
            self._fabric,
            units_per_inch=ppi,
            fussy_cut=self._transform,
            anchor_in=anchor_in,
        )
        if self._kaleidoscope_mode != "single":
            self._paint_kaleidoscope_preview(painter, cx, cy, ppi, brush)
            pal = get_studio_palette("dark" if self._dark_mode else "light")
            painter.setPen(QPen(QColor(pal.border_strong), 1.0))
            painter.setBrush(QColor(0, 0, 0, 0))
            painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
            painter.end()
            return
        painter.fillRect(rect, brush)

        # If this fabric is currently a solid color (no print image), draw a subtle mockup motif
        # so the user can still visually see offset, rotation, mirror & scale in action!
        has_image = load_swatch_pixmap(self._fabric.image_path) is not None
        if not has_image:
            self._draw_solid_mockup_motif(painter, cx, cy, ppi)

        # 2. Build exact patch cutout polygon in widget pixels
        patch_qpoly = QPolygonF(
            [QPointF(cx + x * ppi, cy + y * ppi) for x, y in self._local_poly_in]
        )
        seam_qpoly = QPolygonF(
            [QPointF(cx + x * ppi, cy + y * ppi) for x, y in self._seam_poly_in]
        )

        # 3. Translucent acrylic-ruler veil outside the patch cutout
        outer_path = QPainterPath()
        outer_path.addRect(rect)
        cutout_path = QPainterPath()
        cutout_path.addPolygon(patch_qpoly)
        cutout_path.closeSubpath()
        veil_path = outer_path.subtracted(cutout_path)
        painter.fillPath(veil_path, QColor(17, 24, 39, 132))

        # 4. Optional 1/4" seam allowance guide outside finished cut line
        if self._show_seam_allowance and len(self._seam_poly_in) >= 3:
            sa_pen = QPen(QColor("#FBBF24"), 1.6, Qt.PenStyle.DashLine)
            sa_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            painter.setPen(sa_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolygon(seam_qpoly)

        # 5. Crisp finished patch window outline
        win_pen = QPen(QColor("#FFFFFF"), 2.2)
        win_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(win_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(patch_qpoly)

        inner_pen = QPen(QColor("#2563EB"), 1.2)
        inner_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(inner_pen)
        painter.drawPolygon(patch_qpoly)

        # 6. Optional center crosshair for pinpoint motif centering
        if self._show_crosshair:
            ch_pen = QPen(QColor(37, 99, 235, 175), 1.1, Qt.PenStyle.DotLine)
            painter.setPen(ch_pen)
            arm = min(self._patch_w_in, self._patch_h_in) * ppi * 0.42
            painter.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
            painter.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))

        # Crisp border around canvas
        pal = get_studio_palette("dark" if self._dark_mode else "light")
        painter.setPen(QPen(QColor(pal.border_strong), 1.0))
        painter.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        painter.end()

    def _draw_solid_mockup_motif(
        self, painter: QPainter, cx: float, cy: float, ppi: float
    ) -> None:
        """Subtle repeating guide motif on solid fabrics so pan/rotate/scale are visible."""
        base = QColor(self._fabric.color_hex)
        ink = QColor("#FFFFFF") if base.lightness() < 130 else QColor("#1F2937")
        ink.setAlpha(68)
        painter.save()
        painter.translate(
            cx + self._transform.offset_x_in * ppi,
            cy + self._transform.offset_y_in * ppi,
        )
        painter.rotate(self._transform.rotation_deg)
        sx = -self._transform.scale if self._transform.flip_h else self._transform.scale
        painter.scale(sx, self._transform.scale)

        step = max(24.0, self._fabric.swatch_scale_in * ppi * 0.5)
        grid_pen = QPen(ink, 1.0, Qt.PenStyle.DotLine)
        painter.setPen(grid_pen)
        extent = max(self.width(), self.height()) * 1.6
        n = int(math.ceil(extent / step))
        for i in range(-n, n + 1):
            pos = i * step
            painter.drawLine(QPointF(-extent, pos), QPointF(extent, pos))
            painter.drawLine(QPointF(pos, -extent), QPointF(pos, extent))

        # Subtle directional motif at local origin so rotation & flip are immediately obvious
        motif_pen = QPen(ink, 1.6)
        painter.setPen(motif_pen)
        r = step * 0.28
        painter.drawEllipse(QPointF(0.0, 0.0), r, r)
        painter.drawLine(QPointF(0.0, r * 0.6), QPointF(0.0, -r * 1.35))
        painter.drawLine(QPointF(0.0, -r * 1.35), QPointF(-r * 0.4, -r * 0.85))
        painter.drawLine(QPointF(0.0, -r * 1.35), QPointF(r * 0.4, -r * 0.85))
        # Small asymmetric dot on right so Flip H is visible too
        painter.setBrush(QBrush(ink))
        painter.drawEllipse(QPointF(r * 0.55, 0.0), r * 0.18, r * 0.18)
        painter.restore()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_last_pos = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            cur = event.position().toPoint()
            dx_px = cur.x() - self._drag_last_pos.x()
            dy_px = cur.y() - self._drag_last_pos.y()
            self._drag_last_pos = cur
            ppi = self._px_per_inch()
            self._transform.offset_x_in = round(self._transform.offset_x_in + dx_px / ppi, 3)
            self._transform.offset_y_in = round(self._transform.offset_y_in + dy_px / ppi, 3)
            self.update()
            self.transform_changed.emit()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            step = 5.0 if delta > 0 else -5.0
            self._transform.rotation_deg = (self._transform.rotation_deg + step) % 360.0
        else:
            factor = 1.06 if delta > 0 else (1.0 / 1.06)
            self._transform.scale = max(0.1, min(6.0, self._transform.scale * factor))
        self.update()
        self.transform_changed.emit()
        event.accept()


class FussyCutDialog(QDialog):
    """Interactive Studio dialog to position, rotate, mirror & scale a print inside a patch."""

    def __init__(
        self,
        *,
        fabric: Fabric,
        patch_points_in: list[Point],
        initial_transform: FussyCutTransform | None = None,
        seam_allowance_in: float = 0.25,
        allow_block_scope: bool = True,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Fussy Cut Fabric — Position & Align Print")
        self.resize(810, 530)

        self._fabric = copy.deepcopy(fabric)
        self._fabric_image_changed: bool = False
        self._reset_to_continuous: bool = False
        self._syncing_controls: bool = False
        self._dark_mode = dark_mode
        palette = get_studio_palette("dark" if dark_mode else "light")

        # ---- Left: Live Cutout Window Canvas ----
        left_pane = QWidget()
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(12, 12, 12, 10)
        left_layout.setSpacing(6)

        self.preview = FussyCutWindowCanvas(
            self._fabric,
            patch_points_in,
            initial_transform=initial_transform,
            seam_allowance_in=seam_allowance_in,
            dark_mode=dark_mode,
            parent=self,
        )
        self.preview.transform_changed.connect(self._sync_controls_from_preview)
        left_layout.addWidget(self.preview, 1)

        self.hint_label = QLabel(
            "Drag inside the window to position motif  •  Scroll scales  •  Shift+Scroll rotates"
        )
        self.hint_label.setStyleSheet(f"color: {palette.text_secondary};")
        left_layout.addWidget(self.hint_label)

        # ---- Right: Studio Inspector Controls ----
        right_pane = QWidget()
        right_pane.setObjectName("fussy_right_pane")
        right_pane.setFixedWidth(346)
        right_pane.setStyleSheet(
            f"QWidget#fussy_right_pane {{ background-color: {palette.surface_bg}; "
            f"border-left: 1px solid {palette.border}; }} "
            "QWidget#fussy_right_pane QLabel, QWidget#fussy_right_pane QCheckBox "
            "{ background-color: transparent; }"
        )
        right_layout = QVBoxLayout(right_pane)
        right_layout.setContentsMargins(14, 12, 14, 12)
        right_layout.setSpacing(10)

        # Fabric header card
        fab_header = QHBoxLayout()
        fab_header.setSpacing(8)
        self.swatch_icon_label = QLabel()
        self.swatch_icon_label.setFixedSize(36, 36)
        self.swatch_icon_label.setStyleSheet("border: none;")
        fab_info_col = QVBoxLayout()
        fab_info_col.setSpacing(2)
        self.fabric_name_label = QLabel(self._fabric.name)
        self.fabric_name_label.setStyleSheet("font-weight: 600; border: none;")
        self.fabric_meta_label = QLabel()
        self.fabric_meta_label.setStyleSheet(
            f"color: {palette.text_secondary}; border: none;"
        )
        fab_info_col.addWidget(self.fabric_name_label)
        fab_info_col.addWidget(self.fabric_meta_label)
        fab_header.addWidget(self.swatch_icon_label)
        fab_header.addLayout(fab_info_col, 1)
        right_layout.addLayout(fab_header)

        self.load_swatch_btn = QPushButton("Load Print Image for This Fabric…")
        self.load_swatch_btn.setToolTip(
            "Attach a patterned fabric photo/swatch to this fabric to preview fussy cutting live"
        )
        self.load_swatch_btn.clicked.connect(self._on_load_print_image)
        right_layout.addWidget(self.load_swatch_btn)

        # Solid-fabric gentle note (hidden automatically once fabric has a print image)
        self.solid_note_label = QLabel(
            "This fabric is a solid color. Load a print image above to mock up a patterned "
            "fussy cut, or use the directional guide to test placement."
        )
        self.solid_note_label.setWordWrap(True)
        self.solid_note_label.setStyleSheet(
            f"color: {palette.text_secondary}; font-size: 11px; border: none;"
        )
        right_layout.addWidget(self.solid_note_label)

        # Position & Orientation Form
        form = QFormLayout()
        form.setSpacing(7)

        self.offset_x_spin = QDoubleSpinBox()
        self.offset_x_spin.setRange(-48.0, 48.0)
        self.offset_x_spin.setDecimals(2)
        self.offset_x_spin.setSingleStep(0.25)
        self.offset_x_spin.setSuffix('"')
        self.offset_x_spin.valueChanged.connect(self._on_controls_edited)

        self.offset_y_spin = QDoubleSpinBox()
        self.offset_y_spin.setRange(-48.0, 48.0)
        self.offset_y_spin.setDecimals(2)
        self.offset_y_spin.setSingleStep(0.25)
        self.offset_y_spin.setSuffix('"')
        self.offset_y_spin.valueChanged.connect(self._on_controls_edited)

        offset_row = QHBoxLayout()
        offset_row.setSpacing(4)
        offset_row.addWidget(self.offset_x_spin, 1)
        offset_row.addWidget(self.offset_y_spin, 1)
        self.center_btn = QPushButton("Center")
        self.center_btn.setToolTip("Center the fabric print motif directly at (0, 0)")
        self.center_btn.clicked.connect(self._on_center_motif)
        offset_row.addWidget(self.center_btn)
        form.addRow("Offset X / Y:", offset_row)

        rot_row = QHBoxLayout()
        rot_row.setSpacing(6)
        self.rotation_slider = QSlider(Qt.Orientation.Horizontal)
        self.rotation_slider.setRange(0, 359)
        self.rotation_slider.valueChanged.connect(self._on_rotation_slider_changed)
        self.rotation_spin = QDoubleSpinBox()
        self.rotation_spin.setRange(0.0, 359.9)
        self.rotation_spin.setDecimals(1)
        self.rotation_spin.setSingleStep(5.0)
        self.rotation_spin.setSuffix("°")
        self.rotation_spin.valueChanged.connect(self._on_controls_edited)
        rot_row.addWidget(self.rotation_slider, 1)
        rot_row.addWidget(self.rotation_spin)
        form.addRow("Rotation:", rot_row)

        quick_rot_row = QHBoxLayout()
        quick_rot_row.setSpacing(4)
        rot_presets = (
            ("-90°", -90.0),
            ("-45°", -45.0),
            ("0°", None),
            ("+45°", 45.0),
            ("+90°", 90.0),
        )
        for lbl, delta in rot_presets:
            qbtn = QPushButton(lbl)
            qbtn.setFixedHeight(24)
            qbtn.setStyleSheet("padding: 2px 5px;")
            if delta is None:
                qbtn.clicked.connect(lambda _c=False: self._set_rotation(0.0))
            else:
                qbtn.clicked.connect(lambda _c=False, d=delta: self._nudge_rotation(d))
            quick_rot_row.addWidget(qbtn)
        form.addRow("", quick_rot_row)

        scale_row = QHBoxLayout()
        scale_row.setSpacing(6)
        self.scale_slider = QSlider(Qt.Orientation.Horizontal)
        self.scale_slider.setRange(25, 300)
        self.scale_slider.setValue(100)
        self.scale_slider.valueChanged.connect(self._on_scale_slider_changed)
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(10.0, 600.0)
        self.scale_spin.setDecimals(0)
        self.scale_spin.setSingleStep(5.0)
        self.scale_spin.setSuffix("%")
        self.scale_spin.setValue(100.0)
        self.scale_spin.valueChanged.connect(self._on_controls_edited)
        scale_row.addWidget(self.scale_slider, 1)
        scale_row.addWidget(self.scale_spin)
        form.addRow("Print Scale:", scale_row)

        right_layout.addLayout(form)

        self.flip_h_check = QCheckBox("Mirror / Flip Print Horizontally")
        self.flip_h_check.setStyleSheet("border: none;")
        self.flip_h_check.toggled.connect(self._on_controls_edited)
        right_layout.addWidget(self.flip_h_check)

        # Window guide toggles
        guides_row = QHBoxLayout()
        self.seam_guide_check = QCheckBox('Show 1/4" Seam')
        self.seam_guide_check.setStyleSheet("border: none;")
        self.seam_guide_check.setChecked(True)
        self.seam_guide_check.toggled.connect(self.preview.set_show_seam_allowance)
        self.crosshair_check = QCheckBox("Crosshair")
        self.crosshair_check.setStyleSheet("border: none;")
        self.crosshair_check.setChecked(True)
        self.crosshair_check.toggled.connect(self.preview.set_show_crosshair)
        guides_row.addWidget(self.seam_guide_check)
        guides_row.addWidget(self.crosshair_check)
        guides_row.addStretch(1)
        right_layout.addLayout(guides_row)

        # Apply Scope
        scope_col = QVBoxLayout()
        scope_col.setSpacing(4)
        scope_lbl = QLabel("Apply To:")
        scope_lbl.setStyleSheet("font-weight: 600;")
        self.apply_scope_combo = QComboBox()
        self.apply_scope_combo.addItem("This Patch Only", FussyCutApplyScope.PATCH)
        if allow_block_scope:
            self.apply_scope_combo.addItem(
                "Same Patch in Matching Blocks (Layer)",
                FussyCutApplyScope.SAME_BLOCK_PATCH,
            )
        self.apply_scope_combo.addItem(
            "All Patches Using This Fabric (Layer)",
            FussyCutApplyScope.FABRIC_LAYER,
        )
        scope_col.addWidget(scope_lbl)
        scope_col.addWidget(self.apply_scope_combo)
        right_layout.addLayout(scope_col)

        # Live Kaleidoscope / Stack-n-Whack repeat preview
        kal_col = QVBoxLayout()
        kal_lbl = QLabel("Repeat Preview:")
        kal_lbl.setStyleSheet("font-weight: 600;")
        self.kaleidoscope_combo = QComboBox()
        for lbl, mode in (
            ("Single Patch Window", "single"),
            ("4-Way Mirror Repeat", "mirror_4"),
            ("4× Pinwheel Spin", "spin_4"),
            ("6-Way Kaleidoscope (60°)", "kaleid_6"),
            ("8-Way Kaleidoscope (45°)", "kaleid_8"),
        ):
            self.kaleidoscope_combo.addItem(lbl, mode)
        self.kaleidoscope_combo.currentIndexChanged.connect(
            lambda: self.preview.set_kaleidoscope_mode(
                str(self.kaleidoscope_combo.currentData() or "single")
            )
        )
        kal_col.addWidget(kal_lbl)
        kal_col.addWidget(self.kaleidoscope_combo)
        right_layout.addLayout(kal_col)
        right_layout.addStretch(1)

        # ---- Bottom Action Bar ----
        footer = QWidget()
        footer.setObjectName("fussy_footer")
        footer.setStyleSheet(
            f"QWidget#fussy_footer {{ background-color: {palette.surface_bg}; "
            f"border-top: 1px solid {palette.border}; }}"
        )
        footer_row = QHBoxLayout(footer)
        footer_row.setContentsMargins(12, 8, 12, 8)
        self.reset_btn = QPushButton("Reset to Continuous Fabric")
        self.reset_btn.setToolTip(
            "Remove the custom fussy cut and return to standard continuous fabric tiling"
        )
        self.reset_btn.clicked.connect(self._on_reset_continuous)
        self.apply_btn = QPushButton("Apply Fussy Cut")
        self.apply_btn.setDefault(True)
        self.apply_btn.clicked.connect(self._on_apply)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        footer_row.addWidget(self.reset_btn)
        footer_row.addStretch(1)
        footer_row.addWidget(self.apply_btn)
        footer_row.addWidget(self.cancel_btn)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(left_pane, 1)
        body.addWidget(right_pane)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(body, 1)
        root.addWidget(footer)

        self._refresh_fabric_header()
        self._sync_controls_from_preview()

    @property
    def updated_fabric(self) -> Fabric:
        return copy.deepcopy(self._fabric)

    @property
    def fabric_image_changed(self) -> bool:
        return self._fabric_image_changed

    @property
    def reset_to_continuous(self) -> bool:
        return self._reset_to_continuous

    @property
    def apply_scope(self) -> FussyCutApplyScope:
        data = self.apply_scope_combo.currentData()
        if isinstance(data, FussyCutApplyScope):
            return data
        return FussyCutApplyScope.PATCH

    def result_transform(self) -> FussyCutTransform | None:
        if self._reset_to_continuous:
            return None
        return copy.deepcopy(self.preview.transform)

    def _refresh_fabric_header(self) -> None:
        self.swatch_icon_label.setPixmap(render_fabric_icon(self._fabric, 34).pixmap(34, 34))
        has_img = load_swatch_pixmap(self._fabric.image_path) is not None
        if has_img:
            self.fabric_meta_label.setText(
                f'Patterned swatch  •  {self._fabric.swatch_scale_in:.1f}" repeat'
            )
            self.load_swatch_btn.setText("Change Print Image…")
            self.solid_note_label.setVisible(False)
        else:
            self.fabric_meta_label.setText(f"Solid color ({self._fabric.color_hex})")
            self.load_swatch_btn.setText("Load Print Image for This Fabric…")
            self.solid_note_label.setVisible(True)

    def load_print_image(self, image_path: str) -> bool:
        if not image_path or load_swatch_pixmap(image_path) is None:
            return False
        self._fabric.image_path = image_path
        avg = average_image_hex(image_path)
        if avg:
            self._fabric.color_hex = avg
        self._fabric_image_changed = True
        self.preview.set_fabric(self._fabric)
        self._refresh_fabric_header()
        return True

    def _on_load_print_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Patterned Fabric Swatch Image", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.load_print_image(selected)

    def _sync_controls_from_preview(self) -> None:
        fc = self.preview.transform
        self._syncing_controls = True
        try:
            self.offset_x_spin.setValue(fc.offset_x_in)
            self.offset_y_spin.setValue(fc.offset_y_in)
            self.rotation_spin.setValue(fc.rotation_deg % 360.0)
            self.rotation_slider.setValue(int(round(fc.rotation_deg)) % 360)
            pct = round(fc.scale * 100.0)
            self.scale_spin.setValue(pct)
            self.scale_slider.setValue(max(25, min(300, pct)))
            self.flip_h_check.setChecked(fc.flip_h)
        finally:
            self._syncing_controls = False

    def _on_controls_edited(self) -> None:
        if self._syncing_controls:
            return
        fc = FussyCutTransform(
            offset_x_in=self.offset_x_spin.value(),
            offset_y_in=self.offset_y_spin.value(),
            rotation_deg=self.rotation_spin.value(),
            scale=self.scale_spin.value() / 100.0,
            flip_h=self.flip_h_check.isChecked(),
        )
        self.preview.set_transform(fc)

    def _on_rotation_slider_changed(self, value: int) -> None:
        if self._syncing_controls:
            return
        self.rotation_spin.setValue(float(value))

    def _on_scale_slider_changed(self, value: int) -> None:
        if self._syncing_controls:
            return
        self.scale_spin.setValue(float(value))

    def _set_rotation(self, deg: float) -> None:
        self.rotation_spin.setValue(deg % 360.0)

    def _nudge_rotation(self, delta: float) -> None:
        self.rotation_spin.setValue((self.rotation_spin.value() + delta) % 360.0)

    def _on_center_motif(self) -> None:
        fc = copy.deepcopy(self.preview.transform)
        fc.offset_x_in = 0.0
        fc.offset_y_in = 0.0
        self.preview.set_transform(fc)

    def _on_reset_continuous(self) -> None:
        self._reset_to_continuous = True
        self.accept()

    def _on_apply(self) -> None:
        self._reset_to_continuous = False
        self.accept()
