from __future__ import annotations

import math

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    BORDER_EDGE_SHAPE_LABELS,
    BORDER_EDGE_SHAPES,
    BORDER_STRIP_ORIENTATION_LABELS,
    BORDER_STRIP_ORIENTATIONS,
    STRIP_CUT_MODE_LABELS,
    STRIP_CUT_MODES,
    STRIP_STYLE_LABELS,
    STRIP_STYLES,
    STRIP_WIDTH_PRESETS_IN,
    Block,
    BorderEdgeShape,
    BorderFillMode,
    BorderStripOrientation,
    BorderWidths,
    CornerStyle,
    Fabric,
    GridLayer,
    GridSpec,
    StripCutMode,
    StripStyle,
)
from gracie_blue.ui.dialogs.new_quilt import GRID_TYPE_LABELS
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import resolve_parent_palette


class AddGridLayerDialog(QDialog):
    """Modal dialog for adding a custom GridLayer (Square, On-Point, Hex, Diamond, Triangle)."""

    def __init__(self, *, default_name: str = "Custom Grid", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Custom Grid Layer")
        self.setMinimumWidth(340)

        self.name_edit = QLineEdit(default_name)

        self.grid_type_combo = QComboBox()
        for label, gtype in GRID_TYPE_LABELS:
            self.grid_type_combo.addItem(label, gtype)

        self.orientation_combo = QComboBox()
        self.orientation_combo.setToolTip(
            "Choose orientation for Hexagon (Pointy-Top / Flat-Top) or Triangle "
            "(Horizontal / Vertical)"
        )

        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 50)
        self.cols_spin.setValue(4)

        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 50)
        self.rows_spin.setValue(4)

        self.cell_width_spin = QDoubleSpinBox()
        self.cell_width_spin.setRange(1.0, 48.0)
        self.cell_width_spin.setDecimals(2)
        self.cell_width_spin.setSuffix(" in")
        self.cell_width_spin.setValue(6.0)

        self.cell_height_spin = QDoubleSpinBox()
        self.cell_height_spin.setRange(1.0, 48.0)
        self.cell_height_spin.setDecimals(2)
        self.cell_height_spin.setSuffix(" in")
        self.cell_height_spin.setValue(6.0)

        self.exact_60_check = QCheckBox("Exact 60° Proportion")
        self.exact_60_check.setChecked(True)
        self._syncing_60: bool = False
        self._syncing_strip: bool = False

        self.strip_style_combo = QComboBox()
        for style in STRIP_STYLES:
            self.strip_style_combo.addItem(STRIP_STYLE_LABELS[style], style)

        self.strip_preset_combo = QComboBox()
        self.strip_preset_combo.addItem("Custom Width", None)
        for label, _cut_w, fin_w in STRIP_WIDTH_PRESETS_IN:
            self.strip_preset_combo.addItem(label, fin_w)

        self.strip_width_spin = QDoubleSpinBox()
        self.strip_width_spin.setRange(0.5, 18.0)
        self.strip_width_spin.setDecimals(2)
        self.strip_width_spin.setSingleStep(0.25)
        self.strip_width_spin.setSuffix(" in")
        self.strip_width_spin.setValue(2.0)

        self.strip_seg_length_spin = QDoubleSpinBox()
        self.strip_seg_length_spin.setRange(0.5, 48.0)
        self.strip_seg_length_spin.setDecimals(2)
        self.strip_seg_length_spin.setSingleStep(0.5)
        self.strip_seg_length_spin.setSuffix(" in")
        self.strip_seg_length_spin.setValue(12.0)

        form = QFormLayout()
        self._grid_form = form
        form.addRow("Layer Name:", self.name_edit)
        self._form = form
        form.addRow("Grid Geometry:", self.grid_type_combo)
        form.addRow("Orientation:", self.orientation_combo)
        form.addRow("Columns:", self.cols_spin)
        form.addRow("Rows:", self.rows_spin)
        form.addRow("Cell Width:", self.cell_width_spin)
        form.addRow("Cell Height:", self.cell_height_spin)
        form.addRow("", self.exact_60_check)
        form.addRow("Strip Style:", self.strip_style_combo)
        form.addRow("Strip Preset:", self.strip_preset_combo)
        form.addRow("Strip Fin. Width:", self.strip_width_spin)
        form.addRow("Segment Length:", self.strip_seg_length_spin)
        self.strip_preset_combo.setCurrentIndex(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.grid_type_combo.currentIndexChanged.connect(self._sync_height_enabled)
        self.cell_width_spin.valueChanged.connect(self._on_width_changed)
        self.cell_height_spin.valueChanged.connect(self._on_height_changed)
        self.exact_60_check.toggled.connect(self._on_exact_60_toggled)
        self.strip_preset_combo.currentIndexChanged.connect(self._on_strip_preset_changed)
        self.strip_width_spin.valueChanged.connect(self._on_strip_width_changed)
        self._sync_height_enabled()

    @staticmethod
    def _exact_60_height(gtype: str, width_in: float) -> float:
        if gtype == "triangle":
            return max(1.0, min(48.0, round(width_in * math.sqrt(3.0) / 2.0, 2)))
        if gtype == "diamond":
            return max(1.0, min(48.0, round(width_in * math.sqrt(3.0), 2)))
        return width_in

    def _on_width_changed(self) -> None:
        if self._syncing_60:
            return
        gtype = str(self.grid_type_combo.currentData())
        if gtype in ("triangle", "diamond") and self.exact_60_check.isChecked():
            self._syncing_60 = True
            try:
                self.cell_height_spin.setValue(
                    self._exact_60_height(gtype, self.cell_width_spin.value())
                )
            finally:
                self._syncing_60 = False

    def _on_height_changed(self) -> None:
        if self._syncing_60:
            return
        gtype = str(self.grid_type_combo.currentData())
        if gtype in ("triangle", "diamond"):
            expected = self._exact_60_height(gtype, self.cell_width_spin.value())
            if abs(self.cell_height_spin.value() - expected) > 0.05:
                self.exact_60_check.setChecked(False)

    def _on_exact_60_toggled(self, checked: bool) -> None:
        if checked:
            self._on_width_changed()

    def _on_strip_preset_changed(self) -> None:
        if self._syncing_strip:
            return
        fin_w = self.strip_preset_combo.currentData()
        if isinstance(fin_w, (int, float)):
            self._syncing_strip = True
            try:
                self.strip_width_spin.setValue(float(fin_w))
            finally:
                self._syncing_strip = False

    def _on_strip_width_changed(self) -> None:
        if self._syncing_strip:
            return
        val = self.strip_width_spin.value()
        match_idx = 0
        for idx in range(1, self.strip_preset_combo.count()):
            pdata = self.strip_preset_combo.itemData(idx)
            if isinstance(pdata, (int, float)) and abs(float(pdata) - val) < 0.02:
                match_idx = idx
                break
        self._syncing_strip = True
        try:
            self.strip_preset_combo.setCurrentIndex(match_idx)
        finally:
            self._syncing_strip = False

    def _sync_height_enabled(self) -> None:
        gtype = str(self.grid_type_combo.currentData())
        is_modular = gtype == "modular"
        is_strip = gtype == "strip"
        uses_height = gtype in ("square", "diamond", "triangle", "tumbler")
        has_orient = gtype in ("hex", "triangle", "strip")
        is_tri_or_dia = gtype in ("triangle", "diamond")

        self.orientation_combo.blockSignals(True)
        self.orientation_combo.clear()
        if gtype == "hex":
            self.orientation_combo.addItem("Pointy-Top (Vertical)", "pointy")
            self.orientation_combo.addItem("Flat-Top (Horizontal)", "flat")
        elif gtype == "triangle":
            self.orientation_combo.addItem("Horizontal (Up / Down)", "horizontal")
            self.orientation_combo.addItem("Vertical (Left / Right)", "vertical")
        elif gtype == "strip":
            self.orientation_combo.addItem("Horizontal Strips", "horizontal")
            self.orientation_combo.addItem("Vertical Strips", "vertical")
        else:
            self.orientation_combo.addItem("Standard", "default")
        self.orientation_combo.blockSignals(False)

        if is_tri_or_dia and self.exact_60_check.isChecked():
            self._on_width_changed()

        for field, enabled in (
            (self.orientation_combo, has_orient),
            (self.cols_spin, not is_modular and not is_strip),
            (self.rows_spin, not is_modular and not is_strip),
            (self.cell_width_spin, not is_modular and not is_strip),
            (self.cell_height_spin, uses_height and not is_modular and not is_strip),
            (self.exact_60_check, is_tri_or_dia),
            (self.strip_style_combo, is_strip),
            (self.strip_preset_combo, is_strip),
            (self.strip_width_spin, is_strip),
            (self.strip_seg_length_spin, is_strip),
        ):
            field.setEnabled(enabled)
            lbl = self._grid_form.labelForField(field)
            if lbl is not None:
                lbl.setEnabled(enabled)

    def build_name_and_spec(self) -> tuple[str, GridSpec]:
        gtype = str(self.grid_type_combo.currentData())
        orient = (
            str(self.orientation_combo.currentData() or "default")
            if gtype in ("hex", "triangle", "strip")
            else "default"
        )
        strip_style: StripStyle = (
            str(self.strip_style_combo.currentData() or "jelly_roll")  # type: ignore[assignment]
        )
        return (
            self.name_edit.text().strip() or "Custom Grid",
            GridSpec(
                grid_type=gtype,
                cols=self.cols_spin.value(),
                rows=self.rows_spin.value(),
                cell_width_in=self.cell_width_spin.value(),
                cell_height_in=self.cell_height_spin.value(),
                orientation=orient,
                strip_style=strip_style if gtype == "strip" else "jelly_roll",
                strip_width_in=self.strip_width_spin.value() if gtype == "strip" else 2.0,
                strip_segment_length_in=(
                    self.strip_seg_length_spin.value() if gtype == "strip" else 12.0
                ),
            ),
        )


class AddBorderDialog(QDialog):
    """Modal dialog for adding a stackable solid or pieced BorderLayer."""

    def __init__(
        self,
        *,
        fabrics: list[Fabric],
        blocks: list[Block],
        default_name: str = "Outer Border",
        initial_primary_fabric: Fabric | None = None,
        initial_secondary_fabric: Fabric | None = None,
        stash_ids: set[int] | None = None,
        dark_mode: bool = False,
        grid_layers: list[GridLayer] | None = None,
        default_target_layer_id: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Border Layer")
        self.setMinimumWidth(450)
        self._syncing_widths = False
        self._all_fabrics = list(fabrics)
        self._stash_ids = set(stash_ids or ())
        self._dark_mode = bool(dark_mode)

        self.name_edit = QLineEdit(default_name)

        self.target_layer_combo = QComboBox()
        self.target_layer_combo.addItem("Quilt Canvas (Whole Quilt)", None)
        for grid in grid_layers or ():
            self.target_layer_combo.addItem(f"Grid: {grid.name}", grid.id)
        if default_target_layer_id is not None:
            t_idx = self.target_layer_combo.findData(default_target_layer_id)
            if t_idx >= 0:
                self.target_layer_combo.setCurrentIndex(t_idx)
        self.target_layer_combo.setToolTip(
            "Wrap the whole quilt canvas, or tie this border directly to a specific Grid layer"
        )

        self.keep_quilt_size_check = QCheckBox("Keep Quilt Size (fit border inside canvas)")
        self.keep_quilt_size_check.setChecked(True)
        self.keep_quilt_size_check.setToolTip(
            "When checked, the quilt stays at its max dimensions and inner grids reflow inside "
            "the border. Uncheck to expand the quilt dimensions outward."
        )

        self.link_widths_check = QCheckBox("Link all 4 edge widths")
        self.link_widths_check.setChecked(True)

        self.top_spin = self._make_width_spin(4.0)
        self.right_spin = self._make_width_spin(4.0)
        self.bottom_spin = self._make_width_spin(4.0)
        self.left_spin = self._make_width_spin(4.0)

        widths_row = QHBoxLayout()
        for lbl, spin in (
            ("T:", self.top_spin),
            ("R:", self.right_spin),
            ("B:", self.bottom_spin),
            ("L:", self.left_spin),
        ):
            widths_row.addWidget(QLabel(lbl))
            widths_row.addWidget(spin)

        self.corner_style_combo = QComboBox()
        self.corner_style_combo.addItem("Butt (Straight Strips)", "butt")
        self.corner_style_combo.addItem("Mitered (45° Corners)", "mitered")
        self.corner_style_combo.addItem("Cornerstone (Corner Squares)", "cornerstone")

        self.strip_orientation_combo = QComboBox()
        for so in BORDER_STRIP_ORIENTATIONS:
            self.strip_orientation_combo.addItem(BORDER_STRIP_ORIENTATION_LABELS[so], so)

        self.edge_shape_combo = QComboBox()
        for es in BORDER_EDGE_SHAPES:
            self.edge_shape_combo.addItem(BORDER_EDGE_SHAPE_LABELS[es], es)
        self.edge_repeat_spin = QDoubleSpinBox()
        self.edge_repeat_spin.setRange(1.0, 24.0)
        self.edge_repeat_spin.setDecimals(2)
        self.edge_repeat_spin.setSingleStep(0.5)
        self.edge_repeat_spin.setSuffix(" in")
        self.edge_repeat_spin.setValue(6.0)
        self.edge_depth_spin = QDoubleSpinBox()
        self.edge_depth_spin.setRange(0.25, 12.0)
        self.edge_depth_spin.setDecimals(2)
        self.edge_depth_spin.setSingleStep(0.25)
        self.edge_depth_spin.setSuffix(" in")
        self.edge_depth_spin.setValue(1.5)

        self.fill_mode_combo = QComboBox()
        self.fill_mode_combo.addItem("Solid Strips", "solid")
        self.fill_mode_combo.addItem("Pieced Border", "pieced")

        self.strip_cut_mode_combo = QComboBox()
        for cm in STRIP_CUT_MODES:
            self.strip_cut_mode_combo.addItem(STRIP_CUT_MODE_LABELS[cm], cm)
        self.strip_cut_mode_combo.setToolTip(
            "Default pieces long border strips end-to-end from WOF strips; "
            "switch to Continuous Lengthwise for seam-free borders"
        )

        self.pieced_block_combo = QComboBox()
        self.pieced_block_combo.addItem("Piano Keys (Alternating Strips)", None)
        for blk in blocks:
            self.pieced_block_combo.addItem(blk.name, blk)

        self.pieced_unit_spin = QDoubleSpinBox()
        self.pieced_unit_spin.setRange(0.5, 24.0)
        self.pieced_unit_spin.setDecimals(2)
        self.pieced_unit_spin.setSingleStep(0.5)
        self.pieced_unit_spin.setSuffix(" in")
        self.pieced_unit_spin.setValue(4.0)

        self.primary_fabric_combo = QComboBox()
        self.secondary_fabric_combo = QComboBox()
        for fab in fabrics:
            icon = render_fabric_icon(fab, 16)
            self.primary_fabric_combo.addItem(icon, fab.name, fab)
            self.secondary_fabric_combo.addItem(icon, fab.name, fab)
        if len(fabrics) > 2:
            self.secondary_fabric_combo.setCurrentIndex(2)
        elif len(fabrics) > 1:
            self.secondary_fabric_combo.setCurrentIndex(1)

        if initial_primary_fabric is not None:
            self.set_primary_fabric(initial_primary_fabric)
        if initial_secondary_fabric is not None:
            self.set_secondary_fabric(initial_secondary_fabric)

        self.primary_color_btn = QPushButton("Color…")
        self.primary_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for the border edges"
        )
        self.primary_color_btn.clicked.connect(lambda: self._pick_border_color("primary"))

        self.secondary_color_btn = QPushButton("Color…")
        self.secondary_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for cornerstones or pieced accents"
        )
        self.secondary_color_btn.clicked.connect(lambda: self._pick_border_color("secondary"))

        self._primary_fabric_row = QWidget()
        p_row = QHBoxLayout(self._primary_fabric_row)
        p_row.setContentsMargins(0, 0, 0, 0)
        p_row.setSpacing(6)
        p_row.addWidget(self.primary_fabric_combo, 1)
        p_row.addWidget(self.primary_color_btn)

        self._secondary_fabric_row = QWidget()
        s_row = QHBoxLayout(self._secondary_fabric_row)
        s_row.setContentsMargins(0, 0, 0, 0)
        s_row.setSpacing(6)
        s_row.addWidget(self.secondary_fabric_combo, 1)
        s_row.addWidget(self.secondary_color_btn)

        form = QFormLayout()
        self._border_form = form
        form.addRow("Border Name:", self.name_edit)
        form.addRow("Attached To:", self.target_layer_combo)
        form.addRow("", self.keep_quilt_size_check)
        form.addRow("", self.link_widths_check)
        form.addRow("Edge Widths:", widths_row)
        form.addRow("Corner Style:", self.corner_style_combo)
        form.addRow("Strip Orientation:", self.strip_orientation_combo)
        form.addRow("Outer Edge Shape:", self.edge_shape_combo)
        form.addRow("Edge Repeat:", self.edge_repeat_spin)
        form.addRow("Edge Depth / Radius:", self.edge_depth_spin)
        form.addRow("Fill Mode:", self.fill_mode_combo)
        form.addRow("Strip Cutting:", self.strip_cut_mode_combo)
        form.addRow("Pieced Unit:", self.pieced_block_combo)
        form.addRow("Unit Length:", self.pieced_unit_spin)
        form.addRow("Edge Fabric / Color:", self._primary_fabric_row)
        form.addRow("Cornerstone / Alt:", self._secondary_fabric_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        for spin in (self.top_spin, self.right_spin, self.bottom_spin, self.left_spin):
            spin.valueChanged.connect(self._on_width_changed)
        self.fill_mode_combo.currentIndexChanged.connect(self._sync_mode_fields)
        self.corner_style_combo.currentIndexChanged.connect(self._sync_mode_fields)
        self.edge_shape_combo.currentIndexChanged.connect(self._sync_mode_fields)
        self.target_layer_combo.currentIndexChanged.connect(self._sync_mode_fields)
        self._sync_mode_fields()

    @staticmethod
    def _select_or_insert_fabric(combo: QComboBox, fabric: Fabric) -> None:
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

    def set_primary_fabric(self, fabric: Fabric) -> None:
        self._select_or_insert_fabric(self.primary_fabric_combo, fabric)

    def set_secondary_fabric(self, fabric: Fabric) -> None:
        self._select_or_insert_fabric(self.secondary_fabric_combo, fabric)

    def _pick_border_color(self, target: str) -> None:
        combo = (
            self.primary_fabric_combo if target == "primary" else self.secondary_fabric_combo
        )
        cur = combo.currentData()
        cur_fab = cur if isinstance(cur, Fabric) else None
        title = (
            "Choose Border Edge Fabric or Color"
            if target == "primary"
            else "Choose Cornerstone / Alt Fabric or Color"
        )
        dlg = FabricColorPickerDialog(
            fabrics=self._all_fabrics,
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            stash_ids=self._stash_ids,
            title=title,
            initial_tab="colors",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == FabricColorPickerDialog.DialogCode.Accepted:
            chosen = dlg.selected_fabric()
            if chosen is not None:
                self._select_or_insert_fabric(combo, chosen)

    @staticmethod
    def _make_width_spin(default: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 24.0)
        spin.setDecimals(2)
        spin.setSingleStep(0.5)
        spin.setSuffix('"')
        spin.setValue(default)
        return spin

    def _on_width_changed(self, value: float) -> None:
        if self._syncing_widths or not self.link_widths_check.isChecked():
            return
        self._syncing_widths = True
        try:
            for spin in (self.top_spin, self.right_spin, self.bottom_spin, self.left_spin):
                spin.setValue(value)
        finally:
            self._syncing_widths = False

    def _sync_mode_fields(self) -> None:
        has_grid_target = self.target_layer_combo.currentData() is not None
        self.keep_quilt_size_check.setEnabled(not has_grid_target)
        if has_grid_target:
            self.keep_quilt_size_check.setChecked(False)
        is_pieced = self.fill_mode_combo.currentData() == "pieced"
        corner_style = str(self.corner_style_combo.currentData() or "butt")
        is_butt = corner_style == "butt"
        is_cornerstone = corner_style == "cornerstone"
        edge_shape = str(self.edge_shape_combo.currentData() or "straight")
        is_shaped = edge_shape != "straight"
        uses_repeat = edge_shape in ("scalloped", "wavy", "sawtooth")
        for field, enabled in (
            (self.strip_orientation_combo, is_butt),
            (self.strip_cut_mode_combo, not is_pieced),
            (self.edge_repeat_spin, uses_repeat),
            (self.edge_depth_spin, is_shaped),
            (self.pieced_block_combo, is_pieced),
            (self.pieced_unit_spin, is_pieced),
            (self._secondary_fabric_row, is_pieced or is_cornerstone),
        ):
            field.setEnabled(enabled)
            lbl = self._border_form.labelForField(field)
            if lbl is not None:
                lbl.setEnabled(enabled)

    def build_config(self) -> dict[str, object]:
        corner_style: CornerStyle = self.corner_style_combo.currentData()
        strip_orientation: BorderStripOrientation = self.strip_orientation_combo.currentData()
        fill_mode: BorderFillMode = self.fill_mode_combo.currentData()
        edge_shape: BorderEdgeShape = self.edge_shape_combo.currentData()
        strip_cut_mode: StripCutMode = (
            self.strip_cut_mode_combo.currentData() or "pieced_wof"
        )
        return {
            "name": self.name_edit.text().strip() or "Border",
            "widths_in": BorderWidths(
                top=self.top_spin.value(),
                right=self.right_spin.value(),
                bottom=self.bottom_spin.value(),
                left=self.left_spin.value(),
            ),
            "corner_style": corner_style,
            "strip_orientation": strip_orientation,
            "fill_mode": fill_mode,
            "edge_shape": edge_shape,
            "edge_repeat_in": self.edge_repeat_spin.value(),
            "edge_depth_in": self.edge_depth_spin.value(),
            "primary_fabric": self.primary_fabric_combo.currentData(),
            "secondary_fabric": self.secondary_fabric_combo.currentData(),
            "pieced_block": self.pieced_block_combo.currentData(),
            "pieced_unit_length_in": self.pieced_unit_spin.value(),
            "auto_expand_canvas": not self.keep_quilt_size_check.isChecked(),
            "target_layer_id": self.target_layer_combo.currentData(),
            "strip_cut_mode": strip_cut_mode,
        }


class AddFPPSectionDialog(QDialog):
    """Dialog for creating a Foundation Paper Piecing layer/section from any Block."""

    def __init__(
        self,
        *,
        blocks: list[Block],
        default_name: str = "FPP Template",
        default_label: str = "A",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add FPP Section Layer")
        self.setMinimumWidth(360)

        self.name_edit = QLineEdit(default_name)
        self.block_combo = QComboBox()
        for blk in blocks:
            self.block_combo.addItem(f"{blk.name} ({len(blk.patches)} pcs)", blk)

        self.label_edit = QLineEdit(default_label)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 96.0)
        self.width_spin.setDecimals(2)
        self.width_spin.setSingleStep(1.0)
        self.width_spin.setSuffix('"')
        self.width_spin.setValue(12.0)

        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(1.0, 96.0)
        self.height_spin.setDecimals(2)
        self.height_spin.setSingleStep(1.0)
        self.height_spin.setSuffix('"')
        self.height_spin.setValue(12.0)

        form = QFormLayout()
        self._grid_form = form
        form.addRow("Layer Name:", self.name_edit)
        form.addRow("Source Block:", self.block_combo)
        form.addRow("Section Label:", self.label_edit)
        form.addRow("Finished Width:", self.width_spin)
        form.addRow("Finished Height:", self.height_spin)

        hint = QLabel(
            "Pieces are auto-numbered from center outward for Foundation Paper Piecing. "
            "You can adjust sewing order in the Properties pane and export mirrored 1:1 PDFs."
        )
        pal = resolve_parent_palette(parent)
        hint.setWordWrap(True)
        hint.setProperty("role", "muted")
        hint.setStyleSheet(f"color: {pal.text_secondary};")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(buttons)

    def build_config(self) -> dict[str, object]:
        return {
            "name": self.name_edit.text().strip() or "FPP Template",
            "block": self.block_combo.currentData(),
            "label": self.label_edit.text().strip() or "A",
            "width_in": self.width_spin.value(),
            "height_in": self.height_spin.value(),
        }
