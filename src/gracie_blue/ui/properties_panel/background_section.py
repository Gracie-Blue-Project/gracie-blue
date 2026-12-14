from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    BACKGROUND_YARDAGE_MODE_LABELS,
    BACKGROUND_YARDAGE_MODES,
)
from gracie_blue.ui.properties_panel.widgets import (
    CollapsibleSection,
    sync_form_row_enabled,
)


class BackgroundSectionMixin:
    """Solid color / fabric background layer properties page and handlers."""

    def _build_background_page(self) -> None:
        self.background_section = CollapsibleSection("Background Fill & Bounds", expanded=True)
        form = QFormLayout(self.background_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._bg_form = form

        self.bg_fabric_btn = QPushButton("Choose Fabric / Color…")
        self.bg_fabric_btn.setIconSize(QSize(18, 18))
        self.bg_fabric_btn.setStyleSheet("text-align: left; padding: 3px 6px;")
        self.bg_fabric_btn.setToolTip(
            "Choose a solid Sketch Color or Library Fabric swatch for this background layer"
        )
        self.bg_fabric_btn.clicked.connect(self._on_pick_background_fabric_clicked)

        self.bg_fit_canvas_check = QCheckBox("Fit to Quilt Canvas")
        self.bg_fit_canvas_check.setToolTip(
            "Automatically fill the full quilt width and height; uncheck for split or panel "
            "backgrounds"
        )
        self.bg_fit_canvas_check.toggled.connect(self._on_background_changed)

        self.bg_x_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.bg_y_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.bg_w_spin = self._make_inch_spin(1.0, 300.0, 48.0)
        self.bg_h_spin = self._make_inch_spin(1.0, 300.0, 48.0)
        for spin in (self.bg_x_spin, self.bg_y_spin, self.bg_w_spin, self.bg_h_spin):
            spin.valueChanged.connect(self._on_background_changed)

        self.bg_yardage_mode_combo = QComboBox()
        self.bg_yardage_mode_combo.setToolTip(
            "Choose whether this background counts as a whole fabric piece in Yardage & Cutting "
            "(for appliqué/negative space) or acts as a visual backdrop only"
        )
        for mode in BACKGROUND_YARDAGE_MODES:
            self.bg_yardage_mode_combo.addItem(BACKGROUND_YARDAGE_MODE_LABELS[mode], mode)
        self.bg_yardage_mode_combo.currentIndexChanged.connect(self._on_background_changed)

        form.addRow("Fill:", self.bg_fabric_btn)
        form.addRow("", self.bg_fit_canvas_check)
        form.addRow("Position X:", self.bg_x_spin)
        form.addRow("Position Y:", self.bg_y_spin)
        form.addRow("Width:", self.bg_w_spin)
        form.addRow("Height:", self.bg_h_spin)
        form.addRow("Yardage:", self.bg_yardage_mode_combo)

        bg_page = QWidget()
        bg_layout = QVBoxLayout(bg_page)
        bg_layout.setContentsMargins(0, 0, 0, 0)
        bg_layout.addWidget(self.background_section)
        bg_layout.addStretch(1)
        self.type_stack.addWidget(bg_page)

    def _sync_background_enabled_fields(self) -> None:
        custom = not self.bg_fit_canvas_check.isChecked()
        reason = "Uncheck 'Fit to Quilt Canvas' to customize bounds"
        for field in (self.bg_x_spin, self.bg_y_spin, self.bg_w_spin, self.bg_h_spin):
            sync_form_row_enabled(self._bg_form, field, custom, disabled_reason=reason)

    def _on_pick_background_fabric_clicked(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self.background_fabric_pick_requested.emit(self._current_layer_id)

    def _on_background_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self._sync_background_enabled_fields()
        mode = str(self.bg_yardage_mode_combo.currentData() or "whole_piece")
        self.background_properties_changed.emit(
            self._current_layer_id,
            self.bg_fit_canvas_check.isChecked(),
            self.bg_x_spin.inches(),
            self.bg_y_spin.inches(),
            self.bg_w_spin.inches(),
            self.bg_h_spin.inches(),
            mode,
        )
