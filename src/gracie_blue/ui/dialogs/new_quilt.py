from __future__ import annotations

import math

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry import grid_bounds_in
from gracie_blue.models import (
    STRIP_STYLE_LABELS,
    STRIP_STYLES,
    STRIP_WIDTH_PRESETS_IN,
    GridLayer,
    GridSpec,
    QuiltDocument,
    StripStyle,
)
from gracie_blue.ui.theme import resolve_parent_palette

GRID_TYPE_LABELS: tuple[tuple[str, str], ...] = (
    ("Square Grid", "square"),
    ("On-Point (45°)", "on_point"),
    ("Modular / Mixed-Size Blocks", "modular"),
    ("Hexagon (EPP)", "hex"),
    ("Diamond", "diamond"),
    ("Triangle (Pyramids)", "triangle"),
    ("Double Wedding Ring", "wedding_ring"),
    ("Clamshell (Curved)", "clamshell"),
    ("Apple Core (Curved)", "apple_core"),
    ("Tumbler (Trapezoid)", "tumbler"),
    ("Strip Quilt (Jelly Roll / Bargello)", "strip"),
)


NEW_QUILT_SIZE_PRESETS: tuple[tuple[str, tuple[float, float] | None], ...] = (
    ("Custom Size", None),
    ('Mini / Wall (24" × 24")', (24.0, 24.0)),
    ('Baby (36" × 48")', (36.0, 48.0)),
    ('Crib (45" × 60")', (45.0, 60.0)),
    ('Lap / Throw (60" × 72")', (60.0, 72.0)),
    ('Twin (70" × 90")', (70.0, 90.0)),
    ('Queen (90" × 100")', (90.0, 100.0)),
    ('King (108" × 108")', (108.0, 108.0)),
)


def create_new_quilt_document(
    *,
    name: str = "Untitled Quilt",
    cols: int = 4,
    rows: int = 4,
    cell_width_in: float = 12.0,
    cell_height_in: float = 12.0,
    grid_type: str = "square",
    quilt_width_in: float | None = None,
    quilt_height_in: float | None = None,
    snap_blocks_together: bool = True,
    snap_increment_in: float = 1.0,
    orientation: str = "default",
    strip_style: StripStyle = "jelly_roll",
    strip_width_in: float = 2.0,
    strip_segment_length_in: float = 10.0,
    strip_symmetry_mode: str = "none",
) -> QuiltDocument:
    """Create a fresh QuiltDocument with a single GridLayer of the chosen GridGeometry."""
    width_in = max(
        1.0,
        float(quilt_width_in) if quilt_width_in is not None else cols * cell_width_in,
    )
    height_in = max(
        1.0,
        float(quilt_height_in) if quilt_height_in is not None else rows * cell_height_in,
    )
    is_non_square = grid_type != "square"
    eff_cols = max(1, int(cols))
    eff_rows = max(1, int(rows))
    if is_non_square and quilt_width_in is not None and quilt_height_in is not None:
        eff_cols = max(1, int(round(width_in / max(0.5, cell_width_in))))
        eff_rows = max(1, int(round(height_in / max(0.5, cell_height_in))))
    spec = GridSpec(
        grid_type=grid_type,
        cols=eff_cols,
        rows=eff_rows,
        cell_width_in=cell_width_in,
        cell_height_in=cell_height_in,
        origin_x_in=0.0,
        origin_y_in=0.0,
        clip_width_in=width_in if is_non_square else None,
        clip_height_in=height_in if is_non_square else None,
        snap_blocks_together=snap_blocks_together,
        snap_increment_in=max(0.25, float(snap_increment_in)),
        orientation=orientation,
        strip_style=strip_style,
        strip_width_in=strip_width_in,
        strip_segment_length_in=strip_segment_length_in,
        strip_symmetry_mode=strip_symmetry_mode,
    )
    bounds = grid_bounds_in(spec)
    grid_layer = GridLayer(
        id="layer_1",
        name="Main Grid",
        grid_spec=spec,
    )
    return QuiltDocument(
        name=name.strip() or "Untitled Quilt",
        width_in=max(1.0, bounds.width),
        height_in=max(1.0, bounds.height),
        display_units="in",
        seam_allowance_in=0.25,
        layers=[grid_layer],
    )


