from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import (
    QColor,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry.block_builder import SymmetryMode
from gracie_blue.geometry.fpp import (
    FPPDesignerState,
    section_label_sort_key,
)
from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
    is_sketch_fabric,
    make_sketch_fabric,
)
from gracie_blue.ui.fpp_designer.canvas import FPPEditorCanvas
from gracie_blue.ui.fpp_designer.dialog_actions import FPPDialogActionsMixin
from gracie_blue.ui.fpp_designer.sections_panel import FPPSectionsPanelWidget
from gracie_blue.ui.fpp_designer.tools import (
    EXTENDED_SLOT_COLORS,
    FPP_TOOL_HINTS,
    FPP_TOOL_TITLES,
    FPPEditorTool,
)
from gracie_blue.ui.icons import (
    DEFAULT_SLOT_COLORS,
    render_fabric_icon,
    render_tool_icon,
    render_ui_icon,
)
from gracie_blue.ui.properties_panel import CollapsibleSection
from gracie_blue.ui.theme import get_studio_palette
from gracie_blue.ui.widgets_common import make_vsep as _make_vsep


class FPPDesignerDialog(FPPDialogActionsMixin, QDialog):
    """Studio-consistent Foundation Paper Piecing Designer Workshop."""

    def __init__(
        self,
        *,
        initial_pattern: FPPPattern | None = None,
        fabrics: list[Fabric] | None = None,
        blocks: list[Block] | None = None,
        stash_ids: set[int] | None = None,
        dark_mode: bool | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._fabrics = list(fabrics or [])
        self._blocks = list(blocks or [])
        self._stash_ids: set[int] = set(stash_ids or ())
        self._fabrics_by_name: dict[str, Fabric] = {f.name: f for f in self._fabrics}
        default_slot_names = ("Indigo", "Snow", "Ochre", "Sage", "Terracotta", "Slate")
        self._slot_fabrics: dict[int, Fabric] = {
            slot_num: make_sketch_fabric(
                hex_col,
                default_slot_names[(slot_num - 1) % len(default_slot_names)],
            )
            for slot_num, hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1)
        }
        self._active_fabric_override: Fabric | None = None
        self._dark_mode: bool = (
            bool(dark_mode)
            if dark_mode is not None
            else (getattr(parent, "current_theme", "light") == "dark")
        )
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        self._editing_library_id: int | None = (
            initial_pattern.source_library_id
            if (initial_pattern is not None and not initial_pattern.is_builtin)
            else None
        )
        self._place_after_save: bool = False
        self._save_as_new: bool = False

        if initial_pattern is not None:
            self._state = FPPDesignerState.from_pattern(initial_pattern)
            if initial_pattern.is_builtin:
                self._state.name = f"{initial_pattern.name} Copy"
        else:
            self._state = FPPDesignerState()

        all_slot_cols = DEFAULT_SLOT_COLORS + EXTENDED_SLOT_COLORS
        self._slot_count: int = max(
            6, max((p.color_slot for p in self._state.pieces), default=6)
        )
        self._slot_fabrics = {
            slot_num: make_sketch_fabric(
                all_slot_cols[(slot_num - 1) % len(all_slot_cols)],
                (
                    default_slot_names[(slot_num - 1) % len(default_slot_names)]
                    if slot_num <= 6
                    else f"Slot {slot_num}"
                ),
            )
            for slot_num in range(1, self._slot_count + 1)
        }

        self._available_sections: list[str] = sorted(
            {"A", "B", "C", "D", "E", "F"} | set(self._state.section_labels()),
            key=section_label_sort_key,
        )

        self.setWindowTitle("FPP Designer Studio — Foundation Paper Piecing")
        self.resize(1180, 760)

        # ---- Left Vertical Icon-First Tool Rail (matches MainWindow & Block Designer) ----
        tool_rail = QWidget()
        tool_rail.setFixedWidth(46)
        tool_rail.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-right: 1px solid {palette.border};"
        )
        rail_layout = QVBoxLayout(tool_rail)
        rail_layout.setContentsMargins(6, 8, 6, 8)
        rail_layout.setSpacing(6)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)

        self.btn_split = self._make_tool_btn(
            render_ui_icon("draw_seam", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.SPLIT_LINE],
            FPPEditorTool.SPLIT_LINE,
        )
        self.btn_section = self._make_tool_btn(
            render_ui_icon("add_layer", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.ASSIGN_SECTION],
            FPPEditorTool.ASSIGN_SECTION,
        )
        self.btn_paint = self._make_tool_btn(
            render_ui_icon("paint_slot", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.PAINT_FABRIC],
            FPPEditorTool.PAINT_FABRIC,
        )
        self.btn_merge = self._make_tool_btn(
            render_ui_icon("erase", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.MERGE_PIECES],
            FPPEditorTool.MERGE_PIECES,
        )
        self.btn_eyedropper = self._make_tool_btn(
            render_tool_icon("eyedropper", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.EYEDROPPER],
            FPPEditorTool.EYEDROPPER,
        )
        self.btn_vertices = self._make_tool_btn(
            render_ui_icon("edit", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.EDIT_VERTICES],
            FPPEditorTool.EDIT_VERTICES,
        )
        self.btn_photo = self._make_tool_btn(
            render_tool_icon("select_cells", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.POSITION_PHOTO],
            FPPEditorTool.POSITION_PHOTO,
        )
        self.btn_split.setChecked(True)
        self.btn_photo.setEnabled(False)

        for btn in (
            self.btn_split,
            self.btn_section,
            self.btn_paint,
            self.btn_merge,
            self.btn_eyedropper,
            self.btn_vertices,
            self.btn_photo,
        ):
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)

        # ---- Center Canvas ----
        self.canvas = FPPEditorCanvas(
            self._state,
            fabrics_by_name=self._fabrics_by_name,
            slot_fabrics=self._slot_fabrics,
            dark_mode=self._dark_mode,
            parent=self,
        )
        self.canvas.state_changed.connect(self._sync_ui_from_state)
        self.canvas.ref_transform_changed.connect(self._sync_ref_controls)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.piece_sampled.connect(self._on_piece_sampled)

        # ---- Top Context-Sensitive Options Bar (matches MainWindow ToolOptionsBar) ----
        options_bar = QWidget()
        options_bar.setStyleSheet(
            f"background-color: {palette.surface_bg}; "
            f"border-bottom: 1px solid {palette.border};"
        )
        opt_layout = QHBoxLayout(options_bar)
        opt_layout.setContentsMargins(10, 5, 10, 5)
        opt_layout.setSpacing(6)

        self.tool_badge = QLabel(FPP_TOOL_TITLES[FPPEditorTool.SPLIT_LINE])
        self.tool_badge.setToolTip("Active FPP drafting tool — switch via left rail or shortcuts")
        badge_bg = "#323742" if self._dark_mode else "#E2E8F0"
        badge_fg = "#F3F4F6" if self._dark_mode else "#1E293B"
        self.tool_badge.setStyleSheet(
            f"font-weight: 600; padding: 3px 8px; border-radius: 3px; "
            f"background-color: {badge_bg}; color: {badge_fg}; border: none;"
        )
        opt_layout.addWidget(self.tool_badge)

        # Contextual: Split Line controls
        self.snap_check = QCheckBox("Snap")
        self.snap_check.setStyleSheet("border: none;")
        self.snap_check.setChecked(True)
        self.snap_check.setToolTip("Snap cut lines to existing vertices, edges, and grid")
        self.snap_check.toggled.connect(self._on_snap_toggled)

        self.grid_combo = QComboBox()
        for lbl, divs in (("Grid Off", 0), ("4×4", 4), ("8×8", 8), ("12×12", 12), ("16×16", 16)):
            self.grid_combo.addItem(lbl, divs)
        self.grid_combo.setCurrentIndex(2)  # 8x8
        self.grid_combo.currentIndexChanged.connect(self._on_grid_changed)

        self.auto_extend_check = QCheckBox("Auto-Extend")
        self.auto_extend_check.setStyleSheet("border: none;")
        self.auto_extend_check.setToolTip(
            "Extend short Split Line drags wall-to-wall across touched pieces without spilling over"
        )
        self.auto_extend_check.toggled.connect(self.canvas.set_auto_extend)

        self.symmetry_combo = QComboBox()
        self.symmetry_combo.setToolTip("Mirror new Split Line seams across block symmetry axes")
        for sym_lbl, sym_mode in (
            ("Sym: Off", SymmetryMode.NONE),
            ("Mirror H", SymmetryMode.MIRROR_H),
            ("Mirror V", SymmetryMode.MIRROR_V),
            ("4-Way", SymmetryMode.MIRROR_4),
        ):
            self.symmetry_combo.addItem(sym_lbl, sym_mode)
        self.symmetry_combo.currentIndexChanged.connect(self._on_symmetry_changed)

        # Contextual: Assign Section quick color-coded chips (unlimited A-Z, AA...)
        self._lbl_quick_sec = QLabel("Section:")
        self._lbl_quick_sec.setStyleSheet("border: none;")
        self._section_chip_group = QButtonGroup(self)
        self._section_chip_group.setExclusive(True)
        self.section_chip_buttons: dict[str, QPushButton] = {}
        self._section_chips_host = QWidget()
        self._section_chips_host.setStyleSheet("border: none;")
        self._section_chips_layout = QHBoxLayout(self._section_chips_host)
        self._section_chips_layout.setContentsMargins(0, 0, 0, 0)
        self._section_chips_layout.setSpacing(4)

        self.quick_section_combo = QComboBox()
        self.quick_section_combo.setToolTip(
            "Select any FPP section (useful when a pattern has many sections)"
        )
        self.quick_section_combo.currentIndexChanged.connect(self._on_quick_section_combo_changed)

        self.quick_add_section_btn = QPushButton("+")
        self.quick_add_section_btn.setFixedSize(26, 24)
        self.quick_add_section_btn.setToolTip(
            "Add Next Section (G, H, … Z, AA…) — unlimited FPP sections"
        )
        self.quick_add_section_btn.clicked.connect(self._on_add_section_from_bar)

        # Contextual: Paint Fabric quick color slot chips (dynamic 1..N)
        self._lbl_quick_slot = QLabel("Slot:")
        self._lbl_quick_slot.setStyleSheet("border: none;")
        self._slot_chip_group = QButtonGroup(self)
        self._slot_chip_group.setExclusive(True)
        self.slot_chip_buttons: list[QPushButton] = []
        self._slot_chips_host = QWidget()
        self._slot_chips_host.setStyleSheet("border: none;")
        self._slot_chips_layout = QHBoxLayout(self._slot_chips_host)
        self._slot_chips_layout.setContentsMargins(0, 0, 0, 0)
        self._slot_chips_layout.setSpacing(4)
        self.quick_slot_combo = QComboBox()
        self.quick_slot_combo.setToolTip(
            "Select any color slot (useful when a pattern uses more than 10 slots)"
        )
        self.quick_slot_combo.currentIndexChanged.connect(self._on_quick_slot_combo_changed)
        self.quick_add_slot_btn = QPushButton("+")
        self.quick_add_slot_btn.setFixedSize(26, 24)
        self.quick_add_slot_btn.setToolTip("Add Next Color Slot (7, 8, 9…)")
        self.quick_add_slot_btn.clicked.connect(self._on_add_slot_from_bar)

        self.btn_pick_fpp_fabric = QPushButton("Fabric / Color…")
        self.btn_pick_fpp_fabric.setIconSize(QSize(16, 16))
        self.btn_pick_fpp_fabric.setToolTip(
            "Choose any Library Fabric or ideal Sketch Color for painting pieces "
            "(right-click any slot chip 1–6 to assign that slot)"
        )
        self.btn_pick_fpp_fabric.clicked.connect(self.pick_active_fabric_or_color)

        # Contextual: Merge / Photo inline helpers
        self._merge_inline_label = QLabel(
            "Click two adjacent pieces to merge across their shared seam"
        )
        self._merge_inline_label.setStyleSheet(
            f"color: {palette.text_secondary}; border: none;"
        )

        self._quick_set_crop_btn = QPushButton("Set && Crop Photo")
        self._quick_set_crop_btn.setToolTip(
            "Commit photo transform and crop cleanly to the FPP frame"
        )
        self._quick_set_crop_btn.clicked.connect(self._on_toggle_set_crop_ref)
        self._quick_fit_photo_btn = QPushButton("Fit Photo")
        self._quick_fit_photo_btn.setToolTip("Scale photo proportionally to fit the FPP frame")
        self._quick_fit_photo_btn.clicked.connect(self.canvas.fit_reference_photo_to_canvas)
        self._quick_reset_photo_btn = QPushButton("100%")
        self._quick_reset_photo_btn.setToolTip("Reset photo to unmodified native 100% scale")
        self._quick_reset_photo_btn.clicked.connect(self.canvas.reset_reference_photo_transform)

        opt_layout.addWidget(self.snap_check)
        opt_layout.addWidget(self.grid_combo)
        opt_layout.addWidget(self.auto_extend_check)
        opt_layout.addWidget(self.symmetry_combo)
        opt_layout.addWidget(self._lbl_quick_sec)
        opt_layout.addWidget(self._section_chips_host)
        opt_layout.addWidget(self.quick_section_combo)
        opt_layout.addWidget(self.quick_add_section_btn)
        opt_layout.addWidget(self._lbl_quick_slot)
        opt_layout.addWidget(self._slot_chips_host)
        opt_layout.addWidget(self.quick_slot_combo)
        opt_layout.addWidget(self.quick_add_slot_btn)
        opt_layout.addWidget(self.btn_pick_fpp_fabric)
        opt_layout.addWidget(self._merge_inline_label)
        opt_layout.addWidget(self._quick_set_crop_btn)
        opt_layout.addWidget(self._quick_fit_photo_btn)
        opt_layout.addWidget(self._quick_reset_photo_btn)
        opt_layout.addStretch(1)

        # Global right-aligned studio actions
        self.undo_btn = self._make_icon_action_btn("undo", "Undo (Ctrl+Z) — undo last FPP edit")
        self.undo_btn.clicked.connect(self._on_undo)
        self.redo_btn = self._make_icon_action_btn("redo", "Redo (Ctrl+Y) — redo undone FPP edit")
        self.redo_btn.clicked.connect(self._on_redo)
        self.clear_btn = self._make_icon_action_btn(
            "trash", "Clear Canvas — reset all seams back to a single blank square (Undoable)"
        )
        self.clear_btn.clicked.connect(self._on_clear_canvas)

        self.show_numbers_check = QCheckBox("Numbers")
        self.show_numbers_check.setStyleSheet("border: none;")
        self.show_numbers_check.setChecked(True)
        self.show_numbers_check.setToolTip("Show or hide section/piece numbers (A1, A2…) on canvas")
        self.show_numbers_check.toggled.connect(self.canvas.set_show_numbers)

        self.wireframe_check = QCheckBox("Wireframe")
        self.wireframe_check.setStyleSheet("border: none;")
        self.wireframe_check.setToolTip(
            "Outline-only mode — make piece fills transparent so tracing photos stay crisp"
        )
        self.wireframe_check.toggled.connect(self.canvas.set_wireframe_mode)

        self.sa_overlay_check = QCheckBox('¼" SA')
        self.sa_overlay_check.setStyleSheet("border: none;")
        self.sa_overlay_check.setToolTip(
            'Preview 1/4" seam-allowance dashed cut lines around each section'
        )
        self.sa_overlay_check.toggled.connect(self.canvas.set_show_seam_allowance)

        self.mirror_preview_check = QCheckBox("Mirror")
        self.mirror_preview_check.setStyleSheet("border: none;")
        self.mirror_preview_check.setToolTip(
            "Preview pattern horizontally mirrored (paper-printing reverse side)"
        )
        self.mirror_preview_check.toggled.connect(self.canvas.set_mirrored_preview)

        self.btn_zoom_out = self._make_icon_action_btn(
            "zoom_out", "Zoom Out (Ctrl+-) — zoom out the FPP canvas"
        )
        self.btn_zoom_fit = self._make_icon_action_btn(
            "zoom_fit", "Fit Canvas (Ctrl+0) — fit entire FPP pattern in view"
        )
        self.btn_zoom_in = self._make_icon_action_btn(
            "zoom_in", "Zoom In (Ctrl++) — zoom in for detailed line splits"
        )
        self.btn_zoom_out.clicked.connect(self.canvas.zoom_out)
        self.btn_zoom_fit.clicked.connect(self.canvas.fit_view)
        self.btn_zoom_in.clicked.connect(self.canvas.zoom_in)

        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.undo_btn)
        opt_layout.addWidget(self.redo_btn)
        opt_layout.addWidget(self.clear_btn)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.show_numbers_check)
        opt_layout.addWidget(self.wireframe_check)
        opt_layout.addWidget(self.sa_overlay_check)
        opt_layout.addWidget(self.mirror_preview_check)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_zoom_out)
        opt_layout.addWidget(self.btn_zoom_fit)
        opt_layout.addWidget(self.btn_zoom_in)

        # ---- Right Scrollable Studio Inspector (Resizable via QSplitter) ----
        self.inspector_scroll = QScrollArea()
        self.inspector_scroll.setWidgetResizable(True)
        self.inspector_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.inspector_scroll.setMinimumWidth(360)
        self.inspector_scroll.setStyleSheet(
            f"QScrollArea {{ background-color: {palette.surface_bg}; "
            f"border: none; border-left: 1px solid {palette.border}; }}"
        )

        self.inspector_host = QWidget()
        self.inspector_host.setStyleSheet(f"background-color: {palette.surface_bg};")
        right_layout = QVBoxLayout(self.inspector_host)
        right_layout.setContentsMargins(10, 8, 10, 10)
        right_layout.setSpacing(10)

        # 1. Pattern Details
        self.details_section = CollapsibleSection("Pattern Details", expanded=True)
        self.details_section.set_dark_mode(self._dark_mode)
        info_form = QFormLayout(self.details_section.body)
        info_form.setContentsMargins(2, 6, 2, 4)
        info_form.setSpacing(6)

        self.name_edit = QLineEdit(self._state.name)
        self.name_edit.setCursorPosition(0)
        self.name_edit.textChanged.connect(self._on_meta_changed)
        dims_row = QHBoxLayout()
        dims_row.setSpacing(6)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 96.0)
        self.width_spin.setDecimals(2)
        self.width_spin.setSuffix('"')
        self.width_spin.setValue(self._state.width_in)
        self.width_spin.valueChanged.connect(self._on_meta_changed)
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(1.0, 96.0)
        self.height_spin.setDecimals(2)
        self.height_spin.setSuffix('"')
        self.height_spin.setValue(self._state.height_in)
        self.height_spin.valueChanged.connect(self._on_meta_changed)
        dims_row.addWidget(self.width_spin)
        dims_row.addWidget(QLabel("×"))
        dims_row.addWidget(self.height_spin)
        dims_row.addStretch(1)
        self.notes_edit = QLineEdit(self._state.notes)
        self.notes_edit.setCursorPosition(0)
        self.notes_edit.setPlaceholderText("Optional assembly or seam notes")
        self.notes_edit.textChanged.connect(self._on_meta_changed)
        info_form.addRow("Name:", self.name_edit)
        info_form.addRow("Finished Size:", dims_row)
        info_form.addRow("Notes:", self.notes_edit)
        right_layout.addWidget(self.details_section)

        # 2. Sections & Y-Seam Validator
        self.sections_section = CollapsibleSection("Sections & Y-Seam Validator", expanded=True)
        self.sections_section.set_dark_mode(self._dark_mode)
        sec_layout = QVBoxLayout(self.sections_section.body)
        sec_layout.setContentsMargins(2, 6, 2, 4)
        sec_layout.setSpacing(6)

        sec_row = QHBoxLayout()
        sec_row.addWidget(QLabel("Active:"))
        self.section_combo = QComboBox()
        self.section_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.section_combo.setMinimumContentsLength(8)
        self.section_combo.currentIndexChanged.connect(self._on_section_combo_changed)
        self.add_section_btn = QPushButton("+ Section")
        self.add_section_btn.setToolTip(
            "Add a new FPP section (unlimited: A–Z, AA, AB…)"
        )
        self.add_section_btn.clicked.connect(self._on_add_section)
        self.auto_number_btn = QPushButton("Auto-Number")
        self.auto_number_btn.setToolTip(
            "Recompute guaranteed straight-line FPP sewing order (1..N) for every valid section"
        )
        self.auto_number_btn.clicked.connect(self._on_auto_number)
        sec_row.addWidget(self.section_combo, 1)
        sec_row.addWidget(self.add_section_btn)
        sec_row.addWidget(self.auto_number_btn)
        sec_layout.addLayout(sec_row)

        self.sections_panel = FPPSectionsPanelWidget(self, dark_mode=self._dark_mode)
        self.sections_panel.active_section_changed.connect(
            self._on_panel_active_section_changed
        )
        self.sections_panel.section_visibility_toggled.connect(
            self._on_panel_visibility_toggled
        )
        self.sections_panel.section_lock_toggled.connect(self._on_panel_lock_toggled)
        self.sections_panel.section_solo_toggled.connect(self._on_panel_solo_toggled)
        self.sections_panel.section_renamed.connect(self._on_panel_section_renamed)
        self.sections_panel.sections_reordered.connect(self._on_panel_sections_reordered)
        self.sections_panel.section_added.connect(self._on_add_section)
        self.sections_panel.section_merged.connect(self._on_panel_section_merged)
        self.sections_panel.section_split_islands.connect(self._on_panel_split_islands)
        self.sections_panel.section_deleted.connect(self._on_panel_delete_section)
        self.sections_panel.piece_selected.connect(self.canvas.set_highlighted_piece)
        self.sections_panel.piece_anchor_requested.connect(self._on_panel_set_anchor)
        self.sections_panel.piece_order_swapped.connect(self._on_panel_swap_piece_order)
        self.sections_panel.piece_moved_to_section.connect(
            self._on_panel_move_piece_to_section
        )
        self.sections_panel.auto_number_requested.connect(self._on_auto_number)
        sec_layout.addWidget(self.sections_panel)

        self.validation_label = QLabel()
        self.validation_label.setWordWrap(True)
        self.validation_label.setStyleSheet("padding: 6px; border-radius: 4px;")
        sec_layout.addWidget(self.validation_label)

        step_row = QHBoxLayout()
        self.step_preview_check = QCheckBox("Step-Through:")
        self.step_preview_check.setToolTip(
            "Walk piece-by-piece inside the active section or step through section assembly"
        )
        self.step_preview_check.toggled.connect(self._sync_step_preview)
        self.step_mode_combo = QComboBox()
        self.step_mode_combo.addItem("Active Section", "section")
        self.step_mode_combo.addItem("Section Assembly", "assembly")
        self.step_mode_combo.setToolTip(
            "Choose between piece-by-piece order inside a section or straight-seam section joins"
        )
        self.step_mode_combo.currentIndexChanged.connect(self._sync_step_preview)
        self.step_label = QLabel("All")
        self.step_label.setWordWrap(True)
        self.step_label.setStyleSheet(f"color: {palette.text_secondary};")
        step_row.addWidget(self.step_preview_check)
        step_row.addWidget(self.step_mode_combo, 1)
        sec_layout.addLayout(step_row)
        sec_layout.addWidget(self.step_label)

        self.step_slider = QSlider(Qt.Orientation.Horizontal)
        self.step_slider.setRange(1, 1)
        self.step_slider.setEnabled(False)
        self.step_slider.valueChanged.connect(self._sync_step_preview)
        sec_layout.addWidget(self.step_slider)
        right_layout.addWidget(self.sections_section)

        # 3. Piece Color / Fabric
        self.paint_section = CollapsibleSection("Piece Color / Fabric", expanded=True)
        self.paint_section.set_dark_mode(self._dark_mode)
        paint_layout = QVBoxLayout(self.paint_section.body)
        paint_layout.setContentsMargins(2, 6, 2, 4)
        paint_layout.setSpacing(6)

        paint_form = QFormLayout()
        paint_form.setContentsMargins(0, 0, 0, 0)
        paint_form.setSpacing(6)

        slot_row = QHBoxLayout()
        slot_row.setSpacing(4)
        self.slot_combo = QComboBox()
        self.slot_combo.currentIndexChanged.connect(self._on_paint_choice_changed)
        self.add_slot_btn = QPushButton("+ Slot")
        self.add_slot_btn.setToolTip("Add another FPP color/fabric slot (7, 8, 9…)")
        self.add_slot_btn.clicked.connect(self._on_add_slot)
        slot_row.addWidget(self.slot_combo, 1)
        slot_row.addWidget(self.add_slot_btn)

        self.active_fabric_btn = QPushButton("Choose Fabric / Color…")
        self.active_fabric_btn.setIconSize(QSize(18, 18))
        self.active_fabric_btn.setStyleSheet("text-align: left; padding: 3px 6px;")
        self.active_fabric_btn.setToolTip(
            "Browse all Library Fabrics (with search & swatch grid) or pick an ideal Sketch Color"
        )
        self.active_fabric_btn.clicked.connect(self.pick_active_fabric_or_color)

        paint_form.addRow("Color Slot:", slot_row)
        paint_form.addRow("Fill:", self.active_fabric_btn)
        paint_layout.addLayout(paint_form)

        fpp_paint_btns = QHBoxLayout()
        fpp_paint_btns.setSpacing(4)
        self.match_closest_fpp_btn = QPushButton("Find Closest Fabric…")
        self.match_closest_fpp_btn.setToolTip(
            "Find the closest real library or stash fabric for the active slot or sketch color"
        )
        self.match_closest_fpp_btn.setEnabled(bool(self._fabrics))
        self.match_closest_fpp_btn.clicked.connect(self._on_match_closest_fpp_fabric)
        self.clear_fabric_override_btn = QPushButton("Use Slot")
        self.clear_fabric_override_btn.setToolTip(
            "Paint pieces using only the slot number without a fixed fabric name override"
        )
        self.clear_fabric_override_btn.clicked.connect(self._on_clear_fabric_override)
        fpp_paint_btns.addWidget(self.match_closest_fpp_btn, 1)
        fpp_paint_btns.addWidget(self.clear_fabric_override_btn)
        paint_layout.addLayout(fpp_paint_btns)
        right_layout.addWidget(self.paint_section)

        # 4. Reference Tracing Photo (collapsed until used; auto-expands when loaded!)
        self.ref_section = CollapsibleSection("Reference Tracing Photo", expanded=False)
        self.ref_section.set_dark_mode(self._dark_mode)
        ref_layout = QVBoxLayout(self.ref_section.body)
        ref_layout.setContentsMargins(2, 6, 2, 4)
        ref_layout.setSpacing(6)

        ref_btns = QHBoxLayout()
        self.load_ref_btn = QPushButton("Load Photo…")
        self.load_ref_btn.setToolTip(
            "Load an unmodified photo to move, scale, and rotate before cropping to the FPP frame"
        )
        self.load_ref_btn.clicked.connect(self._on_load_ref_photo)
        self.set_crop_ref_btn = QPushButton("Set && Crop Photo")
        self.set_crop_ref_btn.setEnabled(False)
        self.set_crop_ref_btn.setToolTip(
            "Lock the photo position and crop it cleanly to the FPP pattern boundary"
        )
        self.set_crop_ref_btn.clicked.connect(self._on_toggle_set_crop_ref)
        self.clear_ref_btn = QPushButton("Clear")
        self.clear_ref_btn.setEnabled(False)
        self.clear_ref_btn.clicked.connect(self._on_clear_ref_photo)
        ref_btns.addWidget(self.load_ref_btn)
        ref_btns.addWidget(self.set_crop_ref_btn)
        ref_btns.addWidget(self.clear_ref_btn)
        ref_layout.addLayout(ref_btns)

        self._syncing_ref_ui = False
        ref_tx_row = QHBoxLayout()
        self.ref_scale_spin = QDoubleSpinBox()
        self.ref_scale_spin.setRange(5.0, 600.0)
        self.ref_scale_spin.setDecimals(0)
        self.ref_scale_spin.setSingleStep(10.0)
        self.ref_scale_spin.setSuffix("%")
        self.ref_scale_spin.setValue(100.0)
        self.ref_scale_spin.setToolTip("Reference photo scale (100% = unmodified native size)")
        self.ref_scale_spin.valueChanged.connect(self._on_ref_spin_changed)

        self.ref_rot_spin = QDoubleSpinBox()
        self.ref_rot_spin.setRange(-180.0, 180.0)
        self.ref_rot_spin.setDecimals(1)
        self.ref_rot_spin.setSingleStep(5.0)
        self.ref_rot_spin.setSuffix("°")
        self.ref_rot_spin.setValue(0.0)
        self.ref_rot_spin.setToolTip("Rotate reference photo to straighten before cropping")
        self.ref_rot_spin.valueChanged.connect(self._on_ref_spin_changed)

        self.ref_fit_btn = QPushButton("Fit")
        self.ref_fit_btn.setToolTip("Proportionally fit photo inside FPP frame (no distortion)")
        self.ref_fit_btn.clicked.connect(self.canvas.fit_reference_photo_to_canvas)
        self.ref_reset_btn = QPushButton("100%")
        self.ref_reset_btn.setToolTip("Reset to unmodified 100% scale, centered, 0° rotation")
        self.ref_reset_btn.clicked.connect(self.canvas.reset_reference_photo_transform)

        ref_tx_row.addWidget(QLabel("Scale:"))
        ref_tx_row.addWidget(self.ref_scale_spin, 1)
        ref_tx_row.addWidget(QLabel("Rot:"))
        ref_tx_row.addWidget(self.ref_rot_spin, 1)
        ref_layout.addLayout(ref_tx_row)

        ref_btn_row = QHBoxLayout()
        ref_btn_row.setSpacing(6)
        self.ref_visible_check = QCheckBox("Show Photo (H)")
        self.ref_visible_check.setChecked(True)
        self.ref_visible_check.setEnabled(False)
        self.ref_visible_check.setToolTip("Temporarily hide or show reference photo (Shortcut H)")
        self.ref_visible_check.toggled.connect(self._on_ref_visible_toggled)
        self.ref_flip_h_check = QCheckBox("Flip H")
        self.ref_flip_h_check.toggled.connect(self._on_ref_flip_toggled)
        ref_btn_row.addWidget(self.ref_fit_btn)
        ref_btn_row.addWidget(self.ref_reset_btn)
        ref_btn_row.addWidget(self.ref_flip_h_check)
        ref_btn_row.addWidget(self.ref_visible_check)
        ref_btn_row.addStretch(1)
        ref_layout.addLayout(ref_btn_row)

        ref_opt_row = QHBoxLayout()
        self.ref_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.ref_opacity_slider.setRange(10, 95)
        self.ref_opacity_slider.setValue(50)
        self.ref_opacity_slider.setToolTip("Reference photo opacity")
        self.ref_opacity_slider.valueChanged.connect(self._on_ref_opacity_changed)
        ref_opt_row.addWidget(QLabel("Opacity:"))
        ref_opt_row.addWidget(self.ref_opacity_slider, 1)
        ref_layout.addLayout(ref_opt_row)
        right_layout.addWidget(self.ref_section)

        # 5. Start From Existing Block (collapsed by default; hidden if no library blocks)
        self.template_section = CollapsibleSection("Start From Block", expanded=False)
        self.template_section.set_dark_mode(self._dark_mode)
        tmpl_layout = QVBoxLayout(self.template_section.body)
        tmpl_layout.setContentsMargins(2, 6, 2, 4)
        tmpl_layout.setSpacing(6)
        self.import_block_combo = QComboBox()
        self.import_block_combo.addItem("Choose a quilt block…", None)
        for blk in self._blocks:
            self.import_block_combo.addItem(blk.name, blk)
        self.import_block_combo.currentIndexChanged.connect(self._on_start_from_block)
        tmpl_layout.addWidget(self.import_block_combo)
        if not self._blocks:
            self.template_section.setVisible(False)
        right_layout.addWidget(self.template_section)
        right_layout.addStretch(1)

        self.inspector_scroll.setWidget(self.inspector_host)

        # ---- Main Workspace Row (Tool Rail | Split[Canvas | Inspector]) ----
        self.workspace_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.workspace_splitter.setChildrenCollapsible(False)
        self.workspace_splitter.addWidget(self.canvas)
        self.workspace_splitter.addWidget(self.inspector_scroll)
        self.workspace_splitter.setStretchFactor(0, 1)
        self.workspace_splitter.setStretchFactor(1, 0)
        self.workspace_splitter.setSizes([700, 420])

        workspace_row = QHBoxLayout()
        workspace_row.setContentsMargins(0, 0, 0, 0)
        workspace_row.setSpacing(0)
        workspace_row.addWidget(tool_rail)
        workspace_row.addWidget(self.workspace_splitter, 1)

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
        self.hint_label = QLabel(FPP_TOOL_HINTS[FPPEditorTool.SPLIT_LINE])
        self.hint_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
        self.zoom_label = QLabel("Zoom: 100%")
        self.zoom_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
        status_row.addWidget(self.hint_label, 1)
        status_row.addWidget(self.zoom_label)
        footer_layout.addLayout(status_row)

        btn_row = QHBoxLayout()
        self.export_pdf_btn = QPushButton("Export Mirrored FPP PDF…")
        self.export_pdf_btn.setToolTip(
            "Export Page 1 Assembly Key + 1:1 mirrored printable FPP templates"
        )
        self.export_pdf_btn.clicked.connect(self._on_export_fpp_pdf)
        btn_row.addWidget(self.export_pdf_btn)
        btn_row.addStretch(1)

        self.save_btn = QPushButton("Save to FPP Library")
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._on_save_only)
        self.save_as_new_btn = QPushButton("Save As New")
        self.save_as_new_btn.setToolTip(
            "Save as a brand-new pattern in your FPP Library without overwriting the original"
        )
        self.save_as_new_btn.setVisible(self._editing_library_id is not None)
        self.save_as_new_btn.setEnabled(self._editing_library_id is not None)
        self.save_as_new_btn.clicked.connect(self._on_save_as_new)
        self.save_place_btn = QPushButton("Save && Place on Quilt")
        self.save_place_btn.clicked.connect(self._on_save_and_place)
        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.save_as_new_btn)
        btn_row.addWidget(self.save_place_btn)
        btn_row.addWidget(self.cancel_btn)
        footer_layout.addLayout(btn_row)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(options_bar)
        root.addLayout(workspace_row, 1)
        root.addWidget(footer)

        # Guarded Shortcuts (never hijack typing in Name, Notes, or SpinBoxes!)
        QShortcut(
            QKeySequence("S"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.SPLIT_LINE),
        )
        QShortcut(
            QKeySequence("A"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.ASSIGN_SECTION),
        )
        QShortcut(
            QKeySequence("P"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.PAINT_FABRIC),
        )
        QShortcut(
            QKeySequence("E"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.MERGE_PIECES),
        )
        QShortcut(
            QKeySequence("I"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.EYEDROPPER),
        )
        QShortcut(
            QKeySequence("V"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.EDIT_VERTICES),
        )
        QShortcut(
            QKeySequence("H"),
            self,
            activated=self._on_toggle_ref_photo_hidden,
        )
        QShortcut(
            QKeySequence("M"),
            self,
            activated=lambda: (
                self._guarded_tool(FPPEditorTool.POSITION_PHOTO)
                if self.canvas.has_reference_photo and not self.canvas.reference_photo_locked
                else None
            ),
        )
        for num in range(1, 10):
            QShortcut(
                QKeySequence(str(num)),
                self,
                activated=lambda n=num: self._shortcut_digit(n),
            )
        QShortcut(QKeySequence("Ctrl+0"), self, activated=self.canvas.fit_view)
        QShortcut(QKeySequence("Ctrl++"), self, activated=self.canvas.zoom_in)
        QShortcut(QKeySequence("Ctrl+="), self, activated=self.canvas.zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self, activated=self.canvas.zoom_out)
        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self._on_undo)
        QShortcut(QKeySequence.StandardKey.Redo, self, activated=self._on_redo)

        self._rebuild_section_controls(active_label="A")
        self._rebuild_slot_controls(active_slot=1)
        self._sync_paint_ui()
        self._update_contextual_options(FPPEditorTool.SPLIT_LINE)
        self._sync_ui_from_state()
        self._sync_ref_controls()

    def _make_tool_btn(
        self,
        icon: object,
        tooltip: str,
        tool: FPPEditorTool,
    ) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setCheckable(True)
        btn.setIcon(icon)  # type: ignore[arg-type]
        btn.setIconSize(QSize(18, 18))
        btn.setFixedSize(34, 32)
        btn.setToolTip(tooltip)
        btn.clicked.connect(lambda _c=False, t=tool: self.set_tool(t))
        self.tool_group.addButton(btn)
        return btn

    def _make_icon_action_btn(self, icon_name: str, tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setIcon(render_ui_icon(icon_name, size=16, dark_mode=self._dark_mode))
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 26)
        btn.setToolTip(tooltip)
        return btn

    def _is_typing_in_input(self) -> bool:
        focus_w = self.focusWidget()
        return isinstance(focus_w, (QLineEdit, QDoubleSpinBox))

    def _guarded_tool(self, tool: FPPEditorTool) -> None:
        if self._is_typing_in_input():
            return
        self.set_tool(tool)

    def _shortcut_digit(self, num: int) -> None:
        if self._is_typing_in_input():
            return
        if self.canvas._tool == FPPEditorTool.ASSIGN_SECTION:
            if 1 <= num <= len(self._available_sections):
                self._select_section_chip(self._available_sections[num - 1])
        elif 1 <= num <= len(self.slot_chip_buttons):
            self._select_slot_chip(num)

    def _on_zoom_changed(self, factor: float) -> None:
        self.zoom_label.setText(f"Zoom: {round(factor * 100.0)}%")

    def _update_contextual_options(self, tool: FPPEditorTool) -> None:
        self.tool_badge.setText(FPP_TOOL_TITLES[tool])
        show_split = tool == FPPEditorTool.SPLIT_LINE
        show_sec = tool == FPPEditorTool.ASSIGN_SECTION
        show_paint = tool == FPPEditorTool.PAINT_FABRIC
        show_merge = tool == FPPEditorTool.MERGE_PIECES
        show_photo = tool == FPPEditorTool.POSITION_PHOTO

        self.snap_check.setVisible(show_split)
        self.grid_combo.setVisible(show_split)
        self.auto_extend_check.setVisible(show_split)
        self.symmetry_combo.setVisible(show_split)

        self._lbl_quick_sec.setVisible(show_sec)
        self._section_chips_host.setVisible(show_sec)
        self.quick_section_combo.setVisible(show_sec and len(self._available_sections) > 10)
        self.quick_add_section_btn.setVisible(show_sec)

        self._lbl_quick_slot.setVisible(show_paint)
        self._slot_chips_host.setVisible(show_paint)
        self.quick_slot_combo.setVisible(show_paint and self._slot_count > 10)
        self.quick_add_slot_btn.setVisible(show_paint)
        self.btn_pick_fpp_fabric.setVisible(show_paint)

        self._merge_inline_label.setVisible(show_merge)
        self._quick_set_crop_btn.setVisible(show_photo)
        self._quick_fit_photo_btn.setVisible(show_photo)
        self._quick_reset_photo_btn.setVisible(show_photo)

    def _sync_paint_ui(self) -> None:
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        slot = int(self.slot_combo.currentData() or 1)
        all_slot_cols = DEFAULT_SLOT_COLORS + EXTENDED_SLOT_COLORS
        for s_num, sbtn in enumerate(self.slot_chip_buttons, start=1):
            sfab = self._slot_fabrics.get(s_num)
            hex_col = (
                sfab.color_hex
                if sfab is not None
                else all_slot_cols[(s_num - 1) % len(all_slot_cols)]
            )
            label = sfab.name if sfab is not None else f"Slot {s_num}"
            text_color = "#111827" if QColor(hex_col).lightness() > 150 else "#FFFFFF"
            sbtn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; color: {text_color}; "
                f"padding: 0px; border: 1px solid {palette.border_strong}; "
                "border-radius: 3px; font-weight: 600; } "
                f"QPushButton:checked {{ border: 2.5px solid {palette.accent}; }}"
            )
            key_hint = f"Key {s_num} — " if s_num <= 9 else ""
            sbtn.setToolTip(
                f"Slot {s_num}: {label} ({key_hint}right-click to pick fabric/color)"
            )

        active_fab = self._active_fabric_override or self._slot_fabrics.get(slot)
        if active_fab is not None:
            ico = render_fabric_icon(active_fab, 18)
            short = (
                active_fab.name
                if len(active_fab.name) <= 18
                else f"{active_fab.name[:17]}…"
            )
            suffix = " (sketch)" if is_sketch_fabric(active_fab) else ""
            self.active_fabric_btn.setIcon(ico)
            self.active_fabric_btn.setText(f"{short}{suffix} ▾")
            self.btn_pick_fpp_fabric.setIcon(render_fabric_icon(active_fab, 16))
            self.btn_pick_fpp_fabric.setText(f"{short} ▾")
        fab_name = (
            self._active_fabric_override.name
            if self._active_fabric_override is not None
            else ""
        )
        self.canvas.set_active_paint(slot, fab_name)

    @property
    def designer_state(self) -> FPPDesignerState:
        return self._state

    @property
    def editing_library_id(self) -> int | None:
        return self._editing_library_id

    @property
    def place_after_save(self) -> bool:
        return self._place_after_save

    @property
    def save_as_new(self) -> bool:
        return self._save_as_new

    def build_pattern(self) -> FPPPattern:
        self._state.name = self.name_edit.text().strip() or "Custom FPP Pattern"
        self._state.width_in = self.width_spin.value()
        self._state.height_in = self.height_spin.value()
        self._state.notes = self.notes_edit.text().strip()
        return self._state.to_pattern()

    def set_tool(self, tool: FPPEditorTool) -> None:
        self.canvas.set_tool(tool)
        btn_map = {
            FPPEditorTool.SPLIT_LINE: self.btn_split,
            FPPEditorTool.ASSIGN_SECTION: self.btn_section,
            FPPEditorTool.PAINT_FABRIC: self.btn_paint,
            FPPEditorTool.MERGE_PIECES: self.btn_merge,
            FPPEditorTool.EYEDROPPER: self.btn_eyedropper,
            FPPEditorTool.EDIT_VERTICES: self.btn_vertices,
            FPPEditorTool.POSITION_PHOTO: self.btn_photo,
        }
        btn_map[tool].setChecked(True)
        self._update_contextual_options(tool)
        self.hint_label.setText(FPP_TOOL_HINTS[tool])

    def _sync_ref_controls(self) -> None:
        has_img = self.canvas.has_reference_photo
        locked = self.canvas.reference_photo_locked
        editable = has_img and not locked
        self.btn_photo.setEnabled(editable)
        self.set_crop_ref_btn.setEnabled(has_img)
        self.set_crop_ref_btn.setText("Re-Adjust Photo" if locked else "Set && Crop Photo")
        self._quick_set_crop_btn.setEnabled(has_img)
        self._quick_set_crop_btn.setText("Re-Adjust Photo" if locked else "Set && Crop Photo")
        self._quick_fit_photo_btn.setEnabled(editable)
        self._quick_reset_photo_btn.setEnabled(editable)
        self.clear_ref_btn.setEnabled(has_img)
        self.ref_visible_check.setEnabled(has_img)
        for w in (
            self.ref_scale_spin,
            self.ref_rot_spin,
            self.ref_fit_btn,
            self.ref_reset_btn,
            self.ref_flip_h_check,
        ):
            w.setEnabled(editable)
        self.ref_opacity_slider.setEnabled(has_img)
        self._syncing_ref_ui = True
        try:
            self.ref_scale_spin.setValue(round(self.canvas._ref_scale * 100.0, 1))
            self.ref_rot_spin.setValue(round(self.canvas._ref_rotation_deg, 1))
            self.ref_flip_h_check.setChecked(self.canvas._ref_flip_h)
            self.ref_visible_check.setChecked(self.canvas.reference_photo_visible)
        finally:
            self._syncing_ref_ui = False

    def _sync_step_preview(self) -> None:
        mode = str(self.step_mode_combo.currentData() or "section")
        if mode == "assembly":
            asm = self._state.validate_assembly()
            max_steps = max(1, len(asm.steps))
            self.step_slider.blockSignals(True)
            self.step_slider.setRange(1, max_steps)
            if self.step_slider.value() > max_steps:
                self.step_slider.setValue(max_steps)
            self.step_slider.blockSignals(False)

            enabled = self.step_preview_check.isChecked() and bool(asm.steps)
            self.step_slider.setEnabled(enabled)
            if enabled:
                step = self.step_slider.value()
                desc = asm.steps[step - 1].description
                self.step_label.setText(f"Step {step}/{len(asm.steps)}: {desc}")
                self.canvas.set_assembly_step_preview(step)
            else:
                self.step_label.setText("All" if asm.steps else "No joins")
                self.canvas.set_step_preview(None, 0)
            return

        active_lbl = str(self.section_combo.currentData() or "A")
        sec_pieces = self._state.pieces_in_section(active_lbl)
        max_steps = max(1, len(sec_pieces))
        self.step_slider.blockSignals(True)
        self.step_slider.setRange(1, max_steps)
        if self.step_slider.value() > max_steps:
            self.step_slider.setValue(max_steps)
        self.step_slider.blockSignals(False)

        enabled = self.step_preview_check.isChecked() and bool(sec_pieces)
        self.step_slider.setEnabled(enabled)
        if enabled:
            step = self.step_slider.value()
            self.step_label.setText(f"{active_lbl}{step} / {len(sec_pieces)}")
            self.canvas.set_step_preview(active_lbl, step)
        else:
            self.step_label.setText("All")
            self.canvas.set_step_preview(None, 0)

    def _sync_ui_from_state(self) -> None:
        self._sync_available_sections()
        self.undo_btn.setEnabled(self._state.can_undo)
        self.redo_btn.setEnabled(self._state.can_redo)
        validations = self._state.validate_all_sections()
        assembly = self._state.validate_assembly()
        warnings = self._state.sewability_warnings()
        invalid = [v for v in validations.values() if not v.is_valid]
        total_pcs = len(self._state.pieces)
        sec_summary = ", ".join(
            f"{lbl}({len(self._state.pieces_in_section(lbl))})"
            for lbl in self._state.section_labels()
        )
        if not invalid and assembly.is_valid:
            msg = (
                f"✓ All sections valid FPP sewing order — {total_pcs} piece(s) [{sec_summary}]"
            )
            if assembly.steps:
                join_seq = " → ".join(
                    s.description.replace("Join ", "") for s in assembly.steps
                )
                msg += f"\nAssembly: {join_seq}"
            if warnings:
                msg += f"\nSewability note ({len(warnings)}): {warnings[0].message}"
                self.validation_label.setToolTip("\n".join(w.message for w in warnings))
            else:
                self.validation_label.setToolTip("")
            self.validation_label.setText(msg)
            if self._dark_mode:
                self.validation_label.setStyleSheet(
                    "background: #14532D; color: #BBF7D0; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #166534;"
                )
            else:
                self.validation_label.setStyleSheet(
                    "background: #DCFCE7; color: #166534; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #BBF7D0;"
                )
        elif not invalid and not assembly.is_valid:
            self.validation_label.setText(f"⚠ Inter-section conflict: {assembly.message}")
            if self._dark_mode:
                self.validation_label.setStyleSheet(
                    "background: #78350F; color: #FDE68A; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #B45309;"
                )
            else:
                self.validation_label.setStyleSheet(
                    "background: #FEF3C7; color: #92400E; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #FCD34D;"
                )
        else:
            msg_lines = [f"⚠ {v.message}" for v in invalid]
            if not assembly.is_valid:
                msg_lines.append(f"⚠ {assembly.message}")
            self.validation_label.setText("\n".join(msg_lines))
            if self._dark_mode:
                self.validation_label.setStyleSheet(
                    "background: #7F1D1D; color: #FECACA; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #991B1B;"
                )
            else:
                self.validation_label.setStyleSheet(
                    "background: #FEE2E2; color: #991B1B; padding: 6px; "
                    "border-radius: 4px; border: 1px solid #FECACA;"
                )

        active_lbl = str(self.section_combo.currentData() or "A")
        self.sections_panel.sync_from_state(
            self._state,
            active_section=active_lbl,
            validations=validations,
            assembly=assembly,
            available_sections=self._available_sections,
        )
        self._sync_step_preview()
