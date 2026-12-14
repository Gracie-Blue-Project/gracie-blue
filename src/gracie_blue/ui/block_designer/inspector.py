from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    BLOCK_GEOMETRY_FAMILIES,
    BLOCK_GEOMETRY_LABELS,
    Block,
)
from gracie_blue.ui.designer_common import build_inspector_scroll
from gracie_blue.ui.properties_panel import CollapsibleSection
from gracie_blue.ui.theme import StudioPalette


class BlockInspectorMixin:
    """Right-hand studio inspector builder for BlockDesignerDialog."""

    def _build_inspector_panel(
        self,
        palette: StudioPalette,
        *,
        initial_block: Block | None,
        edit_in_place: bool,
    ) -> QScrollArea:
        inspector_scroll, inspector_host, right_col = build_inspector_scroll(
            palette, min_width=340
        )

        # 1. Block Details
        self.details_section = CollapsibleSection("Block Details", expanded=True)
        self.details_section.set_dark_mode(self._dark_mode)
        details_layout = QVBoxLayout(self.details_section.body)
        details_layout.setContentsMargins(2, 6, 2, 4)
        details_layout.setSpacing(6)

        default_name = ""
        if initial_block is not None:
            default_name = (
                initial_block.name if edit_in_place else f"{initial_block.name} Copy"
            )
        self.name_edit = QLineEdit(default_name)
        self.name_edit.setCursorPosition(0)
        self.name_edit.setPlaceholderText("e.g. Curved Star")
        meta_form = QFormLayout()
        meta_form.setContentsMargins(0, 0, 0, 0)
        meta_form.setSpacing(5)
        meta_form.addRow("Name:", self.name_edit)

        self.shape_combo = QComboBox()
        self.shape_combo.setToolTip(
            "Choose block silhouette: Square/Rectangle, Hexagon, 60° Triangle, or 60° Diamond"
        )
        for fam in BLOCK_GEOMETRY_FAMILIES:
            self.shape_combo.addItem(BLOCK_GEOMETRY_LABELS[fam], fam)
        s_idx = self.shape_combo.findData(self.state.geometry_family)
        self.shape_combo.setCurrentIndex(s_idx if s_idx >= 0 else 0)
        self.shape_combo.currentIndexChanged.connect(self._on_shape_changed)
        meta_form.addRow("Shape:", self.shape_combo)

        self.grid_cols_spin = QSpinBox()
        self.grid_cols_spin.setRange(1, 12)
        self.grid_cols_spin.setValue(self.state.grid_cols)
        self.grid_cols_spin.setToolTip("Horizontal snap grid columns (sets width ratio)")
        self.grid_cols_spin.valueChanged.connect(self._on_grid_spins_changed)

        self.grid_rows_spin = QSpinBox()
        self.grid_rows_spin.setRange(1, 12)
        self.grid_rows_spin.setValue(self.state.grid_rows)
        self.grid_rows_spin.setToolTip("Vertical snap grid rows (sets height ratio)")
        self.grid_rows_spin.valueChanged.connect(self._on_grid_spins_changed)

        self.aspect_badge = QLabel()
        self.aspect_badge.setStyleSheet(f"color: {palette.text_secondary}; font-size: 11px;")

        grid_dims_row = QWidget()
        grid_dims_lay = QHBoxLayout(grid_dims_row)
        grid_dims_lay.setContentsMargins(0, 0, 0, 0)
        grid_dims_lay.setSpacing(4)
        grid_dims_lay.addWidget(self.grid_cols_spin)
        grid_dims_lay.addWidget(QLabel("×"))
        grid_dims_lay.addWidget(self.grid_rows_spin)
        grid_dims_lay.addWidget(self.aspect_badge)
        grid_dims_lay.addStretch(1)
        meta_form.addRow("Grid (C × R):", grid_dims_row)

        self.suggested_size_spin = QDoubleSpinBox()
        self.suggested_size_spin.setMinimumWidth(58)
        self.suggested_size_spin.setRange(0.0, 48.0)
        self.suggested_size_spin.setDecimals(2)
        self.suggested_size_spin.setSingleStep(1.0)
        self.suggested_size_spin.setSuffix('"')
        self.suggested_size_spin.setSpecialValueText("None")
        self.suggested_size_spin.setToolTip(
            'Optional recommended finished block width (e.g. 12" star, 8" 2:1 goose). '
            "Used as default size on Modular grids and shown in library tooltips."
        )
        self.suggested_height_spin = QDoubleSpinBox()
        self.suggested_height_spin.setMinimumWidth(58)
        self.suggested_height_spin.setRange(0.0, 48.0)
        self.suggested_height_spin.setDecimals(2)
        self.suggested_height_spin.setSingleStep(1.0)
        self.suggested_height_spin.setSuffix('"')
        self.suggested_height_spin.setSpecialValueText("Auto")
        self.suggested_height_spin.setToolTip(
            "Optional recommended finished height (auto-matches width × rows/cols when blank)."
        )
        if initial_block is not None and initial_block.suggested_size_in is not None:
            eff_sugg = initial_block.effective_suggested_size_in()
            self.suggested_size_spin.setValue(initial_block.suggested_size_in)
            if eff_sugg is not None:
                self.suggested_height_spin.setValue(eff_sugg[1])
        self.suggested_size_spin.valueChanged.connect(self._on_suggested_width_changed)
        self.suggested_height_spin.valueChanged.connect(self._on_size_guide_changed)

        sugg_row = QWidget()
        sugg_lay = QHBoxLayout(sugg_row)
        sugg_lay.setContentsMargins(0, 0, 0, 0)
        sugg_lay.setSpacing(3)
        sugg_lay.addWidget(self.suggested_size_spin, 1)
        sugg_lay.addWidget(QLabel("×"))
        sugg_lay.addWidget(self.suggested_height_spin, 1)

        self.min_size_spin = QDoubleSpinBox()
        self.min_size_spin.setMinimumWidth(54)
        self.min_size_spin.setMaximumWidth(76)
        self.min_size_spin.setRange(0.0, 48.0)
        self.min_size_spin.setDecimals(2)
        self.min_size_spin.setSingleStep(0.5)
        self.min_size_spin.setSuffix('"')
        self.min_size_spin.setSpecialValueText("None")
        self.min_size_spin.setToolTip(
            "Optional advisory minimum sewable width — warns gently (never blocks) "
            "when placed smaller than this size."
        )
        self.min_height_spin = QDoubleSpinBox()
        self.min_height_spin.setMinimumWidth(54)
        self.min_height_spin.setMaximumWidth(76)
        self.min_height_spin.setRange(0.0, 48.0)
        self.min_height_spin.setDecimals(2)
        self.min_height_spin.setSingleStep(0.5)
        self.min_height_spin.setSuffix('"')
        self.min_height_spin.setSpecialValueText("Auto")
        self.min_height_spin.setToolTip(
            "Optional advisory minimum sewable height (auto-matches min width × rows/cols)."
        )
        if initial_block is not None and initial_block.min_size_in is not None:
            eff_min = initial_block.effective_min_size_in()
            self.min_size_spin.setValue(initial_block.min_size_in)
            if eff_min is not None:
                self.min_height_spin.setValue(eff_min[1])
        self.min_size_spin.valueChanged.connect(self._on_min_width_changed)
        self.min_height_spin.valueChanged.connect(self._on_size_guide_changed)

        self.btn_auto_sizes = QPushButton("Auto")
        self.btn_auto_sizes.setMinimumWidth(48)
        self.btn_auto_sizes.setStyleSheet("padding: 2px 6px;")
        self.btn_auto_sizes.setToolTip(
            "Auto-calculate ruler-friendly Suggested & Minimum W × H sizes from this block's "
            "grid ratio and smallest patch"
        )
        self.btn_auto_sizes.clicked.connect(self._on_auto_fill_sizes)

        min_row = QWidget()
        min_lay = QHBoxLayout(min_row)
        min_lay.setContentsMargins(0, 0, 0, 0)
        min_lay.setSpacing(3)
        min_lay.addWidget(self.min_size_spin, 1)
        min_lay.addWidget(QLabel("×"))
        min_lay.addWidget(self.min_height_spin, 1)
        min_lay.addWidget(self.btn_auto_sizes)

        meta_form.addRow("Suggested:", sugg_row)
        meta_form.addRow("Min Size:", min_row)
        details_layout.addLayout(meta_form)

        self.stats_label = QLabel()
        self.stats_label.setStyleSheet(f"color: {palette.text_secondary};")
        details_layout.addWidget(self.stats_label)

        self.sewability_label = QLabel()
        self.sewability_label.setWordWrap(True)
        self.sewability_label.setStyleSheet(
            f"color: {palette.text_secondary}; font-size: 11px;"
        )
        details_layout.addWidget(self.sewability_label)
        right_col.addWidget(self.details_section)

        # 2. Live Quilt Repeat Preview
        self.preview_section = CollapsibleSection("Live Quilt Repeat Preview", expanded=True)
        self.preview_section.set_dark_mode(self._dark_mode)
        prev_layout = QVBoxLayout(self.preview_section.body)
        prev_layout.setContentsMargins(2, 6, 2, 4)
        prev_layout.setSpacing(6)

        prev_controls = QHBoxLayout()
        self.preview_grid_combo = QComboBox()
        self.preview_grid_combo.addItem("2×2", 2)
        self.preview_grid_combo.addItem("3×3", 3)
        self.preview_grid_combo.currentIndexChanged.connect(self._on_preview_options_changed)
        self.preview_alt_rotate_check = QCheckBox("Alt. Rot")
        self.preview_alt_rotate_check.setToolTip(
            "Rotate adjacent preview tiles (90° on squares, 180° on rectangles) "
            "to spot secondary patterns"
        )
        self.preview_alt_rotate_check.toggled.connect(self._on_preview_options_changed)
        self.preview_brick_check = QCheckBox("Brick")
        self.preview_brick_check.setToolTip(
            "Offset odd rows by half a block width to preview brick / subway / flying-geese layouts"
        )
        self.preview_brick_check.toggled.connect(self._on_preview_options_changed)
        prev_controls.addWidget(self.preview_grid_combo)
        prev_controls.addWidget(self.preview_alt_rotate_check)
        prev_controls.addWidget(self.preview_brick_check)
        prev_controls.addStretch(1)
        prev_layout.addLayout(prev_controls)
        prev_layout.addWidget(self.repeat_preview, alignment=Qt.AlignmentFlag.AlignCenter)
        right_col.addWidget(self.preview_section)

        # 2b. Slot Fabrics & Sketch Colors (dynamic 1..N slots)
        self.slot_palette_section = CollapsibleSection("Slot Fabrics & Colors", expanded=True)
        self.slot_palette_section.set_dark_mode(self._dark_mode)
        sp_layout = QVBoxLayout(self.slot_palette_section.body)
        sp_layout.setContentsMargins(2, 6, 2, 4)
        sp_layout.setSpacing(4)

        sp_hint = QLabel(
            "Assign any library fabric or ideal color to preview each block slot live."
        )
        sp_hint.setWordWrap(True)
        sp_hint.setStyleSheet(f"color: {palette.text_secondary}; font-size: 11px;")
        sp_layout.addWidget(sp_hint)

        self._slot_row_buttons: dict[int, QPushButton] = {}
        self._slot_rows_host = QWidget()
        self._slot_rows_layout = QVBoxLayout(self._slot_rows_host)
        self._slot_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._slot_rows_layout.setSpacing(4)
        sp_layout.addWidget(self._slot_rows_host)

        sp_actions = QHBoxLayout()
        sp_actions.setSpacing(4)
        self.btn_add_slot_inspector = QPushButton("+ Slot")
        self.btn_add_slot_inspector.setToolTip("Add another block color slot (7, 8, 9…)")
        self.btn_add_slot_inspector.clicked.connect(lambda: self.add_color_slot())
        self.btn_match_slot_fabric = QPushButton("Match Closest…")
        self.btn_match_slot_fabric.setToolTip(
            "Find the closest real library or stash fabric for the active slot's color"
        )
        self.btn_match_slot_fabric.setEnabled(bool(self._library_fabrics))
        self.btn_match_slot_fabric.clicked.connect(self._on_match_active_slot_fabric)
        self.btn_reset_slots = QPushButton("Reset")
        self.btn_reset_slots.setToolTip("Reset all color slots to default preview colors")
        self.btn_reset_slots.clicked.connect(self._on_reset_slot_fabrics)
        sp_actions.addWidget(self.btn_add_slot_inspector)
        sp_actions.addWidget(self.btn_match_slot_fabric, 1)
        sp_actions.addWidget(self.btn_reset_slots)
        sp_layout.addLayout(sp_actions)
        right_col.addWidget(self.slot_palette_section)

        # 3. Start From Existing Block (collapsed by default to keep inspector clean!)
        self.template_section = CollapsibleSection("Start From Existing Block", expanded=False)
        self.template_section.set_dark_mode(self._dark_mode)
        tmpl_layout = QVBoxLayout(self.template_section.body)
        tmpl_layout.setContentsMargins(2, 6, 2, 4)
        tmpl_layout.setSpacing(6)

        self.template_search_edit = QLineEdit()
        self.template_search_edit.setPlaceholderText("Filter blocks (e.g. star, drunkard)…")
        self.template_search_edit.setClearButtonEnabled(True)
        self.template_search_edit.textChanged.connect(self._populate_template_combo)

        self.template_combo = QComboBox()
        self.load_template_btn = QPushButton("Load as Starting Point")
        self.load_template_btn.setToolTip(
            "Load the chosen block's seams and color slots into the canvas (Undoable)"
        )
        self.load_template_btn.clicked.connect(self._on_load_template_clicked)

        tmpl_layout.addWidget(self.template_search_edit)
        tmpl_layout.addWidget(self.template_combo)
        tmpl_layout.addWidget(self.load_template_btn)
        self._populate_template_combo()
        if not self._library_blocks:
            self.template_section.setVisible(False)
        right_col.addWidget(self.template_section)

        # 4. Import & Tracing (collapsed by default; auto-expands on tracing load)
        self.import_section = CollapsibleSection("Import & Tracing", expanded=False)
        self.import_section.set_dark_mode(self._dark_mode)
        extras_layout = QVBoxLayout(self.import_section.body)
        extras_layout.setContentsMargins(2, 6, 2, 4)
        extras_layout.setSpacing(6)

        self.import_svg_btn = QPushButton("Import SVG…")
        self.import_svg_btn.clicked.connect(self._on_import_svg)

        ref_btn_row = QHBoxLayout()
        self.load_ref_btn = QPushButton("Tracing Image…")
        self.load_ref_btn.clicked.connect(self._on_load_reference_image)
        self.hide_ref_btn = QPushButton("Hide (H)")
        self.hide_ref_btn.setCheckable(True)
        self.hide_ref_btn.setEnabled(False)
        self.hide_ref_btn.setToolTip("Temporarily hide or show tracing image (Shortcut H)")
        self.hide_ref_btn.toggled.connect(self._on_toggle_ref_hidden)
        self.clear_ref_btn = QPushButton("Clear")
        self.clear_ref_btn.setEnabled(False)
        self.clear_ref_btn.clicked.connect(self._on_clear_reference_image)
        ref_btn_row.addWidget(self.load_ref_btn, 1)
        ref_btn_row.addWidget(self.hide_ref_btn)
        ref_btn_row.addWidget(self.clear_ref_btn)

        ref_op_row = QHBoxLayout()
        self.ref_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.ref_opacity_slider.setRange(0, 100)
        self.ref_opacity_slider.setValue(55)
        self.ref_opacity_slider.setEnabled(False)
        self.ref_opacity_slider.valueChanged.connect(self._on_ref_opacity_changed)
        ref_op_row.addWidget(QLabel("Opacity:"))
        ref_op_row.addWidget(self.ref_opacity_slider, 1)

        extras_layout.addWidget(self.import_svg_btn)
        extras_layout.addLayout(ref_btn_row)
        extras_layout.addLayout(ref_op_row)
        right_col.addWidget(self.import_section)
        right_col.addStretch(1)

        inspector_scroll.setWidget(inspector_host)
        return inspector_scroll
