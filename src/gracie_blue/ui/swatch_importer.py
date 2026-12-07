from __future__ import annotations

import math
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QImage,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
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
    QTabWidget,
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
    import_fabric_folder,
    import_solids_file,
    parse_swatch_filename_metadata,
    perspective_straighten_image,
    prepare_swatch_image,
    read_image_dpi_scale_in,
    split_multi_swatch_image,
    swatch_scale_from_ruler,
    white_balance_by_sample,
)
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER


def _qimage_to_pil(qimg: QImage) -> Image.Image:
    converted = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = converted.width(), converted.height()
    ptr = converted.constBits()
    raw = bytes(ptr[: converted.sizeInBytes()])  # type: ignore[index]
    return Image.frombytes("RGBA", (w, h), raw).convert("RGB")


def _pil_to_qpixmap(img: Image.Image) -> QPixmap:
    rgba = img.convert("RGBA")
    w, h = rgba.size
    qimg = QImage(
        rgba.tobytes("raw", "RGBA"),
        w,
        h,
        w * 4,
        QImage.Format.Format_RGBA8888,
    ).copy()
    return QPixmap.fromImage(qimg)


class SwatchCropCalibratorWidget(QWidget):
    """Interactive preview for square crop, scale ruler, 4-corner flatten & white-balance."""

    ruler_measured = Signal(float, float)  # pixel_distance, crop_width_px
    perspective_corners_selected = Signal(list)  # list[tuple[float, float]]
    white_balance_sampled = Signal(tuple)  # (r, g, b)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(220, 220)
        self._source_image: Image.Image | None = None
        self._display_pixmap: QPixmap | None = None
        self._crop_norm: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
        self._ruler_mode: bool = False
        self._perspective_mode: bool = False
        self._wb_mode: bool = False
        self._perspective_corners: list[QPointF] = []
        self._ruler_start_img: QPointF | None = None
        self._ruler_end_img: QPointF | None = None
        self._dragging_ruler: bool = False
        self._img_rect = QRectF()

    def set_source_image(self, img: Image.Image | None) -> None:
        self._source_image = img.convert("RGB") if img is not None else None
        self._display_pixmap = _pil_to_qpixmap(self._source_image) if self._source_image else None
        self._ruler_start_img = None
        self._ruler_end_img = None
        self._perspective_corners.clear()
        self.update()

    def set_crop_norm(self, x: float, y: float, w: float, h: float) -> None:
        self._crop_norm = (
            max(0.0, min(0.95, x)),
            max(0.0, min(0.95, y)),
            max(0.05, min(1.0, w)),
            max(0.05, min(1.0, h)),
        )
        self.update()

    def set_ruler_mode(self, enabled: bool) -> None:
        self._ruler_mode = enabled
        if enabled:
            self._perspective_mode = False
            self._wb_mode = False
        self._sync_cursor()
        self.update()

    def set_perspective_mode(self, enabled: bool) -> None:
        self._perspective_mode = enabled
        self._perspective_corners.clear()
        if enabled:
            self._ruler_mode = False
            self._wb_mode = False
        self._sync_cursor()
        self.update()

    def set_white_balance_mode(self, enabled: bool) -> None:
        self._wb_mode = enabled
        if enabled:
            self._ruler_mode = False
            self._perspective_mode = False
        self._sync_cursor()
        self.update()

    def _sync_cursor(self) -> None:
        active = self._ruler_mode or self._perspective_mode or self._wb_mode
        self.setCursor(Qt.CursorShape.CrossCursor if active else Qt.CursorShape.ArrowCursor)

    def set_ruler_segment_px(
        self,
        p0: tuple[float, float],
        p1: tuple[float, float],
    ) -> None:
        """Programmatically set a ruler calibration segment in source image pixels."""
        self._ruler_start_img = QPointF(p0[0], p0[1])
        self._ruler_end_img = QPointF(p1[0], p1[1])
        self._emit_ruler_measurement()
        self.update()

    def _emit_ruler_measurement(self) -> None:
        if (
            self._source_image is None
            or self._ruler_start_img is None
            or self._ruler_end_img is None
        ):
            return
        dx = self._ruler_end_img.x() - self._ruler_start_img.x()
        dy = self._ruler_end_img.y() - self._ruler_start_img.y()
        dist_px = math.hypot(dx, dy)
        crop_w_px = self._crop_norm[2] * self._source_image.width
        if dist_px > 2.0 and crop_w_px > 1.0:
            self.ruler_measured.emit(dist_px, crop_w_px)

    def _widget_to_image_px(self, pos: QPointF) -> QPointF | None:
        if (
            self._source_image is None
            or self._img_rect.width() <= 0
            or self._img_rect.height() <= 0
        ):
            return None
        nx = (pos.x() - self._img_rect.left()) / self._img_rect.width()
        ny = (pos.y() - self._img_rect.top()) / self._img_rect.height()
        nx = max(0.0, min(1.0, nx))
        ny = max(0.0, min(1.0, ny))
        return QPointF(nx * self._source_image.width, ny * self._source_image.height)

    def _image_px_to_widget(self, pt: QPointF) -> QPointF:
        assert self._source_image is not None
        nx = pt.x() / max(1, self._source_image.width)
        ny = pt.y() / max(1, self._source_image.height)
        return QPointF(
            self._img_rect.left() + nx * self._img_rect.width(),
            self._img_rect.top() + ny * self._img_rect.height(),
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            img_pt = self._widget_to_image_px(event.position())
            if self._wb_mode and img_pt is not None and self._source_image is not None:
                px_x = max(0, min(self._source_image.width - 1, int(img_pt.x())))
                px_y = max(0, min(self._source_image.height - 1, int(img_pt.y())))
                rgb = self._source_image.getpixel((px_x, px_y))
                assert isinstance(rgb, tuple)
                self.white_balance_sampled.emit((int(rgb[0]), int(rgb[1]), int(rgb[2])))
                event.accept()
                return
            if self._perspective_mode and img_pt is not None:
                self._perspective_corners.append(img_pt)
                self.update()
                if len(self._perspective_corners) == 4:
                    pts = [(p.x(), p.y()) for p in self._perspective_corners]
                    self._perspective_corners.clear()
                    self.perspective_corners_selected.emit(pts)
                event.accept()
                return
            if self._ruler_mode and img_pt is not None:
                self._ruler_start_img = img_pt
                self._ruler_end_img = img_pt
                self._dragging_ruler = True
                self.update()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging_ruler:
            img_pt = self._widget_to_image_px(event.position())
            if img_pt is not None:
                self._ruler_end_img = img_pt
                self._emit_ruler_measurement()
                self.update()
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging_ruler and event.button() == Qt.MouseButton.LeftButton:
            self._dragging_ruler = False
            self._emit_ruler_measurement()
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        win_bg = self.palette().window().color()
        is_dark = win_bg.lightness() < 128
        bg_col = QColor("#262930") if is_dark else QColor("#E5E7EB")
        fg_col = QColor("#9CA3AF") if is_dark else QColor("#6B7280")
        painter.fillRect(self.rect(), bg_col)

        if self._display_pixmap is None or self._source_image is None:
            painter.setPen(fg_col)
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Choose a swatch image\n(or leave blank for solid)",
            )
            painter.end()
            return

        pad = 6.0
        avail = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)
        pix_w = float(self._display_pixmap.width())
        pix_h = float(self._display_pixmap.height())
        scale = min(avail.width() / max(1.0, pix_w), avail.height() / max(1.0, pix_h))
        dw, dh = pix_w * scale, pix_h * scale
        ox = avail.left() + (avail.width() - dw) / 2.0
        oy = avail.top() + (avail.height() - dh) / 2.0
        self._img_rect = QRectF(ox, oy, dw, dh)

        painter.drawPixmap(self._img_rect.toRect(), self._display_pixmap)

        # Crop box overlay
        nx, ny, nw, nh = self._crop_norm
        crop_rect = QRectF(ox + nx * dw, oy + ny * dh, nw * dw, nh * dh)
        painter.setPen(QPen(QColor("#2563EB"), 2.0, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(crop_rect)

        # Calibration ruler segment
        if self._ruler_start_img is not None and self._ruler_end_img is not None:
            w0 = self._image_px_to_widget(self._ruler_start_img)
            w1 = self._image_px_to_widget(self._ruler_end_img)
            painter.setPen(QPen(QColor("#EF4444"), 2.5))
            painter.drawLine(w0, w1)
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawEllipse(w0, 4.0, 4.0)
            painter.drawEllipse(w1, 4.0, 4.0)

        # 4-corner perspective markers
        if self._perspective_corners:
            painter.setPen(QPen(QColor("#10B981"), 2.0))
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            w_pts = [self._image_px_to_widget(pt) for pt in self._perspective_corners]
            for i in range(len(w_pts) - 1):
                painter.drawLine(w_pts[i], w_pts[i + 1])
            for pt in w_pts:
                painter.drawEllipse(pt, 5.0, 5.0)

        painter.end()


class SwatchTilePreviewWidget(QWidget):
    """Live 3x3 repeat preview so users can check tiling seams before importing."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(180, 180)
        self._tile_pixmap: QPixmap | None = None
        self._solid_hex: str = "#2B4C7E"

    def set_tile_image(self, img: Image.Image | None, *, solid_hex: str = "#CCCCCC") -> None:
        self._solid_hex = solid_hex
        self._tile_pixmap = _pil_to_qpixmap(img) if img is not None else None
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        side = min(self.width(), self.height()) - 8
        ox = (self.width() - side) // 2
        oy = (self.height() - side) // 2
        frame = QRectF(ox, oy, side, side)

        if self._tile_pixmap is None:
            col = QColor(self._solid_hex)
            if not col.isValid():
                col = QColor("#CCCCCC")
            painter.fillRect(frame, col)
        else:
            cell = side / 3.0
            for r in range(3):
                for c in range(3):
                    cell_rect = QRectF(ox + c * cell, oy + r * cell, cell, cell)
                    painter.drawPixmap(cell_rect.toRect(), self._tile_pixmap)
            # Subtle 3x3 guide hairlines
            painter.setPen(QPen(QColor(255, 255, 255, 110), 1.0, Qt.PenStyle.DotLine))
            for i in (1, 2):
                painter.drawLine(
                    QPointF(ox + i * cell, oy), QPointF(ox + i * cell, oy + side)
                )
                painter.drawLine(
                    QPointF(ox, oy + i * cell), QPointF(ox + side, oy + i * cell)
                )

        painter.setPen(QPen(QColor("#374151"), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(frame)
        painter.end()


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
