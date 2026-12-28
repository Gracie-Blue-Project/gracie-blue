from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import QuiltDocument
from gracie_blue.operations.cut_nesting import (
    CUTTER_BED_PRESETS,
    CutSheetConfig,
    GrainMode,
    NestedCutPlan,
    NestedCutSheet,
    build_nested_cut_plan,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.preflight_dialog import PreflightCheckDialog
from gracie_blue.ui.theme import resolve_parent_palette


class CutterSheetPreviewWidget(QWidget):
    """Live 2D CAM preview showing cut lines (#FF0000), score lines (#0000FF), and calibration."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(460, 380)
        self._sheet: NestedCutSheet | None = None
        self._include_score_lines: bool = True
        self._include_labels: bool = True

    def set_sheet(
        self,
        sheet: NestedCutSheet | None,
        *,
        include_score_lines: bool = True,
        include_labels: bool = True,
    ) -> None:
        self._sheet = sheet
        self._include_score_lines = include_score_lines
        self._include_labels = include_labels
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: ARG002
        pal = resolve_parent_palette(self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(pal.canvas_surround))

        sheet = self._sheet
        if sheet is None or sheet.sheet_width_in <= 0 or sheet.sheet_height_in <= 0:
            painter.setPen(QColor(pal.text_secondary))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No cut pieces found for the current settings.",
            )
            painter.end()
            return

        pad = 20.0
        avail_w = max(40.0, self.width() - 2.0 * pad)
        avail_h = max(40.0, self.height() - 2.0 * pad)
        scale = min(avail_w / sheet.sheet_width_in, avail_h / sheet.sheet_height_in)
        draw_w = sheet.sheet_width_in * scale
        draw_h = sheet.sheet_height_in * scale
        ox = (self.width() - draw_w) * 0.5
        oy = (self.height() - draw_h) * 0.5

        sheet_rect = QRectF(ox, oy, draw_w, draw_h)
        painter.fillRect(sheet_rect, QColor("#FFFFFF"))
        painter.setPen(QPen(QColor("#64748B"), 1.3))
        painter.drawRect(sheet_rect)

        if sheet.margin_in > 1e-6:
            m_rect = QRectF(
                ox + sheet.margin_in * scale,
                oy + sheet.margin_in * scale,
                max(0.0, draw_w - 2.0 * sheet.margin_in * scale),
                max(0.0, draw_h - 2.0 * sheet.margin_in * scale),
            )
            painter.setPen(QPen(QColor("#CBD5E1"), 1.0, Qt.PenStyle.DashLine))
            painter.drawRect(m_rect)

        if sheet.calibration_rect_in is not None:
            cx, cy, cw, ch = sheet.calibration_rect_in
            cal_rect = QRectF(ox + cx * scale, oy + cy * scale, cw * scale, ch * scale)
            painter.setBrush(QBrush(QColor(0, 170, 0, 20)))
            painter.setPen(QPen(QColor("#00AA00"), 1.3))
            painter.drawRect(cal_rect)
            painter.setPen(QColor("#008800"))
            painter.drawText(cal_rect, Qt.AlignmentFlag.AlignCenter, '1"')

        # Score seam lines (#0000FF dashed)
        if self._include_score_lines:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#0000FF"), 1.1, Qt.PenStyle.DashLine))
            for piece in sheet.pieces:
                if len(piece.score_outline_in) >= 3:
                    pts = [
                        QPointF(ox + x * scale, oy + y * scale)
                        for x, y in piece.score_outline_in
                    ]
                    painter.drawPolygon(QPolygonF(pts))
                for h_ring in piece.score_holes_in:
                    if len(h_ring) >= 3:
                        h_pts = [QPointF(ox + x * scale, oy + y * scale) for x, y in h_ring]
                        painter.drawPolygon(QPolygonF(h_pts))

        # Cut outlines (#FF0000 hairline with subtle fabric fill)
        fill_col = QColor(sheet.color_hex)
        fill_alpha = (
            QColor(fill_col.red(), fill_col.green(), fill_col.blue(), 42)
            if fill_col.isValid()
            else QColor(200, 200, 200, 42)
        )
        painter.setBrush(QBrush(fill_alpha))
        painter.setPen(QPen(QColor("#FF0000"), 1.4))
        for piece in sheet.pieces:
            if len(piece.cut_outline_in) < 3:
                continue
            cut_pts = [QPointF(ox + x * scale, oy + y * scale) for x, y in piece.cut_outline_in]
            if piece.cut_holes_in:
                path = QPainterPath()
                path.setFillRule(Qt.FillRule.OddEvenFill)
                path.addPolygon(QPolygonF(cut_pts))
                for h_ring in piece.cut_holes_in:
                    if len(h_ring) >= 3:
                        path.addPolygon(
                            QPolygonF([QPointF(ox + x * scale, oy + y * scale) for x, y in h_ring])
                        )
                painter.drawPath(path)
            else:
                painter.drawPolygon(QPolygonF(cut_pts))

        if self._include_labels:
            f = QFont("Sans Serif")
            f.setPixelSize(max(9, min(12, int(scale * 0.25))))
            painter.setFont(f)
            painter.setPen(QColor("#111827"))
            for piece in sheet.pieces:
                lx, ly = piece.label_pos_in
                box = QRectF(ox + lx * scale - 40, oy + ly * scale - 12, 80, 24)
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, piece.label)

        painter.end()


class ExportCutterSheetsDialog(QDialog):
    """Interactive export dialog for 2D nested Laser / Digital Cutter SVG & DXF cut sheets."""

    jump_to_layer_requested = Signal(str)

    def __init__(
        self,
        document: QuiltDocument,
        *,
        library_repo: LibraryRepository | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._library_repo = library_repo
        self._plan: NestedCutPlan | None = None
        self.setWindowTitle(f"Export Laser / Digital Cutter Cut-Sheets — {document.name}")
        self.resize(1020, 620)

        root = QHBoxLayout(self)
        root.setSpacing(12)

        # Left settings column
        left_col = QVBoxLayout()
        left_col.setSpacing(8)

        bed_group = QGroupBox("Sheet / Cutting Mat Setup")
        bed_form = QFormLayout(bed_group)
        self.bed_preset_combo = QComboBox()
        for preset in CUTTER_BED_PRESETS:
            self.bed_preset_combo.addItem(preset.name, preset.key)
        default_idx = self.bed_preset_combo.findData("laser_24x18")
        if default_idx >= 0:
            self.bed_preset_combo.setCurrentIndex(default_idx)
        self.bed_preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        bed_form.addRow("Bed Preset:", self.bed_preset_combo)

        size_row = QHBoxLayout()
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(4.0, 120.0)
        self.width_spin.setValue(24.0)
        self.width_spin.setSuffix('"')
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(4.0, 120.0)
        self.height_spin.setValue(18.0)
        self.height_spin.setSuffix('"')
        size_row.addWidget(self.width_spin)
        size_row.addWidget(QLabel("×"))
        size_row.addWidget(self.height_spin)
        bed_form.addRow("Bed Size:", size_row)

        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0.0, 2.0)
        self.margin_spin.setSingleStep(0.05)
        self.margin_spin.setValue(0.25)
        self.margin_spin.setSuffix('"')
        bed_form.addRow("Edge Margin:", self.margin_spin)
        left_col.addWidget(bed_group)

        cut_group = QGroupBox("Cut Allowance, Kerf and Grain")
        cut_form = QFormLayout(cut_group)
        self.seam_spin = QDoubleSpinBox()
        self.seam_spin.setRange(0.0, 1.0)
        self.seam_spin.setDecimals(3)
        self.seam_spin.setSingleStep(0.0625)
        self.seam_spin.setValue(float(document.seam_allowance_in))
        self.seam_spin.setSuffix('"')
        cut_form.addRow("Seam Allowance:", self.seam_spin)

        self.kerf_spin = QDoubleSpinBox()
        self.kerf_spin.setRange(0.0, 1.0)
        self.kerf_spin.setDecimals(3)
        self.kerf_spin.setSingleStep(0.025)
        self.kerf_spin.setValue(0.125)
        self.kerf_spin.setSuffix('"')
        cut_form.addRow("Kerf / Gap:", self.kerf_spin)

        self.grain_combo = QComboBox()
        self.grain_combo.addItem("0° / 180° Grain-Locked", "locked_0_180")
        self.grain_combo.addItem("90° Rotation Allowed (Default)", "rot_90")
        self.grain_combo.addItem("Free 45° Nesting Rotation", "free")
        self.grain_combo.setCurrentIndex(1)
        cut_form.addRow("Grain Mode:", self.grain_combo)

        self.dog_ear_check = QCheckBox("Blunt sharp dog-ear tips (mitre limit)")
        self.dog_ear_check.setChecked(True)
        cut_form.addRow("", self.dog_ear_check)
        left_col.addWidget(cut_group)

        out_group = QGroupBox("CAM Layers and Output Formats")
        out_layout = QVBoxLayout(out_group)
        self.score_lines_check = QCheckBox("Include blue dashed seam score lines (#0000FF)")
        self.score_lines_check.setChecked(True)
        self.labels_check = QCheckBox("Include piece ID labels")
        self.labels_check.setChecked(True)
        self.calibration_check = QCheckBox('Include 1" × 1" calibration square')
        self.calibration_check.setChecked(True)
        self.include_hidden_check = QCheckBox("Include hidden layers")
        self.svg_check = QCheckBox("Export SVG (.svg) cut sheets")
        self.svg_check.setChecked(True)
        self.dxf_check = QCheckBox("Export AutoCAD R12 DXF (.dxf) cut sheets")
        self.dxf_check.setChecked(True)
        for cb in (
            self.score_lines_check,
            self.labels_check,
            self.calibration_check,
            self.include_hidden_check,
            self.svg_check,
            self.dxf_check,
        ):
            out_layout.addWidget(cb)
        left_col.addWidget(out_group)

        self.update_preview_btn = QPushButton("Re-Nest and Refresh Preview")
        self.update_preview_btn.clicked.connect(self.refresh_preview)
        self.preflight_btn = QPushButton("Run Pre-Flight Check…")
        self.preflight_btn.clicked.connect(self._on_open_preflight)
        left_col.addWidget(self.update_preview_btn)
        left_col.addWidget(self.preflight_btn)
        left_col.addStretch(1)

        btn_row = QHBoxLayout()
        self.cancel_btn = QPushButton("Cancel")
        self.export_btn = QPushButton("Choose Folder and Export…")
        self.export_btn.setDefault(True)
        self.cancel_btn.clicked.connect(self.reject)
        self.export_btn.clicked.connect(self._on_accept_clicked)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.export_btn)
        left_col.addLayout(btn_row)

        # Right live sheet preview column
        right_col = QVBoxLayout()
        sheet_row = QHBoxLayout()
        sheet_row.addWidget(QLabel("Preview Sheet:"))
        self.sheet_combo = QComboBox()
        self.sheet_combo.currentIndexChanged.connect(self._on_sheet_changed)
        sheet_row.addWidget(self.sheet_combo, 1)
        self.summary_label = QLabel()
        sheet_row.addWidget(self.summary_label)
        right_col.addLayout(sheet_row)

        self.preview_widget = CutterSheetPreviewWidget(self)
        right_col.addWidget(self.preview_widget, 1)

        legend = QLabel(
            "Legend: Red (#FF0000) = Outer/Hole Cut Line | "
            "Blue Dashed (#0000FF) = Finished Seam Score | "
            'Green = 1" Scale Square'
        )
        legend.setWordWrap(True)
        right_col.addWidget(legend)

        root.addLayout(left_col, 0)
        root.addLayout(right_col, 1)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self.refresh_preview)

        self.score_lines_check.toggled.connect(self._on_sheet_changed)
        self.labels_check.toggled.connect(self._on_sheet_changed)
        for sig in (
            self.calibration_check.toggled,
            self.include_hidden_check.toggled,
            self.dog_ear_check.toggled,
            self.grain_combo.currentIndexChanged,
            self.width_spin.valueChanged,
            self.height_spin.valueChanged,
            self.margin_spin.valueChanged,
            self.seam_spin.valueChanged,
            self.kerf_spin.valueChanged,
        ):
            sig.connect(self._schedule_refresh_preview)

        self.refresh_preview()

    def _schedule_refresh_preview(self) -> None:
        self._preview_timer.start()

    def _on_preset_changed(self) -> None:
        key = str(self.bed_preset_combo.currentData() or "")
        preset = next((p for p in CUTTER_BED_PRESETS if p.key == key), None)
        if preset is None:
            return
        self.width_spin.setValue(preset.width_in)
        self.height_spin.setValue(preset.height_in)
        self.refresh_preview()

    def build_config(self) -> CutSheetConfig:
        gmode: GrainMode = str(self.grain_combo.currentData() or "rot_90")  # type: ignore[assignment]
        return CutSheetConfig(
            sheet_width_in=float(self.width_spin.value()),
            sheet_height_in=float(self.height_spin.value()),
            margin_in=float(self.margin_spin.value()),
            seam_allowance_in=float(self.seam_spin.value()),
            kerf_spacing_in=float(self.kerf_spin.value()),
            grain_mode=gmode,
            blunt_dog_ears=self.dog_ear_check.isChecked(),
            include_score_lines=self.score_lines_check.isChecked(),
            include_labels=self.labels_check.isChecked(),
            include_calibration_square=self.calibration_check.isChecked(),
            include_hidden=self.include_hidden_check.isChecked(),
        )

    def selected_formats(self) -> tuple[str, ...]:
        fmts: list[str] = []
        if self.svg_check.isChecked():
            fmts.append("svg")
        if self.dxf_check.isChecked():
            fmts.append("dxf")
        return tuple(fmts)

    def plan(self) -> NestedCutPlan:
        if self._plan is None or self._preview_timer.isActive():
            return self.refresh_preview()
        return self._plan

    def refresh_preview(self) -> NestedCutPlan:
        self._preview_timer.stop()
        cfg = self.build_config()
        self._plan = build_nested_cut_plan(self._document, cfg)
        self.sheet_combo.blockSignals(True)
        self.sheet_combo.clear()
        for sh in self._plan.sheets:
            self.sheet_combo.addItem(
                f"#{sh.global_sheet_number}: {sh.fabric_name} (Sheet {sh.sheet_index}, "
                f"{len(sh.pieces)} pcs, {sh.utilization_pct:.0f}%)",
                sh.global_sheet_number,
            )
        self.sheet_combo.blockSignals(False)
        oversized_note = (
            f" | Oversized: {len(self._plan.oversized_piece_ids)}"
            if self._plan.oversized_piece_ids
            else ""
        )
        self.summary_label.setText(
            f"{len(self._plan.sheets)} sheet(s) | {self._plan.total_piece_count} pcs | "
            f"Avg util {self._plan.average_utilization_pct:.1f}%{oversized_note}"
        )
        self._on_sheet_changed()
        return self._plan

    def _on_sheet_changed(self) -> None:
        if self._plan is None or not self._plan.sheets:
            self.preview_widget.set_sheet(None)
            return
        idx = self.sheet_combo.currentIndex()
        sheets = self._plan.sheets
        sheet = sheets[idx] if 0 <= idx < len(sheets) else sheets[0]
        self.preview_widget.set_sheet(
            sheet,
            include_score_lines=self.score_lines_check.isChecked(),
            include_labels=self.labels_check.isChecked(),
        )

    def _on_open_preflight(self) -> None:
        dlg = PreflightCheckDialog(
            self._document,
            library_repo=self._library_repo,
            parent=self,
        )

        def _forward_jump(layer_id: str) -> None:
            self.jump_to_layer_requested.emit(layer_id)
            dlg.reject()

        dlg.jump_to_layer_requested.connect(_forward_jump)
        dlg.exec()

    def _on_accept_clicked(self) -> None:
        if not self.selected_formats():
            QMessageBox.information(
                self,
                "Select Export Format",
                "Select at least one output format (SVG or DXF).",
            )
            return
        if self.plan().total_piece_count == 0:
            QMessageBox.information(
                self,
                "No Cut Pieces",
                "There are no visible cut pieces to export.",
            )
            return
        self.accept()
