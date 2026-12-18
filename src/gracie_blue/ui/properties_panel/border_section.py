from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry import analyze_pieced_border_fit
from gracie_blue.models import (
    BORDER_EDGE_SHAPE_LABELS,
    BORDER_EDGE_SHAPES,
    BORDER_STRIP_ORIENTATION_LABELS,
    BORDER_STRIP_ORIENTATIONS,
    PIECED_BORDER_STYLE_LABELS,
    PIECED_BORDER_STYLES,
    PIECED_CORNER_MODE_LABELS,
    PIECED_CORNER_MODES,
    PIECED_EDGE_SYMMETRIES,
    PIECED_EDGE_SYMMETRY_LABELS,
    PIECED_QUILT_SYMMETRIES,
    PIECED_QUILT_SYMMETRY_LABELS,
    STRIP_CUT_MODE_LABELS,
    STRIP_CUT_MODES,
    Block,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    Fabric,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog
from gracie_blue.ui.properties_panel.widgets import (
    CollapsibleSection,
    configure_compact_form,
    sync_form_row_enabled,
)


class BorderSectionMixin:
    """Border layer properties page and pieced/shaped border handlers."""

    def _build_border_page(self) -> None:
        self.border_section = CollapsibleSection(
            "Border Dimensions && Fabrics", expanded=True
        )
        form = QFormLayout(self.border_section.body)
        configure_compact_form(form)
        self._border_form = form

        self.border_target_combo = QComboBox()
        self.border_target_combo.addItem("Quilt Canvas (Whole Quilt)", None)
        self.border_target_combo.setToolTip(
            "Attach this border to a specific Grid layer so it frames and follows that grid, "
            "or leave attached to Quilt Canvas"
        )

        self.border_fit_canvas_check = QCheckBox("Fit Inside Quilt Canvas (Constrained)")
        self.border_fit_canvas_check.setChecked(True)
        self.border_fit_canvas_check.setToolTip(
            "Keep this border aligned inside the quilt's max dimensions. "
            "Uncheck to adjust inner bounds manually."
        )

        self.border_link_widths_check = QCheckBox("Link edge widths")
        self.border_link_widths_check.setChecked(True)

        self.border_top_spin = self._make_inch_spin(0.0, 24.0, 4.0)
        self.border_right_spin = self._make_inch_spin(0.0, 24.0, 4.0)
        self.border_bottom_spin = self._make_inch_spin(0.0, 24.0, 4.0)
        self.border_left_spin = self._make_inch_spin(0.0, 24.0, 4.0)

        self.border_corner_combo = QComboBox()
        self.border_corner_combo.addItem("Butt (Straight)", "butt")
        self.border_corner_combo.addItem("Mitered (45°)", "mitered")
        self.border_corner_combo.addItem("Cornerstone", "cornerstone")

        self.border_strip_orient_combo = QComboBox()
        for so in BORDER_STRIP_ORIENTATIONS:
            self.border_strip_orient_combo.addItem(BORDER_STRIP_ORIENTATION_LABELS[so], so)
        self.border_strip_orient_combo.setToolTip(
            "Choose which strips run full length on Butt corners "
            "(updates strip cutting lengths in Yardage Estimator)"
        )

        self.border_fill_combo = QComboBox()
        self.border_fill_combo.addItem("Solid Strips", "solid")
        self.border_fill_combo.addItem("Pieced Border", "pieced")

        self.border_strip_cut_mode_combo = QComboBox()
        for cm in STRIP_CUT_MODES:
            self.border_strip_cut_mode_combo.addItem(STRIP_CUT_MODE_LABELS[cm], cm)
        self.border_strip_cut_mode_combo.setToolTip(
            "Default pieces long border strips end-to-end from WOF strips; "
            "switch to Continuous Lengthwise for seam-free lengthwise cuts"
        )

        self.border_edge_shape_combo = QComboBox()
        for es in BORDER_EDGE_SHAPES:
            self.border_edge_shape_combo.addItem(BORDER_EDGE_SHAPE_LABELS[es], es)
        self.border_edge_shape_combo.setToolTip(
            "Shape the outer edge of this border (Scalloped, Rounded Corners, Wavy / Swag, "
            "or Sawtooth / Prairie-Point) with automatic symmetrical corner fitting"
        )
        self.border_edge_repeat_spin = self._make_inch_spin(1.0, 24.0, 6.0)
        self.border_edge_repeat_spin.setToolTip(
            "Target width of each scallop, wave, or prairie-point repeat "
            "(auto-fitted evenly between corners)"
        )
        self.border_edge_depth_spin = self._make_inch_spin(0.25, 12.0, 1.5)
        self.border_edge_depth_spin.setToolTip(
            "Scallop/wave/point depth or corner radius (automatically stays inside border width)"
        )

        self.border_pieced_style_combo = QComboBox()
        for pstyle in PIECED_BORDER_STYLES:
            self.border_pieced_style_combo.addItem(PIECED_BORDER_STYLE_LABELS[pstyle], pstyle)
        self.border_pieced_style_combo.setToolTip(
            "Choose a border-specific pieced pattern (Piano Keys, Flying Geese, Sawtooth, "
            "Chevron, French Braid, etc.) or 'Custom Block / FPP' to repeat a Library Block"
        )

        self.border_pieced_block_combo = QComboBox()
        self.border_pieced_unit_spin = self._make_inch_spin(0.5, 24.0, 4.0)
        self.border_pieced_offset_spin = self._make_inch_spin(0.0, 48.0, 0.0)
        self.border_pieced_offset_spin.setToolTip(
            "Shift where pieced units begin along each border edge — ideal for offsetting "
            "multiple stacked pieced borders relative to each other"
        )
        self.border_pieced_half_offset_btn = QPushButton("½ Unit")
        self.border_pieced_half_offset_btn.setToolTip(
            "Toggle Start Offset between ½ Unit Length (staggered brick alignment) and 0"
        )
        self.border_pieced_half_offset_btn.clicked.connect(self._on_half_offset_clicked)
        self._border_offset_row = QWidget()
        offset_row = QHBoxLayout(self._border_offset_row)
        offset_row.setContentsMargins(0, 0, 0, 0)
        offset_row.setSpacing(4)
        offset_row.addWidget(self.border_pieced_offset_spin, 1)
        offset_row.addWidget(self.border_pieced_half_offset_btn)

        self.border_pieced_lock_check = QCheckBox("Lock exact unit size (no stretching)")
        self.border_pieced_lock_check.setToolTip(
            "Keep every pieced unit at the exact Unit Length across all edges instead of "
            "stretching top/bottom vs. sides independently"
        )
        self.border_fit_status_label = QLabel("")
        self.border_fit_status_label.setWordWrap(True)
        self.fit_border_units_btn = QPushButton("Fit Whole Units")
        self.fit_border_units_btn.setToolTip(
            "Insert a matching solid spacer border (or adjust unit length) so whole pieced "
            "units fit evenly on both top/bottom and side edges"
        )
        self.fit_border_units_btn.clicked.connect(self._on_fit_border_units_clicked)

        self.border_pieced_base_rot_combo = QComboBox()
        for deg in (0, 90, 180, 270):
            self.border_pieced_base_rot_combo.addItem(f"{deg}°", deg)
        self.border_pieced_base_rot_combo.setToolTip(
            "Base block rotation applied before each edge's automatic outward turn"
        )

        self.border_pieced_alt_rot_combo = QComboBox()
        for label, deg in (
            ("None (0°)", 0),
            ("90° CW", 90),
            ("180°", 180),
            ("270° (90° CCW)", 270),
        ):
            self.border_pieced_alt_rot_combo.addItem(label, deg)
        self.border_pieced_alt_rot_combo.setToolTip(
            "Extra rotation on every other unit (e.g. zigzag or sawtooth from a single HST)"
        )

        self.border_pieced_edge_sym_combo = QComboBox()
        for esym in PIECED_EDGE_SYMMETRIES:
            self.border_pieced_edge_sym_combo.addItem(PIECED_EDGE_SYMMETRY_LABELS[esym], esym)
        self.border_pieced_edge_sym_combo.setToolTip(
            "Mirror repeating units across the center of each border edge"
        )

        self.border_pieced_center_block_combo = QComboBox()
        self.border_pieced_center_block_combo.setToolTip(
            "Optional block placed in the middle slot when an edge has an odd number of units"
        )

        self.border_pieced_quilt_sym_combo = QComboBox()
        for qsym in PIECED_QUILT_SYMMETRIES:
            self.border_pieced_quilt_sym_combo.addItem(PIECED_QUILT_SYMMETRY_LABELS[qsym], qsym)
        self.border_pieced_quilt_sym_combo.setToolTip(
            "Choose 4-fold Rotational turning around the quilt or Mirror reflection across edges"
        )

        self.border_pieced_corner_mode_combo = QComboBox()
        for cmode in PIECED_CORNER_MODES:
            self.border_pieced_corner_mode_combo.addItem(PIECED_CORNER_MODE_LABELS[cmode], cmode)
        self.border_pieced_corner_mode_combo.setToolTip(
            "How Cornerstone squares behave in a pieced border: solid/cornerstone block, "
            "continuous turned border unit, or a dedicated rotated corner block"
        )

        self.border_pieced_rows_spin = QSpinBox()
        self.border_pieced_rows_spin.setRange(1, 6)
        self.border_pieced_rows_spin.setValue(1)
        self.border_pieced_rows_spin.setToolTip(
            "Stack 1 to 6 radial rows of pieced units inside this border thickness"
        )

        self.border_pieced_row_rot_combo = QComboBox()
        for label, deg in (
            ("None (0°)", 0),
            ("90° CW", 90),
            ("180°", 180),
            ("270° (90° CCW)", 270),
        ):
            self.border_pieced_row_rot_combo.addItem(label, deg)
        self.border_pieced_row_rot_combo.setToolTip(
            "Rotate every alternating radial row (when Pieced Rows ≥ 2)"
        )

        self.border_pieced_row_mirror_check = QCheckBox("Mirror alternate rows radially")
        self.border_pieced_row_stagger_check = QCheckBox("Half-unit stagger alternate rows")
        self.border_pieced_center_half_check = QCheckBox("Center half-unit repeat offset")
        self.border_pieced_center_half_check.setToolTip(
            "Shift pieced units by ½ Unit Length along each edge for brick-style alignment"
        )

        self.scrappy_border_btn = QPushButton("Scrappy Border Fabrics…")
        self.scrappy_border_btn.setToolTip(
            "Randomize or cycle fabrics from a saved palette or stash across all border units"
        )
        self.scrappy_border_btn.clicked.connect(
            lambda: (
                self.scrappy_border_requested.emit(self._current_layer_id)
                if self._current_layer_id is not None
                else None
            )
        )

        self.border_corner_block_combo = QComboBox()
        self.border_corner_block_combo.setToolTip(
            "Block used in the 4 corners for Cornerstone or Dedicated Corner Unit mode"
        )

        self.reset_border_unit_rot_btn = QPushButton("Reset Unit Rotations")
        self.reset_border_unit_rot_btn.setToolTip(
            "Clear per-unit click-to-rotate overrides made with the Rotate tool"
        )
        self.reset_border_unit_rot_btn.clicked.connect(
            self._on_reset_border_unit_rotations_clicked
        )

        self.reset_border_patch_colors_btn = QPushButton("Reset Patch Colors")
        self.reset_border_patch_colors_btn.setToolTip(
            "Clear individual border & corner patch color overrides made with the Recolor tool"
        )
        self.reset_border_patch_colors_btn.clicked.connect(
            self._on_reset_border_patch_colors_clicked
        )

        self.border_edge_fabric_combo = QComboBox()
        self.border_edge_color_btn = QPushButton("Color…")
        self.border_edge_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for the border edges"
        )
        self.border_edge_color_btn.clicked.connect(lambda: self._pick_border_color("edge"))
        self._border_edge_row = QWidget()
        edge_row = QHBoxLayout(self._border_edge_row)
        edge_row.setContentsMargins(0, 0, 0, 0)
        edge_row.setSpacing(4)
        edge_row.addWidget(self.border_edge_fabric_combo, 1)
        edge_row.addWidget(self.border_edge_color_btn)

        self.border_secondary_fabric_combo = QComboBox()
        self.border_secondary_color_btn = QPushButton("Color…")
        self.border_secondary_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for cornerstones or pieced accents"
        )
        self.border_secondary_color_btn.clicked.connect(
            lambda: self._pick_border_color("secondary")
        )
        self._border_secondary_row = QWidget()
        sec_row = QHBoxLayout(self._border_secondary_row)
        sec_row.setContentsMargins(0, 0, 0, 0)
        sec_row.setSpacing(4)
        sec_row.addWidget(self.border_secondary_fabric_combo, 1)
        sec_row.addWidget(self.border_secondary_color_btn)

        self.border_inner_x_spin = self._make_inch_spin(-100.0, 200.0, 0.0)
        self.border_inner_y_spin = self._make_inch_spin(-100.0, 200.0, 0.0)
        self.border_inner_w_spin = self._make_inch_spin(0.0, 300.0, 48.0)
        self.border_inner_h_spin = self._make_inch_spin(0.0, 300.0, 48.0)

        self.wrap_border_btn = QPushButton("Wrap Layers Below")
        self.wrap_border_btn.setToolTip(
            "Recalculate this border's inner bounds to tightly wrap the layers underneath it"
        )
        self.wrap_border_btn.clicked.connect(self._on_wrap_border_clicked)

        self._border_widths_box = QWidget()
        w_grid = QGridLayout(self._border_widths_box)
        w_grid.setContentsMargins(0, 0, 0, 0)
        w_grid.setHorizontalSpacing(6)
        w_grid.setVerticalSpacing(4)
        w_grid.addWidget(QLabel("Top:"), 0, 0)
        w_grid.addWidget(self.border_top_spin, 0, 1)
        w_grid.addWidget(QLabel("Bottom:"), 0, 2)
        w_grid.addWidget(self.border_bottom_spin, 0, 3)
        w_grid.addWidget(QLabel("Left:"), 1, 0)
        w_grid.addWidget(self.border_left_spin, 1, 1)
        w_grid.addWidget(QLabel("Right:"), 1, 2)
        w_grid.addWidget(self.border_right_spin, 1, 3)
        w_grid.setColumnStretch(1, 1)
        w_grid.setColumnStretch(3, 1)

        form.addRow("Attached To:", self.border_target_combo)
        form.addRow("", self.border_fit_canvas_check)
        form.addRow("", self.border_link_widths_check)
        form.addRow("Widths:", self._border_widths_box)
        form.addRow("Corners:", self.border_corner_combo)
        form.addRow("Strip Orientation:", self.border_strip_orient_combo)
        form.addRow("Corner Block:", self.border_corner_block_combo)
        form.addRow("Fill Mode:", self.border_fill_combo)
        form.addRow("Strip Cutting:", self.border_strip_cut_mode_combo)
        form.addRow("Edge Fabric / Color:", self._border_edge_row)
        form.addRow("Corner / Alt:", self._border_secondary_row)
        form.addRow("", self.reset_border_patch_colors_btn)

        # Card 2: Pieced Border Pattern (visible when Fill Mode == pieced)
        self.border_pieced_section = CollapsibleSection("Pieced Border Pattern", expanded=True)
        pieced_form = QFormLayout(self.border_pieced_section.body)
        configure_compact_form(pieced_form)
        self._border_pieced_form = pieced_form
        pieced_form.addRow("Border Style:", self.border_pieced_style_combo)
        pieced_form.addRow("Pieced Unit:", self.border_pieced_block_combo)
        pieced_form.addRow("Unit Length:", self.border_pieced_unit_spin)
        pieced_form.addRow("Pieced Rows:", self.border_pieced_rows_spin)
        pieced_form.addRow("Alt Row Rotation:", self.border_pieced_row_rot_combo)
        pieced_form.addRow("", self.border_pieced_row_mirror_check)
        pieced_form.addRow("", self.border_pieced_row_stagger_check)
        pieced_form.addRow("Start Offset:", self._border_offset_row)
        pieced_form.addRow("", self.border_pieced_center_half_check)
        pieced_form.addRow("", self.border_pieced_lock_check)
        pieced_form.addRow("Unit Fit:", self.border_fit_status_label)
        pieced_form.addRow("", self.fit_border_units_btn)
        pieced_form.addRow("", self.scrappy_border_btn)

        # Card 3: Rotation, Symmetry & Corners (visible when Fill Mode == pieced)
        self.border_pieced_sym_section = CollapsibleSection(
            "Rotation, Symmetry && Corners", expanded=False
        )
        sym_form = QFormLayout(self.border_pieced_sym_section.body)
        configure_compact_form(sym_form)
        self._border_sym_form = sym_form
        sym_form.addRow("Base Rotation:", self.border_pieced_base_rot_combo)
        sym_form.addRow("Alternate Rotation:", self.border_pieced_alt_rot_combo)
        sym_form.addRow("Edge Symmetry:", self.border_pieced_edge_sym_combo)
        sym_form.addRow("Center Unit:", self.border_pieced_center_block_combo)
        sym_form.addRow("Quilt Symmetry:", self.border_pieced_quilt_sym_combo)
        sym_form.addRow("Corner Behavior:", self.border_pieced_corner_mode_combo)
        sym_form.addRow("", self.reset_border_unit_rot_btn)

        # Card 4: Shaped Outer Edge (collapsed unless non-straight)
        self.border_edge_shape_section = CollapsibleSection("Shaped Outer Edge", expanded=False)
        shape_form = QFormLayout(self.border_edge_shape_section.body)
        configure_compact_form(shape_form)
        self._border_shape_form = shape_form
        shape_form.addRow("Outer Edge:", self.border_edge_shape_combo)
        shape_form.addRow("Edge Repeat:", self.border_edge_repeat_spin)
        shape_form.addRow("Edge Depth / Radius:", self.border_edge_depth_spin)

        # Card 5: Custom Inner Bounds (hidden when constrained / grid-bound)
        self.border_bounds_section = CollapsibleSection("Custom Inner Bounds", expanded=False)
        bounds_form = QFormLayout(self.border_bounds_section.body)
        configure_compact_form(bounds_form)
        self._border_bounds_form = bounds_form
        bounds_form.addRow("Inner X:", self.border_inner_x_spin)
        bounds_form.addRow("Inner Y:", self.border_inner_y_spin)
        bounds_form.addRow("Inner Width:", self.border_inner_w_spin)
        bounds_form.addRow("Inner Height:", self.border_inner_h_spin)
        bounds_form.addRow("", self.wrap_border_btn)

        for spin in (
            self.border_top_spin,
            self.border_right_spin,
            self.border_bottom_spin,
            self.border_left_spin,
        ):
            spin.valueChanged.connect(self._on_border_width_changed)

        self.border_target_combo.currentIndexChanged.connect(self._on_border_target_changed)
        self.border_fit_canvas_check.toggled.connect(self._on_border_spec_widget_changed)
        self.border_corner_combo.currentIndexChanged.connect(self._on_border_spec_widget_changed)
        self.border_strip_orient_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_edge_shape_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_edge_repeat_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_edge_depth_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_fill_combo.currentIndexChanged.connect(self._on_border_spec_widget_changed)
        self.border_strip_cut_mode_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_pieced_style_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_pieced_unit_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_pieced_rows_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_pieced_row_rot_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_pieced_row_mirror_check.toggled.connect(self._on_border_spec_widget_changed)
        self.border_pieced_row_stagger_check.toggled.connect(self._on_border_spec_widget_changed)
        self.border_pieced_center_half_check.toggled.connect(self._on_border_spec_widget_changed)
        self.border_pieced_offset_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_pieced_lock_check.toggled.connect(self._on_border_spec_widget_changed)
        self.border_pieced_base_rot_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_pieced_alt_rot_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_pieced_edge_sym_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_pieced_quilt_sym_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_pieced_corner_mode_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        for spin in (
            self.border_inner_x_spin,
            self.border_inner_y_spin,
            self.border_inner_w_spin,
            self.border_inner_h_spin,
        ):
            spin.valueChanged.connect(self._on_border_spec_widget_changed)

        self.border_pieced_block_combo.currentIndexChanged.connect(
            self._on_border_pieced_block_changed
        )
        self.border_pieced_center_block_combo.currentIndexChanged.connect(
            self._on_border_center_block_changed
        )
        self.border_corner_block_combo.currentIndexChanged.connect(
            self._on_border_corner_block_changed
        )
        self.border_edge_fabric_combo.currentIndexChanged.connect(
            lambda _i: self._on_border_fabric_combo_changed("edge")
        )
        self.border_secondary_fabric_combo.currentIndexChanged.connect(
            lambda _i: self._on_border_fabric_combo_changed("secondary")
        )

        border_page = QWidget()
        border_layout = QVBoxLayout(border_page)
        border_layout.setContentsMargins(0, 0, 0, 0)
        border_layout.setSpacing(8)
        border_layout.addWidget(self.border_section)
        border_layout.addWidget(self.border_pieced_section)
        border_layout.addWidget(self.border_pieced_sym_section)
        border_layout.addWidget(self.border_edge_shape_section)
        border_layout.addWidget(self.border_bounds_section)
        border_layout.addStretch(1)
        self.type_stack.addWidget(border_page)

    def _select_block_in_combo(
        self,
        combo: QComboBox,
        block_key: str | None,
        document: QuiltDocument | None,
    ) -> None:
        if block_key is None or document is None:
            combo.setCurrentIndex(0)
            return
        blk = document.blocks.get(block_key)
        if blk is None:
            combo.setCurrentIndex(0)
            return
        for idx in range(1, combo.count()):
            item_blk = combo.itemData(idx)
            if (
                isinstance(item_blk, Block)
                and item_blk.name == blk.name
                and item_blk.is_fpp == blk.is_fpp
            ):
                combo.setCurrentIndex(idx)
                return
        combo.setCurrentIndex(0)

    def _refresh_border_fit_status(self, bspec: BorderSpec) -> None:
        if bspec.fill_mode != "pieced":
            self.border_fit_status_label.setText("")
            return
        analysis = analyze_pieced_border_fit(bspec)
        self.border_fit_status_label.setText(analysis.status_message)

    def _select_border_fabrics_in_combos(
        self,
        bspec: BorderSpec,
        document: QuiltDocument | None,
    ) -> None:
        if document is None:
            return
        edge_key = next(iter(bspec.edge_fabrics.values()), None)
        if edge_key and edge_key in document.fabrics:
            self._select_or_insert_combo_fabric(
                self.border_edge_fabric_combo,
                document.fabrics[edge_key],
            )

        sec_key = (
            bspec.pieced_slot_fabrics.get(2)
            if bspec.fill_mode == "pieced"
            else next(iter(bspec.cornerstone_fabrics.values()), None)
        )
        if sec_key and sec_key in document.fabrics:
            self._select_or_insert_combo_fabric(
                self.border_secondary_fabric_combo,
                document.fabrics[sec_key],
            )

    def _sync_border_enabled_fields(self) -> None:
        is_pieced = self.border_fill_combo.currentData() == "pieced"
        corner_style = str(self.border_corner_combo.currentData() or "butt")
        is_butt = corner_style == "butt"
        is_cornerstone = corner_style == "cornerstone"
        has_target_grid = self.border_target_combo.currentData() is not None
        is_constrained = self.border_fit_canvas_check.isChecked() and not has_target_grid
        edge_shape = str(self.border_edge_shape_combo.currentData() or "straight")
        is_shaped = edge_shape != "straight"
        uses_repeat = edge_shape in ("scalloped", "wavy", "sawtooth")
        edge_sym = str(self.border_pieced_edge_sym_combo.currentData() or "none")
        corner_mode = str(self.border_pieced_corner_mode_combo.currentData() or "cornerstone")
        pieced_style = str(self.border_pieced_style_combo.currentData() or "block")
        has_overrides = isinstance(self._current_layer, BorderLayer) and bool(
            self._current_layer.border_spec.pieced_unit_overrides
        )
        has_patch_overrides = isinstance(self._current_layer, BorderLayer) and bool(
            self._current_layer.border_spec.pieced_patch_overrides
        )
        bf = self._border_form
        pf = self._border_pieced_form
        syf = self._border_sym_form
        shf = self._border_shape_form
        bdf = self._border_bounds_form

        self.border_pieced_section.setVisible(is_pieced)
        self.border_pieced_sym_section.setVisible(is_pieced)
        self.border_bounds_section.setVisible((not is_constrained) and (not has_target_grid))
        if is_shaped and not self.border_edge_shape_section.is_expanded():
            self.border_edge_shape_section.set_expanded(True)

        sync_form_row_enabled(
            bf,
            self.border_strip_orient_combo,
            is_butt,
            disabled_reason="Strip Orientation applies to Butt corners",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            bf,
            self.border_strip_cut_mode_combo,
            not is_pieced,
            disabled_reason="Strip cutting mode applies to solid border strips",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            shf,
            self.border_edge_repeat_spin,
            uses_repeat,
            disabled_reason="Edge Repeat applies to Scalloped, Wavy, and Sawtooth borders",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            shf,
            self.border_edge_depth_spin,
            is_shaped,
            disabled_reason="Select a non-straight Outer Edge shape to set depth or corner radius",
            hide_when_disabled=True,
        )
        pieced_reason = "Switch Fill Mode to 'Pieced Border' to configure pieced border units"
        for field in (
            self.border_pieced_style_combo,
            self.border_pieced_unit_spin,
            self.border_pieced_rows_spin,
            self._border_offset_row,
            self.border_pieced_center_half_check,
            self.border_pieced_lock_check,
            self.border_fit_status_label,
            self.fit_border_units_btn,
            self.scrappy_border_btn,
        ):
            sync_form_row_enabled(pf, field, is_pieced, disabled_reason=pieced_reason)
        for field in (
            self.border_pieced_base_rot_combo,
            self.border_pieced_alt_rot_combo,
            self.border_pieced_edge_sym_combo,
            self.border_pieced_quilt_sym_combo,
        ):
            sync_form_row_enabled(syf, field, is_pieced, disabled_reason=pieced_reason)

        is_multi_row = is_pieced and self.border_pieced_rows_spin.value() >= 2
        row_reason = (
            "Set Pieced Rows ≥ 2 to configure alternating row alignment"
            if is_pieced
            else pieced_reason
        )
        for field in (
            self.border_pieced_row_rot_combo,
            self.border_pieced_row_mirror_check,
            self.border_pieced_row_stagger_check,
        ):
            sync_form_row_enabled(
                pf,
                field,
                is_multi_row,
                disabled_reason=row_reason,
                hide_when_disabled=True,
            )
        sync_form_row_enabled(
            pf,
            self.border_pieced_block_combo,
            is_pieced and pieced_style == "block",
            disabled_reason=(
                "Select 'Custom Block / FPP' Border Style to pick a Library Block"
                if is_pieced
                else pieced_reason
            ),
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            syf,
            self.border_pieced_center_block_combo,
            is_pieced and edge_sym != "none",
            disabled_reason="Enable Edge Symmetry to choose a dedicated Center Unit",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            syf,
            self.border_pieced_corner_mode_combo,
            is_pieced and is_cornerstone,
            disabled_reason="Select Cornerstone corners with Pieced Border fill mode",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            bf,
            self.border_corner_block_combo,
            is_cornerstone
            and (not is_pieced or corner_mode in ("cornerstone", "dedicated_corner")),
            disabled_reason="Select Cornerstone or Dedicated Corner Unit mode",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            syf,
            self.reset_border_unit_rot_btn,
            is_pieced and has_overrides,
            disabled_reason="No per-unit rotation overrides to reset",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            bf,
            self.reset_border_patch_colors_btn,
            has_patch_overrides,
            disabled_reason="No individual border or corner patch color overrides to reset",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            bf,
            self._border_secondary_row,
            is_pieced or is_cornerstone,
            disabled_reason="Applies to Cornerstone corners or Pieced Borders",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            bf,
            self.border_fit_canvas_check,
            not has_target_grid,
            disabled_reason="Border is attached to a specific Grid layer",
            hide_when_disabled=has_target_grid,
        )
        inner_reason = (
            "Border bounds track the attached Grid layer automatically"
            if has_target_grid
            else "Uncheck 'Fit Inside Quilt Canvas' to edit inner bounds manually"
        )
        for spin in (
            self.border_inner_x_spin,
            self.border_inner_y_spin,
            self.border_inner_w_spin,
            self.border_inner_h_spin,
        ):
            sync_form_row_enabled(
                bdf,
                spin,
                (not is_constrained) and (not has_target_grid),
                disabled_reason=inner_reason,
            )
        sync_form_row_enabled(
            bdf,
            self.wrap_border_btn,
            (not is_constrained) and (not has_target_grid),
            disabled_reason=inner_reason,
        )

    def _on_border_width_changed(self, value: float) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        if self.border_link_widths_check.isChecked():
            self._syncing = True
            try:
                for spin in (
                    self.border_top_spin,
                    self.border_right_spin,
                    self.border_bottom_spin,
                    self.border_left_spin,
                ):
                    spin.setValue(value)
            finally:
                self._syncing = False
        self._emit_border_spec()

    def _on_border_target_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        if self.border_target_combo.currentData() is not None:
            self._syncing = True
            try:
                self.border_fit_canvas_check.setChecked(False)
            finally:
                self._syncing = False
        self._sync_border_enabled_fields()
        self._emit_border_spec()

    def _on_border_spec_widget_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self._sync_border_enabled_fields()
        self._emit_border_spec()

    def _emit_border_spec(self) -> None:
        if self._current_layer_id is None or not isinstance(self._current_layer, BorderLayer):
            return
        existing = self._current_layer.border_spec
        updated = BorderSpec(
            inner_bounds_in=RectBounds(
                x=self.border_inner_x_spin.inches(),
                y=self.border_inner_y_spin.inches(),
                width=self.border_inner_w_spin.inches(),
                height=self.border_inner_h_spin.inches(),
            ),
            widths_in=BorderWidths(
                top=self.border_top_spin.inches(),
                right=self.border_right_spin.inches(),
                bottom=self.border_bottom_spin.inches(),
                left=self.border_left_spin.inches(),
            ),
            corner_style=self.border_corner_combo.currentData(),
            fill_mode=self.border_fill_combo.currentData(),
            edge_fabrics=dict(existing.edge_fabrics),
            cornerstone_fabrics=dict(existing.cornerstone_fabrics),
            pieced_block_key=existing.pieced_block_key,
            pieced_unit_length_in=self.border_pieced_unit_spin.inches(),
            pieced_slot_fabrics=dict(existing.pieced_slot_fabrics),
            cornerstone_block_key=existing.cornerstone_block_key,
            fit_to_canvas=self.border_fit_canvas_check.isChecked(),
            edge_shape=self.border_edge_shape_combo.currentData(),
            edge_repeat_in=self.border_edge_repeat_spin.inches(),
            edge_depth_in=self.border_edge_depth_spin.inches(),
            strip_orientation=self.border_strip_orient_combo.currentData(),
            pieced_lock_unit_size=self.border_pieced_lock_check.isChecked(),
            pieced_base_rotation_deg=int(self.border_pieced_base_rot_combo.currentData() or 0),
            pieced_alternate_rotation_deg=int(self.border_pieced_alt_rot_combo.currentData() or 0),
            pieced_edge_symmetry=self.border_pieced_edge_sym_combo.currentData(),
            pieced_center_block_key=existing.pieced_center_block_key,
            pieced_quilt_symmetry=self.border_pieced_quilt_sym_combo.currentData(),
            pieced_corner_mode=self.border_pieced_corner_mode_combo.currentData(),
            pieced_unit_overrides={
                edge: dict(umap) for edge, umap in existing.pieced_unit_overrides.items()
            },
            pieced_style=self.border_pieced_style_combo.currentData() or "block",
            pieced_start_offset_in=self.border_pieced_offset_spin.inches(),
            pieced_patch_overrides=dict(existing.pieced_patch_overrides),
            pieced_rows=self.border_pieced_rows_spin.value(),
            pieced_row_alt_rotation_deg=int(self.border_pieced_row_rot_combo.currentData() or 0),
            pieced_row_mirror=self.border_pieced_row_mirror_check.isChecked(),
            pieced_row_half_offset=self.border_pieced_row_stagger_check.isChecked(),
            pieced_center_half_offset=self.border_pieced_center_half_check.isChecked(),
            target_layer_id=self.border_target_combo.currentData(),
            strip_cut_mode=self.border_strip_cut_mode_combo.currentData() or "pieced_wof",
        )
        self._refresh_border_fit_status(updated)
        self.border_spec_changed.emit(self._current_layer_id, updated)

    def _on_border_pieced_block_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        block = self.border_pieced_block_combo.currentData()
        self.border_pieced_block_changed.emit(self._current_layer_id, block)

    def _on_border_center_block_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        block = self.border_pieced_center_block_combo.currentData()
        self.border_center_block_changed.emit(self._current_layer_id, block)

    def _on_border_corner_block_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        block = self.border_corner_block_combo.currentData()
        self.border_corner_block_changed.emit(self._current_layer_id, block)

    def _on_fit_border_units_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.fit_border_units_requested.emit(self._current_layer_id)

    def _on_half_offset_clicked(self) -> None:
        if self._current_layer_id is None:
            return
        cur = self.border_pieced_offset_spin.inches()
        half = round((self.border_pieced_unit_spin.inches() * 0.5) * 8.0) / 8.0
        self.border_pieced_offset_spin.set_inches(0.0 if cur > 1e-4 else half)

    def _on_reset_border_unit_rotations_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.reset_border_unit_rotations_requested.emit(self._current_layer_id)

    def _on_reset_border_patch_colors_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.reset_border_patch_colors_requested.emit(self._current_layer_id)

    def _on_border_fabric_combo_changed(self, target_kind: str) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        combo = (
            self.border_edge_fabric_combo
            if target_kind == "edge"
            else self.border_secondary_fabric_combo
        )
        fabric = combo.currentData()
        if isinstance(fabric, Fabric):
            self.border_fabric_applied.emit(self._current_layer_id, target_kind, fabric)

    def _pick_border_color(self, target_kind: str) -> None:
        if self._current_layer_id is None:
            return
        combo = (
            self.border_edge_fabric_combo
            if target_kind == "edge"
            else self.border_secondary_fabric_combo
        )
        cur = combo.currentData()
        cur_fab = cur if isinstance(cur, Fabric) else None
        title = (
            "Choose Border Edge Fabric or Color"
            if target_kind == "edge"
            else "Choose Cornerstone / Alt Fabric or Color"
        )
        dlg = FabricColorPickerDialog(
            fabrics=self._fabrics,
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            title=title,
            initial_tab="colors",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == FabricColorPickerDialog.DialogCode.Accepted:
            chosen = dlg.selected_fabric()
            if chosen is not None:
                self._syncing = True
                try:
                    self._select_or_insert_combo_fabric(combo, chosen)
                finally:
                    self._syncing = False
                self.border_fabric_applied.emit(self._current_layer_id, target_kind, chosen)

    def _on_wrap_border_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.wrap_border_requested.emit(self._current_layer_id)
