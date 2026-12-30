from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPoint, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Block, ColorPalette, Fabric, QuiltDocument
from gracie_blue.operations import build_palette_from_fabrics, estimate_yardage
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.storage.swatches import SwatchStore
from gracie_blue.ui.designer_common import (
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
)
from gracie_blue.ui.fabric_manager.cleanup_view import FabricCleanupWidget
from gracie_blue.ui.fabric_manager.color_map import FabricColorMapCanvas
from gracie_blue.ui.fabric_manager.compare_board import FabricCompareCanvas
from gracie_blue.ui.fabric_manager.dialog_actions import FabricManagerActionsMixin
from gracie_blue.ui.fabric_manager.inspector import FabricInspectorMixin
from gracie_blue.ui.fabric_manager.modes import (
    FABRIC_MODE_HINTS,
    FABRIC_MODE_TITLES,
    FabricManagerMode,
)
from gracie_blue.ui.icons import render_ui_icon
from gracie_blue.ui.palette.fabric_model import FabricListModel, _VirtualizedFabricView
from gracie_blue.ui.theme import get_studio_palette
from gracie_blue.ui.widgets_common import make_vsep as _make_vsep


class FabricManagerDialog(FabricInspectorMixin, FabricManagerActionsMixin, QDialog):
    """Studio-consistent Fabric Library Studio built on the shared designer shell."""

    library_changed = Signal()
    stash_changed = Signal()
    fabric_updated = Signal(object)  # Fabric
    fabrics_deleted = Signal(list)  # list[int]
    fabric_use_requested = Signal(object)  # Fabric
    save_palette_requested = Signal(list)  # list[Fabric] (M32 hook)
    palettes_changed = Signal()

    def __init__(
        self,
        library_repo: LibraryRepository,
        *,
        swatch_store: SwatchStore | None = None,
        document: QuiltDocument | None = None,
        blocks: list[Block] | None = None,
        initial_fabric_id: int | None = None,
        initial_mode: FabricManagerMode = FabricManagerMode.GALLERY,
        dark_mode: bool | None = None,
        settings: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo = library_repo
        self._swatch_store = swatch_store
        self._document = document
        self._blocks: list[Block] = list(blocks or [])
        self._settings: QSettings | None = (
            settings if settings is not None else getattr(parent, "_settings", None)
        )
        self._dark_mode: bool = (
            bool(dark_mode)
            if dark_mode is not None
            else (getattr(parent, "current_theme", "light") == "dark")
        )
        palette = get_studio_palette("dark" if self._dark_mode else "light")

        self.setWindowTitle("Fabric Library Studio")
        fit_dialog_to_screen(self, 1160, 680)

        self._mode: FabricManagerMode = initial_mode
        self._all_fabrics: list[Fabric] = []
        self._filtered_fabrics: list[Fabric] = []
        self._stash_yards: dict[int, float] = {}
        self._doc_fabric_lib_ids: set[int] = self._compute_doc_fabric_ids()
        self._pinned_ids: set[int] = set()
        self._pinned_order: list[int] = []
        self._current_fabric: Fabric | None = None
        self._loading_inspector: bool = False
        self._inspector_dirty: bool = False
        self._syncing_filters: bool = False
        self._gallery_tile_px: int = 84
        self._stash_icon_px: int = 36
        self._undo_stack: list[tuple[str, list[Fabric], list[Fabric]]] = []
        self._redo_stack: list[tuple[str, list[Fabric], list[Fabric]]] = []

        # ---- Left Vertical Icon-First Tool Rail ----
        tool_rail, rail_layout = build_tool_rail(palette)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self.btn_mode_gallery = make_tool_rail_button(
            render_ui_icon("grid_view", size=18, dark_mode=self._dark_mode),
            "Gallery (1) — browse visual swatch cards & multi-select",
            self._mode_group,
            lambda: self.set_mode(FabricManagerMode.GALLERY),
        )
        self.btn_mode_color_map = make_tool_rail_button(
            render_ui_icon("color_map", size=18, dark_mode=self._dark_mode),
            "Color & Value Map (2) — explore hue spectrum & dark/medium/light bands",
            self._mode_group,
            lambda: self.set_mode(FabricManagerMode.COLOR_MAP),
        )
        self.btn_mode_compare = make_tool_rail_button(
            render_ui_icon("compare", size=18, dark_mode=self._dark_mode),
            "Compare & Audition (3) — side-by-side swatches, 2×2 block audition & ΔE",
            self._mode_group,
            lambda: self.set_mode(FabricManagerMode.COMPARE),
        )
        self.btn_mode_stash = make_tool_rail_button(
            render_ui_icon("stash", size=18, dark_mode=self._dark_mode),
            "Stash View (4) — view owned yardage & quick-add shorthand cuts",
            self._mode_group,
            lambda: self.set_mode(FabricManagerMode.STASH),
        )
        self.btn_mode_cleanup = make_tool_rail_button(
            render_ui_icon("cleanup", size=18, dark_mode=self._dark_mode),
            "Cleanup & Tags (5) — duplicate finder, tag manager & starter restore",
            self._mode_group,
            lambda: self.set_mode(FabricManagerMode.CLEANUP),
        )
        for btn in (
            self.btn_mode_gallery,
            self.btn_mode_color_map,
            self.btn_mode_compare,
            self.btn_mode_stash,
            self.btn_mode_cleanup,
        ):
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)

        # ---- Top Contextual Options Bar ----
        options_bar, opt_layout, self.tool_badge = build_options_bar(
            palette,
            initial_title=FABRIC_MODE_TITLES[FabricManagerMode.GALLERY],
            badge_tooltip="Active Fabric Library Studio mode — switch via left rail or keys 1–5",
            dark_mode=self._dark_mode,
        )
        opt_layout.setSpacing(4)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search name, brand, collection, tags…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(95)
        self.search_edit.textChanged.connect(self._apply_filters)

        self.filter_combo = QComboBox()
        configure_compact_combo(self.filter_combo, min_chars=6, max_width=112)
        for label, key in (
            ("All Fabrics", "all"),
            ("In My Stash", "in_stash"),
            ("★ Favorites", "favorites"),
            ("Used in Quilt", "in_quilt"),
            ("Image Swatches", "has_image"),
            ("Solids Only", "type:solid"),
            ("Prints", "type:print"),
            ("Batiks", "type:batik"),
            ("Blenders", "type:blender"),
            ("Widebacks", "type:wideback"),
        ):
            self.filter_combo.addItem(label, key)
        self.filter_combo.currentIndexChanged.connect(self._apply_filters)

        self.mfr_combo = QComboBox()
        configure_compact_combo(self.mfr_combo, min_chars=5, max_width=102)
        self.mfr_combo.currentIndexChanged.connect(self._apply_filters)
        self.collection_combo = QComboBox()
        configure_compact_combo(self.collection_combo, min_chars=5, max_width=102)
        self.collection_combo.currentIndexChanged.connect(self._apply_filters)
        self.tag_combo = QComboBox()
        configure_compact_combo(self.tag_combo, min_chars=5, max_width=102)
        self.tag_combo.currentIndexChanged.connect(self._apply_filters)

        self.sort_combo = QComboBox()
        configure_compact_combo(self.sort_combo, min_chars=6, max_width=112)
        for label, key in (
            ("Sort: Default", "id"),
            ("Sort: Name", "name"),
            ("Sort: Hue", "hue"),
            ("Sort: Light → Dark", "value_desc"),
            ("Sort: Dark → Light", "value_asc"),
            ("Sort: Most in Stash", "stash_desc"),
        ):
            self.sort_combo.addItem(label, key)
        self.sort_combo.currentIndexChanged.connect(self._apply_filters)

        # Mode-specific inline controls
        self.gallery_view_toggle = QPushButton("List")
        self.gallery_view_toggle.setProperty("compact", True)
        self.gallery_view_toggle.setCheckable(True)
        self.gallery_view_toggle.setToolTip("Switch Gallery between visual swatch grid and list")
        self.gallery_view_toggle.toggled.connect(self._on_gallery_list_toggled)

        self.map_layout_combo = QComboBox()
        configure_compact_combo(self.map_layout_combo, min_chars=7, max_width=135)
        self.map_layout_combo.addItem("Hue × Value", "hue_value")
        self.map_layout_combo.addItem("Dark / Med / Light", "value_columns")
        self.map_layout_combo.currentIndexChanged.connect(self._on_map_layout_changed)

        self.map_gray_btn = QPushButton("Grayscale")
        self.map_gray_btn.setProperty("compact", True)
        self.map_gray_btn.setCheckable(True)
        self.map_gray_btn.toggled.connect(self._on_grayscale_toggled)

        self.compare_block_combo = QComboBox()
        configure_compact_combo(self.compare_block_combo, min_chars=7, max_width=135)
        self.compare_block_combo.setToolTip("Choose quilt block for 2×2 live audition")
        if self._blocks:
            for blk in self._blocks:
                self.compare_block_combo.addItem(blk.name, blk)
        else:
            self.compare_block_combo.addItem("Four-Patch (Default)", None)
        self.compare_block_combo.currentIndexChanged.connect(self._on_audition_block_changed)

        self.btn_cycle_slots = QPushButton("Cycle Slots")
        self.btn_cycle_slots.setProperty("compact", True)
        self.btn_cycle_slots.clicked.connect(lambda: self.compare_canvas.cycle_slots(1))
        self.btn_clear_compare = QPushButton("Clear Tray")
        self.btn_clear_compare.setProperty("compact", True)
        self.btn_clear_compare.clicked.connect(self._on_clear_compare_tray)
        self.btn_save_compare_palette = QPushButton("Save as Palette…")
        self.btn_save_compare_palette.setProperty("compact", True)
        self.btn_save_compare_palette.setToolTip(
            "Save the fabrics in Compare & Audition as a reusable Color Palette"
        )
        self.btn_save_compare_palette.clicked.connect(
            lambda: self.save_compare_tray_as_palette()
        )

        # Quick toolbar icon buttons
        self.btn_import = make_icon_action_button(
            "plus", "Import / Add Fabric Swatch…", dark_mode=self._dark_mode
        )
        self.btn_import.clicked.connect(self._on_import_single_fabric)
        self.btn_batch_import = make_icon_action_button(
            "batch_folder", "Batch Import Folder / CSV…", dark_mode=self._dark_mode
        )
        self.btn_batch_import.clicked.connect(self._on_batch_import_fabrics)
        self.btn_duplicate = make_icon_action_button(
            "copy", "Duplicate Selected Fabric(s)", dark_mode=self._dark_mode
        )
        self.btn_duplicate.clicked.connect(self._on_duplicate_selected)
        self.btn_delete = make_icon_action_button(
            "trash", "Delete Selected Fabric(s) (Del)", dark_mode=self._dark_mode
        )
        self.btn_delete.clicked.connect(self._on_delete_selected)

        self.btn_undo = make_icon_action_button(
            "undo", "Undo (Ctrl+Z)", dark_mode=self._dark_mode
        )
        self.btn_undo.clicked.connect(self._on_undo)
        self.btn_redo = make_icon_action_button(
            "redo", "Redo (Ctrl+Shift+Z)", dark_mode=self._dark_mode
        )
        self.btn_redo.clicked.connect(self._on_redo)

        self.btn_zoom_out = make_icon_action_button(
            "zoom_out", "Zoom Out (Ctrl+-)", dark_mode=self._dark_mode
        )
        self.btn_zoom_fit = make_icon_action_button(
            "zoom_fit", "Fit / Reset Zoom (Ctrl+0)", dark_mode=self._dark_mode
        )
        self.btn_zoom_in = make_icon_action_button(
            "zoom_in", "Zoom In (Ctrl++)", dark_mode=self._dark_mode
        )
        self.btn_zoom_out.clicked.connect(self._on_zoom_out)
        self.btn_zoom_fit.clicked.connect(self._on_zoom_fit)
        self.btn_zoom_in.clicked.connect(self._on_zoom_in)

        opt_layout.addWidget(self.search_edit, 1)
        opt_layout.addWidget(self.filter_combo)
        opt_layout.addWidget(self.mfr_combo)
        opt_layout.addWidget(self.collection_combo)
        opt_layout.addWidget(self.tag_combo)
        opt_layout.addWidget(self.sort_combo)
        opt_layout.addWidget(self.gallery_view_toggle)
        opt_layout.addWidget(self.map_layout_combo)
        opt_layout.addWidget(self.map_gray_btn)
        opt_layout.addWidget(self.compare_block_combo)
        opt_layout.addWidget(self.btn_cycle_slots)
        opt_layout.addWidget(self.btn_clear_compare)
        opt_layout.addWidget(self.btn_save_compare_palette)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_import)
        opt_layout.addWidget(self.btn_batch_import)
        opt_layout.addWidget(self.btn_duplicate)
        opt_layout.addWidget(self.btn_delete)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_undo)
        opt_layout.addWidget(self.btn_redo)
        opt_layout.addWidget(_make_vsep(palette.border))
        opt_layout.addWidget(self.btn_zoom_out)
        opt_layout.addWidget(self.btn_zoom_fit)
        opt_layout.addWidget(self.btn_zoom_in)

        # ---- Center Multi-Mode Workspace ----
        self.center_stack = QStackedWidget()

        # Page 0: Gallery
        gallery_page = QWidget()
        gal_layout = QVBoxLayout(gallery_page)
        gal_layout.setContentsMargins(6, 6, 6, 6)
        gal_layout.setSpacing(6)
        gal_top = QHBoxLayout()
        self.gallery_count_label = QLabel("Fabrics")
        self.gallery_count_label.setStyleSheet("font-weight: 600;")
        self.tile_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.tile_size_slider.setRange(48, 180)
        self.tile_size_slider.setValue(self._gallery_tile_px)
        self.tile_size_slider.setFixedWidth(130)
        self.tile_size_slider.setToolTip(
            "Adjust swatch tile size in Gallery (48–180 px, or Ctrl+Scroll)"
        )
        self.tile_size_slider.valueChanged.connect(self._on_tile_size_changed)
        self.tile_size_label = QLabel(f"{self._gallery_tile_px}px")
        self.tile_size_label.setMinimumWidth(36)
        gal_top.addWidget(self.gallery_count_label)
        gal_top.addStretch(1)
        gal_top.addWidget(QLabel("Tile:"))
        gal_top.addWidget(self.tile_size_slider)
        gal_top.addWidget(self.tile_size_label)
        gal_layout.addLayout(gal_top)

        self.gallery_model = FabricListModel(self, icon_size=64)
        self.gallery_view = _VirtualizedFabricView(self)
        self.gallery_view.setModel(self.gallery_model)
        self.gallery_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.gallery_view.set_grid_mode(True)
        self._apply_gallery_tile_size(self._gallery_tile_px)
        self.gallery_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.gallery_view.customContextMenuRequested.connect(self._on_gallery_context_menu)
        self.gallery_view.delete_pressed.connect(self._on_delete_selected)
        self.gallery_view.zoom_step_requested.connect(self._on_gallery_zoom_step)
        self.gallery_view.doubleClicked.connect(self._on_gallery_double_clicked)
        self.gallery_view.selectionModel().selectionChanged.connect(
            self._on_gallery_selection_changed
        )
        gal_layout.addWidget(self.gallery_view, 1)

        # Page 1: Color & Value Map
        self.color_map_canvas = FabricColorMapCanvas(dark_mode=self._dark_mode, parent=self)
        self.color_map_canvas.selection_changed.connect(self._on_canvas_selection_changed)
        self.color_map_canvas.fabric_activated.connect(self._on_canvas_fabric_activated)
        self.color_map_canvas.zoom_changed.connect(
            lambda pct: self.zoom_label.setText(f"Zoom: {pct}%")
        )

        # Page 2: Compare & Audition
        self.compare_canvas = FabricCompareCanvas(dark_mode=self._dark_mode, parent=self)
        if self._blocks:
            self.compare_canvas.set_audition_block(self._blocks[0])
        self.compare_canvas.remove_fabric_requested.connect(self._on_remove_pinned_fabric)
        self.compare_canvas.fabric_clicked.connect(self.select_fabric_by_id)
        self.compare_canvas.order_changed.connect(self._on_compare_order_changed)
        self.compare_canvas.zoom_changed.connect(
            lambda pct: self.zoom_label.setText(f"Zoom: {pct}%")
        )

        # Page 3: Stash View
        stash_page = QWidget()
        stash_layout = QVBoxLayout(stash_page)
        stash_layout.setContentsMargins(6, 6, 6, 6)
        stash_layout.setSpacing(6)
        sh_row = QHBoxLayout()
        self.stash_shorthand_edit = QLineEdit()
        self.stash_shorthand_edit.setPlaceholderText(
            'Quick-add shorthand: e.g. "3 fq Kona Indigo Bin B" or "Kona Snow 2.5yd"'
        )
        self.stash_shorthand_edit.returnPressed.connect(self._on_shorthand_stash_add)
        self.btn_shorthand_add = QPushButton("Quick Add")
        self.btn_shorthand_add.clicked.connect(self._on_shorthand_stash_add)
        sh_row.addWidget(QLabel("Quick Add:"))
        sh_row.addWidget(self.stash_shorthand_edit, 1)
        sh_row.addWidget(self.btn_shorthand_add)
        self.stash_shorthand_feedback = QLabel("")
        self.stash_shorthand_feedback.setStyleSheet(f"color: {palette.text_secondary};")
        self.stash_view = _VirtualizedFabricView(self)
        self.stash_model = FabricListModel(self, icon_size=self._stash_icon_px)
        self.stash_view.setModel(self.stash_model)
        self.stash_view.set_icon_scale(self._stash_icon_px, grid_mode=False)
        self.stash_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.stash_view.delete_pressed.connect(self._on_delete_selected)
        self.stash_view.zoom_step_requested.connect(self._on_stash_zoom_step)
        self.stash_view.selectionModel().selectionChanged.connect(
            self._on_stash_view_selection_changed
        )
        stash_layout.addLayout(sh_row)
        stash_layout.addWidget(self.stash_shorthand_feedback)
        stash_layout.addWidget(self.stash_view, 1)

        # Page 4: Cleanup & Tags
        self.cleanup_widget = FabricCleanupWidget(self._repo, parent=self)
        self.cleanup_widget.library_mutated.connect(self._on_cleanup_library_mutated)
        self.cleanup_widget.stash_mutated.connect(self.stash_changed.emit)
        self.cleanup_widget.fabric_selected.connect(self.select_fabric_by_id)

        self.center_stack.addWidget(gallery_page)
        self.center_stack.addWidget(self.color_map_canvas)
        self.center_stack.addWidget(self.compare_canvas)
        self.center_stack.addWidget(stash_page)
        self.center_stack.addWidget(self.cleanup_widget)

        # ---- Right Scrollable Studio Inspector + Resizable QSplitter ----
        self.inspector_scroll = self._build_inspector_panel(palette)
        self.workspace_splitter = build_studio_splitter(
            self.center_stack, self.inspector_scroll, initial_sizes=(780, 380)
        )

        workspace_row = QHBoxLayout()
        workspace_row.setContentsMargins(0, 0, 0, 0)
        workspace_row.setSpacing(0)
        workspace_row.addWidget(tool_rail)
        workspace_row.addWidget(self.workspace_splitter, 1)

        # ---- Bottom Studio Status Bar & Action Footer ----
        footer, footer_layout, self.hint_label, self.zoom_label = build_studio_footer(
            palette, initial_hint=FABRIC_MODE_HINTS[FabricManagerMode.GALLERY]
        )

        btn_row = QHBoxLayout()
        self.btn_footer_import = QPushButton("Import Swatch…")
        self.btn_footer_import.clicked.connect(self._on_import_single_fabric)
        self.btn_footer_export = QPushButton("Export…")
        self.btn_footer_export.clicked.connect(self._on_export_visible)
        btn_row.addWidget(self.btn_footer_import)
        btn_row.addWidget(self.btn_footer_export)
        btn_row.addStretch(1)

        self.save_btn = QPushButton("Save Changes")
        self.save_btn.setProperty("primary", True)
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._save_current_fabric_edits)
        self.save_as_new_btn = QPushButton("Save As New")
        self.save_as_new_btn.clicked.connect(self._save_current_as_new)
        self.use_btn = QPushButton("Use on Quilt")
        self.use_btn.clicked.connect(self._on_use_on_quilt)
        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.save_as_new_btn)
        btn_row.addWidget(self.use_btn)
        btn_row.addWidget(self.cancel_btn)
        footer_layout.addLayout(btn_row)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(options_bar)
        root.addLayout(workspace_row, 1)
        root.addWidget(footer)

        self._bind_shortcuts()
        self._restore_dialog_ui_state()
        self._reload_library(
            select_ids=[initial_fabric_id] if initial_fabric_id is not None else None
        )
        self.set_mode(initial_mode)

    # ------------------------------------------------------------------
    # Shortcuts & lifecycle
    # ------------------------------------------------------------------

    def _bind_shortcuts(self) -> None:
        self._shortcuts = bind_standard_studio_shortcuts(
            self,
            on_undo=self._on_undo,
            on_redo=self._on_redo,
            on_fit=self._on_zoom_fit,
            on_zoom_in=self._on_zoom_in,
            on_zoom_out=self._on_zoom_out,
        )
        self._shortcuts.extend(
            [
                QShortcut(QKeySequence.StandardKey.Find, self, activated=self._focus_search),
                QShortcut(
                    QKeySequence("Ctrl+A"),
                    self,
                    activated=self._on_select_all_shortcut,
                ),
                QShortcut(QKeySequence("1"), self, activated=lambda: self._mode_key(0)),
                QShortcut(QKeySequence("2"), self, activated=lambda: self._mode_key(1)),
                QShortcut(QKeySequence("3"), self, activated=lambda: self._mode_key(2)),
                QShortcut(QKeySequence("4"), self, activated=lambda: self._mode_key(3)),
                QShortcut(QKeySequence("5"), self, activated=lambda: self._mode_key(4)),
            ]
        )

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _on_select_all_shortcut(self) -> None:
        if is_text_input_focused(self):
            return
        if self._mode == FabricManagerMode.GALLERY:
            self.gallery_view.selectAll()
        elif self._mode == FabricManagerMode.STASH:
            self.stash_view.selectAll()

    def _mode_key(self, idx: int) -> None:
        if is_text_input_focused(self):
            return
        modes = (
            FabricManagerMode.GALLERY,
            FabricManagerMode.COLOR_MAP,
            FabricManagerMode.COMPARE,
            FabricManagerMode.STASH,
            FabricManagerMode.CLEANUP,
        )
        if 0 <= idx < len(modes):
            self.set_mode(modes[idx])

    def _restore_dialog_ui_state(self) -> None:
        if self._settings is None or not hasattr(self, "preview_splitter"):
            return
        raw = self._settings.value("fabric_manager/preview_splitter_sizes")
        if isinstance(raw, (list, tuple)) and len(raw) == 2:
            try:
                sizes = [max(100, int(raw[0])), max(120, int(raw[1]))]
                self.preview_splitter.setSizes(sizes)
            except (TypeError, ValueError):
                pass

    def _save_dialog_ui_state(self) -> None:
        if self._settings is None or not hasattr(self, "preview_splitter"):
            return
        sizes = self.preview_splitter.sizes()
        if len(sizes) == 2:
            self._settings.setValue(
                "fabric_manager/preview_splitter_sizes",
                [int(sizes[0]), int(sizes[1])],
            )

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._confirm_discard_unsaved_edits():
            event.ignore()
            return
        self._save_dialog_ui_state()
        super().closeEvent(event)

    def reject(self) -> None:
        if not self._confirm_discard_unsaved_edits():
            return
        self._save_dialog_ui_state()
        super().reject()

    def accept(self) -> None:
        self._save_dialog_ui_state()
        super().accept()

    def _confirm_discard_unsaved_edits(self) -> bool:
        if not self._inspector_dirty or self._current_fabric is None:
            return True
        res = QMessageBox.question(
            self,
            "Unsaved Fabric Changes",
            f"Save changes to '{self._current_fabric.name}' before closing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if res == QMessageBox.StandardButton.Save:
            return self._save_current_fabric_edits() is not None
        if res == QMessageBox.StandardButton.Discard:
            self._inspector_dirty = False
            return True
        return False

    # ------------------------------------------------------------------
    # Modes, Filtering, Selection & Refresh
    # ------------------------------------------------------------------

    def set_mode(self, mode: FabricManagerMode) -> None:
        self._mode = mode
        mode_map = {
            FabricManagerMode.GALLERY: (0, self.btn_mode_gallery),
            FabricManagerMode.COLOR_MAP: (1, self.btn_mode_color_map),
            FabricManagerMode.COMPARE: (2, self.btn_mode_compare),
            FabricManagerMode.STASH: (3, self.btn_mode_stash),
            FabricManagerMode.CLEANUP: (4, self.btn_mode_cleanup),
        }
        page_idx, btn = mode_map[mode]
        btn.setChecked(True)
        self.center_stack.setCurrentIndex(page_idx)
        self.tool_badge.setText(FABRIC_MODE_TITLES[mode])
        self.hint_label.setText(FABRIC_MODE_HINTS[mode])

        is_gallery = mode == FabricManagerMode.GALLERY
        is_map = mode == FabricManagerMode.COLOR_MAP
        is_compare = mode == FabricManagerMode.COMPARE
        show_filters = is_gallery or mode == FabricManagerMode.STASH
        apply_visibility_map(
            (
                (self.filter_combo, show_filters),
                (self.mfr_combo, show_filters),
                (self.collection_combo, show_filters),
                (self.tag_combo, show_filters),
                (self.sort_combo, show_filters),
                (self.gallery_view_toggle, is_gallery),
                (self.map_layout_combo, is_map),
                (self.map_gray_btn, is_map or is_compare),
                (self.compare_block_combo, is_compare),
                (self.btn_cycle_slots, is_compare),
                (self.btn_clear_compare, is_compare),
                (self.btn_save_compare_palette, is_compare),
            )
        )

        if mode == FabricManagerMode.CLEANUP:
            self.cleanup_widget.refresh()
        elif mode == FabricManagerMode.COMPARE:
            self._refresh_compare_board()
            self.zoom_label.setText(f"Zoom: {self.compare_canvas.zoom_percent()}%")
        elif mode == FabricManagerMode.COLOR_MAP:
            self.zoom_label.setText(f"Zoom: {self.color_map_canvas.zoom_percent()}%")
        else:
            self.zoom_label.setText("Zoom: 100%")

    def _compute_doc_fabric_ids(self) -> set[int]:
        if self._document is None:
            return set()
        report = estimate_yardage(self._document, waste_factor=1.0, include_hidden=True)
        used_keys = {e.fabric_id for e in report.entries}
        ids: set[int] = set()
        for key, fab in self._document.fabrics.items():
            if key in used_keys and fab.source_library_id is not None:
                ids.add(fab.source_library_id)
        if not ids:
            for fab in self._document.fabrics.values():
                if fab.source_library_id is not None:
                    ids.add(fab.source_library_id)
        return ids

    def _reload_library(self, *, select_ids: list[int] | None = None) -> None:
        self._all_fabrics = self._repo.list_fabrics()
        self._stash_yards = self._repo.stash_summary_by_fabric()
        self._refresh_filter_combos()
        self._apply_filters(preserve_ids=select_ids)
        self._refresh_compare_board()
        if self._mode == FabricManagerMode.CLEANUP:
            self.cleanup_widget.refresh()

    def _refresh_filter_combos(self) -> None:
        self._syncing_filters = True
        try:
            prev_mfr = self.mfr_combo.currentData() or ""
            prev_coll = self.collection_combo.currentData() or ""
            prev_tag = self.tag_combo.currentData() or ""

            self.mfr_combo.clear()
            self.mfr_combo.addItem("All Brands", "")
            for mfr in self._repo.list_manufacturers():
                self.mfr_combo.addItem(mfr, mfr)
            idx = self.mfr_combo.findData(prev_mfr)
            self.mfr_combo.setCurrentIndex(idx if idx >= 0 else 0)

            self.collection_combo.clear()
            self.collection_combo.addItem("All Collections", "")
            for coll in self._repo.list_collections():
                self.collection_combo.addItem(coll, coll)
            cidx = self.collection_combo.findData(prev_coll)
            self.collection_combo.setCurrentIndex(cidx if cidx >= 0 else 0)

            self.tag_combo.clear()
            self.tag_combo.addItem("All Tags", "")
            for tag in self._repo.list_tags():
                self.tag_combo.addItem(f"#{tag}", tag)
            tidx = self.tag_combo.findData(prev_tag)
            self.tag_combo.setCurrentIndex(tidx if tidx >= 0 else 0)
        finally:
            self._syncing_filters = False

    def _apply_filters(
        self,
        *_args: object,
        preserve_ids: list[int] | None = None,
    ) -> None:
        if self._syncing_filters:
            return
        if preserve_ids is None:
            preserve_ids = [
                f.source_library_id
                for f in self.selected_fabrics()
                if f.source_library_id is not None
            ]

        search = self.search_edit.text().strip()
        flt = str(self.filter_combo.currentData() or "all")
        mfr = str(self.mfr_combo.currentData() or "") or None
        coll = str(self.collection_combo.currentData() or "") or None
        tag = str(self.tag_combo.currentData() or "") or None
        sort_by = str(self.sort_combo.currentData() or "id")

        favorites_only = flt == "favorites"
        in_stash_only = flt == "in_stash"
        has_image = True if flt == "has_image" else None
        ftype = flt.split(":", 1)[1] if flt.startswith("type:") else None
        lib_ids = self._doc_fabric_lib_ids if flt == "in_quilt" else None

        filtered = self._repo.query_fabrics(
            search=search,
            manufacturer=mfr,
            collection=coll,
            fabric_type=ftype,
            tag=tag,
            favorites_only=favorites_only,
            in_stash_only=in_stash_only,
            has_image=has_image,
            library_ids=lib_ids,
            sort_by=sort_by,
        )
        self._filtered_fabrics = filtered
        self.gallery_model.set_stash_summary(self._stash_yards)
        self.gallery_model.set_fabrics(filtered)

        stash_only = [
            f
            for f in filtered
            if f.source_library_id is not None
            and self._stash_yards.get(f.source_library_id, 0.0) > 1e-6
        ]
        self.stash_model.set_stash_summary(self._stash_yards)
        self.stash_model.set_fabrics(stash_only)

        total = self._repo.count_fabrics()
        self.gallery_count_label.setText(
            f"Fabrics ({total})" if len(filtered) == total else f"Fabrics ({len(filtered)}/{total})"
        )

        # Restore selection
        target_set = set(preserve_ids or ())
        self._select_ids_in_view(self.gallery_view, self.gallery_model, target_set)
        self._select_ids_in_view(self.stash_view, self.stash_model, target_set)

        selected = self.selected_fabrics()
        sel_id_set = {f.source_library_id for f in selected if f.source_library_id is not None}
        self.color_map_canvas.set_fabrics(
            filtered, stash_yards=self._stash_yards, selected_ids=sel_id_set
        )
        self._populate_inspector(selected)

    @staticmethod
    def _select_ids_in_view(
        view: _VirtualizedFabricView,
        model: FabricListModel,
        target_ids: set[int],
    ) -> None:
        sm = view.selectionModel()
        if sm is None:
            return
        sm.blockSignals(True)
        try:
            sm.clearSelection()
            matched_rows = [
                row
                for row, fab in enumerate(model.fabrics())
                if fab.source_library_id is not None and fab.source_library_id in target_ids
            ]
            if not matched_rows and model.rowCount() > 0:
                matched_rows = [0]
            for idx, row in enumerate(matched_rows):
                midx = model.index(row, 0)
                if idx == 0:
                    view.setCurrentIndex(midx)
                sm.select(midx, sm.SelectionFlag.Select)
        finally:
            sm.blockSignals(False)

    def selected_fabrics(self) -> list[Fabric]:
        view = self.stash_view if self._mode == FabricManagerMode.STASH else self.gallery_view
        model = self.stash_model if self._mode == FabricManagerMode.STASH else self.gallery_model
        sm = view.selectionModel()
        if sm is None:
            return []
        rows = sorted({idx.row() for idx in sm.selectedIndexes()})
        out: list[Fabric] = []
        for r in rows:
            fab = model.fabric_at(r)
            if fab is not None:
                out.append(fab)
        return out

    def select_fabric_by_id(self, fabric_id: int) -> bool:
        target = {int(fabric_id)}
        self._select_ids_in_view(self.gallery_view, self.gallery_model, target)
        self._select_ids_in_view(self.stash_view, self.stash_model, target)
        self.color_map_canvas.set_selected_ids(target)
        fab = next((f for f in self._all_fabrics if f.source_library_id == fabric_id), None)
        if fab is None:
            return False
        self._populate_inspector([fab])
        return True

    def select_fabric_by_name(self, name: str) -> bool:
        fab = next((f for f in self._all_fabrics if f.name == name), None)
        if fab is not None and fab.source_library_id is not None:
            return self.select_fabric_by_id(fab.source_library_id)
        return False

    def _on_gallery_selection_changed(self, *_args: object) -> None:
        sm = self.gallery_view.selectionModel()
        rows = sorted({idx.row() for idx in sm.selectedIndexes()}) if sm else []
        selected = [
            fab for r in rows if (fab := self.gallery_model.fabric_at(r)) is not None
        ]
        sel_ids = {f.source_library_id for f in selected if f.source_library_id is not None}
        self.color_map_canvas.set_selected_ids(sel_ids)
        self._populate_inspector(selected)

    def _on_stash_view_selection_changed(self, *_args: object) -> None:
        sm = self.stash_view.selectionModel()
        rows = sorted({idx.row() for idx in sm.selectedIndexes()}) if sm else []
        selected = [
            fab for r in rows if (fab := self.stash_model.fabric_at(r)) is not None
        ]
        self._populate_inspector(selected)

    def _on_canvas_selection_changed(self, id_list: list[int]) -> None:
        target = set(id_list)
        self._select_ids_in_view(self.gallery_view, self.gallery_model, target)
        selected = [
            f
            for f in self._filtered_fabrics
            if f.source_library_id is not None and f.source_library_id in target
        ]
        self._populate_inspector(selected)

    def _on_canvas_fabric_activated(self, fabric_id: int) -> None:
        if self.select_fabric_by_id(fabric_id):
            self._on_use_on_quilt()

    def _on_gallery_double_clicked(self, index: QModelIndex) -> None:
        fab = self.gallery_model.fabric_at(index.row())
        if fab is not None:
            self._current_fabric = fab
            self._on_use_on_quilt()

    def _on_gallery_list_toggled(self, list_mode: bool) -> None:
        if list_mode:
            self.gallery_view.set_grid_mode(False)
            self.gallery_model.set_icon_size(32)
            self.gallery_view_toggle.setText("Grid")
        else:
            self.gallery_view.set_grid_mode(True)
            self._apply_gallery_tile_size(self._gallery_tile_px)
            self.gallery_view_toggle.setText("List")

    def _on_tile_size_changed(self, px: int) -> None:
        self._gallery_tile_px = px
        self.tile_size_label.setText(f"{px}px")
        self._apply_gallery_tile_size(px)

    def _on_gallery_zoom_step(self, step: int) -> None:
        self.tile_size_slider.setValue(
            max(48, min(180, self.tile_size_slider.value() + int(step) * 12))
        )

    def _on_stash_zoom_step(self, step: int) -> None:
        self._stash_icon_px = max(24, min(96, self._stash_icon_px + int(step) * 8))
        self.stash_model.set_icon_size(self._stash_icon_px)
        self.stash_view.set_icon_scale(self._stash_icon_px, grid_mode=False)
        self.zoom_label.setText(f"Thumb: {self._stash_icon_px}px")

    def _apply_gallery_tile_size(self, px: int) -> None:
        icon_px = max(28, px - 22)
        grid_mode = not self.gallery_view_toggle.isChecked()
        self.gallery_model.set_icon_size(icon_px)
        self.gallery_view.set_icon_scale(icon_px, grid_mode=grid_mode)
        if grid_mode:
            self.gallery_view.setGridSize(QSize(px + 12, px + 18))
        if self._mode == FabricManagerMode.GALLERY and hasattr(self, "zoom_label"):
            self.zoom_label.setText(f"Tile: {px}px")

    def _on_map_layout_changed(self) -> None:
        mode = str(self.map_layout_combo.currentData() or "hue_value")
        self.color_map_canvas.set_layout_mode(mode)

    def _on_grayscale_toggled(self, checked: bool) -> None:
        self.color_map_canvas.set_grayscale(checked)
        self.compare_canvas.set_grayscale(checked)

    def _on_audition_block_changed(self) -> None:
        blk = self.compare_block_combo.currentData()
        self.compare_canvas.set_audition_block(blk if isinstance(blk, Block) else None)

    def _pin_fabric_id(self, fabric_id: int) -> None:
        if fabric_id not in self._pinned_ids:
            self._pinned_ids.add(fabric_id)
            self._pinned_order.append(fabric_id)

    def _unpin_fabric_id(self, fabric_id: int) -> None:
        self._pinned_ids.discard(fabric_id)
        self._pinned_order = [fid for fid in self._pinned_order if fid != fabric_id]

    def _clear_pinned_fabrics(self) -> None:
        self._pinned_ids.clear()
        self._pinned_order.clear()

    def _on_clear_compare_tray(self) -> None:
        self._clear_pinned_fabrics()
        self._refresh_compare_board()
        if self._current_fabric is not None:
            self.btn_pin_compare.setChecked(False)
            self.btn_pin_compare.setText("Pin to Compare")

    def _on_remove_pinned_fabric(self, fabric_id: int) -> None:
        self._unpin_fabric_id(fabric_id)
        self._refresh_compare_board()
        if self._current_fabric is not None and self._current_fabric.source_library_id == fabric_id:
            self.btn_pin_compare.setChecked(False)
            self.btn_pin_compare.setText("Pin to Compare")

    def _on_compare_order_changed(self, ordered_ids: list[int]) -> None:
        seen: set[int] = set()
        new_order: list[int] = []
        for fid in ordered_ids:
            if fid in self._pinned_ids and fid not in seen:
                new_order.append(fid)
                seen.add(fid)
        for fid in self._pinned_order:
            if fid in self._pinned_ids and fid not in seen:
                new_order.append(fid)
                seen.add(fid)
        self._pinned_order = new_order

    def pinned_fabrics(self) -> list[Fabric]:
        by_id = {
            f.source_library_id: f for f in self._all_fabrics if f.source_library_id is not None
        }
        return [by_id[fid] for fid in self._pinned_order if fid in by_id]

    def save_compare_tray_as_palette(self, name: str | None = None) -> ColorPalette | None:
        pinned = self.pinned_fabrics()
        if not pinned:
            return None
        if name is None:
            entered, ok = QInputDialog.getText(
                self,
                "Save Compare Board as Palette",
                "Palette name:",
                text="Compare Board Palette",
            )
            if not ok:
                return None
            pal_name = entered.strip() or "Compare Board Palette"
        else:
            pal_name = name.strip() or "Compare Board Palette"
        pal = build_palette_from_fabrics(
            pal_name,
            pinned,
            source="compare_board",
            notes=f"Saved from Compare & Audition ({len(pinned)} fabrics).",
        )
        saved = self._repo.add_color_palette(pal, unique_name=True)
        self.save_palette_requested.emit(pinned)
        self.palettes_changed.emit()
        return saved

    def _refresh_compare_board(self) -> None:
        by_id = {
            f.source_library_id: f for f in self._all_fabrics if f.source_library_id is not None
        }
        self._pinned_order = [
            fid for fid in self._pinned_order if fid in self._pinned_ids and fid in by_id
        ]
        for fid in sorted(self._pinned_ids):
            if fid in by_id and fid not in self._pinned_order:
                self._pinned_order.append(fid)
        pinned = [by_id[fid] for fid in self._pinned_order if fid in by_id]
        self.compare_canvas.set_pinned_fabrics(pinned, stash_yards=self._stash_yards)

    def _on_cleanup_library_mutated(self) -> None:
        self._reload_library()
        self.library_changed.emit()

    def _on_zoom_in(self) -> None:
        if self._mode == FabricManagerMode.COLOR_MAP:
            self.color_map_canvas.zoom_in()
        elif self._mode == FabricManagerMode.COMPARE:
            self.compare_canvas.zoom_in()
        elif self._mode == FabricManagerMode.GALLERY:
            self.tile_size_slider.setValue(min(180, self.tile_size_slider.value() + 12))
        elif self._mode == FabricManagerMode.STASH:
            self._on_stash_zoom_step(1)

    def _on_zoom_out(self) -> None:
        if self._mode == FabricManagerMode.COLOR_MAP:
            self.color_map_canvas.zoom_out()
        elif self._mode == FabricManagerMode.COMPARE:
            self.compare_canvas.zoom_out()
        elif self._mode == FabricManagerMode.GALLERY:
            self.tile_size_slider.setValue(max(48, self.tile_size_slider.value() - 12))
        elif self._mode == FabricManagerMode.STASH:
            self._on_stash_zoom_step(-1)

    def _on_zoom_fit(self) -> None:
        if self._mode == FabricManagerMode.COLOR_MAP:
            self.color_map_canvas.fit_view()
        elif self._mode == FabricManagerMode.COMPARE:
            self.compare_canvas.fit_view()
        elif self._mode == FabricManagerMode.GALLERY:
            self.tile_size_slider.setValue(84)
        elif self._mode == FabricManagerMode.STASH:
            self._stash_icon_px = 36
            self.stash_model.set_icon_size(36)
            self.stash_view.set_icon_scale(36, grid_mode=False)
            self.zoom_label.setText("Thumb: 36px")

    def _on_gallery_context_menu(self, pos: QPoint) -> None:
        idx = self.gallery_view.indexAt(pos)
        if idx.isValid() and not self.gallery_view.selectionModel().isSelected(idx):
            self.gallery_view.setCurrentIndex(idx)
        selected = self.selected_fabrics()
        if not selected:
            return
        menu = QMenu(self)
        if len(selected) == 1:
            fab = selected[0]
            use_act = QAction("Use on Quilt", menu)
            use_act.triggered.connect(self._on_use_on_quilt)
            menu.addAction(use_act)
            pin_act = QAction("Pin to Compare", menu)
            pin_act.triggered.connect(self._on_compare_selected)
            menu.addAction(pin_act)
            dup_act = QAction("Duplicate Fabric", menu)
            dup_act.triggered.connect(self._on_duplicate_selected)
            menu.addAction(dup_act)
            fav_act = QAction(
                "Remove from Favorites" if fab.is_favorite else "Add to Favorites", menu
            )
            fav_act.triggered.connect(
                lambda: (
                    self.edit_favorite_check.setChecked(not fab.is_favorite),
                    self._save_current_fabric_edits(),
                )
            )
            menu.addAction(fav_act)
            menu.addSeparator()
            del_act = QAction("Delete Fabric…", menu)
            del_act.triggered.connect(self._on_delete_selected)
            menu.addAction(del_act)
        else:
            cmp_act = QAction(f"Compare {len(selected)} Fabrics", menu)
            cmp_act.triggered.connect(self._on_compare_selected)
            menu.addAction(cmp_act)
            mrg_act = QAction(f"Merge {len(selected)} Fabrics…", menu)
            mrg_act.triggered.connect(self._on_merge_selected)
            menu.addAction(mrg_act)
            exp_act = QAction(f"Export {len(selected)} Fabrics…", menu)
            exp_act.triggered.connect(self._on_export_selected)
            menu.addAction(exp_act)
            menu.addSeparator()
            del_act = QAction(f"Delete {len(selected)} Fabrics…", menu)
            del_act.triggered.connect(self._on_delete_selected)
            menu.addAction(del_act)
        menu.exec(self.gallery_view.viewport().mapToGlobal(pos))
