from __future__ import annotations

import math

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    DEFAULT_SINGLE_GRID_LINE_COLOR,
    STRIP_CUT_MODE_LABELS,
    STRIP_CUT_MODES,
    STRIP_STYLE_LABELS,
    STRIP_STYLES,
    STRIP_SYMMETRY_LABELS,
    STRIP_SYMMETRY_MODES,
    STRIP_WIDTH_PRESETS_IN,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
    StripCutMode,
    StripStyle,
    resolve_grid_line_color,
)
from gracie_blue.ui.dialogs import GRID_TYPE_LABELS
from gracie_blue.ui.properties_panel.widgets import (
    CollapsibleSection,
    configure_compact_form,
    sync_form_row_enabled,
)


class GridSectionMixin:
    """Grid layer properties page and sashing/grid-color handlers."""

    def _build_grid_page(self) -> None:
        self.grid_section = CollapsibleSection("Grid Properties", expanded=True)
        form = QFormLayout(self.grid_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._grid_form = form

        self.grid_fit_canvas_check = QCheckBox("Fit to Quilt Canvas")
        self.grid_fit_canvas_check.setMinimumWidth(0)
        self.grid_fit_canvas_check.setChecked(True)
        self.grid_fit_canvas_check.setToolTip(
            "Keep this grid anchored and sized to the quilt body automatically. "
            "Uncheck to unlock custom origin and independent dimensions."
        )

        self.grid_type_combo = QComboBox()
        self.grid_type_combo.setMinimumContentsLength(8)
        self.grid_type_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        for label, gtype in GRID_TYPE_LABELS:
            self.grid_type_combo.addItem(label, gtype)

        self.grid_orientation_combo = QComboBox()
        self.grid_orientation_combo.setToolTip(
            "Switch Hexagon (Pointy-Top / Flat-Top) or Triangle (Horizontal / Vertical) orientation"
        )

        self.grid_cols_spin = QSpinBox()
        self.grid_cols_spin.setRange(1, 50)
        self.grid_rows_spin = QSpinBox()
        self.grid_rows_spin.setRange(1, 50)

        self.grid_cell_w_spin = self._make_inch_spin(0.5, 48.0, 12.0)
        self.grid_cell_h_spin = self._make_inch_spin(0.5, 48.0, 12.0)
        self.grid_exact_60_check = QCheckBox("Exact 60° Proportion")
        self.grid_exact_60_check.setChecked(True)
        self.grid_exact_60_check.setToolTip(
            "Lock Cell Height to exact 60° triangle (W × √3/2) or 60° diamond (W × √3) ratio"
        )
        self.grid_fill_w_spin = self._make_inch_spin(1.0, 300.0, 48.0)
        self.grid_fill_h_spin = self._make_inch_spin(1.0, 300.0, 48.0)
        self.grid_origin_x_spin = self._make_inch_spin(-100.0, 200.0, 0.0)
        self.grid_origin_y_spin = self._make_inch_spin(-100.0, 200.0, 0.0)

        self.grid_snap_together_check = QCheckBox("Snap Blocks Together (Modular)")
        self.grid_snap_together_check.setChecked(True)
        self.grid_snap_together_check.setToolTip(
            "Snap individually sized blocks flush seam-to-seam on Modular grids"
        )
        self.grid_snap_inc_spin = self._make_inch_spin(0.25, 12.0, 1.0)
        self.grid_snap_inc_spin.setToolTip("Snap grid increment for Modular block placement/resize")

        self.grid_line_color_row = QWidget()
        grid_color_layout = QHBoxLayout(self.grid_line_color_row)
        grid_color_layout.setContentsMargins(0, 0, 0, 0)
        grid_color_layout.setSpacing(4)
        self.grid_line_color_btn = QPushButton("Auto")
        self.grid_line_color_btn.setMinimumWidth(0)
        self.grid_line_color_btn.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.grid_line_color_btn.setToolTip(
            "Choose a custom color for this grid layer's guide lines "
            "(defaults to distinct automatic colors when 2+ grid layers exist)"
        )
        self.grid_line_color_btn.clicked.connect(self._on_pick_grid_line_color)
        self.grid_line_color_auto_btn = QPushButton("Auto")
        self.grid_line_color_auto_btn.setProperty("compact", True)
        self.grid_line_color_auto_btn.setMinimumWidth(0)
        self.grid_line_color_auto_btn.setFixedWidth(44)
        self.grid_line_color_auto_btn.setToolTip(
            "Reset to automatic per-layer grid line color"
        )
        self.grid_line_color_auto_btn.clicked.connect(self._on_reset_grid_line_color)
        grid_color_layout.addWidget(self.grid_line_color_btn, 1)
        grid_color_layout.addWidget(self.grid_line_color_auto_btn)

        self.fit_grid_units_btn = QPushButton("Fit Units to Borders")
        self.fit_grid_units_btn.setMinimumWidth(0)
        self.fit_grid_units_btn.setToolTip(
            "Adjust columns/rows (Square) or piece size (Hex/Triangle/Diamond/On-Point) so whole "
            "units fit evenly inside the quilt body with minimal cropped edge pieces"
        )
        self.fit_grid_units_btn.clicked.connect(self._on_fit_grid_units_clicked)

        self.fit_quilt_btn = QPushButton("Fit Quilt Size to Layers")
        self.fit_quilt_btn.clicked.connect(self.fit_quilt_bounds_requested.emit)

        form.addRow(self.grid_fit_canvas_check)
        form.addRow("Geometry:", self.grid_type_combo)
        form.addRow("Orientation:", self.grid_orientation_combo)
        form.addRow("Grid Lines:", self.grid_line_color_row)
        form.addRow("Columns:", self.grid_cols_spin)
        form.addRow("Rows:", self.grid_rows_spin)
        form.addRow("Cell Width:", self.grid_cell_w_spin)
        form.addRow("Cell Height:", self.grid_cell_h_spin)
        form.addRow(self.grid_exact_60_check)
        form.addRow("Fill Width:", self.grid_fill_w_spin)
        form.addRow("Fill Height:", self.grid_fill_h_spin)
        form.addRow("Origin X:", self.grid_origin_x_spin)
        form.addRow("Origin Y:", self.grid_origin_y_spin)
        form.addRow(self.grid_snap_together_check)
        form.addRow("Snap Increment:", self.grid_snap_inc_spin)
        form.addRow(self.fit_grid_units_btn)
        form.addRow(self.fit_quilt_btn)

        # Sashing controls (Square grids — collapsed by default when unused)
        self.grid_sashing_section = CollapsibleSection("Sashing (Square Grid)", expanded=False)
        self.grid_sashing_group = self.grid_sashing_section.body
        sash_form = QFormLayout(self.grid_sashing_group)
        sash_form.setContentsMargins(6, 6, 6, 6)
        self._sash_form = sash_form

        self.grid_sashing_width_spin = self._make_inch_spin(0.0, 12.0, 0.0)
        self.grid_sashing_width_spin.setToolTip(
            "Width of sashing strips between blocks (0 = no sashing)"
        )
        self.grid_sashing_outer_check = QCheckBox("Include Outer Edges")
        self.grid_sashing_cornerstones_check = QCheckBox("Cornerstones")
        self.grid_sashing_fabric_combo = QComboBox()
        self.grid_sashing_corner_fabric_combo = QComboBox()

        sash_form.addRow("Sashing Width:", self.grid_sashing_width_spin)
        sash_form.addRow("", self.grid_sashing_outer_check)
        sash_form.addRow("", self.grid_sashing_cornerstones_check)
        sash_form.addRow("Strip Fabric:", self.grid_sashing_fabric_combo)
        sash_form.addRow("Corner Fabric:", self.grid_sashing_corner_fabric_combo)

        # Strip quilt controls (Strip grids)
        self.grid_strip_section = CollapsibleSection("Strip Quilt Settings", expanded=True)
        self.grid_strip_box = self.grid_strip_section
        strip_form = QFormLayout(self.grid_strip_section.body)
        configure_compact_form(strip_form)
        self._strip_form = strip_form

        self.grid_strip_style_combo = QComboBox()
        for style in STRIP_STYLES:
            self.grid_strip_style_combo.addItem(STRIP_STYLE_LABELS[style], style)

        self.grid_strip_preset_combo = QComboBox()
        self.grid_strip_preset_combo.addItem("Custom Width", None)
        for label, _cut_w, fin_w in STRIP_WIDTH_PRESETS_IN:
            self.grid_strip_preset_combo.addItem(label, fin_w)

        self.grid_strip_width_spin = self._make_inch_spin(0.5, 18.0, 2.0)
        self.grid_strip_width_spin.setSingleStep(0.25)
        self.grid_strip_cut_label = QLabel('Cut: 2.5"')
        strip_w_row = QWidget()
        strip_w_lay = QHBoxLayout(strip_w_row)
        strip_w_lay.setContentsMargins(0, 0, 0, 0)
        strip_w_lay.setSpacing(6)
        strip_w_lay.addWidget(self.grid_strip_width_spin, 1)
        strip_w_lay.addWidget(self.grid_strip_cut_label)

        self.grid_strip_seg_len_spin = self._make_inch_spin(0.5, 48.0, 12.0)
        self.grid_strip_seg_len_spin.setSingleStep(0.5)

        self.grid_strip_stagger_spin = QDoubleSpinBox()
        self.grid_strip_stagger_spin.setRange(0.0, 0.95)
        self.grid_strip_stagger_spin.setDecimals(2)
        self.grid_strip_stagger_spin.setSingleStep(0.05)
        self.grid_strip_stagger_spin.setValue(0.5)

        self.grid_strip_amplitude_spin = QSpinBox()
        self.grid_strip_amplitude_spin.setRange(1, 12)
        self.grid_strip_amplitude_spin.setValue(3)

        self.grid_strip_rail_count_spin = QSpinBox()
        self.grid_strip_rail_count_spin.setRange(2, 8)
        self.grid_strip_rail_count_spin.setValue(3)

        self.grid_strip_var_widths_edit = QLineEdit()
        self.grid_strip_var_widths_edit.setPlaceholderText("e.g. 1.5, 2.5, 1.0")
        self.grid_strip_var_lengths_edit = QLineEdit()
        self.grid_strip_var_lengths_edit.setPlaceholderText("e.g. 8, 12, 6")

        self.grid_strip_symmetry_combo = QComboBox()
        for sym_mode in STRIP_SYMMETRY_MODES:
            self.grid_strip_symmetry_combo.addItem(STRIP_SYMMETRY_LABELS[sym_mode], sym_mode)

        self.grid_strip_cut_mode_combo = QComboBox()
        for cm in STRIP_CUT_MODES:
            self.grid_strip_cut_mode_combo.addItem(STRIP_CUT_MODE_LABELS[cm], cm)
        self.grid_strip_cut_mode_combo.setToolTip(
            "Default pieces same-fabric strips across WOF widths; "
            "switch to Continuous Lengthwise for seam-free lengthwise strips"
        )

        self.fill_strip_palette_btn = QPushButton("Fill Strip Quilt from Palette...")
        self.fill_strip_palette_btn.clicked.connect(self._on_fill_strip_palette_clicked)

        strip_form.addRow("Strip Style:", self.grid_strip_style_combo)
        strip_form.addRow("Precut Preset:", self.grid_strip_preset_combo)
        strip_form.addRow("Fin. Strip Width:", strip_w_row)
        strip_form.addRow("Segment Length:", self.grid_strip_seg_len_spin)
        strip_form.addRow("Brick Stagger:", self.grid_strip_stagger_spin)
        strip_form.addRow("Bargello Amp.:", self.grid_strip_amplitude_spin)
        strip_form.addRow("Rail Strip Count:", self.grid_strip_rail_count_spin)
        strip_form.addRow("Var. Widths (in):", self.grid_strip_var_widths_edit)
        strip_form.addRow("Var. Lengths (in):", self.grid_strip_var_lengths_edit)
        strip_form.addRow("Paint Symmetry:", self.grid_strip_symmetry_combo)
        strip_form.addRow("Strip Cutting:", self.grid_strip_cut_mode_combo)
        strip_form.addRow(self.fill_strip_palette_btn)

        grid_page = QWidget()
        grid_page_layout = QVBoxLayout(grid_page)
        grid_page_layout.setContentsMargins(0, 0, 0, 0)
        grid_page_layout.setSpacing(8)
        grid_page_layout.addWidget(self.grid_section)
        grid_page_layout.addWidget(self.grid_strip_section)
        grid_page_layout.addWidget(self.grid_sashing_section)
        grid_page_layout.addStretch(1)

        self.grid_fit_canvas_check.toggled.connect(self._on_grid_changed)
        self.grid_type_combo.currentIndexChanged.connect(self._on_grid_changed)
        self.grid_orientation_combo.currentIndexChanged.connect(self._on_grid_changed)
        self.grid_exact_60_check.toggled.connect(self._on_grid_exact_60_toggled)
        self.grid_cell_w_spin.valueChanged.connect(self._on_grid_cell_w_changed)
        self.grid_cell_h_spin.valueChanged.connect(self._on_grid_cell_h_changed)
        for widget in (
            self.grid_cols_spin,
            self.grid_rows_spin,
            self.grid_fill_w_spin,
            self.grid_fill_h_spin,
            self.grid_origin_x_spin,
            self.grid_origin_y_spin,
            self.grid_sashing_width_spin,
            self.grid_snap_inc_spin,
        ):
            widget.valueChanged.connect(self._on_grid_changed)
        self.grid_snap_together_check.toggled.connect(self._on_grid_changed)
        self.grid_sashing_outer_check.toggled.connect(self._on_grid_changed)
        self.grid_sashing_cornerstones_check.toggled.connect(self._on_grid_changed)
        self.grid_sashing_fabric_combo.currentIndexChanged.connect(
            lambda: self._on_sashing_fabric_changed("strip")
        )
        self.grid_sashing_corner_fabric_combo.currentIndexChanged.connect(
            lambda: self._on_sashing_fabric_changed("cornerstone")
        )
        self.grid_strip_style_combo.currentIndexChanged.connect(self._on_grid_changed)
        self.grid_strip_preset_combo.currentIndexChanged.connect(
            self._on_grid_strip_preset_changed
        )
        self.grid_strip_width_spin.valueChanged.connect(self._on_grid_strip_width_changed)
        self.grid_strip_seg_len_spin.valueChanged.connect(self._on_grid_changed)
        self.grid_strip_stagger_spin.valueChanged.connect(self._on_grid_changed)
        self.grid_strip_amplitude_spin.valueChanged.connect(self._on_grid_changed)
        self.grid_strip_rail_count_spin.valueChanged.connect(self._on_grid_changed)
        self.grid_strip_var_widths_edit.editingFinished.connect(self._on_grid_changed)
        self.grid_strip_var_lengths_edit.editingFinished.connect(self._on_grid_changed)
        self.grid_strip_symmetry_combo.currentIndexChanged.connect(self._on_grid_changed)
        self.grid_strip_cut_mode_combo.currentIndexChanged.connect(self._on_grid_changed)

        self.type_stack.addWidget(grid_page)

    def _select_sashing_fabrics_in_combos(
        self,
        spec: GridSpec,
        document: QuiltDocument | None,
    ) -> None:
        if document is None:
            return
        if spec.sashing_fabric_id and spec.sashing_fabric_id in document.fabrics:
            s_name = document.fabrics[spec.sashing_fabric_id].name
            for idx in range(self.grid_sashing_fabric_combo.count()):
                if self.grid_sashing_fabric_combo.itemText(idx) == s_name:
                    self.grid_sashing_fabric_combo.setCurrentIndex(idx)
                    break
        c_key = spec.sashing_cornerstone_fabric_id or spec.sashing_fabric_id
        if c_key and c_key in document.fabrics:
            c_name = document.fabrics[c_key].name
            for idx in range(self.grid_sashing_corner_fabric_combo.count()):
                if self.grid_sashing_corner_fabric_combo.itemText(idx) == c_name:
                    self.grid_sashing_corner_fabric_combo.setCurrentIndex(idx)
                    break

    @staticmethod
    def _parse_float_list(text: str) -> list[float]:
        vals: list[float] = []
        for tok in text.replace(";", ",").split(","):
            s = tok.strip()
            if not s:
                continue
            try:
                v = float(s)
            except ValueError:
                continue
            if 0.25 <= v <= 72.0:
                vals.append(v)
        return vals

    def _refresh_grid_strip_cut_label(self) -> None:
        sa = (
            max(0.0, float(self._current_document.seam_allowance_in))
            if self._current_document is not None
            else 0.25
        )
        cut_w = self.grid_strip_width_spin.inches() + 2.0 * sa
        self.grid_strip_cut_label.setText(f'Cut: {cut_w:g}"')

    def _populate_strip_controls(
        self,
        spec: GridSpec,
        document: QuiltDocument | None,
    ) -> None:
        s_idx = self.grid_strip_style_combo.findData(spec.strip_style)
        self.grid_strip_style_combo.setCurrentIndex(s_idx if s_idx >= 0 else 0)
        self.grid_strip_width_spin.set_inches(spec.strip_width_in)
        match_p = 0
        for idx in range(1, self.grid_strip_preset_combo.count()):
            pdata = self.grid_strip_preset_combo.itemData(idx)
            if isinstance(pdata, (int, float)) and abs(float(pdata) - spec.strip_width_in) < 0.02:
                match_p = idx
                break
        self.grid_strip_preset_combo.setCurrentIndex(match_p)
        sa = max(0.0, float(document.seam_allowance_in)) if document is not None else 0.25
        self.grid_strip_cut_label.setText(f'Cut: {spec.strip_width_in + 2.0 * sa:g}"')
        self.grid_strip_seg_len_spin.set_inches(spec.strip_segment_length_in)
        self.grid_strip_stagger_spin.setValue(spec.strip_stagger_ratio)
        self.grid_strip_amplitude_spin.setValue(spec.strip_bargello_amplitude)
        self.grid_strip_rail_count_spin.setValue(spec.strip_rail_count)
        self.grid_strip_var_widths_edit.setText(
            ", ".join(f"{v:g}" for v in spec.strip_variable_widths_in)
        )
        self.grid_strip_var_lengths_edit.setText(
            ", ".join(f"{v:g}" for v in spec.strip_variable_lengths_in)
        )
        sym_idx = self.grid_strip_symmetry_combo.findData(spec.strip_symmetry_mode)
        self.grid_strip_symmetry_combo.setCurrentIndex(sym_idx if sym_idx >= 0 else 0)
        cm_idx = self.grid_strip_cut_mode_combo.findData(spec.strip_cut_mode)
        self.grid_strip_cut_mode_combo.setCurrentIndex(cm_idx if cm_idx >= 0 else 0)

    def _on_grid_strip_preset_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        fin_w = self.grid_strip_preset_combo.currentData()
        if isinstance(fin_w, (int, float)):
            self._syncing = True
            try:
                self.grid_strip_width_spin.set_inches(float(fin_w))
            finally:
                self._syncing = False
            self._refresh_grid_strip_cut_label()
            self._on_grid_changed()

    def _on_grid_strip_width_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        val = self.grid_strip_width_spin.inches()
        match_p = 0
        for idx in range(1, self.grid_strip_preset_combo.count()):
            pdata = self.grid_strip_preset_combo.itemData(idx)
            if isinstance(pdata, (int, float)) and abs(float(pdata) - val) < 0.02:
                match_p = idx
                break
        self._syncing = True
        try:
            self.grid_strip_preset_combo.setCurrentIndex(match_p)
        finally:
            self._syncing = False
        self._refresh_grid_strip_cut_label()
        self._on_grid_changed()

    def _on_fill_strip_palette_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.fill_strip_palette_requested.emit(self._current_layer_id)

    def _sync_grid_enabled_fields(
        self,
        grid_type: str,
        fit_to_canvas: bool,
        *,
        sashing_width_in: float | None = None,
        sashing_cornerstones: bool | None = None,
        strip_style: str | None = None,
    ) -> None:
        is_square = grid_type == "square"
        is_modular = grid_type == "modular"
        is_strip = grid_type == "strip"
        has_orient = grid_type in ("hex", "triangle", "strip")
        is_tri_or_dia = grid_type in ("triangle", "diamond")
        gf = self._grid_form

        sync_form_row_enabled(
            gf,
            self.grid_orientation_combo,
            has_orient,
            disabled_reason="Orientation switching applies to Hexagon, Triangle, and Strip grids",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            gf,
            self.grid_exact_60_check,
            is_tri_or_dia,
            disabled_reason="Exact 60° angle lock applies to Triangle and Diamond grids",
            hide_when_disabled=True,
        )
        if grid_type == "triangle":
            self.grid_exact_60_check.setText("Exact 60° Equilateral")
        elif grid_type == "diamond":
            self.grid_exact_60_check.setText("Exact 60° Diamond")
        else:
            self.grid_exact_60_check.setText("Exact 60° Proportion")
        sync_form_row_enabled(
            gf,
            self.fit_grid_units_btn,
            not is_modular and not is_strip,
            disabled_reason=(
                "Strip widths follow Strip Quilt Settings"
                if is_strip
                else "Modular blocks are sized individually"
            ),
            hide_when_disabled=True,
        )

        sync_form_row_enabled(
            gf,
            self.grid_cols_spin,
            is_square,
            disabled_reason="Columns are computed automatically for non-Square grid types",
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            gf,
            self.grid_rows_spin,
            is_square,
            disabled_reason="Rows are computed automatically for non-Square grid types",
            hide_when_disabled=True,
        )

        cell_w_enabled = (
            (not is_modular) and (not is_strip) and ((not is_square) or (not fit_to_canvas))
        )
        cell_w_reason = (
            "Strip width is configured in Strip Quilt Settings"
            if is_strip
            else (
                "Modular blocks each have their own individual size"
                if is_modular
                else "Uncheck 'Fit to Quilt Canvas' to set block width independently"
            )
        )
        sync_form_row_enabled(
            gf,
            self.grid_cell_w_spin,
            cell_w_enabled,
            disabled_reason=cell_w_reason,
            hide_when_disabled=is_modular or is_strip,
        )

        uses_height = grid_type in ("square", "diamond", "triangle", "tumbler")
        cell_h_enabled = (
            uses_height
            and (not is_modular)
            and (not is_strip)
            and ((not is_square) or (not fit_to_canvas))
        )
        if is_modular:
            cell_h_reason = "Modular blocks each have their own individual size"
        elif not uses_height:
            cell_h_reason = "Cell height is tied to Cell Width for this geometry"
        else:
            cell_h_reason = "Uncheck 'Fit to Quilt Canvas' to set block height independently"
        sync_form_row_enabled(
            gf,
            self.grid_cell_h_spin,
            cell_h_enabled,
            disabled_reason=cell_h_reason,
            hide_when_disabled=(not uses_height) or is_modular or is_strip,
        )

        fill_enabled = (not is_square) and (not fit_to_canvas)
        fill_reason = (
            "Square grid dimensions come from Columns × Cell Width"
            if is_square
            else "Uncheck 'Fit to Quilt Canvas' to edit independent Fill Width/Height"
        )
        sync_form_row_enabled(
            gf,
            self.grid_fill_w_spin,
            fill_enabled,
            disabled_reason=fill_reason,
            hide_when_disabled=is_square,
        )
        sync_form_row_enabled(
            gf,
            self.grid_fill_h_spin,
            fill_enabled,
            disabled_reason=fill_reason,
            hide_when_disabled=is_square,
        )

        origin_reason = "Uncheck 'Fit to Quilt Canvas' to unlock custom Origin X/Y"
        sync_form_row_enabled(
            gf,
            self.grid_origin_x_spin,
            not fit_to_canvas,
            disabled_reason=origin_reason,
            hide_when_disabled=False,
        )
        sync_form_row_enabled(
            gf,
            self.grid_origin_y_spin,
            not fit_to_canvas,
            disabled_reason=origin_reason,
            hide_when_disabled=False,
        )

        modular_reason = "Only applies to Modular / Mixed-Size grids"
        sync_form_row_enabled(
            gf,
            self.grid_snap_together_check,
            is_modular,
            disabled_reason=modular_reason,
            hide_when_disabled=True,
        )
        snap_inc_enabled = is_modular and self.grid_snap_together_check.isChecked()
        snap_inc_reason = (
            modular_reason
            if not is_modular
            else "Enable 'Snap Blocks Together' to configure snap increment"
        )
        sync_form_row_enabled(
            gf,
            self.grid_snap_inc_spin,
            snap_inc_enabled,
            disabled_reason=snap_inc_reason,
            hide_when_disabled=True,
        )
        sync_form_row_enabled(
            gf,
            self.fit_quilt_btn,
            not fit_to_canvas,
            disabled_reason="Already fitted to the quilt canvas",
            hide_when_disabled=fit_to_canvas,
        )

        self.grid_strip_section.setVisible(is_strip)
        self.grid_strip_section.body.setEnabled(
            is_strip and not (self._current_layer is not None and self._current_layer.locked)
        )
        if is_strip:
            cur_style = strip_style or str(
                self.grid_strip_style_combo.currentData() or "jelly_roll"
            )
            st_f = self._strip_form
            sync_form_row_enabled(
                st_f,
                self.grid_strip_seg_len_spin,
                cur_style in ("brick", "bargello", "rail_fence", "variable"),
                disabled_reason="Jelly Roll strips span full quilt width/height",
                hide_when_disabled=True,
            )
            sync_form_row_enabled(
                st_f,
                self.grid_strip_stagger_spin,
                cur_style == "brick",
                disabled_reason="Only applies to Running-Bond Brick strips",
                hide_when_disabled=True,
            )
            sync_form_row_enabled(
                st_f,
                self.grid_strip_amplitude_spin,
                cur_style == "bargello",
                disabled_reason="Only applies to Bargello Wave style",
                hide_when_disabled=True,
            )
            sync_form_row_enabled(
                st_f,
                self.grid_strip_rail_count_spin,
                cur_style == "rail_fence",
                disabled_reason="Only applies to Rail Fence style",
                hide_when_disabled=True,
            )
            sync_form_row_enabled(
                st_f,
                self.grid_strip_var_widths_edit,
                cur_style == "variable",
                disabled_reason="Only applies to Variable-Width Modern Strips",
                hide_when_disabled=True,
            )
            sync_form_row_enabled(
                st_f,
                self.grid_strip_var_lengths_edit,
                cur_style == "variable",
                disabled_reason="Only applies to Variable-Width Modern Strips",
                hide_when_disabled=True,
            )

        sw = (
            sashing_width_in
            if sashing_width_in is not None
            else self.grid_sashing_width_spin.inches()
        )
        cs = (
            sashing_cornerstones
            if sashing_cornerstones is not None
            else self.grid_sashing_cornerstones_check.isChecked()
        )
        has_sash = is_square and sw > 1e-6
        self.grid_sashing_section.setVisible(is_square)
        self.grid_sashing_section.setEnabled(is_square)
        self.grid_sashing_group.setEnabled(
            is_square and not (self._current_layer is not None and self._current_layer.locked)
        )
        if has_sash and not self.grid_sashing_section.is_expanded():
            self.grid_sashing_section.set_expanded(True)

        sf = self._sash_form
        sash_reason = "Set Sashing Width > 0 to configure sashing strips"
        sync_form_row_enabled(
            sf, self.grid_sashing_outer_check, has_sash, disabled_reason=sash_reason
        )
        sync_form_row_enabled(
            sf, self.grid_sashing_cornerstones_check, has_sash, disabled_reason=sash_reason
        )
        sync_form_row_enabled(
            sf, self.grid_sashing_fabric_combo, has_sash, disabled_reason=sash_reason
        )
        sync_form_row_enabled(
            sf,
            self.grid_sashing_corner_fabric_combo,
            has_sash and cs,
            disabled_reason=(
                sash_reason if not has_sash else "Enable Cornerstones to choose a corner fabric"
            ),
        )

    @staticmethod
    def _exact_60_height(gtype: str, width_in: float) -> float:
        if gtype == "triangle":
            return max(0.5, min(48.0, round(width_in * math.sqrt(3.0) / 2.0, 2)))
        if gtype == "diamond":
            return max(0.5, min(48.0, round(width_in * math.sqrt(3.0), 2)))
        return width_in

    def _populate_grid_orientation_combo(
        self,
        grid_type: str,
        current_orientation: str = "default",
    ) -> None:
        self.grid_orientation_combo.blockSignals(True)
        try:
            self.grid_orientation_combo.clear()
            if grid_type == "hex":
                self.grid_orientation_combo.addItem("Pointy-Top (Vertical)", "pointy")
                self.grid_orientation_combo.addItem("Flat-Top (Horizontal)", "flat")
                target = "flat" if current_orientation == "flat" else "pointy"
            elif grid_type == "triangle":
                self.grid_orientation_combo.addItem("Horizontal (Up / Down)", "horizontal")
                self.grid_orientation_combo.addItem("Vertical (Left / Right)", "vertical")
                target = "vertical" if current_orientation == "vertical" else "horizontal"
            elif grid_type == "strip":
                self.grid_orientation_combo.addItem("Horizontal Strips", "horizontal")
                self.grid_orientation_combo.addItem("Vertical Strips", "vertical")
                target = "vertical" if current_orientation == "vertical" else "horizontal"
            else:
                self.grid_orientation_combo.addItem("Standard", "default")
                target = "default"
            idx = self.grid_orientation_combo.findData(target)
            self.grid_orientation_combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self.grid_orientation_combo.blockSignals(False)

    def _on_fit_grid_units_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.fit_grid_units_requested.emit(self._current_layer_id)

    def _on_grid_exact_60_toggled(self, checked: bool) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        gtype = str(self.grid_type_combo.currentData())
        if checked and gtype in ("triangle", "diamond"):
            self._syncing = True
            try:
                target_h = self._exact_60_height(gtype, self.grid_cell_w_spin.inches())
                self.grid_cell_h_spin.set_inches(target_h)
            finally:
                self._syncing = False
            self._on_grid_changed()

    def _on_grid_cell_w_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        gtype = str(self.grid_type_combo.currentData())
        if gtype in ("triangle", "diamond") and self.grid_exact_60_check.isChecked():
            self._syncing = True
            try:
                target_h = self._exact_60_height(gtype, self.grid_cell_w_spin.inches())
                self.grid_cell_h_spin.set_inches(target_h)
            finally:
                self._syncing = False
        self._on_grid_changed()

    def _on_grid_cell_h_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        gtype = str(self.grid_type_combo.currentData())
        if gtype in ("triangle", "diamond"):
            expected_h = self._exact_60_height(gtype, self.grid_cell_w_spin.inches())
            if abs(self.grid_cell_h_spin.inches() - expected_h) > 0.08:
                self._syncing = True
                try:
                    self.grid_exact_60_check.setChecked(False)
                finally:
                    self._syncing = False
        self._on_grid_changed()

    def _on_grid_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        gtype = str(self.grid_type_combo.currentData())
        prev_gtype = (
            self._current_layer.grid_spec.grid_type
            if isinstance(self._current_layer, GridLayer)
            else gtype
        )
        if gtype != prev_gtype:
            self._populate_grid_orientation_combo(gtype, "default")
            if gtype in ("triangle", "diamond"):
                self._syncing = True
                try:
                    self.grid_exact_60_check.setChecked(True)
                    self.grid_cell_h_spin.set_inches(
                        self._exact_60_height(gtype, self.grid_cell_w_spin.inches())
                    )
                finally:
                    self._syncing = False
        is_square = gtype == "square"
        fit_to_canvas = self.grid_fit_canvas_check.isChecked()
        sash_w = self.grid_sashing_width_spin.inches() if is_square else 0.0
        sash_cs = self.grid_sashing_cornerstones_check.isChecked() if is_square else False
        sash_outer = self.grid_sashing_outer_check.isChecked() if is_square else False
        existing_sash_fab = (
            self._current_layer.grid_spec.sashing_fabric_id
            if isinstance(self._current_layer, GridLayer)
            else None
        )
        existing_cs_fab = (
            self._current_layer.grid_spec.sashing_cornerstone_fabric_id
            if isinstance(self._current_layer, GridLayer)
            else None
        )
        cur_strip_style = str(self.grid_strip_style_combo.currentData() or "jelly_roll")
        self._sync_grid_enabled_fields(
            gtype,
            fit_to_canvas,
            sashing_width_in=sash_w,
            sashing_cornerstones=sash_cs,
            strip_style=cur_strip_style,
        )
        orient = (
            str(self.grid_orientation_combo.currentData() or "default")
            if gtype in ("hex", "triangle", "strip")
            else "default"
        )
        strip_style_val: StripStyle = (
            cur_strip_style  # type: ignore[assignment]
            if gtype == "strip"
            else "jelly_roll"
        )
        strip_cut_mode_val: StripCutMode = (
            self.grid_strip_cut_mode_combo.currentData() or "pieced_wof"
            if gtype == "strip"
            else "pieced_wof"
        )
        spec = GridSpec(
            grid_type=gtype,
            cols=self.grid_cols_spin.value(),
            rows=self.grid_rows_spin.value(),
            cell_width_in=self.grid_cell_w_spin.inches(),
            cell_height_in=self.grid_cell_h_spin.inches(),
            origin_x_in=self.grid_origin_x_spin.inches(),
            origin_y_in=self.grid_origin_y_spin.inches(),
            clip_width_in=None if is_square else self.grid_fill_w_spin.inches(),
            clip_height_in=None if is_square else self.grid_fill_h_spin.inches(),
            fit_to_canvas=fit_to_canvas,
            sashing_width_in=sash_w,
            sashing_fabric_id=existing_sash_fab,
            sashing_cornerstones=sash_cs,
            sashing_cornerstone_fabric_id=existing_cs_fab,
            sashing_outer_edges=sash_outer,
            snap_blocks_together=self.grid_snap_together_check.isChecked(),
            snap_increment_in=max(0.25, self.grid_snap_inc_spin.inches()),
            grid_line_color=self._current_grid_line_color,
            orientation=orient,
            strip_style=strip_style_val,
            strip_width_in=self.grid_strip_width_spin.inches(),
            strip_segment_length_in=self.grid_strip_seg_len_spin.inches(),
            strip_variable_widths_in=self._parse_float_list(
                self.grid_strip_var_widths_edit.text()
            ),
            strip_variable_lengths_in=self._parse_float_list(
                self.grid_strip_var_lengths_edit.text()
            ),
            strip_stagger_ratio=self.grid_strip_stagger_spin.value(),
            strip_bargello_amplitude=int(self.grid_strip_amplitude_spin.value()),
            strip_rail_count=self.grid_strip_rail_count_spin.value(),
            strip_symmetry_mode=str(
                self.grid_strip_symmetry_combo.currentData() or "none"
            ),
            strip_cut_mode=strip_cut_mode_val,
        )
        self.grid_spec_changed.emit(self._current_layer_id, spec)

    @staticmethod
    def _make_grid_swatch_icon(color_hex: str) -> QIcon:
        px = QPixmap(14, 14)
        px.fill(Qt.GlobalColor.transparent)
        painter = QPainter(px)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(QColor(color_hex))
        painter.setPen(QPen(QColor(0, 0, 0, 75), 1.0))
        painter.drawRoundedRect(QRectF(1.5, 1.5, 11.0, 11.0), 3.0, 3.0)
        painter.end()
        return QIcon(px)

    def _refresh_grid_line_color_ui(self, resolved_hex: str) -> None:
        self.grid_line_color_btn.setIcon(self._make_grid_swatch_icon(resolved_hex))
        self.grid_line_color_btn.setIconSize(QSize(14, 14))
        if self._current_grid_line_color is None:
            self.grid_line_color_btn.setText(f"Auto ({resolved_hex})")
            self.grid_line_color_auto_btn.setEnabled(False)
        else:
            self.grid_line_color_btn.setText(self._current_grid_line_color)
            self.grid_line_color_auto_btn.setEnabled(True)

    def set_grid_line_color(self, color_hex: str | None) -> None:
        """Apply or reset the active GridLayer's custom grid-line color."""
        if self._current_layer_id is None or not isinstance(self._current_layer, GridLayer):
            return
        self._current_grid_line_color = color_hex.upper() if color_hex else None
        resolved = (
            self._current_grid_line_color
            if self._current_grid_line_color is not None
            else (
                resolve_grid_line_color(
                    self._current_document.layers,
                    GridLayer(
                        id=self._current_layer.id,
                        name=self._current_layer.name,
                        grid_spec=GridSpec(grid_line_color=None),
                    ),
                )
                if self._current_document is not None
                else DEFAULT_SINGLE_GRID_LINE_COLOR
            )
        )
        self._refresh_grid_line_color_ui(resolved)
        self._on_grid_changed()

    def _on_pick_grid_line_color(self) -> None:
        if self._current_layer_id is None or not isinstance(self._current_layer, GridLayer):
            return
        initial_hex = (
            resolve_grid_line_color(self._current_document.layers, self._current_layer)
            if self._current_document is not None
            else (self._current_grid_line_color or DEFAULT_SINGLE_GRID_LINE_COLOR)
        )
        chosen = QColorDialog.getColor(
            QColor(initial_hex),
            self,
            "Choose Grid Line Color",
        )
        if chosen.isValid():
            self.set_grid_line_color(chosen.name().upper())

    def _on_reset_grid_line_color(self) -> None:
        self.set_grid_line_color(None)

    def _on_sashing_fabric_changed(self, part: str) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        combo = (
            self.grid_sashing_fabric_combo
            if part == "strip"
            else self.grid_sashing_corner_fabric_combo
        )
        fabric = combo.currentData()
        if isinstance(fabric, Fabric):
            self.sashing_fabric_applied.emit(self._current_layer_id, part, fabric)
