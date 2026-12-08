from __future__ import annotations

from enum import StrEnum

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QWidget,
)

from gracie_blue.geometry import APPLIQUE_SHAPE_LABELS, AppliqueShapeKind
from gracie_blue.models import Block, DisplayUnits, Fabric
from gracie_blue.operations import QuiltBlockVariant, RecolorScope
from gracie_blue.operations.units import format_length
from gracie_blue.ui.canvas import CanvasMeasurement, CanvasTool
from gracie_blue.ui.icons import render_block_icon, render_fabric_icon, render_ui_icon
from gracie_blue.ui.theme import ThemeName


class RotateClickAction(StrEnum):
    ROTATE_CW = "rotate_cw"
    ROTATE_CCW = "rotate_ccw"
    FLIP_H = "flip_h"
    FLIP_V = "flip_v"


class FreeformDrawMode(StrEnum):
    DRAW_POLYGON = "draw_polygon"
    STAMP_APPLIQUE = "stamp_applique"
    FLOATING_BLOCK = "floating_block"


TOOL_TITLES: dict[CanvasTool, str] = {
    CanvasTool.PLACE_BLOCK: "Place Block",
    CanvasTool.ROTATE: "Rotate / Flip",
    CanvasTool.RECOLOR: "Recolor",
    CanvasTool.CLEAR_CELL: "Clear Cell",
    CanvasTool.SELECT_CELLS: "Select / Move",
    CanvasTool.DRAW_FREEFORM: "Freeform / Appliqué",
    CanvasTool.EYEDROPPER: "Eyedropper",
    CanvasTool.PAN: "Hand / Pan",
    CanvasTool.MEASURE: "Tape Measure",
}


