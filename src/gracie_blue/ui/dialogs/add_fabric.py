from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    Fabric,
)
from gracie_blue.ui.textures import average_image_hex

IMAGE_FILE_FILTER = (
    "Fabric Swatch Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;All Files (*)"
)
REFERENCE_FILE_FILTER = (
    "Images & PDF Patterns (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.pdf);;"
    "PDF Files (*.pdf);;"
    "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;"
    "All Files (*)"
)


class AddFabricDialog(QDialog):
    """Modal dialog for adding a solid or image-textured fabric swatch to library.db."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Fabric Swatch")
        self.setMinimumWidth(420)

        self._color_hex: str = "#5A7EA6"

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. Liberty Floral Blue")

        self.manufacturer_edit = QLineEdit()
        self.manufacturer_edit.setPlaceholderText("Optional (e.g. Robert Kaufman, Moda)")

        # Color picker row
        self.color_preview = QLabel()
        self.color_preview.setFixedSize(28, 22)
        self.color_hex_label = QLabel(self._color_hex)
        self.color_pick_btn = QPushButton("Choose Color...")
        self.color_pick_btn.clicked.connect(self._on_pick_color)
        color_row = QHBoxLayout()
        color_row.addWidget(self.color_preview)
        color_row.addWidget(self.color_hex_label)
        color_row.addStretch(1)
        color_row.addWidget(self.color_pick_btn)

        # Swatch image picker row
        self.image_path_edit = QLineEdit()
        self.image_path_edit.setPlaceholderText("Optional image file for tiled texture")
        self.browse_image_btn = QPushButton("Browse...")
        self.browse_image_btn.clicked.connect(self._on_browse_image)
        self.clear_image_btn = QPushButton("Clear")
        self.clear_image_btn.clicked.connect(lambda: self.image_path_edit.clear())
        image_row = QHBoxLayout()
        image_row.addWidget(self.image_path_edit, 1)
        image_row.addWidget(self.browse_image_btn)
        image_row.addWidget(self.clear_image_btn)

        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.25, 48.0)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setSingleStep(0.5)
        self.scale_spin.setSuffix(" in")
        self.scale_spin.setValue(4.0)

        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(10.0, 120.0)
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" in")
        self.width_spin.setValue(42.0)

        form = QFormLayout()
        form.addRow("Fabric Name:", self.name_edit)
        form.addRow("Manufacturer:", self.manufacturer_edit)
        form.addRow("Fallback Color:", color_row)
        form.addRow("Swatch Image:", image_row)
        form.addRow("Repeat Scale:", self.scale_spin)
        form.addRow("Fabric Width (WOF):", self.width_spin)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.name_edit.textChanged.connect(self._update_ok_state)
        self._update_color_preview()
        self._update_ok_state()

    def set_color_hex(self, color_hex: str) -> None:
        if QColor(color_hex).isValid():
            self._color_hex = QColor(color_hex).name().upper()
            self._update_color_preview()

    def _update_color_preview(self) -> None:
        self.color_preview.setStyleSheet(
            f"background-color: {self._color_hex}; border: 1px solid #3A3D40; border-radius: 3px;"
        )
        self.color_hex_label.setText(self._color_hex)

    def _update_ok_state(self) -> None:
        if self._ok_btn is not None:
            self._ok_btn.setEnabled(bool(self.name_edit.text().strip()))

    def _on_pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._color_hex), self, "Select Fabric Color")
        if chosen.isValid():
            self.set_color_hex(chosen.name())

    def _on_browse_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select Fabric Swatch Image",
            "",
            IMAGE_FILE_FILTER,
        )
        if not selected:
            return
        self.image_path_edit.setText(selected)
        if not self.name_edit.text().strip():
            self.name_edit.setText(Path(selected).stem.replace("_", " ").replace("-", " ").title())
        sampled = average_image_hex(selected)
        if sampled is not None:
            self.set_color_hex(sampled)

    def build_fabric(self) -> Fabric:
        image_text = self.image_path_edit.text().strip() or None
        manufacturer = self.manufacturer_edit.text().strip() or None
        return Fabric(
            name=self.name_edit.text().strip(),
            manufacturer=manufacturer,
            color_hex=self._color_hex,
            image_path=image_text,
            swatch_scale_in=self.scale_spin.value(),
            width_in=self.width_spin.value(),
        )
