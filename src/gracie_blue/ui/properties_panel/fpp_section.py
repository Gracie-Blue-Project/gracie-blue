from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    FPPLayer,
)
from gracie_blue.ui.properties_panel.widgets import (
    CollapsibleSection,
    sync_form_row_enabled,
)


class FPPSectionMixin:
    """FPP layer properties page and section order/export handlers."""

    def _build_fpp_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.fpp_section = CollapsibleSection("FPP Section (Paper Piecing)", expanded=True)
        form = QFormLayout(self.fpp_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._fpp_form = form

        self.fpp_show_numbers_check = QCheckBox("Show Sewing Numbers on Canvas")
        self.fpp_show_numbers_check.setChecked(True)
        self.fpp_show_numbers_check.toggled.connect(self._on_fpp_show_numbers_toggled)

        self.fpp_section_combo = QComboBox()
        self.fpp_section_combo.currentIndexChanged.connect(self._on_fpp_section_selected)

        self.fpp_label_edit = QLineEdit()
        self.fpp_label_edit.setPlaceholderText("e.g. A, B, Center")
        self.fpp_label_edit.editingFinished.connect(self._on_fpp_section_edited)

        self.fpp_x_spin = self._make_inch_spin(-120.0, 240.0, 0.0)
        self.fpp_y_spin = self._make_inch_spin(-120.0, 240.0, 0.0)
        self.fpp_w_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.fpp_h_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.fpp_rot_spin = QDoubleSpinBox()
        self.fpp_rot_spin.setRange(0.0, 359.5)
        self.fpp_rot_spin.setDecimals(1)
        self.fpp_rot_spin.setSingleStep(15.0)
        self.fpp_rot_spin.setSuffix("°")

        for spin in (
            self.fpp_x_spin,
            self.fpp_y_spin,
            self.fpp_w_spin,
            self.fpp_h_spin,
            self.fpp_rot_spin,
        ):
            spin.valueChanged.connect(self._on_fpp_section_edited)

        form.addRow(self.fpp_show_numbers_check)
        form.addRow("Section:", self.fpp_section_combo)
        form.addRow("Label:", self.fpp_label_edit)
        form.addRow("X Pos:", self.fpp_x_spin)
        form.addRow("Y Pos:", self.fpp_y_spin)
        form.addRow("Width:", self.fpp_w_spin)
        form.addRow("Height:", self.fpp_h_spin)
        form.addRow("Rotation:", self.fpp_rot_spin)
        layout.addWidget(self.fpp_section)

        self.fpp_order_section = CollapsibleSection("Sewing Order", expanded=True)
        order_layout = QVBoxLayout(self.fpp_order_section.body)
        order_layout.setContentsMargins(6, 6, 6, 6)
        order_layout.setSpacing(4)

        self.fpp_piece_list = QListWidget()
        self.fpp_piece_list.setMaximumHeight(160)
        order_layout.addWidget(self.fpp_piece_list)

        order_btns = QHBoxLayout()
        self.fpp_move_up_btn = QPushButton("Sew Earlier")
        self.fpp_move_up_btn.setToolTip("Move the selected piece earlier in the sewing sequence")
        self.fpp_move_down_btn = QPushButton("Sew Later")
        self.fpp_move_down_btn.setToolTip("Move the selected piece later in the sewing sequence")
        self.fpp_move_up_btn.clicked.connect(lambda: self._on_fpp_reorder(-1))
        self.fpp_move_down_btn.clicked.connect(lambda: self._on_fpp_reorder(1))
        order_btns.addWidget(self.fpp_move_up_btn)
        order_btns.addWidget(self.fpp_move_down_btn)
        order_layout.addLayout(order_btns)

        self.fpp_export_btn = QPushButton("Export Mirrored FPP PDF…")
        self.fpp_export_btn.setToolTip(
            "Export this section as a 1:1 mirrored Foundation Paper Piecing PDF"
        )
        self.fpp_export_btn.clicked.connect(self._on_fpp_export_clicked)
        order_layout.addWidget(self.fpp_export_btn)

        layout.addWidget(self.fpp_order_section)
        layout.addStretch(1)
        self.type_stack.addWidget(page)
        self._refresh_icons()

    def _populate_fpp_sections(self, layer: FPPLayer) -> None:
        prev_id = self.fpp_section_combo.currentData()
        self.fpp_section_combo.clear()
        for sec in layer.sections:
            self.fpp_section_combo.addItem(
                f"Section {sec.label} ({len(sec.pieces)} pcs)",
                sec.id,
            )
        has_sections = len(layer.sections) > 0
        fpp_reason = "Add or place an FPP section on this layer first"
        for widget in (
            self.fpp_section_combo,
            self.fpp_label_edit,
            self.fpp_x_spin,
            self.fpp_y_spin,
            self.fpp_w_spin,
            self.fpp_h_spin,
            self.fpp_rot_spin,
        ):
            sync_form_row_enabled(self._fpp_form, widget, has_sections, disabled_reason=fpp_reason)
        for widget in (
            self.fpp_piece_list,
            self.fpp_move_up_btn,
            self.fpp_move_down_btn,
            self.fpp_export_btn,
        ):
            widget.setEnabled(has_sections)

        if has_sections:
            idx = self.fpp_section_combo.findData(prev_id)
            self.fpp_section_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self._load_selected_fpp_section(layer)
        else:
            self.fpp_label_edit.clear()
            self.fpp_piece_list.clear()

    def _load_selected_fpp_section(self, layer: FPPLayer) -> None:
        sec_id = self.fpp_section_combo.currentData()
        if not isinstance(sec_id, str):
            return
        try:
            sec = layer.get_section(sec_id)
        except KeyError:
            return
        self.fpp_label_edit.setText(sec.label)
        self.fpp_x_spin.set_inches(sec.x_in)
        self.fpp_y_spin.set_inches(sec.y_in)
        self.fpp_w_spin.set_inches(sec.width_in)
        self.fpp_h_spin.set_inches(sec.height_in)
        self.fpp_rot_spin.setValue(sec.rotation_deg)

        prev_row = self.fpp_piece_list.currentRow()
        self.fpp_piece_list.clear()
        for piece in sorted(sec.pieces, key=lambda p: p.piece_number):
            lbl = sec.piece_display_label(piece)
            item = QListWidgetItem(f"#{piece.piece_number}: {lbl} (Slot {piece.color_slot})")
            item.setData(Qt.ItemDataRole.UserRole, piece.piece_number)
            self.fpp_piece_list.addItem(item)
        if 0 <= prev_row < self.fpp_piece_list.count():
            self.fpp_piece_list.setCurrentRow(prev_row)
        elif self.fpp_piece_list.count() > 0:
            self.fpp_piece_list.setCurrentRow(0)

    def _on_fpp_show_numbers_toggled(self, checked: bool) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self.fpp_show_numbers_changed.emit(self._current_layer_id, checked)

    def _on_fpp_section_selected(self) -> None:
        if self._syncing or not isinstance(self._current_layer, FPPLayer):
            return
        self._syncing = True
        try:
            self._load_selected_fpp_section(self._current_layer)
        finally:
            self._syncing = False

    def _on_fpp_section_edited(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        sec_id = self.fpp_section_combo.currentData()
        if not isinstance(sec_id, str):
            return
        label = self.fpp_label_edit.text().strip() or "A"
        self.fpp_section_updated.emit(
            self._current_layer_id,
            sec_id,
            label,
            self.fpp_x_spin.inches(),
            self.fpp_y_spin.inches(),
            self.fpp_w_spin.inches(),
            self.fpp_h_spin.inches(),
            self.fpp_rot_spin.value(),
        )

    def _on_fpp_reorder(self, delta: int) -> None:
        if self._current_layer_id is None:
            return
        sec_id = self.fpp_section_combo.currentData()
        if not isinstance(sec_id, str):
            return
        row = self.fpp_piece_list.currentRow()
        target_row = row + delta
        if row < 0 or target_row < 0 or target_row >= self.fpp_piece_list.count():
            return
        item_a = self.fpp_piece_list.item(row)
        item_b = self.fpp_piece_list.item(target_row)
        if item_a is None or item_b is None:
            return
        num_a = int(item_a.data(Qt.ItemDataRole.UserRole))
        num_b = int(item_b.data(Qt.ItemDataRole.UserRole))
        self.fpp_piece_list.setCurrentRow(target_row)
        self.fpp_piece_order_swapped.emit(self._current_layer_id, sec_id, num_a, num_b)

    def _on_fpp_export_clicked(self) -> None:
        if self._current_layer_id is None:
            return
        sec_id = self.fpp_section_combo.currentData()
        if isinstance(sec_id, str):
            self.fpp_export_pdf_requested.emit(self._current_layer_id, sec_id)
