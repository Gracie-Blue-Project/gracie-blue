from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.ui.dialogs import REFERENCE_FILE_FILTER, prompt_pdf_reference
from gracie_blue.ui.properties_panel.widgets import (
    CollapsibleSection,
    sync_form_row_enabled,
)


class ReferenceSectionMixin:
    """Reference image layer properties page and handlers."""

    def _build_reference_page(self) -> None:
        self.reference_section = CollapsibleSection("Reference Image", expanded=True)
        form = QFormLayout(self.reference_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._ref_form = form

        img_row = QHBoxLayout()
        self.ref_image_edit = QLineEdit()
        self.ref_image_edit.editingFinished.connect(self._on_reference_changed)
        self.ref_browse_btn = QPushButton("")
        self.ref_browse_btn.setProperty("iconOnly", True)
        self.ref_browse_btn.setIconSize(QSize(16, 16))
        self.ref_browse_btn.setFixedSize(28, 26)
        self.ref_browse_btn.setToolTip("Browse for a reference tracing image file")
        self.ref_browse_btn.clicked.connect(self._on_browse_reference_image)
        img_row.addWidget(self.ref_image_edit, 1)
        img_row.addWidget(self.ref_browse_btn)

        self.ref_x_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.ref_y_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.ref_w_spin = self._make_inch_spin(1.0, 300.0, 48.0)
        self.ref_h_spin = self._make_inch_spin(1.0, 300.0, 48.0)
        self.ref_rot_spin = QDoubleSpinBox()
        self.ref_rot_spin.setRange(0.0, 359.0)
        self.ref_rot_spin.setDecimals(1)
        self.ref_rot_spin.setSingleStep(15.0)
        self.ref_rot_spin.setSuffix("°")

        self.ref_fit_btn = QPushButton("Fit Image to Quilt Canvas")
        self.ref_fit_btn.clicked.connect(self._on_fit_reference_clicked)

        form.addRow("Image:", img_row)
        form.addRow("Position X:", self.ref_x_spin)
        form.addRow("Position Y:", self.ref_y_spin)
        form.addRow("Width:", self.ref_w_spin)
        form.addRow("Height:", self.ref_h_spin)
        form.addRow("Rotation:", self.ref_rot_spin)
        form.addRow("", self.ref_fit_btn)

        for spin in (
            self.ref_x_spin,
            self.ref_y_spin,
            self.ref_w_spin,
            self.ref_h_spin,
            self.ref_rot_spin,
        ):
            spin.valueChanged.connect(self._on_reference_changed)

        ref_page = QWidget()
        ref_layout = QVBoxLayout(ref_page)
        ref_layout.setContentsMargins(0, 0, 0, 0)
        ref_layout.addWidget(self.reference_section)
        ref_layout.addStretch(1)
        self.type_stack.addWidget(ref_page)

    def _sync_reference_enabled_fields(self) -> None:
        has_img = bool(self.ref_image_edit.text().strip())
        reason = "Choose a reference image first"
        for field in (
            self.ref_x_spin,
            self.ref_y_spin,
            self.ref_w_spin,
            self.ref_h_spin,
            self.ref_rot_spin,
            self.ref_fit_btn,
        ):
            sync_form_row_enabled(self._ref_form, field, has_img, disabled_reason=reason)

    def _on_browse_reference_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Reference Tracing Image or PDF", "", REFERENCE_FILE_FILTER
        )
        if not selected:
            return
        if Path(selected).suffix.lower() == ".pdf":
            res = prompt_pdf_reference(selected, show_true_scale_option=True, parent=self)
            if res is None:
                return
            png_path, w_in, h_in, true_scale = res
            self.ref_image_edit.setText(str(png_path))
            if true_scale:
                self.ref_w_spin.blockSignals(True)
                self.ref_h_spin.blockSignals(True)
                self.ref_w_spin.set_inches(max(0.5, w_in))
                self.ref_h_spin.set_inches(max(0.5, h_in))
                self.ref_w_spin.blockSignals(False)
                self.ref_h_spin.blockSignals(False)
            self._on_reference_changed()
            return
        self.ref_image_edit.setText(selected)
        self._on_reference_changed()

    def _on_reference_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self._sync_reference_enabled_fields()
        self.reference_spec_changed.emit(
            self._current_layer_id,
            self.ref_image_edit.text().strip(),
            self.ref_x_spin.inches(),
            self.ref_y_spin.inches(),
            self.ref_w_spin.inches(),
            self.ref_h_spin.inches(),
            self.ref_rot_spin.value(),
        )

    def _on_fit_reference_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.reference_fit_canvas_requested.emit(self._current_layer_id)
