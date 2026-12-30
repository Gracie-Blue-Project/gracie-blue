from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QWidget,
)

from gracie_blue.geometry import APPLIQUE_SHAPE_LABELS
from gracie_blue.operations import RecolorScope
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.tool_options.common import (
    FreeformDrawMode,
    RotateClickAction,
    _BoundedComboBox,
)


class ToolOptionsPagesMixin:
    """Stacked option-page builders for ToolOptionsBar."""

    # ------------------------------------------------------------------
    # Tool option pages
    # ------------------------------------------------------------------

    def _build_place_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.place_block_label = QLabel("Block:")
        self.place_block_combo = _BoundedComboBox()
        self.place_block_combo.setMinimumWidth(135)
        self.place_block_combo.setToolTip("Choose the block template to place when clicking cells")
        self.place_block_combo.currentIndexChanged.connect(self._on_place_block_combo_changed)

        # Live Place-Block slot swatch recipe + Cycle + auto-detected Quilt Variants
        self.place_colors_label = QLabel("Colors:")
        self.place_slot_buttons: list[QPushButton] = []
        for _idx in range(6):
            sbtn = QPushButton("")
            sbtn.setProperty("iconOnly", True)
            sbtn.setFixedSize(26, 26)
            sbtn.setMinimumSize(26, 26)
            sbtn.setIconSize(QSize(18, 18))
            sbtn.setVisible(False)
            sbtn.clicked.connect(
                lambda _c=False, b=sbtn: self._on_place_slot_button_clicked(b)
            )
            self.place_slot_buttons.append(sbtn)

        self.place_more_slots_button = QPushButton("+0 ▾")
        self.place_more_slots_button.setProperty("compact", True)
        self.place_more_slots_button.setToolTip(
            "Edit additional color slots beyond the first 6"
        )
        self.place_more_slots_button.setVisible(False)

        self.place_cycle_slots_button = self._make_icon_button(
            "Cycle / Invert Slot Colors — rotate slot fabrics (1→2→3) for alternating blocks"
        )
        self.place_cycle_slots_button.setFixedSize(24, 26)
        self.place_cycle_slots_button.setVisible(False)
        self.place_cycle_slots_button.clicked.connect(self.place_cycle_slots_requested.emit)

        self.place_variants_combo = _BoundedComboBox()
        self.place_variants_combo.setMinimumWidth(145)
        self.place_variants_combo.setMaximumWidth(215)
        self.place_variants_combo.setIconSize(QSize(20, 20))
        self.place_variants_combo.setToolTip(
            "Color variations of this block already used on your quilt — pick one to stamp copies"
        )
        self.place_variants_combo.setVisible(False)
        self.place_variants_combo.currentIndexChanged.connect(
            self._on_place_variant_combo_changed
        )

        self.place_rot_label = QLabel("Rot:")
        self.place_rotation_combo = QComboBox()
        self.place_rotation_combo.setToolTip("Initial clockwise rotation for newly placed blocks")
        for deg in (0, 90, 180, 270):
            self.place_rotation_combo.addItem(f"{deg}°", deg)

        self.place_flip_h_check = QCheckBox("Flip H")
        self.place_flip_h_check.setToolTip("Mirror newly placed blocks horizontally")
        self.place_flip_v_check = QCheckBox("Flip V")
        self.place_flip_v_check.setToolTip("Mirror newly placed blocks vertically")
        self.place_symmetry_check = QCheckBox("4-Way Symmetry")
        self.place_symmetry_check.setToolTip(
            "Mirror block placement across horizontal and vertical quilt axes"
        )

        # FPP suggested-size & override controls (visible when an FPP pattern is active)
        self.place_fpp_use_suggested_check = QCheckBox("Use Suggested")
        self.place_fpp_use_suggested_check.setChecked(True)
        self.place_fpp_use_suggested_check.setToolTip(
            "Place this FPP pattern at its suggested physical dimensions by default "
            "(uncheck or edit W × H to override)"
        )
        self.place_fpp_use_suggested_check.toggled.connect(self._on_fpp_use_suggested_toggled)

        self.place_fpp_w_spin = QDoubleSpinBox()
        self.place_fpp_w_spin.setRange(1.0, 72.0)
        self.place_fpp_w_spin.setDecimals(1)
        self.place_fpp_w_spin.setSingleStep(0.5)
        self.place_fpp_w_spin.setSuffix('"')
        self.place_fpp_w_spin.setValue(12.0)
        self.place_fpp_w_spin.setToolTip("Override width when placing this FPP pattern in the grid")
        self.place_fpp_w_spin.valueChanged.connect(self._on_fpp_override_spin_changed)

        self.place_fpp_x_label = QLabel("×")
        self.place_fpp_h_spin = QDoubleSpinBox()
        self.place_fpp_h_spin.setRange(1.0, 72.0)
        self.place_fpp_h_spin.setDecimals(1)
        self.place_fpp_h_spin.setSingleStep(0.5)
        self.place_fpp_h_spin.setSuffix('"')
        self.place_fpp_h_spin.setValue(12.0)
        self.place_fpp_h_spin.setToolTip(
            "Override height when placing this FPP pattern in the grid"
        )
        self.place_fpp_h_spin.valueChanged.connect(self._on_fpp_override_spin_changed)

        self.place_fpp_fit_cell_btn = QPushButton("Fit Cell")
        self.place_fpp_fit_cell_btn.setToolTip(
            "Override size to match the grid's cell dimensions instead of the FPP suggested size"
        )
        self.place_fpp_fit_cell_btn.clicked.connect(self._on_fpp_fit_cell_clicked)

        # Modular / Mixed-Size block controls (shown when grid_type == "modular")
        self.modular_size_label = QLabel("Size:")
        self.modular_width_spin = QDoubleSpinBox()
        self.modular_width_spin.setRange(1.0, 72.0)
        self.modular_width_spin.setDecimals(1)
        self.modular_width_spin.setSingleStep(1.0)
        self.modular_width_spin.setSuffix('"')
        self.modular_width_spin.setValue(12.0)
        self.modular_width_spin.setToolTip("Finished width of the next placed block")
        self.modular_width_spin.valueChanged.connect(self._on_modular_size_spin_changed)

        self.modular_x_label = QLabel("×")
        self.modular_height_spin = QDoubleSpinBox()
        self.modular_height_spin.setRange(1.0, 72.0)
        self.modular_height_spin.setDecimals(1)
        self.modular_height_spin.setSingleStep(1.0)
        self.modular_height_spin.setSuffix('"')
        self.modular_height_spin.setValue(12.0)
        self.modular_height_spin.setToolTip("Finished height of the next placed block")
        self.modular_height_spin.valueChanged.connect(self._on_modular_size_spin_changed)

        self.modular_preset_combo = QComboBox()
        self.modular_preset_combo.setToolTip("Quick-pick a common square block size")
        for sz in (4.0, 6.0, 8.0, 10.0, 12.0, 16.0):
            self.modular_preset_combo.addItem(f'{sz:.0f}"', sz)
        self.modular_preset_combo.setCurrentIndex(4)  # 12"
        self.modular_preset_combo.currentIndexChanged.connect(self._on_modular_preset_changed)

        self.modular_snap_check = QCheckBox("Snap Together")
        self.modular_snap_check.setChecked(True)
        self.modular_snap_check.setToolTip(
            "Snap blocks flush seam-to-seam with neighboring blocks and grid increments. "
            "Uncheck for completely free placement."
        )
        self.modular_snap_check.toggled.connect(self._on_modular_snap_ui_changed)

        self.modular_inc_label = QLabel("Snap:")
        self.modular_inc_combo = QComboBox()
        self.modular_inc_combo.setToolTip("Grid snap increment for placement and resizing")
        for inc in (0.5, 1.0, 2.0, 4.0, 6.0):
            self.modular_inc_combo.addItem(f'{inc:g}"', inc)
        self.modular_inc_combo.setCurrentIndex(1)  # 1"
        self.modular_inc_combo.currentIndexChanged.connect(self._on_modular_snap_ui_changed)

        self.modular_fill_button = QPushButton("Fill")
        self.modular_fill_button.setToolTip(
            "Smart Modular Fills — fill the whole quilt, a horizontal row, or a vertical column "
            "using the active block's W × H size"
        )
        mod_fill_menu = QMenu(self.modular_fill_button)
        mod_fill_menu.addAction(
            "Fill Quilt (Uniform)",
            lambda: self.modular_fill_requested.emit("quilt_uniform"),
        )
        mod_fill_menu.addAction(
            "Fill Quilt (Brick Half-Drop)",
            lambda: self.modular_fill_requested.emit("quilt_brick"),
        )
        mod_fill_menu.addAction(
            "Fill Quilt (Alternating Rotate)",
            lambda: self.modular_fill_requested.emit("quilt_alt_rotate"),
        )
        mod_fill_menu.addSeparator()
        mod_fill_menu.addAction(
            "Fill Horizontally (Row Run)",
            lambda: self.modular_fill_requested.emit("row"),
        )
        mod_fill_menu.addAction(
            "Fill Vertically (Column Run)",
            lambda: self.modular_fill_requested.emit("column"),
        )
        mod_fill_menu.addSeparator()
        mod_fill_menu.addAction(
            "Smart Fill Options…",
            lambda: self.modular_fill_requested.emit("options"),
        )
        self.modular_fill_button.setMenu(mod_fill_menu)

        # Fabric-first tessellation controls (shown for hex, diamond, triangle, wedding_ring)
        self.place_fabric_label = QLabel("Fabric:")
        self.place_fabric_combo = _BoundedComboBox()
        self.place_fabric_combo.setMinimumWidth(160)
        self.place_fabric_combo.setToolTip("Choose the fabric swatch to paint onto cells")
        self.place_fabric_combo.currentIndexChanged.connect(self._on_place_fabric_combo_changed)
        self.place_fabric_tip = QLabel("Click or drag across cells to paint fabric")
        self.place_fabric_tip.setProperty("role", "muted")

        self.fill_empty_button = QPushButton("Fill Empty Cells")
        self.fill_empty_button.setToolTip(
            "Place the selected block into every empty cell on the active grid layer"
        )
        self.fill_empty_button.clicked.connect(self.fill_empty_cells_requested.emit)

        layout.addWidget(self.place_block_label)
        layout.addWidget(self.place_block_combo)
        layout.addWidget(self.place_colors_label)
        for sbtn in self.place_slot_buttons:
            layout.addWidget(sbtn)
        layout.addWidget(self.place_more_slots_button)
        layout.addWidget(self.place_cycle_slots_button)
        layout.addWidget(self.place_variants_combo)
        layout.addWidget(self.place_rot_label)
        layout.addWidget(self.place_rotation_combo)
        layout.addWidget(self.place_flip_h_check)
        layout.addWidget(self.place_flip_v_check)
        layout.addWidget(self.place_symmetry_check)
        layout.addWidget(self.place_fpp_use_suggested_check)
        layout.addWidget(self.place_fpp_w_spin)
        layout.addWidget(self.place_fpp_x_label)
        layout.addWidget(self.place_fpp_h_spin)
        layout.addWidget(self.place_fpp_fit_cell_btn)
        layout.addWidget(self.modular_size_label)
        layout.addWidget(self.modular_preset_combo)
        layout.addWidget(self.modular_width_spin)
        layout.addWidget(self.modular_x_label)
        layout.addWidget(self.modular_height_spin)
        layout.addWidget(self.modular_snap_check)
        layout.addWidget(self.modular_inc_label)
        layout.addWidget(self.modular_inc_combo)
        layout.addWidget(self.modular_fill_button)
        layout.addWidget(self.place_fabric_label)
        layout.addWidget(self.place_fabric_combo)
        layout.addWidget(self.fill_empty_button)
        layout.addWidget(self.place_fabric_tip)
        layout.addStretch(1)

        for fw in (
            self.place_fpp_use_suggested_check,
            self.place_fpp_w_spin,
            self.place_fpp_x_label,
            self.place_fpp_h_spin,
            self.place_fpp_fit_cell_btn,
        ):
            fw.setVisible(False)
        for mw in (
            self.modular_size_label,
            self.modular_preset_combo,
            self.modular_width_spin,
            self.modular_x_label,
            self.modular_height_spin,
            self.modular_snap_check,
            self.modular_inc_label,
            self.modular_inc_combo,
            self.modular_fill_button,
        ):
            mw.setVisible(False)
        self.place_fabric_label.setVisible(False)
        self.place_fabric_combo.setVisible(False)
        self.place_fabric_tip.setVisible(False)

        self._tool_pages[CanvasTool.PLACE_BLOCK] = self.stack.addWidget(page)

    def _build_rotate_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.rotate_action_combo = QComboBox()
        for label, action in (
            ("Rotate 90° CW", RotateClickAction.ROTATE_CW),
            ("Rotate 90° CCW", RotateClickAction.ROTATE_CCW),
            ("Flip Horizontal", RotateClickAction.FLIP_H),
            ("Flip Vertical", RotateClickAction.FLIP_V),
        ):
            self.rotate_action_combo.addItem(label, action)

        tip = QLabel("Tip: Right-click always flips; Shift reverses direction")
        tip.setProperty("role", "muted")

        layout.addWidget(QLabel("Click Action:"))
        layout.addWidget(self.rotate_action_combo)
        layout.addWidget(tip)
        layout.addStretch(1)

        self._tool_pages[CanvasTool.ROTATE] = self.stack.addWidget(page)

    def _build_recolor_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel("Scope:"))
        self.scope_button_group = QButtonGroup(self)
        self.scope_button_group.setExclusive(True)
        self.scope_buttons: dict[RecolorScope, QPushButton] = {}
        for label, scope, shortcut in (
            ("Patch", RecolorScope.PATCH, "1"),
            ("Block", RecolorScope.BLOCK, "2"),
            ("Layer", RecolorScope.LAYER, "3"),
            ("All Layers", RecolorScope.ALL_LAYERS, "4"),
        ):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setToolTip(f"Recolor Scope: {label} ({shortcut})")
            btn.clicked.connect(lambda _c=False, s=scope: self._on_scope_btn_clicked(s))
            self.scope_button_group.addButton(btn)
            self.scope_buttons[scope] = btn
            layout.addWidget(btn)
        self.scope_buttons[RecolorScope.PATCH].setChecked(True)

        self.recolor_fabric_combo = _BoundedComboBox()
        self.recolor_fabric_combo.setMinimumWidth(150)
        self.recolor_fabric_combo.setToolTip("Fabric swatch applied when clicking patches")
        self.recolor_fabric_combo.currentIndexChanged.connect(self._on_recolor_fabric_changed)

        self.scrappy_randomize_button = self._make_icon_button(
            "Scrappy Randomize — randomly assign fabrics from a chosen pool across cells"
        )
        self.scrappy_randomize_button.clicked.connect(self.scrappy_randomize_requested.emit)

        self.fussy_cut_mode_check = QCheckBox("Fussy Cut")
        self.fussy_cut_mode_check.setToolTip(
            "Fussy Cut Mode (Shift+F) — click any patch to position, rotate & scale its fabric "
            "print (you can also right-click any patch in Recolor or Select mode)"
        )
        self.fussy_cut_mode_check.toggled.connect(self.fussy_cut_mode_toggled.emit)

        layout.addWidget(QLabel("Fabric:"))
        layout.addWidget(self.recolor_fabric_combo)
        layout.addWidget(self.scrappy_randomize_button)
        layout.addWidget(self.fussy_cut_mode_check)
        layout.addStretch(1)

        self._tool_pages[CanvasTool.RECOLOR] = self.stack.addWidget(page)

    def _build_clear_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.clear_all_cells_button = QPushButton("Clear Layer")
        self.clear_all_cells_button.setToolTip(
            "Remove all placed blocks from every cell on the active grid layer"
        )
        self.clear_all_cells_button.clicked.connect(self.clear_layer_cells_requested.emit)
        tip = QLabel("Click individual cells to remove placed blocks")
        tip.setProperty("role", "muted")

        layout.addWidget(self.clear_all_cells_button)
        layout.addWidget(tip)
        layout.addStretch(1)

        self._tool_pages[CanvasTool.CLEAR_CELL] = self.stack.addWidget(page)

    def _build_select_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.selection_count_label = QLabel("0 cells selected")
        self.selection_count_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.save_selection_button = self._make_icon_button(
            "Save Selection as Block — combine selected grid cells into a reusable library block"
        )
        self.save_selection_button.setEnabled(False)
        self.save_selection_button.clicked.connect(self.save_selection_requested.emit)

        self.copy_selection_button = self._make_icon_button(
            "Copy Selected Cells (Ctrl+C) — copy placed blocks and fabric overrides"
        )
        self.copy_selection_button.setEnabled(False)
        self.copy_selection_button.clicked.connect(self.copy_selection_requested.emit)

        self.paste_selection_button = self._make_icon_button(
            "Paste Cells (Ctrl+V) — paste copied blocks into the active selection"
        )
        self.paste_selection_button.setEnabled(False)
        self.paste_selection_button.clicked.connect(self.paste_selection_requested.emit)

        self.clear_selection_button = self._make_icon_button(
            "Clear Selection (Esc) — deselect all currently highlighted cells or shapes"
        )
        self.clear_selection_button.setEnabled(False)
        self.clear_selection_button.clicked.connect(self.clear_selection_requested.emit)

        self.edit_freeform_nodes_button = QPushButton("Edit Points")
        self.edit_freeform_nodes_button.setCheckable(True)
        self.edit_freeform_nodes_button.setToolTip(
            "Edit Points — drag vertices directly on the quilt (double-click edge to add, "
            "right-click point to delete, Esc to exit)"
        )
        self.edit_freeform_nodes_button.setVisible(False)
        self.edit_freeform_nodes_button.toggled.connect(self._on_edit_nodes_toggled)

        self.duplicate_freeform_button = self._make_icon_button(
            "Duplicate Selected Shape (Ctrl+D)"
        )
        self.duplicate_freeform_button.setVisible(False)
        self.duplicate_freeform_button.clicked.connect(self.duplicate_freeform_requested.emit)

        self.flip_h_freeform_button = self._make_icon_button("Flip Selected Shape Horizontally")
        self.flip_h_freeform_button.setVisible(False)
        self.flip_h_freeform_button.clicked.connect(lambda: self.flip_freeform_requested.emit("h"))

        self.flip_v_freeform_button = self._make_icon_button("Flip Selected Shape Vertically")
        self.flip_v_freeform_button.setVisible(False)
        self.flip_v_freeform_button.clicked.connect(lambda: self.flip_freeform_requested.emit("v"))

        self.forward_freeform_button = self._make_icon_button(
            "Bring Selected Shape Forward in Stacking Order"
        )
        self.forward_freeform_button.setVisible(False)
        self.forward_freeform_button.clicked.connect(
            lambda: self.reorder_freeform_requested.emit("forward")
        )

        self.backward_freeform_button = self._make_icon_button(
            "Send Selected Shape Backward in Stacking Order"
        )
        self.backward_freeform_button.setVisible(False)
        self.backward_freeform_button.clicked.connect(
            lambda: self.reorder_freeform_requested.emit("backward")
        )

        self.center_freeform_button = QPushButton("Center")
        self.center_freeform_button.setToolTip("Center selected shape on the quilt canvas")
        self.center_freeform_button.setVisible(False)
        self.center_freeform_button.clicked.connect(self.center_freeform_requested.emit)

        self.delete_freeform_button = self._make_icon_button(
            "Delete Selected Shape (Del) — remove the selected freeform shape or floating block"
        )
        self.delete_freeform_button.setVisible(False)
        self.delete_freeform_button.clicked.connect(self.delete_freeform_requested.emit)

        self.fill_row_selection_button = QPushButton("Fill Row")
        self.fill_row_selection_button.setToolTip(
            "Extend the selected Modular block horizontally across the row"
        )
        self.fill_row_selection_button.setVisible(False)
        self.fill_row_selection_button.clicked.connect(
            lambda: self.modular_fill_requested.emit("row")
        )

        self.fill_col_selection_button = QPushButton("Fill Col")
        self.fill_col_selection_button.setToolTip(
            "Extend the selected Modular block vertically down the column"
        )
        self.fill_col_selection_button.setVisible(False)
        self.fill_col_selection_button.clicked.connect(
            lambda: self.modular_fill_requested.emit("column")
        )

        self.align_items_button = QPushButton("Align")
        self.align_items_button.setToolTip(
            "Align or evenly distribute 2+ selected Modular blocks or Freeform shapes"
        )
        align_menu = QMenu(self.align_items_button)
        align_menu.addAction("Align Left Edges", lambda: self.align_items_requested.emit("left"))
        align_menu.addAction(
            "Align Centers Horizontally", lambda: self.align_items_requested.emit("center_x")
        )
        align_menu.addAction("Align Right Edges", lambda: self.align_items_requested.emit("right"))
        align_menu.addSeparator()
        align_menu.addAction("Align Top Edges", lambda: self.align_items_requested.emit("top"))
        align_menu.addAction(
            "Align Centers Vertically", lambda: self.align_items_requested.emit("center_y")
        )
        align_menu.addAction(
            "Align Bottom Edges", lambda: self.align_items_requested.emit("bottom")
        )
        align_menu.addSeparator()
        align_menu.addAction(
            "Distribute Horizontally", lambda: self.align_items_requested.emit("distribute_h")
        )
        align_menu.addAction(
            "Distribute Vertically", lambda: self.align_items_requested.emit("distribute_v")
        )
        self.align_items_button.setMenu(align_menu)
        self.align_items_button.setVisible(False)

        self._selected_freeform_name: str | None = None

        layout.addWidget(self.selection_count_label)
        layout.addWidget(self.save_selection_button)
        layout.addWidget(self.copy_selection_button)
        layout.addWidget(self.paste_selection_button)
        layout.addWidget(self.edit_freeform_nodes_button)
        layout.addWidget(self.duplicate_freeform_button)
        layout.addWidget(self.flip_h_freeform_button)
        layout.addWidget(self.flip_v_freeform_button)
        layout.addWidget(self.forward_freeform_button)
        layout.addWidget(self.backward_freeform_button)
        layout.addWidget(self.center_freeform_button)
        layout.addWidget(self.fill_row_selection_button)
        layout.addWidget(self.fill_col_selection_button)
        layout.addWidget(self.align_items_button)
        layout.addWidget(self.delete_freeform_button)
        layout.addWidget(self.clear_selection_button)
        layout.addStretch(1)

        self._tool_pages[CanvasTool.SELECT_CELLS] = self.stack.addWidget(page)

    def _build_freeform_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.freeform_mode_combo = QComboBox()
        for label, mode in (
            ("Stamp Appliqué", FreeformDrawMode.STAMP_APPLIQUE),
            ("Draw Polygon", FreeformDrawMode.DRAW_POLYGON),
            ("Floating Block", FreeformDrawMode.FLOATING_BLOCK),
        ):
            self.freeform_mode_combo.addItem(label, mode.value)

        self.freeform_shape_combo = _BoundedComboBox()
        for label, shape in APPLIQUE_SHAPE_LABELS:
            self.freeform_shape_combo.addItem(label, shape.value)

        self.freeform_smooth_curve_check = QCheckBox("Smooth Curve")
        self.freeform_smooth_curve_check.setToolTip(
            "Smooth traced polygon vertices into organic curves (Catmull-Rom spline)"
        )
        self.freeform_smooth_curve_check.toggled.connect(self.freeform_smooth_curve_changed.emit)

        self.freeform_size_spin = QDoubleSpinBox()
        self.freeform_size_spin.setRange(1.0, 48.0)
        self.freeform_size_spin.setDecimals(1)
        self.freeform_size_spin.setSuffix(" in")
        self.freeform_size_spin.setValue(10.0)

        self.freeform_rotation_spin = QDoubleSpinBox()
        self.freeform_rotation_spin.setRange(0.0, 359.0)
        self.freeform_rotation_spin.setDecimals(0)
        self.freeform_rotation_spin.setSingleStep(15.0)
        self.freeform_rotation_spin.setSuffix("°")
        self.freeform_rotation_spin.setValue(0.0)

        self.freeform_import_svg_button = QPushButton("Import SVG…")
        self.freeform_import_svg_button.setToolTip(
            "Import any SVG motif or silhouette onto the active Appliqué layer"
        )
        self.freeform_import_svg_button.clicked.connect(self.import_svg_applique_requested.emit)

        self.freeform_add_text_button = QPushButton("Add Text…")
        self.freeform_add_text_button.setToolTip(
            "Add fabric-filled Text or Monogram appliqué shapes"
        )
        self.freeform_add_text_button.clicked.connect(self.add_text_applique_requested.emit)

        layout.addWidget(QLabel("Mode:"))
        layout.addWidget(self.freeform_mode_combo)
        layout.addWidget(QLabel("Shape:"))
        layout.addWidget(self.freeform_shape_combo)
        layout.addWidget(self.freeform_smooth_curve_check)
        layout.addWidget(QLabel("Size:"))
        layout.addWidget(self.freeform_size_spin)
        layout.addWidget(QLabel("Angle:"))
        layout.addWidget(self.freeform_rotation_spin)
        layout.addWidget(self.freeform_import_svg_button)
        layout.addWidget(self.freeform_add_text_button)
        layout.addStretch(1)

        self.freeform_mode_combo.currentIndexChanged.connect(self._on_freeform_mode_changed)
        self._sync_freeform_controls()
        self._tool_pages[CanvasTool.DRAW_FREEFORM] = self.stack.addWidget(page)

    def _build_eyedropper_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.eyedropper_sample_block_check = QCheckBox("Also sample block")
        self.eyedropper_sample_block_check.setChecked(True)
        tip = QLabel("Click any patch to sample its fabric (Tip: Alt+Click works from any tool)")
        tip.setProperty("role", "muted")

        layout.addWidget(self.eyedropper_sample_block_check)
        layout.addWidget(tip)
        layout.addStretch(1)

        self._tool_pages[CanvasTool.EYEDROPPER] = self.stack.addWidget(page)

    def _build_pan_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.pan_fit_button = QPushButton("Fit Quilt to View")
        self.pan_fit_button.setToolTip("Center and scale the entire quilt (Ctrl+0)")
        self.pan_fit_button.clicked.connect(self.fit_view_requested.emit)
        tip = QLabel("Drag canvas to pan  •  Scroll wheel to zoom  •  Space pans from any tool")
        tip.setProperty("role", "muted")

        layout.addWidget(self.pan_fit_button)
        layout.addWidget(tip)
        layout.addStretch(1)

        self._tool_pages[CanvasTool.PAN] = self.stack.addWidget(page)

    def _build_measure_page(self) -> None:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.measure_readout_label = QLabel(
            "Drag between any two points to measure (hold Shift for 45° snap)"
        )
        self.measure_readout_label.setStyleSheet("font-weight: 600;")

        self.measure_clear_button = QPushButton("Clear")
        self.measure_clear_button.setToolTip("Clear active measurement (Right-click or Esc)")
        self.measure_clear_button.setEnabled(False)
        self.measure_clear_button.clicked.connect(self.clear_measurement_requested.emit)

        layout.addWidget(self.measure_readout_label)
        layout.addWidget(self.measure_clear_button)
        layout.addStretch(1)

        self._tool_pages[CanvasTool.MEASURE] = self.stack.addWidget(page)
