from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import (
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QButtonGroup,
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
    QScrollArea,
    QSlider,
    QSpinBox,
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
    BLOCK_GEOMETRY_FAMILIES,
    BLOCK_GEOMETRY_LABELS,
    Block,
    Fabric,
    make_sketch_fabric,
)
from gracie_blue.ui.block_designer.canvas import BlockEditorCanvas
from gracie_blue.ui.block_designer.dialog_actions import BlockDialogActionsMixin
from gracie_blue.ui.block_designer.repeat_preview import BlockRepeatPreview
from gracie_blue.ui.block_designer.tools import (
    BLOCK_TOOL_TITLES,
    TOOL_HINTS,
    BlockEditorTool,
)
from gracie_blue.ui.icons import (
    DEFAULT_SLOT_COLORS,
    render_ui_icon,
)
from gracie_blue.ui.properties_panel import CollapsibleSection
from gracie_blue.ui.theme import get_studio_palette
from gracie_blue.ui.widgets_common import make_vsep as _make_vsep


class BlockDesignerDialog(BlockDialogActionsMixin, QDialog):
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
        self.resize(1060, 720)

        self._edit_source_id: int | None = (
            initial_block.source_library_id
            if (edit_in_place and initial_block is not None and not initial_block.is_builtin)
            else None
        )
        self._library_blocks: list[Block] = list(library_blocks or [])
        self._library_fabrics: list[Fabric] = list(fabrics or [])
        self._stash_ids: set[int] = set(stash_ids or ())
        default_slot_names = ("Indigo", "Snow", "Ochre", "Sage", "Terracotta", "Slate")
        self._slot_fabrics: dict[int, Fabric] = {
            slot_num: make_sketch_fabric(
                hex_col,
                default_slot_names[(slot_num - 1) % len(default_slot_names)],
            )
            for slot_num, hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1)
        }
        self._dark_mode: bool = (
            bool(dark_mode)
            if dark_mode is not None
            else (getattr(parent, "current_theme", "light") == "dark")
        )
        palette = get_studio_palette("dark" if self._dark_mode else "light")

        self.state = BlockDesignerState(grid_cols=4, grid_rows=4)
        if initial_block is not None:
            self.state.load_from_block(initial_block)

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

        # ---- Left Vertical Icon-First Tool Rail (matches MainWindow) ----
        tool_rail = QWidget()
        tool_rail.setFixedWidth(46)
        tool_rail.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-right: 1px solid {palette.border};"
        )
        rail_layout = QVBoxLayout(tool_rail)
        rail_layout.setContentsMargins(6, 8, 6, 8)
        rail_layout.setSpacing(6)

        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        self.btn_draw = self._make_tool_btn(
            "draw_seam",
            "Draw Seam (S) — drag between snap dots to slice patches with a straight seam",
            BlockEditorTool.DRAW_SEAM,
        )
        self.btn_curve = self._make_tool_btn(
            "draw_curve",
            "Draw Curve (C) — drag endpoints, then move mouse and click to bend a curved seam",
            BlockEditorTool.DRAW_CURVE,
        )
        self.btn_stamp = self._make_tool_btn(
            "stamp_unit",
            "Stamp Sub-Unit (U) — click a grid cell to stamp HST, QST, Flying Geese, or curves",
            BlockEditorTool.STAMP_UNIT,
        )
        self.btn_paint = self._make_tool_btn(
            "paint_slot",
            "Paint Color Slot (P) — click or drag across patches to assign the active fabric slot",
            BlockEditorTool.PAINT_SLOT,
        )
        self.btn_erase = self._make_tool_btn(
            "erase",
            "Erase Seam (E) — click any seam or curved path to remove it",
            BlockEditorTool.ERASE_SEAM,
        )
        self.btn_draw.setChecked(True)

        for btn in (self.btn_draw, self.btn_curve, self.btn_stamp, self.btn_paint, self.btn_erase):
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)

        # ---- Top Context-Sensitive Options Bar (matches MainWindow ToolOptionsBar) ----
        options_bar = QWidget()
        options_bar.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-bottom: 1px solid {palette.border};"
        )
        opt_layout = QHBoxLayout(options_bar)
        opt_layout.setContentsMargins(10, 5, 10, 5)
        opt_layout.setSpacing(6)

        self.tool_badge = QLabel(BLOCK_TOOL_TITLES[BlockEditorTool.DRAW_SEAM])
        self.tool_badge.setToolTip("Active drafting tool — switch using the left rail or shortcuts")
        badge_bg = "#323742" if self._dark_mode else "#E2E8F0"
        badge_fg = "#F3F4F6" if self._dark_mode else "#1E293B"
        self.tool_badge.setStyleSheet(
            f"font-weight: 600; padding: 3px 8px; border-radius: 3px; "
            f"background-color: {badge_bg}; color: {badge_fg}; border: none;"
        )
        opt_layout.addWidget(self.tool_badge)

        # Contextual Draw / Stamp / Paint widgets
        self._lbl_grid = QLabel("Grid:")
        self._lbl_grid.setStyleSheet("border: none;")
        self.grid_combo = QComboBox()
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

        self.half_step_check = QCheckBox("Half-Step")
        self.half_step_check.setStyleSheet("border: none;")
        self.half_step_check.setToolTip("Add midpoint snap dots between every grid intersection")
        self.half_step_check.toggled.connect(self._on_half_step_toggled)

        self.freehand_check = QCheckBox("Freehand")
        self.freehand_check.setStyleSheet("border: none;")
        self.freehand_check.setToolTip("Disable grid snapping to trace organic/improv shapes")
        self.freehand_check.toggled.connect(self._on_freehand_toggled)

        self._lbl_unit = QLabel("Unit:")
        self._lbl_unit.setStyleSheet("border: none;")
        self.subunit_combo = QComboBox()
        for label, kind in (
            ("Square", SubUnitKind.SQUARE),
            ("Half-Square Triangle (HST)", SubUnitKind.HST),
            ("Quarter-Square Triangle (QST)", SubUnitKind.QST),
            ("Flying Geese", SubUnitKind.FLYING_GEESE),
            ("Half Split", SubUnitKind.HALF_SPLIT),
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

        self.btn_rot_stamp = self._make_icon_action_btn(
            "rotate_cw", "Rotate Stamp Unit 90° Clockwise (R)"
        )
        self.btn_rot_stamp.clicked.connect(self._on_cycle_stamp_rotation)

        self._lbl_slot = QLabel("Slot:")
        self._lbl_slot.setStyleSheet("border: none;")
        self._slot_group = QButtonGroup(self)
        self._slot_group.setExclusive(True)
        self.slot_buttons: list[QPushButton] = []
        for slot_num, _hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1):
            sbtn = QPushButton(str(slot_num))
            sbtn.setCheckable(True)
            sbtn.setFixedSize(26, 24)
            sbtn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            sbtn.customContextMenuRequested.connect(
                lambda _pos, s=slot_num: self.pick_slot_fabric(s)
            )
            sbtn.clicked.connect(lambda _c=False, s=slot_num: self._set_active_slot(s))
            self._slot_group.addButton(sbtn, slot_num)
            self.slot_buttons.append(sbtn)
        self.slot_buttons[0].setChecked(True)

        self.btn_pick_slot_fabric = QPushButton("Fabric / Color…")
        self.btn_pick_slot_fabric.setToolTip(
            "Assign any Library Fabric or custom Sketch Color to the active slot "
            "(you can also right-click any slot chip 1–6)"
        )
        self.btn_pick_slot_fabric.setIconSize(QSize(16, 16))
        self.btn_pick_slot_fabric.clicked.connect(
            lambda: self.pick_slot_fabric(self.canvas.active_color_slot)
        )

        self._lbl_sym = QLabel("Symmetry:")
        self._lbl_sym.setStyleSheet("border: none;")
        self.symmetry_combo = QComboBox()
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
        self._erase_inline_label.setStyleSheet(
            f"color: {palette.text_secondary}; border: none;"
        )

        # Assemble contextual controls into top bar
        opt_layout.addWidget(self._lbl_unit)
        opt_layout.addWidget(self.subunit_combo)
        opt_layout.addWidget(self.stamp_rot_combo)
        opt_layout.addWidget(self.btn_rot_stamp)
        opt_layout.addWidget(self._lbl_slot)
        for sbtn in self.slot_buttons:
            opt_layout.addWidget(sbtn)
        opt_layout.addWidget(self.btn_pick_slot_fabric)
        opt_layout.addWidget(self._lbl_grid)
        opt_layout.addWidget(self.grid_combo)
        opt_layout.addWidget(self.half_step_check)
        opt_layout.addWidget(self.freehand_check)
        opt_layout.addWidget(self._lbl_sym)
        opt_layout.addWidget(self.symmetry_combo)
        opt_layout.addWidget(self._erase_inline_label)
        opt_layout.addStretch(1)

        # Global action buttons on the right of the top options bar
        self.btn_undo = self._make_icon_action_btn(
            "undo", "Undo (Ctrl+Z) — undo the last block edit"
        )
        self.btn_redo = self._make_icon_action_btn(
            "redo", "Redo (Ctrl+Shift+Z) — redo the undone block edit"
        )
        self.btn_clear = self._make_icon_action_btn(
            "trash", "Clear Canvas — reset the block canvas back to a single blank square"
        )
        self.btn_undo.clicked.connect(self._on_undo)
        self.btn_redo.clicked.connect(self._on_redo)
        self.btn_clear.clicked.connect(self._on_clear)

        self.btn_rotate_block = self._make_icon_action_btn(
            "rotate_cw", "Rotate Whole Block 90° Clockwise"
        )
        self.btn_rotate_block.clicked.connect(self._on_rotate_block)
        self.btn_flip_h = self._make_icon_action_btn(
            "flip_h", "Flip Whole Block Horizontally"
        )
        self.btn_flip_h.clicked.connect(lambda: self._on_flip_block(vertical=False))
        self.btn_flip_v = self._make_icon_action_btn(
            "flip_v", "Flip Whole Block Vertically"
        )
        self.btn_flip_v.clicked.connect(lambda: self._on_flip_block(vertical=True))

        self.btn_zoom_out = self._make_icon_action_btn(
            "zoom_out", "Zoom Out (Ctrl+-) — zoom out the block canvas"
        )
        self.btn_zoom_fit = self._make_icon_action_btn(
            "zoom_fit", "Fit Canvas (Ctrl+0) — fit the entire block in view"
        )
        self.btn_zoom_in = self._make_icon_action_btn(
            "zoom_in", "Zoom In (Ctrl++) — zoom in for precise drafting"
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

        # ---- Right Scrollable Studio Inspector (CollapsibleSections, matches PropertiesPanel) ----
        inspector_scroll = QScrollArea()
        inspector_scroll.setWidgetResizable(True)
        inspector_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inspector_scroll.setFixedWidth(332)
        inspector_scroll.setStyleSheet(
            f"QScrollArea {{ background-color: {palette.surface_bg}; "
            f"border: none; border-left: 1px solid {palette.border}; }}"
        )

        inspector_host = QWidget()
        inspector_host.setStyleSheet(f"background-color: {palette.surface_bg};")
        right_col = QVBoxLayout(inspector_host)
        right_col.setContentsMargins(10, 8, 10, 10)
        right_col.setSpacing(10)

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

        # 2b. Slot Fabrics & Sketch Colors (live preview palette for slots 1-6)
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
        for slot_num in range(1, len(DEFAULT_SLOT_COLORS) + 1):
            row_btn = QPushButton()
            row_btn.setIconSize(QSize(18, 18))
            row_btn.setStyleSheet("text-align: left; padding: 3px 6px;")
            row_btn.setToolTip(
                f"Click to choose a Library Fabric or Sketch Color for Slot {slot_num}"
            )
            row_btn.clicked.connect(lambda _c=False, s=slot_num: self.pick_slot_fabric(s))
            sp_layout.addWidget(row_btn)
            self._slot_row_buttons[slot_num] = row_btn

        sp_actions = QHBoxLayout()
        sp_actions.setSpacing(4)
        self.btn_match_slot_fabric = QPushButton("Match Closest…")
        self.btn_match_slot_fabric.setToolTip(
            "Find the closest real library or stash fabric for the active slot's color"
        )
        self.btn_match_slot_fabric.setEnabled(bool(self._library_fabrics))
        self.btn_match_slot_fabric.clicked.connect(self._on_match_active_slot_fabric)
        self.btn_reset_slots = QPushButton("Reset")
        self.btn_reset_slots.setToolTip("Reset slots 1–6 to default preview colors")
        self.btn_reset_slots.clicked.connect(self._on_reset_slot_fabrics)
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
        self.clear_ref_btn = QPushButton("Clear")
        self.clear_ref_btn.setEnabled(False)
        self.clear_ref_btn.clicked.connect(self._on_clear_reference_image)
        ref_btn_row.addWidget(self.load_ref_btn, 1)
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

        # ---- Main Workspace Row (Tool Rail | Canvas | Inspector) ----
        workspace_row = QHBoxLayout()
        workspace_row.setContentsMargins(0, 0, 0, 0)
        workspace_row.setSpacing(0)
        workspace_row.addWidget(tool_rail)
        workspace_row.addWidget(self.canvas, 1)
        workspace_row.addWidget(inspector_scroll)

        # ---- Bottom Studio Status Bar & Action Footer ----
        footer = QWidget()
        footer.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-top: 1px solid {palette.border};"
        )
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(10, 6, 10, 8)
        footer_layout.setSpacing(6)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        self.hint_label = QLabel(TOOL_HINTS[BlockEditorTool.DRAW_SEAM])
        self.hint_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
        self.zoom_label = QLabel("Zoom: 100%")
        self.zoom_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
        status_row.addWidget(self.hint_label, 1)
        status_row.addWidget(self.zoom_label)
        footer_layout.addLayout(status_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self._save_btn = buttons.button(QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer_layout.addWidget(buttons)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(options_bar)
        root.addLayout(workspace_row, 1)
        root.addWidget(footer)

        # Shortcuts (single-letter/digit shortcuts guarded against text inputs!)
        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self._on_undo)
        QShortcut(QKeySequence.StandardKey.Redo, self, activated=self._on_redo)
        QShortcut(QKeySequence("Ctrl+0"), self, activated=self.canvas.fit_view)
        QShortcut(QKeySequence("Ctrl++"), self, activated=self.canvas.zoom_in)
        QShortcut(QKeySequence("Ctrl+="), self, activated=self.canvas.zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self, activated=self.canvas.zoom_out)
        QShortcut(QKeySequence("S"), self, activated=lambda: self._select_tool_btn(self.btn_draw))
        QShortcut(QKeySequence("C"), self, activated=lambda: self._select_tool_btn(self.btn_curve))
        QShortcut(QKeySequence("U"), self, activated=lambda: self._select_tool_btn(self.btn_stamp))
        QShortcut(QKeySequence("P"), self, activated=lambda: self._select_tool_btn(self.btn_paint))
        QShortcut(QKeySequence("E"), self, activated=lambda: self._select_tool_btn(self.btn_erase))
        QShortcut(QKeySequence("R"), self, activated=self._on_cycle_stamp_rotation)
        for slot_num in range(1, len(DEFAULT_SLOT_COLORS) + 1):
            QShortcut(
                QKeySequence(str(slot_num)),
                self,
                activated=lambda s=slot_num: self._shortcut_select_slot(s),
            )

        self.canvas.state_changed.connect(self._sync_ui)
        self.canvas.status_hint_changed.connect(self.hint_label.setText)
        self.canvas.stamp_rotation_changed.connect(self._sync_stamp_rot_combo)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.name_edit.textChanged.connect(self._sync_ui)

        self._refresh_slot_palette_ui()
        self._update_contextual_options(BlockEditorTool.DRAW_SEAM)
        self._sync_grid_controls()
        self._sync_ui()

    def _is_typing_in_input(self) -> bool:
        return self.name_edit.hasFocus() or self.template_search_edit.hasFocus()

    def _make_tool_btn(
        self,
        icon_name: str,
        tooltip: str,
        tool: BlockEditorTool,
    ) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setCheckable(True)
        btn.setIcon(render_ui_icon(icon_name, size=18, dark_mode=self._dark_mode))
        btn.setIconSize(QSize(18, 18))
        btn.setFixedSize(34, 32)
        btn.setToolTip(tooltip)
        btn.clicked.connect(lambda _c=False, t=tool: self.set_tool(t))
        self._tool_group.addButton(btn)
        return btn

    def _make_icon_action_btn(self, icon_name: str, tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setIcon(render_ui_icon(icon_name, size=16, dark_mode=self._dark_mode))
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 26)
        btn.setToolTip(tooltip)
        return btn

    def _select_tool_btn(self, btn: QPushButton) -> None:
        if self._is_typing_in_input():
            return
        btn.click()

    def _shortcut_select_slot(self, slot: int) -> None:
        if self._is_typing_in_input():
            return
        if 1 <= slot <= len(self.slot_buttons):
            self.slot_buttons[slot - 1].setChecked(True)
        self._set_active_slot(slot)

    def _on_zoom_changed(self, factor: float) -> None:
        self.zoom_label.setText(f"Zoom: {round(factor * 100.0)}%")

    def _update_contextual_options(self, tool: BlockEditorTool) -> None:
        self.tool_badge.setText(BLOCK_TOOL_TITLES[tool])
        show_grid = tool in (
            BlockEditorTool.DRAW_SEAM,
            BlockEditorTool.DRAW_CURVE,
            BlockEditorTool.STAMP_UNIT,
        )
        show_snap_opts = tool in (BlockEditorTool.DRAW_SEAM, BlockEditorTool.DRAW_CURVE)
        show_stamp = tool == BlockEditorTool.STAMP_UNIT
        show_slots = tool == BlockEditorTool.PAINT_SLOT
        show_sym = tool != BlockEditorTool.ERASE_SEAM
        show_erase_hint = tool == BlockEditorTool.ERASE_SEAM

        self._lbl_grid.setVisible(show_grid)
        self.grid_combo.setVisible(show_grid)
        self.half_step_check.setVisible(show_snap_opts)
        self.freehand_check.setVisible(show_snap_opts)

        self._lbl_unit.setVisible(show_stamp)
        self.subunit_combo.setVisible(show_stamp)
        self.stamp_rot_combo.setVisible(show_stamp)
        self.btn_rot_stamp.setVisible(show_stamp)

        self._lbl_slot.setVisible(show_slots)
        for sbtn in self.slot_buttons:
            sbtn.setVisible(show_slots)
        self.btn_pick_slot_fabric.setVisible(show_slots)

        self._lbl_sym.setVisible(show_sym)
        self.symmetry_combo.setVisible(show_sym)
        self._erase_inline_label.setVisible(show_erase_hint)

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
            BlockEditorTool.ERASE_SEAM: self.btn_erase,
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
        if self._save_btn is not None:
            self._save_btn.setEnabled(
                bool(self.name_edit.text().strip()) and bool(self.state.patches)
            )
        self.repeat_preview.update()

    def build_block(self) -> Block:
        blk = self.state.to_block(
            name=self.name_edit.text().strip(),
            source_library_id=self._edit_source_id,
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
        return blk
