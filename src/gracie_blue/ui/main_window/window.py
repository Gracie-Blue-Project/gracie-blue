from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QChildEvent, QEvent, QObject, QSettings, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDockWidget,
    QFrame,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QTabBar,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    Fabric,
    QuiltDocument,
)
from gracie_blue.operations import (
    CanvasItemClipboard,
    CellClipboard,
    DocumentHistory,
    RecolorScope,
)
from gracie_blue.storage import (
    AutosaveManager,
    LibraryRepository,
    RecentFilesStore,
    SwatchStore,
)
from gracie_blue.ui.canvas import CanvasTool, QuiltCanvasView
from gracie_blue.ui.dialogs import (
    create_new_quilt_document,
)
from gracie_blue.ui.history_panel import HistoryPanelWidget
from gracie_blue.ui.layers_panel import LayersPanelWidget
from gracie_blue.ui.main_window.actions import MainWindowActionsMixin
from gracie_blue.ui.main_window.blocks import MainWindowBlocksMixin
from gracie_blue.ui.main_window.cells import MainWindowCellsMixin
from gracie_blue.ui.main_window.context_menu import MainWindowContextMenuMixin
from gracie_blue.ui.main_window.export_actions import MainWindowExportMixin
from gracie_blue.ui.main_window.fabrics_stash import MainWindowFabricsStashMixin
from gracie_blue.ui.main_window.file_ops import MainWindowFileOpsMixin
from gracie_blue.ui.main_window.fpp import MainWindowFPPMixin
from gracie_blue.ui.main_window.freeform import MainWindowFreeformMixin
from gracie_blue.ui.main_window.fussy_cut import MainWindowFussyCutMixin
from gracie_blue.ui.main_window.layer_groups import MainWindowLayerGroupsMixin
from gracie_blue.ui.main_window.layers import MainWindowLayersMixin
from gracie_blue.ui.main_window.menus_toolbars import MainWindowMenusMixin
from gracie_blue.ui.main_window.modular_fill import MainWindowModularFillMixin
from gracie_blue.ui.main_window.motifs import MainWindowMotifsMixin
from gracie_blue.ui.main_window.palettes import MainWindowPalettesMixin
from gracie_blue.ui.main_window.pattern_fill import MainWindowPatternFillMixin
from gracie_blue.ui.main_window.settings_theme import MainWindowSettingsMixin
from gracie_blue.ui.main_window.workflow_extras import MainWindowWorkflowMixin
from gracie_blue.ui.palette import AssetPaletteWidget
from gracie_blue.ui.properties_panel import PropertiesPanelWidget
from gracie_blue.ui.rulers import CanvasRulerContainer
from gracie_blue.ui.settings_dialog import StudioPreferences
from gracie_blue.ui.theme import ThemeName
from gracie_blue.ui.workspace_layouts import WorkspaceLayoutStore