class _BoundedComboBox(QComboBox):
    """QComboBox whose scrollable dropdown never exceeds ~48% of monitor height."""

    def __init__(self, parent: QWidget | None = None, *, max_screen_fraction: float = 0.48) -> None:
        super().__init__(parent)
        self._max_screen_fraction = max(0.25, min(0.75, float(max_screen_fraction)))
        self.setMaxVisibleItems(14)

    def _compute_popup_bounds(self) -> tuple[int, int]:
        screen = self.screen() or QApplication.primaryScreen()
        avail_h = screen.availableGeometry().height() if screen is not None else 900
        max_px = max(200, int(avail_h * self._max_screen_fraction))
        row_h = max(24, self.iconSize().height() + 8, self.fontMetrics().height() + 10)
        max_items = max(6, min(18, max_px // row_h))
        return (max_px, max_items)

    def showPopup(self) -> None:
        max_px, max_items = self._compute_popup_bounds()
        self.setMaxVisibleItems(max_items)
        view = self.view()
        if view is not None:
            view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            view.setMaximumHeight(max_px)
        super().showPopup()


class ToolOptionsBar(QWidget):
    """Context-sensitive options strip displaying controls relevant to the active tool."""

    block_selected_by_name = Signal(str)
    fabric_selected_by_name = Signal(str)
    place_slot_pick_requested = Signal(int)  # color_slot (1..N)
    place_cycle_slots_requested = Signal()
    place_variant_selected = Signal(object)  # dict[int, Fabric]
    recolor_scope_selected = Signal(object)  # RecolorScope
    fill_empty_cells_requested = Signal()
    clear_layer_cells_requested = Signal()
    save_selection_requested = Signal()
    copy_selection_requested = Signal()
    paste_selection_requested = Signal()
    scrappy_randomize_requested = Signal()
    clear_selection_requested = Signal()
    delete_freeform_requested = Signal()
    edit_freeform_nodes_toggled = Signal(bool)
    duplicate_freeform_requested = Signal()
    flip_freeform_requested = Signal(str)  # "h" | "v"
    reorder_freeform_requested = Signal(str)  # "forward" | "backward"
    center_freeform_requested = Signal()
    freeform_mode_changed = Signal(object)  # FreeformDrawMode
    freeform_smooth_curve_changed = Signal(bool)
    import_svg_applique_requested = Signal()
    add_text_applique_requested = Signal()
    modular_snap_changed = Signal(bool, float)  # snap_blocks_together, snap_increment_in
    modular_fill_requested = Signal(str)  # quilt_uniform|quilt_brick|quilt_alt_rotate|row|col|opt
    align_items_requested = Signal(str)  # AlignMode | "distribute_h" | "distribute_v"
    fussy_cut_mode_toggled = Signal(bool)
    fit_view_requested = Signal()
    clear_measurement_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._syncing: bool = False
        self._active_tool: CanvasTool = CanvasTool.PLACE_BLOCK
        self._fabric_grid_mode: bool = False
        self._modular_grid_mode: bool = False
        self._active_grid_type: str = "square"
        self._active_place_slot_count: int = 0
        self._active_place_variant_count: int = 0
        self._tool_pages: dict[CanvasTool, int] = {}
        self._dark_mode: bool = False

        root = QHBoxLayout(self)
        root.setContentsMargins(6, 2, 6, 2)
        root.setSpacing(8)

        self.tool_badge = QLabel("Place Block")
        self.tool_badge.setToolTip("Active tool — switch tools from the left toolbar or shortcuts")
        self._apply_badge_style()
        root.addWidget(self.tool_badge)

        self.stack = QStackedWidget(self)
        root.addWidget(self.stack, 1)

        self._build_place_page()
        self._build_rotate_page()
        self._build_recolor_page()
        self._build_clear_page()
        self._build_select_page()
        self._build_freeform_page()
        self._build_eyedropper_page()
        self._build_pan_page()
        self._build_measure_page()
        self._refresh_icons()

        self.set_active_tool(CanvasTool.PLACE_BLOCK)

    @staticmethod
    def _make_icon_button(tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setToolTip(tooltip)
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 26)
        return btn

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh badge styling and vector icons for Light or Dark Studio theme."""
        self._dark_mode = theme == "dark"
        self._apply_badge_style()
        self._refresh_icons()

    def _apply_badge_style(self) -> None:
        if self._dark_mode:
            self.tool_badge.setStyleSheet(
                "font-weight: 600; padding: 3px 8px; border-radius: 3px; "
                "background-color: #323742; color: #F3F4F6;"
            )
        else:
            self.tool_badge.setStyleSheet(
                "font-weight: 600; padding: 3px 8px; border-radius: 3px; "
                "background-color: #E5E7EB; color: #111827;"
            )

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.place_cycle_slots_button.setIcon(render_ui_icon("rotate_cw", size=14, dark_mode=dm))
        self.scrappy_randomize_button.setIcon(render_ui_icon("randomize", size=16, dark_mode=dm))
        self.clear_all_cells_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self.save_selection_button.setIcon(render_ui_icon("save_block", size=16, dark_mode=dm))
        self.copy_selection_button.setIcon(render_ui_icon("copy", size=16, dark_mode=dm))
        self.paste_selection_button.setIcon(render_ui_icon("paste", size=16, dark_mode=dm))
        self.clear_selection_button.setIcon(render_ui_icon("clear", size=16, dark_mode=dm))
        self.delete_freeform_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self.duplicate_freeform_button.setIcon(render_ui_icon("copy", size=16, dark_mode=dm))
        self.flip_h_freeform_button.setIcon(render_ui_icon("flip_h", size=16, dark_mode=dm))
        self.flip_v_freeform_button.setIcon(render_ui_icon("flip_v", size=16, dark_mode=dm))
        self.forward_freeform_button.setIcon(render_ui_icon("arrow_up", size=16, dark_mode=dm))
        self.backward_freeform_button.setIcon(render_ui_icon("arrow_down", size=16, dark_mode=dm))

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
            sbtn.setIconSize(QSize(18, 18))
            sbtn.setVisible(False)
            sbtn.clicked.connect(
                lambda _c=False, b=sbtn: self._on_place_slot_button_clicked(b)
            )
            self.place_slot_buttons.append(sbtn)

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

        # Modular / Mixed-Size block controls (shown when grid_type == "modular")
        self.modular_size_label = QLabel("Size:")
        self.modular_width_spin = QDoubleSpinBox()
        self.modular_width_spin.setRange(1.0, 72.0)
        self.modular_width_spin.setDecimals(1)
        self.modular_width_spin.setSingleStep(1.0)
        self.modular_width_spin.setSuffix('"')
        self.modular_width_spin.setValue(12.0)
        self.modular_width_spin.setToolTip("Finished width of the next placed block")

        self.modular_x_label = QLabel("×")
        self.modular_height_spin = QDoubleSpinBox()
        self.modular_height_spin.setRange(1.0, 72.0)
        self.modular_height_spin.setDecimals(1)
        self.modular_height_spin.setSingleStep(1.0)
        self.modular_height_spin.setSuffix('"')
        self.modular_height_spin.setValue(12.0)
        self.modular_height_spin.setToolTip("Finished height of the next placed block")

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
        self.place_fabric_tip.setStyleSheet("color: #6B7280;")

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
        layout.addWidget(self.place_cycle_slots_button)
        layout.addWidget(self.place_variants_combo)
        layout.addWidget(self.place_rot_label)
        layout.addWidget(self.place_rotation_combo)
        layout.addWidget(self.place_flip_h_check)
        layout.addWidget(self.place_flip_v_check)
        layout.addWidget(self.place_symmetry_check)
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
        tip.setStyleSheet("color: #6B7280;")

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
        tip.setStyleSheet("color: #6B7280;")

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
        tip.setStyleSheet("color: #6B7280;")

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
        tip.setStyleSheet("color: #6B7280;")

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

    def set_measurement(
        self,
        measurement: CanvasMeasurement | None,
        units: DisplayUnits = "in",
    ) -> None:
        if measurement is None:
            self.measure_readout_label.setText(
                "Drag between any two points to measure (hold Shift for 45° snap)"
            )
            self.measure_clear_button.setEnabled(False)
            return
        dist = format_length(measurement.distance_in, units)
        dx = format_length(measurement.dx_in, units)
        dy = format_length(measurement.dy_in, units)
        self.measure_readout_label.setText(
            f"Distance: {dist}   |   ΔX: {dx}   ΔY: {dy}   |   Angle: {measurement.angle_deg:.1f}°"
        )
        self.measure_clear_button.setEnabled(True)

    def _sync_freeform_controls(self) -> None:
        mode = self.freeform_draw_mode()
        self.freeform_shape_combo.setEnabled(mode == FreeformDrawMode.STAMP_APPLIQUE)
        self.freeform_smooth_curve_check.setEnabled(mode == FreeformDrawMode.DRAW_POLYGON)
        self.freeform_size_spin.setEnabled(mode != FreeformDrawMode.DRAW_POLYGON)
        self.freeform_rotation_spin.setEnabled(mode != FreeformDrawMode.DRAW_POLYGON)

    def freeform_smooth_curve_enabled(self) -> bool:
        return self.freeform_smooth_curve_check.isChecked()

    def _on_freeform_mode_changed(self) -> None:
        self._sync_freeform_controls()
        self.freeform_mode_changed.emit(self.freeform_draw_mode())

    def freeform_draw_mode(self) -> FreeformDrawMode:
        data = self.freeform_mode_combo.currentData()
        if isinstance(data, FreeformDrawMode):
            return data
        if isinstance(data, str):
            try:
                return FreeformDrawMode(data)
            except ValueError:
                pass
        return FreeformDrawMode.STAMP_APPLIQUE

    def freeform_applique_shape(self) -> AppliqueShapeKind:
        data = self.freeform_shape_combo.currentData()
        if isinstance(data, AppliqueShapeKind):
            return data
        if isinstance(data, str):
            try:
                return AppliqueShapeKind(data)
            except ValueError:
                pass
        return AppliqueShapeKind.STAR

    def freeform_size_in(self) -> float:
        return self.freeform_size_spin.value()

    def freeform_rotation_deg(self) -> float:
        return self.freeform_rotation_spin.value()

    # ------------------------------------------------------------------
    # Public state sync API
    # ------------------------------------------------------------------

    @property
    def fabric_grid_mode(self) -> bool:
        return self._fabric_grid_mode

    @property
    def modular_grid_mode(self) -> bool:
        return self._modular_grid_mode

    def _refresh_tool_badge(self) -> None:
        if self._active_tool == CanvasTool.PLACE_BLOCK and self._fabric_grid_mode:
            self.tool_badge.setText("Paint Fabric")
        else:
            self.tool_badge.setText(TOOL_TITLES[self._active_tool])

    def set_fabric_grid_mode(
        self,
        enabled: bool,
        grid_type: str = "square",
        *,
        modular_snap_together: bool = True,
        modular_snap_increment_in: float = 1.0,
    ) -> None:
        """Switch Place options between square-block, modular mixed-size, and fabric-paint modes."""
        self._fabric_grid_mode = enabled
        self._modular_grid_mode = (not enabled) and (grid_type == "modular")
        self._active_grid_type = grid_type

        for widget in (
            self.place_block_label,
            self.place_block_combo,
            self.place_rot_label,
            self.place_rotation_combo,
            self.place_flip_h_check,
            self.place_flip_v_check,
        ):
            widget.setVisible(not enabled)
        self.place_symmetry_check.setVisible((not enabled) and (not self._modular_grid_mode))
        self._sync_place_coloring_visibility()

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
            mw.setVisible(self._modular_grid_mode)

        if self._modular_grid_mode:
            self._syncing = True
            try:
                self.modular_snap_check.setChecked(modular_snap_together)
                self.modular_inc_combo.setEnabled(modular_snap_together)
                idx = self.modular_inc_combo.findData(modular_snap_increment_in)
                if idx >= 0:
                    self.modular_inc_combo.setCurrentIndex(idx)
            finally:
                self._syncing = False

        self.fill_empty_button.setVisible(not self._modular_grid_mode)
        self.place_fabric_label.setVisible(enabled)
        self.place_fabric_combo.setVisible(enabled)
        self.place_fabric_tip.setVisible(enabled)

        if enabled and grid_type == "wedding_ring":
            self.fill_empty_button.setText("Auto-Color Rings")
            self.fill_empty_button.setToolTip(
                "Auto-fill empty Double Wedding Ring centers, melons, cornerstones, and arcs"
            )
        elif enabled and grid_type == "clamshell":
            self.fill_empty_button.setText("Fill Alternate Rows")
            self.fill_empty_button.setToolTip(
                "Fill empty Clamshell rows with contrasting alternating fabrics"
            )
        elif enabled and grid_type in ("apple_core", "tumbler"):
            self.fill_empty_button.setText("Fill Alternating")
            self.fill_empty_button.setToolTip(
                "Fill empty interlocking cells with alternating contrasting fabrics"
            )
        elif enabled:
            self.fill_empty_button.setText("Fill Empty Cells")
            self.fill_empty_button.setToolTip(
                "Paint every empty cell on the active grid layer with the selected fabric"
            )
        else:
            self.fill_empty_button.setText("Fill Empty Cells")
            self.fill_empty_button.setToolTip(
                "Place the selected block into every empty cell on the active grid layer"
            )

        block_scope_btn = self.scope_buttons.get(RecolorScope.BLOCK)
        if block_scope_btn is not None:
            if grid_type == "wedding_ring":
                block_scope_btn.setText("Region")
                block_scope_btn.setToolTip(
                    "Recolor Scope: Region (2) — all centers, cornerstones, melons, or arcs"
                )
            else:
                block_scope_btn.setText("Block")
                block_scope_btn.setToolTip("Recolor Scope: Block (2)")

        self._refresh_tool_badge()

    def set_place_block_coloring(
        self,
        block: Block | None,
        slot_fabrics: dict[int, Fabric],
        variants: list[QuiltBlockVariant],
    ) -> None:
        """Update Place Block slot chips, Cycle button, and auto-detected Quilt Variants."""
        slots = block.color_slots()[: len(self.place_slot_buttons)] if block is not None else []
        self._active_place_slot_count = len(slots)
        self._active_place_variant_count = len(variants)

        for idx, sbtn in enumerate(self.place_slot_buttons):
            if idx < len(slots):
                slot_num = slots[idx]
                sbtn.setProperty("colorSlot", slot_num)
                fab = slot_fabrics.get(slot_num)
                if fab is not None:
                    sbtn.setIcon(render_fabric_icon(fab, 18))
                    sbtn.setToolTip(
                        f"Slot {slot_num}: {fab.name} ({fab.color_hex}) — click to pick "
                        "any Library Fabric or Sketch Color"
                    )
                else:
                    sbtn.setToolTip(f"Slot {slot_num} — click to pick fabric or sketch color")
            else:
                sbtn.setProperty("colorSlot", None)

        self._syncing = True
        try:
            self.place_variants_combo.clear()
            if block is not None and variants:
                self.place_variants_combo.addItem(f"Quilt Variants ({len(variants)})", None)
                active_sig = tuple(
                    (s, slot_fabrics[s].name, slot_fabrics[s].color_hex.upper())
                    for s in slots
                    if s in slot_fabrics
                )
                matched_idx = 0
                for v_idx, variant in enumerate(variants, start=1):
                    ico = render_block_icon(block, 20, slot_fabrics=variant.slot_fabrics)
                    self.place_variants_combo.addItem(ico, variant.label, variant.slot_fabrics)
                    v_sig = tuple(
                        (s, variant.slot_fabrics[s].name, variant.slot_fabrics[s].color_hex.upper())
                        for s in slots
                        if s in variant.slot_fabrics
                    )
                    if v_sig == active_sig and matched_idx == 0:
                        matched_idx = v_idx
                self.place_variants_combo.setCurrentIndex(matched_idx)
        finally:
            self._syncing = False
        self._sync_place_coloring_visibility()

    def _sync_place_coloring_visibility(self) -> None:
        show_block_colors = (not self._fabric_grid_mode) and self._active_place_slot_count > 0
        self.place_colors_label.setVisible(show_block_colors)
        for idx, sbtn in enumerate(self.place_slot_buttons):
            sbtn.setVisible(show_block_colors and idx < self._active_place_slot_count)
        self.place_cycle_slots_button.setVisible(
            show_block_colors and self._active_place_slot_count >= 2
        )
        self.place_variants_combo.setVisible(
            show_block_colors and self._active_place_variant_count > 0
        )

    def _on_place_slot_button_clicked(self, button: QPushButton) -> None:
        slot = button.property("colorSlot")
        if isinstance(slot, int):
            self.place_slot_pick_requested.emit(slot)

    def _on_place_variant_combo_changed(self, _index: int) -> None:
        if self._syncing:
            return
        data = self.place_variants_combo.currentData()
        if isinstance(data, dict) and data:
            self.place_variant_selected.emit(dict(data))

    def set_active_tool(self, tool: CanvasTool) -> None:
        self._active_tool = tool
        self._refresh_tool_badge()
        page_idx = self._tool_pages.get(tool, 0)
        self.stack.setCurrentIndex(page_idx)

    def current_tool_page_index(self) -> int:
        return self.stack.currentIndex()

    def fussy_cut_mode_enabled(self) -> bool:
        return self.fussy_cut_mode_check.isChecked()

    def set_fussy_cut_mode(self, enabled: bool) -> None:
        self.fussy_cut_mode_check.setChecked(bool(enabled))

    def set_recolor_scope(self, scope: RecolorScope) -> None:
        btn = self.scope_buttons.get(scope)
        if btn is not None:
            btn.setChecked(True)

    def set_assets(
        self,
        blocks: list[Block],
        fabrics: list[Fabric],
        *,
        selected_block_name: str | None = None,
        selected_fabric_name: str | None = None,
    ) -> None:
        self._syncing = True
        try:
            self.place_block_combo.clear()
            for block in blocks:
                self.place_block_combo.addItem(render_block_icon(block, 20), block.name, block.name)
            if selected_block_name is not None:
                idx = self.place_block_combo.findData(selected_block_name)
                if idx >= 0:
                    self.place_block_combo.setCurrentIndex(idx)

            self.recolor_fabric_combo.clear()
            self.place_fabric_combo.clear()
            # Cap dropdown population for instant refresh on 5,000+ fabric libraries
            capped_fabrics = list(fabrics[:100])
            if selected_fabric_name is not None and not any(
                f.name == selected_fabric_name for f in capped_fabrics
            ):
                match = next((f for f in fabrics if f.name == selected_fabric_name), None)
                if match is not None:
                    capped_fabrics.insert(0, match)
            for fabric in capped_fabrics:
                icon = render_fabric_icon(fabric, 18)
                self.recolor_fabric_combo.addItem(icon, fabric.name, fabric.name)
                self.place_fabric_combo.addItem(icon, fabric.name, fabric.name)
            if selected_fabric_name is not None:
                idx = self.recolor_fabric_combo.findData(selected_fabric_name)
                if idx >= 0:
                    self.recolor_fabric_combo.setCurrentIndex(idx)
                    self.place_fabric_combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def set_selected_block_name(self, name: str) -> None:
        self._syncing = True
        try:
            idx = self.place_block_combo.findData(name)
            if idx >= 0:
                self.place_block_combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def set_selected_fabric_name(self, name: str) -> None:
        self._syncing = True
        try:
            idx = self.recolor_fabric_combo.findData(name)
            if idx >= 0:
                self.recolor_fabric_combo.setCurrentIndex(idx)
            p_idx = self.place_fabric_combo.findData(name)
            if p_idx >= 0:
                self.place_fabric_combo.setCurrentIndex(p_idx)
        finally:
            self._syncing = False

    def set_selection_count(self, count: int) -> None:
        self._selected_freeform_name = None
        suffix = "cell" if count == 1 else "cells"
        self.selection_count_label.setText(f"{count} {suffix} selected")
        self.save_selection_button.setVisible(True)
        self.save_selection_button.setEnabled(count > 0)
        self.copy_selection_button.setVisible(True)
        self.copy_selection_button.setEnabled(count > 0)
        self.paste_selection_button.setVisible(True)
        for btn in (
            self.edit_freeform_nodes_button,
            self.duplicate_freeform_button,
            self.flip_h_freeform_button,
            self.flip_v_freeform_button,
            self.forward_freeform_button,
            self.backward_freeform_button,
            self.center_freeform_button,
            self.fill_row_selection_button,
            self.fill_col_selection_button,
            self.align_items_button,
            self.delete_freeform_button,
        ):
            btn.setVisible(False)
        self.set_freeform_node_edit_checked(False)
        self.clear_selection_button.setEnabled(count > 0)

    def set_clipboard_available(self, available: bool) -> None:
        self.paste_selection_button.setEnabled(available)

    def _on_edit_nodes_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self._refresh_selected_freeform_prompt(checked)
        self.edit_freeform_nodes_toggled.emit(checked)

    def _refresh_selected_freeform_prompt(self, node_edit: bool) -> None:
        name = self._selected_freeform_name
        if not name:
            return
        if node_edit:
            self.selection_count_label.setText(
                f"Edit Points: {name} (drag points • dbl-click edge to add • right-click to delete)"
            )
        else:
            self.selection_count_label.setText(f"Selected: {name}")

    def set_freeform_node_edit_checked(self, checked: bool) -> None:
        self._syncing = True
        try:
            self.edit_freeform_nodes_button.setChecked(bool(checked))
        finally:
            self._syncing = False
        self._refresh_selected_freeform_prompt(bool(checked))

    def set_selected_freeform_label(
        self,
        label: str | None,
        *,
        item_kind: str = "",
        is_freeform_layer: bool = False,
        is_modular_layer: bool = False,
        count: int = 1,
    ) -> None:
        if label:
            self._selected_freeform_name = label
            self._refresh_selected_freeform_prompt(self.edit_freeform_nodes_button.isChecked())
            self.save_selection_button.setVisible(False)
            self.copy_selection_button.setVisible(is_freeform_layer or is_modular_layer)
            self.copy_selection_button.setEnabled(is_freeform_layer or is_modular_layer)
            self.paste_selection_button.setVisible(is_freeform_layer or is_modular_layer)
            can_node_edit = is_freeform_layer and item_kind == "polygon" and count == 1
            self.edit_freeform_nodes_button.setVisible(can_node_edit)
            if not can_node_edit:
                self.set_freeform_node_edit_checked(False)
            self.duplicate_freeform_button.setVisible(is_freeform_layer or is_modular_layer)
            for btn in (
                self.flip_h_freeform_button,
                self.flip_v_freeform_button,
                self.forward_freeform_button,
                self.backward_freeform_button,
            ):
                btn.setVisible(is_freeform_layer and count == 1)
            self.center_freeform_button.setVisible(is_freeform_layer and count == 1)
            self.fill_row_selection_button.setVisible(is_modular_layer and count == 1)
            self.fill_col_selection_button.setVisible(is_modular_layer and count == 1)
            self.align_items_button.setVisible(
                (is_freeform_layer or is_modular_layer) and count >= 2
            )
            self.delete_freeform_button.setVisible(True)
            self.clear_selection_button.setEnabled(True)
        else:
            self.set_selection_count(0)

    def symmetry_paint_enabled(self) -> bool:
        return self.place_symmetry_check.isChecked()

    def eyedropper_samples_block(self) -> bool:
        return self.eyedropper_sample_block_check.isChecked()

    def placement_rotation_deg(self) -> int:
        return int(self.place_rotation_combo.currentData() or 0)

    def placement_flip_h(self) -> bool:
        return self.place_flip_h_check.isChecked()

    def placement_flip_v(self) -> bool:
        return self.place_flip_v_check.isChecked()

    def rotate_click_action(self) -> RotateClickAction:
        data = self.rotate_action_combo.currentData()
        if isinstance(data, RotateClickAction):
            return data
        if isinstance(data, str):
            try:
                return RotateClickAction(data)
            except ValueError:
                pass
        return RotateClickAction.ROTATE_CW

    # ------------------------------------------------------------------
    # Internal slots
    # ------------------------------------------------------------------

    def _on_place_block_combo_changed(self) -> None:
        if self._syncing:
            return
        name = self.place_block_combo.currentData()
        if isinstance(name, str):
            self.block_selected_by_name.emit(name)

    def _on_place_fabric_combo_changed(self) -> None:
        if self._syncing:
            return
        name = self.place_fabric_combo.currentData()
        if isinstance(name, str):
            self.fabric_selected_by_name.emit(name)

    def _on_recolor_fabric_changed(self) -> None:
        if self._syncing:
            return
        name = self.recolor_fabric_combo.currentData()
        if isinstance(name, str):
            self.fabric_selected_by_name.emit(name)

    def modular_block_size_in(self) -> tuple[float, float]:
        return (self.modular_width_spin.value(), self.modular_height_spin.value())

    def modular_snap_enabled(self) -> bool:
        return self.modular_snap_check.isChecked()

    def modular_snap_increment_in(self) -> float:
        data = self.modular_inc_combo.currentData()
        return float(data) if isinstance(data, (int, float)) else 1.0

    def _on_modular_preset_changed(self) -> None:
        sz = self.modular_preset_combo.currentData()
        if isinstance(sz, (int, float)):
            self.modular_width_spin.setValue(float(sz))
            self.modular_height_spin.setValue(float(sz))

    def _on_modular_snap_ui_changed(self) -> None:
        enabled = self.modular_snap_check.isChecked()
        self.modular_inc_combo.setEnabled(enabled)
        if not self._syncing:
            self.modular_snap_changed.emit(enabled, self.modular_snap_increment_in())

    def _on_scope_btn_clicked(self, scope: RecolorScope) -> None:
        if not self._syncing:
            self.recolor_scope_selected.emit(scope)