class NewQuiltDialog(QDialog):
    """Quilt-size-first dialog for configuring a new quilt with any supported GridGeometry."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        initial_grid_type: str = "square",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("New Quilt")
        self.setMinimumWidth(460)
        self._syncing: bool = False

        # --- Section 1: Quilt Size (always primary & editable for every layout) ---
        size_group = QGroupBox("Quilt Size")
        size_form = QFormLayout(size_group)
        size_form.setSpacing(8)

        self.name_edit = QLineEdit("Untitled Quilt")
        self.name_edit.setPlaceholderText("e.g. Starburst Throw")

        self.size_preset_combo = QComboBox()
        for label, dims in NEW_QUILT_SIZE_PRESETS:
            self.size_preset_combo.addItem(label, dims)
        self.size_preset_combo.setToolTip(
            "Choose a standard quilt size or enter any custom width and height below"
        )

        self.quilt_width_spin = QDoubleSpinBox()
        self.quilt_width_spin.setRange(4.0, 160.0)
        self.quilt_width_spin.setDecimals(2)
        self.quilt_width_spin.setSingleStep(1.0)
        self.quilt_width_spin.setSuffix(" in")
        self.quilt_width_spin.setValue(48.0)
        self.quilt_width_spin.setToolTip("Finished quilt width in inches")

        self.quilt_height_spin = QDoubleSpinBox()
        self.quilt_height_spin.setRange(4.0, 160.0)
        self.quilt_height_spin.setDecimals(2)
        self.quilt_height_spin.setSingleStep(1.0)
        self.quilt_height_spin.setSuffix(" in")
        self.quilt_height_spin.setValue(48.0)
        self.quilt_height_spin.setToolTip("Finished quilt height in inches")

        dims_row = QWidget()
        dims_lay = QHBoxLayout(dims_row)
        dims_lay.setContentsMargins(0, 0, 0, 0)
        dims_lay.setSpacing(6)
        dims_lay.addWidget(self.quilt_width_spin, 1)
        dims_lay.addWidget(QLabel("×"))
        dims_lay.addWidget(self.quilt_height_spin, 1)

        size_form.addRow("Quilt Name:", self.name_edit)
        size_form.addRow("Size Preset:", self.size_preset_combo)
        size_form.addRow("Dimensions (W × H):", dims_row)

        # --- Section 2: Layout Geometry (adapts to show only relevant controls) ---
        layout_group = QGroupBox("Layout Geometry")
        layout_vbox = QVBoxLayout(layout_group)
        layout_vbox.setSpacing(8)

        mode_form = QFormLayout()
        mode_form.setContentsMargins(0, 0, 0, 0)
        self.grid_type_combo = QComboBox()
        self.grid_type_combo.addItem("Modular / Multi-Size Blocks (Recommended)", "modular")
        for label, gtype in GRID_TYPE_LABELS:
            if gtype == "modular":
                continue
            display = "Square Grid (Classic Sashing)" if gtype == "square" else label
            self.grid_type_combo.addItem(display, gtype)
        init_idx = self.grid_type_combo.findData(initial_grid_type)
        if init_idx >= 0:
            self.grid_type_combo.setCurrentIndex(init_idx)
        mode_form.addRow("Layout Mode:", self.grid_type_combo)
        layout_vbox.addLayout(mode_form)

        # 2a. Modular options container
        self._modular_container = QWidget()
        mod_form = QFormLayout(self._modular_container)
        mod_form.setContentsMargins(0, 0, 0, 0)
        mod_form.setSpacing(6)
        self.snap_together_check = QCheckBox("Snap blocks together seam-to-seam")
        self.snap_together_check.setChecked(True)
        self.snap_increment_combo = QComboBox()
        for inc_label, inc_val in (
            ('1/4" (0.25 in)', 0.25),
            ('1/2" (0.50 in)', 0.5),
            ('1" (1.00 in)', 1.0),
            ('2" (2.00 in)', 2.0),
        ):
            self.snap_increment_combo.addItem(inc_label, inc_val)
        self.snap_increment_combo.setCurrentIndex(2)  # 1.0 in default
        mod_hint = QLabel(
            "Place square, rectangular, or polygon blocks of any size anywhere inside your "
            "quilt canvas, or fill rows, columns, and regions in one click."
        )
        pal = resolve_parent_palette(parent)
        mod_hint.setWordWrap(True)
        mod_hint.setProperty("role", "muted")
        mod_hint.setStyleSheet(f"color: {pal.text_secondary}; font-size: 11px;")
        mod_form.addRow("", self.snap_together_check)
        mod_form.addRow("Snap Increment:", self.snap_increment_combo)
        mod_form.addRow(mod_hint)
        layout_vbox.addWidget(self._modular_container)

        # 2b. Grid / Piece sizing container (shared spins for Square & Tessellations)
        self._grid_container = QWidget()
        grid_form = QFormLayout(self._grid_container)
        grid_form.setContentsMargins(0, 0, 0, 0)
        grid_form.setSpacing(6)
        self._grid_form = grid_form

        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 50)
        self.cols_spin.setValue(4)
        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 50)
        self.rows_spin.setValue(4)

        self._cols_rows_row = QWidget()
        cr_lay = QHBoxLayout(self._cols_rows_row)
        cr_lay.setContentsMargins(0, 0, 0, 0)
        cr_lay.setSpacing(6)
        cr_lay.addWidget(self.cols_spin, 1)
        cr_lay.addWidget(QLabel("×"))
        cr_lay.addWidget(self.rows_spin, 1)
        self._cols_rows_label = QLabel("Grid (Cols × Rows):")
        grid_form.addRow(self._cols_rows_label, self._cols_rows_row)

        self.cell_width_spin = QDoubleSpinBox()
        self.cell_width_spin.setRange(1.0, 48.0)
        self.cell_width_spin.setDecimals(2)
        self.cell_width_spin.setSingleStep(0.5)
        self.cell_width_spin.setSuffix(" in")
        self.cell_width_spin.setValue(12.0)

        self.cell_height_spin = QDoubleSpinBox()
        self.cell_height_spin.setRange(1.0, 48.0)
        self.cell_height_spin.setDecimals(2)
        self.cell_height_spin.setSingleStep(0.5)
        self.cell_height_spin.setSuffix(" in")
        self.cell_height_spin.setValue(12.0)

        self._cell_x_label = QLabel("×")
        self.square_cells_check = QCheckBox("Square")
        self.square_cells_check.setChecked(True)
        self.square_cells_check.setToolTip("Keep block width and height equal")

        self.exact_60_check = QCheckBox("Exact 60°")
        self.exact_60_check.setChecked(True)
        self.exact_60_check.setToolTip(
            "Automatically calculate exact 60° equilateral height from piece width"
        )

        cell_row = QWidget()
        cell_lay = QHBoxLayout(cell_row)
        cell_lay.setContentsMargins(0, 0, 0, 0)
        cell_lay.setSpacing(6)
        cell_lay.addWidget(self.cell_width_spin, 1)
        cell_lay.addWidget(self._cell_x_label)
        cell_lay.addWidget(self.cell_height_spin, 1)
        cell_lay.addWidget(self.square_cells_check)
        cell_lay.addWidget(self.exact_60_check)
        self._cell_size_label = QLabel("Block Size:")
        grid_form.addRow(self._cell_size_label, cell_row)

        self.orientation_combo = QComboBox()
        self.orientation_combo.setToolTip(
            "Choose tessellation orientation (Pointy-Top / Flat-Top for Hexagons; "
            "Horizontal / Vertical rows for Triangles)"
        )
        self._orientation_label = QLabel("Orientation:")
        grid_form.addRow(self._orientation_label, self.orientation_combo)

        self.lock_quilt_size_check = QCheckBox(
            "Keep quilt dimensions fixed when changing columns or rows"
        )
        self.lock_quilt_size_check.setChecked(False)
        self.lock_quilt_size_check.setToolTip(
            "When checked, changing columns/rows resizes blocks to preserve exact quilt W × H. "
            "When unchecked, changing columns/rows or block size updates quilt W × H."
        )
        grid_form.addRow("", self.lock_quilt_size_check)

        self._tess_hint_label = QLabel()
        self._tess_hint_label.setWordWrap(True)
        self._tess_hint_label.setProperty("role", "muted")
        self._tess_hint_label.setStyleSheet(f"color: {pal.text_secondary}; font-size: 11px;")
        grid_form.addRow(self._tess_hint_label)
        layout_vbox.addWidget(self._grid_container)

        # 2c. Strip quilt sizing container
        self._strip_container = QWidget()
        strip_form = QFormLayout(self._strip_container)
        strip_form.setContentsMargins(0, 0, 0, 0)
        strip_form.setSpacing(6)

        self.strip_style_combo = QComboBox()
        for style in STRIP_STYLES:
            self.strip_style_combo.addItem(STRIP_STYLE_LABELS[style], style)

        self.strip_orientation_combo = QComboBox()
        self.strip_orientation_combo.addItem("Horizontal Strips (Rows)", "horizontal")
        self.strip_orientation_combo.addItem("Vertical Strips (Columns)", "vertical")

        self.strip_width_preset_combo = QComboBox()
        self.strip_width_preset_combo.addItem("Custom Strip Width", None)
        for label, _cut_w, fin_w in STRIP_WIDTH_PRESETS_IN:
            self.strip_width_preset_combo.addItem(label, fin_w)

        self.strip_width_spin = QDoubleSpinBox()
        self.strip_width_spin.setRange(0.5, 18.0)
        self.strip_width_spin.setDecimals(2)
        self.strip_width_spin.setSingleStep(0.25)
        self.strip_width_spin.setSuffix(" in")
        self.strip_width_spin.setValue(2.0)
        self.strip_width_spin.setToolTip(
            "Finished strip width in inches (excluding seam allowance)"
        )
        self._strip_cut_hint = QLabel('Cut: 2.5" (with 1/4" SA)')
        self._strip_cut_hint.setProperty("role", "muted")
        self._strip_cut_hint.setStyleSheet(f"color: {pal.text_secondary}; font-size: 11px;")

        strip_w_row = QWidget()
        strip_w_lay = QHBoxLayout(strip_w_row)
        strip_w_lay.setContentsMargins(0, 0, 0, 0)
        strip_w_lay.setSpacing(6)
        strip_w_lay.addWidget(self.strip_width_spin, 1)
        strip_w_lay.addWidget(self._strip_cut_hint)

        self.strip_seg_length_spin = QDoubleSpinBox()
        self.strip_seg_length_spin.setRange(0.5, 48.0)
        self.strip_seg_length_spin.setDecimals(2)
        self.strip_seg_length_spin.setSingleStep(0.5)
        self.strip_seg_length_spin.setSuffix(" in")
        self.strip_seg_length_spin.setValue(12.0)
        self.strip_seg_length_spin.setToolTip(
            "Default finished segment length for brick, bargello, and rail fence strips"
        )

        strip_form.addRow("Strip Style:", self.strip_style_combo)
        strip_form.addRow("Strip Direction:", self.strip_orientation_combo)
        strip_form.addRow("Precut Preset:", self.strip_width_preset_combo)
        strip_form.addRow("Finished Width:", strip_w_row)
        strip_form.addRow("Segment Length:", self.strip_seg_length_spin)
        self.strip_width_preset_combo.setCurrentIndex(1)
        layout_vbox.addWidget(self._strip_container)

        # --- Live Summary ---
        self.size_preview = QLabel()
        self.size_preview.setWordWrap(True)
        self.size_preview.setStyleSheet("font-weight: 600; padding: 4px 2px;")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(size_group)
        layout.addWidget(layout_group)
        layout.addWidget(self.size_preview)
        layout.addWidget(buttons)

        # Connect signals cleanly
        self.size_preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        self.quilt_width_spin.valueChanged.connect(self._on_quilt_dims_changed)
        self.quilt_height_spin.valueChanged.connect(self._on_quilt_dims_changed)
        self.grid_type_combo.currentIndexChanged.connect(self._on_grid_type_changed)
        self.cols_spin.valueChanged.connect(self._on_cols_rows_changed)
        self.rows_spin.valueChanged.connect(self._on_cols_rows_changed)
        self.cell_width_spin.valueChanged.connect(self._on_cell_width_changed)
        self.cell_height_spin.valueChanged.connect(self._on_cell_height_changed)
        self.square_cells_check.toggled.connect(self._on_square_cells_toggled)
        self.exact_60_check.toggled.connect(self._on_exact_60_toggled)
        self.orientation_combo.currentIndexChanged.connect(self._update_size_preview)
        self.snap_together_check.toggled.connect(self._update_size_preview)
        self.snap_increment_combo.currentIndexChanged.connect(self._update_size_preview)
        self.strip_style_combo.currentIndexChanged.connect(self._update_size_preview)
        self.strip_orientation_combo.currentIndexChanged.connect(self._update_size_preview)
        self.strip_width_preset_combo.currentIndexChanged.connect(self._on_strip_preset_changed)
        self.strip_width_spin.valueChanged.connect(self._on_strip_width_changed)
        self.strip_seg_length_spin.valueChanged.connect(self._update_size_preview)

        self._on_grid_type_changed()

    def _current_grid_type(self) -> str:
        return str(self.grid_type_combo.currentData() or "square")

    @staticmethod
    def _exact_60_height(gtype: str, width_in: float) -> float:
        if gtype == "triangle":
            return max(1.0, min(48.0, round(width_in * math.sqrt(3.0) / 2.0, 2)))
        if gtype == "diamond":
            return max(1.0, min(48.0, round(width_in * math.sqrt(3.0), 2)))
        return width_in

    def _sync_preset_combo_to_dims(self) -> None:
        w = self.quilt_width_spin.value()
        h = self.quilt_height_spin.value()
        match_idx = 0
        for idx in range(1, self.size_preset_combo.count()):
            dims = self.size_preset_combo.itemData(idx)
            if isinstance(dims, tuple) and len(dims) == 2:
                if abs(dims[0] - w) < 0.05 and abs(dims[1] - h) < 0.05:
                    match_idx = idx
                    break
        self.size_preset_combo.blockSignals(True)
        self.size_preset_combo.setCurrentIndex(match_idx)
        self.size_preset_combo.blockSignals(False)

    def _fit_square_grid_to_quilt_dims(self) -> None:
        """Adjust SquareGrid cols/rows (and block size if non-multiple) to match quilt W × H."""
        qw = self.quilt_width_spin.value()
        qh = self.quilt_height_spin.value()
        cw = max(1.0, self.cell_width_spin.value())
        ch = max(1.0, self.cell_height_spin.value())

        cols = max(1, min(50, int(round(qw / cw))))
        rows = max(1, min(50, int(round(qh / ch))))
        new_cw = max(1.0, min(48.0, round(qw / cols, 2)))
        new_ch = max(1.0, min(48.0, round(qh / rows, 2)))

        self.cols_spin.setValue(cols)
        self.rows_spin.setValue(rows)
        self.cell_width_spin.setValue(new_cw)
        self.cell_height_spin.setValue(new_ch)
        if abs(new_cw - new_ch) > 0.02:
            self.square_cells_check.setChecked(False)

    def _on_preset_changed(self) -> None:
        if self._syncing:
            return
        dims = self.size_preset_combo.currentData()
        if not isinstance(dims, tuple) or len(dims) != 2:
            return
        self._syncing = True
        try:
            self.quilt_width_spin.setValue(float(dims[0]))
            self.quilt_height_spin.setValue(float(dims[1]))
            if self._current_grid_type() == "square":
                self._fit_square_grid_to_quilt_dims()
        finally:
            self._syncing = False
        self._update_size_preview()

    def _on_quilt_dims_changed(self) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self._sync_preset_combo_to_dims()
            if self._current_grid_type() == "square":
                self._fit_square_grid_to_quilt_dims()
        finally:
            self._syncing = False
        self._update_size_preview()

    def _on_cols_rows_changed(self) -> None:
        if self._syncing or self._current_grid_type() != "square":
            return
        self._syncing = True
        try:
            cols = self.cols_spin.value()
            rows = self.rows_spin.value()
            if self.lock_quilt_size_check.isChecked():
                qw = self.quilt_width_spin.value()
                qh = self.quilt_height_spin.value()
                new_cw = max(1.0, min(48.0, round(qw / cols, 2)))
                new_ch = max(1.0, min(48.0, round(qh / rows, 2)))
                self.cell_width_spin.setValue(new_cw)
                self.cell_height_spin.setValue(new_ch)
                if abs(new_cw - new_ch) > 0.02:
                    self.square_cells_check.setChecked(False)
            else:
                self.quilt_width_spin.setValue(
                    max(4.0, min(160.0, cols * self.cell_width_spin.value()))
                )
                self.quilt_height_spin.setValue(
                    max(4.0, min(160.0, rows * self.cell_height_spin.value()))
                )
                self._sync_preset_combo_to_dims()
        finally:
            self._syncing = False
        self._update_size_preview()

    def _on_cell_width_changed(self) -> None:
        if self._syncing:
            return
        gtype = self._current_grid_type()
        self._syncing = True
        try:
            cw = self.cell_width_spin.value()
            if gtype == "square":
                if self.square_cells_check.isChecked():
                    self.cell_height_spin.setValue(cw)
                if self.lock_quilt_size_check.isChecked():
                    qw = self.quilt_width_spin.value()
                    self.cols_spin.setValue(max(1, min(50, int(round(qw / max(1.0, cw))))))
                    if self.square_cells_check.isChecked():
                        qh = self.quilt_height_spin.value()
                        self.rows_spin.setValue(max(1, min(50, int(round(qh / max(1.0, cw))))))
                else:
                    self.quilt_width_spin.setValue(
                        max(4.0, min(160.0, self.cols_spin.value() * cw))
                    )
                    if self.square_cells_check.isChecked():
                        self.quilt_height_spin.setValue(
                            max(4.0, min(160.0, self.rows_spin.value() * cw))
                        )
                    self._sync_preset_combo_to_dims()
            elif gtype in ("triangle", "diamond") and self.exact_60_check.isChecked():
                self.cell_height_spin.setValue(self._exact_60_height(gtype, cw))
        finally:
            self._syncing = False
        self._update_size_preview()

    def _on_cell_height_changed(self) -> None:
        if self._syncing:
            return
        gtype = self._current_grid_type()
        self._syncing = True
        try:
            ch = self.cell_height_spin.value()
            if gtype == "square":
                if abs(ch - self.cell_width_spin.value()) > 0.02:
                    self.square_cells_check.setChecked(False)
                if self.lock_quilt_size_check.isChecked():
                    qh = self.quilt_height_spin.value()
                    self.rows_spin.setValue(max(1, min(50, int(round(qh / max(1.0, ch))))))
                else:
                    self.quilt_height_spin.setValue(
                        max(4.0, min(160.0, self.rows_spin.value() * ch))
                    )
                    self._sync_preset_combo_to_dims()
            elif gtype in ("triangle", "diamond"):
                expected = self._exact_60_height(gtype, self.cell_width_spin.value())
                if abs(ch - expected) > 0.05:
                    self.exact_60_check.setChecked(False)
        finally:
            self._syncing = False
        self._update_size_preview()

    def _on_square_cells_toggled(self, checked: bool) -> None:
        if self._syncing or not checked or self._current_grid_type() != "square":
            return
        self._on_cell_width_changed()

    def _on_exact_60_toggled(self, checked: bool) -> None:
        if self._syncing or not checked:
            return
        gtype = self._current_grid_type()
        if gtype in ("triangle", "diamond"):
            self._syncing = True
            try:
                self.cell_height_spin.setValue(
                    self._exact_60_height(gtype, self.cell_width_spin.value())
                )
            finally:
                self._syncing = False
            self._update_size_preview()

    def _on_strip_preset_changed(self) -> None:
        if self._syncing:
            return
        fin_w = self.strip_width_preset_combo.currentData()
        if isinstance(fin_w, (int, float)):
            self._syncing = True
            try:
                self.strip_width_spin.setValue(float(fin_w))
            finally:
                self._syncing = False
        self._sync_strip_cut_hint()
        self._update_size_preview()

    def _on_strip_width_changed(self) -> None:
        if not self._syncing:
            val = self.strip_width_spin.value()
            match_idx = 0
            for idx in range(1, self.strip_width_preset_combo.count()):
                pdata = self.strip_width_preset_combo.itemData(idx)
                if isinstance(pdata, (int, float)) and abs(float(pdata) - val) < 0.02:
                    match_idx = idx
                    break
            self._syncing = True
            try:
                self.strip_width_preset_combo.setCurrentIndex(match_idx)
            finally:
                self._syncing = False
        self._sync_strip_cut_hint()
        self._update_size_preview()

    def _sync_strip_cut_hint(self) -> None:
        cut_w = self.strip_width_spin.value() + 0.5
        self._strip_cut_hint.setText(f'Cut: {cut_w:g}" (with 1/4" SA)')

    def _on_grid_type_changed(self) -> None:
        gtype = self._current_grid_type()
        is_modular = gtype == "modular"
        is_strip = gtype == "strip"
        is_square = gtype == "square"
        is_tri_or_dia = gtype in ("triangle", "diamond")
        uses_height = is_square or is_tri_or_dia or gtype == "tumbler"

        self._modular_container.setVisible(is_modular)
        self._grid_container.setVisible(not is_modular and not is_strip)
        self._strip_container.setVisible(is_strip)

        self._cols_rows_label.setVisible(is_square)
        self._cols_rows_row.setVisible(is_square)
        self.lock_quilt_size_check.setVisible(is_square)
        self.square_cells_check.setVisible(is_square)

        self._cell_x_label.setVisible(uses_height)
        self.cell_height_spin.setVisible(uses_height)
        self.cell_height_spin.setEnabled(uses_height)
        self.exact_60_check.setVisible(is_tri_or_dia)
        self._tess_hint_label.setVisible(not is_modular and not is_square)

        has_orient = gtype in ("hex", "triangle")
        self._orientation_label.setVisible(has_orient)
        self.orientation_combo.setVisible(has_orient)
        if has_orient:
            prev_orient = str(self.orientation_combo.currentData() or "default")
            self.orientation_combo.blockSignals(True)
            self.orientation_combo.clear()
            if gtype == "hex":
                self.orientation_combo.addItem("Pointy-Top (Vertical Columns)", "pointy")
                self.orientation_combo.addItem("Flat-Top (Horizontal Rows)", "flat")
            else:
                self.orientation_combo.addItem("Horizontal Rows (Up / Down)", "horizontal")
                self.orientation_combo.addItem("Vertical Columns (Left / Right)", "vertical")
            o_idx = self.orientation_combo.findData(prev_orient)
            self.orientation_combo.setCurrentIndex(o_idx if o_idx >= 0 else 0)
            self.orientation_combo.blockSignals(False)

        if is_square:
            self._cell_size_label.setText("Block Size:")
            self._syncing = True
            try:
                self._fit_square_grid_to_quilt_dims()
            finally:
                self._syncing = False
        elif gtype == "hex":
            self._cell_size_label.setText("Hex Width:")
            self._tess_hint_label.setText(
                "Flat-to-flat hexagon width. Cells automatically tile across your full "
                "quilt dimensions with edges trimmed cleanly."
            )
        elif gtype == "on_point":
            self._cell_size_label.setText("Block Size:")
            self._tess_hint_label.setText(
                "Finished block size rotated 45° on point. Side and corner setting triangles "
                "are automatically clipped to your quilt dimensions."
            )
        elif gtype == "wedding_ring":
            self._cell_size_label.setText("Ring Spacing:")
            self._tess_hint_label.setText(
                "Center-to-center ring repeat size. Interlocking arcs, melons, and centers "
                "tile across your full quilt dimensions."
            )
        elif gtype == "clamshell":
            self._cell_size_label.setText("Shell Width:")
            self._tess_hint_label.setText(
                "Curved clamshell diameter (2R). Interlocking scalloped shells tile seamlessly "
                "across your full quilt dimensions."
            )
        elif gtype == "apple_core":
            self._cell_size_label.setText("Core Size:")
            self._tess_hint_label.setText(
                "Periodic repeat of each interlocking Apple Core unit (same template rotated "
                "90° on alternating cells)."
            )
        elif gtype == "tumbler":
            self._cell_size_label.setText("Tumbler Size:")
            self._tess_hint_label.setText(
                "Average width × height of each trapezoid tumbler (alternating upright and "
                "inverted across every row)."
            )
        elif gtype == "triangle":
            self._cell_size_label.setText("Triangle Size:")
            self.exact_60_check.setText("60° Equilateral")
            self._tess_hint_label.setText(
                "Base width × height of each pyramid triangle. Uncheck 60° Equilateral for "
                "custom tall or wide triangles."
            )
            if self.exact_60_check.isChecked():
                self._syncing = True
                try:
                    self.cell_height_spin.setValue(
                        self._exact_60_height(gtype, self.cell_width_spin.value())
                    )
                finally:
                    self._syncing = False
        elif gtype == "diamond":
            self._cell_size_label.setText("Diamond Size:")
            self.exact_60_check.setText("60° Diamond")
            self._tess_hint_label.setText(
                "Horizontal × vertical diagonal of each diamond. Uncheck 60° Diamond for "
                "custom diamond proportions."
            )
            if self.exact_60_check.isChecked():
                self._syncing = True
                try:
                    self.cell_height_spin.setValue(
                        self._exact_60_height(gtype, self.cell_width_spin.value())
                    )
                finally:
                    self._syncing = False

        self._update_size_preview()
        self.adjustSize()

    def _update_size_preview(self) -> None:
        gtype = self._current_grid_type()
        qw = self.quilt_width_spin.value()
        qh = self.quilt_height_spin.value()
        cw = self.cell_width_spin.value()
        ch = self.cell_height_spin.value()

        if gtype == "modular":
            inc = float(self.snap_increment_combo.currentData() or 1.0)
            snap_note = f'seam snap + {inc:g}" grid' if self.snap_together_check.isChecked() else (
                f'{inc:g}" snap grid'
            )
            self.size_preview.setText(
                f'Finished Quilt: {qw:g}" × {qh:g}"  •  Modular ({snap_note})'
            )
        elif gtype == "square":
            cols = self.cols_spin.value()
            rows = self.rows_spin.value()
            actual_w = cols * cw
            actual_h = rows * ch
            self.size_preview.setText(
                f'Finished Quilt: {actual_w:g}" × {actual_h:g}"  •  '
                f'{cols} × {rows} blocks @ {cw:g}" × {ch:g}"'
            )
        elif gtype == "strip":
            style_key = str(self.strip_style_combo.currentData() or "jelly_roll")
            style_lbl = STRIP_STYLE_LABELS.get(style_key, "Strip Quilt")  # type: ignore[arg-type]
            sw = self.strip_width_spin.value()
            self.size_preview.setText(
                f'Finished Quilt: {qw:g}" × {qh:g}"  •  {style_lbl} '
                f'({sw:g}" fin / {sw + 0.5:g}" cut)'
            )
        elif gtype in ("triangle", "diamond", "tumbler"):
            label = {
                "triangle": "60° Triangle",
                "diamond": "Diamond",
                "tumbler": "Tumbler",
            }[gtype]
            self.size_preview.setText(
                f'Finished Quilt: {qw:g}" × {qh:g}"  •  {label} cells @ {cw:g}" × {ch:g}"'
            )
        else:
            unit_lbl = {
                "hex": f'{cw:g}" hexagons',
                "on_point": f'{cw:g}" on-point blocks',
                "wedding_ring": f'{cw:g}" wedding rings',
                "clamshell": f'{cw:g}" clamshells',
                "apple_core": f'{cw:g}" apple cores',
            }.get(gtype, f'{cw:g}" cells')
            self.size_preview.setText(f'Finished Quilt: {qw:g}" × {qh:g}"  •  {unit_lbl}')

    def build_document(self) -> QuiltDocument:
        gtype = self._current_grid_type()
        qw = self.quilt_width_spin.value()
        qh = self.quilt_height_spin.value()
        cw = self.cell_width_spin.value()
        ch = self.cell_height_spin.value()
        if gtype == "square":
            return create_new_quilt_document(
                name=self.name_edit.text(),
                cols=self.cols_spin.value(),
                rows=self.rows_spin.value(),
                cell_width_in=cw,
                cell_height_in=ch,
                grid_type="square",
            )
        if gtype == "strip":
            return create_new_quilt_document(
                name=self.name_edit.text(),
                grid_type="strip",
                quilt_width_in=qw,
                quilt_height_in=qh,
                orientation=str(self.strip_orientation_combo.currentData() or "horizontal"),
                strip_style=str(self.strip_style_combo.currentData() or "jelly_roll"),  # type: ignore[arg-type]
                strip_width_in=self.strip_width_spin.value(),
                strip_segment_length_in=self.strip_seg_length_spin.value(),
            )
        snap_inc = float(self.snap_increment_combo.currentData() or 1.0)
        orient = (
            str(self.orientation_combo.currentData() or "default")
            if gtype in ("hex", "triangle")
            else "default"
        )
        return create_new_quilt_document(
            name=self.name_edit.text(),
            cols=max(1, int(round(qw / max(0.5, cw)))),
            rows=max(1, int(round(qh / max(0.5, ch)))),
            cell_width_in=cw,
            cell_height_in=ch if gtype in ("triangle", "diamond", "tumbler") else cw,
            grid_type=gtype,
            quilt_width_in=qw,
            quilt_height_in=qh,
            snap_blocks_together=self.snap_together_check.isChecked(),
            snap_increment_in=snap_inc,
            orientation=orient,
        )
