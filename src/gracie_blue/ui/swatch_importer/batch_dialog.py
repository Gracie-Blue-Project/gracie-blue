from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models.assets import FABRIC_TYPES, Fabric
from gracie_blue.models.stash import STASH_CUT_PRESETS, StashItem
from gracie_blue.storage.swatches import (
    SwatchStore,
    import_fabric_folder,
    import_solids_file,
    read_image_dpi_scale_in,
    split_multi_swatch_image,
)
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER


class BatchImportFabricsDialog(QDialog):
    """Batch import a swatch folder, solids CSV/JSON, or split a multi-swatch flatbed scan."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        initial_folder: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Batch Import Fabrics")
        self.setMinimumWidth(520)

        self.tabs = QTabWidget(self)

        # Tab 1: Folder of images
        folder_tab = QWidget()
        fform = QFormLayout(folder_tab)
        self.folder_edit = QLineEdit(initial_folder)
        folder_browse = QPushButton("Browse…")
        folder_browse.clicked.connect(self._browse_folder)
        frow = QHBoxLayout()
        frow.addWidget(self.folder_edit, 1)
        frow.addWidget(folder_browse)

        self.folder_mfr_edit = QLineEdit()
        self.folder_coll_edit = QLineEdit()
        self.folder_type_combo = QComboBox()
        for ft in FABRIC_TYPES:
            self.folder_type_combo.addItem(ft.capitalize(), ft)
        self.folder_type_combo.setCurrentIndex(1)  # print
        self.folder_scale_spin = QDoubleSpinBox()
        self.folder_scale_spin.setRange(0.5, 48.0)
        self.folder_scale_spin.setSuffix('"')
        self.folder_scale_spin.setValue(4.0)
        self.folder_wof_spin = QDoubleSpinBox()
        self.folder_wof_spin.setRange(12.0, 120.0)
        self.folder_wof_spin.setSuffix('"')
        self.folder_wof_spin.setValue(42.0)
        self.folder_tags_edit = QLineEdit()
        self.folder_dpi_check = QCheckBox("Auto-scale from scanner DPI metadata")
        self.folder_dpi_check.setChecked(True)
        self.folder_parse_names_check = QCheckBox(
            "Parse brand, collection && SKU from filenames"
        )
        self.folder_parse_names_check.setChecked(True)
        self.folder_trim_check = QCheckBox("Auto-trim vendor borders / scan margins")
        self.folder_level_check = QCheckBox("Level uneven lighting (phone photos)")

        fform.addRow("Image Folder:", frow)
        fform.addRow("Manufacturer:", self.folder_mfr_edit)
        fform.addRow("Collection:", self.folder_coll_edit)
        fform.addRow("Type:", self.folder_type_combo)
        fform.addRow("Fallback Scale:", self.folder_scale_spin)
        fform.addRow("Width (WOF):", self.folder_wof_spin)
        fform.addRow("Tags:", self.folder_tags_edit)
        fform.addRow("", self.folder_dpi_check)
        fform.addRow("", self.folder_parse_names_check)
        fform.addRow("", self.folder_trim_check)
        fform.addRow("", self.folder_level_check)
        self.tabs.addTab(folder_tab, "Swatch Folder")

        # Tab 2: Solids CSV / JSON
        solids_tab = QWidget()
        sform = QFormLayout(solids_tab)
        self.solids_file_edit = QLineEdit()
        solids_browse = QPushButton("Browse…")
        solids_browse.clicked.connect(self._browse_solids)
        srow = QHBoxLayout()
        srow.addWidget(self.solids_file_edit, 1)
        srow.addWidget(solids_browse)

        self.solids_mfr_edit = QLineEdit()
        self.solids_coll_edit = QLineEdit()
        self.solids_wof_spin = QDoubleSpinBox()
        self.solids_wof_spin.setRange(12.0, 120.0)
        self.solids_wof_spin.setSuffix('"')
        self.solids_wof_spin.setValue(42.0)
        sform.addRow("CSV / JSON File:", srow)
        sform.addRow("Default Brand:", self.solids_mfr_edit)
        sform.addRow("Collection:", self.solids_coll_edit)
        sform.addRow("Default WOF:", self.solids_wof_spin)
        self.tabs.addTab(solids_tab, "Solids Color Card (CSV/JSON)")

        # Tab 3: Multi-Swatch Scan Splitter
        split_tab = QWidget()
        spform = QFormLayout(split_tab)
        self.split_file_edit = QLineEdit()
        self.split_file_edit.setPlaceholderText("Select a flatbed scan containing 4–6 swatches…")
        split_browse = QPushButton("Browse…")
        split_browse.clicked.connect(self._browse_split_scan)
        sprow = QHBoxLayout()
        sprow.addWidget(self.split_file_edit, 1)
        sprow.addWidget(split_browse)

        self.split_prefix_edit = QLineEdit("Scanned Swatch")
        self.split_cols_spin = QSpinBox()
        self.split_cols_spin.setRange(1, 6)
        self.split_cols_spin.setValue(2)
        self.split_rows_spin = QSpinBox()
        self.split_rows_spin.setRange(1, 6)
        self.split_rows_spin.setValue(2)
        self.split_margin_spin = QSpinBox()
        self.split_margin_spin.setRange(0, 25)
        self.split_margin_spin.setSuffix("%")
        self.split_margin_spin.setValue(8)
        self.split_mfr_edit = QLineEdit()
        self.split_coll_edit = QLineEdit()
        grid_row = QHBoxLayout()
        grid_row.addWidget(QLabel("Cols:"))
        grid_row.addWidget(self.split_cols_spin)
        grid_row.addWidget(QLabel("Rows:"))
        grid_row.addWidget(self.split_rows_spin)
        grid_row.addWidget(QLabel("Cell Inset:"))
        grid_row.addWidget(self.split_margin_spin)
        spform.addRow("Flatbed Scan:", sprow)
        spform.addRow("Swatch Grid:", grid_row)
        spform.addRow("Name Prefix:", self.split_prefix_edit)
        spform.addRow("Manufacturer:", self.split_mfr_edit)
        spform.addRow("Collection:", self.split_coll_edit)
        self.tabs.addTab(split_tab, "Multi-Swatch Scan Splitter")

        # Shared "Also Add All to Personal Stash" strip
        stash_box = QGroupBox("Also Add All Imported Fabrics to Stash (Optional)")
        stash_row = QHBoxLayout(stash_box)
        self.also_add_stash_check = QCheckBox("Add each fabric:")
        self.batch_stash_preset_combo = QComboBox()
        for label, kind, w_in, l_in in STASH_CUT_PRESETS:
            self.batch_stash_preset_combo.addItem(label, (kind, w_in, l_in))
        self.batch_stash_preset_combo.setCurrentIndex(0)  # Fat Quarter default
        self.batch_stash_bin_edit = QLineEdit()
        self.batch_stash_bin_edit.setPlaceholderText("Bin / Shelf")
        self.batch_stash_preset_combo.setEnabled(False)
        self.batch_stash_bin_edit.setEnabled(False)
        self.also_add_stash_check.toggled.connect(self.batch_stash_preset_combo.setEnabled)
        self.also_add_stash_check.toggled.connect(self.batch_stash_bin_edit.setEnabled)
        stash_row.addWidget(self.also_add_stash_check)
        stash_row.addWidget(self.batch_stash_preset_combo, 1)
        stash_row.addWidget(self.batch_stash_bin_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addWidget(stash_box)
        layout.addWidget(buttons)

    def _browse_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Swatch Folder", "")
        if chosen:
            self.folder_edit.setText(chosen)

    def _browse_solids(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select Solids Color Card (CSV or JSON)",
            "",
            "Color Cards (*.csv *.json);;All Files (*)",
        )
        if chosen:
            self.solids_file_edit.setText(chosen)

    def _browse_split_scan(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select Multi-Swatch Flatbed Scan",
            "",
            IMAGE_FILE_FILTER,
        )
        if chosen:
            self.split_file_edit.setText(chosen)

    def build_batch_stash_item(self, fabric_id: int) -> StashItem | None:
        if not self.also_add_stash_check.isChecked():
            return None
        preset = self.batch_stash_preset_combo.currentData()
        if not isinstance(preset, tuple) or len(preset) != 3:
            return None
        cut_kind, w_in, l_in = preset
        return StashItem(
            fabric_id=fabric_id,
            cut_kind=cut_kind,
            width_in=float(w_in),
            length_in=float(l_in),
            quantity=1,
            location=self.batch_stash_bin_edit.text().strip(),
        )

    def run_import(self, swatch_store: SwatchStore) -> list[Fabric]:
        if self.tabs.currentIndex() == 0:
            folder = self.folder_edit.text().strip()
            if not folder:
                return []
            tags = [t.strip() for t in self.folder_tags_edit.text().split(",") if t.strip()]
            return import_fabric_folder(
                folder,
                swatch_store,
                manufacturer=self.folder_mfr_edit.text().strip() or None,
                collection=self.folder_coll_edit.text().strip() or None,
                fabric_type=str(self.folder_type_combo.currentData() or "print"),
                swatch_scale_in=self.folder_scale_spin.value(),
                width_in=self.folder_wof_spin.value(),
                tags=tags,
                level_lighting=self.folder_level_check.isChecked(),
                auto_dpi_scale=self.folder_dpi_check.isChecked(),
                auto_trim=self.folder_trim_check.isChecked(),
                parse_filenames=self.folder_parse_names_check.isChecked(),
            )
        if self.tabs.currentIndex() == 1:
            file_path = self.solids_file_edit.text().strip()
            if not file_path:
                return []
            return import_solids_file(
                file_path,
                default_manufacturer=self.solids_mfr_edit.text().strip() or None,
                default_collection=self.solids_coll_edit.text().strip() or None,
                default_width_in=self.solids_wof_spin.value(),
            )

        # Tab 3: Multi-Swatch Scan Splitter
        scan_path = Path(self.split_file_edit.text().strip())
        if not scan_path.is_file():
            return []
        cols = self.split_cols_spin.value()
        rows = self.split_rows_spin.value()
        inset = self.split_margin_spin.value() / 100.0
        cw = 1.0 / cols
        ch = 1.0 / rows
        regions: list[tuple[float, float, float, float]] = []
        for r in range(rows):
            for c in range(cols):
                nx = c * cw + cw * inset
                ny = r * ch + ch * inset
                nw = max(0.05, cw * (1.0 - 2.0 * inset))
                nh = max(0.05, ch * (1.0 - 2.0 * inset))
                regions.append((nx, ny, nw, nh))

        prefix = self.split_prefix_edit.text().strip() or scan_path.stem
        mfr = self.split_mfr_edit.text().strip() or None
        coll = self.split_coll_edit.text().strip() or None
        fabrics: list[Fabric] = []
        with Image.open(scan_path) as raw_img:
            cell_px = min(raw_img.width * regions[0][2], raw_img.height * regions[0][3])
            dpi_info = read_image_dpi_scale_in(raw_img, crop_width_px=cell_px)
            scale_in = dpi_info[1] if dpi_info is not None else self.folder_scale_spin.value()
            tiles = split_multi_swatch_image(raw_img, regions, auto_trim=True)

        for idx, tile in enumerate(tiles, start=1):
            ingested = swatch_store.ingest_pil_image(tile)
            fabrics.append(
                Fabric(
                    name=f"{prefix} {idx}",
                    color_hex=ingested.color_hex,
                    manufacturer=mfr,
                    collection=coll,
                    fabric_type="print",
                    image_path=str(ingested.tile_path),
                    thumb_path=str(ingested.thumb_path),
                    swatch_hash=ingested.swatch_hash,
                    swatch_scale_in=scale_in,
                    width_in=self.folder_wof_spin.value(),
                    color_hue=ingested.color_hue,
                    color_value=ingested.color_value,
                )
            )
        return fabrics
