"""Interactive multi-page PDF pattern picker dialog powered by PySide6.QtPdf."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.storage.pdf_import import (
    PdfPageSpec,
    inspect_pdf_pages,
    render_pdf_page_to_png,
    render_pdf_page_to_qimage,
)
from gracie_blue.ui.designer_common import fit_dialog_to_screen
from gracie_blue.ui.theme import resolve_parent_palette


class PdfPagePickerDialog(QDialog):
    """Choose a page, render DPI, and optional 1:1 physical page placement for a PDF."""

    def __init__(
        self,
        pdf_path: Path | str,
        *,
        default_dpi: int = 250,
        show_true_scale_option: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._pdf_path = Path(pdf_path)
        self._pages: list[PdfPageSpec] = inspect_pdf_pages(self._pdf_path)
        self.setWindowTitle(f"Import PDF Pattern — {self._pdf_path.name}")
        fit_dialog_to_screen(self, 700, 500)
        pal = resolve_parent_palette(parent)

        self.page_list = QListWidget()
        self.page_list.setMinimumWidth(200)
        self.page_list.setMaximumWidth(260)
        for spec in self._pages:
            item = QListWidgetItem(
                f"Page {spec.label} — {spec.width_in:.2f}\" × {spec.height_in:.2f}\""
            )
            item.setData(Qt.ItemDataRole.UserRole, spec.page_index)
            self.page_list.addItem(item)
        self.page_list.currentRowChanged.connect(self._update_preview)

        self.preview_label = QLabel("Loading preview…")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumSize(280, 260)
        self.preview_label.setStyleSheet(
            f"background: {pal.surface_bg}; border: 1px solid {pal.border}; border-radius: 4px;"
        )

        body = QHBoxLayout()
        body.addWidget(self.page_list)
        body.addWidget(self.preview_label, 1)

        opts = QHBoxLayout()
        opts.addWidget(QLabel("Render DPI:"))
        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 600)
        self.dpi_spin.setValue(int(default_dpi))
        self.dpi_spin.setSuffix(" dpi")
        opts.addWidget(self.dpi_spin)

        self.true_scale_check = QCheckBox("Place at 1:1 physical page scale")
        self.true_scale_check.setChecked(show_true_scale_option)
        self.true_scale_check.setVisible(show_true_scale_option)
        opts.addWidget(self.true_scale_check)
        opts.addStretch(1)

        self.meta_label = QLabel("")
        self.meta_label.setStyleSheet(f"color: {pal.text_secondary};")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addLayout(body, 1)
        root.addLayout(opts)
        root.addWidget(self.meta_label)
        root.addWidget(buttons)

        if self._pages:
            self.page_list.setCurrentRow(0)

    @property
    def pages(self) -> list[PdfPageSpec]:
        return list(self._pages)

    @property
    def selected_page_index(self) -> int:
        row = self.page_list.currentRow()
        if 0 <= row < len(self._pages):
            return self._pages[row].page_index
        return 0

    @property
    def selected_dpi(self) -> int:
        return int(self.dpi_spin.value())

    @property
    def use_true_scale(self) -> bool:
        return bool(self.true_scale_check.isChecked())

    def _update_preview(self, row: int) -> None:
        if not (0 <= row < len(self._pages)):
            return
        spec = self._pages[row]
        self.meta_label.setText(
            f"Page {spec.label} of {len(self._pages)} — "
            f'{spec.width_in:.2f}" × {spec.height_in:.2f}" '
            f"({spec.width_pt:.0f} × {spec.height_pt:.0f} pt)"
        )
        try:
            qimg, _, _ = render_pdf_page_to_qimage(
                self._pdf_path, spec.page_index, dpi=72, max_dim_px=520
            )
            pm = QPixmap.fromImage(qimg)
            scaled = pm.scaled(
                max(240, self.preview_label.width() - 12),
                max(220, self.preview_label.height() - 12),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.preview_label.setPixmap(scaled)
        except Exception as exc:
            self.preview_label.setText(f"Preview unavailable: {exc}")

    def render_selected_page(self, out_dir: Path | None = None) -> tuple[Path, float, float]:
        """Render the chosen page to PNG and return ``(png_path, width_in, height_in)``."""
        out_path: Path | None = None
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)
            stem = self._pdf_path.stem
            pnum = self.selected_page_index + 1
            out_path = out_dir / f"{stem}_p{pnum}_{self.selected_dpi}dpi.png"
        return render_pdf_page_to_png(
            self._pdf_path,
            self.selected_page_index,
            dpi=self.selected_dpi,
            out_png_path=out_path,
        )


def prompt_pdf_reference(
    pdf_path: Path | str,
    *,
    show_true_scale_option: bool = True,
    default_dpi: int = 250,
    parent: QWidget | None = None,
) -> tuple[Path, float, float, bool] | None:
    """Open ``PdfPagePickerDialog`` and return ``(png_path, width_in, height_in, true_scale)``."""
    dlg = PdfPagePickerDialog(
        pdf_path,
        default_dpi=default_dpi,
        show_true_scale_option=show_true_scale_option,
        parent=parent,
    )
    if dlg.exec() != PdfPagePickerDialog.DialogCode.Accepted:
        return None
    png_path, width_in, height_in = dlg.render_selected_page()
    return png_path, width_in, height_in, dlg.use_true_scale
