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
)
from gracie_blue.operations.slot_roles import (
    hydrate_slot_fabrics_from_specs,
    slot_specs_from_fabrics,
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
    slot_default_color_hex,
    style_slot_chip_button,
)
from gracie_blue.ui.fpp_designer.canvas import FPPEditorCanvas
from gracie_blue.ui.fpp_designer.dialog_actions import FPPDialogActionsMixin
from gracie_blue.ui.fpp_designer.inspector import FPPInspectorMixin
from gracie_blue.ui.fpp_designer.tools import (
    FPP_TOOL_HINTS,
    FPP_TOOL_TITLES,
    FPPEditorTool,
)
from gracie_blue.ui.icons import render_fabric_icon, render_tool_icon, render_ui_icon
from gracie_blue.ui.theme import get_studio_palette
from gracie_blue.ui.widgets_common import make_vsep as _make_vsep


class FPPDesignerDialog(FPPInspectorMixin, FPPDialogActionsMixin, QDialog):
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

        used_slots = [p.color_slot for p in self._state.pieces]
        init_specs = initial_pattern.slot_specs if initial_pattern is not None else {}
        self._slot_fabrics, self._slot_labels, self._slot_count = hydrate_slot_fabrics_from_specs(
            init_specs,
            used_slots,
            self._fabrics,
            min_slots=6,
        )

        self._available_sections: list[str] = sorted(
            {"A", "B", "C", "D", "E", "F"} | set(self._state.section_labels()),
            key=section_label_sort_key,
        )

        self.setWindowTitle("FPP Designer Studio — Foundation Paper Piecing")
        fit_dialog_to_screen(self, 1140, 680)

        # ---- Left Vertical Icon-First Tool Rail ----
        tool_rail, rail_layout = build_tool_rail(palette)
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)

        self.btn_split = make_tool_rail_button(
            render_ui_icon("draw_seam", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.SPLIT_LINE],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.SPLIT_LINE),
        )
        self.btn_section = make_tool_rail_button(
            render_ui_icon("add_layer", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.ASSIGN_SECTION],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.ASSIGN_SECTION),
        )
        self.btn_paint = make_tool_rail_button(
            render_ui_icon("paint_slot", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.PAINT_FABRIC],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.PAINT_FABRIC),
        )
        self.btn_merge = make_tool_rail_button(
            render_ui_icon("erase", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.MERGE_PIECES],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.MERGE_PIECES),
        )
        self.btn_eyedropper = make_tool_rail_button(
            render_tool_icon("eyedropper", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.EYEDROPPER],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.EYEDROPPER),
        )
        self.btn_vertices = make_tool_rail_button(
            render_ui_icon("edit", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.EDIT_VERTICES],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.EDIT_VERTICES),
        )
        self.btn_offset = make_tool_rail_button(
            render_tool_icon("measure", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.OFFSET_SEAM],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.OFFSET_SEAM),
        )
        self.btn_split_section = make_tool_rail_button(
            render_tool_icon("seams", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.SPLIT_SECTION],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.SPLIT_SECTION),
        )
        self.btn_order_pieces = make_tool_rail_button(
            render_ui_icon("list_view", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.ORDER_PIECES],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.ORDER_PIECES),
        )
        self.btn_construction = make_tool_rail_button(
            render_ui_icon("draw_curve", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.CONSTRUCTION],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.CONSTRUCTION),
        )
        self.btn_photo = make_tool_rail_button(
            render_tool_icon("select_cells", size=18, dark_mode=self._dark_mode),
            FPP_TOOL_HINTS[FPPEditorTool.POSITION_PHOTO],
            self.tool_group,
            lambda: self.set_tool(FPPEditorTool.POSITION_PHOTO),
        )
        self.btn_split.setChecked(True)
        self.btn_photo.setEnabled(False)

        for btn in (
            self.btn_split,
            self.btn_offset,
            self.btn_split_section,
            self.btn_section,
            self.btn_order_pieces,
            self.btn_paint,
            self.btn_merge,
            self.btn_eyedropper,
            self.btn_vertices,
            self.btn_construction,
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
        self.canvas.hud_updated.connect(self._on_hud_updated)

        # ---- Top Context-Sensitive Options Bar ----
        options_bar, opt_layout, self.tool_badge = build_options_bar(
            palette,
            initial_title=FPP_TOOL_TITLES[FPPEditorTool.SPLIT_LINE],
            badge_tooltip="Active FPP drafting tool — switch via left rail or shortcuts",
            dark_mode=self._dark_mode,
        )

        # Contextual: Split Line / precision drafting controls
        self.snap_btn = SnapOptionsPopoverButton(self.canvas._snap_settings, self)
        self.snap_btn.settings_changed.connect(self._on_snap_settings_changed)
        self.snap_check = self.snap_btn._actions["enabled"]

        self.grid_picker = DraftingGridPicker(self.canvas._grid_spec, self)
        self.grid_picker.grid_spec_changed.connect(self._on_grid_spec_changed)

        self.grid_combo = QComboBox()
        configure_compact_combo(self.grid_combo, min_chars=5)
        for lbl, divs in (("Off", 0), ("4×4", 4), ("8×8", 8), ("12×12", 12), ("16×16", 16)):
            self.grid_combo.addItem(lbl, divs)
        self.grid_combo.setCurrentIndex(2)
        self.grid_combo.currentIndexChanged.connect(self._on_grid_changed)

        self.auto_extend_check = QCheckBox("Extend")
        self.auto_extend_check.setStyleSheet("border: none;")
        self.auto_extend_check.setToolTip(
            "Extend short Split Line drags wall-to-wall across touched pieces without spilling over"
        )
        self.auto_extend_check.toggled.connect(self.canvas.set_auto_extend)

        self.symmetry_combo = QComboBox()
        configure_compact_combo(self.symmetry_combo, min_chars=6)
        self.symmetry_combo.setToolTip("Mirror new Split Line seams across block symmetry axes")
        for sym_lbl, sym_mode in (
            ("Sym: Off", SymmetryMode.NONE),
            ("Mirror H", SymmetryMode.MIRROR_H),
            ("Mirror V", SymmetryMode.MIRROR_V),
            ("4-Way", SymmetryMode.MIRROR_4),
            ("Rotate 4", SymmetryMode.ROTATE_4),
            ("8-Way Oct", SymmetryMode.OCTAGONAL_8),
        ):
            self.symmetry_combo.addItem(sym_lbl, sym_mode)
        self.symmetry_combo.currentIndexChanged.connect(self._on_symmetry_changed)

        # Contextual: Assign Section quick color-coded chips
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
        configure_compact_combo(self.quick_section_combo, min_chars=6)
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
        configure_compact_combo(self.quick_slot_combo, min_chars=6)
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
            "(right-click any slot chip to assign that slot)"
        )
        self.btn_pick_fpp_fabric.clicked.connect(self.pick_active_fabric_or_color)

        self._merge_inline_label = QLabel(
            "Click two adjacent pieces to merge across their shared seam"
        )
        self._merge_inline_label.setMinimumWidth(0)
        self._merge_inline_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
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

        opt_layout.addWidget(self.snap_btn)
        opt_layout.addWidget(self.grid_picker)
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
        self.undo_btn = make_icon_action_button(
            "undo", "Undo (Ctrl+Z) — undo last FPP edit", dark_mode=self._dark_mode
        )
        self.undo_btn.clicked.connect(self._on_undo)
        self.redo_btn = make_icon_action_button(
            "redo", "Redo (Ctrl+Y) — redo undone FPP edit", dark_mode=self._dark_mode
        )
        self.redo_btn.clicked.connect(self._on_redo)
        self.clear_btn = make_icon_action_button(
            "trash",
            "Clear Canvas — reset all seams back to a single blank square (Undoable)",
            dark_mode=self._dark_mode,
        )
        self.clear_btn.clicked.connect(self._on_clear_canvas)

        # Compact 'View ▾' popover keeps the toolbar crisp & fits 1280x720 at all DPI scales
        self.view_menu_btn = QToolButton(self)
        self.view_menu_btn.setText("View")
        self.view_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.view_menu_btn.setToolTip(
            "Display overlays, ruler guides, construction lines & Sobel photo edges"
        )
        view_menu = QMenu(self.view_menu_btn)

        self.show_numbers_check = view_menu.addAction("Show Piece Numbers")
        self.show_numbers_check.setCheckable(True)
        self.show_numbers_check.setChecked(True)
        self.show_numbers_check.toggled.connect(self.canvas.set_show_numbers)

        self.wireframe_check = view_menu.addAction("Wireframe Outline")
        self.wireframe_check.setCheckable(True)
        self.wireframe_check.toggled.connect(self.canvas.set_wireframe_mode)

        self.sa_overlay_check = view_menu.addAction('¼" Seam Allowance')
        self.sa_overlay_check.setCheckable(True)
        self.sa_overlay_check.toggled.connect(self.canvas.set_show_seam_allowance)

        self.mirror_preview_check = view_menu.addAction("Mirrored Paper Preview")
        self.mirror_preview_check.setCheckable(True)
        self.mirror_preview_check.toggled.connect(self.canvas.set_mirrored_preview)

        view_menu.addSeparator()
        self.ref_edges_action = view_menu.addAction("Photo Edges (Sobel)")
        self.ref_edges_action.setCheckable(True)
        self.ref_edges_action.setEnabled(False)
        self.ref_edges_action.toggled.connect(self.canvas.set_reference_edge_detect)

        view_menu.addSeparator()
        act_add_h = view_menu.addAction("Add Horizontal Guide…")
        act_add_h.triggered.connect(lambda: self._on_add_ruler_guide("h"))
        act_add_v = view_menu.addAction("Add Vertical Guide…")
        act_add_v.triggered.connect(lambda: self._on_add_ruler_guide("v"))
        act_clr_g = view_menu.addAction("Clear Guides && Construction")
        act_clr_g.triggered.connect(self.canvas.clear_guides_and_constructions)
        self.view_menu_btn.setMenu(view_menu)

        self.btn_zoom_out = make_icon_action_button(
            "zoom_out", "Zoom Out (Ctrl+-) — zoom out the FPP canvas", dark_mode=self._dark_mode
        )
        self.btn_zoom_fit = make_icon_action_button(
            "zoom_fit", "Fit Canvas (Ctrl+0) — fit entire FPP pattern in view",
            dark_mode=self._dark_mode,
        )
        self.btn_zoom_in = make_icon_action_button(
            "zoom_in", "Zoom In (Ctrl++) — zoom in for detailed line splits",
            dark_mode=self._dark_mode,
        )
        self.btn_zoom_out.clicked.connect(self.canvas.zoom_out)
        self.btn_zoom_fit.clicked.connect(self.canvas.fit_view)
        self.btn_zoom_in.clicked.connect(self.canvas.zoom_in)

        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.undo_btn)
        opt_layout.addWidget(self.redo_btn)
        opt_layout.addWidget(self.clear_btn)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.view_menu_btn)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_zoom_out)
        opt_layout.addWidget(self.btn_zoom_fit)
        opt_layout.addWidget(self.btn_zoom_in)

        # ---- Right Scrollable Studio Inspector + Resizable QSplitter ----
        inspector_scroll = self._build_inspector_panel(palette)
        self.workspace_splitter = build_studio_splitter(
            self.canvas, inspector_scroll, initial_sizes=(700, 420)
        )

        workspace_row = QHBoxLayout()
        workspace_row.setContentsMargins(0, 0, 0, 0)
        workspace_row.setSpacing(0)
        workspace_row.addWidget(tool_rail)
        workspace_row.addWidget(self.workspace_splitter, 1)

        # ---- Bottom Studio Status Bar & Action Footer ----
        footer, footer_layout, self.hint_label, self.zoom_label = build_studio_footer(
            palette, initial_hint=FPP_TOOL_HINTS[FPPEditorTool.SPLIT_LINE]
        )

        btn_row = QHBoxLayout()
        self.export_pdf_btn = QPushButton("Export Mirrored FPP PDF…")
        self.export_pdf_btn.setToolTip(
            "Export Page 1 Assembly Key + 1:1 mirrored printable FPP templates"
        )
        self.export_pdf_btn.clicked.connect(self._on_export_fpp_pdf)
        btn_row.addWidget(self.export_pdf_btn)
        self.hud_label = PrecisionHudLabel(self)
        btn_row.addWidget(self.hud_label)
        btn_row.addStretch(1)

        self.save_btn = QPushButton(
            "Save Changes" if self._editing_library_id is not None else "Save to FPP Library"
        )
        self.save_btn.setProperty("primary", True)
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
        bind_standard_studio_shortcuts(
            self,
            on_undo=self._on_undo,
            on_redo=self._on_redo,
            on_fit=self.canvas.fit_view,
            on_zoom_in=self.canvas.zoom_in,
            on_zoom_out=self.canvas.zoom_out,
        )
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
            QKeySequence("O"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.OFFSET_SEAM),
        )
        QShortcut(
            QKeySequence("B"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.SPLIT_SECTION),
        )
        QShortcut(
            QKeySequence("N"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.ORDER_PIECES),
        )
        QShortcut(
            QKeySequence("G"),
            self,
            activated=lambda: self._guarded_tool(FPPEditorTool.CONSTRUCTION),
        )
        QShortcut(
            QKeySequence("H"),
            self,
            activated=self._shortcut_toggle_ref_photo,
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

        self._rebuild_section_controls(active_label="A")
        self._rebuild_slot_controls(active_slot=1)
        self._sync_paint_ui()
        self._update_contextual_options(FPPEditorTool.SPLIT_LINE)
        self._sync_ui_from_state()
        self._sync_ref_controls()

    def _is_typing_in_input(self) -> bool:
        return is_text_input_focused(self)

    def _guarded_tool(self, tool: FPPEditorTool) -> None:
        if self._is_typing_in_input():
            return
        self.set_tool(tool)

    def _shortcut_toggle_ref_photo(self) -> None:
        if self._is_typing_in_input():
            return
        self._on_toggle_ref_photo_hidden()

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
        show_precision = tool in (
            FPPEditorTool.SPLIT_LINE,
            FPPEditorTool.OFFSET_SEAM,
            FPPEditorTool.EDIT_VERTICES,
            FPPEditorTool.CONSTRUCTION,
        )
        show_sec = tool in (FPPEditorTool.ASSIGN_SECTION, FPPEditorTool.ORDER_PIECES)
        show_paint = tool == FPPEditorTool.PAINT_FABRIC
        show_merge = tool == FPPEditorTool.MERGE_PIECES
        show_photo = tool == FPPEditorTool.POSITION_PHOTO

        apply_visibility_map(
            (
                (self.snap_btn, show_precision),
                (self.grid_picker, show_precision),
                (
                    self.grid_combo,
                    show_precision and self.canvas._grid_spec.mode == "rectangular",
                ),
                (self.auto_extend_check, show_split),
                (self.symmetry_combo, show_split),
                (self._lbl_quick_sec, show_sec),
                (self._section_chips_host, show_sec),
                (
                    self.quick_section_combo,
                    show_sec and len(self._available_sections) > MAX_QUICK_SLOT_CHIPS,
                ),
                (self.quick_add_section_btn, show_sec),
                (self._lbl_quick_slot, show_paint),
                (self._slot_chips_host, show_paint),
                (
                    self.quick_slot_combo,
                    show_paint and self._slot_count > MAX_QUICK_SLOT_CHIPS,
                ),
                (self.quick_add_slot_btn, show_paint),
                (self.btn_pick_fpp_fabric, show_paint),
                (self._merge_inline_label, show_merge),
                (self._quick_set_crop_btn, show_photo),
                (self._quick_fit_photo_btn, show_photo),
                (self._quick_reset_photo_btn, show_photo),
            )
        )

    def _sync_paint_ui(self) -> None:
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        slot = int(self.slot_combo.currentData() or 1)
        for s_num, sbtn in enumerate(self.slot_chip_buttons, start=1):
            sfab = self._slot_fabrics.get(s_num)
            hex_col = sfab.color_hex if sfab is not None else slot_default_color_hex(s_num)
            label = sfab.name if sfab is not None else f"Slot {s_num}"
            style_slot_chip_button(
                sbtn,
                slot_num=s_num,
                hex_col=hex_col,
                label=label,
                palette=palette,
                shortcut_hint=f"Key {s_num}" if s_num <= 9 else None,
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
        usage: dict[int, int] = {}
        for piece in self._state.pieces:
            usage[piece.color_slot] = usage.get(piece.color_slot, 0) + 1
        self.palette_widget.refresh(
            self._slot_count,
            slot,
            self._slot_fabrics,
            self._slot_labels,
            usage,
            has_library=bool(self._fabrics),
        )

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
        pat = self._state.to_pattern()
        pat.slot_specs = slot_specs_from_fabrics(
            pat.color_slots(), self._slot_fabrics, self._slot_labels
        )
        return pat

    def set_tool(self, tool: FPPEditorTool) -> None:
        self.canvas.set_tool(tool)
        btn_map = {
            FPPEditorTool.SPLIT_LINE: self.btn_split,
            FPPEditorTool.OFFSET_SEAM: self.btn_offset,
            FPPEditorTool.SPLIT_SECTION: self.btn_split_section,
            FPPEditorTool.ASSIGN_SECTION: self.btn_section,
            FPPEditorTool.ORDER_PIECES: self.btn_order_pieces,
            FPPEditorTool.PAINT_FABRIC: self.btn_paint,
            FPPEditorTool.MERGE_PIECES: self.btn_merge,
            FPPEditorTool.EYEDROPPER: self.btn_eyedropper,
            FPPEditorTool.EDIT_VERTICES: self.btn_vertices,
            FPPEditorTool.CONSTRUCTION: self.btn_construction,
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
        self.ref_edges_action.setEnabled(has_img)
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
        self._sync_paint_ui()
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
