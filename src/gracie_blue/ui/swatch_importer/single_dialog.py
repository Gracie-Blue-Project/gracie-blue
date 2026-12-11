from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QImage,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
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
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models.assets import FABRIC_TYPES, Fabric
from gracie_blue.models.stash import STASH_CUT_PRESETS, StashCutKind, StashItem
from gracie_blue.storage.swatches import (
    SwatchStore,
    analyze_hex_color,
    analyze_image_color,
    auto_trim_swatch_borders,
    parse_swatch_filename_metadata,
    perspective_straighten_image,
    prepare_swatch_image,
    read_image_dpi_scale_in,
    swatch_scale_from_ruler,
    white_balance_by_sample,
)
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER
from gracie_blue.ui.swatch_importer.widgets import (
    SwatchCropCalibratorWidget,
    SwatchTilePreviewWidget,
    _qimage_to_pil,
)


class SwatchImportDialog(QDialog):
    """Studio Fabric Swatch Importer with DPI auto-scale, flatten, WB, paste & stash add."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import / Add Fabric Swatch")
        self.resize(820, 620)
        self.setAcceptDrops(True)

        self._color = QColor("#4A6B8A")
        self._raw_source_image: Image.Image | None = None
        self._source_image: Image.Image | None = None
        self._processed_preview: Image.Image | None = None
        self._wb_sample_rgb: tuple[int, int, int] | None = None
        self._detected_dpi: float | None = None

        # Left column: metadata form
        self.name_edit = QLineEdit("Custom Fabric")
        self.manufacturer_edit = QLineEdit()
        self.manufacturer_edit.setPlaceholderText("e.g. Robert Kaufman, Moda")
        self.collection_edit = QLineEdit()
        self.collection_edit.setPlaceholderText("e.g. Kona Solids, Ruby Star")

        self.type_combo = QComboBox()
        for ftype in FABRIC_TYPES:
            self.type_combo.addItem(ftype.capitalize(), ftype)

        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText("floral, blue, low-volume")

        self.color_button = QPushButton()
        self.color_button.setFixedWidth(96)
        self.color_button.clicked.connect(self._on_pick_color)
        self.color_meta_label = QLabel()
        self.color_meta_label.setStyleSheet("color: #4B5563;")
        color_row = QHBoxLayout()
        color_row.addWidget(self.color_button)
        color_row.addWidget(self.color_meta_label, 1)

        self.image_path_edit = QLineEdit()
        self.image_path_edit.setPlaceholderText("Drop image, Browse…, or Paste (Ctrl+V)")
        self.image_path_edit.textChanged.connect(self._on_image_path_changed)
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._on_browse_image)
        self.paste_clipboard_btn = QPushButton("Paste")
        self.paste_clipboard_btn.setToolTip(
            "Paste a fabric swatch copied to your clipboard (Ctrl+V)"
        )
        self.paste_clipboard_btn.clicked.connect(self.paste_from_clipboard)
        img_row = QHBoxLayout()
        img_row.addWidget(self.image_path_edit, 1)
        img_row.addWidget(browse_btn)
        img_row.addWidget(self.paste_clipboard_btn)

        self.dpi_status_label = QLabel("")
        self.dpi_status_label.setStyleSheet("color: #2563EB; font-size: 11px;")

        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.5, 48.0)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setSingleStep(0.5)
        self.scale_spin.setSuffix('"')
        self.scale_spin.setValue(4.0)

        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(12.0, 120.0)
        self.width_spin.setDecimals(1)
        self.width_spin.setSingleStep(2.0)
        self.width_spin.setSuffix('" WOF')
        self.width_spin.setValue(42.0)

        # Calibration & normalization controls
        self.crop_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.crop_size_slider.setRange(25, 100)
        self.crop_size_slider.setValue(100)
        self.crop_size_slider.valueChanged.connect(self._refresh_image_preview)

        self.auto_trim_check = QCheckBox("Auto-trim vendor borders / scan edges")
        self.auto_trim_check.toggled.connect(self._refresh_image_preview)

        self.level_lighting_check = QCheckBox("Level uneven lighting (phone photos)")
        self.level_lighting_check.toggled.connect(self._refresh_image_preview)

        self.ruler_mode_btn = QPushButton("Scale Ruler")
        self.ruler_mode_btn.setCheckable(True)
        self.ruler_mode_btn.setToolTip(
            "Drag a line across a known inch distance on the photo to auto-calculate scale"
        )
        self.ruler_mode_btn.toggled.connect(self._on_ruler_toggled)

        self.perspective_btn = QPushButton("4-Corner Flatten")
        self.perspective_btn.setCheckable(True)
        self.perspective_btn.setToolTip(
            "Click 4 corners of a square cutting-mat grid or ruler to de-warp tilt & set scale"
        )
        self.perspective_btn.toggled.connect(self._on_perspective_toggled)

        self.wb_eyedropper_btn = QPushButton("White Balance")
        self.wb_eyedropper_btn.setCheckable(True)
        self.wb_eyedropper_btn.setToolTip(
            "Click a neutral white paper or gray-card spot on the photo for true colors"
        )
        self.wb_eyedropper_btn.toggled.connect(self._on_wb_toggled)

        self.reset_edits_btn = QPushButton("Reset")
        self.reset_edits_btn.setToolTip("Reset perspective flatten and white-balance adjustments")
        self.reset_edits_btn.clicked.connect(self._on_reset_photo_edits)

        self.ruler_known_in_spin = QDoubleSpinBox()
        self.ruler_known_in_spin.setRange(0.25, 24.0)
        self.ruler_known_in_spin.setDecimals(2)
        self.ruler_known_in_spin.setSingleStep(0.5)
        self.ruler_known_in_spin.setSuffix('"')
        self.ruler_known_in_spin.setValue(6.0)
        self.ruler_known_in_spin.setToolTip(
            "Known physical distance for Scale Ruler or side length for 4-Corner Flatten"
        )

        self._ruler_known_label = QLabel("Known:")
        ruler_row = QHBoxLayout()
        ruler_row.addWidget(self.ruler_mode_btn)
        ruler_row.addWidget(self._ruler_known_label)
        ruler_row.addWidget(self.ruler_known_in_spin)
        self._ruler_row = ruler_row

        photo_tools_row = QHBoxLayout()
        photo_tools_row.addWidget(self.perspective_btn)
        photo_tools_row.addWidget(self.wb_eyedropper_btn)
        photo_tools_row.addWidget(self.reset_edits_btn)
        self._photo_tools_row = photo_tools_row

        # Optional: Also Add to Personal Stash right on import
        stash_group = QGroupBox("Also Add to Personal Stash (Optional)")
        stash_form = QFormLayout(stash_group)
        self._stash_form = stash_form
        self.add_to_stash_check = QCheckBox("Add this fabric to my stash inventory on import")
        self.stash_preset_combo = QComboBox()
        for label, kind, w_in, l_in in STASH_CUT_PRESETS:
            self.stash_preset_combo.addItem(label, (kind, w_in, l_in))
        self.stash_preset_combo.setCurrentIndex(2)  # 1 Yard default
        self.stash_qty_spin = QSpinBox()
        self.stash_qty_spin.setRange(1, 99)
        self.stash_qty_spin.setValue(1)
        self.stash_bin_edit = QLineEdit()
        self.stash_bin_edit.setPlaceholderText("e.g. Bin B / Shelf 2")
        self._stash_qty_label = QLabel("Qty:")
        stash_row = QHBoxLayout()
        stash_row.addWidget(self.stash_preset_combo, 1)
        stash_row.addWidget(self._stash_qty_label)
        stash_row.addWidget(self.stash_qty_spin)
        self._stash_row = stash_row
        stash_form.addRow("", self.add_to_stash_check)
        stash_form.addRow("Cut:", stash_row)
        stash_form.addRow("Bin / Loc:", self.stash_bin_edit)
        self.add_to_stash_check.toggled.connect(self._sync_stash_fields_enabled)
        self._sync_stash_fields_enabled(False)

        form = QFormLayout()
        self._main_form = form
        form.addRow("Name:", self.name_edit)
        form.addRow("Manufacturer:", self.manufacturer_edit)
        form.addRow("Collection:", self.collection_edit)
        form.addRow("Type:", self.type_combo)
        form.addRow("Tags:", self.tags_edit)
        form.addRow("Color:", color_row)
        form.addRow("Image File:", img_row)
        form.addRow("", self.dpi_status_label)
        form.addRow("Crop Square:", self.crop_size_slider)
        form.addRow("", self.auto_trim_check)
        form.addRow("", self.level_lighting_check)
        form.addRow("Ruler Calib:", ruler_row)
        form.addRow("Photo Tools:", photo_tools_row)
        form.addRow("Swatch Repeat:", self.scale_spin)
        form.addRow("Fabric Width:", self.width_spin)

        left_col = QVBoxLayout()
        left_col.addLayout(form)
        left_col.addWidget(stash_group)

        # Right column: source crop/calibrator + 3x3 live tile preview
        self.calibrator = SwatchCropCalibratorWidget(self)
        self.calibrator.ruler_measured.connect(self._on_ruler_measured)
        self.calibrator.perspective_corners_selected.connect(self.apply_perspective_corners)
        self.calibrator.white_balance_sampled.connect(self.apply_white_balance_sample)
        self.tile_preview = SwatchTilePreviewWidget(self)

        right_col = QVBoxLayout()
        right_col.addWidget(QLabel("Source Crop, 4-Corner Flatten & Calibration:"))
        right_col.addWidget(self.calibrator, 1)
        right_col.addWidget(QLabel("Live 3×3 Tile Repeat Preview:"))
        right_col.addWidget(self.tile_preview, 1)

        body = QHBoxLayout()
        body.addLayout(left_col, 1)
        body.addLayout(right_col, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addLayout(body, 1)
        root.addWidget(buttons)

        QShortcut(QKeySequence.StandardKey.Paste, self, activated=self.paste_from_clipboard)
        self._update_color_button()
        self._sync_photo_controls_enabled()

    def _update_color_button(self) -> None:
        hex_str = self._color.name().upper()
        hue_deg, val_pct = analyze_hex_color(hex_str)
        text_color = "#FFFFFF" if val_pct < 55 else "#111827"
        self.color_button.setText(hex_str)
        self.color_button.setStyleSheet(
            f"background-color: {hex_str}; color: {text_color}; font-weight: 600;"
        )
        self.color_meta_label.setText(f"Hue {hue_deg:.0f}° | Value {val_pct:.0f}%")
        if self._processed_preview is None:
            self.tile_preview.set_tile_image(None, solid_hex=hex_str)

    def _on_pick_color(self) -> None:
        chosen = QColorDialog.getColor(self._color, self, "Choose Fabric Color")
        if chosen.isValid():
            self._color = chosen
            self._update_color_button()
        self._sync_photo_controls_enabled()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if mime.hasUrls():
            for url in mime.urls():
                local = url.toLocalFile()
                if local and Path(local).is_file():
                    self._apply_image_file_metadata(local)
                    self.image_path_edit.setText(local)
                    event.acceptProposedAction()
                    return
        if mime.hasImage():
            qimg = QImage(mime.imageData())
            if not qimg.isNull():
                self.load_pil_image(_qimage_to_pil(qimg), source_label="Dropped Swatch")
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def paste_from_clipboard(self) -> bool:
        """Load an image from the system clipboard (e.g. copied from an online fabric shop)."""
        clip = QGuiApplication.clipboard()
        if clip is None:
            return False
        qimg = clip.image()
        if qimg.isNull():
            return False
        self.load_pil_image(_qimage_to_pil(qimg), source_label="Pasted Swatch")
        return True

    def load_pil_image(self, img: Image.Image, *, source_label: str = "") -> None:
        """Load an in-memory PIL image directly into the swatch calibrator."""
        rgb = img.convert("RGB")
        self._raw_source_image = rgb.copy()
        self._source_image = rgb.copy()
        self._wb_sample_rgb = None
        self._detected_dpi = None
        self.dpi_status_label.setText(
            f"{source_label} loaded ({rgb.width}×{rgb.height} px)" if source_label else ""
        )
        print_idx = self.type_combo.findData("print")
        if print_idx >= 0 and self.type_combo.currentData() == "solid":
            self.type_combo.setCurrentIndex(print_idx)
        self.calibrator.set_source_image(self._source_image)
        self._refresh_image_preview()

    def _apply_image_file_metadata(self, file_path: str) -> None:
        meta = parse_swatch_filename_metadata(file_path)
        if self.name_edit.text().strip() in ("", "Custom Fabric"):
            self.name_edit.setText(meta.name)
        if not self.manufacturer_edit.text().strip() and meta.manufacturer:
            self.manufacturer_edit.setText(meta.manufacturer)
        if not self.collection_edit.text().strip() and meta.collection:
            self.collection_edit.setText(meta.collection)
        print_idx = self.type_combo.findData("print")
        if print_idx >= 0:
            self.type_combo.setCurrentIndex(print_idx)

    def _on_browse_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select Fabric Swatch Image",
            "",
            IMAGE_FILE_FILTER,
        )
        if selected:
            self._apply_image_file_metadata(selected)
            self.image_path_edit.setText(selected)

    def _on_image_path_changed(self, text: str) -> None:
        p = Path(text.strip()) if text.strip() else None
        self._detected_dpi = None
        self._wb_sample_rgb = None
        if p is not None and p.is_file():
            try:
                with Image.open(p) as img:
                    crop_side = float(min(img.width, img.height))
                    dpi_info = read_image_dpi_scale_in(img, crop_width_px=crop_side)
                    rgb = img.convert("RGB")
                    self._raw_source_image = rgb.copy()
                    self._source_image = rgb.copy()
                    if dpi_info is not None:
                        dpi_val, scale_in = dpi_info
                        self._detected_dpi = dpi_val
                        clamped = max(
                            self.scale_spin.minimum(),
                            min(self.scale_spin.maximum(), scale_in),
                        )
                        self.scale_spin.setValue(clamped)
                        self.dpi_status_label.setText(
                            f'Scanner DPI detected ({dpi_val:.0f} DPI → {clamped:.2f}" tile)'
                        )
                    else:
                        self.dpi_status_label.setText("")
            except Exception:
                self._raw_source_image = None
                self._source_image = None
                self.dpi_status_label.setText("")
        else:
            self._raw_source_image = None
            self._source_image = None
            self.dpi_status_label.setText("")
        self.calibrator.set_source_image(self._source_image)
        self._refresh_image_preview()

    def _current_crop_norm(self) -> tuple[float, float, float, float]:
        frac = self.crop_size_slider.value() / 100.0
        if self._source_image is None:
            return (0.0, 0.0, 1.0, 1.0)
        w, h = self._source_image.size
        side = min(w, h) * frac
        nw = side / max(1, w)
        nh = side / max(1, h)
        nx = (1.0 - nw) / 2.0
        ny = (1.0 - nh) / 2.0
        return (nx, ny, nw, nh)

    def _sync_stash_fields_enabled(self, checked: bool) -> None:
        for w in (
            self.stash_preset_combo,
            self._stash_qty_label,
            self.stash_qty_spin,
            self.stash_bin_edit,
        ):
            w.setEnabled(checked)
        for field in (self._stash_row, self.stash_bin_edit):
            lbl = self._stash_form.labelForField(field)
            if lbl is not None:
                lbl.setEnabled(checked)

    def _sync_photo_controls_enabled(self) -> None:
        has_img = self._source_image is not None
        for w in (
            self.crop_size_slider,
            self.auto_trim_check,
            self.level_lighting_check,
            self.ruler_mode_btn,
            self._ruler_known_label,
            self.ruler_known_in_spin,
            self.perspective_btn,
            self.wb_eyedropper_btn,
            self.reset_edits_btn,
        ):
            w.setEnabled(has_img)
        for field in (self.crop_size_slider, self._ruler_row, self._photo_tools_row):
            lbl = self._main_form.labelForField(field)
            if lbl is not None:
                lbl.setEnabled(has_img)

    def _refresh_image_preview(self) -> None:
        self._sync_photo_controls_enabled()
        if self._source_image is None:
            self._processed_preview = None
            self.tile_preview.set_tile_image(None, solid_hex=self._color.name().upper())
            return
        working = self._source_image
        if self.auto_trim_check.isChecked():
            working = auto_trim_swatch_borders(working)
        if self._wb_sample_rgb is not None:
            working = white_balance_by_sample(working, self._wb_sample_rgb)
        crop = self._current_crop_norm()
        self.calibrator.set_crop_norm(*crop)
        processed = prepare_swatch_image(
            working,
            crop_norm=crop,
            square_crop=True,
            level_lighting=self.level_lighting_check.isChecked(),
            max_tile_px=1024,
        )
        self._processed_preview = processed
        hex_str, _hue, _val = analyze_image_color(processed)
        self._color = QColor(hex_str)
        self._update_color_button()
        self._sync_photo_controls_enabled()
        self.tile_preview.set_tile_image(processed, solid_hex=hex_str)

    def _on_ruler_toggled(self, checked: bool) -> None:
        if checked:
            self.perspective_btn.setChecked(False)
            self.wb_eyedropper_btn.setChecked(False)
        self.calibrator.set_ruler_mode(checked)

    def _on_perspective_toggled(self, checked: bool) -> None:
        if checked:
            self.ruler_mode_btn.setChecked(False)
            self.wb_eyedropper_btn.setChecked(False)
            self.dpi_status_label.setText(
                "Click 4 corners of a square cutting-mat grid or ruler on the photo…"
            )
        self.calibrator.set_perspective_mode(checked)

    def _on_wb_toggled(self, checked: bool) -> None:
        if checked:
            self.ruler_mode_btn.setChecked(False)
            self.perspective_btn.setChecked(False)
            self.dpi_status_label.setText(
                "Click a neutral white paper or gray card pixel on the photo…"
            )
        self.calibrator.set_white_balance_mode(checked)

    def apply_perspective_corners(self, corners_px: list[tuple[float, float]]) -> None:
        if self._source_image is None or len(corners_px) != 4:
            return
        try:
            flat = perspective_straighten_image(self._source_image, corners_px, output_px=1024)
        except ValueError:
            return
        self._source_image = flat
        self.perspective_btn.setChecked(False)
        known_in = self.ruler_known_in_spin.value()
        self.scale_spin.setValue(
            max(self.scale_spin.minimum(), min(self.scale_spin.maximum(), known_in))
        )
        self.crop_size_slider.setValue(100)
        self.dpi_status_label.setText(f'Perspective flattened to {known_in:.2f}" × {known_in:.2f}"')
        self.calibrator.set_source_image(self._source_image)
        self._refresh_image_preview()

    def apply_white_balance_sample(self, sample_rgb: tuple[int, int, int]) -> None:
        self._wb_sample_rgb = sample_rgb
        self.wb_eyedropper_btn.setChecked(False)
        self.dpi_status_label.setText(
            f"White balanced using RGB({sample_rgb[0]}, {sample_rgb[1]}, {sample_rgb[2]})"
        )
        self._refresh_image_preview()

    def _on_reset_photo_edits(self) -> None:
        if self._raw_source_image is not None:
            self._source_image = self._raw_source_image.copy()
        self._wb_sample_rgb = None
        self.auto_trim_check.setChecked(False)
        self.level_lighting_check.setChecked(False)
        self.crop_size_slider.setValue(100)
        self.dpi_status_label.setText("Reset photo adjustments")
        self.calibrator.set_source_image(self._source_image)
        self._refresh_image_preview()

    def build_stash_item(self, fabric_id: int) -> StashItem | None:
        """Build a StashItem if 'Also Add to Personal Stash' is checked."""
        if not self.add_to_stash_check.isChecked():
            return None
        preset = self.stash_preset_combo.currentData()
        if not isinstance(preset, tuple) or len(preset) != 3:
            return None
        cut_kind, w_in, l_in = preset
        resolved_kind: StashCutKind = cut_kind
        return StashItem(
            fabric_id=fabric_id,
            cut_kind=resolved_kind,
            width_in=float(w_in),
            length_in=float(l_in),
            quantity=self.stash_qty_spin.value(),
            location=self.stash_bin_edit.text().strip(),
        )

    def _on_ruler_measured(self, pixel_dist: float, crop_width_px: float) -> None:
        try:
            scale_in = swatch_scale_from_ruler(
                pixel_dist,
                self.ruler_known_in_spin.value(),
                crop_width_px,
            )
        except ValueError:
            return
        clamped = max(self.scale_spin.minimum(), min(self.scale_spin.maximum(), scale_in))
        self.scale_spin.setValue(clamped)

    def build_fabric(self, swatch_store: SwatchStore | None = None) -> Fabric:
        """Build a normalized Fabric (ingesting image into managed SwatchStore when set)."""
        name = self.name_edit.text().strip() or "Custom Fabric"
        mfr = self.manufacturer_edit.text().strip() or None
        coll = self.collection_edit.text().strip() or None
        ftype = str(self.type_combo.currentData() or "solid")
        tags = [t.strip() for t in self.tags_edit.text().split(",") if t.strip()]

        if self._processed_preview is not None:
            store = swatch_store if swatch_store is not None else SwatchStore()
            ingested = store.ingest_pil_image(self._processed_preview)
            return Fabric(
                name=name,
                color_hex=ingested.color_hex,
                manufacturer=mfr,
                collection=coll,
                fabric_type=ftype if ftype != "solid" else "print",
                image_path=str(ingested.tile_path),
                thumb_path=str(ingested.thumb_path),
                swatch_hash=ingested.swatch_hash,
                swatch_scale_in=self.scale_spin.value(),
                width_in=self.width_spin.value(),
                color_hue=ingested.color_hue,
                color_value=ingested.color_value,
                tags=tags,
            )

        hex_str = self._color.name().upper()
        hue_deg, val_pct = analyze_hex_color(hex_str)
        return Fabric(
            name=name,
            color_hex=hex_str,
            manufacturer=mfr,
            collection=coll,
            fabric_type=ftype,
            image_path=None,
            swatch_scale_in=self.scale_spin.value(),
            width_in=self.width_spin.value(),
            color_hue=hue_deg,
            color_value=val_pct,
            tags=tags,
        )
