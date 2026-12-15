from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric
from gracie_blue.operations.photo_quilt import (
    FPPSectionMode,
    MosaicCellStyle,
    PhotoFitMode,
    PhotoFPPResult,
    PhotoMosaicResult,
    generate_photo_fpp_pattern,
    generate_photo_mosaic_quilt,
)
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER
from gracie_blue.ui.theme import resolve_parent_palette


def _pil_to_qpixmap(img: Image.Image) -> QPixmap:
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


class PhotoToQuiltDialog(QDialog):
    """Unified Photo-to-Quilt Studio: Stage 1 Mosaic/HST Quilt & Stage 2 Zero-Y-Seam BSP FPP."""

    def __init__(
        self,
        *,
        library_fabrics: list[Fabric],
        stash_ids: set[int] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._library_fabrics = list(library_fabrics)
        self._stash_ids = set(stash_ids or ())
        self._photo_path: str = ""
        self._mosaic_result: PhotoMosaicResult | None = None
        self._fpp_result: PhotoFPPResult | None = None
        self._action_choice: str = ""

        pal = resolve_parent_palette(parent)
        self.setWindowTitle("Photo-to-Quilt Studio — Mosaic & Geometric FPP")
        self.resize(940, 640)

        # ---- Top Photo Picker Row ----
        top_row = QHBoxLayout()
        self.load_photo_btn = QPushButton("Load Photo…")
        self.load_photo_btn.setToolTip("Select a photograph or artwork to convert")
        self.load_photo_btn.clicked.connect(self._on_browse_photo)
        self.photo_path_label = QLabel("No photo selected")
        self.photo_path_label.setProperty("role", "muted")
        self.photo_path_label.setStyleSheet(f"color: {pal.text_secondary};")
        self.generate_btn = QPushButton("Generate Preview")
        self.generate_btn.setProperty("primary", True)
        self.generate_btn.setEnabled(False)
        self.generate_btn.setToolTip("Recompute mosaic quilt or geometric FPP preview")
        self.generate_btn.clicked.connect(self.generate_preview)
        top_row.addWidget(self.load_photo_btn)
        top_row.addWidget(self.photo_path_label, 1)
        top_row.addWidget(self.generate_btn)

        # ---- Left Controls Column ----
        left_panel = QWidget()
        left_panel.setMinimumWidth(345)
        left_panel.setMaximumWidth(390)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(8)

        # Shared Fabric & Photo Settings
        shared_group = QGroupBox("Fabric Pool && Photo Framing")
        shared_form = QFormLayout(shared_group)
        self.name_edit = QLineEdit("Photo Quilt")
        self.pool_combo = QComboBox()
        self.pool_combo.addItem("Solids & Blenders (Library)", "solids")
        self.pool_combo.addItem("My Personal Stash Only", "stash")
        self.pool_combo.addItem("Full Fabric Library", "all")
        self.max_fabrics_spin = QSpinBox()
        self.max_fabrics_spin.setRange(2, 28)
        self.max_fabrics_spin.setValue(12)
        self.fit_mode_combo = QComboBox()
        self.fit_mode_combo.addItem("Center Crop (Preserve Aspect)", "crop")
        self.fit_mode_combo.addItem("Fit Entire Image", "fit")
        self.match_value_check = QCheckBox("Match by Value (Monochrome / Portrait)")
        self.match_value_check.setToolTip(
            "Match tonal light/dark values instead of hue — great for dramatic portrait quilts"
        )
        shared_form.addRow("Title:", self.name_edit)
        shared_form.addRow("Fabric Pool:", self.pool_combo)
        shared_form.addRow("Max Fabrics:", self.max_fabrics_spin)
        shared_form.addRow("Framing:", self.fit_mode_combo)
        shared_form.addRow("", self.match_value_check)
        left_layout.addWidget(shared_group)

        # Mode Tabs: 0 = Mosaic Quilt, 1 = Geometric FPP Pattern
        self.mode_tabs = QTabWidget()

        # Tab 0: Stage 1 — Mosaic / Postage-Stamp & HST Quilt
        mosaic_tab = QWidget()
        mosaic_form = QFormLayout(mosaic_tab)
        self.mosaic_cols_spin = QSpinBox()
        self.mosaic_cols_spin.setRange(6, 72)
        self.mosaic_cols_spin.setValue(24)
        self.mosaic_rows_spin = QSpinBox()
        self.mosaic_rows_spin.setRange(6, 72)
        self.mosaic_rows_spin.setValue(24)
        self.mosaic_cell_spin = QDoubleSpinBox()
        self.mosaic_cell_spin.setRange(0.5, 12.0)
        self.mosaic_cell_spin.setDecimals(2)
        self.mosaic_cell_spin.setSingleStep(0.5)
        self.mosaic_cell_spin.setSuffix('"')
        self.mosaic_cell_spin.setValue(2.0)
        self.mosaic_style_combo = QComboBox()
        self.mosaic_style_combo.addItem("Solid Squares (Postage Stamp)", "square")
        self.mosaic_style_combo.addItem("Squares + Half-Square Triangles", "hst")
        self.mosaic_style_combo.currentIndexChanged.connect(self._sync_mosaic_style_ui)
        self.mosaic_dither_check = QCheckBox("Error-Diffusion Dithering (Squares)")
        self.mosaic_dither_check.setToolTip(
            "Blend transitions across limited fabric palettes using Floyd-Steinberg dithering"
        )
        mosaic_form.addRow("Grid Columns:", self.mosaic_cols_spin)
        mosaic_form.addRow("Grid Rows:", self.mosaic_rows_spin)
        mosaic_form.addRow("Square Size:", self.mosaic_cell_spin)
        mosaic_form.addRow("Piece Style:", self.mosaic_style_combo)
        mosaic_form.addRow("", self.mosaic_dither_check)
        self.mode_tabs.addTab(mosaic_tab, "Mosaic Quilt")

        # Tab 1: Stage 2 — Zero-Y-Seam BSP Photo-to-FPP (Organic Non-Grid OR Regular Grid)
        fpp_tab = QWidget()
        fpp_form = QFormLayout(fpp_tab)
        self.fpp_width_spin = QDoubleSpinBox()
        self.fpp_width_spin.setRange(4.0, 120.0)
        self.fpp_width_spin.setDecimals(1)
        self.fpp_width_spin.setSuffix('"')
        self.fpp_width_spin.setValue(24.0)
        self.fpp_height_spin = QDoubleSpinBox()
        self.fpp_height_spin.setRange(4.0, 120.0)
        self.fpp_height_spin.setDecimals(1)
        self.fpp_height_spin.setSuffix('"')
        self.fpp_height_spin.setValue(24.0)

        self.fpp_section_mode_combo = QComboBox()
        self.fpp_section_mode_combo.addItem("Organic Shapes (No Grid — Auto-Angles)", "organic")
        self.fpp_section_mode_combo.addItem("Regular Grid (Cols × Rows)", "grid")
        self.fpp_section_mode_combo.setToolTip(
            "Organic mode creates natural angled polygonal sections following the photo's edges; "
            "Grid mode slices into regular rectangular subsections"
        )
        self.fpp_section_mode_combo.currentIndexChanged.connect(self._sync_fpp_section_mode_ui)

        self.fpp_target_sections_spin = QSpinBox()
        self.fpp_target_sections_spin.setRange(2, 64)
        self.fpp_target_sections_spin.setValue(12)
        self.fpp_target_sections_spin.setToolTip(
            "Target number of organic odd-shaped sections (up to 64); detail concentrates where "
            "the photo has the most contrast"
        )

        self.fpp_layout_combo = QComboBox()
        for lbl, dims in (
            ("1 Section (1×1)", (1, 1)),
            ("2 Sections: Left & Right (2×1)", (2, 1)),
            ("2 Sections: Top & Bottom (1×2)", (1, 2)),
            ("4 Quadrants (2×2)", (2, 2)),
            ("9 Sections (3×3)", (3, 3)),
            ("16 Sections (4×4)", (4, 4)),
            ("25 Sections (5×5)", (5, 5)),
            ("36 Sections (6×6)", (6, 6)),
            ("64 Sections (8×8)", (8, 8)),
        ):
            self.fpp_layout_combo.addItem(lbl, dims)
        self.fpp_layout_combo.setCurrentIndex(3)  # 4 Quadrants (2x2)
        self.fpp_layout_combo.currentIndexChanged.connect(self._on_fpp_preset_changed)

        sec_grid_widget = QWidget()
        sec_grid_row = QHBoxLayout(sec_grid_widget)
        sec_grid_row.setContentsMargins(0, 0, 0, 0)
        self.fpp_sec_cols_spin = QSpinBox()
        self.fpp_sec_cols_spin.setRange(1, 8)
        self.fpp_sec_cols_spin.setValue(2)
        self.fpp_sec_cols_spin.setToolTip("Number of FPP subsection columns (up to 8)")
        self.fpp_sec_rows_spin = QSpinBox()
        self.fpp_sec_rows_spin.setRange(1, 8)
        self.fpp_sec_rows_spin.setValue(2)
        self.fpp_sec_rows_spin.setToolTip("Number of FPP subsection rows (up to 8)")
        sec_grid_row.addWidget(self.fpp_sec_cols_spin)
        sec_grid_row.addWidget(QLabel("×"))
        sec_grid_row.addWidget(self.fpp_sec_rows_spin)
        sec_grid_row.addStretch(1)
        self._fpp_grid_widget = sec_grid_widget

        self.fpp_min_piece_spin = QDoubleSpinBox()
        self.fpp_min_piece_spin.setRange(0.35, 3.0)
        self.fpp_min_piece_spin.setDecimals(2)
        self.fpp_min_piece_spin.setSingleStep(0.125)
        self.fpp_min_piece_spin.setSuffix('"')
        self.fpp_min_piece_spin.setValue(0.75)
        self.fpp_min_piece_spin.setToolTip(
            "Smallest physically sewable piece size — prevents impossible slivers"
        )

        self.fpp_auto_pieces_check = QCheckBox("Auto-Split All Sewable Pieces")
        self.fpp_auto_pieces_check.setChecked(True)
        self.fpp_auto_pieces_check.setToolTip(
            "Split each section as far as color detail and Minimum Piece Size allow"
        )
        self.fpp_auto_pieces_check.toggled.connect(self._on_fpp_auto_toggled)

        self.fpp_pieces_spin = QSpinBox()
        self.fpp_pieces_spin.setRange(2, 64)
        self.fpp_pieces_spin.setValue(16)
        self.fpp_pieces_spin.setEnabled(False)
        self.fpp_pieces_spin.setToolTip("Optional cap on maximum pieces per subsection")

        fpp_note = QLabel(
            "Organic mode follows the photo's real angles with zero Y-seams, true angled 1/4\" "
            "seam allowances, and tree-ordered joining instructions."
        )
        fpp_note.setWordWrap(True)
        fpp_note.setProperty("role", "muted")
        fpp_note.setStyleSheet(f"color: {pal.text_secondary};")
        self._fpp_form = fpp_form
        fpp_form.addRow("Finished Width:", self.fpp_width_spin)
        fpp_form.addRow("Finished Height:", self.fpp_height_spin)
        fpp_form.addRow("Section Style:", self.fpp_section_mode_combo)
        fpp_form.addRow("Target Sections:", self.fpp_target_sections_spin)
        fpp_form.addRow("Grid Preset:", self.fpp_layout_combo)
        fpp_form.addRow("Grid Cols × Rows:", self._fpp_grid_widget)
        fpp_form.addRow("Min Piece Size:", self.fpp_min_piece_spin)
        fpp_form.addRow("", self.fpp_auto_pieces_check)
        fpp_form.addRow("Max Pcs / Sec:", self.fpp_pieces_spin)
        fpp_form.addRow(fpp_note)
        self.mode_tabs.addTab(fpp_tab, "Geometric FPP")
        self._sync_fpp_section_mode_ui()

        left_layout.addWidget(self.mode_tabs)
        left_layout.addStretch(1)

        # ---- Right Side-by-Side Preview Area ----
        preview_area = QWidget()
        prev_layout = QVBoxLayout(preview_area)
        prev_layout.setContentsMargins(0, 0, 0, 0)
        prev_layout.setSpacing(6)

        img_row = QHBoxLayout()
        orig_box = QGroupBox("Original Photo")
        orig_l = QVBoxLayout(orig_box)
        self.orig_preview_label = QLabel("Load a photo to begin")
        self.orig_preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.orig_preview_label.setMinimumSize(250, 320)
        orig_l.addWidget(self.orig_preview_label)

        out_box = QGroupBox("Generated Quilt / FPP Preview")
        out_l = QVBoxLayout(out_box)
        self.result_preview_label = QLabel("Preview will appear here")
        self.result_preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_preview_label.setMinimumSize(250, 320)
        out_l.addWidget(self.result_preview_label)

        img_row.addWidget(orig_box, 1)
        img_row.addWidget(out_box, 1)
        prev_layout.addLayout(img_row, 1)

        self.summary_label = QLabel("Choose a photo and click Generate Preview.")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            f"background: {pal.surface_bg}; color: {pal.text_primary}; "
            f"border: 1px solid {pal.border}; padding: 8px; border-radius: 4px;"
        )
        prev_layout.addWidget(self.summary_label)

        body = QHBoxLayout()
        body.addWidget(left_panel)
        body.addWidget(preview_area, 1)

        # ---- Bottom Action Buttons ----
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.create_quilt_btn = QPushButton("Create Mosaic Quilt")
        self.create_quilt_btn.setProperty("primary", True)
        self.create_quilt_btn.setEnabled(False)
        self.create_quilt_btn.clicked.connect(lambda: self._finish_with("create_quilt"))

        self.open_fpp_designer_btn = QPushButton("Open in FPP Designer…")
        self.open_fpp_designer_btn.setEnabled(False)
        self.open_fpp_designer_btn.clicked.connect(lambda: self._finish_with("open_fpp_designer"))

        self.export_fpp_pdf_btn = QPushButton("Export FPP PDF…")
        self.export_fpp_pdf_btn.setEnabled(False)
        self.export_fpp_pdf_btn.setToolTip(
            "Export Assembly Key + Step-by-Step Joining Instructions + 1:1 Tiled Mirrored Sections"
        )
        self.export_fpp_pdf_btn.clicked.connect(self._on_export_fpp_pdf)

        self.save_fpp_btn = QPushButton("Save to FPP Library")
        self.save_fpp_btn.setEnabled(False)
        self.save_fpp_btn.clicked.connect(lambda: self._finish_with("save_fpp"))

        self.place_fpp_btn = QPushButton("Save && Place on Quilt")
        self.place_fpp_btn.setProperty("primary", True)
        self.place_fpp_btn.setEnabled(False)
        self.place_fpp_btn.clicked.connect(lambda: self._finish_with("place_fpp"))

        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.clicked.connect(self.reject)

        btn_row.addWidget(self.create_quilt_btn)
        btn_row.addWidget(self.export_fpp_pdf_btn)
        btn_row.addWidget(self.open_fpp_designer_btn)
        btn_row.addWidget(self.save_fpp_btn)
        btn_row.addWidget(self.place_fpp_btn)
        btn_row.addWidget(self.cancel_btn)

        root = QVBoxLayout(self)
        root.addLayout(top_row)
        root.addLayout(body, 1)
        root.addLayout(btn_row)
        self.mode_tabs.currentChanged.connect(self._on_mode_changed)
        self._sync_mode_buttons()

    @property
    def photo_path(self) -> str:
        return self._photo_path

    @property
    def mosaic_result(self) -> PhotoMosaicResult | None:
        return self._mosaic_result

    @property
    def fpp_result(self) -> PhotoFPPResult | None:
        return self._fpp_result

    @property
    def action_choice(self) -> str:
        return self._action_choice

    def is_fpp_mode(self) -> bool:
        return self.mode_tabs.currentIndex() == 1

    def _resolved_fabric_pool(self) -> list[Fabric]:
        mode = str(self.pool_combo.currentData() or "solids")
        if mode == "stash":
            owned = [
                f
                for f in self._library_fabrics
                if f.source_library_id is not None and f.source_library_id in self._stash_ids
            ]
            if owned:
                return owned
        elif mode == "solids":
            solids = [f for f in self._library_fabrics if f.fabric_type in ("solid", "blender")]
            if solids:
                return solids
        return list(self._library_fabrics)

    def _on_browse_photo(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Source Photo", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.load_photo(selected)

    def load_photo(self, path: str) -> bool:
        p = Path(path)
        if not p.is_file():
            return False
        self._photo_path = str(p)
        self.photo_path_label.setText(p.name)
        if self.name_edit.text().strip() in ("", "Photo Quilt"):
            self.name_edit.setText(p.stem.replace("_", " ").replace("-", " ").title())
        pix = QPixmap(str(p))
        if not pix.isNull():
            scaled = pix.scaled(
                280,
                340,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.orig_preview_label.setPixmap(scaled)
        self.generate_btn.setEnabled(True)
        self.generate_preview()
        return True

    def _on_mode_changed(self) -> None:
        self._sync_mode_buttons()
        if self._photo_path:
            self.generate_preview()

    def _sync_fpp_section_mode_ui(self) -> None:
        is_organic = self.fpp_section_mode_combo.currentData() == "organic"
        self._fpp_form.setRowVisible(self.fpp_target_sections_spin, is_organic)
        self._fpp_form.setRowVisible(self.fpp_layout_combo, not is_organic)
        self._fpp_form.setRowVisible(self._fpp_grid_widget, not is_organic)

    def _on_fpp_preset_changed(self) -> None:
        dims = self.fpp_layout_combo.currentData()
        if isinstance(dims, tuple) and len(dims) == 2:
            self.fpp_sec_cols_spin.setValue(int(dims[0]))
            self.fpp_sec_rows_spin.setValue(int(dims[1]))

    def _sync_mosaic_style_ui(self) -> None:
        is_squares = self.mosaic_style_combo.currentData() == "square"
        self.mosaic_dither_check.setEnabled(is_squares)
        self.mosaic_dither_check.setToolTip(
            "Blend transitions across limited fabric palettes using Floyd-Steinberg dithering"
            if is_squares
            else "Error-diffusion dithering only applies to Solid Squares piece style"
        )

    def _on_fpp_auto_toggled(self, checked: bool) -> None:
        self.fpp_pieces_spin.setEnabled(not checked)
        lbl = self._fpp_form.labelForField(self.fpp_pieces_spin)
        if lbl is not None:
            lbl.setEnabled(not checked)

    def _sync_mode_buttons(self) -> None:
        fpp_mode = self.is_fpp_mode()
        self.create_quilt_btn.setVisible(not fpp_mode)
        self.export_fpp_pdf_btn.setVisible(fpp_mode)
        self.open_fpp_designer_btn.setVisible(fpp_mode)
        self.save_fpp_btn.setVisible(fpp_mode)
        self.place_fpp_btn.setVisible(fpp_mode)
        self.create_quilt_btn.setEnabled((not fpp_mode) and self._mosaic_result is not None)
        has_fpp = fpp_mode and self._fpp_result is not None
        self.export_fpp_pdf_btn.setEnabled(has_fpp)
        self.open_fpp_designer_btn.setEnabled(has_fpp)
        self.save_fpp_btn.setEnabled(has_fpp)
        self.place_fpp_btn.setEnabled(has_fpp)

    def generate_preview(self) -> bool:
        if not self._photo_path:
            return False
        pool = self._resolved_fabric_pool()
        if not pool:
            QMessageBox.warning(self, "No Fabrics Available", "Add fabrics to your library first.")
            return False

        fit_mode: PhotoFitMode = self.fit_mode_combo.currentData()
        max_fabs = self.max_fabrics_spin.value()
        by_val = self.match_value_check.isChecked()
        title = self.name_edit.text().strip() or "Photo Quilt"
        stash_fallback = (
            self.pool_combo.currentData() == "stash" and not self._stash_ids
        )
        stash_note = " (Stash empty — using library)" if stash_fallback else ""

        if not self.is_fpp_mode():
            style: MosaicCellStyle = self.mosaic_style_combo.currentData()
            res = generate_photo_mosaic_quilt(
                self._photo_path,
                pool,
                name=title,
                cols=self.mosaic_cols_spin.value(),
                rows=self.mosaic_rows_spin.value(),
                cell_size_in=self.mosaic_cell_spin.value(),
                max_fabrics=max_fabs,
                cell_style=style,
                dither=self.mosaic_dither_check.isChecked(),
                match_by_value=by_val,
                fit_mode=fit_mode,
            )
            self._mosaic_result = res
            pix = _pil_to_qpixmap(res.preview_image).scaled(
                280,
                340,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.result_preview_label.setPixmap(pix)
            hst_part = (
                f" ({res.hst_cell_count} HSTs, {res.square_cell_count} squares)"
                if style == "hst"
                else ""
            )
            self.summary_label.setText(
                f'<b>Mosaic Quilt Ready:</b> {res.cols}×{res.rows} cells{hst_part}  |  '
                f'Finished {res.document.width_in:g}" × {res.document.height_in:g}"  |  '
                f"{len(res.selected_fabrics)} fabric(s){stash_note}"
            )
        else:
            sec_mode: FPPSectionMode = self.fpp_section_mode_combo.currentData()
            pcs_cap = (
                None if self.fpp_auto_pieces_check.isChecked() else self.fpp_pieces_spin.value()
            )
            res_fpp = generate_photo_fpp_pattern(
                self._photo_path,
                pool,
                name=title,
                width_in=self.fpp_width_spin.value(),
                height_in=self.fpp_height_spin.value(),
                section_mode=sec_mode,
                target_sections=self.fpp_target_sections_spin.value(),
                section_cols=self.fpp_sec_cols_spin.value(),
                section_rows=self.fpp_sec_rows_spin.value(),
                pieces_per_section=pcs_cap,
                min_piece_in=self.fpp_min_piece_spin.value(),
                max_fabrics=max_fabs,
                match_by_value=by_val,
                fit_mode=fit_mode,
            )
            self._fpp_result = res_fpp
            pix = _pil_to_qpixmap(res_fpp.preview_image).scaled(
                280,
                340,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.result_preview_label.setPixmap(pix)
            pat = res_fpp.pattern
            labels = pat.section_labels
            sec_str = (
                ", ".join(labels) if len(labels) <= 8 else f"{labels[0]}–{labels[-1]}"
            )
            valid_badge = "✓ Zero Y-seams" if res_fpp.all_sections_valid else "⚠ Check sections"
            self.summary_label.setText(
                f"<b>Geometric FPP Ready ({valid_badge}):</b> {len(pat.sections)} section(s) "
                f"[{sec_str}], {pat.total_piece_count} piece(s)  |  "
                f'{pat.width_in:g}" × {pat.height_in:g}"  |  '
                f"{len(res_fpp.selected_fabrics)} fabric(s){stash_note}"
            )
        self._sync_mode_buttons()
        return True

    def _on_export_fpp_pdf(self) -> None:
        from gracie_blue.storage.export import export_fpp_pattern_pdf

        if self._fpp_result is None:
            return
        pat = self._fpp_result.pattern
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export FPP Assembly Key, Instructions & Tiled Templates PDF",
            f"{pat.name}_fpp.pdf",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        fab_map = {f.name: f for f in self._library_fabrics}
        pages = export_fpp_pattern_pdf(pat, selected, fabrics_by_name=fab_map)
        if self.isVisible():
            QMessageBox.information(
                self,
                "FPP Pattern PDF Exported",
                f"Exported {pages}-page FPP packet (Assembly Key, Joining Instructions & "
                f"1:1 Tiled Mirrored Templates) to {Path(selected).name}.",
            )

    def _finish_with(self, action: str) -> None:
        self._action_choice = action
        self.accept()
