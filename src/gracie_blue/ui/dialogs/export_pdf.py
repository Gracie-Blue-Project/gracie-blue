from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    FPPLayer,
    QuiltDocument,
)
from gracie_blue.storage.export import (
    PdfPageSizeName,
    compute_tile_grid,
)


class ExportPdfDialog(QDialog):
    """Configuration dialog for 1:1 Tiled Printable PDF export (Full Quilt or FPP)."""

    def __init__(
        self,
        document: QuiltDocument,
        *,
        default_fpp_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self.setWindowTitle("Export 1:1 Tiled Printable PDF")
        self.setMinimumWidth(400)

        has_fpp = any(
            isinstance(layer, FPPLayer) and len(layer.sections) > 0
            for layer in document.layers
        )

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Full Quilt Pattern (1:1 Actual Size)", False)
        self.mode_combo.addItem("FPP Paper-Piecing Templates (1:1 Actual Size)", True)
        if default_fpp_mode and has_fpp:
            self.mode_combo.setCurrentIndex(1)
        if not has_fpp:
            self.mode_combo.model().item(1).setEnabled(False)  # type: ignore[union-attr]

        self.page_size_combo = QComboBox()
        self.page_size_combo.addItem('US Letter (8.5" × 11")', "letter")
        self.page_size_combo.addItem("A4 (210mm × 297mm)", "a4")

        self.mirror_fpp_check = QCheckBox("Mirror FPP templates (standard paper piecing)")
        self.mirror_fpp_check.setChecked(True)

        self.tint_fills_check = QCheckBox("Include light fabric color tints on FPP sheets")
        self.tint_fills_check.setChecked(True)

        self.assembly_guide_check = QCheckBox(
            "Include FPP Assembly Key && Step-by-Step Joining Instructions"
        )
        self.assembly_guide_check.setChecked(True)
        self.assembly_guide_check.setToolTip(
            "Prepend an unmirrored Assembly Key diagram and row-by-row joining instructions"
        )

        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0.25, 1.5)
        self.margin_spin.setDecimals(2)
        self.margin_spin.setSingleStep(0.125)
        self.margin_spin.setSuffix('"')
        self.margin_spin.setValue(0.5)

        self.overlap_spin = QDoubleSpinBox()
        self.overlap_spin.setRange(0.0, 1.0)
        self.overlap_spin.setDecimals(2)
        self.overlap_spin.setSingleStep(0.125)
        self.overlap_spin.setSuffix('"')
        self.overlap_spin.setValue(0.25)

        self.preview_label = QLabel()
        self.preview_label.setStyleSheet("color: #1D4ED8; font-weight: bold;")

        form = QFormLayout()
        form.addRow("Export Mode:", self.mode_combo)
        form.addRow("Paper Size:", self.page_size_combo)
        form.addRow("Page Margin:", self.margin_spin)
        form.addRow("Tile Overlap:", self.overlap_spin)
        form.addRow("", self.mirror_fpp_check)
        form.addRow("", self.tint_fills_check)
        form.addRow("", self.assembly_guide_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.preview_label)
        layout.addWidget(buttons)

        self.mode_combo.currentIndexChanged.connect(self._update_preview)
        self.page_size_combo.currentIndexChanged.connect(self._update_preview)
        self.margin_spin.valueChanged.connect(self._update_preview)
        self.overlap_spin.valueChanged.connect(self._update_preview)
        self._update_preview()

    def _update_preview(self) -> None:
        is_fpp = bool(self.mode_combo.currentData())
        self.mirror_fpp_check.setEnabled(is_fpp)
        self.tint_fills_check.setEnabled(is_fpp)
        self.assembly_guide_check.setEnabled(is_fpp)
        page_size: PdfPageSizeName = self.page_size_combo.currentData()
        margin = self.margin_spin.value()
        overlap = self.overlap_spin.value()

        if is_fpp:
            total = 0
            sa = self._document.seam_allowance_in
            for layer in self._document.layers:
                if isinstance(layer, FPPLayer) and layer.visible:
                    for sec in layer.sections:
                        cols, rows, *_ = compute_tile_grid(
                            sec.width_in + 2.0 * sa,
                            sec.height_in + 2.0 * sa,
                            page_size=page_size,
                            margin_in=margin,
                            overlap_in=overlap,
                        )
                        total += cols * rows
            self.preview_label.setText(f"Estimated output: {total} FPP template page(s)")
        else:
            cols, rows, *_ = compute_tile_grid(
                self._document.width_in,
                self._document.height_in,
                page_size=page_size,
                margin_in=margin,
                overlap_in=overlap,
            )
            self.preview_label.setText(
                f"Estimated output: {cols * rows} tiled page(s) ({cols} cols × {rows} rows)"
            )

    def build_config(self) -> dict[str, object]:
        return {
            "fpp_mode": bool(self.mode_combo.currentData()),
            "page_size": self.page_size_combo.currentData(),
            "margin_in": self.margin_spin.value(),
            "overlap_in": self.overlap_spin.value(),
            "mirror_fpp": self.mirror_fpp_check.isChecked(),
            "include_color_fills": self.tint_fills_check.isChecked(),
            "include_assembly_guide": self.assembly_guide_check.isChecked(),
        }
