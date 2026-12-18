"""Left-hand scrollable controls panel builder for PhotoToQuiltDialog."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.ui.designer_common import configure_compact_combo, configure_wrapping_label
from gracie_blue.ui.theme import StudioPalette

if TYPE_CHECKING:
    from gracie_blue.ui.photo_quilt.dialog import PhotoToQuiltDialog


def _make_slider_row(
    lo: int,
    hi: int,
    default: int,
    suffix: str,
    *,
    scale: float = 1.0,
) -> tuple[QSlider, QWidget]:
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(lo, hi)
    slider.setValue(default)
    val_lbl = QLabel()
    val_lbl.setMinimumWidth(38)
    val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    val_lbl.setProperty("role", "numeric")

    def _fmt(v: int) -> str:
        if scale != 1.0:
            return f"{v * scale:.1f}"
        return f"{v}{suffix}"

    val_lbl.setText(_fmt(default))
    slider.valueChanged.connect(lambda v: val_lbl.setText(_fmt(v)))
    row.addWidget(slider, 1)
    row.addWidget(val_lbl)
    return (slider, w)


def build_controls_scroll_area(dialog: PhotoToQuiltDialog, pal: StudioPalette) -> QScrollArea:
    """Build the scrollable left controls column and bind widgets onto ``dialog``."""
    left_scroll = QScrollArea()
    left_scroll.setWidgetResizable(True)
    left_scroll.setMinimumWidth(340)
    left_panel = QWidget()
    left_layout = QVBoxLayout(left_panel)
    left_layout.setContentsMargins(2, 2, 6, 2)
    left_layout.setSpacing(8)

    # Shared Fabric & Photo Settings
    shared_group = QGroupBox("Fabric Pool && Photo Framing")
    shared_form = QFormLayout(shared_group)
    dialog.name_edit = QLineEdit("Photo Quilt")
    dialog.pool_combo = QComboBox()
    configure_compact_combo(dialog.pool_combo, min_chars=8)
    dialog.pool_combo.addItem("Solids & Blenders (Library)", "solids")
    dialog.pool_combo.addItem("My Personal Stash Only", "stash")
    dialog.pool_combo.addItem("Full Fabric Library", "all")
    dialog.max_fabrics_spin = QSpinBox()
    dialog.max_fabrics_spin.setRange(2, 28)
    dialog.max_fabrics_spin.setValue(12)
    dialog.fit_mode_combo = QComboBox()
    configure_compact_combo(dialog.fit_mode_combo, min_chars=8)
    dialog.fit_mode_combo.addItem("Center Crop (Preserve Aspect)", "crop")
    dialog.fit_mode_combo.addItem("Fit Entire Image", "fit")
    dialog.fit_mode_combo.currentIndexChanged.connect(dialog._sync_framing_overlay)
    dialog.match_value_check = QCheckBox("Match by Value (Monochrome)")
    dialog.match_value_check.setToolTip(
        "Match tonal light/dark values instead of hue — great for dramatic portrait quilts"
    )
    shared_form.addRow("Title:", dialog.name_edit)
    shared_form.addRow("Fabric Pool:", dialog.pool_combo)
    shared_form.addRow("Max Fabrics:", dialog.max_fabrics_spin)
    shared_form.addRow("Framing:", dialog.fit_mode_combo)
    shared_form.addRow(dialog.match_value_check)
    left_layout.addWidget(shared_group)

    # Photo Adjustments & Detail Weighting
    adj_group = QGroupBox("Photo Adjustments && Focus Weight")
    adj_form = QFormLayout(adj_group)
    dialog.brightness_slider, bright_row = _make_slider_row(50, 150, 100, "%")
    dialog.contrast_slider, contrast_row = _make_slider_row(50, 180, 100, "%")
    dialog.saturation_slider, sat_row = _make_slider_row(0, 200, 100, "%")
    dialog.smooth_slider, smooth_row = _make_slider_row(0, 30, 0, "", scale=0.1)

    dialog.focus_weight_spin = QDoubleSpinBox()
    dialog.focus_weight_spin.setRange(2.0, 6.0)
    dialog.focus_weight_spin.setSingleStep(0.5)
    dialog.focus_weight_spin.setDecimals(1)
    dialog.focus_weight_spin.setSuffix("×")
    dialog.focus_weight_spin.setValue(4.0)
    dialog.focus_weight_spin.setToolTip(
        "Multiplier for Focus Box / Brush regions when allocating FPP detail and palette"
    )

    dialog.reset_adjustments_btn = QPushButton("Reset Adjustments")
    dialog.reset_adjustments_btn.setProperty("compact", True)
    dialog.reset_adjustments_btn.clicked.connect(dialog._on_reset_adjustments)

    adj_form.addRow("Brightness:", bright_row)
    adj_form.addRow("Contrast:", contrast_row)
    adj_form.addRow("Saturation:", sat_row)
    adj_form.addRow("Pre-Smooth:", smooth_row)
    adj_form.addRow("Focus Weight:", dialog.focus_weight_spin)
    adj_form.addRow("", dialog.reset_adjustments_btn)
    left_layout.addWidget(adj_group)

    # Mode Tabs: 0 = Mosaic Quilt, 1 = Geometric FPP Pattern
    dialog.mode_tabs = QTabWidget()

    # Tab 0: Mosaic / Postage-Stamp, HST, QST, Brick, Hex
    mosaic_tab = QWidget()
    mosaic_form = QFormLayout(mosaic_tab)
    dialog.mosaic_cols_spin = QSpinBox()
    dialog.mosaic_cols_spin.setRange(6, 72)
    dialog.mosaic_cols_spin.setValue(24)
    dialog.mosaic_cols_spin.valueChanged.connect(dialog._sync_framing_overlay)
    dialog.mosaic_rows_spin = QSpinBox()
    dialog.mosaic_rows_spin.setRange(6, 72)
    dialog.mosaic_rows_spin.setValue(24)
    dialog.mosaic_rows_spin.valueChanged.connect(dialog._sync_framing_overlay)
    dialog.mosaic_cell_spin = QDoubleSpinBox()
    dialog.mosaic_cell_spin.setRange(0.5, 12.0)
    dialog.mosaic_cell_spin.setDecimals(2)
    dialog.mosaic_cell_spin.setSingleStep(0.5)
    dialog.mosaic_cell_spin.setSuffix('"')
    dialog.mosaic_cell_spin.setValue(2.0)

    dialog.mosaic_style_combo = QComboBox()
    configure_compact_combo(dialog.mosaic_style_combo, min_chars=10)
    dialog.mosaic_style_combo.addItem("Solid Squares (Postage Stamp)", "square")
    dialog.mosaic_style_combo.addItem("Squares + Half-Square Triangles", "hst")
    dialog.mosaic_style_combo.addItem("Quarter-Square Triangles (QST)", "qst")
    dialog.mosaic_style_combo.addItem("Brick / Subway Tile", "brick")
    dialog.mosaic_style_combo.addItem("Hexagon Mosaic", "hex")
    dialog.mosaic_style_combo.currentIndexChanged.connect(dialog._sync_mosaic_style_ui)

    dialog.mosaic_dither_check = QCheckBox("Error-Diffusion Dithering")
    dialog.mosaic_dither_check.setToolTip(
        "Blend transitions across limited fabric palettes using Floyd-Steinberg dithering"
    )
    mosaic_form.addRow("Grid Columns:", dialog.mosaic_cols_spin)
    mosaic_form.addRow("Grid Rows:", dialog.mosaic_rows_spin)
    mosaic_form.addRow("Unit Size:", dialog.mosaic_cell_spin)
    mosaic_form.addRow("Piece Style:", dialog.mosaic_style_combo)
    mosaic_form.addRow(dialog.mosaic_dither_check)
    dialog.mode_tabs.addTab(mosaic_tab, "Mosaic Quilt")

    # Tab 1: Zero-Y-Seam BSP Photo-to-FPP
    fpp_tab = QWidget()
    fpp_form = QFormLayout(fpp_tab)
    dialog.fpp_width_spin = QDoubleSpinBox()
    dialog.fpp_width_spin.setRange(4.0, 120.0)
    dialog.fpp_width_spin.setDecimals(1)
    dialog.fpp_width_spin.setSuffix('"')
    dialog.fpp_width_spin.setValue(24.0)
    dialog.fpp_width_spin.valueChanged.connect(dialog._sync_framing_overlay)
    dialog.fpp_height_spin = QDoubleSpinBox()
    dialog.fpp_height_spin.setRange(4.0, 120.0)
    dialog.fpp_height_spin.setDecimals(1)
    dialog.fpp_height_spin.setSuffix('"')
    dialog.fpp_height_spin.setValue(24.0)
    dialog.fpp_height_spin.valueChanged.connect(dialog._sync_framing_overlay)

    dialog.fpp_section_mode_combo = QComboBox()
    configure_compact_combo(dialog.fpp_section_mode_combo, min_chars=10)
    dialog.fpp_section_mode_combo.addItem("Organic Shapes (No Grid — Auto-Angles)", "organic")
    dialog.fpp_section_mode_combo.addItem("Regular Grid (Cols × Rows)", "grid")
    dialog.fpp_section_mode_combo.setToolTip(
        "Organic mode creates natural angled polygonal sections following the photo's edges; "
        "Grid mode slices into regular rectangular subsections"
    )
    dialog.fpp_section_mode_combo.currentIndexChanged.connect(dialog._sync_fpp_section_mode_ui)

    dialog.fpp_target_sections_spin = QSpinBox()
    dialog.fpp_target_sections_spin.setRange(2, 64)
    dialog.fpp_target_sections_spin.setValue(12)

    dialog.fpp_layout_combo = QComboBox()
    configure_compact_combo(dialog.fpp_layout_combo, min_chars=10)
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
        dialog.fpp_layout_combo.addItem(lbl, dims)
    dialog.fpp_layout_combo.setCurrentIndex(3)
    dialog.fpp_layout_combo.currentIndexChanged.connect(dialog._on_fpp_preset_changed)

    sec_grid_widget = QWidget()
    sec_grid_row = QHBoxLayout(sec_grid_widget)
    sec_grid_row.setContentsMargins(0, 0, 0, 0)
    dialog.fpp_sec_cols_spin = QSpinBox()
    dialog.fpp_sec_cols_spin.setRange(1, 8)
    dialog.fpp_sec_cols_spin.setValue(2)
    dialog.fpp_sec_rows_spin = QSpinBox()
    dialog.fpp_sec_rows_spin.setRange(1, 8)
    dialog.fpp_sec_rows_spin.setValue(2)
    sec_grid_row.addWidget(dialog.fpp_sec_cols_spin)
    sec_grid_row.addWidget(QLabel("×"))
    sec_grid_row.addWidget(dialog.fpp_sec_rows_spin)
    sec_grid_row.addStretch(1)
    dialog._fpp_grid_widget = sec_grid_widget

    dialog.fpp_min_piece_spin = QDoubleSpinBox()
    dialog.fpp_min_piece_spin.setRange(0.35, 3.0)
    dialog.fpp_min_piece_spin.setDecimals(2)
    dialog.fpp_min_piece_spin.setSingleStep(0.125)
    dialog.fpp_min_piece_spin.setSuffix('"')
    dialog.fpp_min_piece_spin.setValue(0.75)

    dialog.fpp_auto_pieces_check = QCheckBox("Auto-Split Sewable Pieces")
    dialog.fpp_auto_pieces_check.setChecked(True)
    dialog.fpp_auto_pieces_check.toggled.connect(dialog._on_fpp_auto_toggled)

    dialog.fpp_pieces_spin = QSpinBox()
    dialog.fpp_pieces_spin.setRange(2, 64)
    dialog.fpp_pieces_spin.setValue(16)
    dialog.fpp_pieces_spin.setEnabled(False)

    fpp_note = QLabel(
        "Organic mode follows the photo's real angles with zero Y-seams, true angled 1/4\" "
        "seam allowances, and tree-ordered joining instructions."
    )
    configure_wrapping_label(fpp_note)
    fpp_note.setProperty("role", "muted")
    fpp_note.setStyleSheet(f"color: {pal.text_secondary};")
    dialog._fpp_form = fpp_form
    fpp_form.addRow("Finished Width:", dialog.fpp_width_spin)
    fpp_form.addRow("Finished Height:", dialog.fpp_height_spin)
    fpp_form.addRow("Section Style:", dialog.fpp_section_mode_combo)
    fpp_form.addRow("Target Sections:", dialog.fpp_target_sections_spin)
    fpp_form.addRow("Grid Preset:", dialog.fpp_layout_combo)
    fpp_form.addRow("Grid Cols × Rows:", dialog._fpp_grid_widget)
    fpp_form.addRow("Min Piece Size:", dialog.fpp_min_piece_spin)
    fpp_form.addRow(dialog.fpp_auto_pieces_check)
    fpp_form.addRow("Max Pcs / Sec:", dialog.fpp_pieces_spin)
    fpp_form.addRow(fpp_note)
    dialog.mode_tabs.addTab(fpp_tab, "Geometric FPP")
    dialog._sync_fpp_section_mode_ui()

    left_layout.addWidget(dialog.mode_tabs)
    left_layout.addStretch(1)
    left_scroll.setWidget(left_panel)
    return left_scroll


def build_preview_toolbar(dialog: PhotoToQuiltDialog) -> QVBoxLayout:
    """Build the Crop / Focus / Inspection preview toolbar and bind onto ``dialog``."""
    toolbar_box = QVBoxLayout()
    toolbar_box.setContentsMargins(0, 0, 0, 0)
    toolbar_box.setSpacing(4)

    tools_row = QHBoxLayout()
    tools_row.setSpacing(4)
    dialog.mode_crop_btn = QPushButton("Crop")
    dialog.mode_crop_btn.setProperty("compact", True)
    dialog.mode_crop_btn.setCheckable(True)
    dialog.mode_crop_btn.setChecked(True)
    dialog.mode_focus_box_btn = QPushButton("Focus Box")
    dialog.mode_focus_box_btn.setProperty("compact", True)
    dialog.mode_focus_box_btn.setCheckable(True)
    dialog.mode_focus_brush_btn = QPushButton("Focus Brush")
    dialog.mode_focus_brush_btn.setProperty("compact", True)
    dialog.mode_focus_brush_btn.setCheckable(True)

    dialog._tool_group = QButtonGroup(dialog)
    dialog._tool_group.setExclusive(True)
    dialog._tool_group.addButton(dialog.mode_crop_btn, 0)
    dialog._tool_group.addButton(dialog.mode_focus_box_btn, 1)
    dialog._tool_group.addButton(dialog.mode_focus_brush_btn, 2)
    dialog.mode_crop_btn.clicked.connect(lambda: dialog._set_canvas_mode("crop"))
    dialog.mode_focus_box_btn.clicked.connect(lambda: dialog._set_canvas_mode("focus_box"))
    dialog.mode_focus_brush_btn.clicked.connect(lambda: dialog._set_canvas_mode("focus_brush"))

    dialog.brush_size_slider = QSlider(Qt.Orientation.Horizontal)
    dialog.brush_size_slider.setRange(2, 18)
    dialog.brush_size_slider.setValue(6)
    dialog.brush_size_slider.setFixedWidth(72)
    dialog.brush_size_slider.setVisible(False)
    dialog.brush_size_slider.setToolTip("Focus brush radius")
    dialog.brush_size_slider.valueChanged.connect(
        lambda v: dialog.crop_canvas.set_brush_radius_norm(v / 100.0)
    )

    dialog.reset_crop_btn = QPushButton("Reset Crop")
    dialog.reset_crop_btn.setProperty("compact", True)
    dialog.reset_crop_btn.clicked.connect(dialog._on_reset_crop)

    dialog.clear_focus_btn = QPushButton("Clear Focus")
    dialog.clear_focus_btn.setProperty("compact", True)
    dialog.clear_focus_btn.clicked.connect(dialog._on_clear_focus)

    tools_row.addWidget(dialog.mode_crop_btn)
    tools_row.addWidget(dialog.mode_focus_box_btn)
    tools_row.addWidget(dialog.mode_focus_brush_btn)
    tools_row.addWidget(dialog.brush_size_slider)
    tools_row.addWidget(dialog.reset_crop_btn)
    tools_row.addWidget(dialog.clear_focus_btn)
    tools_row.addStretch(1)

    inspect_row = QHBoxLayout()
    inspect_row.setSpacing(6)
    dialog.seams_check = QCheckBox("Seam Lines")
    dialog.seams_check.setChecked(True)
    dialog.seams_check.toggled.connect(lambda chk: dialog.result_canvas.set_show_seams(chk))

    dialog.grayscale_check = QCheckBox("Grayscale")
    dialog.grayscale_check.setToolTip("Value Check: inspect light/dark contrast in grayscale")
    dialog.grayscale_check.toggled.connect(lambda chk: dialog.result_canvas.set_grayscale(chk))

    dialog.split_wipe_check = QCheckBox("Split Wipe")
    dialog.split_wipe_check.setToolTip("Drag divider across preview to compare photo vs quilt")
    dialog.split_wipe_check.toggled.connect(lambda chk: dialog.result_canvas.set_split_wipe(chk))

    dialog.overlay_slider = QSlider(Qt.Orientation.Horizontal)
    dialog.overlay_slider.setRange(0, 100)
    dialog.overlay_slider.setValue(0)
    dialog.overlay_slider.setFixedWidth(74)
    dialog.overlay_slider.setToolTip("Photo ghost overlay opacity (0%–100%)")
    dialog.overlay_slider.valueChanged.connect(
        lambda v: dialog.result_canvas.set_photo_overlay_opacity(v / 100.0)
    )

    inspect_row.addWidget(dialog.seams_check)
    inspect_row.addWidget(dialog.grayscale_check)
    inspect_row.addWidget(dialog.split_wipe_check)
    inspect_row.addWidget(QLabel("Photo:"))
    inspect_row.addWidget(dialog.overlay_slider)
    inspect_row.addStretch(1)

    toolbar_box.addLayout(tools_row)
    toolbar_box.addLayout(inspect_row)
    return toolbar_box


def build_action_buttons(dialog: PhotoToQuiltDialog) -> QHBoxLayout:
    """Build the bottom action button row and bind buttons onto ``dialog``."""
    btn_row = QHBoxLayout()
    btn_row.addStretch(1)
    dialog.create_quilt_btn = QPushButton("Create Mosaic Quilt")
    dialog.create_quilt_btn.setProperty("primary", True)
    dialog.create_quilt_btn.setEnabled(False)
    dialog.create_quilt_btn.clicked.connect(lambda: dialog._finish_with("create_quilt"))

    dialog.open_fpp_designer_btn = QPushButton("Open in FPP Designer…")
    dialog.open_fpp_designer_btn.setEnabled(False)
    dialog.open_fpp_designer_btn.clicked.connect(lambda: dialog._finish_with("open_fpp_designer"))

    dialog.export_fpp_pdf_btn = QPushButton("Export FPP PDF…")
    dialog.export_fpp_pdf_btn.setEnabled(False)
    dialog.export_fpp_pdf_btn.setToolTip(
        "Export Assembly Key + Step-by-Step Joining Instructions + 1:1 Tiled Mirrored Sections"
    )
    dialog.export_fpp_pdf_btn.clicked.connect(dialog._on_export_fpp_pdf)

    dialog.save_fpp_btn = QPushButton("Save to FPP Library")
    dialog.save_fpp_btn.setEnabled(False)
    dialog.save_fpp_btn.clicked.connect(lambda: dialog._finish_with("save_fpp"))

    dialog.place_fpp_btn = QPushButton("Save && Place on Quilt")
    dialog.place_fpp_btn.setProperty("primary", True)
    dialog.place_fpp_btn.setEnabled(False)
    dialog.place_fpp_btn.clicked.connect(lambda: dialog._finish_with("place_fpp"))

    dialog.save_palette_btn = QPushButton("Save Palette…")
    dialog.save_palette_btn.setEnabled(False)
    dialog.save_palette_btn.setToolTip(
        "Save the current photo quilt fabrics as a reusable Color Palette"
    )
    dialog.save_palette_btn.clicked.connect(lambda: dialog.save_current_palette_to_library())

    dialog.cancel_btn = QPushButton("Close")
    dialog.cancel_btn.clicked.connect(dialog.reject)

    btn_row.addWidget(dialog.save_palette_btn)
    btn_row.addWidget(dialog.create_quilt_btn)
    btn_row.addWidget(dialog.export_fpp_pdf_btn)
    btn_row.addWidget(dialog.open_fpp_designer_btn)
    btn_row.addWidget(dialog.save_fpp_btn)
    btn_row.addWidget(dialog.place_fpp_btn)
    btn_row.addWidget(dialog.cancel_btn)
    return btn_row
