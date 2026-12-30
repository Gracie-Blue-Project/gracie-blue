from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry import (
    BlockDesignerState,
    SubUnitKind,
    SymmetryMode,
)
from gracie_blue.models import (
    BLOCK_GEOMETRY_ASPECT_RATIOS,
    Block,
    Fabric,
)
from gracie_blue.operations.slot_roles import (
    hydrate_slot_fabrics_from_specs,
    slot_specs_from_fabrics,
)
from gracie_blue.ui.block_designer.canvas import BlockEditorCanvas
from gracie_blue.ui.block_designer.dialog_actions import BlockDialogActionsMixin
from gracie_blue.ui.block_designer.inspector import BlockInspectorMixin
from gracie_blue.ui.block_designer.repeat_preview import BlockRepeatPreview
from gracie_blue.ui.block_designer.tools import (
    BLOCK_TOOL_TITLES,
    TOOL_HINTS,
    BlockEditorTool,
)
from gracie_blue.ui.designer_common import (
    MAX_QUICK_SLOT_CHIPS,
    DraftingGridPicker,
    PrecisionHudLabel,
    SnapOptionsPopoverButton,
    apply_visibility_map,
    bind_standard_studio_shortcuts,
    build_options_bar,
    build_studio_footer,
    build_studio_splitter,
    build_tool_rail,
    configure_compact_combo,
    fit_dialog_to_screen,
    is_text_input_focused,
    make_icon_action_button,
    make_tool_rail_button,
    prompt_add_ruler_guide,
)
from gracie_blue.ui.icons import render_tool_icon, render_ui_icon
from gracie_blue.ui.theme import get_studio_palette
from gracie_blue.ui.widgets_common import make_vsep as _make_vsep


