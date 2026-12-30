from __future__ import annotations

import math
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
    DetectedRuler,
    SwatchStore,
    analyze_hex_color,
    analyze_image_color,
    auto_trim_swatch_borders,
    crop_norm_excluding_ruler_segment,
    detect_ruler_in_image,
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
from gracie_blue.ui.theme import resolve_parent_palette


class SwatchImportDialog(QDialog):
    """Studio Fabric Swatch Importer with DPI auto-scale, flatten, WB, paste & stash add."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        initial_fabric: Fabric | None = None,
    ) -> None:
        super().__init__(parent)
        self._initial_fabric = initial_fabric
        self.setWindowTitle(
            f"Calibrate / Edit Fabric Swatch — {initial_fabric.name}"
            if initial_fabric is not None
            else "Import / Add Fabric Swatch"
        )
        self.resize(820, 620)
        self.setAcceptDrops(True)

        self._color = QColor("#4A6B8A")
        self._raw_source_image: Image.Image | None = None
        self._source_image: Image.Image | None = None
        self._processed_preview: Image.Image | None = None
        self._wb_sample_rgb: tuple[int, int, int] | None = None
        self._detected_dpi: float | None = None
        self._crop_norm: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
        self._calibrated_px_per_in: float | None = None
        self._detected_ruler: DetectedRuler | None = None
        self._syncing_scale: bool = False
        self._syncing_crop: bool = False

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

        pal = resolve_parent_palette(parent)
        self.dpi_status_label = QLabel("")
        self.dpi_status_label.setProperty("role", "accent")
        self.dpi_status_label.setStyleSheet(f"color: {pal.accent}; font-size: 11px;")

        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.25, 60.0)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setSingleStep(0.5)
        self.scale_spin.setSuffix('"')
        self.scale_spin.setValue(4.0)
        self.scale_spin.setToolTip(
            "Physical width in inches of the cropped fabric swatch "
            "(edit manually, or calibrate from a ruler / DPI)"
        )
        self.scale_spin.valueChanged.connect(self._on_scale_spin_manually_changed)

        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(12.0, 120.0)
        self.width_spin.setDecimals(1)
        self.width_spin.setSingleStep(2.0)
        self.width_spin.setSuffix('" WOF')
        self.width_spin.setValue(42.0)

        # Calibration & normalization controls
        self.crop_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.crop_size_slider.setRange(15, 100)
        self.crop_size_slider.setValue(100)
        self.crop_size_slider.setToolTip(
            "Resize the active crop box (or drag handles directly on the image)"
        )
        self.crop_size_slider.valueChanged.connect(self._on_crop_slider_changed)

        self.square_crop_check = QCheckBox("1:1 Square")
        self.square_crop_check.setChecked(True)
        self.square_crop_check.setToolTip("Lock crop box to a 1:1 square repeat")
        self.square_crop_check.toggled.connect(self._on_square_crop_toggled)

        self.reset_crop_btn = QPushButton("Full")
        self.reset_crop_btn.setProperty("compact", True)
        self.reset_crop_btn.setMinimumWidth(48)
        self.reset_crop_btn.setToolTip("Reset crop box to cover the full image")
        self.reset_crop_btn.clicked.connect(self._on_reset_crop_clicked)

        crop_row = QHBoxLayout()
        crop_row.setSpacing(4)
        crop_row.addWidget(self.crop_size_slider, 1)
        crop_row.addWidget(self.square_crop_check)
        crop_row.addWidget(self.reset_crop_btn)
        self._crop_row = crop_row

        self.auto_trim_check = QCheckBox("Auto-trim vendor borders / scan edges")
        self.auto_trim_check.toggled.connect(self._refresh_image_preview)

        self.level_lighting_check = QCheckBox("Level uneven lighting (phone photos)")
        self.level_lighting_check.toggled.connect(self._refresh_image_preview)

        self.ruler_mode_btn = QPushButton("Scale Ruler")
        self.ruler_mode_btn.setCheckable(True)
        self.ruler_mode_btn.setToolTip(
            "Drag a line across a known distance on the photo to auto-calculate scale"
        )
        self.ruler_mode_btn.toggled.connect(self._on_ruler_toggled)

        self.auto_ruler_btn = QPushButton("Auto-Detect Ruler")
        self.auto_ruler_btn.setToolTip(
            "Automatically read a ruler along any image edge, scale the fabric, "
            "and crop the ruler out"
        )
        self.auto_ruler_btn.clicked.connect(self.auto_detect_ruler)

        self.crop_ruler_out_btn = QPushButton("Crop Ruler Out")
        self.crop_ruler_out_btn.setToolTip(
            "Crop the image to exclude the detected or drawn ruler strip"
        )
        self.crop_ruler_out_btn.clicked.connect(self.crop_out_ruler)

        self.perspective_btn = QPushButton("4-Corner Flatten")
        self.perspective_btn.setCheckable(True)
        self.perspective_btn.setToolTip(
            "Click 4 corners of a square cutting-mat grid or ruler to de-warp tilt & set scale"
        )
        self.perspective_btn.toggled.connect(self._on_perspective_toggled)

        self.auto_flatten_btn = QPushButton("Auto-Flatten")
        self.auto_flatten_btn.setToolTip(
            "Detect a cutting-mat grid or swatch corners with OpenCV and flatten perspective"
        )
        self.auto_flatten_btn.clicked.connect(self.auto_flatten_perspective)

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
        self.ruler_known_in_spin.setRange(0.25, 100.0)
        self.ruler_known_in_spin.setDecimals(2)
        self.ruler_known_in_spin.setSingleStep(0.5)
        self.ruler_known_in_spin.setSuffix('"')
        self.ruler_known_in_spin.setValue(6.0)
        self.ruler_known_in_spin.setToolTip(
            "Known physical distance for Scale Ruler or side length for 4-Corner Flatten"
        )

        self.ruler_unit_combo = QComboBox()
        self.ruler_unit_combo.addItem("in", "in")
        self.ruler_unit_combo.addItem("cm", "cm")
        self.ruler_unit_combo.setToolTip("Ruler measurement units (inches or centimeters)")
        self.ruler_unit_combo.currentIndexChanged.connect(self._on_ruler_unit_changed)

        self._ruler_known_label = QLabel("Known:")
        ruler_row = QHBoxLayout()
        ruler_row.setSpacing(4)
        ruler_row.addWidget(self.ruler_mode_btn)
        ruler_row.addWidget(self._ruler_known_label)
        ruler_row.addWidget(self.ruler_known_in_spin)
        ruler_row.addWidget(self.ruler_unit_combo)
        self._ruler_row = ruler_row

        auto_ruler_row = QHBoxLayout()
        auto_ruler_row.setSpacing(4)
        auto_ruler_row.addWidget(self.auto_ruler_btn)
        auto_ruler_row.addWidget(self.crop_ruler_out_btn)
        self._auto_ruler_row = auto_ruler_row

        photo_tools_row = QHBoxLayout()
        photo_tools_row.addWidget(self.auto_flatten_btn)
        photo_tools_row.addWidget(self.perspective_btn)
        photo_tools_row.addWidget(self.wb_eyedropper_btn)
        photo_tools_row.addWidget(self.reset_edits_btn)
        self._photo_tools_row = photo_tools_row

        # Optional: Also Add to Personal Stash right on import
        stash_group = QGroupBox("Also Add to Personal Stash (Optional)")
        self._stash_group = stash_group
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
        form.addRow("Crop Region:", crop_row)
        form.addRow("", self.auto_trim_check)
        form.addRow("", self.level_lighting_check)
        form.addRow("Ruler Calib:", ruler_row)
        form.addRow("Auto Ruler:", auto_ruler_row)
        form.addRow("Photo Tools:", photo_tools_row)
        form.addRow('Crop Width ("):', self.scale_spin)
        form.addRow("Fabric Width:", self.width_spin)

        left_col = QVBoxLayout()
        left_col.addLayout(form)
        left_col.addWidget(stash_group)

        # Right column: source crop/calibrator + 3x3 live tile preview
        self.calibrator = SwatchCropCalibratorWidget(self)
        self.calibrator.crop_changed.connect(self._on_calibrator_crop_changed)
        self.calibrator.ruler_measured.connect(self._on_ruler_measured)
        self.calibrator.perspective_corners_selected.connect(self.apply_perspective_corners)
        self.calibrator.white_balance_sampled.connect(self.apply_white_balance_sample)
        self.tile_preview = SwatchTilePreviewWidget(self)

        right_col = QVBoxLayout()
        right_col.addWidget(
            QLabel("Crop Box (drag handles), Ruler Detection & Calibration:")
        )
        right_col.addWidget(self.calibrator, 1)
        prev_header = QHBoxLayout()
        prev_header.addWidget(QLabel("Live 3×3 Tile Repeat Preview:"))
        prev_header.addStretch(1)
        self.preview_seams_btn = QPushButton("Seams")
        self.preview_seams_btn.setProperty("compact", True)
        self.preview_seams_btn.setCheckable(True)
        self.preview_seams_btn.setChecked(True)
        self.preview_seams_btn.setToolTip("Show or hide dotted tile repeat seam guides")
        self.preview_seams_btn.toggled.connect(self.tile_preview.set_show_seams)
        self.btn_preview_zoom_out = QPushButton("−")
        self.btn_preview_zoom_out.setProperty("compact", True)
        self.btn_preview_zoom_out.setFixedWidth(26)
        self.btn_preview_zoom_out.setToolTip("Zoom out swatch tile preview")
        self.btn_preview_zoom_out.clicked.connect(self.tile_preview.zoom_out)
        self.btn_preview_zoom_reset = QPushButton("100%")
        self.btn_preview_zoom_reset.setProperty("compact", True)
        self.btn_preview_zoom_reset.setMinimumWidth(54)
        self.btn_preview_zoom_reset.setToolTip("Reset swatch preview zoom to 100%")
        self.btn_preview_zoom_reset.clicked.connect(self.tile_preview.reset_zoom)
        self.btn_preview_zoom_in = QPushButton("+")
        self.btn_preview_zoom_in.setProperty("compact", True)
        self.btn_preview_zoom_in.setFixedWidth(26)
        self.btn_preview_zoom_in.setToolTip("Zoom in swatch tile preview")
        self.btn_preview_zoom_in.clicked.connect(self.tile_preview.zoom_in)
        self.tile_preview.zoom_changed.connect(
            lambda pct: self.btn_preview_zoom_reset.setText(f"{pct}%")
        )
        prev_header.addWidget(self.preview_seams_btn)
        prev_header.addWidget(self.btn_preview_zoom_out)
        prev_header.addWidget(self.btn_preview_zoom_reset)
        prev_header.addWidget(self.btn_preview_zoom_in)
        right_col.addLayout(prev_header)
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
        if initial_fabric is not None:
            self._apply_initial_fabric(initial_fabric)
        self._update_color_button()
        self._sync_photo_controls_enabled()

    def _apply_initial_fabric(self, fabric: Fabric) -> None:
        self.name_edit.setText(fabric.name)
        self.manufacturer_edit.setText(fabric.manufacturer or "")
        self.collection_edit.setText(fabric.collection or "")
        t_idx = self.type_combo.findData(fabric.fabric_type)
        if t_idx >= 0:
            self.type_combo.setCurrentIndex(t_idx)
        self.tags_edit.setText(", ".join(fabric.tags))
        col = QColor(fabric.color_hex)
        if col.isValid():
            self._color = col
        self.width_spin.setValue(
            max(self.width_spin.minimum(), min(self.width_spin.maximum(), fabric.width_in))
        )
        saved_scale = max(
            self.scale_spin.minimum(), min(self.scale_spin.maximum(), fabric.swatch_scale_in)
        )
        self.scale_spin.setValue(saved_scale)
        self._stash_group.setVisible(False)
        if fabric.image_path and Path(fabric.image_path).is_file():
            self.image_path_edit.setText(fabric.image_path)
            self._set_scale_spin_silently(saved_scale)
            self._on_scale_spin_manually_changed(saved_scale)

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
        self._detected_ruler = None
        self._calibrated_px_per_in = None
        self.dpi_status_label.setText(
            f"{source_label} loaded ({rgb.width}×{rgb.height} px)" if source_label else ""
        )
        print_idx = self.type_combo.findData("print")
        if print_idx >= 0 and self.type_combo.currentData() == "solid":
            self.type_combo.setCurrentIndex(print_idx)
        self.calibrator.set_source_image(self._source_image)
        self._reset_crop_box()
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
        self._detected_ruler = None
        self._calibrated_px_per_in = None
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
                        self._calibrated_px_per_in = dpi_val
                        clamped = max(
                            self.scale_spin.minimum(),
                            min(self.scale_spin.maximum(), scale_in),
                        )
                        self._set_scale_spin_silently(clamped)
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
        self._reset_crop_box()
        self._refresh_image_preview()

    def _set_scale_spin_silently(self, value: float) -> None:
        clamped = max(self.scale_spin.minimum(), min(self.scale_spin.maximum(), float(value)))
        self._syncing_scale = True
        try:
            self.scale_spin.setValue(clamped)
            self.tile_preview.set_swatch_scale_in(clamped)
        finally:
            self._syncing_scale = False

    def _reset_crop_box(self) -> None:
        if self._source_image is None:
            self._crop_norm = (0.0, 0.0, 1.0, 1.0)
        elif self.square_crop_check.isChecked():
            w, h = self._source_image.size
            side = min(w, h)
            nw = side / max(1, w)
            nh = side / max(1, h)
            self._crop_norm = ((1.0 - nw) * 0.5, (1.0 - nh) * 0.5, nw, nh)
        else:
            self._crop_norm = (0.0, 0.0, 1.0, 1.0)
        self._syncing_crop = True
        try:
            self.crop_size_slider.setValue(100)
        finally:
            self._syncing_crop = False
        self.calibrator.set_crop_norm(*self._crop_norm)

    def _rescale_from_calibrated_px_per_in(self) -> None:
        if self._calibrated_px_per_in is None or self._source_image is None:
            return
        crop_w_px = self._crop_norm[2] * self._source_image.width
        if crop_w_px > 1.0 and self._calibrated_px_per_in > 0.0:
            scale_in = crop_w_px / self._calibrated_px_per_in
            self._set_scale_spin_silently(scale_in)

    def _sync_slider_to_crop(self) -> None:
        if self._source_image is None:
            return
        w, h = self._source_image.size
        if self.square_crop_check.isChecked():
            max_side = max(1.0, float(min(w, h)))
            pct = round((self._crop_norm[2] * w / max_side) * 100.0)
        else:
            pct = round(max(self._crop_norm[2], self._crop_norm[3]) * 100.0)
        pct = max(self.crop_size_slider.minimum(), min(100, pct))
        self._syncing_crop = True
        try:
            self.crop_size_slider.setValue(pct)
        finally:
            self._syncing_crop = False

    def _on_crop_slider_changed(self, value: int) -> None:
        if self._syncing_crop or self._source_image is None:
            return
        frac = max(0.15, min(1.0, value / 100.0))
        w, h = self._source_image.size
        cx = self._crop_norm[0] + self._crop_norm[2] * 0.5
        cy = self._crop_norm[1] + self._crop_norm[3] * 0.5
        if self.square_crop_check.isChecked():
            side = min(w, h) * frac
            nw = side / max(1, w)
            nh = side / max(1, h)
        else:
            cur_pw = max(1.0, self._crop_norm[2] * w)
            cur_ph = max(1.0, self._crop_norm[3] * h)
            ar = cur_pw / cur_ph
            if ar >= w / max(1, h):
                pw = w * frac
                ph = pw / max(0.1, ar)
            else:
                ph = h * frac
                pw = ph * ar
            nw = max(0.05, min(1.0, pw / max(1, w)))
            nh = max(0.05, min(1.0, ph / max(1, h)))
        nx = max(0.0, min(1.0 - nw, cx - nw * 0.5))
        ny = max(0.0, min(1.0 - nh, cy - nh * 0.5))
        self._crop_norm = (nx, ny, nw, nh)
        self.calibrator.set_crop_norm(*self._crop_norm)
        self._rescale_from_calibrated_px_per_in()
        self._refresh_image_preview()

    def _on_calibrator_crop_changed(self, crop: tuple[float, float, float, float]) -> None:
        self._crop_norm = crop
        self._sync_slider_to_crop()
        self._rescale_from_calibrated_px_per_in()
        if self._calibrated_px_per_in is not None:
            self.dpi_status_label.setText(
                f'Scale-locked ({self._calibrated_px_per_in:.1f} px/in → '
                f'{self.scale_spin.value():.2f}" crop)'
            )
        self._refresh_image_preview()

    def _on_square_crop_toggled(self, checked: bool) -> None:
        self.calibrator.set_square_lock(checked)
        if self._source_image is None:
            return
        if checked:
            w, h = self._source_image.size
            nx, ny, nw, nh = self._crop_norm
            side = min(nw * w, nh * h)
            sq_w = side / max(1, w)
            sq_h = side / max(1, h)
            cx = nx + nw * 0.5
            cy = ny + nh * 0.5
            self._crop_norm = (
                max(0.0, min(1.0 - sq_w, cx - sq_w * 0.5)),
                max(0.0, min(1.0 - sq_h, cy - sq_h * 0.5)),
                sq_w,
                sq_h,
            )
            self.calibrator.set_crop_norm(*self._crop_norm)
            self._sync_slider_to_crop()
            self._rescale_from_calibrated_px_per_in()
        self._refresh_image_preview()

    def _on_reset_crop_clicked(self) -> None:
        self._reset_crop_box()
        self._rescale_from_calibrated_px_per_in()
        self._refresh_image_preview()

    def _on_scale_spin_manually_changed(self, value: float) -> None:
        self.tile_preview.set_swatch_scale_in(value)
        if self._syncing_scale or self._source_image is None:
            return
        crop_w_px = self._crop_norm[2] * self._source_image.width
        if crop_w_px > 1.0 and value > 0.0:
            self._calibrated_px_per_in = crop_w_px / float(value)
            self.dpi_status_label.setText(
                f'Manual scale: {value:.2f}" wide ({self._calibrated_px_per_in:.1f} px/in)'
            )

    def _on_ruler_unit_changed(self) -> None:
        unit = str(self.ruler_unit_combo.currentData() or "in")
        self.ruler_known_in_spin.setSuffix('"' if unit == "in" else " cm")
        if self._detected_ruler is not None and self._source_image is not None:
            px_per_in = self._detected_ruler.px_per_major_unit * (2.54 if unit == "cm" else 1.0)
            self._calibrated_px_per_in = px_per_in
            self._rescale_from_calibrated_px_per_in()
            self.dpi_status_label.setText(
                f"Ruler ({unit}): {self._detected_ruler.px_per_major_unit:.1f} px/{unit} "
                f"({px_per_in:.1f} px/in → {self.scale_spin.value():.2f}\" crop)"
            )
            return
        seg = self.calibrator.ruler_segment_px()
        if seg is not None and self._source_image is not None:
            dist = math.hypot(seg[1][0] - seg[0][0], seg[1][1] - seg[0][1])
            crop_w_px = self._crop_norm[2] * self._source_image.width
            if dist > 2.0 and crop_w_px > 1.0:
                self._on_ruler_measured(dist, crop_w_px)

    def _current_crop_norm(self) -> tuple[float, float, float, float]:
        return self._crop_norm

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
        has_ruler = (
            self._detected_ruler is not None or self.calibrator.ruler_segment_px() is not None
        )
        for w in (
            self.crop_size_slider,
            self.square_crop_check,
            self.reset_crop_btn,
            self.auto_trim_check,
            self.level_lighting_check,
            self.ruler_mode_btn,
            self._ruler_known_label,
            self.ruler_known_in_spin,
            self.ruler_unit_combo,
            self.auto_ruler_btn,
            self.perspective_btn,
            self.wb_eyedropper_btn,
            self.reset_edits_btn,
        ):
            w.setEnabled(has_img)
        self.crop_ruler_out_btn.setEnabled(has_img and has_ruler)
        for field in (
            self._crop_row,
            self._ruler_row,
            self._auto_ruler_row,
            self._photo_tools_row,
        ):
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
            square_crop=self.square_crop_check.isChecked(),
            level_lighting=self.level_lighting_check.isChecked(),
            max_tile_px=1024,
        )
        self._processed_preview = processed
        hex_str, _hue, _val = analyze_image_color(processed)
        self._color = QColor(hex_str)
        self._update_color_button()
        self._sync_photo_controls_enabled()
        self.tile_preview.set_swatch_scale_in(self.scale_spin.value())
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
        self._detected_ruler = None
        self.perspective_btn.setChecked(False)
        known_val = self.ruler_known_in_spin.value()
        unit = str(self.ruler_unit_combo.currentData() or "in")
        known_in = known_val / 2.54 if unit == "cm" else known_val
        self._calibrated_px_per_in = 1024.0 / max(0.05, known_in)
        self._set_scale_spin_silently(known_in)
        self.dpi_status_label.setText(f'Perspective flattened to {known_in:.2f}" × {known_in:.2f}"')
        self.calibrator.set_source_image(self._source_image)
        self._reset_crop_box()
        self._refresh_image_preview()

    def auto_flatten_perspective(self) -> bool:
        """Auto-detect a cutting-mat grid or 4-corner quad via OpenCV and unwarp tilt."""
        if self._source_image is None:
            return False
        from gracie_blue.operations.perspective_unwarp import (
            detect_perspective_quad_opencv,
            unwarp_perspective_opencv,
        )

        quad = detect_perspective_quad_opencv(self._source_image, grid_step_in=1.0)
        if quad is None:
            self.dpi_status_label.setText(
                "No cutting-mat grid or 4-corner quad detected — try 4-Corner Flatten."
            )
            return False
        flat, px_per_in = unwarp_perspective_opencv(
            self._source_image,
            quad.corners_px,
            width_in=quad.width_in,
            height_in=quad.height_in,
            max_px=1024,
        )
        self._source_image = flat
        self._detected_ruler = None
        self.perspective_btn.setChecked(False)
        if px_per_in is not None and quad.width_in is not None and quad.height_in is not None:
            self._calibrated_px_per_in = px_per_in
            self._set_scale_spin_silently(quad.width_in)
            self.dpi_status_label.setText(
                f'Auto-flattened ({quad.method}) to {quad.width_in:.1f}" × {quad.height_in:.1f}"'
            )
        else:
            self.dpi_status_label.setText(f"Auto-flattened ({quad.method})")
        self.calibrator.set_source_image(self._source_image)
        self._reset_crop_box()
        self._refresh_image_preview()
        return True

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
        self._detected_ruler = None
        self._calibrated_px_per_in = None
        self.auto_trim_check.setChecked(False)
        self.level_lighting_check.setChecked(False)
        self.dpi_status_label.setText("Reset photo adjustments")
        self.calibrator.set_source_image(self._source_image)
        self._reset_crop_box()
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
        known_val = self.ruler_known_in_spin.value()
        unit = str(self.ruler_unit_combo.currentData() or "in")
        known_in = known_val / 2.54 if unit == "cm" else known_val
        try:
            scale_in = swatch_scale_from_ruler(
                pixel_dist,
                known_in,
                crop_width_px,
            )
        except ValueError:
            return
        self._calibrated_px_per_in = pixel_dist / max(1e-6, known_in)
        self._detected_ruler = None
        self.calibrator.set_detected_ruler(None)
        self._set_scale_spin_silently(scale_in)
        self.dpi_status_label.setText(
            f'Ruler calibrated ({self._calibrated_px_per_in:.1f} px/in → '
            f'{self.scale_spin.value():.2f}" crop)'
        )
        self._sync_photo_controls_enabled()

    def auto_detect_ruler(self) -> DetectedRuler | None:
        """Scan image edges for a ruler, calibrate scale, and crop the ruler strip out."""
        if self._source_image is None:
            return None
        working = self._source_image
        if self.auto_trim_check.isChecked():
            working = auto_trim_swatch_borders(working)
        detected = detect_ruler_in_image(
            working,
            unit_override="auto",
            square_crop=self.square_crop_check.isChecked(),
        )
        if detected is None:
            self._detected_ruler = None
            self.calibrator.set_detected_ruler(None)
            self.dpi_status_label.setText(
                "No ruler detected along edges — drag Scale Ruler manually or enter width"
            )
            self._sync_photo_controls_enabled()
            return None

        self._detected_ruler = detected
        self._calibrated_px_per_in = detected.px_per_in
        self.ruler_unit_combo.blockSignals(True)
        try:
            uidx = self.ruler_unit_combo.findData(detected.unit)
            if uidx >= 0:
                self.ruler_unit_combo.setCurrentIndex(uidx)
            self.ruler_known_in_spin.setSuffix('"' if detected.unit == "in" else " cm")
        finally:
            self.ruler_unit_combo.blockSignals(False)

        self._crop_norm = detected.fabric_crop_norm
        self.calibrator.set_detected_ruler(detected)
        self.calibrator.set_crop_norm(*self._crop_norm)
        self._sync_slider_to_crop()
        self._rescale_from_calibrated_px_per_in()
        self.dpi_status_label.setText(detected.summary)
        self._refresh_image_preview()
        return detected

    def crop_out_ruler(self) -> bool:
        """Update the crop box to exclude either the auto-detected or manually drawn ruler."""
        if self._source_image is None:
            return False
        w, h = self._source_image.size
        sq = self.square_crop_check.isChecked()
        if self._detected_ruler is not None:
            rx, ry, rw, rh = self._detected_ruler.ruler_box_norm
            edge = self._detected_ruler.edge
            if edge == "top":
                fx0, fy0, fx1, fy1 = 0.0, min(0.9, ry + rh + 0.01), 1.0, 1.0
            elif edge == "bottom":
                fx0, fy0, fx1, fy1 = 0.0, 0.0, 1.0, max(0.1, ry - 0.01)
            elif edge == "left":
                fx0, fy0, fx1, fy1 = min(0.9, rx + rw + 0.01), 0.0, 1.0, 1.0
            else:
                fx0, fy0, fx1, fy1 = 0.0, 0.0, max(0.1, rx - 0.01), 1.0
            if sq:
                side = min((fx1 - fx0) * w, (fy1 - fy0) * h)
                nw = side / max(1, w)
                nh = side / max(1, h)
                cx = (fx0 + fx1) * 0.5
                cy = (fy0 + fy1) * 0.5
                crop = (
                    max(fx0, min(fx1 - nw, cx - nw * 0.5)),
                    max(fy0, min(fy1 - nh, cy - nh * 0.5)),
                    nw,
                    nh,
                )
            else:
                crop = (fx0, fy0, max(0.05, fx1 - fx0), max(0.05, fy1 - fy0))
        else:
            seg = self.calibrator.ruler_segment_px()
            if seg is None:
                return False
            crop = crop_norm_excluding_ruler_segment(w, h, seg[0], seg[1], square_crop=sq)

        self._crop_norm = crop
        self.calibrator.set_crop_norm(*crop)
        self._sync_slider_to_crop()
        self._rescale_from_calibrated_px_per_in()
        self._refresh_image_preview()
        return True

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
                source_library_id=(
                    self._initial_fabric.source_library_id
                    if self._initial_fabric is not None
                    else None
                ),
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
                notes=self._initial_fabric.notes if self._initial_fabric is not None else None,
                created_at=(
                    self._initial_fabric.created_at if self._initial_fabric is not None else None
                ),
                color_hue=ingested.color_hue,
                color_value=ingested.color_value,
                is_favorite=(
                    self._initial_fabric.is_favorite if self._initial_fabric is not None else False
                ),
                tags=tags,
            )

        hex_str = self._color.name().upper()
        hue_deg, val_pct = analyze_hex_color(hex_str)
        return Fabric(
            source_library_id=(
                self._initial_fabric.source_library_id
                if self._initial_fabric is not None
                else None
            ),
            name=name,
            color_hex=hex_str,
            manufacturer=mfr,
            collection=coll,
            fabric_type=ftype,
            image_path=None,
            swatch_scale_in=self.scale_spin.value(),
            width_in=self.width_spin.value(),
            notes=self._initial_fabric.notes if self._initial_fabric is not None else None,
            created_at=(
                self._initial_fabric.created_at if self._initial_fabric is not None else None
            ),
            color_hue=hue_deg,
            color_value=val_pct,
            is_favorite=(
                self._initial_fabric.is_favorite if self._initial_fabric is not None else False
            ),
            tags=tags,
        )
