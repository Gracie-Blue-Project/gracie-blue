from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    Block,
    QuiltDocument,
    QuiltingOverlaySpec,
    QuiltingPattern,
)
from gracie_blue.operations.colorways import (
    apply_colorway,
    cycle_next_colorway,
    delete_colorway,
    save_colorway,
)
from gracie_blue.operations.yardage import FabricCuttingDiagram, format_yardage_fraction
from gracie_blue.ui.icons import render_block_icon

QUILTING_PATTERN_LABELS: tuple[tuple[str, QuiltingPattern], ...] = (
    ("Diagonal Crosshatch", "crosshatch"),
    ("Straight Matchstick", "matchstick"),
    ("Concentric Echo", "echo"),
    ("Free-Motion Stipple", "stipple"),
)


class WofCuttingDiagramWidget(QWidget):
    """Interactive visual Width-of-Fabric strip-cutting diagram viewer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._diagram: FabricCuttingDiagram | None = None
        self.setMinimumHeight(230)

    def set_diagram(self, diagram: FabricCuttingDiagram | None) -> None:
        self._diagram = diagram
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#FFFFFF"))

        diag = self._diagram
        if diag is None or not diag.strips:
            painter.setPen(QPen(QColor("#6B7280")))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No cutting strips for this fabric yet.",
            )
            painter.end()
            return

        pad_l, pad_t, pad_r, pad_b = 18.0, 32.0, 18.0, 16.0
        avail_w = max(40.0, self.width() - pad_l - pad_r)
        avail_h = max(40.0, self.height() - pad_t - pad_b)

        shown_strips = diag.strips[:10]
        total_h_in = max(1.0, sum(s.strip_height_in for s in shown_strips))
        px_per_in_x = avail_w / max(1.0, diag.wof_in)
        px_per_in_y = min(px_per_in_x, avail_h / total_h_in)

        bolt_w = diag.wof_in * px_per_in_x
        usable_w = diag.usable_wof_in * px_per_in_x
        bolt_h = total_h_in * px_per_in_y

        # Header summary & WOF scale bar
        hdr_font = QFont("Sans Serif", 9)
        hdr_font.setBold(True)
        painter.setFont(hdr_font)
        painter.setPen(QPen(QColor("#111827")))
        painter.drawText(
            QRectF(pad_l, 4.0, avail_w, 22.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            (
                f'{diag.fabric_name} — WOF {diag.wof_in:.0f}" '
                f'(Usable {diag.usable_wof_in:.0f}") | '
                f"{len(diag.strips)} strip(s) | "
                f"Buy {format_yardage_fraction(diag.recommended_yards)}"
            ),
        )

        # Fabric bolt outline & selvage shading
        painter.setBrush(QBrush(QColor("#F9FAFB")))
        painter.setPen(QPen(QColor("#374151"), 1.2))
        painter.drawRect(QRectF(pad_l, pad_t, bolt_w, bolt_h))

        if bolt_w > usable_w + 1.0:
            painter.setBrush(QBrush(QColor("#E5E7EB")))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(QRectF(pad_l + usable_w, pad_t, bolt_w - usable_w, bolt_h))

        swatch_col = QColor(diag.color_hex)
        if not swatch_col.isValid():
            swatch_col = QColor("#93C5FD")
        fill_col = QColor(swatch_col)
        fill_col.setAlpha(120)

        lbl_font = QFont("Sans Serif", 8)
        painter.setFont(lbl_font)

        cur_y = pad_t
        for strip in shown_strips:
            sh_px = strip.strip_height_in * px_per_in_y
            painter.setPen(QPen(QColor("#6B7280"), 0.8, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(pad_l, cur_y + sh_px), QPointF(pad_l + bolt_w, cur_y + sh_px))
            for piece in strip.pieces:
                rect = QRectF(
                    pad_l + piece.x_in * px_per_in_x,
                    cur_y,
                    piece.width_in * px_per_in_x,
                    sh_px,
                )
                painter.setBrush(QBrush(fill_col))
                painter.setPen(QPen(QColor("#1F2937"), 1.0))
                painter.drawRect(rect)
                if rect.width() >= 38.0 and rect.height() >= 14.0:
                    painter.setPen(QPen(QColor("#111827")))
                    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, piece.label)
            cur_y += sh_px

        painter.end()


class ColorwaysDialog(QDialog):
    """Manage saved fabric colorway variations inside a .gracie project (A/B toggle)."""

    colorways_changed = Signal()

    def __init__(self, document: QuiltDocument, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._doc = document
        self.setWindowTitle(f"Saved Colorways — {document.name}")
        self.setMinimumSize(460, 360)

        info = QLabel(
            "Save and A/B-toggle multiple fabric colorways in this quilt without duplicating "
            "block placement or layout geometry."
        )
        info.setWordWrap(True)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._on_apply_selected)

        # Save new / update controls
        name_row = QHBoxLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. Autumn Warmth, Indigo & Snow…")
        self.save_new_btn = QPushButton("Save Current")
        self.save_new_btn.clicked.connect(self.save_new_colorway)
        name_row.addWidget(self.name_edit, 1)
        name_row.addWidget(self.save_new_btn)

        action_row = QHBoxLayout()
        self.apply_btn = QPushButton("Apply Selected")
        self.apply_btn.clicked.connect(self._on_apply_selected)
        self.toggle_btn = QPushButton("A/B Toggle Next")
        self.toggle_btn.clicked.connect(self.toggle_next)
        self.update_btn = QPushButton("Overwrite Selected")
        self.update_btn.clicked.connect(self.overwrite_selected)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self.delete_selected)

        action_row.addWidget(self.apply_btn)
        action_row.addWidget(self.toggle_btn)
        action_row.addWidget(self.update_btn)
        action_row.addWidget(self.delete_btn)

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(self.reject)
        close_box.accepted.connect(self.accept)

        root = QVBoxLayout(self)
        root.addWidget(info)
        root.addWidget(self.list_widget, 1)
        root.addLayout(name_row)
        root.addLayout(action_row)
        root.addWidget(close_box)

        self.refresh()

    def refresh(self) -> None:
        self.list_widget.clear()
        for cw in self._doc.colorways:
            marker = "● " if cw.id == self._doc.active_colorway_id else "   "
            item = QListWidgetItem(f"{marker}{cw.name} ({len(cw.fabrics)} fabrics)")
            item.setData(Qt.ItemDataRole.UserRole, cw.id)
            self.list_widget.addItem(item)
            if cw.id == self._doc.active_colorway_id:
                self.list_widget.setCurrentItem(item)
        has_any = len(self._doc.colorways) > 0
        self.apply_btn.setEnabled(has_any)
        self.toggle_btn.setEnabled(len(self._doc.colorways) >= 2)
        self.update_btn.setEnabled(has_any)
        self.delete_btn.setEnabled(has_any)

    def _selected_id(self) -> str | None:
        item = self.list_widget.currentItem()
        if item is None:
            return None
        val = item.data(Qt.ItemDataRole.UserRole)
        return str(val) if val is not None else None

    def save_new_colorway(self) -> str | None:
        name = self.name_edit.text().strip() or f"Colorway {len(self._doc.colorways) + 1}"
        cw = save_colorway(self._doc, name)
        self.name_edit.clear()
        self.refresh()
        self.colorways_changed.emit()
        return cw.id

    def _on_apply_selected(self) -> None:
        cw_id = self._selected_id()
        if cw_id is None:
            return
        apply_colorway(self._doc, cw_id)
        self.refresh()
        self.colorways_changed.emit()

    def toggle_next(self) -> None:
        if cycle_next_colorway(self._doc) is not None:
            self.refresh()
            self.colorways_changed.emit()

    def overwrite_selected(self) -> None:
        cw_id = self._selected_id()
        if cw_id is None:
            return
        existing = next((c for c in self._doc.colorways if c.id == cw_id), None)
        if existing is None:
            return
        new_name = self.name_edit.text().strip() or existing.name
        save_colorway(self._doc, new_name, update_existing_id=cw_id)
        self.name_edit.clear()
        self.refresh()
        self.colorways_changed.emit()

    def delete_selected(self) -> None:
        cw_id = self._selected_id()
        if cw_id is not None and delete_colorway(self._doc, cw_id):
            self.refresh()
            self.colorways_changed.emit()


class AlternatingLayoutDialog(QDialog):
    """One-click A/B checkerboard alternating block layout configurator."""

    def __init__(
        self,
        blocks: list[Block],
        *,
        default_block_a_name: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Alternating A/B Checkerboard Layout")
        self.setMinimumWidth(420)

        group_a = QGroupBox("Block A (Even Cells: 0,0 / 1,1 / …)")
        form_a = QFormLayout(group_a)
        self.block_a_combo = QComboBox()
        self.rot_a_combo = QComboBox()
        self.flip_h_a_check = QCheckBox("Flip H")
        self.flip_v_a_check = QCheckBox("Flip V")

        group_b = QGroupBox("Block B (Odd Cells: 1,0 / 0,1 / …)")
        form_b = QFormLayout(group_b)
        self.block_b_combo = QComboBox()
        self.rot_b_combo = QComboBox()
        self.flip_h_b_check = QCheckBox("Flip H")
        self.flip_v_b_check = QCheckBox("Flip V")

        for blk in blocks:
            icon = render_block_icon(blk, 20)
            self.block_a_combo.addItem(icon, blk.name, blk)
            self.block_b_combo.addItem(icon, blk.name, blk)

        if default_block_a_name is not None:
            for i in range(self.block_a_combo.count()):
                b = self.block_a_combo.itemData(i)
                if isinstance(b, Block) and b.name == default_block_a_name:
                    self.block_a_combo.setCurrentIndex(i)
                    break

        # Default Block B to Solid Square or a distinct second block
        solid_idx = next(
            (
                i
                for i in range(self.block_b_combo.count())
                if isinstance(self.block_b_combo.itemData(i), Block)
                and self.block_b_combo.itemData(i).name == "Solid Square"
            ),
            min(1, max(0, self.block_b_combo.count() - 1)),
        )
        self.block_b_combo.setCurrentIndex(solid_idx)

        for deg in (0, 90, 180, 270):
            self.rot_a_combo.addItem(f"{deg}°", deg)
            self.rot_b_combo.addItem(f"{deg}°", deg)

        flips_a = QHBoxLayout()
        flips_a.addWidget(self.flip_h_a_check)
        flips_a.addWidget(self.flip_v_a_check)
        flips_a.addStretch(1)
        form_a.addRow("Block A:", self.block_a_combo)
        form_a.addRow("Rotation:", self.rot_a_combo)
        form_a.addRow("Mirror:", flips_a)

        flips_b = QHBoxLayout()
        flips_b.addWidget(self.flip_h_b_check)
        flips_b.addWidget(self.flip_v_b_check)
        flips_b.addStretch(1)
        form_b.addRow("Block B:", self.block_b_combo)
        form_b.addRow("Rotation:", self.rot_b_combo)
        form_b.addRow("Mirror:", flips_b)

        self.only_empty_check = QCheckBox("Only fill empty cells (keep existing placements)")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Apply Checkerboard")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(group_a)
        root.addWidget(group_b)
        root.addWidget(self.only_empty_check)
        root.addWidget(buttons)

    def build_config(self) -> dict[str, object]:
        return {
            "block_a": self.block_a_combo.currentData(),
            "block_b": self.block_b_combo.currentData(),
            "rot_a": int(self.rot_a_combo.currentData() or 0),
            "rot_b": int(self.rot_b_combo.currentData() or 0),
            "flip_h_a": self.flip_h_a_check.isChecked(),
            "flip_v_a": self.flip_v_a_check.isChecked(),
            "flip_h_b": self.flip_h_b_check.isChecked(),
            "flip_v_b": self.flip_v_b_check.isChecked(),
            "only_empty": self.only_empty_check.isChecked(),
        }


class QuiltingOverlayDialog(QDialog):
    """Non-destructive Quilting / Stitching Preview Overlay configurator."""

    overlay_changed = Signal(object)  # QuiltingOverlaySpec

    def __init__(
        self,
        initial_spec: QuiltingOverlaySpec,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Quilting / Stitching Preview Overlay")
        self.setMinimumWidth(400)
        self._thread_color = QColor(initial_spec.thread_color_hex)
        if not self._thread_color.isValid():
            self._thread_color = QColor("#FFFFFF")

        self.enabled_check = QCheckBox("Show Quilting / Stitching Preview Overlay")
        self.enabled_check.setChecked(initial_spec.enabled)
        self.enabled_check.toggled.connect(self._emit_live)

        self.pattern_combo = QComboBox()
        for label, pat in QUILTING_PATTERN_LABELS:
            self.pattern_combo.addItem(label, pat)
        p_idx = self.pattern_combo.findData(initial_spec.pattern)
        self.pattern_combo.setCurrentIndex(p_idx if p_idx >= 0 else 0)
        self.pattern_combo.currentIndexChanged.connect(self._emit_live)

        self.spacing_spin = QDoubleSpinBox()
        self.spacing_spin.setRange(0.25, 12.0)
        self.spacing_spin.setSingleStep(0.25)
        self.spacing_spin.setDecimals(2)
        self.spacing_spin.setSuffix('"')
        self.spacing_spin.setValue(initial_spec.spacing_in)
        self.spacing_spin.valueChanged.connect(self._emit_live)

        self.angle_spin = QDoubleSpinBox()
        self.angle_spin.setRange(0.0, 175.0)
        self.angle_spin.setSingleStep(15.0)
        self.angle_spin.setDecimals(0)
        self.angle_spin.setSuffix("°")
        self.angle_spin.setValue(initial_spec.angle_deg)
        self.angle_spin.valueChanged.connect(self._emit_live)

        self.thread_color_btn = QPushButton()
        self.thread_color_btn.clicked.connect(self._on_pick_thread_color)
        self._refresh_color_btn()

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(10, 100)
        self.opacity_slider.setValue(round(initial_spec.opacity * 100))
        self.opacity_slider.valueChanged.connect(self._emit_live)
        self.opacity_label = QLabel(f"{self.opacity_slider.value()}%")

        op_row = QHBoxLayout()
        op_row.addWidget(self.opacity_slider, 1)
        op_row.addWidget(self.opacity_label)

        form = QFormLayout()
        self._form = form
        self._op_row = op_row
        form.addRow("Stitch Pattern:", self.pattern_combo)
        form.addRow("Stitch Spacing:", self.spacing_spin)
        form.addRow("Line Angle:", self.angle_spin)
        form.addRow("Thread Color:", self.thread_color_btn)
        form.addRow("Thread Opacity:", op_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.accept)
        buttons.accepted.connect(self.accept)

        root = QVBoxLayout(self)
        root.addWidget(self.enabled_check)
        root.addLayout(form)
        root.addWidget(buttons)
        self._sync_enabled_controls()

    def _refresh_color_btn(self) -> None:
        hx = self._thread_color.name().upper()
        fg = "#111827" if self._thread_color.lightness() > 140 else "#FFFFFF"
        self.thread_color_btn.setText(hx)
        self.thread_color_btn.setStyleSheet(
            f"background-color: {hx}; color: {fg}; font-weight: 600;"
        )

    def _on_pick_thread_color(self) -> None:
        chosen = QColorDialog.getColor(self._thread_color, self, "Choose Thread Color")
        if chosen.isValid():
            self._thread_color = chosen
            self._refresh_color_btn()
            self._emit_live()

    def _sync_enabled_controls(self) -> None:
        on = self.enabled_check.isChecked()
        pat = str(self.pattern_combo.currentData() or "crosshatch")
        angle_on = on and pat in ("matchstick", "crosshatch")
        for field, enabled in (
            (self.pattern_combo, on),
            (self.spacing_spin, on),
            (self.angle_spin, angle_on),
            (self.thread_color_btn, on),
        ):
            field.setEnabled(enabled)
            lbl = self._form.labelForField(field)
            if lbl is not None:
                lbl.setEnabled(enabled)
        self.opacity_slider.setEnabled(on)
        self.opacity_label.setEnabled(on)
        op_lbl = self._form.labelForField(self._op_row)
        if op_lbl is not None:
            op_lbl.setEnabled(on)
        self.opacity_label.setText(f"{self.opacity_slider.value()}%")

    def build_spec(self) -> QuiltingOverlaySpec:
        pat: QuiltingPattern = str(self.pattern_combo.currentData() or "crosshatch")  # type: ignore[assignment]
        return QuiltingOverlaySpec(
            enabled=self.enabled_check.isChecked(),
            pattern=pat,
            spacing_in=self.spacing_spin.value(),
            thread_color_hex=self._thread_color.name().upper(),
            opacity=self.opacity_slider.value() / 100.0,
            angle_deg=self.angle_spin.value(),
        )

    def _emit_live(self) -> None:
        self._sync_enabled_controls()
        self.overlay_changed.emit(self.build_spec())