class MainWindow(
    MainWindowActionsMixin,
    MainWindowMenusMixin,
    MainWindowFabricsStashMixin,
    MainWindowBlocksMixin,
    MainWindowLayersMixin,
    MainWindowFreeformMixin,
    MainWindowCellsMixin,
    MainWindowModularFillMixin,
    MainWindowSettingsMixin,
    MainWindowContextMenuMixin,
    MainWindowWorkflowMixin,
    MainWindowFPPMixin,
    MainWindowFussyCutMixin,
    MainWindowLayerGroupsMixin,
    MainWindowMotifsMixin,
    MainWindowPalettesMixin,
    MainWindowPatternFillMixin,
    MainWindowExportMixin,
    MainWindowFileOpsMixin,
    QMainWindow,
):
    """Primary Gracie Blue quilt designer window."""

    def __init__(
        self,
        *,
        library_repo: LibraryRepository | None = None,
        document: QuiltDocument | None = None,
        recent_files_store: RecentFilesStore | None = None,
        autosave_manager: AutosaveManager | None = None,
        swatch_store: SwatchStore | None = None,
        settings: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._owns_repo = library_repo is None
        self._library_repo = library_repo if library_repo is not None else LibraryRepository()
        self._temp_session_dir: Path | None = None
        if (
            recent_files_store is None
            or autosave_manager is None
            or swatch_store is None
            or settings is None
        ):
            if not self._owns_repo:
                import tempfile

                self._temp_session_dir = Path(tempfile.mkdtemp(prefix="gracie_blue_session_"))
        self._settings = (
            settings
            if settings is not None
            else (
                QSettings(
                    str(self._temp_session_dir / "settings.ini"),
                    QSettings.Format.IniFormat,
                )
                if self._temp_session_dir is not None
                else QSettings("GracieBlue", "GracieBlue")
            )
        )
        self._workspace_store = WorkspaceLayoutStore(self._settings)
        self._recent_files = (
            recent_files_store
            if recent_files_store is not None
            else RecentFilesStore(
                (self._temp_session_dir / "recent_files.json")
                if self._temp_session_dir is not None
                else None
            )
        )
        self._autosave = (
            autosave_manager
            if autosave_manager is not None
            else AutosaveManager(
                (self._temp_session_dir / "autosave")
                if self._temp_session_dir is not None
                else None
            )
        )
        self._swatch_store = (
            swatch_store
            if swatch_store is not None
            else SwatchStore(
                (self._temp_session_dir / "swatches")
                if self._temp_session_dir is not None
                else None
            )
        )

        self._document: QuiltDocument = (
            document if document is not None else create_new_quilt_document()
        )
        self._current_file: Path | None = None
        self._is_modified: bool = False
        self._place_slot_overrides: dict[str, dict[int, Fabric]] = {}
        self._recolor_scope: RecolorScope = RecolorScope.PATCH
        self._cell_clipboard: CellClipboard | None = None
        self._item_clipboard: CanvasItemClipboard | None = None
        self._paint_stroke_dirty: bool = False
        self._theme: ThemeName = "light"
        self._workspace_preset: str = "design"
        self._canvas_focus_active: bool = False
        self._pre_focus_dock_visibility: dict[str, bool] = {}
        self._pre_focus_raised_docks: list[str] = []
        self._pre_focus_toolbar_visibility: dict[str, bool] = {}
        self._pre_focus_rulers_visible: bool = True
        self._syncing_zoom_slider: bool = False
        self._ui_ready: bool = False
        self._refreshing_palette: bool = False
        self._sampling_eyedropper: bool = False
        self.preferences: StudioPreferences = StudioPreferences()
        self.history = DocumentHistory(max_steps=100)

        self.resize(1280, 800)
        self.setDockOptions(
            QMainWindow.DockOption.AnimatedDocks
            | QMainWindow.DockOption.AllowNestedDocks
            | QMainWindow.DockOption.AllowTabbedDocks
            | QMainWindow.DockOption.GroupedDragging
        )
        self.setTabPosition(
            Qt.DockWidgetArea.AllDockWidgetAreas,
            QTabWidget.TabPosition.North,
        )

        # Central interactive canvas wrapped in synchronized rulers + inner toolbar host
        self.canvas = QuiltCanvasView(self)
        self.canvas_container = CanvasRulerContainer(self.canvas, self)
        self.canvas_container.unit_cycle_requested.connect(self.cycle_display_units)
        self.canvas_workspace = QMainWindow(self)
        self.canvas_workspace.setWindowFlags(Qt.WindowType.Widget)
        self.canvas_workspace.setObjectName("CanvasWorkspace")
        self.canvas_workspace.setCentralWidget(self.canvas_container)
        self.setCentralWidget(self.canvas_workspace)

        def _make_dock(
            title: str,
            obj_name: str,
            widget: QWidget,
            *,
            min_w: int = 230,
        ) -> QDockWidget:
            dock = QDockWidget(title, self)
            dock.setObjectName(obj_name)
            dock.setFeatures(
                QDockWidget.DockWidgetFeature.DockWidgetMovable
                | QDockWidget.DockWidgetFeature.DockWidgetFloatable
                | QDockWidget.DockWidgetFeature.DockWidgetClosable
            )
            dock.setMinimumWidth(min_w)
            card = QFrame(dock)
            card.setProperty("dockCard", True)
            card_lay = QVBoxLayout(card)
            card_lay.setContentsMargins(2, 2, 2, 2)
            card_lay.setSpacing(0)
            card_lay.addWidget(widget)
            dock.setWidget(card)
            dock.topLevelChanged.connect(lambda _f: self._sync_dock_chrome())
            return dock

        # Left sidebar independent tabbable asset panels (Blocks, FPP, Fabrics, Colors, Palettes)
        self.palette = AssetPaletteWidget(self, detached_panels=True)
        self.blocks_dock = _make_dock("Blocks", "BlocksDock", self.palette.blocks_panel, min_w=240)
        self.fpp_dock = _make_dock("FPP", "FppDock", self.palette.fpp_panel, min_w=240)
        self.motifs_dock = _make_dock("Motifs", "MotifsDock", self.palette.motifs_panel, min_w=240)
        self.fabrics_dock = _make_dock(
            "Fabrics", "FabricsDock", self.palette.fabrics_panel, min_w=240
        )
        self.colors_dock = _make_dock("Colors", "ColorsDock", self.palette.colors_panel, min_w=240)
        self.palettes_dock = _make_dock(
            "Palettes", "PalettesDock", self.palette.palettes_panel, min_w=240
        )
        self.palette.bind_panel_docks(
            blocks_dock=self.blocks_dock,
            fpp_dock=self.fpp_dock,
            fabrics_dock=self.fabrics_dock,
            colors_dock=self.colors_dock,
            palettes_dock=self.palettes_dock,
        )
        self.palette_dock = self.blocks_dock  # Compatibility alias

        # Right sidebar independent tabbable panels (Layers, History, Inspector, Transform, Quilt)
        self.layers_panel = LayersPanelWidget(self)
        self.layers_dock = _make_dock("Layers", "LayersDock", self.layers_panel, min_w=265)

        self.history_panel = HistoryPanelWidget(self)
        self.history_dock = _make_dock("History", "HistoryDock", self.history_panel, min_w=265)

        self.properties_panel = PropertiesPanelWidget(self, detached_panels=True)
        self.properties_dock = _make_dock(
            "Inspector", "PropertiesDock", self.properties_panel, min_w=265
        )
        assert self.properties_panel.transform_panel is not None
        assert self.properties_panel.quilt_panel is not None
        self.transform_dock = _make_dock(
            "Transform", "TransformDock", self.properties_panel.transform_panel, min_w=265
        )
        self.quilt_dock = _make_dock(
            "Quilt", "QuiltDock", self.properties_panel.quilt_panel, min_w=265
        )
        self._build_compact_dock_switchers()

        self._apply_default_dock_layout("design")

        # Actions, toolbars (floatable Tools + context Tool Options), menus, status bar
        self._create_actions()
        self._create_toolbar()
        self._create_menus()
        self._create_status_bar()

        # Connect floating Design Wall overlay pill
        dw_bar = self.canvas_container.design_wall_bar
        dw_bar.grayscale_toggled.connect(self.action_toggle_grayscale.setChecked)
        dw_bar.realism_toggled.connect(self.action_toggle_realism.setChecked)
        dw_bar.grid_toggled.connect(self.action_toggle_grid.setChecked)
        dw_bar.fit_requested.connect(self.canvas.fit_quilt_in_view)
        dw_bar.step_back_requested.connect(self._step_back_design_wall)
        dw_bar.exit_requested.connect(self.toggle_canvas_focus)
        self.action_toggle_grayscale.toggled.connect(self._sync_design_wall_bar)
        self.action_toggle_realism.toggled.connect(self._sync_design_wall_bar)
        self.action_toggle_grid.toggled.connect(self._sync_design_wall_bar)

        # Connect canvas signals
        self.canvas.cell_clicked.connect(self._on_cell_clicked)
        self.canvas.cell_painted.connect(self._on_cell_drag_painted)
        self.canvas.paint_stroke_finished.connect(self._on_paint_stroke_finished)
        self.canvas.patch_clicked.connect(self._on_patch_clicked)
        self.canvas.border_clicked.connect(self._on_border_clicked)
        self.canvas.border_patch_clicked.connect(self._on_border_patch_clicked)
        self.canvas.freeform_item_clicked.connect(self._on_freeform_item_clicked)
        self.canvas.fpp_piece_clicked.connect(self._on_fpp_piece_clicked)
        self.canvas.sashing_clicked.connect(self._on_sashing_clicked)
        self.canvas.freeform_item_selected.connect(self._on_canvas_freeform_selected)
        self.canvas.freeform_item_transformed.connect(self._on_canvas_freeform_transformed)
        self.canvas.freeform_block_resized.connect(self._on_canvas_freeform_block_resized)
        self.canvas.cell_transform_changed.connect(self._on_canvas_cell_transform_changed)
        self.canvas.cell_transform_finished.connect(self._on_canvas_cell_transform_finished)
        self.canvas.freeform_polygon_points_changed.connect(self._on_canvas_freeform_points_changed)
        self.canvas.freeform_node_edit_toggled.connect(
            self.tool_options.set_freeform_node_edit_checked
        )
        self.canvas.freeform_drag_finished.connect(self._on_canvas_freeform_drag_finished)
        self.canvas.freeform_item_delete_requested.connect(self.delete_freeform_item)
        self.canvas.canvas_point_clicked.connect(self._on_canvas_point_clicked)
        self.canvas.canvas_context_menu_requested.connect(self._on_canvas_context_menu_requested)
        self.canvas.freeform_polygon_finished.connect(self._on_freeform_polygon_finished)
        self.canvas.eyedropper_sampled.connect(self._on_eyedropper_sampled)
        self.canvas.eyedropper_block_coloring_sampled.connect(
            self._on_eyedropper_block_coloring_sampled
        )
        self.canvas.measurement_changed.connect(self._on_canvas_measurement_changed)
        self.canvas.cursor_moved_in.connect(self._on_cursor_moved)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.selection_changed.connect(self._on_selection_changed)
        self.canvas.freeform_multi_selection_changed.connect(
            self._on_canvas_freeform_multi_selected
        )
        self.canvas.freeform_group_moved.connect(self._on_canvas_freeform_group_moved)
        self.canvas.fussy_loupe_updated.connect(self._on_canvas_fussy_loupe_updated)
        self.canvas.fussy_loupe_dialog_requested.connect(
            self._on_canvas_fussy_loupe_dialog_requested
        )
        self.canvas.freeform_multi_delete_requested.connect(self.delete_freeform_items)
        self.canvas.grid_cells_delete_requested.connect(self._clear_cells)

        # Connect palette signals
        self.palette.block_selected.connect(self._on_palette_block_selected)
        self.palette.fabric_selected.connect(self._on_palette_fabric_selected)
        self.palette.add_fabric_requested.connect(self._on_add_fabric)
        self.palette.batch_import_requested.connect(self._on_batch_import_fabrics)
        self.palette.manage_stash_requested.connect(self._on_manage_stash)
        self.palette.quick_stash_add_requested.connect(self._on_quick_stash_add)
        self.palette.extract_palette_requested.connect(self._on_extract_hero_palette)
        self.palette.find_closest_fabric_requested.connect(self._on_find_closest_fabric)
        self.palette.match_quilt_sketch_colors_requested.connect(
            self._on_match_quilt_sketch_colors
        )
        self.palette.fabric_favorite_toggled.connect(self._on_toggle_fabric_favorite)
        self.palette.delete_fabric_requested.connect(self._on_delete_fabric)
        self.palette.manage_fabrics_requested.connect(self.open_fabric_manager)
        self.palette.edit_fabric_requested.connect(self.open_fabric_manager)
        self.palette.duplicate_fabric_requested.connect(self._on_duplicate_fabric)
        self.palette.design_block_requested.connect(self._on_design_new_block)
        self.palette.edit_block_requested.connect(self._on_edit_block)
        self.palette.delete_block_requested.connect(self._on_delete_block)
        self.palette.use_block_requested.connect(self._on_use_block_from_context_menu)
        self.palette.fill_with_block_requested.connect(self._on_fill_with_block_from_context_menu)
        self.palette.export_block_requested.connect(self._on_export_single_block)
        self.palette.design_fpp_requested.connect(self.open_fpp_designer)
        self.palette.fpp_pattern_selected.connect(self._on_palette_fpp_selected)
        self.palette.active_placeable_changed.connect(self._on_palette_tab_changed)
        self.palette.use_fpp_requested.connect(self._on_use_fpp_as_block)
        self.palette.fill_with_fpp_requested.connect(self._on_fill_with_fpp)
        self.palette.edit_fpp_requested.connect(self._on_edit_fpp_pattern)
        self.palette.duplicate_fpp_requested.connect(self._on_duplicate_fpp_pattern)
        self.palette.rename_fpp_requested.connect(self._on_rename_fpp_pattern)
        self.palette.delete_fpp_requested.connect(self._on_delete_fpp_pattern)
        self.palette.place_fpp_requested.connect(self.place_fpp_pattern_on_quilt)
        self.palette.export_fpp_pack_single_requested.connect(self._on_export_single_fpp_pattern)
        self.palette.export_fpp_pdf_requested.connect(self._on_export_fpp_pattern_pdf)
        self.palette.palette_apply_quilt_requested.connect(
            lambda pid, mode: self.apply_saved_palette(pid, scope="quilt", mapping_mode=mode)
        )
        self.palette.palette_apply_selection_requested.connect(
            lambda pid, mode: self.apply_saved_palette(pid, scope="selection", mapping_mode=mode)
        )
        self.palette.palette_create_colorway_requested.connect(
            lambda pid, mode: self.create_colorway_from_saved_palette(pid, mapping_mode=mode)
        )
        self.palette.palette_new_requested.connect(lambda: self.open_palette_builder())
        self.palette.palette_save_from_quilt_requested.connect(
            lambda: self.save_current_quilt_as_palette()
        )
        self.palette.palette_edit_requested.connect(self.open_palette_builder)
        self.palette.palette_duplicate_requested.connect(self.duplicate_saved_palette)
        self.palette.palette_delete_requested.connect(self.delete_saved_palette)
        self.palette.motifs_tab.new_motif_requested.connect(lambda: self.open_motif_designer())
        self.palette.motifs_tab.edit_motif_requested.connect(
            lambda mid: self.open_motif_designer(mid)
        )
        self.palette.motifs_tab.stamp_motif_requested.connect(
            lambda mid: self.stamp_motif_to_active_canvas(mid)
        )
        self.palette.motifs_tab.delete_motif_requested.connect(self.delete_applique_motif)
        self.palette.motifs_tab.import_pack_requested.connect(self.import_motifs_pack_dialog)
        self.palette.motifs_tab.export_pack_requested.connect(self.export_motifs_pack_dialog)

        # Connect History palette signals
        self.history_panel.jump_requested.connect(self.jump_to_history)
        self.history_panel.undo_requested.connect(self.undo)
        self.history_panel.redo_requested.connect(self.redo)
        self.history_panel.save_snapshot_requested.connect(
            self._on_save_snapshot_from_panel
        )
        self.history_panel.restore_snapshot_requested.connect(self.restore_history_snapshot)
        self.history_panel.rename_snapshot_requested.connect(self.rename_history_snapshot)
        self.history_panel.delete_snapshot_requested.connect(self.delete_history_snapshot)
        self.history_panel.rename_step_requested.connect(self.rename_history_step)
        self.history_panel.trim_after_requested.connect(self.trim_history_after)
        self.history_panel.clear_history_requested.connect(self.clear_history)

        # Connect context-sensitive Tool Options signals
        self.tool_options.block_selected_by_name.connect(self.palette.select_block_by_name)
        self.tool_options.fpp_selected_by_name.connect(self._on_tool_options_fpp_selected)
        self.tool_options.fabric_selected_by_name.connect(self.palette.select_fabric_by_name)
        self.tool_options.place_slot_pick_requested.connect(
            self._on_pick_place_block_slot_fabric
        )
        self.tool_options.place_cycle_slots_requested.connect(self._on_cycle_place_block_slots)
        self.tool_options.place_variant_selected.connect(self._on_select_place_block_variant)
        self.tool_options.recolor_scope_selected.connect(self.set_recolor_scope)
        self.tool_options.fill_empty_cells_requested.connect(self.fill_empty_cells_on_active_layer)
        self.tool_options.clear_layer_cells_requested.connect(self.clear_all_cells_on_active_layer)
        self.tool_options.save_selection_requested.connect(self._on_save_selection_as_block)
        self.tool_options.copy_selection_requested.connect(self.copy_selected_cells)
        self.tool_options.paste_selection_requested.connect(self.paste_cells)
        self.tool_options.scrappy_randomize_requested.connect(self._on_scrappy_randomize)
        self.tool_options.clear_selection_requested.connect(self.canvas.clear_selection)
        self.tool_options.delete_freeform_requested.connect(self._on_delete_selected_freeform)
        self.tool_options.edit_freeform_nodes_toggled.connect(
            self._on_tool_options_edit_nodes_toggled
        )
        self.tool_options.duplicate_freeform_requested.connect(self._on_duplicate_selected_freeform)
        self.tool_options.flip_freeform_requested.connect(self._on_flip_selected_freeform)
        self.tool_options.reorder_freeform_requested.connect(self._on_reorder_selected_freeform)
        self.tool_options.center_freeform_requested.connect(self._on_center_selected_freeform)
        self.tool_options.freeform_mode_changed.connect(self._on_freeform_mode_changed)
        self.tool_options.freeform_smooth_curve_changed.connect(
            self.canvas.set_polygon_smooth_mode
        )
        self.tool_options.import_svg_applique_requested.connect(self._on_import_svg_applique)
        self.tool_options.add_text_applique_requested.connect(self._on_add_text_applique)
        self.tool_options.modular_snap_changed.connect(self._on_modular_snap_changed)
        self.tool_options.modular_fill_requested.connect(self._on_modular_fill_requested)
        self.tool_options.align_items_requested.connect(self.align_selected_canvas_items)
        self.tool_options.fussy_cut_mode_toggled.connect(self._on_fussy_cut_checkbox_toggled)
        self.tool_options.fit_view_requested.connect(self.canvas.fit_quilt_in_view)
        self.tool_options.clear_measurement_requested.connect(self.canvas.clear_measurement)

        # Connect layers panel signals
        self.layers_panel.active_layer_changed.connect(self.select_active_layer)
        self.layers_panel.layer_visibility_changed.connect(self.set_layer_visible)
        self.layers_panel.layer_lock_changed.connect(self.set_layer_locked)
        self.layers_panel.layer_opacity_changed.connect(self.set_layer_opacity)
        self.layers_panel.layer_renamed.connect(self.rename_layer)
        self.layers_panel.layer_added.connect(self.add_grid_layer)
        self.layers_panel.layer_duplicated.connect(self.duplicate_layer)
        self.layers_panel.border_layer_added.connect(self._on_add_border_layer)
        self.layers_panel.freeform_layer_added.connect(self.add_freeform_layer)
        self.layers_panel.reference_layer_added.connect(self._on_add_reference_layer)
        self.layers_panel.fpp_layer_added.connect(self._on_add_fpp_layer)
        self.layers_panel.layer_deleted.connect(self.delete_layer)
        self.layers_panel.layer_reordered.connect(self.reorder_layers)
        self.layers_panel.layer_grid_color_requested.connect(
            self._on_layer_grid_color_from_context_menu
        )
        self.layers_panel.layer_convert_to_modular_requested.connect(
            self._on_layer_convert_to_modular_from_context_menu
        )
        self.layers_panel.layer_solo_requested.connect(self.solo_layer)
        self.layers_panel.show_all_layers_requested.connect(self.show_all_layers)
        self.layers_panel.unlock_all_layers_requested.connect(self.unlock_all_layers)
        self.layers_panel.group_created.connect(self.group_layers)
        self.layers_panel.group_ungrouped.connect(self.ungroup_layer_group)
        self.layers_panel.group_visibility_changed.connect(self.set_group_visible)
        self.layers_panel.group_lock_changed.connect(self.set_group_locked)
        self.layers_panel.group_renamed.connect(self.rename_layer_group)
        self.layers_panel.group_duplicated.connect(self.duplicate_layer_group)
        self.layers_panel.group_moved_in_stack.connect(self.move_layer_group_in_stack)
        self.layers_panel.group_translate_requested.connect(self.prompt_translate_layer_group)
        self.layers_panel.group_collapsed_changed.connect(self.set_group_collapsed)
        self.layers_panel.layer_added_to_group.connect(self.add_layer_to_group)
        self.layers_panel.layer_removed_from_group.connect(self.remove_layer_from_group)
        self.layers_panel.overlap_select_layer_requested.connect(self.select_active_layer)

        # Connect properties panel signals
        self.properties_panel.quilt_size_changed.connect(self.set_quilt_size)
        self.properties_panel.display_units_changed.connect(self.set_display_units)
        self.properties_panel.layer_renamed.connect(self.rename_layer)
        self.properties_panel.layer_visibility_changed.connect(self.set_layer_visible)
        self.properties_panel.layer_lock_changed.connect(self.set_layer_locked)
        self.properties_panel.layer_opacity_changed.connect(self.set_layer_opacity)
        self.properties_panel.grid_spec_changed.connect(self.update_grid_layer_spec)
        self.properties_panel.sashing_fabric_applied.connect(self.apply_sashing_fabric)
        self.properties_panel.border_spec_changed.connect(self.update_border_layer_spec)
        self.properties_panel.border_fabric_applied.connect(self.apply_border_fabric)
        self.properties_panel.border_pieced_block_changed.connect(self.set_border_pieced_block)
        self.properties_panel.border_center_block_changed.connect(self.set_border_center_block)
        self.properties_panel.border_corner_block_changed.connect(self.set_border_corner_block)
        self.properties_panel.fit_quilt_bounds_requested.connect(self.fit_quilt_bounds_to_layers)
        self.properties_panel.fit_grid_units_requested.connect(self.fit_grid_units_to_inner_body)
        self.properties_panel.fill_strip_palette_requested.connect(
            self.open_fill_strip_palette_dialog
        )
        self.properties_panel.fit_border_units_requested.connect(
            self.fit_pieced_border_whole_units
        )
        self.properties_panel.reset_border_unit_rotations_requested.connect(
            self.reset_pieced_border_unit_rotations
        )
        self.properties_panel.scrappy_border_requested.connect(self.open_scrappy_border_dialog)
        self.properties_panel.reset_border_patch_colors_requested.connect(
            self.reset_pieced_border_patch_colors
        )
        self.properties_panel.wrap_border_requested.connect(self.wrap_border_around_lower_layers)
        self.properties_panel.freeform_item_selected.connect(
            self._on_properties_freeform_selected
        )
        self.properties_panel.freeform_item_renamed.connect(self.rename_freeform_item)
        self.properties_panel.freeform_item_transform_changed.connect(
            self.update_freeform_item_transform
        )
        self.properties_panel.freeform_item_deleted.connect(self.delete_freeform_item)
        self.properties_panel.freeform_item_duplicated.connect(self.duplicate_freeform_item)
        self.properties_panel.freeform_item_flipped.connect(self.flip_freeform_item)
        self.properties_panel.freeform_item_reordered.connect(self.reorder_freeform_item)
        self.properties_panel.freeform_polygon_smoothed.connect(self.smooth_freeform_polygon)
        self.properties_panel.freeform_fabric_applied.connect(self.apply_freeform_fabric)
        self.properties_panel.reference_spec_changed.connect(self.update_reference_layer)
        self.properties_panel.reference_fit_canvas_requested.connect(
            self.fit_reference_layer_to_canvas
        )
        self.properties_panel.canvas_background_changed.connect(
            self.set_canvas_background
        )
        self.properties_panel.canvas_background_fabric_pick_requested.connect(
            self._on_pick_canvas_background_fabric
        )
        self.properties_panel.fpp_show_numbers_changed.connect(self.set_fpp_show_numbers)
        self.properties_panel.fpp_section_updated.connect(self.update_fpp_section)
        self.properties_panel.fpp_piece_order_swapped.connect(self.swap_fpp_sewing_order)
        self.properties_panel.fpp_export_pdf_requested.connect(self._on_export_fpp_section_pdf)
        self.properties_panel.block_edit_requested.connect(self._on_edit_block)
        self.properties_panel.block_place_tool_requested.connect(
            lambda: self.set_tool(CanvasTool.PLACE_BLOCK)
        )
        self.properties_panel.fpp_pattern_edit_requested.connect(self._on_edit_fpp_pattern)
        self.properties_panel.fpp_pattern_export_pdf_requested.connect(
            self._on_export_fpp_pattern_pdf
        )
        self.properties_panel.fpp_pattern_suggested_size_changed.connect(
            self._on_fpp_pattern_suggested_size_changed
        )
        self.properties_panel.placed_block_transform_changed.connect(
            self._on_placed_block_transform_changed
        )
        self.properties_panel.placed_block_reset_requested.connect(
            self._on_placed_block_reset_requested
        )

        # Populate palette, layers, properties & canvas
        self._refresh_palette()
        self.palette.select_block_by_name("Half-Square Triangle")
        self.set_tool(CanvasTool.PLACE_BLOCK)
        self.set_recolor_scope(RecolorScope.PATCH)
        self.canvas.set_document(self._document, fit_view=True)
        self.set_display_units(self._document.display_units, record_history=False)
        self._refresh_layers_panel()
        self.history.reset(
            self._document,
            active_layer_id=self.canvas.active_layer_id,
            label="Initial State",
        )
        self._sync_history_actions()
        self._refresh_recent_files_menu()

        # Periodic crash-recovery autosave timer & debounced live stash meter
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(60_000)
        self._autosave_timer.timeout.connect(self._on_autosave_tick)

        self._stash_meter_timer = QTimer(self)
        self._stash_meter_timer.setSingleShot(True)
        self._stash_meter_timer.setInterval(150)
        self._stash_meter_timer.timeout.connect(self.update_live_stash_meter)

        self.restore_studio_settings()
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()
        self._ui_ready = True
        app = QApplication.instance()
        self._app_filter_installed = app is not None
        if app is not None:
            app.installEventFilter(self)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def document(self) -> QuiltDocument:
        return self._document

    @property
    def current_file(self) -> Path | None:
        return self._current_file

    @property
    def is_modified(self) -> bool:
        return self._is_modified

    @property
    def recolor_scope(self) -> RecolorScope:
        return self._recolor_scope

    @property
    def current_theme(self) -> ThemeName:
        return self._theme

    @property
    def current_workspace(self) -> str:
        return self._workspace_preset

    @property
    def canvas_focus_active(self) -> bool:
        return self._canvas_focus_active

    @property
    def design_wall_active(self) -> bool:
        return self._canvas_focus_active

    def _mark_modified_and_redraw(
        self,
        label: str = "Edit",
        *,
        record_history: bool = True,
    ) -> None:
        self._is_modified = True
        self.canvas.rebuild_scene()
        if record_history:
            self.history.push(
                self._document,
                label,
                active_layer_id=self.canvas.active_layer_id,
            )
            self._sync_history_actions()
        self._update_window_title()
        if record_history:
            if self._stash_meter_timer.isActive():
                self._stash_meter_timer.stop()
            self.update_live_stash_meter()
        else:
            self._stash_meter_timer.start(150)
        self._refresh_place_block_coloring_bar()

    def _update_window_title(self) -> None:
        file_label = self._current_file.name if self._current_file else self._document.name
        dirty_marker = " *" if self._is_modified else ""
        self.setWindowTitle(f"Gracie Blue — {file_label}{dirty_marker}")

    def _mark_modified(self, label: str = "Edit", *, record_history: bool = True) -> None:
        self._is_modified = True
        if record_history:
            self.history.push(
                self._document,
                label,
                active_layer_id=self.canvas.active_layer_id,
            )
            self._sync_history_actions()
        self._update_window_title()
        if record_history:
            if self._stash_meter_timer.isActive():
                self._stash_meter_timer.stop()
            self.update_live_stash_meter()
        else:
            self._stash_meter_timer.start(150)
        self._refresh_place_block_coloring_bar()

    # ------------------------------------------------------------------
    # Undo / Redo, Eyedropper, Display Units, Copy/Paste, Scrappy, Autosave (Milestone 8)
    # ------------------------------------------------------------------

    def _sync_history_actions(self) -> None:
        self.action_undo.setEnabled(self.history.can_undo)
        self.action_redo.setEnabled(self.history.can_redo)
        self.action_clear_history.setEnabled(len(self.history.entries) > 1)
        undo_lbl = self.history.undo_label
        redo_lbl = self.history.redo_label
        self.action_undo.setText(f"&Undo {undo_lbl}" if undo_lbl else "&Undo")
        self.action_redo.setText(f"&Redo {redo_lbl}" if redo_lbl else "&Redo")
        self.history_panel.sync_history(self.history)

    def _apply_history_entry(self, entry: object) -> None:
        from gracie_blue.operations.history import HistoryEntry

        if not isinstance(entry, HistoryEntry):
            return
        self._document = entry.document
        self._is_modified = True
        self.canvas.set_document(
            self._document,
            active_layer_id=entry.active_layer_id,
            fit_view=False,
        )
        self.set_display_units(self._document.display_units, record_history=False)
        self._refresh_layers_panel()
        self._sync_history_actions()
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()

    def undo(self) -> bool:
        entry = self.history.undo()
        if entry is None:
            return False
        self._apply_history_entry(entry)
        self.statusBar().showMessage(f"Undid to: {entry.label}", 2500)
        return True

    def redo(self) -> bool:
        entry = self.history.redo()
        if entry is None:
            return False
        self._apply_history_entry(entry)
        self.statusBar().showMessage(f"Redid: {entry.label}", 2500)
        return True

    def jump_to_history(self, index: int) -> bool:
        """Jump directly to any labeled step in the History Palette."""
        if index == self.history.current_index:
            return False
        entry = self.history.jump_to(index)
        if entry is None:
            return False
        self._apply_history_entry(entry)
        self.statusBar().showMessage(f"Jumped to history: {entry.label}", 2500)
        return True

    def _on_save_snapshot_action(self) -> None:
        self._on_save_snapshot_from_panel(-1)

    def _on_save_snapshot_from_panel(self, entry_index: int) -> None:
        from PySide6.QtWidgets import QInputDialog

        default_name = f"Snapshot {len(self.history.snapshots) + 1}"
        name, accepted = QInputDialog.getText(
            self,
            "Save History Snapshot",
            "Snapshot name:",
            text=default_name,
        )
        if not accepted:
            return
        idx = None if entry_index < 0 else entry_index
        self.save_history_snapshot(name=name.strip() or default_name, entry_index=idx)

    def save_history_snapshot(
        self,
        name: str | None = None,
        *,
        entry_index: int | None = None,
    ) -> str | None:
        """Pin a named history snapshot and return its id."""
        snap = self.history.save_snapshot(name=name, entry_index=entry_index)
        if snap is None:
            return None
        self._sync_history_actions()
        self.statusBar().showMessage(f"Saved snapshot: {snap.name}", 2500)
        return snap.id

    def restore_history_snapshot(self, snapshot_id: str) -> bool:
        """Restore a pinned snapshot as a new undoable history entry."""
        entry = self.history.restore_snapshot(snapshot_id)
        if entry is None:
            return False
        self._apply_history_entry(entry)
        self.statusBar().showMessage(f"Restored: {entry.label}", 2500)
        return True

    def rename_history_snapshot(self, snapshot_id: str, new_name: str) -> bool:
        """Rename a pinned snapshot."""
        if not self.history.rename_snapshot(snapshot_id, new_name):
            return False
        self._sync_history_actions()
        return True

    def delete_history_snapshot(self, snapshot_id: str) -> bool:
        """Delete a pinned snapshot."""
        if not self.history.delete_snapshot(snapshot_id):
            return False
        self._sync_history_actions()
        return True

    def rename_history_step(self, index: int, new_label: str) -> bool:
        """Rename a timeline step label."""
        if not self.history.rename_entry(index, new_label):
            return False
        self._sync_history_actions()
        return True

    def trim_history_after(self, index: int) -> int:
        """Trim timeline steps after index while updating the active canvas if needed."""
        prev_idx = self.history.current_index
        trimmed = self.history.trim_after(index)
        if trimmed <= 0:
            return 0
        if prev_idx > index:
            entry = self.history.jump_to(self.history.current_index)
            if entry is not None:
                self._apply_history_entry(entry)
                return trimmed
        self._sync_history_actions()
        self.statusBar().showMessage(f"Trimmed {trimmed} future history state(s)", 2500)
        return trimmed

    def clear_history(self) -> bool:
        """Clear past/future undo steps while keeping the current quilt state and snapshots."""
        if not self.history.clear_history():
            return False
        self._sync_history_actions()
        self.statusBar().showMessage("Cleared undo history (pinned snapshots kept)", 2500)
        return True

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ShortcutOverride and isinstance(event, QKeyEvent):
            if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                fw = QApplication.focusWidget()
                if (
                    fw is not None
                    and (fw is self or self.isAncestorOf(fw))
                    and isinstance(
                        fw,
                        (QLineEdit, QAbstractSpinBox, QTextEdit, QPlainTextEdit, QComboBox),
                    )
                ):
                    event.accept()
                    return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self._canvas_focus_active:
            self.toggle_canvas_focus()
            event.accept()
            return
        super().keyPressEvent(event)

    def childEvent(self, event: QChildEvent) -> None:
        super().childEvent(event)
        if event.type() == QEvent.Type.ChildAdded and isinstance(event.child(), QTabBar):
            tb = event.child()
            assert isinstance(tb, QTabBar)
            tb.setElideMode(Qt.TextElideMode.ElideNone)
            tb.setExpanding(True)
            tb.setUsesScrollButtons(True)
            if self._workspace_preset == "compact" and tb.count() >= 4:
                tb.setVisible(False)
