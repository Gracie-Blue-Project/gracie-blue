from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry import block_from_fpp_pattern
from gracie_blue.models import (
    DEFAULT_CANVAS_COLOR_HEX,
    DEFAULT_SINGLE_GRID_LINE_COLOR,
    Block,
    BorderLayer,
    CanvasBackgroundSpec,
    DisplayUnits,
    Fabric,
    FPPLayer,
    FPPPattern,
    FreeformLayer,
    GridLayer,
    Layer,
    QuiltDocument,
    ReferenceLayer,
    is_sketch_fabric,
    resolve_grid_line_color,
)
from gracie_blue.ui.designer_common import (
    configure_compact_combo,
    configure_wrapping_label,
)
from gracie_blue.ui.icons import render_fabric_icon, render_fpp_pattern_icon, render_ui_icon
from gracie_blue.ui.properties_panel.block_fpp_section import BlockFppPropertiesMixin
from gracie_blue.ui.properties_panel.border_section import BorderSectionMixin
from gracie_blue.ui.properties_panel.fpp_section import FPPSectionMixin
from gracie_blue.ui.properties_panel.freeform_section import FreeformSectionMixin
from gracie_blue.ui.properties_panel.grid_section import GridSectionMixin
from gracie_blue.ui.properties_panel.reference_section import ReferenceSectionMixin
from gracie_blue.ui.properties_panel.widgets import (
    PAGE_BORDER,
    PAGE_EMPTY,
    PAGE_FPP,
    PAGE_FREEFORM,
    PAGE_GRID,
    PAGE_REFERENCE,
    AutoHeightStackedWidget,
    CollapsibleSection,
    _LengthSpinBox,
    configure_compact_form,
)
from gracie_blue.ui.theme import ThemeName, get_studio_palette


