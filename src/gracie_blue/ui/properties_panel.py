from __future__ import annotations

import math

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    BORDER_EDGE_SHAPE_LABELS,
    BORDER_EDGE_SHAPES,
    DEFAULT_SINGLE_GRID_LINE_COLOR,
    Block,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    DisplayUnits,
    Fabric,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    GridSpec,
    Layer,
    QuiltDocument,
    RectBounds,
    ReferenceLayer,
    resolve_grid_line_color,
)
from gracie_blue.operations.units import display_to_inches, inches_to_display, unit_suffix
from gracie_blue.ui.dialogs import GRID_TYPE_LABELS, IMAGE_FILE_FILTER
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog
from gracie_blue.ui.icons import render_fabric_icon, render_ui_icon
from gracie_blue.ui.theme import ThemeName

PAGE_EMPTY = 0
PAGE_GRID = 1
PAGE_BORDER = 2
PAGE_FREEFORM = 3
PAGE_REFERENCE = 4
PAGE_FPP = 5


def sync_form_row_enabled(
    form: QFormLayout,
    field: QWidget,
    enabled: bool,
    *,
    disabled_reason: str = "",
) -> None:
    """Enable/disable a form field together with its QFormLayout label and helpful tooltip."""
    field.setEnabled(enabled)
    label = form.labelForField(field)
    if label is not None:
        label.setEnabled(enabled)
    if disabled_reason:
        if field.property("_origToolTip") is None:
            field.setProperty("_origToolTip", field.toolTip())
        orig = str(field.property("_origToolTip") or "")
        tip = orig if enabled else disabled_reason
        field.setToolTip(tip)
        if label is not None:
            label.setToolTip("" if enabled else disabled_reason)


class CollapsibleSection(QWidget):
    """Collapsible inspector section with clickable ▾/▸ disclosure header."""

    def __init__(
        self,
        title: str,
        *,
        expanded: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._expanded = expanded

        self.toggle_button = QPushButton()
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(expanded)
        self.toggle_button.setFlat(True)
        self.set_dark_mode(False)
        self.toggle_button.toggled.connect(self.set_expanded)

        self.body = QWidget()
        self.body.setVisible(expanded)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)
        outer.addWidget(self.toggle_button)
        outer.addWidget(self.body)
        self._refresh_header()

    def set_dark_mode(self, dark_mode: bool) -> None:
        border_col = "#3A4556" if dark_mode else "#D1D5DB"
        text_col = "#F3F4F6" if dark_mode else "#111827"
        hover_bg = "#2E3440" if dark_mode else "#F3F4F6"
        self.toggle_button.setStyleSheet(
            "QPushButton, QPushButton:checked, QPushButton:pressed { "
            "text-align: left; font-weight: 600; padding: 5px 6px; "
            f"background-color: transparent; color: {text_col}; "
            f"border: none; border-bottom: 1px solid {border_col}; border-radius: 0px; }} "
            f"QPushButton:hover {{ background-color: {hover_bg}; color: {text_col}; }}"
        )

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.body.setVisible(self._expanded)
        self.toggle_button.blockSignals(True)
        self.toggle_button.setChecked(self._expanded)
        self.toggle_button.blockSignals(False)
        self._refresh_header()

    def _refresh_header(self) -> None:
        arrow = "▾" if self._expanded else "▸"
        safe_title = self._title.replace("&", "&&")
        self.toggle_button.setText(f"{arrow}  {safe_title}")


class _LengthSpinBox(QDoubleSpinBox):
    """Spinbox storing internal limits in inches while displaying in in / mm / cm."""

    def __init__(self, min_in: float, max_in: float, default_in: float) -> None:
        super().__init__()
        self._min_in = min_in
        self._max_in = max_in
        self._units: DisplayUnits = "in"
        self._apply_unit_config("in", default_in)

    def inches(self) -> float:
        return display_to_inches(self.value(), self._units)

    def set_inches(self, value_in: float) -> None:
        self.setValue(inches_to_display(value_in, self._units))

    def set_display_units(self, units: DisplayUnits) -> None:
        if self._units == units:
            return
        cur_in = self.inches()
        self._apply_unit_config(units, cur_in)

    def _apply_unit_config(self, units: DisplayUnits, value_in: float) -> None:
        self._units = units
        self.setRange(
            inches_to_display(self._min_in, units),
            inches_to_display(self._max_in, units),
        )
        self.setDecimals(1 if units == "mm" else 2)
        self.setSingleStep(5.0 if units == "mm" else (1.0 if units == "cm" else 0.5))
        self.setSuffix(" in" if units == "in" else unit_suffix(units))
        self.setValue(inches_to_display(value_in, units))