class BlockDesignerDialog(BlockInspectorMixin, BlockDialogActionsMixin, QDialog):
    """Studio-consistent Block Designer with left tool rail, options bar, zoom/pan & inspector."""

    def __init__(
        self,
        *,
        initial_block: Block | None = None,
        edit_in_place: bool = False,
        library_blocks: list[Block] | None = None,
        fabrics: list[Fabric] | None = None,
        stash_ids: set[int] | None = None,
        dark_mode: bool | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Block Designer Studio")
        fit_dialog_to_screen(self, 1120, 680)

        self._edit_source_id: int | None = (
            initial_block.source_library_id
            if (edit_in_place and initial_block is not None and not initial_block.is_builtin)
            else None
        )
        self._use_after_save: bool = False
        self._save_as_new: bool = False
        self._library_blocks: list[Block] = list(library_blocks or [])
        self._library_fabrics: list[Fabric] = list(fabrics or [])
        self._stash_ids: set[int] = set(stash_ids or ())
        self._dark_mode: bool = (
            bool(dark_mode)
            if dark_mode is not None
            else (getattr(parent, "current_theme", "light") == "dark")
        )
        palette = get_studio_palette("dark" if self._dark_mode else "light")

        self.state = BlockDesignerState(grid_cols=4, grid_rows=4)
        if initial_block is not None:
            self.state.load_from_block(initial_block)

        used_slots = [p.color_slot for p in self.state.patches]
        init_specs = initial_block.slot_specs if initial_block is not None else {}
        self._slot_fabrics, self._slot_labels, self._slot_count = hydrate_slot_fabrics_from_specs(
            init_specs,
            used_slots,
            self._library_fabrics,
            min_slots=6,
        )

        self.canvas = BlockEditorCanvas(
            self.state,
            slot_fabrics=self._slot_fabrics,
            dark_mode=self._dark_mode,
            parent=self,
        )
        self.repeat_preview = BlockRepeatPreview(
            self.state,
            slot_fabrics=self._slot_fabrics,
            dark_mode=self._dark_mode,
            parent=self,
        )

        # ---- Left Vertical Icon-First Tool Rail ----
        tool_rail, rail_layout = build_tool_rail(palette)
        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        self.btn_draw = make_tool_rail_button(
            render_ui_icon("draw_seam", size=18, dark_mode=self._dark_mode),
            "Draw Seam (S) — drag between snap dots to slice patches with a straight seam",
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.DRAW_SEAM),
        )
        self.btn_curve = make_tool_rail_button(
            render_ui_icon("draw_curve", size=18, dark_mode=self._dark_mode),
            "Draw Curve (C) — drag endpoints, then move mouse and click to bend a curved seam",
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.DRAW_CURVE),
        )
        self.btn_stamp = make_tool_rail_button(
            render_ui_icon("stamp_unit", size=18, dark_mode=self._dark_mode),
            "Stamp Sub-Unit (U) — click a grid cell to stamp HST, QST, Flying Geese, or curves",
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.STAMP_UNIT),
        )
        self.btn_paint = make_tool_rail_button(
            render_ui_icon("paint_slot", size=18, dark_mode=self._dark_mode),
            "Paint Color Slot (P) — click or drag across patches to assign the active fabric slot",
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.PAINT_SLOT),
        )
        self.btn_eyedropper = make_tool_rail_button(
            render_tool_icon("eyedropper", size=18, dark_mode=self._dark_mode),
            TOOL_HINTS[BlockEditorTool.EYEDROPPER],
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.EYEDROPPER),
        )
        self.btn_erase = make_tool_rail_button(
            render_ui_icon("erase", size=18, dark_mode=self._dark_mode),
            "Erase Seam (E) — click any seam or curved path to remove it",
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.ERASE_SEAM),
        )
        self.btn_vertices = make_tool_rail_button(
            render_ui_icon("edit", size=18, dark_mode=self._dark_mode),
            TOOL_HINTS[BlockEditorTool.EDIT_VERTICES],
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.EDIT_VERTICES),
        )
        self.btn_offset = make_tool_rail_button(
            render_tool_icon("select_cells", size=18, dark_mode=self._dark_mode),
            TOOL_HINTS[BlockEditorTool.OFFSET_SEAM],
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.OFFSET_SEAM),
        )
        self.btn_construction = make_tool_rail_button(
            render_ui_icon("add_layer", size=18, dark_mode=self._dark_mode),
            TOOL_HINTS[BlockEditorTool.CONSTRUCTION],
            self._tool_group,
            lambda: self.set_tool(BlockEditorTool.CONSTRUCTION),
        )
        self.btn_draw.setChecked(True)

        for btn in (
            self.btn_draw,
            self.btn_curve,
            self.btn_stamp,
            self.btn_paint,
            self.btn_eyedropper,
            self.btn_erase,
            self.btn_vertices,
            self.btn_offset,
            self.btn_construction,
        ):
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)

        # ---- Top Context-Sensitive Options Bar ----
        options_bar, opt_layout, self.tool_badge = build_options_bar(
            palette,
            initial_title=BLOCK_TOOL_TITLES[BlockEditorTool.DRAW_SEAM],
            badge_tooltip="Active drafting tool — switch using the left rail or shortcuts",
            dark_mode=self._dark_mode,
        )

        self._lbl_grid = QLabel("Grid:")
        self._lbl_grid.setStyleSheet("border: none;")
        self.grid_combo = QComboBox()
        configure_compact_combo(self.grid_combo, min_chars=7)
        self.grid_combo.setToolTip(
            "Choose a square or rectangular snap grid preset "
            "(e.g. 4×4 square, 4×2 for 2:1 Flying Geese)"
        )
        for label, dims in (
            ("2×2 (1:1)", (2, 2)),
            ("3×3 (1:1)", (3, 3)),
            ("4×4 (1:1)", (4, 4)),
            ("5×5 (1:1)", (5, 5)),
            ("6×6 (1:1)", (6, 6)),
            ("8×8 (1:1)", (8, 8)),
            ("2×1 (2:1 Wide)", (2, 1)),
            ("4×2 (2:1 Wide)", (4, 2)),
            ("1×2 (1:2 Tall)", (1, 2)),
            ("2×4 (1:2 Tall)", (2, 4)),
            ("3×2 (3:2 Wide)", (3, 2)),
            ("4×3 (4:3 Wide)", (4, 3)),
            ("3×4 (3:4 Tall)", (3, 4)),
            ("Custom", None),
        ):
            self.grid_combo.addItem(label, dims)
        grid_idx = self._find_grid_preset_index(self.state.grid_cols, self.state.grid_rows)
        self.grid_combo.setCurrentIndex(
            grid_idx if grid_idx >= 0 else self.grid_combo.count() - 1
        )
        self.grid_combo.currentIndexChanged.connect(self._on_grid_changed)

        self.grid_mode_picker = DraftingGridPicker(self.canvas.grid_spec, self)
        self.grid_mode_picker.grid_spec_changed.connect(self._on_grid_mode_spec_changed)

        self.snap_popover_btn = SnapOptionsPopoverButton(self.canvas.snap_settings, self)
        self.snap_popover_btn.settings_changed.connect(self.canvas.set_snap_settings)

        self.auto_extend_check = QCheckBox("Extend")
        self.auto_extend_check.setStyleSheet("border: none;")
        self.auto_extend_check.setToolTip(
            "Auto-Extend short seam drags wall-to-wall across the block boundary"
        )
        self.auto_extend_check.toggled.connect(self.canvas.set_auto_extend)
        self.auto_extend_check.hide()

        self.sew_overlay_check = QCheckBox("Sew")
        self.sew_overlay_check.setStyleSheet("border: none;")
        self.sew_overlay_check.setToolTip(
            "Highlight tiny or sharply angled patches at the block's finished size"
        )
        self.sew_overlay_check.toggled.connect(self.canvas.set_sewability_overlay)
        self.sew_overlay_check.hide()

        self.guides_btn = QToolButton(self)
        self.guides_btn.setText("Draft")
        self.guides_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.guides_btn.setToolTip("Drafting toggles, ruler guides & construction lines")
        g_menu = QMenu(self.guides_btn)
        act_ext = g_menu.addAction("Auto-Extend Seams")
        act_ext.setCheckable(True)
        act_ext.toggled.connect(self.auto_extend_check.setChecked)
        self.auto_extend_check.toggled.connect(act_ext.setChecked)
        act_sew = g_menu.addAction("Sewability Warning Overlay")
        act_sew.setCheckable(True)
        act_sew.toggled.connect(self.sew_overlay_check.setChecked)
        self.sew_overlay_check.toggled.connect(act_sew.setChecked)
        act_half = g_menu.addAction("Half-Step Grid Dots")
        act_half.setCheckable(True)
        act_half.toggled.connect(lambda chk: self.half_step_check.setChecked(chk))
        act_free = g_menu.addAction("Freehand (No Snap)")
        act_free.setCheckable(True)
        act_free.toggled.connect(lambda chk: self.freehand_check.setChecked(chk))
        g_menu.addSeparator()
        g_menu.addAction("Add Horizontal Guide…").triggered.connect(
            lambda: self._add_guide_prompt("h")
        )
        g_menu.addAction("Add Vertical Guide…").triggered.connect(
            lambda: self._add_guide_prompt("v")
        )
        g_menu.addSeparator()
        g_menu.addAction("Clear Guides & Construction").triggered.connect(
            self.canvas.clear_guides_and_constructions
        )
        self.guides_btn.setMenu(g_menu)

        self.half_step_check = QCheckBox("½")
        self.half_step_check.setStyleSheet("border: none;")
        self.half_step_check.setToolTip("Add half-step midpoint snap dots between grid lines")
        self.half_step_check.toggled.connect(self._on_half_step_toggled)
        self.half_step_check.toggled.connect(act_half.setChecked)
        self.half_step_check.hide()

        self.freehand_check = QCheckBox("Free")
        self.freehand_check.setStyleSheet("border: none;")
        self.freehand_check.setToolTip("Disable grid snapping to trace organic/improv shapes")
        self.freehand_check.toggled.connect(self._on_freehand_toggled)
        self.freehand_check.toggled.connect(act_free.setChecked)
        self.freehand_check.hide()

        self._lbl_unit = QLabel("Unit:")
        self._lbl_unit.setStyleSheet("border: none;")
        self.subunit_combo = QComboBox()
        configure_compact_combo(self.subunit_combo, min_chars=7)
        for label, kind in (
            ("Square", SubUnitKind.SQUARE),
            ("Half-Square Triangle (HST)", SubUnitKind.HST),
            ("Quarter-Square Triangle (QST)", SubUnitKind.QST),
            ("Flying Geese", SubUnitKind.FLYING_GEESE),
            ("Half Split", SubUnitKind.HALF_SPLIT),
            ("Square in a Square", SubUnitKind.SQUARE_IN_SQUARE),
            ("Hourglass", SubUnitKind.HOURGLASS),
            ("Strip Set (4 Bars)", SubUnitKind.STRIP_SET),
            ("Curved: Drunkard's Path", SubUnitKind.DRUNKARDS_PATH),
            ("Curved: Orange Peel / Melon", SubUnitKind.ORANGE_PEEL),
            ("Curved: Arch / Clamshell", SubUnitKind.ARCH),
            ("Curved: Circle in Square", SubUnitKind.CIRCLE),
        ):
            self.subunit_combo.addItem(label, kind)
        self.subunit_combo.setCurrentIndex(1)
        self.subunit_combo.currentIndexChanged.connect(self._on_subunit_changed)

        self.stamp_rot_combo = QComboBox()
        for deg in (0, 90, 180, 270):
            self.stamp_rot_combo.addItem(f"{deg}°", deg)
        self.stamp_rot_combo.currentIndexChanged.connect(self._on_stamp_rot_changed)

        self.btn_rot_stamp = make_icon_action_button(
            "rotate_cw", "Rotate Stamp Unit 90° Clockwise (R)", dark_mode=self._dark_mode
        )
        self.btn_rot_stamp.clicked.connect(self._on_cycle_stamp_rotation)

        self._lbl_slot = QLabel("Slot:")
        self._lbl_slot.setStyleSheet("border: none;")
        self._slot_group = QButtonGroup(self)
        self._slot_group.setExclusive(True)
        self.slot_buttons: list[QPushButton] = []
        self._slot_chips_host = QWidget()
        self._slot_chips_host.setStyleSheet("border: none;")
        self._slot_chips_layout = QHBoxLayout(self._slot_chips_host)
        self._slot_chips_layout.setContentsMargins(0, 0, 0, 0)
        self._slot_chips_layout.setSpacing(4)

        self.quick_slot_combo = QComboBox()
        configure_compact_combo(self.quick_slot_combo, min_chars=7)
        self.quick_slot_combo.setToolTip(
            "Select any color slot (useful when a block uses more than 10 slots)"
        )
        self.quick_slot_combo.currentIndexChanged.connect(self._on_quick_slot_combo_changed)
        self.btn_add_slot = QPushButton("+")
        self.btn_add_slot.setFixedSize(26, 24)
        self.btn_add_slot.setToolTip("Add Next Color Slot (7, 8, 9…)")
        self.btn_add_slot.clicked.connect(lambda: self.add_color_slot(switch_tool=True))

        self.btn_pick_slot_fabric = QPushButton("Fabric / Color…")
        self.btn_pick_slot_fabric.setToolTip(
            "Assign any Library Fabric or custom Sketch Color to the active slot "
            "(you can also right-click any slot chip)"
        )
        self.btn_pick_slot_fabric.setIconSize(QSize(16, 16))
        self.btn_pick_slot_fabric.clicked.connect(
            lambda: self.pick_slot_fabric(self.canvas.active_color_slot)
        )

        self._lbl_sym = QLabel("Symmetry:")
        self._lbl_sym.setStyleSheet("border: none;")
        self.symmetry_combo = QComboBox()
        configure_compact_combo(self.symmetry_combo, min_chars=7)
        self.symmetry_combo.setToolTip(
            "Mirror or rotate drawn seams automatically across the block"
        )
        for label, mode in (
            ("No Symmetry", SymmetryMode.NONE),
            ("Mirror H", SymmetryMode.MIRROR_H),
            ("Mirror V", SymmetryMode.MIRROR_V),
            ("4-Way Mirror", SymmetryMode.MIRROR_4),
            ("4-Way Rotate", SymmetryMode.ROTATE_4),
            ("8-Way Octagonal", SymmetryMode.OCTAGONAL_8),
            ("3-Way Rotate (120°)", SymmetryMode.ROTATE_3),
            ("6-Way Triangle Mirror", SymmetryMode.TRI_6),
            ("6-Way Rotate (60°)", SymmetryMode.ROTATE_6),
            ("12-Way Hex Kaleidoscope", SymmetryMode.HEX_12),
        ):
            self.symmetry_combo.addItem(label, mode)
        self.symmetry_combo.currentIndexChanged.connect(self._on_symmetry_changed)

        self._erase_inline_label = QLabel(
            "Click any highlighted straight seam or curved arc to remove"
        )
        self._erase_inline_label.setMinimumWidth(0)
        self._erase_inline_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._erase_inline_label.setStyleSheet(
            f"color: {palette.text_secondary}; border: none;"
        )
        self._eyedropper_inline_label = QLabel(
            "Click any patch to sample its Color Slot and switch to Paint"
        )
        self._eyedropper_inline_label.setMinimumWidth(0)
        self._eyedropper_inline_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._eyedropper_inline_label.setStyleSheet(
            f"color: {palette.text_secondary}; border: none;"
        )

        opt_layout.addWidget(self._lbl_unit)
        opt_layout.addWidget(self.subunit_combo)
        opt_layout.addWidget(self.stamp_rot_combo)
        opt_layout.addWidget(self.btn_rot_stamp)
        opt_layout.addWidget(self._lbl_slot)
        opt_layout.addWidget(self._slot_chips_host)
        opt_layout.addWidget(self.quick_slot_combo)
        opt_layout.addWidget(self.btn_add_slot)
        opt_layout.addWidget(self.btn_pick_slot_fabric)
        opt_layout.addWidget(self._lbl_grid)
        opt_layout.addWidget(self.grid_mode_picker)
        opt_layout.addWidget(self.grid_combo)
        opt_layout.addWidget(self.snap_popover_btn)
        opt_layout.addWidget(self.guides_btn)
        opt_layout.addWidget(self._lbl_sym)
        opt_layout.addWidget(self.symmetry_combo)
        opt_layout.addWidget(self._erase_inline_label)
        opt_layout.addWidget(self._eyedropper_inline_label)
        opt_layout.addStretch(1)

        self.btn_undo = make_icon_action_button(
            "undo", "Undo (Ctrl+Z) — undo the last block edit", dark_mode=self._dark_mode
        )
        self.btn_redo = make_icon_action_button(
            "redo", "Redo (Ctrl+Shift+Z) — redo the undone block edit", dark_mode=self._dark_mode
        )
        self.btn_clear = make_icon_action_button(
            "trash",
            "Clear Canvas — reset the block canvas back to a single blank square",
            dark_mode=self._dark_mode,
        )
        self.btn_undo.clicked.connect(self._on_undo)
        self.btn_redo.clicked.connect(self._on_redo)
        self.btn_clear.clicked.connect(self._on_clear)

        self.btn_rotate_block = make_icon_action_button(
            "rotate_cw", "Rotate Whole Block 90° Clockwise", dark_mode=self._dark_mode
        )
        self.btn_rotate_block.clicked.connect(self._on_rotate_block)
        self.btn_flip_h = make_icon_action_button(
            "flip_h", "Flip Whole Block Horizontally", dark_mode=self._dark_mode
        )
        self.btn_flip_h.clicked.connect(lambda: self._on_flip_block(vertical=False))
        self.btn_flip_v = make_icon_action_button(
            "flip_v", "Flip Whole Block Vertically", dark_mode=self._dark_mode
        )
        self.btn_flip_v.clicked.connect(lambda: self._on_flip_block(vertical=True))

        self.btn_zoom_out = make_icon_action_button(
            "zoom_out", "Zoom Out (Ctrl+-) — zoom out the block canvas", dark_mode=self._dark_mode
        )
        self.btn_zoom_fit = make_icon_action_button(
            "zoom_fit",
            "Fit Canvas (Ctrl+0) — fit the entire block in view",
            dark_mode=self._dark_mode,
        )
        self.btn_zoom_in = make_icon_action_button(
            "zoom_in", "Zoom In (Ctrl++) — zoom in for precise drafting", dark_mode=self._dark_mode
        )
        self.btn_zoom_out.clicked.connect(self.canvas.zoom_out)
        self.btn_zoom_fit.clicked.connect(self.canvas.fit_view)
        self.btn_zoom_in.clicked.connect(self.canvas.zoom_in)

        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_undo)
        opt_layout.addWidget(self.btn_redo)
        opt_layout.addWidget(self.btn_clear)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_rotate_block)
        opt_layout.addWidget(self.btn_flip_h)
        opt_layout.addWidget(self.btn_flip_v)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_zoom_out)
        opt_layout.addWidget(self.btn_zoom_fit)
        opt_layout.addWidget(self.btn_zoom_in)

        # ---- Right Scrollable Studio Inspector + Resizable QSplitter ----
        self.inspector_scroll = self._build_inspector_panel(
            palette,
            initial_block=initial_block,
            edit_in_place=edit_in_place,
        )
        self.workspace_splitter = build_studio_splitter(
            self.canvas, self.inspector_scroll, initial_sizes=(700, 380)
        )

        workspace_row = QHBoxLayout()
        workspace_row.setContentsMargins(0, 0, 0, 0)
        workspace_row.setSpacing(0)
        workspace_row.addWidget(tool_rail)
        workspace_row.addWidget(self.workspace_splitter, 1)

        # ---- Bottom Studio Status Bar & Action Footer ----
        footer, footer_layout, self.hint_label, self.zoom_label = build_studio_footer(
            palette, initial_hint=TOOL_HINTS[BlockEditorTool.DRAW_SEAM]
        )
        self.precision_hud = PrecisionHudLabel(footer)
        footer_layout.insertWidget(1, self.precision_hud)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.save_btn = QPushButton(
            "Save Changes" if self._edit_source_id is not None else "Save to Block Library"
        )
        self.save_btn.setProperty("primary", True)
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._on_save_only)
        self._save_btn = self.save_btn

        self.save_as_new_btn = QPushButton("Save As New")
        self.save_as_new_btn.setToolTip(
            "Save as a brand-new block in your Library without overwriting the original"
        )
        self.save_as_new_btn.setVisible(self._edit_source_id is not None)
        self.save_as_new_btn.setEnabled(self._edit_source_id is not None)
        self.save_as_new_btn.clicked.connect(self._on_save_as_new)

        self.save_use_btn = QPushButton("Save && Use on Quilt")
        self.save_use_btn.setToolTip(
            "Save block to your Library, select it, and switch to Place Block tool"
        )
        self.save_use_btn.clicked.connect(self._on_save_and_use)

        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.save_as_new_btn)
        btn_row.addWidget(self.save_use_btn)
        btn_row.addWidget(self.cancel_btn)
        footer_layout.addLayout(btn_row)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(options_bar)
        root.addLayout(workspace_row, 1)
        root.addWidget(footer)

        # Guarded Shortcuts (never hijack typing in Name, Search, or SpinBoxes)
        bind_standard_studio_shortcuts(
            self,
            on_undo=self._on_undo,
            on_redo=self._on_redo,
            on_fit=self.canvas.fit_view,
            on_zoom_in=self.canvas.zoom_in,
            on_zoom_out=self.canvas.zoom_out,
        )
        QShortcut(QKeySequence("S"), self, activated=lambda: self._select_tool_btn(self.btn_draw))
        QShortcut(QKeySequence("C"), self, activated=lambda: self._select_tool_btn(self.btn_curve))
        QShortcut(QKeySequence("U"), self, activated=lambda: self._select_tool_btn(self.btn_stamp))
        QShortcut(QKeySequence("P"), self, activated=lambda: self._select_tool_btn(self.btn_paint))
        QShortcut(
            QKeySequence("I"),
            self,
            activated=lambda: self._select_tool_btn(self.btn_eyedropper),
        )
        QShortcut(QKeySequence("E"), self, activated=lambda: self._select_tool_btn(self.btn_erase))
        QShortcut(
            QKeySequence("V"), self, activated=lambda: self._select_tool_btn(self.btn_vertices)
        )
        QShortcut(
            QKeySequence("O"), self, activated=lambda: self._select_tool_btn(self.btn_offset)
        )
        QShortcut(
            QKeySequence("G"),
            self,
            activated=lambda: self._select_tool_btn(self.btn_construction),
        )
        QShortcut(QKeySequence("H"), self, activated=self._shortcut_toggle_ref_hidden)
        QShortcut(QKeySequence("R"), self, activated=self._on_cycle_stamp_rotation)
        for slot_num in range(1, 10):
            QShortcut(
                QKeySequence(str(slot_num)),
                self,
                activated=lambda s=slot_num: self._shortcut_select_slot(s),
            )

        self.canvas.state_changed.connect(self._sync_ui)
        self.canvas.status_hint_changed.connect(self.hint_label.setText)
        self.canvas.stamp_rotation_changed.connect(self._sync_stamp_rot_combo)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.slot_sampled.connect(self._on_slot_sampled)
        self.canvas.hud_updated.connect(self._on_hud_updated)
        self.name_edit.textChanged.connect(self._sync_ui)

        self._rebuild_slot_controls(active_slot=1)
        self._update_contextual_options(BlockEditorTool.DRAW_SEAM)
        self._sync_grid_controls()
        self._sync_ui()

    @property
    def use_after_save(self) -> bool:
        return self._use_after_save

    @property
    def save_as_new(self) -> bool:
        return self._save_as_new

    def _is_typing_in_input(self) -> bool:
        return is_text_input_focused(self)

    def _select_tool_btn(self, btn: QPushButton) -> None:
        if self._is_typing_in_input():
            return
        btn.click()

    def _shortcut_select_slot(self, slot: int) -> None:
        if self._is_typing_in_input():
            return
        if 1 <= slot <= self._slot_count:
            self._set_active_slot(slot)

    def _shortcut_toggle_ref_hidden(self) -> None:
        if self._is_typing_in_input():
            return
        if self.canvas.has_reference_image:
            self.hide_ref_btn.toggle()

    def _on_zoom_changed(self, factor: float) -> None:
        self.zoom_label.setText(f"Zoom: {round(factor * 100.0)}%")

    def _on_hud_updated(
        self, pt_norm: object, snap_kind: str, anchor_norm: object, numeric_hint: str
    ) -> None:
        self.precision_hud.update_readout(
            pt_norm,  # type: ignore[arg-type]
            width_in=self.canvas.block_width_in,
            height_in=self.canvas.block_height_in,
            snap_kind=snap_kind,
            anchor_norm=anchor_norm,  # type: ignore[arg-type]
            numeric_hint=numeric_hint,
        )

    def _on_grid_mode_spec_changed(self, spec: object) -> None:
        self.canvas.set_grid_spec(spec)  # type: ignore[arg-type]
        self._update_contextual_options(self.canvas.tool)

    def _add_guide_prompt(self, orientation: str) -> None:
        guide = prompt_add_ruler_guide(
            self,
            width_in=self.canvas.block_width_in,
            height_in=self.canvas.block_height_in,
            orientation=orientation,
        )
        if guide is not None:
            self.canvas.add_ruler_guide(guide)

    def _update_contextual_options(self, tool: BlockEditorTool) -> None:
        self.tool_badge.setText(BLOCK_TOOL_TITLES[tool])
        show_grid = tool in (
            BlockEditorTool.DRAW_SEAM,
            BlockEditorTool.DRAW_CURVE,
            BlockEditorTool.STAMP_UNIT,
            BlockEditorTool.EDIT_VERTICES,
            BlockEditorTool.CONSTRUCTION,
        )
        show_rect_combo = show_grid and self.canvas.grid_spec.mode == "rectangular"
        show_snap_opts = tool in (
            BlockEditorTool.DRAW_SEAM,
            BlockEditorTool.DRAW_CURVE,
            BlockEditorTool.EDIT_VERTICES,
            BlockEditorTool.CONSTRUCTION,
        )
        show_stamp = tool == BlockEditorTool.STAMP_UNIT
        if show_stamp:
            show_grid = False
            show_rect_combo = False
        show_slots = tool == BlockEditorTool.PAINT_SLOT
        show_sym = tool in (
            BlockEditorTool.DRAW_SEAM,
            BlockEditorTool.DRAW_CURVE,
            BlockEditorTool.STAMP_UNIT,
            BlockEditorTool.OFFSET_SEAM,
        )
        show_erase_hint = tool == BlockEditorTool.ERASE_SEAM
        show_eye_hint = tool == BlockEditorTool.EYEDROPPER

        apply_visibility_map(
            (
                (self._lbl_grid, show_grid),
                (self.grid_mode_picker, show_grid),
                (self.grid_combo, show_rect_combo),
                (self.snap_popover_btn, show_snap_opts),
                (self.guides_btn, show_snap_opts or tool == BlockEditorTool.OFFSET_SEAM),
                (self._lbl_unit, show_stamp),
                (self.subunit_combo, show_stamp),
                (self.stamp_rot_combo, show_stamp),
                (self.btn_rot_stamp, show_stamp),
                (self._lbl_slot, show_slots),
                (self._slot_chips_host, show_slots),
                (self.quick_slot_combo, show_slots and self._slot_count > MAX_QUICK_SLOT_CHIPS),
                (self.btn_add_slot, show_slots),
                (self.btn_pick_slot_fabric, show_slots),
                (self._lbl_sym, show_sym),
                (self.symmetry_combo, show_sym),
                (self._erase_inline_label, show_erase_hint),
                (self._eyedropper_inline_label, show_eye_hint),
            )
        )

    def set_tool(self, tool: BlockEditorTool) -> None:
        self.canvas.cancel_active_interaction()
        self.canvas.tool = tool
        self.hint_label.setText(TOOL_HINTS[tool])
        self._update_contextual_options(tool)
        btn_map = {
            BlockEditorTool.DRAW_SEAM: self.btn_draw,
            BlockEditorTool.DRAW_CURVE: self.btn_curve,
            BlockEditorTool.STAMP_UNIT: self.btn_stamp,
            BlockEditorTool.PAINT_SLOT: self.btn_paint,
            BlockEditorTool.EYEDROPPER: self.btn_eyedropper,
            BlockEditorTool.ERASE_SEAM: self.btn_erase,
            BlockEditorTool.EDIT_VERTICES: self.btn_vertices,
            BlockEditorTool.OFFSET_SEAM: self.btn_offset,
            BlockEditorTool.CONSTRUCTION: self.btn_construction,
        }
        target_btn = btn_map.get(tool)
        if target_btn is not None and not target_btn.isChecked():
            target_btn.setChecked(True)

    def _sync_ui(self) -> None:
        self.btn_undo.setEnabled(self.state.can_undo)
        self.btn_redo.setEnabled(self.state.can_redo)
        slots = sorted({p.color_slot for p in self.state.patches})
        ratio_lbl = self._preview_block_for_sizing().aspect_label()
        self.aspect_badge.setText(f"({ratio_lbl})")
        self.stats_label.setText(
            f"Patches: {len(self.state.patches)}  •  Color Slots: {len(slots)}"
        )
        self._update_sewability_readout()
        self._refresh_slot_palette_ui()
        can_save = bool(self.name_edit.text().strip()) and bool(self.state.patches)
        for btn in (self.save_btn, self.save_use_btn):
            btn.setEnabled(can_save)
        if self._edit_source_id is not None:
            self.save_as_new_btn.setEnabled(can_save)
        self.repeat_preview.update()

    def build_block(self) -> Block:
        blk = self.state.to_block(
            name=self.name_edit.text().strip(),
            source_library_id=None if self._save_as_new else self._edit_source_id,
        )
        sugg_w = self.suggested_size_spin.value()
        sugg_h = self.suggested_height_spin.value()
        min_w = self.min_size_spin.value()
        min_h = self.min_height_spin.value()
        is_rect = self.state.grid_cols != self.state.grid_rows
        is_poly = self.state.geometry_family in BLOCK_GEOMETRY_ASPECT_RATIOS
        ratio = (
            1.0 / BLOCK_GEOMETRY_ASPECT_RATIOS[self.state.geometry_family]
            if is_poly
            else (self.state.grid_rows / float(self.state.grid_cols))
        )

        blk.suggested_size_in = sugg_w if sugg_w > 0.0 else None
        if blk.suggested_size_in is not None:
            eff_sh = sugg_h if sugg_h > 0.0 else round(sugg_w * ratio * 4.0) / 4.0
            blk.suggested_height_in = (
                eff_sh if (is_rect or is_poly or abs(eff_sh - sugg_w) > 1e-4) else None
            )
        else:
            blk.suggested_height_in = None

        blk.min_size_in = min_w if min_w > 0.0 else None
        if blk.min_size_in is not None:
            eff_mh = min_h if min_h > 0.0 else round(min_w * ratio * 4.0) / 4.0
            blk.min_height_in = (
                eff_mh if (is_rect or is_poly or abs(eff_mh - min_w) > 1e-4) else None
            )
        else:
            blk.min_height_in = None

        if (
            blk.suggested_size_in is not None
            and blk.min_size_in is not None
            and blk.min_size_in > blk.suggested_size_in
        ):
            blk.min_size_in = blk.suggested_size_in
        if (
            blk.suggested_height_in is not None
            and blk.min_height_in is not None
            and blk.min_height_in > blk.suggested_height_in
        ):
            blk.min_height_in = blk.suggested_height_in
        blk.slot_specs = slot_specs_from_fabrics(
            blk.color_slots(), self._slot_fabrics, self._slot_labels
        )
        return blk