class PropertiesPanelWidget(
    GridSectionMixin,
    BorderSectionMixin,
    FreeformSectionMixin,
    ReferenceSectionMixin,
    FPPSectionMixin,
    BlockFppPropertiesMixin,
    QWidget,
):
    """Live inspector pane for adjusting GridLayer and BorderLayer properties."""

    quilt_size_changed = Signal(float, float)  # width_in, height_in
    display_units_changed = Signal(str)  # "in" | "mm" | "cm"
    layer_renamed = Signal(str, str)
    layer_visibility_changed = Signal(str, bool)
    layer_lock_changed = Signal(str, bool)
    layer_opacity_changed = Signal(str, float)
    grid_spec_changed = Signal(str, object)  # layer_id, GridSpec
    sashing_fabric_applied = Signal(str, str, object)  # layer_id, "strip"|"cornerstone", Fabric
    border_spec_changed = Signal(str, object)  # layer_id, BorderSpec
    border_fabric_applied = Signal(str, str, object)  # layer_id, "edge"|"secondary", Fabric
    border_pieced_block_changed = Signal(str, object)  # layer_id, Block | None
    border_center_block_changed = Signal(str, object)  # layer_id, Block | None
    border_corner_block_changed = Signal(str, object)  # layer_id, Block | None
    fit_quilt_bounds_requested = Signal()
    fit_grid_units_requested = Signal(str)  # layer_id
    fill_strip_palette_requested = Signal(str)  # layer_id
    fit_border_units_requested = Signal(str)  # layer_id
    reset_border_unit_rotations_requested = Signal(str)  # layer_id
    reset_border_patch_colors_requested = Signal(str)  # layer_id
    scrappy_border_requested = Signal(str)  # layer_id
    wrap_border_requested = Signal(str)  # layer_id
    freeform_item_selected = Signal(str, str, str)  # layer_id, item_kind, item_id
    freeform_item_renamed = Signal(str, str, str, str)  # layer_id, item_kind, item_id, new_name
    freeform_item_transform_changed = Signal(
        str, str, str, float, float, float, float
    )  # layer_id, item_kind, item_id, x_in, y_in, scale, rotation_deg
    freeform_item_deleted = Signal(str, str, str)  # layer_id, item_kind, item_id
    freeform_item_duplicated = Signal(str, str, str)  # layer_id, item_kind, item_id
    freeform_item_flipped = Signal(str, str, str, str)  # layer_id, item_kind, item_id, "h"|"v"
    freeform_item_reordered = Signal(
        str, str, str, str
    )  # layer_id, item_kind, item_id, "back"|"backward"|"forward"|"front"
    freeform_polygon_smoothed = Signal(str, str)  # layer_id, polygon_id
    freeform_fabric_applied = Signal(str, str, object)  # layer_id, polygon_id, Fabric
    reference_spec_changed = Signal(
        str, str, float, float, float, float, float
    )  # layer_id, image_path, x_in, y_in, width_in, height_in, rotation_deg
    reference_fit_canvas_requested = Signal(str)  # layer_id
    fpp_show_numbers_changed = Signal(str, bool)  # layer_id, show_numbers
    fpp_section_updated = Signal(
        str, str, str, float, float, float, float, float
    )  # layer_id, section_id, label, x_in, y_in, width_in, height_in, rotation_deg
    fpp_piece_order_swapped = Signal(str, str, int, int)  # layer_id, section_id, num_a, num_b
    fpp_export_pdf_requested = Signal(str, str)  # layer_id, section_id
    canvas_background_changed = Signal(object)  # CanvasBackgroundSpec
    canvas_background_fabric_pick_requested = Signal()
    block_edit_requested = Signal(object)  # Block
    block_place_tool_requested = Signal()
    fpp_pattern_edit_requested = Signal(object)  # FPPPattern
    fpp_pattern_export_pdf_requested = Signal(object)  # FPPPattern
    fpp_pattern_suggested_size_changed = Signal(object, float, float)  # pattern, w_in, h_in
    placed_block_transform_changed = Signal(
        str, str, str, float, float, float, float, float, bool, bool
    )  # layer_id, kind, target_id, x, y, w, h, rot_deg, flip_h, flip_v
    placed_block_reset_requested = Signal(str, str, str, str)  # layer_id, kind, target_id, mode

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        detached_panels: bool = False,
    ) -> None:
        super().__init__(parent)
        self._detached_panels: bool = detached_panels
        self._syncing: bool = False
        self._current_layer_id: str | None = None
        self._current_layer: Layer | None = None
        self._current_document: QuiltDocument | None = None
        self._blocks: list[Block] = []
        self._fabrics: list[Fabric] = []
        self._display_units: DisplayUnits = "in"
        self._length_spins: list[_LengthSpinBox] = []
        self._dark_mode: bool = False
        self._current_grid_line_color: str | None = None

        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(6)

        # Quilt Canvas Size Section (hosted in independent Quilt dock when detached)
        self.quilt_section = CollapsibleSection("Quilt Canvas", expanded=True)
        self.quilt_section.toggle_button.setMinimumWidth(0)
        self.quilt_section.toggle_button.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.quilt_group = self.quilt_section.body
        quilt_form = QFormLayout(self.quilt_group)
        configure_compact_form(quilt_form)
        quilt_form.setContentsMargins(4, 4, 4, 4)
        quilt_form.setHorizontalSpacing(6)
        self.display_units_combo = QComboBox()
        configure_compact_combo(self.display_units_combo, min_chars=6)
        self.display_units_combo.addItem("Inches (in)", "in")
        self.display_units_combo.addItem("Millimeters (mm)", "mm")
        self.display_units_combo.addItem("Centimeters (cm)", "cm")
        self.display_units_combo.currentIndexChanged.connect(self._on_display_units_changed)
        self.quilt_width_spin = self._make_inch_spin(4.0, 300.0, 48.0)
        self.quilt_height_spin = self._make_inch_spin(4.0, 300.0, 48.0)
        self.quilt_width_spin.setMinimumWidth(0)
        self.quilt_height_spin.setMinimumWidth(0)
        self.quilt_width_spin.setMaximumWidth(72)
        self.quilt_height_spin.setMaximumWidth(72)
        self.quilt_width_spin.valueChanged.connect(self._on_quilt_size_changed)
        self.quilt_height_spin.valueChanged.connect(self._on_quilt_size_changed)
        quilt_dim_row = QHBoxLayout()
        quilt_dim_row.setContentsMargins(0, 0, 0, 0)
        quilt_dim_row.setSpacing(4)
        times_lbl = QLabel("×")
        times_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        quilt_dim_row.addWidget(self.quilt_width_spin, 1)
        quilt_dim_row.addWidget(times_lbl)
        quilt_dim_row.addWidget(self.quilt_height_spin, 1)
        quilt_form.addRow("Units:", self.display_units_combo)
        quilt_form.addRow("Size:", quilt_dim_row)

        self.canvas_bg_mode_combo = QComboBox()
        configure_compact_combo(self.canvas_bg_mode_combo, min_chars=6)
        self.canvas_bg_mode_combo.addItem("Color (Backdrop)", "color")
        self.canvas_bg_mode_combo.addItem("Fabric (Wholecloth)", "fabric")
        self.canvas_bg_mode_combo.setToolTip(
            "Choose a display canvas color (zero yardage) or optional wholecloth fabric"
        )
        self.canvas_bg_mode_combo.currentIndexChanged.connect(
            self._on_canvas_bg_mode_changed
        )
        quilt_form.addRow("Backdrop:", self.canvas_bg_mode_combo)

        self._canvas_bg_color_row_widget = QWidget()
        c_row = QHBoxLayout(self._canvas_bg_color_row_widget)
        c_row.setContentsMargins(0, 0, 0, 0)
        c_row.setSpacing(4)
        self.canvas_bg_color_btn = QPushButton(DEFAULT_CANVAS_COLOR_HEX)
        self.canvas_bg_color_btn.setToolTip("Pick the quilt canvas backdrop color")
        self.canvas_bg_color_btn.clicked.connect(self._on_pick_canvas_bg_color)
        self.canvas_bg_reset_btn = QPushButton("↺")
        self.canvas_bg_reset_btn.setFixedWidth(26)
        self.canvas_bg_reset_btn.setToolTip(
            f"Reset canvas color to default ({DEFAULT_CANVAS_COLOR_HEX})"
        )
        self.canvas_bg_reset_btn.clicked.connect(self._on_reset_canvas_bg_color)
        c_row.addWidget(self.canvas_bg_color_btn, 1)
        c_row.addWidget(self.canvas_bg_reset_btn)
        self._canvas_bg_color_label = QLabel("Color:")
        quilt_form.addRow(self._canvas_bg_color_label, self._canvas_bg_color_row_widget)

        self._canvas_bg_fabric_row_widget = QWidget()
        f_row = QVBoxLayout(self._canvas_bg_fabric_row_widget)
        f_row.setContentsMargins(0, 0, 0, 0)
        f_row.setSpacing(3)
        self.canvas_bg_fabric_btn = QPushButton("Choose Fabric…")
        self.canvas_bg_fabric_btn.setIconSize(QSize(16, 16))
        self.canvas_bg_fabric_btn.setStyleSheet("text-align: left; padding: 3px 6px;")
        self.canvas_bg_fabric_btn.setToolTip(
            "Choose a library fabric or sketch color for the wholecloth background"
        )
        self.canvas_bg_fabric_btn.clicked.connect(
            self.canvas_background_fabric_pick_requested.emit
        )
        self.canvas_bg_yardage_check = QCheckBox("Include Wholecloth Yardage")
        self.canvas_bg_yardage_check.setToolTip(
            "Count this wholecloth fabric in yardage estimates (excluded from cutter nesting)"
        )
        self.canvas_bg_yardage_check.toggled.connect(self._on_canvas_bg_yardage_toggled)
        f_row.addWidget(self.canvas_bg_fabric_btn)
        f_row.addWidget(self.canvas_bg_yardage_check)
        self._canvas_bg_fabric_label = QLabel("Fabric:")
        quilt_form.addRow(self._canvas_bg_fabric_label, self._canvas_bg_fabric_row_widget)
        self._sync_canvas_bg_visibility("color")

        self.quilt_fit_layers_btn = QPushButton("Fit Quilt Size to Layers")
        self.quilt_fit_layers_btn.setToolTip(
            "Resize quilt bounds to tightly enclose all visible layers"
        )
        self.quilt_fit_layers_btn.clicked.connect(self.fit_quilt_bounds_requested.emit)
        self.quilt_summary_label = QLabel("")
        configure_wrapping_label(self.quilt_summary_label)
        self.quilt_summary_label.setProperty("role", "muted")

        # Common Layer Section / compact Inspector header bar
        self.common_section = CollapsibleSection("Layer", expanded=True)
        self.common_group = self.common_section.body
        common_form = QFormLayout(self.common_group)
        configure_compact_form(common_form)

        self.name_edit = QLineEdit()
        self.name_edit.editingFinished.connect(self._on_name_edited)

        flags_row = QHBoxLayout()
        self.visible_check = QCheckBox("Visible")
        self.locked_check = QCheckBox("Locked")
        self.visible_check.toggled.connect(self._on_visible_toggled)
        self.locked_check.toggled.connect(self._on_locked_toggled)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_spin = QSpinBox()
        self.opacity_spin.setRange(0, 100)
        self.opacity_spin.setSuffix("%")
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider_changed)
        self.opacity_spin.valueChanged.connect(self._on_opacity_spin_changed)

        self.inspector_type_badge = QLabel("")
        self.inspector_type_badge.setProperty("role", "muted")
        self.inspector_header_bar: QWidget | None = None

        if self._detached_panels:
            hdr_bar = QWidget()
            hdr_lay = QHBoxLayout(hdr_bar)
            hdr_lay.setContentsMargins(2, 2, 2, 2)
            hdr_lay.setSpacing(6)
            hdr_lay.addWidget(self.name_edit, 1)
            hdr_lay.addWidget(self.locked_check)
            hdr_lay.addWidget(self.inspector_type_badge)
            self.inspector_header_bar = hdr_bar
            root.addWidget(hdr_bar)
            self.common_section.setVisible(False)
        else:
            flags_row.addWidget(self.visible_check)
            flags_row.addWidget(self.locked_check)
            flags_row.addStretch(1)
            opacity_row = QHBoxLayout()
            opacity_row.addWidget(self.opacity_slider, 1)
            opacity_row.addWidget(self.opacity_spin)
            common_form.addRow("Name:", self.name_edit)
            common_form.addRow("State:", flags_row)
            common_form.addRow("Opacity:", opacity_row)
            root.addWidget(self.quilt_section)
            root.addWidget(self.common_section)

        # Contextual locked notice with 1-click Unlock button
        self.locked_banner = QFrame()
        banner_layout = QHBoxLayout(self.locked_banner)
        banner_layout.setContentsMargins(8, 5, 8, 5)
        banner_layout.setSpacing(6)
        self.locked_banner_label = QLabel("Layer locked — layout controls read-only.")
        self.locked_banner_label.setWordWrap(True)
        self.unlock_banner_btn = QPushButton("Unlock")
        self.unlock_banner_btn.setToolTip(
            "Unlock this layer so its properties and canvas items can be edited"
        )
        self.unlock_banner_btn.clicked.connect(lambda: self.locked_check.setChecked(False))
        banner_layout.addWidget(self.locked_banner_label, 1)
        banner_layout.addWidget(self.unlock_banner_btn)
        self._style_locked_banner()
        self.locked_banner.setVisible(False)
        root.addWidget(self.locked_banner)

        # Type-specific stack
        self.type_stack = AutoHeightStackedWidget()
        self._build_empty_page()
        self._build_grid_page()
        self._build_border_page()
        self._build_freeform_page()
        self._build_reference_page()
        self._build_fpp_page()
        root.addWidget(self.type_stack)

        self.quilt_panel: QWidget | None = None
        self.transform_panel: QWidget | None = None
        self.transform_empty_label: QLabel | None = None

        if self._detached_panels:
            q_content = QWidget()
            q_lay = QVBoxLayout(q_content)
            q_lay.setContentsMargins(4, 4, 4, 4)
            q_lay.setSpacing(6)
            q_lay.addWidget(self.quilt_section)
            q_lay.addWidget(self.quilt_fit_layers_btn)
            q_lay.addWidget(self.quilt_summary_label)
            q_lay.addStretch(1)
            q_scroll = QScrollArea()
            q_scroll.setWidgetResizable(True)
            q_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            q_scroll.setWidget(q_content)
            self.quilt_panel = q_scroll

            t_content = QWidget()
            t_lay = QVBoxLayout(t_content)
            t_lay.setContentsMargins(4, 4, 4, 4)
            t_lay.setSpacing(6)
            self._build_block_fpp_sections(t_lay)
            t_empty = QLabel(
                "Select a placed block, FPP pattern, or item to inspect and transform."
            )
            t_empty.setWordWrap(True)
            t_empty.setProperty("role", "muted")
            t_empty.setStyleSheet("padding: 8px;")
            self.transform_empty_label = t_empty
            t_lay.addWidget(t_empty)
            t_lay.addStretch(1)
            t_scroll = QScrollArea()
            t_scroll.setWidgetResizable(True)
            t_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            t_scroll.setWidget(t_content)
            self.transform_panel = t_scroll
        else:
            self._build_block_fpp_sections(root)

        root.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        for container in (self, self.quilt_panel, self.transform_panel):
            if container is not None:
                for form in container.findChildren(QFormLayout):
                    configure_compact_form(form)
                for combo in container.findChildren(QComboBox):
                    configure_compact_combo(combo, min_chars=8)

        self.set_layer(None)

    # ------------------------------------------------------------------
    # Inspector pages
    # ------------------------------------------------------------------

    def _build_empty_page(self) -> None:
        empty = QLabel("Select a layer to edit its properties.")
        empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        empty.setProperty("role", "muted")
        empty.setStyleSheet("padding: 6px;")
        self.type_stack.addWidget(empty)

    def _make_inch_spin(self, min_val: float, max_val: float, default: float) -> _LengthSpinBox:
        spin = _LengthSpinBox(min_val, max_val, default)
        spin.set_display_units(self._display_units)
        self._length_spins.append(spin)
        return spin

    def set_display_units(self, units: DisplayUnits) -> None:
        if self._display_units == units:
            return
        self._syncing = True
        try:
            self._display_units = units
            idx = self.display_units_combo.findData(units)
            if idx >= 0:
                self.display_units_combo.setCurrentIndex(idx)
            for spin in self._length_spins:
                spin.set_display_units(units)
            self._refresh_quilt_summary()
        finally:
            self._syncing = False

    def _on_display_units_changed(self) -> None:
        if self._syncing:
            return
        data = self.display_units_combo.currentData()
        if data in ("in", "mm", "cm"):
            self.set_display_units(data)
            self.display_units_changed.emit(data)

    # ------------------------------------------------------------------
    # Public sync API
    # ------------------------------------------------------------------

    def set_assets(
        self,
        blocks: list[Block],
        fabrics: list[Fabric],
        *,
        fpp_patterns: list[FPPPattern] | None = None,
    ) -> None:
        self._blocks = list(blocks)
        self._fabrics = list(fabrics)

        self._syncing = True
        try:
            self.border_pieced_block_combo.clear()
            self.border_pieced_block_combo.addItem("Piano Keys (Strips)", None)
            self.border_pieced_center_block_combo.clear()
            self.border_pieced_center_block_combo.addItem("Same as Border", None)
            self.border_corner_block_combo.clear()
            self.border_corner_block_combo.addItem("Solid Fabric", None)
            for blk in self._blocks:
                self.border_pieced_block_combo.addItem(blk.name, blk)
                self.border_pieced_center_block_combo.addItem(blk.name, blk)
                self.border_corner_block_combo.addItem(blk.name, blk)
            for pat in fpp_patterns or ():
                fpp_blk = block_from_fpp_pattern(pat)
                ico = render_fpp_pattern_icon(pat, 16)
                label = f"{pat.name} [FPP]"
                self.border_pieced_block_combo.addItem(ico, label, fpp_blk)
                self.border_pieced_center_block_combo.addItem(ico, label, fpp_blk)
                self.border_corner_block_combo.addItem(ico, label, fpp_blk)

            capped = self._fabrics[:100]
            for combo in (
                self.border_edge_fabric_combo,
                self.border_secondary_fabric_combo,
                self.grid_sashing_fabric_combo,
                self.grid_sashing_corner_fabric_combo,
                self.freeform_fabric_combo,
            ):
                combo.clear()
                for fab in capped:
                    combo.addItem(render_fabric_icon(fab, 16), fab.name, fab)
        finally:
            self._syncing = False

    def set_layer(
        self,
        layer: Layer | None,
        *,
        document: QuiltDocument | None = None,
    ) -> None:
        self._syncing = True
        try:
            self._current_layer = layer
            self._current_layer_id = layer.id if layer is not None else None
            self._current_document = document

            if document is not None:
                self.quilt_group.setEnabled(True)
                if document.display_units != self._display_units:
                    self._display_units = document.display_units
                    u_idx = self.display_units_combo.findData(document.display_units)
                    if u_idx >= 0:
                        self.display_units_combo.setCurrentIndex(u_idx)
                    for spin in self._length_spins:
                        spin.set_display_units(document.display_units)
                self.quilt_width_spin.set_inches(document.width_in)
                self.quilt_height_spin.set_inches(document.height_in)
                self._sync_canvas_background_ui(document)
                self._refresh_quilt_summary()
            else:
                self.quilt_group.setEnabled(False)
                self.quilt_section.set_summary("")

            if layer is None:
                self.common_group.setEnabled(False)
                self.common_section.set_summary("")
                self.inspector_type_badge.setText("")
                self.name_edit.setEnabled(False)
                self.locked_check.setEnabled(False)
                self.locked_banner.setVisible(False)
                self.name_edit.clear()
                self.type_stack.setCurrentIndex(PAGE_EMPTY)
                return

            self.common_group.setEnabled(True)
            self.name_edit.setEnabled(True)
            self.locked_check.setEnabled(True)
            type_names = {
                "grid": "Grid",
                "border": "Border",
                "freeform": "Freeform",
                "reference": "Reference",
                "fpp": "FPP",
            }
            type_lbl = type_names.get(layer.type, layer.type.title())
            self.common_section.set_summary(type_lbl)
            self.inspector_type_badge.setText(type_lbl)
            self.name_edit.setText(layer.name)
            self.visible_check.setChecked(layer.visible)
            self.locked_check.setChecked(layer.locked)
            self.locked_banner.setVisible(layer.locked)
            pct = round(layer.opacity * 100)
            self.opacity_slider.setValue(pct)
            self.opacity_spin.setValue(pct)

            if isinstance(layer, GridLayer):
                spec = layer.grid_spec
                self.type_stack.setCurrentIndex(PAGE_GRID)
                self.grid_fit_canvas_check.setChecked(spec.fit_to_canvas)
                idx = self.grid_type_combo.findData(spec.grid_type)
                self.grid_type_combo.setCurrentIndex(idx if idx >= 0 else 0)
                self._populate_grid_orientation_combo(spec.grid_type, spec.orientation)
                self.grid_cols_spin.setValue(spec.cols)
                self.grid_rows_spin.setValue(spec.rows)
                self.grid_cell_w_spin.set_inches(spec.cell_width_in)
                self.grid_cell_h_spin.set_inches(spec.cell_height_in)
                if spec.grid_type in ("triangle", "diamond"):
                    expected_h = self._exact_60_height(spec.grid_type, spec.cell_width_in)
                    self.grid_exact_60_check.setChecked(
                        abs(spec.cell_height_in - expected_h) <= 0.08
                    )
                else:
                    self.grid_exact_60_check.setChecked(False)
                fallback_w = (
                    document.width_in if document is not None else spec.cols * spec.cell_width_in
                )
                fallback_h = (
                    document.height_in if document is not None else spec.rows * spec.cell_height_in
                )
                default_w = spec.clip_width_in if spec.clip_width_in is not None else fallback_w
                default_h = spec.clip_height_in if spec.clip_height_in is not None else fallback_h
                self.grid_fill_w_spin.set_inches(default_w)
                self.grid_fill_h_spin.set_inches(default_h)
                self.grid_origin_x_spin.set_inches(spec.origin_x_in)
                self.grid_origin_y_spin.set_inches(spec.origin_y_in)
                self.grid_snap_together_check.setChecked(spec.snap_blocks_together)
                self.grid_snap_inc_spin.set_inches(spec.snap_increment_in)
                self._current_grid_line_color = spec.grid_line_color
                resolved_grid_hex = (
                    resolve_grid_line_color(document.layers, layer)
                    if document is not None
                    else (spec.grid_line_color or DEFAULT_SINGLE_GRID_LINE_COLOR)
                )
                self._refresh_grid_line_color_ui(resolved_grid_hex)
                self.grid_sashing_width_spin.set_inches(spec.sashing_width_in)
                self.grid_sashing_outer_check.setChecked(spec.sashing_outer_edges)
                self.grid_sashing_cornerstones_check.setChecked(spec.sashing_cornerstones)
                self._select_sashing_fabrics_in_combos(spec, document)
                self._populate_strip_controls(spec, document)
                self._sync_grid_enabled_fields(
                    spec.grid_type,
                    spec.fit_to_canvas,
                    sashing_width_in=spec.sashing_width_in,
                    sashing_cornerstones=spec.sashing_cornerstones,
                    strip_style=spec.strip_style,
                )
            elif isinstance(layer, BorderLayer):
                bspec = layer.border_spec
                self.type_stack.setCurrentIndex(PAGE_BORDER)
                self.border_target_combo.clear()
                self.border_target_combo.addItem("Quilt Canvas (Whole Quilt)", None)
                if document is not None:
                    for doc_layer in document.layers:
                        if isinstance(doc_layer, GridLayer):
                            self.border_target_combo.addItem(
                                f"Grid: {doc_layer.name}", doc_layer.id
                            )
                t_idx = self.border_target_combo.findData(bspec.target_layer_id)
                self.border_target_combo.setCurrentIndex(t_idx if t_idx >= 0 else 0)
                self.border_fit_canvas_check.setChecked(bspec.fit_to_canvas)
                w = bspec.widths_in
                all_equal = (
                    abs(w.top - w.right) < 1e-6
                    and abs(w.top - w.bottom) < 1e-6
                    and abs(w.top - w.left) < 1e-6
                )
                self.border_link_widths_check.setChecked(all_equal)
                self.border_top_spin.set_inches(w.top)
                self.border_right_spin.set_inches(w.right)
                self.border_bottom_spin.set_inches(w.bottom)
                self.border_left_spin.set_inches(w.left)

                c_idx = self.border_corner_combo.findData(bspec.corner_style)
                self.border_corner_combo.setCurrentIndex(c_idx if c_idx >= 0 else 0)
                so_idx = self.border_strip_orient_combo.findData(bspec.strip_orientation)
                self.border_strip_orient_combo.setCurrentIndex(so_idx if so_idx >= 0 else 0)
                es_idx = self.border_edge_shape_combo.findData(bspec.edge_shape)
                self.border_edge_shape_combo.setCurrentIndex(es_idx if es_idx >= 0 else 0)
                self.border_edge_repeat_spin.set_inches(bspec.edge_repeat_in)
                self.border_edge_depth_spin.set_inches(bspec.edge_depth_in)
                f_idx = self.border_fill_combo.findData(bspec.fill_mode)
                self.border_fill_combo.setCurrentIndex(f_idx if f_idx >= 0 else 0)
                scm_idx = self.border_strip_cut_mode_combo.findData(bspec.strip_cut_mode)
                self.border_strip_cut_mode_combo.setCurrentIndex(scm_idx if scm_idx >= 0 else 0)
                ps_idx = self.border_pieced_style_combo.findData(bspec.pieced_style)
                self.border_pieced_style_combo.setCurrentIndex(ps_idx if ps_idx >= 0 else 0)
                self.border_pieced_unit_spin.set_inches(bspec.pieced_unit_length_in)
                self.border_pieced_rows_spin.setValue(bspec.pieced_rows)
                rrot_idx = self.border_pieced_row_rot_combo.findData(
                    bspec.pieced_row_alt_rotation_deg
                )
                self.border_pieced_row_rot_combo.setCurrentIndex(rrot_idx if rrot_idx >= 0 else 0)
                self.border_pieced_row_mirror_check.setChecked(bspec.pieced_row_mirror)
                self.border_pieced_row_stagger_check.setChecked(bspec.pieced_row_half_offset)
                self.border_pieced_offset_spin.set_inches(bspec.pieced_start_offset_in)
                self.border_pieced_center_half_check.setChecked(bspec.pieced_center_half_offset)
                self.border_pieced_lock_check.setChecked(bspec.pieced_lock_unit_size)

                br_idx = self.border_pieced_base_rot_combo.findData(bspec.pieced_base_rotation_deg)
                self.border_pieced_base_rot_combo.setCurrentIndex(br_idx if br_idx >= 0 else 0)
                ar_idx = self.border_pieced_alt_rot_combo.findData(
                    bspec.pieced_alternate_rotation_deg
                )
                self.border_pieced_alt_rot_combo.setCurrentIndex(ar_idx if ar_idx >= 0 else 0)
                sym_idx = self.border_pieced_edge_sym_combo.findData(bspec.pieced_edge_symmetry)
                self.border_pieced_edge_sym_combo.setCurrentIndex(sym_idx if sym_idx >= 0 else 0)
                qs_idx = self.border_pieced_quilt_sym_combo.findData(bspec.pieced_quilt_symmetry)
                self.border_pieced_quilt_sym_combo.setCurrentIndex(qs_idx if qs_idx >= 0 else 0)
                cm_idx = self.border_pieced_corner_mode_combo.findData(bspec.pieced_corner_mode)
                self.border_pieced_corner_mode_combo.setCurrentIndex(cm_idx if cm_idx >= 0 else 0)

                self._select_block_in_combo(
                    self.border_pieced_block_combo, bspec.pieced_block_key, document
                )
                self._select_block_in_combo(
                    self.border_pieced_center_block_combo,
                    bspec.pieced_center_block_key,
                    document,
                )
                self._select_block_in_combo(
                    self.border_corner_block_combo, bspec.cornerstone_block_key, document
                )
                self._select_border_fabrics_in_combos(bspec, document)

                ib = bspec.inner_bounds_in
                self.border_inner_x_spin.set_inches(ib.x)
                self.border_inner_y_spin.set_inches(ib.y)
                self.border_inner_w_spin.set_inches(ib.width)
                self.border_inner_h_spin.set_inches(ib.height)
                self._refresh_border_fit_status(bspec)
                self._sync_border_enabled_fields()
            elif isinstance(layer, FreeformLayer):
                self.type_stack.setCurrentIndex(PAGE_FREEFORM)
                self._populate_freeform_items(layer)
            elif isinstance(layer, ReferenceLayer):
                self.type_stack.setCurrentIndex(PAGE_REFERENCE)
                self.ref_image_edit.setText(layer.image_path)
                self.ref_x_spin.set_inches(layer.x_in)
                self.ref_y_spin.set_inches(layer.y_in)
                self.ref_w_spin.set_inches(layer.width_in)
                self.ref_h_spin.set_inches(layer.height_in)
                self.ref_rot_spin.setValue(layer.rotation_deg)
                self._sync_reference_enabled_fields()
            elif isinstance(layer, FPPLayer):
                self.type_stack.setCurrentIndex(PAGE_FPP)
                self.fpp_show_numbers_check.setChecked(layer.show_numbers)
                self._populate_fpp_sections(layer)
            else:
                self.type_stack.setCurrentIndex(PAGE_EMPTY)
            self._sync_locked_layer_state(layer.locked)
        finally:
            self._syncing = False

    @staticmethod
    def _select_or_insert_combo_fabric(combo: QComboBox, fabric: Fabric) -> None:
        for idx in range(combo.count()):
            existing = combo.itemData(idx)
            if isinstance(existing, Fabric):
                if (
                    fabric.source_library_id is not None
                    and existing.source_library_id == fabric.source_library_id
                ) or (
                    existing.name == fabric.name
                    and existing.color_hex.upper() == fabric.color_hex.upper()
                    and existing.fabric_type == fabric.fabric_type
                ):
                    combo.setCurrentIndex(idx)
                    return
        combo.insertItem(0, render_fabric_icon(fabric, 16), fabric.name, fabric)
        combo.setCurrentIndex(0)

    def _sync_locked_layer_state(self, locked: bool) -> None:
        """Disable editable piecing/layout forms when locked (Reference layers stay adjustable)."""
        self.locked_banner.setVisible(locked)
        editable = not locked
        for body in (
            self.grid_section.body,
            self.grid_strip_section.body,
            self.grid_sashing_section.body,
            self.border_section.body,
            self.border_pieced_section.body,
            self.border_pieced_sym_section.body,
            self.border_edge_shape_section.body,
            self.border_bounds_section.body,
            self.freeform_section.body,
            self.fpp_section.body,
            self.fpp_order_section.body,
        ):
            body.setEnabled(editable)

    # ------------------------------------------------------------------
    # Internal change emitters
    # ------------------------------------------------------------------

    def _refresh_quilt_summary(self) -> None:
        w_txt = self.quilt_width_spin.text().strip()
        h_txt = self.quilt_height_spin.text().strip()
        self.quilt_section.set_summary(f"{w_txt} × {h_txt}")
        doc = self._current_document
        if doc is not None:
            n_layers = len(doc.layers)
            self.quilt_summary_label.setText(
                f'{n_layers} layer(s) • Seam allowance {doc.seam_allowance_in:g}"'
            )
        else:
            self.quilt_summary_label.clear()

    def _sync_canvas_bg_visibility(self, mode: str) -> None:
        is_color = mode == "color"
        self._canvas_bg_color_label.setVisible(is_color)
        self._canvas_bg_color_row_widget.setVisible(is_color)
        self._canvas_bg_fabric_label.setVisible(not is_color)
        self._canvas_bg_fabric_row_widget.setVisible(not is_color)

    def _sync_canvas_background_ui(self, document: QuiltDocument) -> None:
        bg = document.canvas_background
        m_idx = self.canvas_bg_mode_combo.findData(bg.mode)
        self.canvas_bg_mode_combo.setCurrentIndex(m_idx if m_idx >= 0 else 0)
        hex_c = bg.color_hex.upper()
        self.canvas_bg_color_btn.setText(hex_c)
        col = QColor(hex_c)
        lum = 0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()
        fg = "#111827" if (col.isValid() and lum > 140) else "#FFFFFF"
        self.canvas_bg_color_btn.setStyleSheet(
            f"background-color: {hex_c}; color: {fg}; border: 1px solid #94A3B8; "
            "border-radius: 3px; padding: 2px 6px; font-family: monospace;"
        )
        fab = document.fabrics.get(bg.fabric_id) if bg.fabric_id is not None else None
        if fab is not None:
            self.canvas_bg_fabric_btn.setIcon(render_fabric_icon(fab, 16))
            suffix = " (sketch)" if is_sketch_fabric(fab) else ""
            self.canvas_bg_fabric_btn.setText(f"{fab.name}{suffix} ▾")
        else:
            self.canvas_bg_fabric_btn.setText("Choose Fabric…")
        self.canvas_bg_yardage_check.setChecked(bg.include_in_yardage)
        self._sync_canvas_bg_visibility(bg.mode)

    def _on_canvas_bg_mode_changed(self) -> None:
        mode = str(self.canvas_bg_mode_combo.currentData() or "color")
        self._sync_canvas_bg_visibility(mode)
        if self._syncing or self._current_document is None:
            return
        cur = self._current_document.canvas_background
        self.canvas_background_changed.emit(
            CanvasBackgroundSpec(
                mode="fabric" if mode == "fabric" else "color",
                color_hex=cur.color_hex,
                fabric_id=cur.fabric_id,
                include_in_yardage=self.canvas_bg_yardage_check.isChecked(),
            )
        )

    def _on_pick_canvas_bg_color(self) -> None:
        if self._current_document is None:
            return
        cur = self._current_document.canvas_background
        chosen = QColorDialog.getColor(
            QColor(cur.color_hex),
            self,
            "Choose Quilt Canvas Color",
        )
        if not chosen.isValid():
            return
        self.canvas_background_changed.emit(
            CanvasBackgroundSpec(
                mode="color",
                color_hex=chosen.name().upper(),
                fabric_id=cur.fabric_id,
                include_in_yardage=cur.include_in_yardage,
            )
        )

    def _on_reset_canvas_bg_color(self) -> None:
        if self._current_document is None:
            return
        cur = self._current_document.canvas_background
        self.canvas_background_changed.emit(
            CanvasBackgroundSpec(
                mode="color",
                color_hex=DEFAULT_CANVAS_COLOR_HEX,
                fabric_id=cur.fabric_id,
                include_in_yardage=cur.include_in_yardage,
            )
        )

    def _on_canvas_bg_yardage_toggled(self, checked: bool) -> None:
        if self._syncing or self._current_document is None:
            return
        cur = self._current_document.canvas_background
        self.canvas_background_changed.emit(
            CanvasBackgroundSpec(
                mode=cur.mode,
                color_hex=cur.color_hex,
                fabric_id=cur.fabric_id,
                include_in_yardage=checked,
            )
        )

    def _on_quilt_size_changed(self) -> None:
        self._refresh_quilt_summary()
        if self._syncing:
            return
        self.quilt_size_changed.emit(
            self.quilt_width_spin.inches(),
            self.quilt_height_spin.inches(),
        )

    def _on_name_edited(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        text = self.name_edit.text().strip()
        if text:
            self.layer_renamed.emit(self._current_layer_id, text)

    def _on_visible_toggled(self, checked: bool) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self.layer_visibility_changed.emit(self._current_layer_id, checked)

    def _on_locked_toggled(self, checked: bool) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self._sync_locked_layer_state(checked)
        self.layer_lock_changed.emit(self._current_layer_id, checked)

    def _on_opacity_slider_changed(self, value: int) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self._syncing = True
        self.opacity_spin.setValue(value)
        self._syncing = False
        self.layer_opacity_changed.emit(self._current_layer_id, value / 100.0)

    def _on_opacity_spin_changed(self, value: int) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self._syncing = True
        self.opacity_slider.setValue(value)
        self._syncing = False
        self.layer_opacity_changed.emit(self._current_layer_id, value / 100.0)

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh vector icon colors and section dividers for Light or Dark Studio theme."""
        self._dark_mode = theme == "dark"
        self._style_locked_banner()
        for section in (
            self.quilt_section,
            self.common_section,
            self.grid_section,
            self.grid_strip_section,
            self.grid_sashing_section,
            self.border_section,
            self.border_pieced_section,
            self.border_pieced_sym_section,
            self.border_edge_shape_section,
            self.border_bounds_section,
            self.freeform_section,
            self.reference_section,
            self.fpp_section,
            self.fpp_order_section,
            self.block_props_section,
            self.fpp_pattern_props_section,
        ):
            section.set_dark_mode(self._dark_mode)
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.ref_browse_btn.setIcon(render_ui_icon("folder", size=16, dark_mode=dm))
        self.fpp_move_up_btn.setIcon(render_ui_icon("arrow_up", size=14, dark_mode=dm))
        self.fpp_move_down_btn.setIcon(render_ui_icon("arrow_down", size=14, dark_mode=dm))

    def _style_locked_banner(self) -> None:
        pal = get_studio_palette("dark" if self._dark_mode else "light")
        bg = "#3B2F1B" if self._dark_mode else "#FEF3C7"
        border = "#92400E" if self._dark_mode else "#F59E0B"
        fg = "#FDE68A" if self._dark_mode else "#92400E"
        self.locked_banner.setStyleSheet(
            f"QFrame {{ background-color: {bg}; border: 1px solid {border}; border-radius: 4px; }}"
        )
        self.locked_banner_label.setStyleSheet(f"color: {fg}; border: none; font-size: 11px;")
        self.unlock_banner_btn.setStyleSheet(
            f"QPushButton {{ padding: 2px 8px; border: 1px solid {border}; border-radius: 3px; "
            f"background-color: {pal.surface_bg}; color: {pal.text_primary}; font-weight: 600; }}"
        )