class PropertiesPanelWidget(QWidget):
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
    fit_quilt_bounds_requested = Signal()
    fit_grid_units_requested = Signal(str)  # layer_id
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

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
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
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(8)

        # Quilt Canvas Size Section (collapsible, always available)
        self.quilt_section = CollapsibleSection("Quilt Canvas", expanded=True)
        self.quilt_group = self.quilt_section.body
        quilt_form = QFormLayout(self.quilt_group)
        quilt_form.setContentsMargins(6, 6, 6, 6)
        self.display_units_combo = QComboBox()
        self.display_units_combo.addItem("Inches (in)", "in")
        self.display_units_combo.addItem("Millimeters (mm)", "mm")
        self.display_units_combo.addItem("Centimeters (cm)", "cm")
        self.display_units_combo.currentIndexChanged.connect(self._on_display_units_changed)
        self.quilt_width_spin = self._make_inch_spin(4.0, 300.0, 48.0)
        self.quilt_height_spin = self._make_inch_spin(4.0, 300.0, 48.0)
        self.quilt_width_spin.valueChanged.connect(self._on_quilt_size_changed)
        self.quilt_height_spin.valueChanged.connect(self._on_quilt_size_changed)
        quilt_form.addRow("Display Units:", self.display_units_combo)
        quilt_form.addRow("Max Width:", self.quilt_width_spin)
        quilt_form.addRow("Max Height:", self.quilt_height_spin)
        root.addWidget(self.quilt_section)

        # Common Layer Section (collapsible)
        self.common_section = CollapsibleSection("Layer", expanded=True)
        self.common_group = self.common_section.body
        common_form = QFormLayout(self.common_group)
        common_form.setContentsMargins(6, 6, 6, 6)

        self.name_edit = QLineEdit()
        self.name_edit.editingFinished.connect(self._on_name_edited)

        flags_row = QHBoxLayout()
        self.visible_check = QCheckBox("Visible")
        self.locked_check = QCheckBox("Locked")
        self.visible_check.toggled.connect(self._on_visible_toggled)
        self.locked_check.toggled.connect(self._on_locked_toggled)
        flags_row.addWidget(self.visible_check)
        flags_row.addWidget(self.locked_check)
        flags_row.addStretch(1)

        opacity_row = QHBoxLayout()
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_spin = QSpinBox()
        self.opacity_spin.setRange(0, 100)
        self.opacity_spin.setSuffix("%")
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider_changed)
        self.opacity_spin.valueChanged.connect(self._on_opacity_spin_changed)
        opacity_row.addWidget(self.opacity_slider, 1)
        opacity_row.addWidget(self.opacity_spin)

        common_form.addRow("Name:", self.name_edit)
        common_form.addRow("State:", flags_row)
        common_form.addRow("Opacity:", opacity_row)
        root.addWidget(self.common_section)

        # Type-specific stack
        self.type_stack = QStackedWidget()
        self._build_empty_page()
        self._build_grid_page()
        self._build_border_page()
        self._build_freeform_page()
        self._build_reference_page()
        self._build_fpp_page()
        root.addWidget(self.type_stack)
        root.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.set_layer(None)

    # ------------------------------------------------------------------
    # Inspector pages
    # ------------------------------------------------------------------

    def _build_empty_page(self) -> None:
        empty = QLabel("Select a layer to edit its properties.")
        empty.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        empty.setStyleSheet("color: #6B7280; padding: 6px;")
        self.type_stack.addWidget(empty)

    def _build_grid_page(self) -> None:
        self.grid_section = CollapsibleSection("Grid Properties", expanded=True)
        form = QFormLayout(self.grid_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._grid_form = form

        self.grid_fit_canvas_check = QCheckBox("Fit to Quilt Canvas (Constrained)")
        self.grid_fit_canvas_check.setChecked(True)
        self.grid_fit_canvas_check.setToolTip(
            "Keep this grid anchored and sized to the quilt body automatically. "
            "Uncheck to unlock custom origin and independent dimensions."
        )

        self.grid_type_combo = QComboBox()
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
        self.grid_line_color_btn.setToolTip(
            "Choose a custom color for this grid layer's guide lines "
            "(defaults to distinct automatic colors when 2+ grid layers exist)"
        )
        self.grid_line_color_btn.clicked.connect(self._on_pick_grid_line_color)
        self.grid_line_color_auto_btn = QPushButton("Auto")
        self.grid_line_color_auto_btn.setFixedWidth(48)
        self.grid_line_color_auto_btn.setToolTip(
            "Reset to automatic per-layer grid line color"
        )
        self.grid_line_color_auto_btn.clicked.connect(self._on_reset_grid_line_color)
        grid_color_layout.addWidget(self.grid_line_color_btn, 1)
        grid_color_layout.addWidget(self.grid_line_color_auto_btn)

        self.fit_grid_units_btn = QPushButton("Fit Whole Units Inside Borders")
        self.fit_grid_units_btn.setToolTip(
            "Adjust columns/rows (Square) or piece size (Hex/Triangle/Diamond/On-Point) so whole "
            "units fit evenly inside the quilt body with minimal cropped edge pieces"
        )
        self.fit_grid_units_btn.clicked.connect(self._on_fit_grid_units_clicked)

        self.fit_quilt_btn = QPushButton("Fit Quilt Size to Layers")
        self.fit_quilt_btn.clicked.connect(self.fit_quilt_bounds_requested.emit)

        form.addRow("", self.grid_fit_canvas_check)
        form.addRow("Geometry:", self.grid_type_combo)
        form.addRow("Orientation:", self.grid_orientation_combo)
        form.addRow("Grid Lines:", self.grid_line_color_row)
        form.addRow("Columns:", self.grid_cols_spin)
        form.addRow("Rows:", self.grid_rows_spin)
        form.addRow("Cell Width:", self.grid_cell_w_spin)
        form.addRow("Cell Height:", self.grid_cell_h_spin)
        form.addRow("", self.grid_exact_60_check)
        form.addRow("Fill Width:", self.grid_fill_w_spin)
        form.addRow("Fill Height:", self.grid_fill_h_spin)
        form.addRow("Origin X:", self.grid_origin_x_spin)
        form.addRow("Origin Y:", self.grid_origin_y_spin)
        form.addRow("", self.grid_snap_together_check)
        form.addRow("Snap Increment:", self.grid_snap_inc_spin)
        form.addRow("", self.fit_grid_units_btn)
        form.addRow("", self.fit_quilt_btn)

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

        grid_page = QWidget()
        grid_page_layout = QVBoxLayout(grid_page)
        grid_page_layout.setContentsMargins(0, 0, 0, 0)
        grid_page_layout.setSpacing(8)
        grid_page_layout.addWidget(self.grid_section)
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

        self.type_stack.addWidget(grid_page)

    def _build_border_page(self) -> None:
        self.border_section = CollapsibleSection("Border Properties", expanded=True)
        form = QFormLayout(self.border_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._border_form = form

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

        self.border_fill_combo = QComboBox()
        self.border_fill_combo.addItem("Solid Strips", "solid")
        self.border_fill_combo.addItem("Pieced Border", "pieced")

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

        self.border_pieced_block_combo = QComboBox()
        self.border_pieced_unit_spin = self._make_inch_spin(0.5, 24.0, 4.0)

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

        form.addRow("", self.border_fit_canvas_check)
        form.addRow("", self.border_link_widths_check)
        form.addRow("Top Width:", self.border_top_spin)
        form.addRow("Right Width:", self.border_right_spin)
        form.addRow("Bottom Width:", self.border_bottom_spin)
        form.addRow("Left Width:", self.border_left_spin)
        form.addRow("Corners:", self.border_corner_combo)
        form.addRow("Outer Edge:", self.border_edge_shape_combo)
        form.addRow("Edge Repeat:", self.border_edge_repeat_spin)
        form.addRow("Edge Depth / Radius:", self.border_edge_depth_spin)
        form.addRow("Fill Mode:", self.border_fill_combo)
        form.addRow("Pieced Unit:", self.border_pieced_block_combo)
        form.addRow("Unit Length:", self.border_pieced_unit_spin)
        form.addRow("Edge Fabric / Color:", self._border_edge_row)
        form.addRow("Corner / Alt:", self._border_secondary_row)
        form.addRow("Inner X:", self.border_inner_x_spin)
        form.addRow("Inner Y:", self.border_inner_y_spin)
        form.addRow("Inner Width:", self.border_inner_w_spin)
        form.addRow("Inner Height:", self.border_inner_h_spin)
        form.addRow("", self.wrap_border_btn)

        for spin in (
            self.border_top_spin,
            self.border_right_spin,
            self.border_bottom_spin,
            self.border_left_spin,
        ):
            spin.valueChanged.connect(self._on_border_width_changed)

        self.border_fit_canvas_check.toggled.connect(self._on_border_spec_widget_changed)
        self.border_corner_combo.currentIndexChanged.connect(self._on_border_spec_widget_changed)
        self.border_edge_shape_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_edge_repeat_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_edge_depth_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_fill_combo.currentIndexChanged.connect(self._on_border_spec_widget_changed)
        self.border_pieced_unit_spin.valueChanged.connect(self._on_border_spec_widget_changed)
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
        self.border_edge_fabric_combo.currentIndexChanged.connect(
            lambda _i: self._on_border_fabric_combo_changed("edge")
        )
        self.border_secondary_fabric_combo.currentIndexChanged.connect(
            lambda _i: self._on_border_fabric_combo_changed("secondary")
        )

        border_page = QWidget()
        border_layout = QVBoxLayout(border_page)
        border_layout.setContentsMargins(0, 0, 0, 0)
        border_layout.addWidget(self.border_section)
        border_layout.addStretch(1)
        self.type_stack.addWidget(border_page)

    def _build_freeform_page(self) -> None:
        self.freeform_section = CollapsibleSection("Freeform Items", expanded=True)
        form = QFormLayout(self.freeform_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._freeform_form = form

        self.freeform_item_combo = QComboBox()
        self.freeform_name_edit = QLineEdit()
        self.freeform_name_edit.setPlaceholderText("Shape name")
        self.freeform_name_edit.editingFinished.connect(self._on_freeform_name_edited)

        self.freeform_fabric_combo = QComboBox()
        self.freeform_fabric_combo.currentIndexChanged.connect(
            self._on_freeform_fabric_combo_changed
        )
        self.freeform_color_btn = QPushButton("Color…")
        self.freeform_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for this appliqué shape"
        )
        self.freeform_color_btn.clicked.connect(self._pick_freeform_color)
        self._freeform_fabric_row = QWidget()
        ff_fab_lay = QHBoxLayout(self._freeform_fabric_row)
        ff_fab_lay.setContentsMargins(0, 0, 0, 0)
        ff_fab_lay.setSpacing(4)
        ff_fab_lay.addWidget(self.freeform_fabric_combo, 1)
        ff_fab_lay.addWidget(self.freeform_color_btn)

        self.freeform_x_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.freeform_y_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.freeform_scale_spin = QDoubleSpinBox()
        self.freeform_scale_spin.setRange(0.1, 10.0)
        self.freeform_scale_spin.setDecimals(2)
        self.freeform_scale_spin.setSingleStep(0.1)
        self.freeform_scale_spin.setSuffix("×")
        self.freeform_scale_spin.setValue(1.0)
        self.freeform_rot_spin = QDoubleSpinBox()
        self.freeform_rot_spin.setRange(0.0, 359.0)
        self.freeform_rot_spin.setDecimals(1)
        self.freeform_rot_spin.setSingleStep(15.0)
        self.freeform_rot_spin.setSuffix("°")

        # Stack Order (Z-Order) controls
        self.freeform_back_btn = QPushButton("Back")
        self.freeform_back_btn.setToolTip("Send shape to the bottom of this appliqué layer")
        self.freeform_back_btn.clicked.connect(lambda: self._on_reorder_freeform_item("back"))
        self.freeform_backward_btn = QPushButton("Down")
        self.freeform_backward_btn.setToolTip("Send shape one step backward in stacking order")
        self.freeform_backward_btn.clicked.connect(
            lambda: self._on_reorder_freeform_item("backward")
        )
        self.freeform_forward_btn = QPushButton("Up")
        self.freeform_forward_btn.setToolTip("Bring shape one step forward in stacking order")
        self.freeform_forward_btn.clicked.connect(
            lambda: self._on_reorder_freeform_item("forward")
        )
        self.freeform_front_btn = QPushButton("Front")
        self.freeform_front_btn.setToolTip("Bring shape to the top of this appliqué layer")
        self.freeform_front_btn.clicked.connect(lambda: self._on_reorder_freeform_item("front"))
        self._freeform_order_row = QWidget()
        ord_lay = QHBoxLayout(self._freeform_order_row)
        ord_lay.setContentsMargins(0, 0, 0, 0)
        ord_lay.setSpacing(3)
        for btn in (
            self.freeform_back_btn,
            self.freeform_backward_btn,
            self.freeform_forward_btn,
            self.freeform_front_btn,
        ):
            ord_lay.addWidget(btn)

        # Quick transform actions (Duplicate, Flip H, Flip V, Smooth)
        self.freeform_duplicate_btn = QPushButton("Duplicate")
        self.freeform_duplicate_btn.setToolTip("Duplicate selected shape (Ctrl+D)")
        self.freeform_duplicate_btn.clicked.connect(self._on_duplicate_freeform_item)
        self.freeform_flip_h_btn = QPushButton("Flip H")
        self.freeform_flip_h_btn.setToolTip("Mirror shape horizontally")
        self.freeform_flip_h_btn.clicked.connect(lambda: self._on_flip_freeform_item("h"))
        self.freeform_flip_v_btn = QPushButton("Flip V")
        self.freeform_flip_v_btn.setToolTip("Mirror shape vertically")
        self.freeform_flip_v_btn.clicked.connect(lambda: self._on_flip_freeform_item("v"))
        self._freeform_edit_row = QWidget()
        ed_lay = QHBoxLayout(self._freeform_edit_row)
        ed_lay.setContentsMargins(0, 0, 0, 0)
        ed_lay.setSpacing(4)
        ed_lay.addWidget(self.freeform_duplicate_btn)
        ed_lay.addWidget(self.freeform_flip_h_btn)
        ed_lay.addWidget(self.freeform_flip_v_btn)

        self.freeform_smooth_btn = QPushButton("Smooth Curve")
        self.freeform_smooth_btn.setToolTip(
            "Convert sharp corners of this appliqué polygon into smooth organic curves"
        )
        self.freeform_smooth_btn.clicked.connect(self._on_smooth_freeform_polygon)

        self.freeform_delete_item_btn = QPushButton("Delete Selected Item")
        self.freeform_delete_item_btn.clicked.connect(self._on_delete_freeform_item)

        form.addRow("Item:", self.freeform_item_combo)
        form.addRow("Shape Name:", self.freeform_name_edit)
        form.addRow("Fabric / Color:", self._freeform_fabric_row)
        form.addRow("Position X:", self.freeform_x_spin)
        form.addRow("Position Y:", self.freeform_y_spin)
        form.addRow("Scale:", self.freeform_scale_spin)
        form.addRow("Rotation:", self.freeform_rot_spin)
        form.addRow("Stack Order:", self._freeform_order_row)
        form.addRow("Actions:", self._freeform_edit_row)
        form.addRow("", self.freeform_smooth_btn)
        form.addRow("", self.freeform_delete_item_btn)

        self.freeform_item_combo.currentIndexChanged.connect(self._on_freeform_item_selected)
        for spin in (
            self.freeform_x_spin,
            self.freeform_y_spin,
            self.freeform_scale_spin,
            self.freeform_rot_spin,
        ):
            spin.valueChanged.connect(self._on_freeform_transform_changed)

        freeform_page = QWidget()
        freeform_layout = QVBoxLayout(freeform_page)
        freeform_layout.setContentsMargins(0, 0, 0, 0)
        freeform_layout.addWidget(self.freeform_section)
        freeform_layout.addStretch(1)
        self.type_stack.addWidget(freeform_page)

    def _build_reference_page(self) -> None:
        self.reference_section = CollapsibleSection("Reference Image", expanded=True)
        form = QFormLayout(self.reference_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._ref_form = form

        img_row = QHBoxLayout()
        self.ref_image_edit = QLineEdit()
        self.ref_image_edit.editingFinished.connect(self._on_reference_changed)
        self.ref_browse_btn = QPushButton("")
        self.ref_browse_btn.setProperty("iconOnly", True)
        self.ref_browse_btn.setIconSize(QSize(16, 16))
        self.ref_browse_btn.setFixedSize(28, 26)
        self.ref_browse_btn.setToolTip("Browse for a reference tracing image file")
        self.ref_browse_btn.clicked.connect(self._on_browse_reference_image)
        img_row.addWidget(self.ref_image_edit, 1)
        img_row.addWidget(self.ref_browse_btn)

        self.ref_x_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.ref_y_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.ref_w_spin = self._make_inch_spin(1.0, 300.0, 48.0)
        self.ref_h_spin = self._make_inch_spin(1.0, 300.0, 48.0)
        self.ref_rot_spin = QDoubleSpinBox()
        self.ref_rot_spin.setRange(0.0, 359.0)
        self.ref_rot_spin.setDecimals(1)
        self.ref_rot_spin.setSingleStep(15.0)
        self.ref_rot_spin.setSuffix("°")

        self.ref_fit_btn = QPushButton("Fit Image to Quilt Canvas")
        self.ref_fit_btn.clicked.connect(self._on_fit_reference_clicked)

        form.addRow("Image:", img_row)
        form.addRow("Position X:", self.ref_x_spin)
        form.addRow("Position Y:", self.ref_y_spin)
        form.addRow("Width:", self.ref_w_spin)
        form.addRow("Height:", self.ref_h_spin)
        form.addRow("Rotation:", self.ref_rot_spin)
        form.addRow("", self.ref_fit_btn)

        for spin in (
            self.ref_x_spin,
            self.ref_y_spin,
            self.ref_w_spin,
            self.ref_h_spin,
            self.ref_rot_spin,
        ):
            spin.valueChanged.connect(self._on_reference_changed)

        ref_page = QWidget()
        ref_layout = QVBoxLayout(ref_page)
        ref_layout.setContentsMargins(0, 0, 0, 0)
        ref_layout.addWidget(self.reference_section)
        ref_layout.addStretch(1)
        self.type_stack.addWidget(ref_page)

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

    def set_assets(self, blocks: list[Block], fabrics: list[Fabric]) -> None:
        self._blocks = list(blocks)
        self._fabrics = list(fabrics)

        self._syncing = True
        try:
            self.border_pieced_block_combo.clear()
            self.border_pieced_block_combo.addItem("Piano Keys (Strips)", None)
            for blk in self._blocks:
                self.border_pieced_block_combo.addItem(blk.name, blk)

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
            else:
                self.quilt_group.setEnabled(False)

            if layer is None:
                self.common_group.setEnabled(False)
                self.name_edit.clear()
                self.type_stack.setCurrentIndex(PAGE_EMPTY)
                return

            self.common_group.setEnabled(True)
            self.name_edit.setText(layer.name)
            self.visible_check.setChecked(layer.visible)
            self.locked_check.setChecked(layer.locked)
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
                self._sync_grid_enabled_fields(
                    spec.grid_type,
                    spec.fit_to_canvas,
                    sashing_width_in=spec.sashing_width_in,
                    sashing_cornerstones=spec.sashing_cornerstones,
                )
            elif isinstance(layer, BorderLayer):
                bspec = layer.border_spec
                self.type_stack.setCurrentIndex(PAGE_BORDER)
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
                es_idx = self.border_edge_shape_combo.findData(bspec.edge_shape)
                self.border_edge_shape_combo.setCurrentIndex(es_idx if es_idx >= 0 else 0)
                self.border_edge_repeat_spin.set_inches(bspec.edge_repeat_in)
                self.border_edge_depth_spin.set_inches(bspec.edge_depth_in)
                f_idx = self.border_fill_combo.findData(bspec.fill_mode)
                self.border_fill_combo.setCurrentIndex(f_idx if f_idx >= 0 else 0)
                self.border_pieced_unit_spin.set_inches(bspec.pieced_unit_length_in)

                self._select_pieced_block_in_combo(bspec, document)
                self._select_border_fabrics_in_combos(bspec, document)

                ib = bspec.inner_bounds_in
                self.border_inner_x_spin.set_inches(ib.x)
                self.border_inner_y_spin.set_inches(ib.y)
                self.border_inner_w_spin.set_inches(ib.width)
                self.border_inner_h_spin.set_inches(ib.height)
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

    def _select_pieced_block_in_combo(
        self,
        bspec: BorderSpec,
        document: QuiltDocument | None,
    ) -> None:
        if bspec.pieced_block_key is None or document is None:
            self.border_pieced_block_combo.setCurrentIndex(0)
            return
        blk = document.blocks.get(bspec.pieced_block_key)
        if blk is None:
            self.border_pieced_block_combo.setCurrentIndex(0)
            return
        for idx in range(1, self.border_pieced_block_combo.count()):
            item_blk = self.border_pieced_block_combo.itemData(idx)
            if isinstance(item_blk, Block) and item_blk.name == blk.name:
                self.border_pieced_block_combo.setCurrentIndex(idx)
                return
        self.border_pieced_block_combo.setCurrentIndex(0)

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

    def _sync_locked_layer_state(self, locked: bool) -> None:
        """Disable editable piecing/layout forms when locked (Reference layers stay adjustable)."""
        editable = not locked
        for body in (
            self.grid_section.body,
            self.grid_sashing_section.body,
            self.border_section.body,
            self.freeform_section.body,
            self.fpp_section.body,
            self.fpp_order_section.body,
        ):
            body.setEnabled(editable)

    def _sync_reference_enabled_fields(self) -> None:
        has_img = bool(self.ref_image_edit.text().strip())
        reason = "Choose a reference image first"
        for field in (
            self.ref_x_spin,
            self.ref_y_spin,
            self.ref_w_spin,
            self.ref_h_spin,
            self.ref_rot_spin,
            self.ref_fit_btn,
        ):
            sync_form_row_enabled(self._ref_form, field, has_img, disabled_reason=reason)

    def _sync_grid_enabled_fields(
        self,
        grid_type: str,
        fit_to_canvas: bool,
        *,
        sashing_width_in: float | None = None,
        sashing_cornerstones: bool | None = None,
    ) -> None:
        is_square = grid_type == "square"
        is_modular = grid_type == "modular"
        has_orient = grid_type in ("hex", "triangle")
        is_tri_or_dia = grid_type in ("triangle", "diamond")
        gf = self._grid_form

        sync_form_row_enabled(
            gf,
            self.grid_orientation_combo,
            has_orient,
            disabled_reason="Orientation switching applies to Hexagon and Triangle grids",
        )
        sync_form_row_enabled(
            gf,
            self.grid_exact_60_check,
            is_tri_or_dia,
            disabled_reason="Exact 60° angle lock applies to Triangle and Diamond grids",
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
            not is_modular,
            disabled_reason="Modular blocks are sized individually",
        )

        sync_form_row_enabled(
            gf,
            self.grid_cols_spin,
            is_square,
            disabled_reason="Columns are computed automatically for non-Square grid types",
        )
        sync_form_row_enabled(
            gf,
            self.grid_rows_spin,
            is_square,
            disabled_reason="Rows are computed automatically for non-Square grid types",
        )

        cell_w_enabled = (not is_modular) and ((not is_square) or (not fit_to_canvas))
        cell_w_reason = (
            "Modular blocks each have their own individual size"
            if is_modular
            else "Uncheck 'Fit to Quilt Canvas' to set block width independently"
        )
        sync_form_row_enabled(
            gf, self.grid_cell_w_spin, cell_w_enabled, disabled_reason=cell_w_reason
        )

        uses_height = grid_type in ("square", "diamond", "triangle", "tumbler")
        cell_h_enabled = (
            uses_height and (not is_modular) and ((not is_square) or (not fit_to_canvas))
        )
        if is_modular:
            cell_h_reason = "Modular blocks each have their own individual size"
        elif not uses_height:
            cell_h_reason = "Cell height is tied to Cell Width for this geometry"
        else:
            cell_h_reason = "Uncheck 'Fit to Quilt Canvas' to set block height independently"
        sync_form_row_enabled(
            gf, self.grid_cell_h_spin, cell_h_enabled, disabled_reason=cell_h_reason
        )

        fill_enabled = (not is_square) and (not fit_to_canvas)
        fill_reason = (
            "Square grid dimensions come from Columns × Cell Width"
            if is_square
            else "Uncheck 'Fit to Quilt Canvas' to edit independent Fill Width/Height"
        )
        sync_form_row_enabled(
            gf, self.grid_fill_w_spin, fill_enabled, disabled_reason=fill_reason
        )
        sync_form_row_enabled(
            gf, self.grid_fill_h_spin, fill_enabled, disabled_reason=fill_reason
        )

        origin_reason = "Uncheck 'Fit to Quilt Canvas' to unlock custom Origin X/Y"
        sync_form_row_enabled(
            gf, self.grid_origin_x_spin, not fit_to_canvas, disabled_reason=origin_reason
        )
        sync_form_row_enabled(
            gf, self.grid_origin_y_spin, not fit_to_canvas, disabled_reason=origin_reason
        )

        modular_reason = "Only applies to Modular / Mixed-Size grids"
        sync_form_row_enabled(
            gf, self.grid_snap_together_check, is_modular, disabled_reason=modular_reason
        )
        snap_inc_enabled = is_modular and self.grid_snap_together_check.isChecked()
        snap_inc_reason = (
            modular_reason
            if not is_modular
            else "Enable 'Snap Blocks Together' to configure snap increment"
        )
        sync_form_row_enabled(
            gf, self.grid_snap_inc_spin, snap_inc_enabled, disabled_reason=snap_inc_reason
        )
        sync_form_row_enabled(
            gf,
            self.fit_quilt_btn,
            not fit_to_canvas,
            disabled_reason="Already fitted to the quilt canvas",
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

    def _sync_border_enabled_fields(self) -> None:
        is_pieced = self.border_fill_combo.currentData() == "pieced"
        is_cornerstone = self.border_corner_combo.currentData() == "cornerstone"
        is_constrained = self.border_fit_canvas_check.isChecked()
        edge_shape = str(self.border_edge_shape_combo.currentData() or "straight")
        is_shaped = edge_shape != "straight"
        uses_repeat = edge_shape in ("scalloped", "wavy", "sawtooth")
        bf = self._border_form
        sync_form_row_enabled(
            bf,
            self.border_edge_repeat_spin,
            uses_repeat,
            disabled_reason="Edge Repeat applies to Scalloped, Wavy, and Sawtooth borders",
        )
        sync_form_row_enabled(
            bf,
            self.border_edge_depth_spin,
            is_shaped,
            disabled_reason="Select a non-straight Outer Edge shape to set depth or corner radius",
        )
        pieced_reason = "Switch Fill Mode to 'Pieced Border' to configure pieced border units"
        sync_form_row_enabled(
            bf, self.border_pieced_block_combo, is_pieced, disabled_reason=pieced_reason
        )
        sync_form_row_enabled(
            bf, self.border_pieced_unit_spin, is_pieced, disabled_reason=pieced_reason
        )
        sync_form_row_enabled(
            bf,
            self._border_secondary_row,
            is_pieced or is_cornerstone,
            disabled_reason="Applies to Cornerstone corners or Pieced Borders",
        )
        inner_reason = "Uncheck 'Fit Inside Quilt Canvas' to edit inner bounds manually"
        for spin in (
            self.border_inner_x_spin,
            self.border_inner_y_spin,
            self.border_inner_w_spin,
            self.border_inner_h_spin,
        ):
            sync_form_row_enabled(bf, spin, not is_constrained, disabled_reason=inner_reason)
        sync_form_row_enabled(
            bf, self.wrap_border_btn, not is_constrained, disabled_reason=inner_reason
        )

    # ------------------------------------------------------------------
    # Internal change emitters
    # ------------------------------------------------------------------

    def _on_quilt_size_changed(self) -> None:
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
        self._sync_grid_enabled_fields(
            gtype,
            fit_to_canvas,
            sashing_width_in=sash_w,
            sashing_cornerstones=sash_cs,
        )
        orient = (
            str(self.grid_orientation_combo.currentData() or "default")
            if gtype in ("hex", "triangle")
            else "default"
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
        )
        self.border_spec_changed.emit(self._current_layer_id, updated)

    def _on_border_pieced_block_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        block = self.border_pieced_block_combo.currentData()
        self.border_pieced_block_changed.emit(self._current_layer_id, block)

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

    def _populate_freeform_items(self, layer: FreeformLayer) -> None:
        prev_data = self.freeform_item_combo.currentData()
        self.freeform_item_combo.clear()
        poly_name_counts: dict[str, int] = {}
        for poly in layer.polygons:
            poly_name_counts[poly.name] = poly_name_counts.get(poly.name, 0) + 1
        poly_seen: dict[str, int] = {}
        for poly in layer.polygons:
            if poly_name_counts[poly.name] > 1:
                poly_seen[poly.name] = poly_seen.get(poly.name, 0) + 1
                label = f"{poly.name} #{poly_seen[poly.name]}"
            else:
                label = poly.name
            self.freeform_item_combo.addItem(label, f"polygon:{poly.id}")

        block_labels: list[str] = []
        for idx, fb in enumerate(layer.blocks, start=1):
            block_labels.append(fb.name if fb.name else f"Floating Block #{idx}")
        block_counts: dict[str, int] = {}
        for lbl in block_labels:
            block_counts[lbl] = block_counts.get(lbl, 0) + 1
        block_seen: dict[str, int] = {}
        for fb, base_lbl in zip(layer.blocks, block_labels, strict=True):
            if block_counts[base_lbl] > 1:
                block_seen[base_lbl] = block_seen.get(base_lbl, 0) + 1
                label = f"{base_lbl} #{block_seen[base_lbl]}"
            else:
                label = base_lbl
            self.freeform_item_combo.addItem(label, f"block:{fb.id}")

        has_items = self.freeform_item_combo.count() > 0
        sync_form_row_enabled(
            self._freeform_form,
            self.freeform_item_combo,
            has_items,
            disabled_reason="Add an appliqué shape or floating block to this layer first",
        )
        for widget in (
            self.freeform_name_edit,
            self._freeform_fabric_row,
            self.freeform_x_spin,
            self.freeform_y_spin,
            self.freeform_scale_spin,
            self.freeform_rot_spin,
            self._freeform_order_row,
            self._freeform_edit_row,
            self.freeform_smooth_btn,
            self.freeform_delete_item_btn,
        ):
            sync_form_row_enabled(
                self._freeform_form,
                widget,
                has_items,
                disabled_reason="Add an appliqué shape or floating block to this layer first",
            )

        if has_items:
            idx = self.freeform_item_combo.findData(prev_data)
            self.freeform_item_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self._load_selected_freeform_item_values(layer)
        else:
            self.freeform_name_edit.clear()

    @staticmethod
    def _parse_freeform_item_data(data: object) -> tuple[str, str] | None:
        if not isinstance(data, str) or ":" not in data:
            return None
        kind, item_id = data.split(":", 1)
        return (kind, item_id) if kind in ("polygon", "block") and item_id else None

    def _load_selected_freeform_item_values(self, layer: FreeformLayer) -> None:
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None:
            return
        kind, item_id = parsed
        try:
            if kind == "polygon":
                poly = layer.get_polygon(item_id)
                self.freeform_name_edit.setText(poly.name)
                self.freeform_x_spin.set_inches(poly.x_in)
                self.freeform_y_spin.set_inches(poly.y_in)
                self.freeform_scale_spin.setValue(poly.scale)
                self.freeform_rot_spin.setValue(poly.rotation_deg)
                sync_form_row_enabled(self._freeform_form, self._freeform_fabric_row, True)
                sync_form_row_enabled(self._freeform_form, self.freeform_smooth_btn, True)
                if (
                    self._current_document is not None
                    and poly.fabric_id
                    and poly.fabric_id in self._current_document.fabrics
                ):
                    self._select_or_insert_combo_fabric(
                        self.freeform_fabric_combo,
                        self._current_document.fabrics[poly.fabric_id],
                    )
            else:
                fb = layer.get_block(item_id)
                self.freeform_name_edit.setText(fb.name or fb.block_key)
                self.freeform_x_spin.set_inches(fb.x_in)
                self.freeform_y_spin.set_inches(fb.y_in)
                self.freeform_scale_spin.setValue(fb.scale)
                self.freeform_rot_spin.setValue(fb.rotation_deg)
                sync_form_row_enabled(
                    self._freeform_form,
                    self._freeform_fabric_row,
                    False,
                    disabled_reason=(
                        "Floating blocks have multiple patches — use Recolor (G) to color slots"
                    ),
                )
                sync_form_row_enabled(
                    self._freeform_form,
                    self.freeform_smooth_btn,
                    False,
                    disabled_reason="Smooth Curve applies to appliqué shapes",
                )
        except KeyError:
            pass

    def select_freeform_item(self, item_kind: str, item_id: str) -> None:
        if not isinstance(self._current_layer, FreeformLayer):
            return
        idx = self.freeform_item_combo.findData(f"{item_kind}:{item_id}")
        if idx < 0:
            return
        self._syncing = True
        try:
            self.freeform_item_combo.setCurrentIndex(idx)
            self._load_selected_freeform_item_values(self._current_layer)
        finally:
            self._syncing = False

    def _on_freeform_item_selected(self) -> None:
        if self._syncing or not isinstance(self._current_layer, FreeformLayer):
            return
        self._syncing = True
        try:
            self._load_selected_freeform_item_values(self._current_layer)
        finally:
            self._syncing = False
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if self._current_layer_id is not None and parsed is not None:
            self.freeform_item_selected.emit(self._current_layer_id, parsed[0], parsed[1])

    def _on_freeform_name_edited(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        new_name = self.freeform_name_edit.text().strip()
        if parsed is not None and new_name:
            self.freeform_item_renamed.emit(
                self._current_layer_id, parsed[0], parsed[1], new_name
            )

    def _on_freeform_transform_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None:
            return
        kind, item_id = parsed
        self.freeform_item_transform_changed.emit(
            self._current_layer_id,
            kind,
            item_id,
            self.freeform_x_spin.inches(),
            self.freeform_y_spin.inches(),
            self.freeform_scale_spin.value(),
            self.freeform_rot_spin.value(),
        )

    def _on_delete_freeform_item(self) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None:
            return
        self.freeform_item_deleted.emit(self._current_layer_id, parsed[0], parsed[1])

    def _on_duplicate_freeform_item(self) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is not None:
            self.freeform_item_duplicated.emit(self._current_layer_id, parsed[0], parsed[1])

    def _on_flip_freeform_item(self, axis: str) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is not None:
            self.freeform_item_flipped.emit(self._current_layer_id, parsed[0], parsed[1], axis)

    def _on_reorder_freeform_item(self, direction: str) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is not None:
            self.freeform_item_reordered.emit(
                self._current_layer_id, parsed[0], parsed[1], direction
            )

    def _on_smooth_freeform_polygon(self) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is not None and parsed[0] == "polygon":
            self.freeform_polygon_smoothed.emit(self._current_layer_id, parsed[1])

    def _on_freeform_fabric_combo_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None or parsed[0] != "polygon":
            return
        fab = self.freeform_fabric_combo.currentData()
        if isinstance(fab, Fabric):
            self.freeform_fabric_applied.emit(self._current_layer_id, parsed[1], fab)

    def _pick_freeform_color(self) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None or parsed[0] != "polygon":
            return
        cur = self.freeform_fabric_combo.currentData()
        cur_fab = cur if isinstance(cur, Fabric) else None
        dlg = FabricColorPickerDialog(
            fabrics=self._fabrics,
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            title="Choose Appliqué Shape Fabric or Color",
            initial_tab="colors",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == FabricColorPickerDialog.DialogCode.Accepted:
            chosen = dlg.selected_fabric()
            if chosen is not None:
                self._syncing = True
                try:
                    self._select_or_insert_combo_fabric(self.freeform_fabric_combo, chosen)
                finally:
                    self._syncing = False
                self.freeform_fabric_applied.emit(self._current_layer_id, parsed[1], chosen)

    def _on_browse_reference_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Reference Tracing Image", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.ref_image_edit.setText(selected)
            self._on_reference_changed()

    def _on_reference_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self._sync_reference_enabled_fields()
        self.reference_spec_changed.emit(
            self._current_layer_id,
            self.ref_image_edit.text().strip(),
            self.ref_x_spin.inches(),
            self.ref_y_spin.inches(),
            self.ref_w_spin.inches(),
            self.ref_h_spin.inches(),
            self.ref_rot_spin.value(),
        )

    def _on_fit_reference_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.reference_fit_canvas_requested.emit(self._current_layer_id)

    def _build_fpp_page(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.fpp_section = CollapsibleSection("FPP Section (Paper Piecing)", expanded=True)
        form = QFormLayout(self.fpp_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._fpp_form = form

        self.fpp_show_numbers_check = QCheckBox("Show Sewing Numbers on Canvas")
        self.fpp_show_numbers_check.setChecked(True)
        self.fpp_show_numbers_check.toggled.connect(self._on_fpp_show_numbers_toggled)

        self.fpp_section_combo = QComboBox()
        self.fpp_section_combo.currentIndexChanged.connect(self._on_fpp_section_selected)

        self.fpp_label_edit = QLineEdit()
        self.fpp_label_edit.setPlaceholderText("e.g. A, B, Center")
        self.fpp_label_edit.editingFinished.connect(self._on_fpp_section_edited)

        self.fpp_x_spin = self._make_inch_spin(-120.0, 240.0, 0.0)
        self.fpp_y_spin = self._make_inch_spin(-120.0, 240.0, 0.0)
        self.fpp_w_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.fpp_h_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.fpp_rot_spin = QDoubleSpinBox()
        self.fpp_rot_spin.setRange(0.0, 359.5)
        self.fpp_rot_spin.setDecimals(1)
        self.fpp_rot_spin.setSingleStep(15.0)
        self.fpp_rot_spin.setSuffix("°")

        for spin in (
            self.fpp_x_spin,
            self.fpp_y_spin,
            self.fpp_w_spin,
            self.fpp_h_spin,
            self.fpp_rot_spin,
        ):
            spin.valueChanged.connect(self._on_fpp_section_edited)

        form.addRow(self.fpp_show_numbers_check)
        form.addRow("Section:", self.fpp_section_combo)
        form.addRow("Label:", self.fpp_label_edit)
        form.addRow("X Pos:", self.fpp_x_spin)
        form.addRow("Y Pos:", self.fpp_y_spin)
        form.addRow("Width:", self.fpp_w_spin)
        form.addRow("Height:", self.fpp_h_spin)
        form.addRow("Rotation:", self.fpp_rot_spin)
        layout.addWidget(self.fpp_section)

        self.fpp_order_section = CollapsibleSection("Sewing Order", expanded=True)
        order_layout = QVBoxLayout(self.fpp_order_section.body)
        order_layout.setContentsMargins(6, 6, 6, 6)
        order_layout.setSpacing(4)

        self.fpp_piece_list = QListWidget()
        self.fpp_piece_list.setMaximumHeight(160)
        order_layout.addWidget(self.fpp_piece_list)

        order_btns = QHBoxLayout()
        self.fpp_move_up_btn = QPushButton("Sew Earlier")
        self.fpp_move_up_btn.setToolTip("Move the selected piece earlier in the sewing sequence")
        self.fpp_move_down_btn = QPushButton("Sew Later")
        self.fpp_move_down_btn.setToolTip("Move the selected piece later in the sewing sequence")
        self.fpp_move_up_btn.clicked.connect(lambda: self._on_fpp_reorder(-1))
        self.fpp_move_down_btn.clicked.connect(lambda: self._on_fpp_reorder(1))
        order_btns.addWidget(self.fpp_move_up_btn)
        order_btns.addWidget(self.fpp_move_down_btn)
        order_layout.addLayout(order_btns)

        self.fpp_export_btn = QPushButton("Export Mirrored FPP PDF…")
        self.fpp_export_btn.setToolTip(
            "Export this section as a 1:1 mirrored Foundation Paper Piecing PDF"
        )
        self.fpp_export_btn.clicked.connect(self._on_fpp_export_clicked)
        order_layout.addWidget(self.fpp_export_btn)

        layout.addWidget(self.fpp_order_section)
        layout.addStretch(1)
        self.type_stack.addWidget(page)
        self._refresh_icons()

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh vector icon colors and section dividers for Light or Dark Studio theme."""
        self._dark_mode = theme == "dark"
        for section in (
            self.quilt_section,
            self.common_section,
            self.grid_section,
            self.grid_sashing_section,
            self.border_section,
            self.freeform_section,
            self.reference_section,
            self.fpp_section,
            self.fpp_order_section,
        ):
            section.set_dark_mode(self._dark_mode)
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.ref_browse_btn.setIcon(render_ui_icon("folder", size=16, dark_mode=dm))
        self.fpp_move_up_btn.setIcon(render_ui_icon("arrow_up", size=14, dark_mode=dm))
        self.fpp_move_down_btn.setIcon(render_ui_icon("arrow_down", size=14, dark_mode=dm))

    def _populate_fpp_sections(self, layer: FPPLayer) -> None:
        prev_id = self.fpp_section_combo.currentData()
        self.fpp_section_combo.clear()
        for sec in layer.sections:
            self.fpp_section_combo.addItem(
                f"Section {sec.label} ({len(sec.pieces)} pcs)",
                sec.id,
            )
        has_sections = len(layer.sections) > 0
        fpp_reason = "Add or place an FPP section on this layer first"
        for widget in (
            self.fpp_section_combo,
            self.fpp_label_edit,
            self.fpp_x_spin,
            self.fpp_y_spin,
            self.fpp_w_spin,
            self.fpp_h_spin,
            self.fpp_rot_spin,
        ):
            sync_form_row_enabled(self._fpp_form, widget, has_sections, disabled_reason=fpp_reason)
        for widget in (
            self.fpp_piece_list,
            self.fpp_move_up_btn,
            self.fpp_move_down_btn,
            self.fpp_export_btn,
        ):
            widget.setEnabled(has_sections)

        if has_sections:
            idx = self.fpp_section_combo.findData(prev_id)
            self.fpp_section_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self._load_selected_fpp_section(layer)
        else:
            self.fpp_label_edit.clear()
            self.fpp_piece_list.clear()

    def _load_selected_fpp_section(self, layer: FPPLayer) -> None:
        sec_id = self.fpp_section_combo.currentData()
        if not isinstance(sec_id, str):
            return
        try:
            sec = layer.get_section(sec_id)
        except KeyError:
            return
        self.fpp_label_edit.setText(sec.label)
        self.fpp_x_spin.set_inches(sec.x_in)
        self.fpp_y_spin.set_inches(sec.y_in)
        self.fpp_w_spin.set_inches(sec.width_in)
        self.fpp_h_spin.set_inches(sec.height_in)
        self.fpp_rot_spin.setValue(sec.rotation_deg)

        prev_row = self.fpp_piece_list.currentRow()
        self.fpp_piece_list.clear()
        for piece in sorted(sec.pieces, key=lambda p: p.piece_number):
            lbl = sec.piece_display_label(piece)
            item = QListWidgetItem(f"#{piece.piece_number}: {lbl} (Slot {piece.color_slot})")
            item.setData(Qt.ItemDataRole.UserRole, piece.piece_number)
            self.fpp_piece_list.addItem(item)
        if 0 <= prev_row < self.fpp_piece_list.count():
            self.fpp_piece_list.setCurrentRow(prev_row)
        elif self.fpp_piece_list.count() > 0:
            self.fpp_piece_list.setCurrentRow(0)

    def _on_fpp_show_numbers_toggled(self, checked: bool) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self.fpp_show_numbers_changed.emit(self._current_layer_id, checked)

    def _on_fpp_section_selected(self) -> None:
        if self._syncing or not isinstance(self._current_layer, FPPLayer):
            return
        self._syncing = True
        try:
            self._load_selected_fpp_section(self._current_layer)
        finally:
            self._syncing = False

    def _on_fpp_section_edited(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        sec_id = self.fpp_section_combo.currentData()
        if not isinstance(sec_id, str):
            return
        label = self.fpp_label_edit.text().strip() or "A"
        self.fpp_section_updated.emit(
            self._current_layer_id,
            sec_id,
            label,
            self.fpp_x_spin.inches(),
            self.fpp_y_spin.inches(),
            self.fpp_w_spin.inches(),
            self.fpp_h_spin.inches(),
            self.fpp_rot_spin.value(),
        )

    def _on_fpp_reorder(self, delta: int) -> None:
        if self._current_layer_id is None:
            return
        sec_id = self.fpp_section_combo.currentData()
        if not isinstance(sec_id, str):
            return
        row = self.fpp_piece_list.currentRow()
        target_row = row + delta
        if row < 0 or target_row < 0 or target_row >= self.fpp_piece_list.count():
            return
        item_a = self.fpp_piece_list.item(row)
        item_b = self.fpp_piece_list.item(target_row)
        if item_a is None or item_b is None:
            return
        num_a = int(item_a.data(Qt.ItemDataRole.UserRole))
        num_b = int(item_b.data(Qt.ItemDataRole.UserRole))
        self.fpp_piece_list.setCurrentRow(target_row)
        self.fpp_piece_order_swapped.emit(self._current_layer_id, sec_id, num_a, num_b)

    def _on_fpp_export_clicked(self) -> None:
        if self._current_layer_id is None:
            return
        sec_id = self.fpp_section_combo.currentData()
        if isinstance(sec_id, str):
            self.fpp_export_pdf_requested.emit(self._current_layer_id, sec_id)
