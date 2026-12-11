from __future__ import annotations

import copy
import math
from pathlib import Path

from PySide6.QtCore import QPoint, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QToolBar,
    QWidget,
)

from gracie_blue.geometry import (
    AppliqueShapeKind,
    add_stacked_border_layer,
    applique_shape_points,
    create_grid_geometry,
    document_content_bounds_in,
    flip_polygon_points,
    fpp_section_from_block,
    grid_bounds_in,
    is_fabric_only_grid,
    is_modular_grid,
    map_patch_to_cell,
    shift_document_layers,
    smooth_closed_polygon,
    snap_modular_block_position,
    swap_fpp_piece_order,
    sync_document_layout,
    world_fpp_piece_polygons,
)
from gracie_blue.models import (
    BORDER_CORNERS,
    BORDER_EDGES,
    Block,
    BorderEdgeShape,
    BorderFillMode,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    ColorwayVariation,
    CornerStyle,
    DisplayUnits,
    Fabric,
    FloatingBlock,
    FPPLayer,
    FPPPattern,
    FPPPiece,
    FPPSection,
    FreeformLayer,
    FreeformPolygon,
    FussyCutTransform,
    GridLayer,
    GridSpec,
    Patch,
    Point,
    QuiltDocument,
    QuiltingOverlaySpec,
    RectBounds,
    ReferenceLayer,
    StashCutKind,
    StashItem,
    make_sketch_fabric,
)
from gracie_blue.operations import (
    AlignMode,
    BorderCornerstoneTarget,
    BorderEdgeTarget,
    CanvasItemClipboard,
    CellClipboard,
    DocumentHistory,
    FillRunDirection,
    FloatingBlockPatchTarget,
    FPPPieceTarget,
    FreeformPolygonTarget,
    GridPatchTarget,
    GridSashingTarget,
    PrecutQuiltPlan,
    QuiltYardageReport,
    RecolorScope,
    StashColorwayProposal,
    align_canvas_items,
    apply_colorway,
    apply_stash_proposal_as_colorway,
    compare_yardage_with_stash,
    compose_block_from_cells,
    compute_quilt_value_distribution,
    convert_square_grid_to_modular,
    copy_canvas_items,
    copy_grid_cells,
    cycle_next_colorway,
    cycle_slot_fabrics,
    distribute_canvas_items,
    estimate_yardage,
    extract_quilt_block_variants,
    fill_alternating_checkerboard,
    fill_modular_empty_region,
    fill_modular_quilt,
    fill_modular_run,
    format_length,
    paste_canvas_items,
    paste_grid_cells,
    recolor,
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
    save_colorway,
    scrappy_randomize_cells,
    swap_fabric_in_document,
    swap_fabric_in_layer,
    symmetric_cell_transforms,
)
from gracie_blue.storage import (
    AutosaveManager,
    LibraryRepository,
    PdfPageSizeName,
    RecentFilesStore,
    SwatchStore,
    export_applique_templates_pdf,
    export_blocks_pack,
    export_fpp_pack,
    export_pattern_summary_pdf,
    export_quilt_png,
    export_quilt_svg,
    export_shaped_border_templates_pdf,
    export_specialty_templates_pdf,
    export_tiled_pdf,
    extract_blocks_from_project,
    import_applique_from_svg,
    import_block_from_svg,
    import_blocks_pack,
    import_fpp_pack,
    load_project,
    save_portable_project,
    save_project,
)
from gracie_blue.ui.applique_dialogs import (
    AddTextAppliqueDialog,
    ExportAppliquePdfDialog,
    text_to_applique_shapes,
)
from gracie_blue.ui.block_designer import SVG_FILE_FILTER, BlockDesignerDialog
from gracie_blue.ui.canvas import CanvasTool, QuiltCanvasView
from gracie_blue.ui.color_harmony_dialog import HeroPaletteDialog, ValueDistributionBarWidget
from gracie_blue.ui.dialogs import (
    IMAGE_FILE_FILTER,
    AddBorderDialog,
    AddFPPSectionDialog,
    AddGridLayerDialog,
    ExportPdfDialog,
    NewQuiltDialog,
    ProjectSpecDialog,
    YardageDialog,
    create_new_quilt_document,
)
from gracie_blue.ui.fabric_color_picker import (
    FabricColorPickerDialog,
    MatchClosestFabricsDialog,
    QuiltSketchMatchDialog,
)
from gracie_blue.ui.fill_dialogs import ModularFillDialog, ScrappyRandomizeDialog
from gracie_blue.ui.fpp_designer import FPPDesignerDialog
from gracie_blue.ui.fussy_cut_dialog import FussyCutApplyScope, FussyCutDialog
from gracie_blue.ui.help_dialog import AboutGracieBlueDialog, UserGuideDialog
from gracie_blue.ui.history_panel import HistoryPanelWidget
from gracie_blue.ui.icons import render_tool_icon, render_ui_icon
from gracie_blue.ui.layers_panel import LayersPanelWidget
from gracie_blue.ui.palette import AssetPaletteWidget
from gracie_blue.ui.photo_quilt_dialog import PhotoToQuiltDialog
from gracie_blue.ui.properties_panel import PropertiesPanelWidget
from gracie_blue.ui.rulers import CanvasRulerContainer
from gracie_blue.ui.settings_dialog import SettingsDialog, StudioPreferences
from gracie_blue.ui.start_screen import (
    ShortcutsDialog,
    StartScreenDialog,
)
from gracie_blue.ui.stash_dialog import StashManagerDialog
from gracie_blue.ui.stash_planner_dialog import SmartStashPlannerDialog
from gracie_blue.ui.swatch_importer import BatchImportFabricsDialog, SwatchImportDialog
from gracie_blue.ui.textures import load_swatch_pixmap
from gracie_blue.ui.theme import ThemeName, build_studio_stylesheet, get_studio_palette
from gracie_blue.ui.tool_options import FreeformDrawMode, RotateClickAction, ToolOptionsBar
from gracie_blue.ui.workflow_dialogs import (
    AlternatingLayoutDialog,
    ColorwaysDialog,
    QuiltingOverlayDialog,
)

GRACIE_FILE_FILTER = "Gracie Blue Quilts (*.gracie);;All Files (*)"
BLOCK_PACK_FILE_FILTER = "Gracie Block Packs (*.gracieblock *.json);;All Files (*)"
FPP_PACK_FILE_FILTER = "Gracie FPP Packs (*.graciefpp *.json);;All Files (*)"

TOOL_HINTS: dict[CanvasTool, str] = {
    CanvasTool.PLACE_BLOCK: (
        "Place Block: Click cell to place; click again or right-click to rotate 90°"
    ),
    CanvasTool.ROTATE: (
        "Rotate / Flip: Left-click to rotate 90° (Shift: CCW); right-click to flip"
    ),
    CanvasTool.RECOLOR: (
        "Recolor: Left-click to paint with selected fabric; right-click to sample (Eyedropper)"
    ),
    CanvasTool.CLEAR_CELL: "Clear Cell: Click a cell to remove its block",
    CanvasTool.SELECT_CELLS: (
        "Select / Move: Drag marquee or shapes (corners scale, top rotates), or right-click menu"
    ),
    CanvasTool.DRAW_FREEFORM: (
        "Freeform / Appliqué: Stamp shapes, drop floating blocks, or click vertices to trace"
    ),
    CanvasTool.EYEDROPPER: (
        "Eyedropper: Left-click to sample fabric; right-click to paint (Recolor)"
    ),
    CanvasTool.PAN: "Hand / Pan: Drag anywhere on the canvas to pan; scroll wheel to zoom",
    CanvasTool.MEASURE: (
        "Tape Measure: Click and drag between two points to measure (Shift: 45° snap; Esc: clear)"
    ),
}

SCOPE_HINTS: dict[RecolorScope, str] = {
    RecolorScope.PATCH: "Recolor (Patch): Paints only the clicked patch",
    RecolorScope.BLOCK: "Recolor (Block): Paints all patches sharing that color slot in the block",
    RecolorScope.LAYER: "Recolor (Layer): Swaps clicked fabric across the active layer",
    RecolorScope.ALL_LAYERS: (
        "Recolor (All Layers): Swaps clicked fabric across all unlocked layers"
    ),
}

RECOLOR_SCOPE_LABELS: dict[RecolorScope, str] = {
    RecolorScope.PATCH: "Patch",
    RecolorScope.BLOCK: "Block",
    RecolorScope.LAYER: "Layer",
    RecolorScope.ALL_LAYERS: "All Layers",
}

TOOL_TOOLTIPS: dict[CanvasTool, str] = {
    CanvasTool.PLACE_BLOCK: (
        "Place Block (B) — click cells to stamp the active block; right-click to rotate 90°"
    ),
    CanvasTool.ROTATE: (
        "Rotate / Flip (R) — click blocks to rotate 90° (Shift reverses; right-click flips)"
    ),
    CanvasTool.RECOLOR: (
        "Recolor (G) — left-click to paint patches/fabrics; right-click to sample fabric "
        "(Eyedropper); Shift+Right-click for Fussy Cut"
    ),
    CanvasTool.EYEDROPPER: (
        "Eyedropper (I) — left-click to sample fabric & block; right-click to paint (Recolor)"
    ),
    CanvasTool.CLEAR_CELL: "Clear Cell (E) — click cells to remove placed blocks or fabric fills",
    CanvasTool.SELECT_CELLS: (
        "Select / Move (V) — drag marquee over grid cells or move/scale/rotate freeform shapes"
    ),
    CanvasTool.DRAW_FREEFORM: (
        "Freeform / Appliqué (P) — stamp shapes, place floating blocks, or trace custom polygons"
    ),
    CanvasTool.PAN: (
        "Hand / Pan (H) — click and drag to pan around large quilts (Space works from any tool)"
    ),
    CanvasTool.MEASURE: (
        "Tape Measure (M) — click and drag between any two points to read exact distance & angle"
    ),
}


class MainWindow(QMainWindow):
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
        self._syncing_zoom_slider: bool = False
        self.preferences: StudioPreferences = StudioPreferences()
        self.history = DocumentHistory(max_steps=100)

        self.resize(1240, 780)

        # Central interactive canvas wrapped in synchronized rulers
        self.canvas = QuiltCanvasView(self)
        self.canvas_container = CanvasRulerContainer(self.canvas, self)
        self.canvas_container.unit_cycle_requested.connect(self.cycle_display_units)
        self.setCentralWidget(self.canvas_container)

        # Left sidebar palette dock (Blocks + Fabrics)
        self.palette = AssetPaletteWidget(self)
        self.palette_dock = QDockWidget("Palette", self)
        self.palette_dock.setObjectName("AssetPaletteDock")
        self.palette_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        self.palette_dock.setMinimumWidth(220)
        self.palette_dock.setWidget(self.palette)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.palette_dock)

        # Right sidebar Layers dock (upper) + Properties dock (lower)
        self.layers_panel = LayersPanelWidget(self)
        self.layers_dock = QDockWidget("Layers", self)
        self.layers_dock.setObjectName("LayersDock")
        self.layers_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.layers_dock.setMinimumWidth(260)
        self.layers_dock.setWidget(self.layers_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.layers_dock)

        self.properties_panel = PropertiesPanelWidget(self)
        self.properties_dock = QDockWidget("Properties", self)
        self.properties_dock.setObjectName("PropertiesDock")
        self.properties_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.properties_dock.setMinimumWidth(260)
        self.properties_dock.setWidget(self.properties_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.properties_dock)
        self.splitDockWidget(self.layers_dock, self.properties_dock, Qt.Orientation.Vertical)

        # Dockable History Palette (tabbed behind Layers by default, toggleable in View -> Panels)
        self.history_panel = HistoryPanelWidget(self)
        self.history_dock = QDockWidget("History", self)
        self.history_dock.setObjectName("HistoryDock")
        self.history_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.history_dock.setMinimumWidth(240)
        self.history_dock.setWidget(self.history_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.history_dock)
        self.tabifyDockWidget(self.layers_dock, self.history_dock)
        self.layers_dock.raise_()

        # Actions, toolbars (floatable Tools + context Tool Options), menus, status bar
        self._create_actions()
        self._create_toolbar()
        self._create_menus()
        self._create_status_bar()

        # Connect canvas signals
        self.canvas.cell_clicked.connect(self._on_cell_clicked)
        self.canvas.cell_painted.connect(self._on_cell_drag_painted)
        self.canvas.paint_stroke_finished.connect(self._on_paint_stroke_finished)
        self.canvas.patch_clicked.connect(self._on_patch_clicked)
        self.canvas.border_clicked.connect(self._on_border_clicked)
        self.canvas.freeform_item_clicked.connect(self._on_freeform_item_clicked)
        self.canvas.fpp_piece_clicked.connect(self._on_fpp_piece_clicked)
        self.canvas.sashing_clicked.connect(self._on_sashing_clicked)
        self.canvas.freeform_item_selected.connect(self._on_canvas_freeform_selected)
        self.canvas.freeform_item_transformed.connect(self._on_canvas_freeform_transformed)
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
        self.canvas.freeform_multi_delete_requested.connect(self.delete_freeform_items)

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
        self.palette.design_block_requested.connect(self._on_design_new_block)
        self.palette.edit_block_requested.connect(self._on_edit_block)
        self.palette.delete_block_requested.connect(self._on_delete_block)
        self.palette.use_block_requested.connect(self._on_use_block_from_context_menu)
        self.palette.fill_with_block_requested.connect(self._on_fill_with_block_from_context_menu)
        self.palette.export_block_requested.connect(self._on_export_single_block)
        self.palette.design_fpp_requested.connect(self.open_fpp_designer)
        self.palette.edit_fpp_requested.connect(self._on_edit_fpp_pattern)
        self.palette.delete_fpp_requested.connect(self._on_delete_fpp_pattern)
        self.palette.place_fpp_requested.connect(self.place_fpp_pattern_on_quilt)
        self.palette.export_fpp_pdf_requested.connect(self._on_export_fpp_pattern_pdf)

        # Connect History palette signals
        self.history_panel.jump_requested.connect(self.jump_to_history)
        self.history_panel.undo_requested.connect(self.undo)
        self.history_panel.redo_requested.connect(self.redo)

        # Connect context-sensitive Tool Options signals
        self.tool_options.block_selected_by_name.connect(self.palette.select_block_by_name)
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
        self.properties_panel.fit_quilt_bounds_requested.connect(self.fit_quilt_bounds_to_layers)
        self.properties_panel.fit_grid_units_requested.connect(self.fit_grid_units_to_inner_body)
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
        self.properties_panel.fpp_show_numbers_changed.connect(self.set_fpp_show_numbers)
        self.properties_panel.fpp_section_updated.connect(self.update_fpp_section)
        self.properties_panel.fpp_piece_order_swapped.connect(self.swap_fpp_sewing_order)
        self.properties_panel.fpp_export_pdf_requested.connect(self._on_export_fpp_section_pdf)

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

        # Periodic crash-recovery autosave timer
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(60_000)
        self._autosave_timer.timeout.connect(self._on_autosave_tick)

        self.restore_studio_settings()
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()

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

    # ------------------------------------------------------------------
    # Actions, menus, toolbar, status bar
    # ------------------------------------------------------------------

    @staticmethod
    def _set_action_help(action: QAction, tip: str) -> None:
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _create_actions(self) -> None:
        # File actions
        self.action_start_screen = QAction("&Welcome / Start Screen...", self)
        self._set_action_help(
            self.action_start_screen,
            "Open the Welcome screen to pick quilt presets or recent projects",
        )
        self.action_start_screen.triggered.connect(self.show_start_screen)

        self.action_new = QAction("&New...", self)
        self.action_new.setShortcut(QKeySequence.StandardKey.New)
        self._set_action_help(
            self.action_new, "New Quilt (Ctrl+N) — create a new quilt document with custom size"
        )
        self.action_new.triggered.connect(self._on_file_new)

        self.action_open = QAction("&Open...", self)
        self.action_open.setShortcut(QKeySequence.StandardKey.Open)
        self._set_action_help(
            self.action_open, "Open Quilt (Ctrl+O) — open an existing .gracie quilt file"
        )
        self.action_open.triggered.connect(self._on_file_open)

        self.action_open_example = QAction("Open E&xample Quilt...", self)
        self._set_action_help(
            self.action_open_example,
            "Open Example Quilt — browse the bundled showcase .gracie quilts",
        )
        self.action_open_example.triggered.connect(self._on_file_open_example)

        self.action_save = QAction("&Save", self)
        self.action_save.setShortcut(QKeySequence.StandardKey.Save)
        self._set_action_help(
            self.action_save, "Save Quilt (Ctrl+S) — save changes to the current .gracie file"
        )
        self.action_save.triggered.connect(self._on_file_save)

        self.action_save_as = QAction("Save &As...", self)
        self.action_save_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self._set_action_help(
            self.action_save_as,
            "Save As (Ctrl+Shift+S) — save a copy of this quilt to a new file",
        )
        self.action_save_as.triggered.connect(self._on_file_save_as)

        self.action_project_spec = QAction("Project &Spec Card…", self)
        self._set_action_help(
            self.action_project_spec,
            "Edit quilt recipient, batting, thread, dates, and care/assembly notes "
            "(saved in .gracie & printed on Pattern Summary PDF)",
        )
        self.action_project_spec.triggered.connect(self._on_edit_project_spec)

        self.action_export_png = QAction("Export &PNG Image...", self)
        self._set_action_help(
            self.action_export_png,
            "Export a high-resolution PNG mockup image of the finished quilt",
        )
        self.action_export_png.triggered.connect(self._on_export_png)

        self.action_export_svg = QAction("Export &SVG Vector...", self)
        self._set_action_help(
            self.action_export_svg,
            "Export a resolution-independent SVG vector illustration of the quilt",
        )
        self.action_export_svg.triggered.connect(self._on_export_svg)

        self.action_export_pdf = QAction("Export 1:1 &Tiled Printable PDF...", self)
        self.action_export_pdf.setShortcut(QKeySequence("Ctrl+P"))
        self._set_action_help(
            self.action_export_pdf,
            "Tiled Printable PDF (Ctrl+P) — export true-scale 1:1 pages with registration marks",
        )
        self.action_export_pdf.triggered.connect(lambda: self._on_export_pdf(default_fpp=False))

        self.action_export_fpp_pdf = QAction("Export &Mirrored FPP Templates PDF...", self)
        self._set_action_help(
            self.action_export_fpp_pdf,
            "Export mirrored 1:1 Foundation Paper Piecing templates with 1/4 in seam allowances",
        )
        self.action_export_fpp_pdf.triggered.connect(lambda: self._on_export_pdf(default_fpp=True))

        self.action_export_applique_pdf = QAction("Export 1:1 &Appliqué Templates (PDF)...", self)
        self._set_action_help(
            self.action_export_applique_pdf,
            "Export 1:1 Appliqué templates (Fusible Mirrored or Needle-Turn) + Placement Key",
        )
        self.action_export_applique_pdf.triggered.connect(self._on_export_applique_pdf)

        self.action_export_specialty_pdf = QAction(
            "Export 1:1 &Curved && Shaped Grid Templates (PDF)...", self
        )
        self._set_action_help(
            self.action_export_specialty_pdf,
            "Export 1:1 cutting templates with seam allowances and registration notches for "
            "Clamshell, Apple Core, Tumbler, Hexagon, Triangle, Diamond, and Wedding Ring grids",
        )
        self.action_export_specialty_pdf.triggered.connect(self._on_export_specialty_templates_pdf)

        self.action_export_shaped_border_pdf = QAction(
            "Export 1:1 Shaped &Border Marking Templates (PDF)...", self
        )
        self._set_action_help(
            self.action_export_shaped_border_pdf,
            "Export 1:1 corner-turn and edge-repeat marking templates for Scalloped, Rounded, "
            "Wavy, or Sawtooth outer borders",
        )
        self.action_export_shaped_border_pdf.triggered.connect(
            self._on_export_shaped_border_templates_pdf
        )

        self.action_export_pattern_pdf = QAction(
            "Export Pattern &Summary && Cutting Guide PDF...", self
        )
        self._set_action_help(
            self.action_export_pattern_pdf,
            "Export a multi-page PDF with quilt overview, yardage table, and WOF cutting diagrams",
        )
        self.action_export_pattern_pdf.triggered.connect(self._on_export_pattern_summary_pdf)

        self.action_export_portable = QAction(
            "Export Portable &Bundle (.gracie ZIP)...", self
        )
        self._set_action_help(
            self.action_export_portable,
            "Package the quilt and all referenced fabric swatch images into one shareable bundle",
        )
        self.action_export_portable.triggered.connect(self._on_export_portable_bundle)

        self.action_yardage = QAction("&Yardage && Cutting Estimator...", self)
        self.action_yardage.setIcon(render_tool_icon("yardage"))
        self.action_yardage.setShortcut(QKeySequence("Ctrl+Y"))
        self._set_action_help(
            self.action_yardage,
            "Yardage & Cutting Estimator (Ctrl+Y) — compute fabric totals, WOF cuts, and shopping",
        )
        self.action_yardage.triggered.connect(self._on_show_yardage)

        self.action_quit = QAction("&Quit", self)
        self.action_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self._set_action_help(self.action_quit, "Quit Gracie Blue (Ctrl+Q)")
        self.action_quit.triggered.connect(self.close)

        # Edit actions (Undo / Redo / Copy / Paste / Scrappy)
        self.action_undo = QAction("&Undo", self)
        self.action_undo.setIcon(render_ui_icon("undo", size=22))
        self.action_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.action_undo.setEnabled(False)
        self._set_action_help(self.action_undo, "Undo (Ctrl+Z) — revert the last canvas change")
        self.action_undo.triggered.connect(self.undo)

        self.action_redo = QAction("&Redo", self)
        self.action_redo.setIcon(render_ui_icon("redo", size=22))
        self.action_redo.setShortcut(QKeySequence("Ctrl+Shift+Z"))
        self.action_redo.setEnabled(False)
        self._set_action_help(
            self.action_redo, "Redo (Ctrl+Shift+Z) — re-apply the last undone change"
        )
        self.action_redo.triggered.connect(self.redo)

        self.action_copy_cells = QAction("&Copy Selection", self)
        self.action_copy_cells.setShortcut(QKeySequence.StandardKey.Copy)
        self._set_action_help(
            self.action_copy_cells,
            "Copy (Ctrl+C) — copy selected grid cells, Modular blocks, or Freeform shapes",
        )
        self.action_copy_cells.triggered.connect(self.copy_selected_cells)

        self.action_paste_cells = QAction("&Paste", self)
        self.action_paste_cells.setShortcut(QKeySequence.StandardKey.Paste)
        self.action_paste_cells.setEnabled(False)
        self._set_action_help(
            self.action_paste_cells,
            "Paste (Ctrl+V) — paste copied blocks or shapes onto the active layer",
        )
        self.action_paste_cells.triggered.connect(self.paste_cells)

        self.action_duplicate_freeform = QAction("&Duplicate Selected Block / Shape", self)
        self.action_duplicate_freeform.setShortcut(QKeySequence("Ctrl+D"))
        self._set_action_help(
            self.action_duplicate_freeform,
            "Duplicate (Ctrl+D) — duplicate selected Modular block(s) or Appliqué shape(s)",
        )
        self.action_duplicate_freeform.triggered.connect(self._on_duplicate_selected_freeform)
        self.addAction(self.action_duplicate_freeform)

        self.action_modular_fill_quilt = QAction("Fill Quilt with Block (&Modular)...", self)
        self._set_action_help(
            self.action_modular_fill_quilt,
            "Fill the active Modular quilt layer with the selected block (quilt, brick, or run)",
        )
        self.action_modular_fill_quilt.triggered.connect(
            lambda: self._on_modular_fill_requested("options")
        )

        self.action_modular_fill_row = QAction("Fill &Horizontally (Row Run)", self)
        self._set_action_help(
            self.action_modular_fill_row,
            "Repeat the active or selected block horizontally across the row on a Modular layer",
        )
        self.action_modular_fill_row.triggered.connect(
            lambda: self._on_modular_fill_requested("row")
        )

        self.action_modular_fill_col = QAction("Fill &Vertically (Column Run)", self)
        self._set_action_help(
            self.action_modular_fill_col,
            "Repeat the active or selected block vertically down the column on a Modular layer",
        )
        self.action_modular_fill_col.triggered.connect(
            lambda: self._on_modular_fill_requested("column")
        )

        self.action_convert_to_modular = QAction(
            "&Convert Square Grid to Modular Layout", self
        )
        self._set_action_help(
            self.action_convert_to_modular,
            "Convert the active fixed grid layer to a Modular multi-size layout keeping all blocks",
        )
        self.action_convert_to_modular.triggered.connect(self.convert_active_grid_to_modular)

        self.action_scrappy_randomize = QAction("&Scrappy Randomize Fabrics...", self)
        self._set_action_help(
            self.action_scrappy_randomize,
            "Randomly assign fabrics from your palette, stash, or favorites across quilt cells",
        )
        self.action_scrappy_randomize.triggered.connect(self._on_scrappy_randomize)

        self.action_alternating_layout = QAction("&Alternating A/B Checkerboard Layout...", self)
        self._set_action_help(
            self.action_alternating_layout,
            "Fill the active square grid with alternating Block A and Block B checkerboard rows",
        )
        self.action_alternating_layout.triggered.connect(self._on_alternating_layout)

        self.action_colorways = QAction("Saved &Colorways...", self)
        self._set_action_help(
            self.action_colorways,
            "Save, rename, duplicate, and compare alternate fabric colorways for this quilt",
        )
        self.action_colorways.triggered.connect(self._on_manage_colorways)

        self.action_fussy_cut_mode = QAction("&Fussy Cut Fabric Mode", self)
        self.action_fussy_cut_mode.setIcon(render_tool_icon("fussy_cut"))
        self.action_fussy_cut_mode.setCheckable(True)
        self.action_fussy_cut_mode.setShortcut(QKeySequence("Shift+F"))
        self._set_action_help(
            self.action_fussy_cut_mode,
            "Fussy Cut Mode (Shift+F) — click any patch, appliqué shape, or FPP piece to "
            "position, rotate, mirror, and scale its fabric print",
        )
        self.action_fussy_cut_mode.triggered.connect(self._on_activate_fussy_cut_mode)

        self.action_toggle_colorway = QAction("A/B &Toggle Next Colorway", self)
        self.action_toggle_colorway.setShortcut(QKeySequence("Ctrl+Shift+C"))
        self._set_action_help(
            self.action_toggle_colorway,
            "Next Colorway (Ctrl+Shift+C) — cycle through saved fabric colorways for A/B preview",
        )
        self.action_toggle_colorway.triggered.connect(self.toggle_next_colorway)
        self.addAction(self.action_toggle_colorway)

        self.action_quilting_overlay = QAction("&Quilting / Stitching Preview...", self)
        self._set_action_help(
            self.action_quilting_overlay,
            "Preview matchstick, crosshatch, echo, or stipple quilting lines over your quilt top",
        )
        self.action_quilting_overlay.triggered.connect(self._on_quilting_overlay)

        # View actions
        self.action_zoom_in = QAction("Zoom &In", self)
        self.action_zoom_in.setIcon(render_ui_icon("zoom_in", size=22))
        self.action_zoom_in.setShortcut(QKeySequence.StandardKey.ZoomIn)
        self._set_action_help(
            self.action_zoom_in, "Zoom In (Ctrl++) — magnify the quilt canvas for detail work"
        )
        self.action_zoom_in.triggered.connect(self.canvas.zoom_in)

        self.action_zoom_out = QAction("Zoom &Out", self)
        self.action_zoom_out.setIcon(render_ui_icon("zoom_out", size=22))
        self.action_zoom_out.setShortcut(QKeySequence.StandardKey.ZoomOut)
        self._set_action_help(
            self.action_zoom_out, "Zoom Out (Ctrl+-) — step back to see more of the overall quilt"
        )
        self.action_zoom_out.triggered.connect(self.canvas.zoom_out)

        self.action_fit_view = QAction("&Fit to View", self)
        self.action_fit_view.setIcon(render_ui_icon("zoom_fit", size=22))
        self.action_fit_view.setShortcut(QKeySequence("Ctrl+0"))
        self._set_action_help(
            self.action_fit_view, "Fit Quilt to View (Ctrl+0) — center and scale the entire quilt"
        )
        self.action_fit_view.triggered.connect(self.canvas.fit_quilt_in_view)

        self.action_toggle_grid = QAction("Show &Grid Lines", self)
        self.action_toggle_grid.setCheckable(True)
        self.action_toggle_grid.setChecked(True)
        self._set_action_help(
            self.action_toggle_grid, "Show or hide empty cell guide lines on grid layers"
        )
        self.action_toggle_grid.toggled.connect(self.canvas.set_show_grid_lines)

        self.action_toggle_seams = QAction("Show &Seam Lines", self)
        self.action_toggle_seams.setIcon(render_tool_icon("seams"))
        self.action_toggle_seams.setCheckable(True)
        self.action_toggle_seams.setChecked(True)
        self._set_action_help(
            self.action_toggle_seams,
            "Toggle dark seam lines off for a soft finished-quilt preview",
        )
        self.action_toggle_seams.toggled.connect(self.canvas.set_show_seam_lines)

        self.action_toggle_rulers = QAction("Show &Rulers", self)
        self.action_toggle_rulers.setCheckable(True)
        self.action_toggle_rulers.setChecked(True)
        self._set_action_help(
            self.action_toggle_rulers, "Show or hide the synchronized top and left canvas rulers"
        )
        self.action_toggle_rulers.toggled.connect(self.canvas_container.set_rulers_visible)

        self.action_toggle_grayscale = QAction("&Grayscale / Value Check", self)
        self.action_toggle_grayscale.setIcon(render_tool_icon("grayscale"))
        self.action_toggle_grayscale.setCheckable(True)
        self.action_toggle_grayscale.setChecked(False)
        self.action_toggle_grayscale.setShortcut(QKeySequence("Ctrl+Shift+G"))
        self._set_action_help(
            self.action_toggle_grayscale,
            "Grayscale Value Check (Ctrl+Shift+G) — inspect light/medium/dark fabric contrast",
        )
        self.action_toggle_grayscale.toggled.connect(self.canvas.set_grayscale_mode)

        self.units_action_group = QActionGroup(self)
        self.units_action_group.setExclusive(True)
        self.unit_actions: dict[DisplayUnits, QAction] = {}
        for u_label, u_code in (
            ("Inches (in)", "in"),
            ("Millimeters (mm)", "mm"),
            ("Centimeters (cm)", "cm"),
        ):
            u_act = QAction(u_label, self)
            u_act.setCheckable(True)
            u_act.setData(u_code)
            self._set_action_help(
                u_act, f"Display rulers and inspector measurements in {u_label}"
            )
            u_act.triggered.connect(lambda _c=False, code=u_code: self.set_display_units(code))
            self.units_action_group.addAction(u_act)
            self.unit_actions[u_code] = u_act  # type: ignore[index]
        self.unit_actions["in"].setChecked(True)

        # Layer & Library actions
        self.action_add_layer = QAction("New &Grid Layer", self)
        self.action_add_layer.setShortcut(QKeySequence("Ctrl+Shift+N"))
        self._set_action_help(
            self.action_add_layer,
            "New Grid Layer (Ctrl+Shift+N) — add a new square quilt block grid layer",
        )
        self.action_add_layer.triggered.connect(lambda: self.add_grid_layer())

        self.action_add_custom_grid = QAction("Add &Custom Grid Layer...", self)
        self._set_action_help(
            self.action_add_custom_grid,
            "Add a custom Square, On-Point, Hexagon, Diamond, Triangle, or Wedding Ring grid",
        )
        self.action_add_custom_grid.triggered.connect(self._on_add_custom_grid_layer)

        self.action_add_border = QAction("Add &Border Layer...", self)
        self.action_add_border.setIcon(render_tool_icon("add_border"))
        self.action_add_border.setShortcut(QKeySequence("Ctrl+Shift+B"))
        self._set_action_help(
            self.action_add_border,
            "Add Border Layer (Ctrl+Shift+B) — frame your quilt with solid or pieced borders",
        )
        self.action_add_border.triggered.connect(self._on_add_border_layer)

        self.action_add_freeform = QAction("Add &Freeform Layer", self)
        self.action_add_freeform.setShortcut(QKeySequence("Ctrl+Shift+F"))
        self._set_action_help(
            self.action_add_freeform,
            "Add Freeform Layer (Ctrl+Shift+F) — layer for appliqué shapes and floating blocks",
        )
        self.action_add_freeform.triggered.connect(lambda: self.add_freeform_layer())

        self.action_add_reference = QAction("Add &Reference Tracing Image...", self)
        self.action_add_reference.setShortcut(QKeySequence("Ctrl+Shift+R"))
        self._set_action_help(
            self.action_add_reference,
            "Add Reference Image (Ctrl+Shift+R) — import a translucent image underlay to trace",
        )
        self.action_add_reference.triggered.connect(self._on_add_reference_layer)

        self.action_add_fpp = QAction("Add F&PP Section Layer...", self)
        self.action_add_fpp.setShortcut(QKeySequence("Ctrl+Shift+P"))
        self._set_action_help(
            self.action_add_fpp,
            "Add FPP Layer (Ctrl+Shift+P) — create a numbered Foundation Paper Piecing section",
        )
        self.action_add_fpp.triggered.connect(self._on_add_fpp_layer)

        self.action_import_svg_applique = QAction("Import &SVG as Appliqué...", self)
        self._set_action_help(
            self.action_import_svg_applique,
            "Import an SVG motif or silhouette onto the active Appliqué layer",
        )
        self.action_import_svg_applique.triggered.connect(self._on_import_svg_applique)

        self.action_add_text_applique = QAction("Add &Text / Monogram Appliqué...", self)
        self._set_action_help(
            self.action_add_text_applique,
            "Create fabric-filled text or monogram appliqué shapes in any installed font",
        )
        self.action_add_text_applique.triggered.connect(self._on_add_text_applique)

        self.action_add_fabric = QAction("Import / Add &Fabric Swatch...", self)
        self._set_action_help(
            self.action_add_fabric,
            "Add a new solid fabric or import and calibrate a fabric swatch image",
        )
        self.action_add_fabric.triggered.connect(self._on_add_fabric)

        self.action_batch_import_fabrics = QAction(
            "&Batch Import Fabrics (Folder / Solids CSV)...", self
        )
        self._set_action_help(
            self.action_batch_import_fabrics,
            "Bulk-import a folder of swatch photos or a CSV/JSON solids color card",
        )
        self.action_batch_import_fabrics.triggered.connect(self._on_batch_import_fabrics)

        self.action_design_block = QAction("&Design New Block...", self)
        self.action_design_block.setIcon(render_tool_icon("design_block"))
        self.action_design_block.setShortcut(QKeySequence("Ctrl+B"))
        self._set_action_help(
            self.action_design_block,
            "Design New Block (Ctrl+B) — open the Block Designer with straight & curved seams",
        )
        self.action_design_block.triggered.connect(self._on_design_new_block)

        self.action_fpp_designer = QAction("&FPP Designer Workshop…", self)
        self.action_fpp_designer.setShortcut(QKeySequence("Ctrl+Shift+F"))
        self._set_action_help(
            self.action_fpp_designer,
            "Open the FPP Designer Workshop to draft multi-section paper-pieced patterns",
        )
        self.action_fpp_designer.triggered.connect(self.open_fpp_designer)

        self.action_import_fpp_pack = QAction("Import FPP Pack (.graciefpp)…", self)
        self._set_action_help(
            self.action_import_fpp_pack,
            "Import shared Foundation Paper Piecing patterns into your FPP Library",
        )
        self.action_import_fpp_pack.triggered.connect(self._on_import_fpp_pack)

        self.action_export_fpp_pack = QAction("Export Custom FPP Patterns (.graciefpp)…", self)
        self._set_action_help(
            self.action_export_fpp_pack,
            "Export your custom FPP Library patterns into a shareable .graciefpp pack",
        )
        self.action_export_fpp_pack.triggered.connect(self._on_export_fpp_pack)

        self.action_edit_block = QAction("&Edit / Duplicate Selected Block...", self)
        self._set_action_help(
            self.action_edit_block,
            "Open the currently selected block in the Block Designer to modify or duplicate it",
        )
        self.action_edit_block.triggered.connect(self._on_edit_selected_block)

        self.action_save_selection_block = QAction("Save &Selection as Block...", self)
        self.action_save_selection_block.setEnabled(False)
        self._set_action_help(
            self.action_save_selection_block,
            "Combine the currently selected grid cells into a single reusable custom block",
        )
        self.action_save_selection_block.triggered.connect(self._on_save_selection_as_block)

        self.action_import_svg_block = QAction("Import Block from &SVG...", self)
        self._set_action_help(
            self.action_import_svg_block,
            "Import closed vector paths from an SVG file as a custom quilt block",
        )
        self.action_import_svg_block.triggered.connect(self._on_import_svg_block)

        self.action_import_block_pack = QAction("Import Block &Pack (.gracieblock)...", self)
        self._set_action_help(
            self.action_import_block_pack,
            "Import shared custom blocks from a .gracieblock pack into your library",
        )
        self.action_import_block_pack.triggered.connect(self._on_import_block_pack)

        self.action_import_quilt_blocks = QAction("Import Blocks from &Quilt (.gracie)...", self)
        self._set_action_help(
            self.action_import_quilt_blocks,
            "Extract custom blocks from another .gracie quilt file into your library",
        )
        self.action_import_quilt_blocks.triggered.connect(self._on_import_quilt_blocks)

        self.action_export_block_pack = QAction("E&xport Custom Blocks (.gracieblock)...", self)
        self._set_action_help(
            self.action_export_block_pack,
            "Export your custom library blocks to a shareable .gracieblock pack",
        )
        self.action_export_block_pack.triggered.connect(self._on_export_block_pack)

        self.action_manage_stash = QAction("Personal Fabric &Stash...", self)
        self._set_action_help(
            self.action_manage_stash,
            "Manage owned yardage, fat quarters, charm packs, jelly rolls, and remnants",
        )
        self.action_manage_stash.triggered.connect(lambda: self._on_manage_stash(None))

        self.action_check_fabric_inbox = QAction("Check Fabric &Inbox Folder...", self)
        self._set_action_help(
            self.action_check_fabric_inbox,
            "Open Batch Import pre-loaded with your watched phone/scanner fabric inbox folder",
        )
        self.action_check_fabric_inbox.triggered.connect(self._on_check_fabric_inbox)

        self.action_stash_planner = QAction("Smart Stash &Matcher && Planner...", self)
        self.action_stash_planner.setShortcut(QKeySequence("Ctrl+Shift+M"))
        self._set_action_help(
            self.action_stash_planner,
            "Smart Stash Matcher (Ctrl+Shift+M) — find eligible stash fabrics, backing & precuts",
        )
        self.action_stash_planner.triggered.connect(lambda: self._on_open_stash_planner(0))

        self.action_auto_color_stash = QAction("&Auto-Color From My Stash...", self)
        self._set_action_help(
            self.action_auto_color_stash,
            "Generate feasible quilt colorways matched strictly to fabrics in your personal stash",
        )
        self.action_auto_color_stash.triggered.connect(lambda: self._on_open_stash_planner(1))

        self.action_precut_calculator = QAction('Precut "&What Can I Make?" Calculator...', self)
        self._set_action_help(
            self.action_precut_calculator,
            "Suggest buildable quilt layouts from Charm Packs, Layer Cakes, Jelly Rolls, and FQs",
        )
        self.action_precut_calculator.triggered.connect(lambda: self._on_open_stash_planner(3))

        self.action_hero_palette = QAction("Extract Palette From &Hero Print...", self)
        self._set_action_help(
            self.action_hero_palette,
            "Extract dominant colors from the selected fabric and suggest matching solids",
        )
        self.action_hero_palette.triggered.connect(
            lambda: self._on_extract_hero_palette(self.palette.selected_fabric())
        )

        self.action_match_sketch_colors = QAction("Match &Sketch Colors to Real Fabrics...", self)
        self._set_action_help(
            self.action_match_sketch_colors,
            "Find closest real library or stash fabrics for all sketch colors used on the quilt",
        )
        self.action_match_sketch_colors.triggered.connect(self._on_match_quilt_sketch_colors)

        self.action_photo_to_quilt = QAction("&Photo-to-Quilt Studio…", self)
        self._set_action_help(
            self.action_photo_to_quilt,
            "Convert any photo into a Mosaic/HST Quilt or a zero-Y-seam Geometric FPP pattern",
        )
        self.action_photo_to_quilt.triggered.connect(self.open_photo_to_quilt_studio)

        # Studio Theme, Workspace, Snap Guides & Help actions (Milestone 11)
        self.theme_action_group = QActionGroup(self)
        self.theme_action_group.setExclusive(True)
        self.action_theme_light = QAction("&Light Studio", self)
        self.action_theme_light.setCheckable(True)
        self.action_theme_light.setChecked(True)
        self._set_action_help(
            self.action_theme_light, "Switch to the neutral Light Studio interface theme"
        )
        self.action_theme_light.triggered.connect(lambda: self.apply_theme("light"))
        self.theme_action_group.addAction(self.action_theme_light)

        self.action_theme_dark = QAction("&Dark Studio", self)
        self.action_theme_dark.setCheckable(True)
        self._set_action_help(
            self.action_theme_dark, "Switch to the color-neutral Dark Studio interface theme"
        )
        self.action_theme_dark.triggered.connect(lambda: self.apply_theme("dark"))
        self.theme_action_group.addAction(self.action_theme_dark)

        self.action_ws_design = QAction("&Design (Default)", self)
        self._set_action_help(
            self.action_ws_design, "Restore full studio panels for standard quilt layout design"
        )
        self.action_ws_design.triggered.connect(lambda: self.apply_workspace("design"))

        self.action_ws_color_value = QAction("Color && &Value Check", self)
        self._set_action_help(
            self.action_ws_color_value,
            "Enable grayscale mode and hide grid lines to evaluate fabric contrast",
        )
        self.action_ws_color_value.triggered.connect(lambda: self.apply_workspace("color_value"))

        self.action_ws_canvas_focus = QAction("Toggle &Canvas Focus", self)
        self.action_ws_canvas_focus.setCheckable(True)
        self.action_ws_canvas_focus.setShortcut(QKeySequence(Qt.Key.Key_Tab))
        self._set_action_help(
            self.action_ws_canvas_focus,
            "Canvas Focus (Tab) — hide or restore side docks for distraction-free viewing",
        )
        self.action_ws_canvas_focus.triggered.connect(self.toggle_canvas_focus)
        self.addAction(self.action_ws_canvas_focus)

        self.action_toggle_snap_guides = QAction("Alignment &Snap Guides", self)
        self.action_toggle_snap_guides.setCheckable(True)
        self.action_toggle_snap_guides.setChecked(True)
        self._set_action_help(
            self.action_toggle_snap_guides,
            "Show magnetic alignment guides when dragging freeform shapes and floating blocks",
        )
        self.action_toggle_snap_guides.toggled.connect(self.canvas.set_snap_guides_enabled)

        self.action_user_guide = QAction("&User Guide...", self)
        self.action_user_guide.setShortcut(QKeySequence("F1"))
        self._set_action_help(
            self.action_user_guide,
            "User Guide (F1) — open the searchable built-in Gracie Blue documentation",
        )
        self.action_user_guide.triggered.connect(self.show_user_guide)
        self.addAction(self.action_user_guide)

        self.action_shortcuts = QAction("&Keyboard Shortcuts...", self)
        self.action_shortcuts.setShortcut(QKeySequence("?"))
        self._set_action_help(
            self.action_shortcuts,
            "Keyboard Shortcuts (?) — open the searchable shortcut cheat-sheet",
        )
        self.action_shortcuts.triggered.connect(self.show_shortcuts)
        self.addAction(self.action_shortcuts)

        self.action_about = QAction("&About Gracie Blue...", self)
        self._set_action_help(
            self.action_about,
            "About Gracie Blue — view version and application information",
        )
        self.action_about.triggered.connect(self.show_about)

        # Settings menu actions
        self.action_settings = QAction("&Preferences && Settings...", self)
        self.action_settings.setShortcut(QKeySequence("Ctrl+,"))
        self._set_action_help(
            self.action_settings,
            "Preferences & Settings (Ctrl+,) — configure startup, canvas defaults, and autosave",
        )
        self.action_settings.triggered.connect(self.show_settings)
        self.addAction(self.action_settings)

        self.action_welcome_on_startup = QAction("Show &Welcome Screen on Startup", self)
        self.action_welcome_on_startup.setCheckable(True)
        self.action_welcome_on_startup.setChecked(True)
        self._set_action_help(
            self.action_welcome_on_startup,
            "Show the Welcome & Start Screen automatically when Gracie Blue launches",
        )
        self.action_welcome_on_startup.toggled.connect(self._on_welcome_startup_toggled)

        self.action_autosave_enabled = QAction("Enable Periodic &Autosave", self)
        self.action_autosave_enabled.setCheckable(True)
        self.action_autosave_enabled.setChecked(True)
        self._set_action_help(
            self.action_autosave_enabled,
            "Automatically save crash-recovery backups in the background",
        )
        self.action_autosave_enabled.toggled.connect(self._on_autosave_toggled)

        # Tool actions
        self.tool_action_group = QActionGroup(self)
        self.tool_action_group.setExclusive(True)

        self.action_tool_place = self._make_tool_action(
            "Place Block", CanvasTool.PLACE_BLOCK, "B"
        )
        self.action_tool_rotate = self._make_tool_action(
            "Rotate / Flip", CanvasTool.ROTATE, "R"
        )
        self.action_tool_recolor = self._make_tool_action(
            "Recolor", CanvasTool.RECOLOR, "G"
        )
        self.action_tool_eyedropper = self._make_tool_action(
            "Eyedropper", CanvasTool.EYEDROPPER, "I"
        )
        self.action_tool_clear = self._make_tool_action(
            "Clear Cell", CanvasTool.CLEAR_CELL, "E"
        )
        self.action_tool_select = self._make_tool_action(
            "Select / Move", CanvasTool.SELECT_CELLS, "V"
        )
        self.action_tool_freeform = self._make_tool_action(
            "Freeform / Appliqué", CanvasTool.DRAW_FREEFORM, "P"
        )
        self.action_tool_pan = self._make_tool_action("Hand / Pan", CanvasTool.PAN, "H")
        self.action_tool_measure = self._make_tool_action(
            "Tape Measure", CanvasTool.MEASURE, "M"
        )

        # Recolor scope actions (Patch / Block / Layer / All Layers)
        self.scope_action_group = QActionGroup(self)
        self.scope_action_group.setExclusive(True)

        self.action_scope_patch = self._make_scope_action("Patch", RecolorScope.PATCH, "1")
        self.action_scope_block = self._make_scope_action("Block", RecolorScope.BLOCK, "2")
        self.action_scope_layer = self._make_scope_action("Layer", RecolorScope.LAYER, "3")
        self.action_scope_all = self._make_scope_action(
            "All Layers", RecolorScope.ALL_LAYERS, "4"
        )

    def _make_tool_action(self, label: str, tool: CanvasTool, shortcut: str) -> QAction:
        action = QAction(render_tool_icon(tool.value), label, self)
        action.setCheckable(True)
        action.setShortcut(QKeySequence(shortcut))
        self._set_action_help(action, TOOL_TOOLTIPS.get(tool, f"{label} ({shortcut})"))
        action.setData(tool)
        action.triggered.connect(lambda _checked=False, t=tool: self.set_tool(t))
        self.tool_action_group.addAction(action)
        return action

    def _make_scope_action(self, label: str, scope: RecolorScope, shortcut: str) -> QAction:
        action = QAction(label, self)
        action.setCheckable(True)
        action.setShortcut(QKeySequence(shortcut))
        self._set_action_help(action, f"{SCOPE_HINTS[scope]} ({shortcut})")
        action.setData(scope)
        action.triggered.connect(lambda _checked=False, s=scope: self.set_recolor_scope(s))
        self.scope_action_group.addAction(action)
        self.addAction(action)
        return action

    def _create_menus(self) -> None:
        all_menus: list[QMenu] = []

        file_menu = self.menuBar().addMenu("&File")
        all_menus.append(file_menu)
        file_menu.addAction(self.action_start_screen)
        file_menu.addAction(self.action_new)
        file_menu.addAction(self.action_open)
        file_menu.addAction(self.action_open_example)
        self.recent_files_menu: QMenu = file_menu.addMenu("Open &Recent")
        all_menus.append(self.recent_files_menu)
        file_menu.addSeparator()
        file_menu.addAction(self.action_save)
        file_menu.addAction(self.action_save_as)
        file_menu.addAction(self.action_project_spec)
        file_menu.addSeparator()
        export_menu = file_menu.addMenu("&Export")
        all_menus.append(export_menu)
        export_menu.addAction(self.action_export_png)
        export_menu.addAction(self.action_export_svg)
        export_menu.addSeparator()
        export_menu.addAction(self.action_export_pdf)
        export_menu.addAction(self.action_export_fpp_pdf)
        export_menu.addAction(self.action_export_applique_pdf)
        export_menu.addAction(self.action_export_specialty_pdf)
        export_menu.addAction(self.action_export_shaped_border_pdf)
        export_menu.addAction(self.action_export_pattern_pdf)
        export_menu.addSeparator()
        export_menu.addAction(self.action_export_portable)
        file_menu.addSeparator()
        file_menu.addAction(self.action_quit)

        edit_menu = self.menuBar().addMenu("&Edit")
        all_menus.append(edit_menu)
        edit_menu.addAction(self.action_undo)
        edit_menu.addAction(self.action_redo)
        edit_menu.addSeparator()
        edit_menu.addAction(self.action_copy_cells)
        edit_menu.addAction(self.action_paste_cells)
        edit_menu.addAction(self.action_duplicate_freeform)
        edit_menu.addSeparator()
        layout_helpers_menu = edit_menu.addMenu("Layout &Helpers")
        all_menus.append(layout_helpers_menu)
        layout_helpers_menu.addAction(self.action_alternating_layout)
        layout_helpers_menu.addAction(self.action_scrappy_randomize)
        layout_helpers_menu.addSeparator()
        layout_helpers_menu.addAction(self.action_modular_fill_quilt)
        layout_helpers_menu.addAction(self.action_modular_fill_row)
        layout_helpers_menu.addAction(self.action_modular_fill_col)

        layer_menu = self.menuBar().addMenu("&Layer")
        all_menus.append(layer_menu)
        layer_menu.addAction(self.action_add_layer)
        layer_menu.addAction(self.action_add_custom_grid)
        layer_menu.addAction(self.action_convert_to_modular)
        layer_menu.addSeparator()
        layer_menu.addAction(self.action_add_border)
        layer_menu.addAction(self.action_add_freeform)
        layer_menu.addAction(self.action_import_svg_applique)
        layer_menu.addAction(self.action_add_text_applique)
        layer_menu.addAction(self.action_add_fpp)
        layer_menu.addSeparator()
        layer_menu.addAction(self.action_add_reference)

        pattern_menu = self.menuBar().addMenu("&Pattern")
        all_menus.append(pattern_menu)
        pattern_menu.addAction(self.action_yardage)
        pattern_menu.addAction(self.action_photo_to_quilt)
        pattern_menu.addSeparator()

        color_tools_menu = pattern_menu.addMenu("&Color && Fabric Tools")
        all_menus.append(color_tools_menu)
        color_tools_menu.addAction(self.action_colorways)
        color_tools_menu.addAction(self.action_toggle_colorway)
        color_tools_menu.addSeparator()
        color_tools_menu.addAction(self.action_fussy_cut_mode)
        color_tools_menu.addAction(self.action_hero_palette)
        color_tools_menu.addAction(self.action_match_sketch_colors)
        color_tools_menu.addAction(self.action_auto_color_stash)

        planning_menu = pattern_menu.addMenu("Planning && &Calculators")
        all_menus.append(planning_menu)
        planning_menu.addAction(self.action_stash_planner)
        planning_menu.addAction(self.action_precut_calculator)

        print_patterns_menu = pattern_menu.addMenu("&Print && Pattern PDFs")
        all_menus.append(print_patterns_menu)
        print_patterns_menu.addAction(self.action_export_pattern_pdf)
        print_patterns_menu.addAction(self.action_export_pdf)
        print_patterns_menu.addAction(self.action_export_fpp_pdf)
        print_patterns_menu.addAction(self.action_export_applique_pdf)
        print_patterns_menu.addAction(self.action_export_specialty_pdf)
        print_patterns_menu.addAction(self.action_export_shaped_border_pdf)

        library_menu = self.menuBar().addMenu("Li&brary")
        all_menus.append(library_menu)
        library_menu.addAction(self.action_design_block)
        library_menu.addAction(self.action_fpp_designer)
        library_menu.addAction(self.action_manage_stash)
        library_menu.addSeparator()

        blocks_sub = library_menu.addMenu("&Blocks")
        all_menus.append(blocks_sub)
        blocks_sub.addAction(self.action_edit_block)
        blocks_sub.addAction(self.action_save_selection_block)
        blocks_sub.addSeparator()
        blocks_sub.addAction(self.action_import_svg_block)
        blocks_sub.addAction(self.action_import_block_pack)
        blocks_sub.addAction(self.action_import_quilt_blocks)
        blocks_sub.addAction(self.action_export_block_pack)

        fpp_sub = library_menu.addMenu("&FPP Patterns")
        all_menus.append(fpp_sub)
        fpp_sub.addAction(self.action_import_fpp_pack)
        fpp_sub.addAction(self.action_export_fpp_pack)

        fabrics_sub = library_menu.addMenu("Fabrics && &Swatches")
        all_menus.append(fabrics_sub)
        fabrics_sub.addAction(self.action_add_fabric)
        fabrics_sub.addAction(self.action_batch_import_fabrics)
        fabrics_sub.addAction(self.action_check_fabric_inbox)

        view_menu = self.menuBar().addMenu("&View")
        all_menus.append(view_menu)
        view_menu.addAction(self.action_zoom_in)
        view_menu.addAction(self.action_zoom_out)
        view_menu.addAction(self.action_fit_view)
        view_menu.addSeparator()

        guides_menu = view_menu.addMenu("&Guides && Overlays")
        all_menus.append(guides_menu)
        guides_menu.addAction(self.action_toggle_grid)
        guides_menu.addAction(self.action_toggle_seams)
        guides_menu.addAction(self.action_toggle_rulers)
        guides_menu.addAction(self.action_toggle_snap_guides)
        guides_menu.addSeparator()
        guides_menu.addAction(self.action_toggle_grayscale)
        guides_menu.addAction(self.action_quilting_overlay)
        view_menu.addSeparator()

        workspace_menu = view_menu.addMenu("&Workspace")
        all_menus.append(workspace_menu)
        workspace_menu.addAction(self.action_ws_design)
        workspace_menu.addAction(self.action_ws_color_value)
        workspace_menu.addSeparator()
        workspace_menu.addAction(self.action_ws_canvas_focus)

        panels_menu = view_menu.addMenu("&Panels && Toolbars")
        all_menus.append(panels_menu)
        panels_menu.addAction(self.tools_toolbar.toggleViewAction())
        panels_menu.addAction(self.options_toolbar.toggleViewAction())
        panels_menu.addSeparator()
        panels_menu.addAction(self.palette_dock.toggleViewAction())
        panels_menu.addAction(self.layers_dock.toggleViewAction())
        panels_menu.addAction(self.history_dock.toggleViewAction())
        panels_menu.addAction(self.properties_dock.toggleViewAction())

        settings_menu = self.menuBar().addMenu("&Settings")
        all_menus.append(settings_menu)
        settings_menu.addAction(self.action_settings)
        settings_menu.addSeparator()
        settings_theme_menu = settings_menu.addMenu("&Theme")
        all_menus.append(settings_theme_menu)
        settings_theme_menu.addAction(self.action_theme_light)
        settings_theme_menu.addAction(self.action_theme_dark)
        settings_units_menu = settings_menu.addMenu("Display &Units")
        all_menus.append(settings_units_menu)
        for u_act in self.unit_actions.values():
            settings_units_menu.addAction(u_act)
        settings_menu.addSeparator()
        settings_menu.addAction(self.action_welcome_on_startup)
        settings_menu.addAction(self.action_toggle_snap_guides)
        settings_menu.addAction(self.action_autosave_enabled)

        help_menu = self.menuBar().addMenu("&Help")
        all_menus.append(help_menu)
        help_menu.addAction(self.action_user_guide)
        help_menu.addAction(self.action_shortcuts)
        help_menu.addSeparator()
        help_menu.addAction(self.action_about)

        for menu in all_menus:
            menu.setToolTipsVisible(True)

    def _create_toolbar(self) -> None:
        # 1. Free-floating / dockable main Tools toolbar (Illustrator-style)
        self.tools_toolbar = QToolBar("Tools", self)
        self.tools_toolbar.setObjectName("MainToolBar")
        self.tools_toolbar.setMovable(True)
        self.tools_toolbar.setFloatable(True)
        self.tools_toolbar.setAllowedAreas(Qt.ToolBarArea.AllToolBarAreas)
        self.tools_toolbar.setIconSize(QSize(24, 24))
        self.tools_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.tools_toolbar)

        self.tools_toolbar.addAction(self.action_tool_select)
        self.tools_toolbar.addAction(self.action_tool_place)
        self.tools_toolbar.addAction(self.action_tool_rotate)
        self.tools_toolbar.addAction(self.action_tool_recolor)
        self.tools_toolbar.addAction(self.action_tool_eyedropper)
        self.tools_toolbar.addAction(self.action_fussy_cut_mode)
        self.tools_toolbar.addAction(self.action_tool_clear)
        self.tools_toolbar.addAction(self.action_tool_freeform)
        self.tools_toolbar.addAction(self.action_tool_pan)
        self.tools_toolbar.addAction(self.action_tool_measure)
        self.tools_toolbar.addSeparator()
        self.tools_toolbar.addAction(self.action_toggle_seams)
        self.tools_toolbar.addAction(self.action_toggle_grayscale)
        self.tools_toolbar.addSeparator()
        self.tools_toolbar.addAction(self.action_undo)
        self.tools_toolbar.addAction(self.action_redo)
        self.tools_toolbar.addAction(self.action_design_block)
        self.tools_toolbar.addAction(self.action_yardage)
        self.tools_toolbar.addSeparator()
        self.tools_toolbar.addAction(self.action_fit_view)

        # 2. Context-sensitive Tool Options toolbar (also movable/floatable)
        self.options_toolbar = QToolBar("Tool Options", self)
        self.options_toolbar.setObjectName("ToolOptionsBar")
        self.options_toolbar.setMovable(True)
        self.options_toolbar.setFloatable(True)
        self.options_toolbar.setAllowedAreas(
            Qt.ToolBarArea.TopToolBarArea | Qt.ToolBarArea.BottomToolBarArea
        )
        self.tool_options = ToolOptionsBar(self)
        self.options_toolbar.addWidget(self.tool_options)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.options_toolbar)

    def _create_status_bar(self) -> None:
        self._hint_label = QLabel()
        self._coords_label = QLabel('0.0" × 0.0"')
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(25, 400)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(110)
        self.zoom_slider.setToolTip("Canvas Zoom (25% – 400%)")
        self.zoom_slider.valueChanged.connect(self._on_zoom_slider_changed)
        self._zoom_label = QLabel("100%")
        self._zoom_label.setMinimumWidth(42)

        self.value_distribution_bar = ValueDistributionBarWidget(self)
        self.value_distribution_bar.clicked.connect(
            lambda: self.action_toggle_grayscale.setChecked(
                not self.action_toggle_grayscale.isChecked()
            )
        )

        self.stash_meter_button = QPushButton("Stash: —")
        self.stash_meter_button.setFlat(True)
        self.stash_meter_button.setToolTip(
            "Live Stash Usage Meter — click to open Smart Stash Matcher & Planner (Ctrl+Shift+M)"
        )
        self.stash_meter_button.clicked.connect(lambda: self._on_open_stash_planner(0))

        status = self.statusBar()
        status.addWidget(self._hint_label, 1)
        status.addPermanentWidget(self.value_distribution_bar)
        status.addPermanentWidget(self.stash_meter_button)
        status.addPermanentWidget(self._coords_label)
        status.addPermanentWidget(self.zoom_slider)
        status.addPermanentWidget(self._zoom_label)

    # ------------------------------------------------------------------
    # Tool, scope & asset helpers
    # ------------------------------------------------------------------

    def _active_block_matches_polygon_grid(self, layer: GridLayer | None) -> Block | None:
        """Return the selected Block when it is a native pieced polygon block for ``layer``."""
        if layer is None:
            return None
        gtype = layer.grid_spec.grid_type
        if gtype not in ("hex", "triangle", "diamond"):
            return None
        blk = self.palette.selected_block()
        if blk is not None and blk.geometry_family == gtype:
            return blk
        return None

    def _sync_grid_mode_ui(self) -> None:
        layer = self.canvas.active_grid_layer()
        grid_type = layer.grid_spec.grid_type if layer is not None else "square"
        poly_match = self._active_block_matches_polygon_grid(layer)
        fabric_mode = layer is not None and is_fabric_only_grid(grid_type) and poly_match is None
        self.canvas.set_polygon_block_placement_active(poly_match is not None)
        snap_on = layer.grid_spec.snap_blocks_together if layer is not None else True
        snap_inc = layer.grid_spec.snap_increment_in if layer is not None else 1.0
        self.tool_options.set_fabric_grid_mode(
            fabric_mode,
            grid_type=grid_type,
            modular_snap_together=snap_on,
            modular_snap_increment_in=snap_inc,
        )
        is_mod = layer is not None and is_modular_grid(grid_type)
        self.action_convert_to_modular.setEnabled(layer is not None and not is_mod)
        for act in (
            self.action_modular_fill_quilt,
            self.action_modular_fill_row,
            self.action_modular_fill_col,
        ):
            act.setEnabled(is_mod)
        if fabric_mode:
            self.action_tool_place.setText("&Paint Fabric")
            self._set_action_help(
                self.action_tool_place,
                "Paint Fabric (B) — click or drag across cells to paint with the selected fabric",
            )
        else:
            self.action_tool_place.setText("&Place Block")
            self._set_action_help(
                self.action_tool_place,
                TOOL_TOOLTIPS[CanvasTool.PLACE_BLOCK],
            )
        self._update_hint()

    def _on_modular_snap_changed(self, snap_together: bool, snap_increment_in: float) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
            return
        layer.grid_spec.snap_blocks_together = snap_together
        layer.grid_spec.snap_increment_in = max(0.25, snap_increment_in)
        self._mark_modified_and_redraw("Update Modular Grid Snap")
        self._refresh_properties_panel()

    def _update_hint(self) -> None:
        layer = self.canvas.active_grid_layer()
        grid_type = layer.grid_spec.grid_type if layer is not None else "square"
        poly_match = self._active_block_matches_polygon_grid(layer)
        fabric_mode = layer is not None and is_fabric_only_grid(grid_type) and poly_match is None
        tool = self.canvas.active_tool
        if tool == CanvasTool.PLACE_BLOCK and poly_match is not None:
            self._hint_label.setText(
                f"Place Polygon Block ({poly_match.name}): Click a cell to stamp; "
                "use Rotate (R) for native 60°/120°/180° steps"
            )
        elif tool == CanvasTool.PLACE_BLOCK and fabric_mode:
            self._hint_label.setText(
                "Paint Fabric: Click or drag across cells to paint with the selected fabric"
            )
        elif tool == CanvasTool.PLACE_BLOCK and grid_type == "modular":
            self._hint_label.setText(
                "Place Modular Block: Click anywhere to place a sized block; "
                "use Select (V) to move, resize, and snap seams"
            )
        elif tool == CanvasTool.RECOLOR:
            if grid_type == "wedding_ring" and self._recolor_scope == RecolorScope.BLOCK:
                self._hint_label.setText(
                    "Recolor (Region): Paints all centers, cornerstones, melons, or arc wedges"
                )
            elif fabric_mode and self._recolor_scope == RecolorScope.PATCH:
                self._hint_label.setText(
                    "Recolor (Patch): Click or drag across empty or filled cells to paint fabric"
                )
            else:
                self._hint_label.setText(SCOPE_HINTS[self._recolor_scope])
        else:
            self._hint_label.setText(TOOL_HINTS[tool])

    def set_tool(self, tool: CanvasTool) -> None:
        self.canvas.set_tool(tool)
        for action in self.tool_action_group.actions():
            if action.data() == tool:
                action.setChecked(True)
                break
        self.tool_options.set_active_tool(tool)
        if tool != CanvasTool.RECOLOR:
            self.tool_options.set_fussy_cut_mode(False)
        self._sync_fussy_cut_action_checked()
        self.canvas.set_polygon_draw_mode(
            tool == CanvasTool.DRAW_FREEFORM
            and self.tool_options.freeform_draw_mode() == FreeformDrawMode.DRAW_POLYGON
        )
        self._update_hint()

    def _sync_fussy_cut_action_checked(self) -> None:
        active = (
            self.canvas.active_tool == CanvasTool.RECOLOR
            and self.tool_options.fussy_cut_mode_enabled()
        )
        self.action_fussy_cut_mode.blockSignals(True)
        try:
            self.action_fussy_cut_mode.setChecked(active)
        finally:
            self.action_fussy_cut_mode.blockSignals(False)

    def _on_fussy_cut_checkbox_toggled(self, _checked: bool) -> None:
        self._sync_fussy_cut_action_checked()

    def _on_canvas_measurement_changed(self, measurement: object) -> None:
        self.tool_options.set_measurement(
            measurement,  # type: ignore[arg-type]
            self._document.display_units,
        )

    def _on_freeform_mode_changed(self, mode: object) -> None:
        self.canvas.set_polygon_draw_mode(
            self.canvas.active_tool == CanvasTool.DRAW_FREEFORM
            and mode == FreeformDrawMode.DRAW_POLYGON
        )

    def set_recolor_scope(self, scope: RecolorScope) -> None:
        self._recolor_scope = scope
        for action in self.scope_action_group.actions():
            if action.data() == scope:
                action.setChecked(True)
                break
        self.tool_options.set_recolor_scope(scope)
        self.canvas.set_paint_drag_on_recolor(scope == RecolorScope.PATCH)
        self._update_hint()

    def _on_palette_block_selected(self, block: Block) -> None:
        self.tool_options.set_selected_block_name(block.name)
        self._sync_grid_mode_ui()
        if self.tool_options.modular_grid_mode:
            eff_sugg = block.effective_suggested_size_in()
            if eff_sugg is not None:
                self.tool_options.modular_width_spin.setValue(eff_sugg[0])
                self.tool_options.modular_height_spin.setValue(eff_sugg[1])
            elif block.is_rectangular or block.is_polygon_block:
                cur_w = self.tool_options.modular_width_spin.value()
                new_h = max(1.0, min(60.0, round((cur_w / block.aspect_ratio) * 4.0) / 4.0))
                self.tool_options.modular_height_spin.setValue(new_h)
        self._refresh_place_block_coloring_bar()

    def _on_palette_fabric_selected(self, fabric: Fabric) -> None:
        self.tool_options.set_selected_fabric_name(fabric.name)
        # Keep Slot 1 live with the active fabric selection while preserving custom Slots 2..N
        active_block = self.palette.selected_block()
        if active_block is not None and active_block.name in self._place_slot_overrides:
            slots = active_block.color_slots()
            if slots:
                self._place_slot_overrides[active_block.name][slots[0]] = fabric
        self._refresh_place_block_coloring_bar()

    def _refresh_palette(self) -> None:
        blocks = list(self._library_repo.list_blocks())
        known_block_ids = {
            b.source_library_id for b in blocks if b.source_library_id is not None
        }
        known_block_names = {b.name for b in blocks}
        for doc_block in self._document.blocks.values():
            if (
                doc_block.source_library_id not in known_block_ids
                and doc_block.name not in known_block_names
            ):
                blocks.append(doc_block)
                known_block_names.add(doc_block.name)

        fabrics = list(self._library_repo.list_fabrics())
        known_fabric_ids = {
            f.source_library_id for f in fabrics if f.source_library_id is not None
        }
        known_fabric_names = {f.name for f in fabrics}
        extra_doc_fabrics: list[Fabric] = []
        for doc_fabric in self._document.fabrics.values():
            if (
                doc_fabric.source_library_id not in known_fabric_ids
                and doc_fabric.name not in known_fabric_names
            ):
                fabrics.append(doc_fabric)
                extra_doc_fabrics.append(doc_fabric)
                known_fabric_names.add(doc_fabric.name)

        doc_lib_ids = {
            f.source_library_id
            for f in self._document.fabrics.values()
            if f.source_library_id is not None
        }
        # Use direct SQLite FTS5 queries when no detached doc-only fabrics are present
        self.palette.set_library_context(
            self._library_repo if not extra_doc_fabrics else None,
            document_fabric_ids=doc_lib_ids,
        )
        self.palette.set_assets(blocks, fabrics)
        self.palette.set_fpp_patterns(self._library_repo.list_fpp_patterns())
        self.refresh_stash_indicators()
        sel_block = self.palette.selected_block()
        sel_fabric = self.palette.selected_fabric()
        self.tool_options.set_assets(
            blocks,
            fabrics,
            selected_block_name=sel_block.name if sel_block else None,
            selected_fabric_name=sel_fabric.name if sel_fabric else None,
        )
        self.properties_panel.set_assets(blocks, fabrics)
        self._refresh_properties_panel()

    def add_fabric_to_library(self, fabric: Fabric) -> Fabric:
        """Save a new fabric swatch into library.db and select it in the palette."""
        saved = self._library_repo.add_fabric(fabric)
        self._refresh_palette()
        self.palette.select_fabric_by_name(saved.name)
        self.statusBar().showMessage(f"Added fabric '{saved.name}'", 2500)
        return saved

    def batch_add_fabrics_to_library(self, fabrics: list[Fabric]) -> int:
        """Bulk-insert fabrics into library.db in a single transaction and refresh palette."""
        count = self._library_repo.add_fabrics_bulk(fabrics)
        if count > 0:
            self._refresh_palette()
            self.statusBar().showMessage(f"Imported {count} fabric(s) into library", 3500)
        return count

    def refresh_stash_indicators(self) -> None:
        """Refresh inline stash yardage badges, In-My-Stash filter, and live Stash Usage Meter."""
        self.palette.set_stash_summary(self._library_repo.stash_summary_by_fabric())
        self.update_live_stash_meter()

    def update_live_stash_meter(self) -> None:
        """Update the live status-bar Value Distribution Bar and Stash Usage Meter."""
        report = estimate_yardage(
            self._document,
            waste_factor=1.0 + self.preferences.default_waste_buffer_pct / 100.0,
        )
        self.value_distribution_bar.set_distribution(
            compute_quilt_value_distribution(self._document, report=report)
        )
        if not report.entries:
            self.stash_meter_button.setText("Stash: —")
            self.stash_meter_button.setStyleSheet(
                "QPushButton { padding: 1px 8px; border-radius: 3px; font-weight: 600; }"
            )
            return

        comp = compare_yardage_with_stash(self._document, report, self._library_repo)
        total = len(comp.items)
        covered = sum(1 for item in comp.items if item.status == "sufficient")
        short = sum(1 for item in comp.items if item.status == "short")

        if covered == total:
            bg, fg = "#DCFCE7", "#166534"
            label = f"Stash: {covered}/{total} covered"
        elif covered > 0 or short > 0:
            bg, fg = "#FEF3C7", "#92400E"
            label = f"Stash: {covered}/{total} covered"
        else:
            bg, fg = "#FEE2E2", "#991B1B"
            label = f"Stash: 0/{total} covered"

        self.stash_meter_button.setText(label)
        self.stash_meter_button.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; color: {fg}; border: none; "
            "padding: 2px 8px; border-radius: 3px; font-weight: 600; }"
        )

    def _on_quick_stash_add(
        self,
        fabric: object,
        cut_kind: str,
        width_in: float,
        length_in: float,
        quantity: int,
    ) -> None:
        if not isinstance(fabric, Fabric) or fabric.source_library_id is None:
            return
        resolved_kind: StashCutKind = cut_kind  # type: ignore[assignment]
        saved = self._library_repo.add_stash_item(
            StashItem(
                fabric_id=fabric.source_library_id,
                cut_kind=resolved_kind,
                width_in=width_in,
                length_in=length_in,
                quantity=max(1, quantity),
            )
        )
        self.refresh_stash_indicators()
        self.statusBar().showMessage(
            f"Added to stash: {fabric.name} ({saved.display_summary()})", 3000
        )

    def _on_extract_hero_palette(self, fabric: object) -> None:
        if not isinstance(fabric, Fabric):
            self.statusBar().showMessage("Select a fabric swatch first.", 2500)
            return
        dialog = HeroPaletteDialog(
            fabric,
            self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        dialog.fabric_selected_for_palette.connect(self.palette.select_fabric_by_name)
        dialog.exec()

    def _on_find_closest_fabric(self, fabric: object) -> None:
        if not isinstance(fabric, Fabric):
            self.statusBar().showMessage("Select a color or fabric swatch first.", 2500)
            return
        dialog = MatchClosestFabricsDialog(
            target_color_hex=fabric.color_hex,
            target_label=fabric.name,
            library_fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            exclude_name=None if fabric.fabric_type == "sketch" else fabric.name,
            accept_button_text="Select Matched Fabric",
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dialog.exec() != MatchClosestFabricsDialog.DialogCode.Accepted:
            return
        matched = dialog.selected_fabric()
        if matched is None:
            return
        self.palette.select_fabric_by_name(matched.name)
        # If the source color/fabric is currently used in the quilt, offer to swap it everywhere
        matching_doc_ids = [
            fid
            for fid, existing in self._document.fabrics.items()
            if existing.name == fabric.name
            and existing.color_hex.upper() == fabric.color_hex.upper()
        ]
        if matching_doc_ids:
            reply = QMessageBox.question(
                self,
                "Replace On Quilt?",
                f"Selected '{matched.name}' in the Fabrics tab.\n\n"
                f"Also replace all uses of '{fabric.name}' across this quilt with "
                f"'{matched.name}'?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                new_key = self._ensure_document_fabric_key(matched)
                changed = 0
                for old_fid in matching_doc_ids:
                    if old_fid != new_key:
                        changed += swap_fabric_in_document(
                            self._document, old_fid, new_key
                        ).changed_count
                if changed:
                    self.canvas.rebuild()
                    self._mark_modified(f"Match Fabric ({matched.name})")
                    self.statusBar().showMessage(
                        f"Swapped {changed} patch(es) from '{fabric.name}' to '{matched.name}'",
                        3500,
                    )
                    return
        self.statusBar().showMessage(f"Selected closest fabric: {matched.name}", 3000)

    def _on_match_quilt_sketch_colors(self) -> None:
        dialog = QuiltSketchMatchDialog(
            doc=self._document,
            library_fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dialog.exec() != QuiltSketchMatchDialog.DialogCode.Accepted:
            return
        replacements = dialog.chosen_replacements()
        if not replacements:
            return
        total_changed = 0
        for old_fid, matched_fab in replacements.items():
            new_key = self._ensure_document_fabric_key(matched_fab)
            if new_key != old_fid:
                total_changed += swap_fabric_in_document(
                    self._document, old_fid, new_key
                ).changed_count
        if total_changed:
            self.canvas.rebuild()
            self._mark_modified("Match Sketch Colors to Fabrics")
            self.statusBar().showMessage(
                f"Matched {len(replacements)} sketch color(s) across {total_changed} patch(es)",
                4000,
            )

    def _on_manage_stash(self, fabric: Fabric | None = None) -> None:
        selected = fabric if isinstance(fabric, Fabric) else self.palette.selected_fabric()
        init_id = selected.source_library_id if selected is not None else None
        dialog = StashManagerDialog(
            self._library_repo,
            initial_fabric_id=init_id,
            parent=self,
        )
        dialog.stash_changed.connect(self.refresh_stash_indicators)
        dialog.exec()
        self.refresh_stash_indicators()

    def _on_add_fabric(self) -> None:
        dialog = SwatchImportDialog(self)
        if dialog.exec() == SwatchImportDialog.DialogCode.Accepted:
            saved = self.add_fabric_to_library(dialog.build_fabric(self._swatch_store))
            if saved.source_library_id is not None:
                stash_item = dialog.build_stash_item(saved.source_library_id)
                if stash_item is not None:
                    self._library_repo.add_stash_item(stash_item)
                    self.refresh_stash_indicators()

    def _on_batch_import_fabrics(self, *, initial_folder: str = "") -> None:
        dialog = BatchImportFabricsDialog(self, initial_folder=initial_folder)
        if dialog.exec() != BatchImportFabricsDialog.DialogCode.Accepted:
            return
        try:
            imported = dialog.run_import(self._swatch_store)
        except Exception as exc:
            QMessageBox.critical(self, "Batch Import Failed", str(exc))
            return
        if imported:
            self.batch_add_fabrics_to_library(imported)
            if dialog.also_add_stash_check.isChecked():
                by_name = {
                    f.name.lower(): f
                    for f in self._library_repo.list_fabrics()
                    if f.source_library_id is not None
                }
                for fab in imported:
                    match = by_name.get(fab.name.lower())
                    if match is not None and match.source_library_id is not None:
                        si = dialog.build_batch_stash_item(match.source_library_id)
                        if si is not None:
                            self._library_repo.add_stash_item(si)
                self.refresh_stash_indicators()

    def _on_check_fabric_inbox(self) -> None:
        inbox = self.preferences.swatch_inbox_dir.strip()
        if not inbox or not Path(inbox).is_dir():
            chosen = QFileDialog.getExistingDirectory(
                self, "Choose Watched Fabric Inbox Folder", ""
            )
            if not chosen:
                return
            self.preferences.swatch_inbox_dir = chosen
            self._settings.setValue("swatches/inbox_dir", chosen)
            inbox = chosen
        self._on_batch_import_fabrics(initial_folder=inbox)

    def _on_open_stash_planner(self, initial_tab: int = 0) -> None:
        dialog = SmartStashPlannerDialog(
            self._document,
            self._library_repo,
            initial_tab=initial_tab,
            waste_factor=1.0 + self.preferences.default_waste_buffer_pct / 100.0,
            parent=self,
        )
        dialog.swap_fabric_requested.connect(self._on_stash_swap_fabric)
        dialog.apply_stash_colorway_requested.connect(self._on_apply_stash_colorway)
        dialog.save_all_stash_colorways_requested.connect(self._on_save_all_stash_colorways)
        dialog.create_precut_quilt_requested.connect(self._on_create_precut_quilt)
        dialog.exec()

    def _on_stash_swap_fabric(self, old_doc_fabric_id: str, new_fabric: object) -> None:
        if not isinstance(new_fabric, Fabric):
            return
        new_key = self._ensure_document_fabric_key(new_fabric)
        if old_doc_fabric_id == new_key:
            return
        res = swap_fabric_in_document(self._document, old_doc_fabric_id, new_key)
        if res.changed_count > 0:
            self._mark_modified_and_redraw(f"Swap Stash Fabric ({new_fabric.name})")
            self.statusBar().showMessage(
                f"Swapped fabric to '{new_fabric.name}' ({res.changed_count} piece(s))", 3000
            )

    def _on_apply_stash_colorway(self, proposal: object) -> None:
        if not isinstance(proposal, StashColorwayProposal):
            return
        cw = apply_stash_proposal_as_colorway(self._document, proposal)
        self._mark_modified_and_redraw(f"Apply {cw.name}")
        self.statusBar().showMessage(f"Applied stash colorway '{cw.name}'", 3000)

    def _on_save_all_stash_colorways(self, proposals: list[object]) -> None:
        saved_count = 0
        for prop in proposals:
            if isinstance(prop, StashColorwayProposal):
                apply_stash_proposal_as_colorway(self._document, prop)
                saved_count += 1
        if saved_count > 0:
            self._mark_modified_and_redraw(f"Save {saved_count} Stash Colorways")
            self.statusBar().showMessage(
                f"Saved {saved_count} stash colorway(s) — press Ctrl+Shift+C to flip A/B",
                3500,
            )

    def _on_create_precut_quilt(self, plan: object) -> None:
        if not isinstance(plan, PrecutQuiltPlan):
            return
        if not self._confirm_discard_changes():
            return
        doc = create_new_quilt_document(
            name=plan.title,
            width_in=plan.quilt_width_in,
            height_in=plan.quilt_height_in,
            cols=plan.cols,
            rows=plan.rows,
            grid_type="square",
            seam_allowance_in=self.preferences.default_seam_allowance_in,
            display_units=self.preferences.default_display_units,
        )
        self.load_document(doc, file_path=None)
        self.statusBar().showMessage(f"Created precut starter quilt: {plan.title}", 3500)

    def _on_toggle_fabric_favorite(self, fabric: Fabric, is_favorite: bool) -> None:
        if fabric.source_library_id is None:
            return
        self._library_repo.set_fabric_favorite(fabric.source_library_id, is_favorite)
        self._refresh_palette()
        self.palette.select_fabric_by_name(fabric.name)

    # ------------------------------------------------------------------
    # Block Designer, selection composition & block import/export
    # ------------------------------------------------------------------

    def _unique_block_name(self, base_name: str, *, exclude_id: int | None = None) -> str:
        existing = self._library_repo.list_blocks()
        taken = {
            b.name
            for b in existing
            if exclude_id is None or b.source_library_id != exclude_id
        }
        cleaned = base_name.strip() or "Custom Block"
        if cleaned not in taken:
            return cleaned
        suffix = 2
        while f"{cleaned} ({suffix})" in taken:
            suffix += 1
        return f"{cleaned} ({suffix})"

    def save_block_to_library(self, block: Block) -> Block:
        """Insert a new custom block or update an existing non-builtin block in library.db."""
        if block.source_library_id is not None and not block.is_builtin:
            existing = self._library_repo.get_block(block.source_library_id)
            if existing is not None and not existing.is_builtin:
                block.name = self._unique_block_name(
                    block.name, exclude_id=block.source_library_id
                )
                saved = self._library_repo.update_block(block)
                self._refresh_palette()
                self.palette.select_block_by_name(saved.name)
                self.statusBar().showMessage(f"Updated block '{saved.name}'", 2500)
                return saved

        block.source_library_id = None
        block.is_builtin = False
        block.name = self._unique_block_name(block.name)
        saved = self._library_repo.add_block(block)
        self._refresh_palette()
        self.palette.select_block_by_name(saved.name)
        self.statusBar().showMessage(f"Saved block '{saved.name}' to library", 2500)
        return saved

    def delete_block_from_library(self, block: Block) -> bool:
        if block.is_builtin or block.source_library_id is None:
            return False
        deleted = self._library_repo.delete_block(block.source_library_id)
        if deleted:
            self._refresh_palette()
            self.statusBar().showMessage(f"Deleted block '{block.name}'", 2500)
        return deleted

    def compose_selection_as_block(self, name: str) -> Block:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            raise ValueError("Active layer is not a grid layer.")
        return compose_block_from_cells(
            self._document,
            layer,
            self.canvas.selected_cells,
            name=name,
        )

    def import_svg_block_file(self, path: Path | str, *, name: str | None = None) -> Block:
        imported = import_block_from_svg(path, name=name)
        return self.save_block_to_library(imported)

    def import_block_pack_file(self, path: Path | str) -> list[Block]:
        blocks = import_blocks_pack(path)
        return [self.save_block_to_library(block) for block in blocks]

    def import_blocks_from_quilt_file(self, path: Path | str) -> list[Block]:
        blocks = extract_blocks_from_project(path)
        return [self.save_block_to_library(block) for block in blocks]

    def export_custom_blocks_file(self, path: Path | str) -> int:
        custom = [b for b in self._library_repo.list_blocks() if not b.is_builtin]
        to_export = custom if custom else self._library_repo.list_blocks()
        target = Path(path)
        if target.suffix.lower() not in (".gracieblock", ".json"):
            target = target.with_suffix(".gracieblock")
        export_blocks_pack(to_export, target)
        return len(to_export)

    def _on_selection_changed(self, selected: list[str]) -> None:
        self.action_save_selection_block.setEnabled(bool(selected))
        self.tool_options.set_selection_count(len(selected))

    def _on_design_new_block(self) -> None:
        dialog = BlockDesignerDialog(
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        if dialog.exec() == BlockDesignerDialog.DialogCode.Accepted:
            self.save_block_to_library(dialog.build_block())

    def _on_edit_selected_block(self) -> None:
        block = self.palette.selected_block()
        if block is not None:
            self._on_edit_block(block)

    def _on_edit_block(self, block: Block) -> None:
        edit_in_place = not block.is_builtin and block.source_library_id is not None
        dialog = BlockDesignerDialog(
            initial_block=block,
            edit_in_place=edit_in_place,
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        if dialog.exec() == BlockDesignerDialog.DialogCode.Accepted:
            self.save_block_to_library(dialog.build_block())

    def _on_delete_block(self, block: Block) -> None:
        if block.is_builtin:
            return
        reply = QMessageBox.question(
            self,
            "Delete Custom Block",
            f"Delete block '{block.name}' from your library?\n"
            "(Quilts that already use it keep their own snapshot.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.delete_block_from_library(block)

    def _on_save_selection_as_block(self) -> None:
        if not self.canvas.selected_cells:
            return
        try:
            composed = self.compose_selection_as_block("Composed Block")
        except Exception as exc:
            QMessageBox.warning(self, "Cannot Compose Block", str(exc))
            return
        dialog = BlockDesignerDialog(
            initial_block=composed,
            edit_in_place=False,
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        dialog.name_edit.setText("Composed Block")
        if dialog.exec() == BlockDesignerDialog.DialogCode.Accepted:
            self.save_block_to_library(dialog.build_block())
            self.canvas.clear_selection()

    def _on_import_svg_block(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import Block from SVG", "", SVG_FILE_FILTER
        )
        if not selected:
            return
        try:
            imported = import_block_from_svg(selected)
        except Exception as exc:
            QMessageBox.critical(self, "SVG Import Failed", f"Could not import SVG:\n{exc}")
            return
        dialog = BlockDesignerDialog(
            initial_block=imported,
            edit_in_place=False,
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        dialog.name_edit.setText(imported.name)
        if dialog.exec() == BlockDesignerDialog.DialogCode.Accepted:
            self.save_block_to_library(dialog.build_block())

    def _on_import_block_pack(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import Block Pack", "", BLOCK_PACK_FILE_FILTER
        )
        if not selected:
            return
        try:
            saved = self.import_block_pack_file(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", f"Could not import block pack:\n{exc}")
            return
        self.statusBar().showMessage(f"Imported {len(saved)} block(s) from pack", 3000)

    def _on_import_quilt_blocks(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import Blocks from Quilt", "", GRACIE_FILE_FILTER
        )
        if not selected:
            return
        try:
            saved = self.import_blocks_from_quilt_file(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", f"Could not extract blocks:\n{exc}")
            return
        if not saved:
            self.statusBar().showMessage("No blocks found in selected quilt.", 3000)
        else:
            self.statusBar().showMessage(f"Imported {len(saved)} block(s) from quilt", 3000)

    def _on_export_block_pack(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Block Pack",
            "custom_blocks.gracieblock",
            BLOCK_PACK_FILE_FILTER,
        )
        if not selected:
            return
        try:
            count = self.export_custom_blocks_file(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", f"Could not export block pack:\n{exc}")
            return
        self.statusBar().showMessage(f"Exported {count} block(s)", 3000)

    def _ensure_document_fabric_key(self, fabric: Fabric) -> str:
        if fabric.source_library_id is not None:
            return self._document.ensure_library_fabric(fabric)
        for key, existing in self._document.fabrics.items():
            if existing.name == fabric.name and existing.color_hex == fabric.color_hex:
                return key
        return self._document.add_fabric(fabric)

    def _ensure_document_block_key(self, block: Block) -> str:
        if block.source_library_id is not None:
            return self._document.ensure_library_block(block)
        for key, existing in self._document.blocks.items():
            if existing.name == block.name and existing.patches == block.patches:
                return key
        return self._document.add_block(block)

    def _active_place_slot_fabrics(self, block: Block) -> dict[int, Fabric]:
        """Resolve the live ``slot -> Fabric`` recipe used when placing ``block``."""
        overrides = self._place_slot_overrides.get(block.name, {})
        resolved: dict[int, Fabric] = {}

        primary = self.palette.selected_fabric()
        secondary = self.palette.secondary_fabric()
        palette_fabrics = self.palette.all_fabrics()

        ordered_candidates: list[Fabric] = []
        if primary is not None:
            ordered_candidates.append(primary)
        if secondary is not None and secondary not in ordered_candidates:
            ordered_candidates.append(secondary)
        for fab in palette_fabrics:
            if fab not in ordered_candidates:
                ordered_candidates.append(fab)

        for idx, slot in enumerate(block.color_slots()):
            if slot in overrides:
                resolved[slot] = overrides[slot]
            elif ordered_candidates:
                resolved[slot] = ordered_candidates[idx % len(ordered_candidates)]
        return resolved

    def _refresh_place_block_coloring_bar(self) -> None:
        block = self.palette.selected_block()
        if block is None:
            self.tool_options.set_place_block_coloring(None, {}, [])
            return
        slot_fabrics = self._active_place_slot_fabrics(block)
        variants = extract_quilt_block_variants(self._document, block.name)
        self.tool_options.set_place_block_coloring(block, slot_fabrics, variants)

    def _on_pick_place_block_slot_fabric(self, slot: int) -> None:
        block = self.palette.selected_block()
        if block is None:
            return
        current_map = self._active_place_slot_fabrics(block)
        cur_fab = current_map.get(slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._library_repo.list_fabrics(),
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            stash_ids=self._library_repo.stash_fabric_ids(),
            title=f"{block.name} — Slot {slot} Fabric / Color",
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FabricColorPickerDialog.DialogCode.Accepted:
            return
        chosen = dlg.selected_fabric()
        if chosen is None:
            return
        recipe = dict(current_map)
        recipe[slot] = chosen
        self._place_slot_overrides[block.name] = recipe
        self._refresh_place_block_coloring_bar()
        self.statusBar().showMessage(
            f"{block.name} Slot {slot} set to {chosen.name}", 2500
        )

    def _on_cycle_place_block_slots(self) -> None:
        block = self.palette.selected_block()
        if block is None:
            return
        slots = block.color_slots()
        if len(slots) < 2:
            return
        current_map = self._active_place_slot_fabrics(block)
        cycled = cycle_slot_fabrics(current_map, slots)
        self._place_slot_overrides[block.name] = cycled
        self._refresh_place_block_coloring_bar()
        summary = " / ".join(cycled[s].name for s in slots if s in cycled)
        self.statusBar().showMessage(f"Cycled {block.name} slots: {summary}", 2500)

    def _on_select_place_block_variant(self, slot_fabrics: object) -> None:
        block = self.palette.selected_block()
        if block is None or not isinstance(slot_fabrics, dict):
            return
        recipe: dict[int, Fabric] = {
            int(k): v for k, v in slot_fabrics.items() if isinstance(v, Fabric)
        }
        if not recipe:
            return
        self._place_slot_overrides[block.name] = recipe
        self._refresh_place_block_coloring_bar()
        summary = " / ".join(recipe[s].name for s in sorted(recipe))
        self.statusBar().showMessage(
            f"Loaded {block.name} quilt variant: {summary}", 2500
        )

    def _default_slot_fabrics(
        self,
        block: Block,
        existing_slots: dict[int, str] | None = None,
    ) -> dict[int, str]:
        slot_fabrics: dict[int, str] = dict(existing_slots) if existing_slots else {}
        active_map = self._active_place_slot_fabrics(block)
        for slot in block.color_slots():
            if slot not in slot_fabrics and slot in active_map:
                slot_fabrics[slot] = self._ensure_document_fabric_key(active_map[slot])
        return slot_fabrics

    # ------------------------------------------------------------------
    # Layer management
    # ------------------------------------------------------------------

    def _refresh_layers_panel(self) -> None:
        self.layers_panel.set_layers(
            self._document.layers,
            active_layer_id=self.canvas.active_layer_id,
        )
        self._refresh_properties_panel()
        self._refresh_place_block_coloring_bar()

    def _refresh_properties_panel(self) -> None:
        layer_id = self.canvas.active_layer_id
        active_layer = None
        if layer_id is not None:
            try:
                active_layer = self._document.get_layer(layer_id)
            except KeyError:
                active_layer = None
        self.properties_panel.set_layer(active_layer, document=self._document)
        self._sync_grid_mode_ui()

    def _next_layer_id_and_name(self) -> tuple[str, str]:
        existing_ids = {layer.id for layer in self._document.layers}
        idx = len(self._document.layers) + 1
        while f"layer_{idx}" in existing_ids:
            idx += 1
        return f"layer_{idx}", f"Grid Layer {idx}"

    def add_grid_layer(self, name: str | None = None) -> GridLayer:
        layer_id, default_name = self._next_layer_id_and_name()
        active_grid = self.canvas.active_grid_layer()
        if active_grid is not None:
            spec = copy.deepcopy(active_grid.grid_spec)
            spec.grid_line_color = None
        else:
            existing_grid = next(
                (layer for layer in self._document.layers if isinstance(layer, GridLayer)),
                None,
            )
            if existing_grid is not None:
                spec = copy.deepcopy(existing_grid.grid_spec)
                spec.grid_line_color = None
            else:
                spec = GridSpec(
                    grid_type="square",
                    cols=4,
                    rows=4,
                    cell_width_in=self._document.width_in / 4.0,
                    cell_height_in=self._document.height_in / 4.0,
                )

        new_layer = GridLayer(
            id=layer_id,
            name=(name.strip() if name and name.strip() else default_name),
            grid_spec=spec,
        )
        self._document.add_layer(new_layer)
        sync_document_layout(self._document)
        self.canvas.set_active_layer(new_layer.id)
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()
        return new_layer

    def add_custom_grid_layer(self, name: str, grid_spec: GridSpec) -> GridLayer:
        """Add a GridLayer with an explicit GridSpec (square, on_point, hex, diamond, triangle)."""
        layer_id, default_name = self._next_layer_id_and_name()
        spec_copy = copy.deepcopy(grid_spec)
        new_layer = GridLayer(
            id=layer_id,
            name=(name.strip() if name.strip() else default_name),
            grid_spec=spec_copy,
        )
        self._document.add_layer(new_layer)
        if spec_copy.fit_to_canvas:
            sync_document_layout(self._document)
        else:
            canvas_bounds = RectBounds(
                0.0, 0.0, self._document.width_in, self._document.height_in
            )
            bounds = grid_bounds_in(new_layer.grid_spec, canvas_bounds=canvas_bounds)
            self._document.width_in = max(self._document.width_in, bounds.x + bounds.width)
            self._document.height_in = max(self._document.height_in, bounds.y + bounds.height)
        self.canvas.set_active_layer(new_layer.id)
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()
        return new_layer

    def add_border_layer(
        self,
        *,
        name: str = "Outer Border",
        widths_in: BorderWidths | None = None,
        corner_style: CornerStyle = "butt",
        fill_mode: BorderFillMode = "solid",
        primary_fabric: Fabric | None = None,
        secondary_fabric: Fabric | None = None,
        pieced_block: Block | None = None,
        pieced_unit_length_in: float = 4.0,
        auto_expand_canvas: bool = False,
        edge_shape: BorderEdgeShape = "straight",
        edge_repeat_in: float = 6.0,
        edge_depth_in: float = 1.5,
    ) -> BorderLayer:
        """Stack a new solid or pieced BorderLayer (fits inside quilt max dimensions by default)."""
        layer_id, _ = self._next_layer_id_and_name()
        primary = primary_fabric or self.palette.selected_fabric()
        secondary = secondary_fabric or self.palette.secondary_fabric() or primary

        edge_fabrics: dict[str, str] = {}
        cornerstone_fabrics: dict[str, str] = {}
        pieced_slot_fabrics: dict[int, str] = {}

        if primary is not None:
            primary_key = self._ensure_document_fabric_key(primary)
            edge_fabrics = {edge: primary_key for edge in BORDER_EDGES}
            pieced_slot_fabrics[1] = primary_key
        if secondary is not None:
            secondary_key = self._ensure_document_fabric_key(secondary)
            if corner_style == "cornerstone":
                cornerstone_fabrics = {corner: secondary_key for corner in BORDER_CORNERS}
            pieced_slot_fabrics[2] = secondary_key

        pieced_block_key: str | None = None
        if fill_mode == "pieced" and pieced_block is not None:
            pieced_block_key = self._ensure_document_block_key(pieced_block)
            pieced_slot_fabrics = self._default_slot_fabrics(pieced_block, pieced_slot_fabrics)

        border_layer = add_stacked_border_layer(
            self._document,
            layer_id=layer_id,
            name=name.strip() or "Border",
            widths_in=widths_in if widths_in is not None else BorderWidths.uniform(4.0),
            corner_style=corner_style,
            fill_mode=fill_mode,
            edge_fabrics=edge_fabrics,
            cornerstone_fabrics=cornerstone_fabrics,
            pieced_block_key=pieced_block_key,
            pieced_unit_length_in=pieced_unit_length_in,
            pieced_slot_fabrics=pieced_slot_fabrics if fill_mode == "pieced" else None,
            auto_expand_canvas=auto_expand_canvas,
            fit_to_canvas=True,
            edge_shape=edge_shape,
            edge_repeat_in=edge_repeat_in,
            edge_depth_in=edge_depth_in,
        )
        self.canvas.set_active_layer(border_layer.id)
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()
        return border_layer

    def _on_add_custom_grid_layer(self) -> None:
        _, default_name = self._next_layer_id_and_name()
        dialog = AddGridLayerDialog(default_name=default_name, parent=self)
        if dialog.exec() == AddGridLayerDialog.DialogCode.Accepted:
            name, spec = dialog.build_name_and_spec()
            self.add_custom_grid_layer(name, spec)

    def _on_add_border_layer(self) -> None:
        border_count = sum(1 for layer in self._document.layers if isinstance(layer, BorderLayer))
        default_name = f"Border {border_count + 1}" if border_count > 0 else "Outer Border"
        dialog = AddBorderDialog(
            fabrics=self.palette.all_fabrics(),
            blocks=self._library_repo.list_blocks(),
            default_name=default_name,
            initial_primary_fabric=self.palette.selected_fabric(),
            initial_secondary_fabric=self.palette.secondary_fabric(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dialog.exec() == AddBorderDialog.DialogCode.Accepted:
            cfg = dialog.build_config()
            self.add_border_layer(
                name=str(cfg["name"]),
                widths_in=cfg["widths_in"],  # type: ignore[arg-type]
                corner_style=cfg["corner_style"],  # type: ignore[arg-type]
                fill_mode=cfg["fill_mode"],  # type: ignore[arg-type]
                primary_fabric=cfg["primary_fabric"],  # type: ignore[arg-type]
                secondary_fabric=cfg["secondary_fabric"],  # type: ignore[arg-type]
                pieced_block=cfg["pieced_block"],  # type: ignore[arg-type]
                pieced_unit_length_in=float(cfg["pieced_unit_length_in"]),  # type: ignore[arg-type]
                auto_expand_canvas=bool(cfg["auto_expand_canvas"]),
                edge_shape=cfg.get("edge_shape", "straight"),  # type: ignore[arg-type]
                edge_repeat_in=float(cfg.get("edge_repeat_in", 6.0)),  # type: ignore[arg-type]
                edge_depth_in=float(cfg.get("edge_depth_in", 1.5)),  # type: ignore[arg-type]
            )

    def add_freeform_layer(self, name: str | None = None) -> FreeformLayer:
        """Add a FreeformLayer for appliqué shapes and floating blocks."""
        layer_id, _ = self._next_layer_id_and_name()
        count = sum(1 for layer in self._document.layers if isinstance(layer, FreeformLayer))
        default_name = f"Freeform {count + 1}" if count > 0 else "Freeform Appliqué"
        layer = FreeformLayer(
            id=layer_id,
            name=(name.strip() if name and name.strip() else default_name),
        )
        self._document.add_layer(layer)
        self.canvas.set_active_layer(layer.id)
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()
        return layer

    def add_reference_layer(
        self,
        image_path: Path | str,
        *,
        name: str | None = None,
        opacity: float = 0.45,
        locked: bool = True,
    ) -> ReferenceLayer:
        """Add a locked translucent ReferenceLayer fitted inside the quilt canvas for tracing."""
        path_obj = Path(image_path)
        layer_id, _ = self._next_layer_id_and_name()
        w_in, h_in = self._document.width_in, self._document.height_in
        x_in, y_in = 0.0, 0.0

        pixmap = load_swatch_pixmap(path_obj)
        if pixmap is not None and pixmap.width() > 0 and pixmap.height() > 0:
            scale = min(w_in / float(pixmap.width()), h_in / float(pixmap.height()))
            w_in = pixmap.width() * scale
            h_in = pixmap.height() * scale
            x_in = (self._document.width_in - w_in) / 2.0
            y_in = (self._document.height_in - h_in) / 2.0

        layer = ReferenceLayer(
            id=layer_id,
            name=(name.strip() if name and name.strip() else f"Reference — {path_obj.stem}"),
            locked=locked,
            opacity=opacity,
            image_path=str(path_obj),
            x_in=x_in,
            y_in=y_in,
            width_in=max(1.0, w_in),
            height_in=max(1.0, h_in),
        )
        # Insert reference tracing layer at bottom of stack so designs sit cleanly above it
        self._document.layers.insert(0, layer)
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()
        return layer

    def _on_add_reference_layer(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Reference Tracing Image", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.add_reference_layer(selected)

    def _ensure_editable_freeform_layer(self) -> FreeformLayer:
        active_id = self.canvas.active_layer_id
        if active_id is not None:
            try:
                active = self._document.get_layer(active_id)
                if isinstance(active, FreeformLayer) and not active.locked and active.visible:
                    return active
            except KeyError:
                pass
        for layer in reversed(self._document.layers):
            if isinstance(layer, FreeformLayer) and not layer.locked and layer.visible:
                self.select_active_layer(layer.id)
                return layer
        return self.add_freeform_layer()

    def _next_freeform_item_id(self, layer: FreeformLayer, prefix: str) -> str:
        taken = {p.id for p in layer.polygons} | {b.id for b in layer.blocks}
        idx = len(taken) + 1
        while f"{prefix}_{idx}" in taken:
            idx += 1
        return f"{prefix}_{idx}"

    def add_freeform_polygon(
        self,
        world_points: list[Point],
        *,
        name: str = "Polygon",
        fabric: Fabric | None = None,
        layer: FreeformLayer | None = None,
    ) -> FreeformPolygon:
        """Add a traced world-coordinate polygon centered around its centroid on a FreeformLayer."""
        target_layer = layer if layer is not None else self._ensure_editable_freeform_layer()
        cx = sum(pt[0] for pt in world_points) / len(world_points)
        cy = sum(pt[1] for pt in world_points) / len(world_points)
        local_pts = [(pt[0] - cx, pt[1] - cy) for pt in world_points]
        chosen_fab = fabric or self.palette.selected_fabric()
        fab_key = self._ensure_document_fabric_key(chosen_fab) if chosen_fab is not None else None
        poly = FreeformPolygon(
            id=self._next_freeform_item_id(target_layer, "poly"),
            name=name,
            points=local_pts,
            x_in=cx,
            y_in=cy,
            scale=1.0,
            rotation_deg=0.0,
            fabric_id=fab_key,
        )
        target_layer.polygons.append(poly)
        self.canvas.set_selected_freeform_item(target_layer.id, "polygon", poly.id)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item("polygon", poly.id)
        return poly

    def stamp_applique_shape(
        self,
        x_in: float,
        y_in: float,
        kind: AppliqueShapeKind,
        *,
        size_in: float = 10.0,
        rotation_deg: float = 0.0,
        fabric: Fabric | None = None,
    ) -> FreeformPolygon:
        """Stamp a classic appliqué shape onto a FreeformLayer."""
        target_layer = self._ensure_editable_freeform_layer()
        chosen_fab = fabric or self.palette.selected_fabric()
        fab_key = self._ensure_document_fabric_key(chosen_fab) if chosen_fab is not None else None
        poly = FreeformPolygon(
            id=self._next_freeform_item_id(target_layer, "poly"),
            name=kind.value.capitalize(),
            points=applique_shape_points(kind, size_in=size_in),
            x_in=x_in,
            y_in=y_in,
            scale=1.0,
            rotation_deg=rotation_deg,
            fabric_id=fab_key,
        )
        target_layer.polygons.append(poly)
        self.canvas.set_selected_freeform_item(target_layer.id, "polygon", poly.id)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item("polygon", poly.id)
        return poly

    def place_floating_block(
        self,
        x_in: float,
        y_in: float,
        *,
        block: Block | None = None,
        size_in: float = 12.0,
        rotation_deg: float = 0.0,
    ) -> FloatingBlock | None:
        """Place a freely positioned, rotated reusable block on a FreeformLayer."""
        chosen_block = block or self.palette.selected_block()
        if chosen_block is None:
            return None
        target_layer = self._ensure_editable_freeform_layer()
        block_key = self._ensure_document_block_key(chosen_block)
        fb = FloatingBlock(
            id=self._next_freeform_item_id(target_layer, "fblk"),
            name=chosen_block.name,
            block_key=block_key,
            x_in=x_in,
            y_in=y_in,
            width_in=size_in,
            height_in=size_in,
            scale=1.0,
            rotation_deg=rotation_deg,
            slot_fabrics=self._default_slot_fabrics(chosen_block),
            patch_overrides={},
        )
        target_layer.blocks.append(fb)
        self.canvas.set_selected_freeform_item(target_layer.id, "block", fb.id)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item("block", fb.id)
        return fb

    def _on_canvas_freeform_selected(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
    ) -> None:
        if not layer_id or not item_kind or not item_id:
            self.tool_options.set_selected_freeform_label(None)
            return
        if self.canvas.active_layer_id != layer_id:
            self.select_active_layer(layer_id)
        self.properties_panel.select_freeform_item(item_kind, item_id)
        layer = self._document.get_layer(layer_id)
        if isinstance(layer, FreeformLayer):
            if item_kind == "polygon":
                label = layer.get_polygon(item_id).name
            else:
                fb = layer.get_block(item_id)
                blk = self._document.blocks.get(fb.block_key)
                label = fb.name or (blk.name if blk else "Floating Block")
            self.tool_options.set_selected_freeform_label(
                label,
                item_kind=item_kind,
                is_freeform_layer=True,
            )
        elif isinstance(layer, GridLayer) and item_kind == "block":
            try:
                fb = layer.get_modular_block(item_id)
            except KeyError:
                return
            blk = self._document.blocks.get(fb.block_key)
            w_in = fb.width_in * fb.scale
            h_in = fb.height_in * fb.scale
            name = fb.name or (blk.name if blk else "Block")
            self.tool_options.set_selected_freeform_label(
                f'{name} ({w_in:.1f}" × {h_in:.1f}")',
                item_kind=item_kind,
                is_freeform_layer=False,
                is_modular_layer=True,
                count=1,
            )
        elif isinstance(layer, FPPLayer) and item_kind == "fpp_layer" and layer.sections:
            all_pts = [pt for sec in layer.sections for pt in sec.section_quad_in()]
            if all_pts:
                w_in = max(p[0] for p in all_pts) - min(p[0] for p in all_pts)
                h_in = max(p[1] for p in all_pts) - min(p[1] for p in all_pts)
                self.tool_options.set_selected_freeform_label(
                    f'{layer.name} ({w_in:.1f}" × {h_in:.1f}")',
                    item_kind=item_kind,
                    is_freeform_layer=False,
                )

    def _on_canvas_freeform_multi_selected(self, items: list[tuple[str, str, str]]) -> None:
        if len(items) <= 1:
            return
        layer_id = items[0][0]
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        is_ff = isinstance(layer, FreeformLayer)
        is_mod = isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type)
        noun = "blocks" if is_mod else "items"
        self.tool_options.set_selected_freeform_label(
            f"{len(items)} {noun}",
            item_kind="multi",
            is_freeform_layer=is_ff,
            is_modular_layer=is_mod,
            count=len(items),
        )

    def _on_canvas_freeform_group_moved(
        self,
        layer_id: str,
        moved_items: list[tuple[str, str, float, float]],
    ) -> None:
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        if layer.locked:
            return
        changed = False
        for kind, item_id, new_x, new_y in moved_items:
            if kind == "block" and isinstance(layer, GridLayer):
                try:
                    fb = layer.get_modular_block(item_id)
                except KeyError:
                    continue
                fb.x_in = new_x
                fb.y_in = new_y
                changed = True
            elif isinstance(layer, FreeformLayer):
                if kind == "polygon":
                    try:
                        poly = layer.get_polygon(item_id)
                    except KeyError:
                        continue
                    poly.x_in = new_x
                    poly.y_in = new_y
                    changed = True
                elif kind == "block":
                    try:
                        fb = layer.get_block(item_id)
                    except KeyError:
                        continue
                    fb.x_in = new_x
                    fb.y_in = new_y
                    changed = True
        if changed:
            self._mark_modified_and_redraw("Move Selected Items", record_history=False)

    def _on_properties_freeform_selected(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
    ) -> None:
        self.canvas.set_selected_freeform_item(
            layer_id, item_kind, item_id, emit_signal=False
        )

    def _on_canvas_freeform_transformed(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        x_in: float,
        y_in: float,
        scale: float,
        rotation_deg: float,
    ) -> None:
        self.update_freeform_item_transform(
            layer_id,
            item_kind,
            item_id,
            x_in,
            y_in,
            scale,
            rotation_deg,
            record_history=False,
        )
        self.properties_panel.select_freeform_item(item_kind, item_id)

    def _on_canvas_freeform_drag_finished(self) -> None:
        self._mark_modified("Transform Freeform Item")

    def _on_delete_selected_freeform(self) -> None:
        multi = self.canvas.selected_freeform_items
        if len(multi) > 1:
            layer_id = multi[0][0]
            pairs = [(k, iid) for _lid, k, iid in multi]
            self.delete_freeform_items(layer_id, pairs)
            return
        sel = self.canvas.selected_freeform_item
        if sel is not None:
            self.delete_freeform_item(*sel)

    def delete_freeform_items(self, layer_id: str, items: list[tuple[str, str]]) -> int:
        """Delete multiple Modular blocks or Freeform items in a single Undo step."""
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return 0
        if layer.locked or not items:
            return 0
        removed = 0
        block_ids = {iid for k, iid in items if k == "block"}
        poly_ids = {iid for k, iid in items if k == "polygon"}
        if isinstance(layer, GridLayer) and block_ids:
            before = len(layer.modular_blocks)
            layer.modular_blocks = [b for b in layer.modular_blocks if b.id not in block_ids]
            removed += before - len(layer.modular_blocks)
        elif isinstance(layer, FreeformLayer):
            if poly_ids:
                before_p = len(layer.polygons)
                layer.polygons = [p for p in layer.polygons if p.id not in poly_ids]
                removed += before_p - len(layer.polygons)
            if block_ids:
                before_b = len(layer.blocks)
                layer.blocks = [b for b in layer.blocks if b.id not in block_ids]
                removed += before_b - len(layer.blocks)
        if removed > 0:
            self.canvas.clear_freeform_selection()
            self._mark_modified_and_redraw(f"Delete {removed} Item(s)")
            self._refresh_properties_panel()
        return removed

    def rename_freeform_item(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        new_name: str,
    ) -> None:
        cleaned = new_name.strip()
        if not cleaned:
            return
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return
        if item_kind == "polygon":
            poly = layer.get_polygon(item_id)
            if poly.name == cleaned:
                return
            poly.name = cleaned
        else:
            fb = layer.get_block(item_id)
            if fb.name == cleaned:
                return
            fb.name = cleaned
        self._mark_modified("Rename Freeform Item")
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item(item_kind, item_id)
        if self.canvas.selected_freeform_item == (layer_id, item_kind, item_id):
            self.tool_options.set_selected_freeform_label(cleaned)

    def update_freeform_item_transform(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        x_in: float,
        y_in: float,
        scale: float,
        rotation_deg: float,
        *,
        record_history: bool = True,
    ) -> None:
        layer = self._document.get_layer(layer_id)
        if layer.locked:
            return
        if isinstance(layer, FPPLayer) and item_kind == "fpp_layer":
            if not layer.sections:
                return
            all_pts = [pt for sec in layer.sections for pt in sec.section_quad_in()]
            if not all_pts:
                return
            cur_cx = (min(p[0] for p in all_pts) + max(p[0] for p in all_pts)) * 0.5
            cur_cy = (min(p[1] for p in all_pts) + max(p[1] for p in all_pts)) * 0.5
            dx = x_in - cur_cx
            dy = y_in - cur_cy
            scale_factor = max(0.1, float(scale))
            new_rot = rotation_deg % 360.0
            for sec in layer.sections:
                if abs(scale_factor - 1.0) > 1e-5:
                    sec_cx = sec.x_in + sec.width_in * 0.5
                    sec_cy = sec.y_in + sec.height_in * 0.5
                    new_w = max(1.0, min(120.0, sec.width_in * scale_factor))
                    new_h = max(1.0, min(120.0, sec.height_in * scale_factor))
                    eff_sx = new_w / max(0.1, sec.width_in)
                    eff_sy = new_h / max(0.1, sec.height_in)
                    new_scx = cur_cx + (sec_cx - cur_cx) * eff_sx + dx
                    new_scy = cur_cy + (sec_cy - cur_cy) * eff_sy + dy
                    sec.width_in = new_w
                    sec.height_in = new_h
                    sec.x_in = new_scx - new_w * 0.5
                    sec.y_in = new_scy - new_h * 0.5
                else:
                    sec.x_in += dx
                    sec.y_in += dy
                sec.rotation_deg = new_rot
            self._mark_modified_and_redraw(
                "Transform FPP Pattern", record_history=record_history
            )
            self._refresh_properties_panel()
            return
        if isinstance(layer, GridLayer) and item_kind == "block":
            try:
                fb = layer.get_modular_block(item_id)
            except KeyError:
                return
            fb.x_in = x_in
            fb.y_in = y_in
            fb.scale = max(0.05, scale)
            fb.rotation_deg = rotation_deg % 360.0
            self._mark_modified_and_redraw(
                "Move Modular Block", record_history=record_history
            )
            return
        if not isinstance(layer, FreeformLayer):
            return
        if item_kind == "polygon":
            poly = layer.get_polygon(item_id)
            poly.x_in = x_in
            poly.y_in = y_in
            poly.scale = max(0.05, scale)
            poly.rotation_deg = rotation_deg % 360.0
        else:
            fb = layer.get_block(item_id)
            fb.x_in = x_in
            fb.y_in = y_in
            fb.scale = max(0.05, scale)
            fb.rotation_deg = rotation_deg % 360.0
        self._mark_modified_and_redraw(
            "Transform Freeform Item", record_history=record_history
        )

    def delete_freeform_item(self, layer_id: str, item_kind: str, item_id: str) -> bool:
        layer = self._document.get_layer(layer_id)
        if layer.locked:
            return False
        if isinstance(layer, FPPLayer) and item_kind == "fpp_layer":
            if not layer.sections:
                return False
            layer.sections.clear()
            if self.canvas.selected_freeform_item == (layer_id, item_kind, item_id):
                self.canvas.clear_freeform_selection()
            self._mark_modified_and_redraw("Clear FPP Layer")
            self._refresh_properties_panel()
            return True
        if isinstance(layer, GridLayer) and item_kind == "block":
            before = len(layer.modular_blocks)
            layer.modular_blocks = [b for b in layer.modular_blocks if b.id != item_id]
            changed = len(layer.modular_blocks) != before
            if changed:
                if self.canvas.selected_freeform_item == (layer_id, item_kind, item_id):
                    self.canvas.clear_freeform_selection()
                self._mark_modified_and_redraw("Delete Modular Block")
                self._refresh_properties_panel()
            return changed
        if not isinstance(layer, FreeformLayer):
            return False
        if item_kind == "polygon":
            before = len(layer.polygons)
            layer.polygons = [p for p in layer.polygons if p.id != item_id]
            changed = len(layer.polygons) != before
        else:
            before = len(layer.blocks)
            layer.blocks = [b for b in layer.blocks if b.id != item_id]
            changed = len(layer.blocks) != before
        if changed:
            if self.canvas.selected_freeform_item == (layer_id, item_kind, item_id):
                self.canvas.clear_freeform_selection()
            self._mark_modified_and_redraw()
            self._refresh_properties_panel()
        return changed

    def _ensure_active_freeform_layer(self) -> FreeformLayer:
        active_id = self.canvas.active_layer_id
        if active_id:
            try:
                active = self._document.get_layer(active_id)
                if isinstance(active, FreeformLayer) and not active.locked:
                    return active
            except KeyError:
                pass
        for layer in reversed(self._document.layers):
            if isinstance(layer, FreeformLayer) and not layer.locked:
                self.canvas.set_active_layer(layer.id)
                return layer
        return self.add_freeform_layer("Freeform Appliqué")

    def duplicate_freeform_item(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        *,
        offset_in: tuple[float, float] = (1.0, 1.0),
    ) -> str | None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return None
        new_id: str | None = None
        if item_kind == "polygon":
            try:
                orig = layer.get_polygon(item_id)
            except KeyError:
                return None
            new_id = self._next_freeform_item_id(layer, "poly")
            dup = copy.deepcopy(orig)
            dup.id = new_id
            dup.x_in = orig.x_in + offset_in[0]
            dup.y_in = orig.y_in + offset_in[1]
            layer.polygons.append(dup)
        elif item_kind == "block":
            try:
                orig_b = layer.get_block(item_id)
            except KeyError:
                return None
            new_id = self._next_freeform_item_id(layer, "fblk")
            dup_b = copy.deepcopy(orig_b)
            dup_b.id = new_id
            dup_b.x_in = orig_b.x_in + offset_in[0]
            dup_b.y_in = orig_b.y_in + offset_in[1]
            layer.blocks.append(dup_b)
        else:
            return None

        self._mark_modified_and_redraw("Duplicate Appliqué Shape")
        self.canvas.set_selected_freeform_item(layer_id, item_kind, new_id)
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item(item_kind, new_id)
        return new_id

    def _on_duplicate_selected_freeform(self) -> None:
        multi = self.canvas.selected_freeform_items
        if multi:
            layer_id = multi[0][0]
            try:
                layer = self._document.get_layer(layer_id)
            except KeyError:
                return
            if layer.locked:
                self.statusBar().showMessage("Active layer is locked.", 2000)
                return
            is_mod = isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type)
            if len(multi) == 1 and isinstance(layer, FreeformLayer):
                self.duplicate_freeform_item(*multi[0])
                return
            if is_mod or isinstance(layer, FreeformLayer):
                pairs = [(k, iid) for _lid, k, iid in multi]
                clip = copy_canvas_items(self._document, layer, pairs)
                if clip is None:
                    return
                created = paste_canvas_items(self._document, layer, clip, snap_flush=True)
                if created:
                    self._mark_modified_and_redraw(f"Duplicate {len(created)} Item(s)")
                    self.canvas.set_selected_freeform_items(
                        [(layer.id, k, iid) for k, iid in created]
                    )
                    self._refresh_properties_panel()
                    self.statusBar().showMessage(
                        f"Duplicated {len(created)} item(s)", 2500
                    )
                return
        active_id = self.canvas.active_layer_id
        if active_id and self.properties_panel.freeform_item_combo.count():
            try:
                active = self._document.get_layer(active_id)
            except KeyError:
                active = None
            if isinstance(active, FreeformLayer):
                parsed = self.properties_panel._parse_freeform_item_data(
                    self.properties_panel.freeform_item_combo.currentData()
                )
                if parsed is not None:
                    self.duplicate_freeform_item(active.id, parsed[0], parsed[1])

    def flip_freeform_item(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        axis: str,
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        horiz = axis.lower().startswith("h")
        if item_kind == "polygon":
            try:
                poly = layer.get_polygon(item_id)
            except KeyError:
                return False
            poly.points = flip_polygon_points(poly.points, horizontal=horiz)
        elif item_kind == "block":
            try:
                fb = layer.get_block(item_id)
            except KeyError:
                return False
            if horiz:
                fb.flip_h = not fb.flip_h
            else:
                fb.flip_v = not fb.flip_v
        else:
            return False
        self._mark_modified_and_redraw(
            "Flip Appliqué Horizontally" if horiz else "Flip Appliqué Vertically"
        )
        return True

    def _on_tool_options_edit_nodes_toggled(self, checked: bool) -> None:
        self.canvas.set_freeform_node_edit_mode(checked, emit_signal=False)

    def _on_canvas_freeform_points_changed(
        self,
        layer_id: str,
        poly_id: str,
        new_points: list[Point],
    ) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked or len(new_points) < 3:
            return
        try:
            poly = layer.get_polygon(poly_id)
        except KeyError:
            return
        poly.points = [(float(pt[0]), float(pt[1])) for pt in new_points]
        self._mark_modified_and_redraw("Edit Appliqué Points", record_history=False)

    def _on_flip_selected_freeform(self, axis: str) -> None:
        sel = self.canvas.selected_freeform_item
        if sel is not None:
            self.flip_freeform_item(sel[0], sel[1], sel[2], axis)

    def _on_reorder_selected_freeform(self, direction: str) -> None:
        sel = self.canvas.selected_freeform_item
        if sel is not None:
            self.reorder_freeform_item(sel[0], sel[1], sel[2], direction)

    def center_freeform_item(self, layer_id: str, item_kind: str, item_id: str) -> bool:
        """Center a FreeformPolygon or FloatingBlock on the quilt canvas."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        cx = self._document.width_in * 0.5
        cy = self._document.height_in * 0.5
        try:
            if item_kind == "polygon":
                poly = layer.get_polygon(item_id)
                poly.x_in = cx
                poly.y_in = cy
            elif item_kind == "block":
                fb = layer.get_block(item_id)
                fb.x_in = cx
                fb.y_in = cy
            else:
                return False
        except KeyError:
            return False
        self._mark_modified_and_redraw("Center Appliqué Shape")
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item(item_kind, item_id)
        return True

    def _on_center_selected_freeform(self) -> None:
        sel = self.canvas.selected_freeform_item
        if sel is not None:
            self.center_freeform_item(*sel)

    def reorder_freeform_item(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        direction: str,
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        items: list[object] = layer.polygons if item_kind == "polygon" else layer.blocks
        idx = next((i for i, it in enumerate(items) if getattr(it, "id", None) == item_id), -1)
        if idx < 0 or len(items) < 2:
            return False
        target = idx
        if direction == "back":
            target = 0
        elif direction == "backward":
            target = max(0, idx - 1)
        elif direction == "forward":
            target = min(len(items) - 1, idx + 1)
        elif direction == "front":
            target = len(items) - 1
        if target == idx:
            return False
        moved = items.pop(idx)
        items.insert(target, moved)
        self._mark_modified_and_redraw("Reorder Appliqué Shape")
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item(item_kind, item_id)
        return True

    def smooth_freeform_polygon(self, layer_id: str, poly_id: str) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        try:
            poly = layer.get_polygon(poly_id)
        except KeyError:
            return False
        if len(poly.points) < 3 or len(poly.points) > 240:
            return False
        poly.points = smooth_closed_polygon(poly.points, subdivisions=5)
        self._mark_modified_and_redraw("Smooth Appliqué Curve")
        return True

    def apply_freeform_fabric(self, layer_id: str, poly_id: str, fabric: Fabric) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        try:
            poly = layer.get_polygon(poly_id)
        except KeyError:
            return False
        fab_key = self._ensure_document_fabric_key(fabric)
        if poly.fabric_id == fab_key:
            return False
        poly.fabric_id = fab_key
        self._mark_modified_and_redraw("Recolor Appliqué Shape")
        return True

    def import_svg_applique_file(
        self,
        path: Path | str,
        *,
        target_size_in: float = 10.0,
    ) -> list[FreeformPolygon]:
        shapes = import_applique_from_svg(path, target_size_in=target_size_in)
        layer = self._ensure_active_freeform_layer()
        cx = self._document.width_in * 0.5
        cy = self._document.height_in * 0.5
        default_fab = self.palette.selected_fabric()
        default_key = (
            self._ensure_document_fabric_key(default_fab) if default_fab is not None else None
        )

        created: list[FreeformPolygon] = []
        for shape in shapes:
            if shape.fill_hex:
                sketch = make_sketch_fabric(shape.fill_hex, f"SVG {shape.fill_hex}")
                fab_key: str | None = self._ensure_document_fabric_key(sketch)
            else:
                fab_key = default_key
            poly = FreeformPolygon(
                id=self._next_freeform_item_id(layer, "poly"),
                points=list(shape.local_points),
                x_in=cx + shape.offset_x_in,
                y_in=cy + shape.offset_y_in,
                fabric_id=fab_key,
                name=shape.name,
            )
            layer.polygons.append(poly)
            created.append(poly)

        self._mark_modified_and_redraw("Import SVG Appliqué")
        self._refresh_layers_panel()
        if created:
            self.canvas.set_selected_freeform_item(layer.id, "polygon", created[-1].id)
            self._refresh_properties_panel()
            self.properties_panel.select_freeform_item("polygon", created[-1].id)
        return created

    def _on_import_svg_applique(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Import SVG as Appliqué",
            "",
            SVG_FILE_FILTER,
        )
        if not selected:
            return
        try:
            created = self.import_svg_applique_file(
                selected,
                target_size_in=self.tool_options.freeform_size_in(),
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                "SVG Import Failed",
                f"Could not import SVG appliqué motif:\n{exc}",
            )
            return
        self.set_tool(CanvasTool.SELECT_CELLS)
        active_id = self.canvas.active_layer_id
        lname = "Appliqué"
        if active_id:
            try:
                lname = self._document.get_layer(active_id).name
            except KeyError:
                pass
        self.statusBar().showMessage(
            f"Imported {len(created)} SVG appliqué shape(s) onto {lname}",
            3500,
        )

    def add_text_applique(
        self,
        text: str,
        *,
        font_family: str = "Sans Serif",
        height_in: float = 4.0,
        fabric: Fabric | None = None,
        bold: bool = True,
        italic: bool = False,
    ) -> list[FreeformPolygon]:
        shapes = text_to_applique_shapes(
            text,
            font_family=font_family,
            height_in=height_in,
            bold=bold,
            italic=italic,
        )
        if not shapes:
            return []
        layer = self._ensure_active_freeform_layer()
        chosen_fab = fabric or self.palette.selected_fabric()
        fab_key = (
            self._ensure_document_fabric_key(chosen_fab) if chosen_fab is not None else None
        )
        cx = self._document.width_in * 0.5
        cy = self._document.height_in * 0.5

        created: list[FreeformPolygon] = []
        for shape in shapes:
            poly = FreeformPolygon(
                id=self._next_freeform_item_id(layer, "poly"),
                points=list(shape.local_points),
                x_in=cx + shape.offset_x_in,
                y_in=cy + shape.offset_y_in,
                fabric_id=fab_key,
                name=shape.name,
            )
            layer.polygons.append(poly)
            created.append(poly)

        self._mark_modified_and_redraw(f'Add Text Appliqué "{text.strip()}"')
        self._refresh_layers_panel()
        if created:
            self.canvas.set_selected_freeform_item(layer.id, "polygon", created[-1].id)
            self._refresh_properties_panel()
            self.properties_panel.select_freeform_item("polygon", created[-1].id)
        return created

    def _on_add_text_applique(self) -> None:
        dlg = AddTextAppliqueDialog(
            fabrics=self.palette.all_fabrics(),
            initial_fabric=self.palette.selected_fabric(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != AddTextAppliqueDialog.DialogCode.Accepted:
            return
        cfg = dlg.build_config()
        text = str(cfg["text"])
        if not text:
            return
        created = self.add_text_applique(
            text,
            font_family=str(cfg["font_family"]),
            height_in=float(cfg["height_in"]),  # type: ignore[arg-type]
            fabric=cfg["fabric"],  # type: ignore[arg-type]
            bold=bool(cfg["bold"]),
            italic=bool(cfg["italic"]),
        )
        if created:
            self.set_tool(CanvasTool.SELECT_CELLS)
            self.statusBar().showMessage(
                f'Added text appliqué "{text}" ({len(created)} piece(s))', 3500
            )

    def _on_export_applique_pdf(self) -> None:
        piece_count = sum(
            len(layer.polygons)
            for layer in self._document.layers
            if layer.visible and isinstance(layer, FreeformLayer)
        )
        if piece_count == 0:
            QMessageBox.information(
                self,
                "No Appliqué Shapes",
                "Add one or more appliqué shapes (Stamp, Draw, SVG, or Text) on a visible "
                "Freeform Appliqué layer before exporting 1:1 Appliqué templates.",
            )
            return
        dlg = ExportAppliquePdfDialog(piece_count=piece_count, parent=self)
        if dlg.exec() != ExportAppliquePdfDialog.DialogCode.Accepted:
            return
        cfg = dlg.build_config()
        default_name = f"{self._document.name}_applique_templates.pdf"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export 1:1 Appliqué Templates (PDF)",
            default_name,
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        target = Path(selected)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        try:
            pages = export_applique_templates_pdf(
                self._document,
                target,
                mode=cfg["mode"],  # type: ignore[arg-type]
                turn_under_in=float(cfg["turn_under_in"]),  # type: ignore[arg-type]
                page_size=cfg["page_size"],  # type: ignore[arg-type]
                include_placement_key=bool(cfg["include_placement_key"]),
                include_color_fills=bool(cfg["include_color_fills"]),
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Export Failed",
                f"Could not export Appliqué templates PDF:\n{exc}",
            )
            return
        self.statusBar().showMessage(
            f"Exported 1:1 Appliqué templates ({pages} page(s)) to {target.name}",
            4000,
        )

    def _on_export_specialty_templates_pdf(self) -> None:
        from gracie_blue.geometry import TEMPLATE_GRID_TYPES

        has_template_grid = any(
            layer.visible
            and isinstance(layer, GridLayer)
            and layer.grid_spec.grid_type in TEMPLATE_GRID_TYPES
            for layer in self._document.layers
        )
        if not has_template_grid:
            QMessageBox.information(
                self,
                "No Curved or Shaped Grid Layers",
                "Add or show a Clamshell, Apple Core, Tumbler, Hexagon, Triangle, Diamond, or "
                "Double Wedding Ring grid layer before exporting 1:1 cutting templates.",
            )
            return
        default_name = f"{self._document.name}_cutting_templates.pdf"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export 1:1 Curved & Shaped Grid Templates (PDF)",
            default_name,
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        target = Path(selected)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        try:
            pages = export_specialty_templates_pdf(self._document, target)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Export Failed",
                f"Could not export cutting templates PDF:\n{exc}",
            )
            return
        self.statusBar().showMessage(
            f"Exported 1:1 curved & shaped grid templates ({pages} page(s)) to {target.name}",
            4000,
        )

    def _on_export_shaped_border_templates_pdf(self) -> None:
        from gracie_blue.geometry import outermost_shaped_border_layer

        if outermost_shaped_border_layer(self._document) is None:
            QMessageBox.information(
                self,
                "No Shaped Outer Border",
                "Set the outermost Border layer's Outer Edge to Scalloped, Rounded Corners, "
                "Wavy / Swag, or Sawtooth / Prairie-Point before exporting 1:1 border templates.",
            )
            return
        default_name = f"{self._document.name}_border_templates.pdf"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export 1:1 Shaped Border Marking Templates (PDF)",
            default_name,
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        target = Path(selected)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        try:
            pages = export_shaped_border_templates_pdf(self._document, target)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Export Failed",
                f"Could not export shaped border templates PDF:\n{exc}",
            )
            return
        self.statusBar().showMessage(
            f"Exported 1:1 shaped border marking templates ({pages} page(s)) to {target.name}",
            4000,
        )

    def update_reference_layer(
        self,
        layer_id: str,
        image_path: str,
        x_in: float,
        y_in: float,
        width_in: float,
        height_in: float,
        rotation_deg: float,
    ) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, ReferenceLayer):
            return
        layer.image_path = image_path
        layer.x_in = x_in
        layer.y_in = y_in
        layer.width_in = max(1.0, width_in)
        layer.height_in = max(1.0, height_in)
        layer.rotation_deg = rotation_deg % 360.0
        self._mark_modified_and_redraw()

    def fit_reference_layer_to_canvas(self, layer_id: str) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, ReferenceLayer):
            return
        w_in, h_in = self._document.width_in, self._document.height_in
        x_in, y_in = 0.0, 0.0
        pixmap = load_swatch_pixmap(layer.image_path)
        if pixmap is not None and pixmap.width() > 0 and pixmap.height() > 0:
            scale = min(w_in / float(pixmap.width()), h_in / float(pixmap.height()))
            w_in = pixmap.width() * scale
            h_in = pixmap.height() * scale
            x_in = (self._document.width_in - w_in) / 2.0
            y_in = (self._document.height_in - h_in) / 2.0
        layer.x_in = x_in
        layer.y_in = y_in
        layer.width_in = max(1.0, w_in)
        layer.height_in = max(1.0, h_in)
        layer.rotation_deg = 0.0
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()

    def delete_layer(self, layer_id: str) -> bool:
        if len(self._document.layers) <= 1:
            return False
        target_index = next(
            (i for i, layer in enumerate(self._document.layers) if layer.id == layer_id),
            None,
        )
        if target_index is None:
            return False

        self._document.layers.pop(target_index)
        sync_document_layout(self._document)
        if self.canvas.active_layer_id == layer_id:
            next_index = min(target_index, len(self._document.layers) - 1)
            self.canvas.set_active_layer(self._document.layers[next_index].id)

        self._mark_modified_and_redraw()
        self._refresh_layers_panel()
        return True

    def set_quilt_size(self, width_in: float, height_in: float) -> None:
        """Update the quilt's max dimensions and reflow all constrained borders and grids."""
        new_w = max(1.0, float(width_in))
        new_h = max(1.0, float(height_in))
        if (
            abs(self._document.width_in - new_w) < 1e-6
            and abs(self._document.height_in - new_h) < 1e-6
        ):
            return
        self._document.width_in = new_w
        self._document.height_in = new_h
        sync_document_layout(self._document)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()

    def select_active_layer(self, layer_id: str) -> None:
        self._document.get_layer(layer_id)  # validate existence
        self.canvas.set_active_layer(layer_id)
        if self.layers_panel.selected_layer_id() != layer_id:
            self.layers_panel.select_layer(layer_id)
        self._refresh_properties_panel()

    def set_layer_visible(self, layer_id: str, visible: bool) -> None:
        layer = self._document.get_layer(layer_id)
        if layer.visible == visible:
            return
        layer.visible = visible
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()

    def set_layer_locked(self, layer_id: str, locked: bool) -> None:
        layer = self._document.get_layer(layer_id)
        if layer.locked == locked:
            return
        layer.locked = locked
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()

    def set_layer_opacity(self, layer_id: str, opacity: float) -> None:
        clamped = max(0.0, min(1.0, float(opacity)))
        layer = self._document.get_layer(layer_id)
        if abs(layer.opacity - clamped) < 1e-6:
            return
        layer.opacity = clamped
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()

    def update_grid_layer_spec(self, layer_id: str, spec: GridSpec) -> None:
        """Apply live GridSpec edits from the Properties pane."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, GridLayer):
            return
        if spec.sashing_width_in > 0.0 and spec.sashing_fabric_id is None:
            default_sash = self.palette.secondary_fabric() or self.palette.selected_fabric()
            if default_sash is not None:
                spec.sashing_fabric_id = self._ensure_document_fabric_key(default_sash)
        if spec.sashing_cornerstones and spec.sashing_cornerstone_fabric_id is None:
            default_cs = self.palette.selected_fabric() or self.palette.secondary_fabric()
            if default_cs is not None:
                spec.sashing_cornerstone_fabric_id = self._ensure_document_fabric_key(default_cs)
        if layer.grid_spec == spec:
            return
        layer.grid_spec = spec
        if spec.fit_to_canvas:
            sync_document_layout(self._document)
        self._mark_modified_and_redraw("Update Grid")
        self._refresh_layers_panel()
        self._refresh_properties_panel()

    def apply_sashing_fabric(self, layer_id: str, part: str, fabric: Fabric) -> None:
        """Apply a fabric to sashing strips or sashing cornerstones on a GridLayer."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, GridLayer) or layer.locked:
            return
        fab_key = self._ensure_document_fabric_key(fabric)
        spec = layer.grid_spec
        if part == "cornerstone":
            if spec.sashing_cornerstone_fabric_id == fab_key:
                return
            spec.sashing_cornerstone_fabric_id = fab_key
        else:
            if spec.sashing_fabric_id == fab_key:
                return
            spec.sashing_fabric_id = fab_key
        self._mark_modified_and_redraw("Recolor Sashing")
        self._refresh_properties_panel()

    def update_border_layer_spec(self, layer_id: str, spec: BorderSpec) -> None:
        """Apply live BorderSpec edits from the Properties pane."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return

        # Populate default cornerstone/pieced slot fabrics when switching modes live
        if spec.corner_style == "cornerstone" and not spec.cornerstone_fabrics:
            sec = self.palette.secondary_fabric() or self.palette.selected_fabric()
            if sec is not None:
                sec_key = self._ensure_document_fabric_key(sec)
                spec.cornerstone_fabrics = {c: sec_key for c in BORDER_CORNERS}
        if spec.fill_mode == "pieced":
            if 1 not in spec.pieced_slot_fabrics:
                edge_key = next(iter(spec.edge_fabrics.values()), None)
                if edge_key is not None:
                    spec.pieced_slot_fabrics[1] = edge_key
            if 2 not in spec.pieced_slot_fabrics:
                sec = self.palette.secondary_fabric() or self.palette.selected_fabric()
                if sec is not None:
                    spec.pieced_slot_fabrics[2] = self._ensure_document_fabric_key(sec)

        layer.border_spec = spec
        if spec.fit_to_canvas:
            sync_document_layout(self._document)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()

    def apply_border_fabric(self, layer_id: str, target_kind: str, fabric: Fabric) -> None:
        """Apply a fabric to all edges or cornerstones/alt-slots of a BorderLayer."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return
        fab_key = self._ensure_document_fabric_key(fabric)
        bspec = layer.border_spec
        if target_kind == "edge":
            bspec.edge_fabrics = {e: fab_key for e in BORDER_EDGES}
            if bspec.fill_mode == "pieced":
                bspec.pieced_slot_fabrics[1] = fab_key
        else:
            if bspec.corner_style == "cornerstone":
                bspec.cornerstone_fabrics = {c: fab_key for c in BORDER_CORNERS}
            if bspec.fill_mode == "pieced":
                bspec.pieced_slot_fabrics[2] = fab_key
        self._mark_modified_and_redraw()

    def set_border_pieced_block(self, layer_id: str, block: Block | None) -> None:
        """Change a pieced BorderLayer's repeating unit between Piano Keys and a Block."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return
        if block is None:
            layer.border_spec.pieced_block_key = None
        else:
            blk_key = self._ensure_document_block_key(block)
            layer.border_spec.pieced_block_key = blk_key
            layer.border_spec.pieced_slot_fabrics = self._default_slot_fabrics(
                block, layer.border_spec.pieced_slot_fabrics
            )
        self._mark_modified_and_redraw()

    def fit_grid_units_to_inner_body(self, layer_id: str) -> bool:
        """Adjust cols/rows or piece size so whole units fit cleanly inside the inner body."""
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return False
        if not isinstance(layer, GridLayer) or layer.locked:
            return False
        spec = layer.grid_spec
        if spec.grid_type == "modular":
            return False

        body = sync_document_layout(self._document)
        body_w = (
            body.width if spec.fit_to_canvas else (spec.clip_width_in or self._document.width_in)
        )
        body_h = (
            body.height if spec.fit_to_canvas else (spec.clip_height_in or self._document.height_in)
        )
        gtype = spec.grid_type

        if gtype == "square":
            target = max(1.0, (spec.cell_width_in + spec.cell_height_in) * 0.5)
            s = max(0.0, spec.sashing_width_in)
            best_pair: tuple[int, int] | None = None
            best_score = float("inf")
            base_cols = max(1, min(50, int(round(body_w / target))))
            for c in range(max(1, base_cols - 3), min(50, base_cols + 4)):
                v_gaps = (c + 1) if spec.sashing_outer_edges else max(0, c - 1)
                cw = (body_w - v_gaps * s) / c
                if cw < 0.5:
                    continue
                ideal_r = max(1, min(50, int(round(body_h / max(0.5, cw + s)))))
                for r in range(max(1, ideal_r - 2), min(50, ideal_r + 3)):
                    h_gaps = (r + 1) if spec.sashing_outer_edges else max(0, r - 1)
                    ch = (body_h - h_gaps * s) / r
                    if ch < 0.5:
                        continue
                    aspect_err = abs(cw - ch) / max(cw, ch)
                    size_drift = abs(cw - target) / target
                    score = aspect_err * 4.0 + size_drift * 0.35
                    if score < best_score:
                        best_score = score
                        best_pair = (c, r)
            if best_pair is None:
                return False
            spec.cols, spec.rows = best_pair
            if spec.fit_to_canvas:
                sync_document_layout(self._document)
            else:
                v_gaps = (spec.cols + 1) if spec.sashing_outer_edges else max(0, spec.cols - 1)
                h_gaps = (spec.rows + 1) if spec.sashing_outer_edges else max(0, spec.rows - 1)
                spec.cell_width_in = max(0.5, round((body_w - v_gaps * s) / spec.cols, 2))
                spec.cell_height_in = max(0.5, round((body_h - h_gaps * s) / spec.rows, 2))
            self._mark_modified_and_redraw("Fit Whole Square Units Inside Borders")
            self._refresh_properties_panel()
            self.statusBar().showMessage(
                f'Fitted {spec.cols} × {spec.rows} square-proportioned blocks '
                f'({spec.cell_width_in:.2f}" × {spec.cell_height_in:.2f}") inside quilt body',
                5000,
            )
            return True

        # Tessellation grids: snap cell_width_in so an exact integer count spans the primary axis
        primary_span = body_w
        if (gtype == "hex" and spec.orientation == "flat") or (
            gtype == "triangle" and spec.orientation == "vertical"
        ):
            primary_span = body_h
        count = max(1, int(round(primary_span / max(0.5, spec.cell_width_in))))
        new_w = max(0.5, min(48.0, round(primary_span / count, 2)))
        old_w = spec.cell_width_in
        spec.cell_width_in = new_w
        if gtype == "triangle":
            expected_old_h = old_w * math.sqrt(3.0) / 2.0
            if abs(spec.cell_height_in - expected_old_h) <= 0.15:
                spec.cell_height_in = max(0.5, min(48.0, round(new_w * math.sqrt(3.0) / 2.0, 2)))
            else:
                sec_span = body_w if spec.orientation == "vertical" else body_h
                sec_count = max(1, int(round(sec_span / max(0.5, spec.cell_height_in))))
                spec.cell_height_in = max(0.5, min(48.0, round(sec_span / sec_count, 2)))
        elif gtype == "diamond":
            expected_old_h = old_w * math.sqrt(3.0)
            if abs(spec.cell_height_in - expected_old_h) <= 0.15:
                spec.cell_height_in = max(0.5, min(48.0, round(new_w * math.sqrt(3.0), 2)))
            else:
                sec_count = max(1, int(round(body_h / max(0.5, spec.cell_height_in))))
                spec.cell_height_in = max(0.5, min(48.0, round(body_h / sec_count, 2)))
        elif gtype == "tumbler":
            sec_count = max(1, int(round(body_h / max(0.5, spec.cell_height_in))))
            spec.cell_height_in = max(0.5, min(48.0, round(body_h / sec_count, 2)))
        else:
            spec.cell_height_in = new_w

        if spec.fit_to_canvas:
            sync_document_layout(self._document)
        self._mark_modified_and_redraw("Fit Whole Units Inside Borders")
        self._refresh_properties_panel()
        self.statusBar().showMessage(
            f'Fitted {count} whole units across inner body (piece width {new_w:.2f}")',
            5000,
        )
        return True

    def fit_quilt_bounds_to_layers(self) -> None:
        """Shift all layers to origin (0, 0) and resize quilt canvas to fit all layers."""
        bounds = document_content_bounds_in(self._document)
        shift_document_layers(self._document, -bounds.x, -bounds.y)
        self._document.width_in = max(1.0, bounds.width)
        self._document.height_in = max(1.0, bounds.height)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()
        self.canvas.fit_quilt_in_view()

    def wrap_border_around_lower_layers(self, layer_id: str) -> None:
        """Recompute a BorderLayer's inner_bounds_in to wrap all layers beneath it."""
        target = self._document.get_layer(layer_id)
        if not isinstance(target, BorderLayer):
            return
        lower_bounds: list[RectBounds] = []
        for layer in self._document.layers:
            if layer.id == layer_id:
                break
            if isinstance(layer, GridLayer):
                lower_bounds.append(grid_bounds_in(layer.grid_spec))
            elif isinstance(layer, BorderLayer):
                lower_bounds.append(layer.border_spec.outer_bounds_in())
        if not lower_bounds:
            return
        min_x = min(b.x for b in lower_bounds)
        min_y = min(b.y for b in lower_bounds)
        max_x = max(b.x + b.width for b in lower_bounds)
        max_y = max(b.y + b.height for b in lower_bounds)
        target.border_spec.inner_bounds_in = RectBounds(
            x=min_x, y=min_y, width=max_x - min_x, height=max_y - min_y
        )
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()

    def _solid_square_block(self) -> Block:
        solid = self._library_repo.get_block_by_name("Solid Square")
        if solid is not None:
            return solid
        return Block(
            name="Solid Square",
            patches=[
                Patch(
                    patch_index=0,
                    points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                    color_slot=1,
                )
            ],
            is_builtin=True,
        )

    def _paint_fabric_cell(
        self,
        layer: GridLayer,
        cell_key: str,
        *,
        record_history: bool = True,
    ) -> bool:
        fabric = self.palette.selected_fabric()
        if fabric is None:
            return False
        fabric_key = self._ensure_document_fabric_key(fabric)
        solid_key = self._ensure_document_block_key(self._solid_square_block())
        existing = layer.cells.get(cell_key)
        if (
            existing is not None
            and existing.block_key == solid_key
            and existing.slot_fabrics == {1: fabric_key}
            and not existing.patch_overrides
        ):
            return False
        layer.cells[cell_key] = CellPlacement(
            block_key=solid_key,
            rotation_deg=0,
            flip_h=False,
            flip_v=False,
            slot_fabrics={1: fabric_key},
            patch_overrides={},
        )
        self._mark_modified_and_redraw("Paint Fabric", record_history=record_history)
        return True

    def fill_empty_cells_on_active_layer(self) -> int:
        """Fill empty cells with the selected block (block grids) or fabric (tessellation grids)."""
        layer = self.canvas.active_grid_layer()
        if layer is None or layer.locked or not layer.visible:
            return 0
        grid_type = layer.grid_spec.grid_type
        poly_match = self._active_block_matches_polygon_grid(layer)
        fabric_only = is_fabric_only_grid(grid_type) and poly_match is None
        is_wedding_ring = grid_type == "wedding_ring"
        is_alt_specialty = grid_type in ("clamshell", "apple_core", "tumbler")

        if fabric_only:
            block = self._solid_square_block()
            rot, fh, fv = 0, False, False
        else:
            sel_block = self.palette.selected_block()
            if sel_block is None:
                return 0
            block = sel_block
            rot = self.tool_options.placement_rotation_deg()
            fh = self.tool_options.placement_flip_h()
            fv = self.tool_options.placement_flip_v()

        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        block_key = self._ensure_document_block_key(block)

        wr_bg_key: str | None = None
        wr_corner_key: str | None = None
        wr_arc_keys: list[str] = []
        alt_fab_keys: list[str] = []
        primary_fab_key: str | None = None
        if fabric_only:
            prim = self.palette.selected_fabric()
            if prim is not None:
                primary_fab_key = self._ensure_document_fabric_key(prim)
        if is_alt_specialty:
            prim = self.palette.selected_fabric()
            sec = self.palette.secondary_fabric()
            all_fabs = self.palette.all_fabrics()
            chosen: list[Fabric] = []
            for f in (prim, sec, *all_fabs[:4]):
                if f is not None and all(c.name != f.name for c in chosen):
                    chosen.append(f)
                if len(chosen) >= (3 if grid_type == "clamshell" else 2):
                    break
            alt_fab_keys = [self._ensure_document_fabric_key(f) for f in chosen]
        if is_wedding_ring:
            prim = self.palette.selected_fabric()
            sec = self.palette.secondary_fabric() or prim
            all_fabs = self.palette.all_fabrics()
            wr_bg_key = self._ensure_document_fabric_key(sec) if sec is not None else None
            wr_corner_key = (
                self._ensure_document_fabric_key(prim) if prim is not None else wr_bg_key
            )
            ring_candidates = [
                f for f in all_fabs[:6] if sec is None or f.name != sec.name
            ]
            if not ring_candidates and prim is not None:
                ring_candidates = [prim]
            wr_arc_keys = [self._ensure_document_fabric_key(f) for f in ring_candidates]

        filled = 0
        for cell_key in geom.all_cell_keys():
            if cell_key not in layer.cells:
                if is_wedding_ring and wr_bg_key is not None and wr_arc_keys:
                    if cell_key.startswith(("c:", "mh:", "mv:")):
                        slots = {1: wr_bg_key}
                    elif cell_key.startswith("x:"):
                        slots = {1: wr_corner_key or wr_arc_keys[0]}
                    else:
                        wedge_idx = int(cell_key.rsplit(":", 1)[-1]) if ":" in cell_key else 0
                        slots = {1: wr_arc_keys[wedge_idx % len(wr_arc_keys)]}
                elif is_alt_specialty and alt_fab_keys:
                    parts = cell_key.split(",")
                    col_i = (
                        int(parts[0])
                        if len(parts) == 2 and parts[0].lstrip("-").isdigit()
                        else 0
                    )
                    row_i = (
                        int(parts[1])
                        if len(parts) == 2 and parts[1].lstrip("-").isdigit()
                        else 0
                    )
                    if grid_type == "clamshell":
                        slots = {1: alt_fab_keys[row_i % len(alt_fab_keys)]}
                    else:
                        slots = {1: alt_fab_keys[(col_i + row_i) % len(alt_fab_keys)]}
                elif fabric_only and primary_fab_key is not None:
                    slots = {1: primary_fab_key}
                else:
                    slots = self._default_slot_fabrics(block)
                layer.cells[cell_key] = CellPlacement(
                    block_key=block_key,
                    rotation_deg=rot,
                    flip_h=fh,
                    flip_v=fv,
                    slot_fabrics=slots,
                    patch_overrides={},
                )
                filled += 1
        if filled > 0:
            self._mark_modified_and_redraw("Fill Empty Cells")
        return filled

    def clear_all_cells_on_active_layer(self) -> int:
        """Remove all placed blocks from the active GridLayer."""
        layer = self.canvas.active_grid_layer()
        if layer is None or layer.locked or not layer.visible or not layer.cells:
            return 0
        count = len(layer.cells)
        layer.cells.clear()
        self._mark_modified_and_redraw()
        return count

    def rename_layer(self, layer_id: str, new_name: str) -> None:
        cleaned = new_name.strip()
        if not cleaned:
            return
        layer = self._document.get_layer(layer_id)
        if layer.name == cleaned:
            return
        layer.name = cleaned
        self._is_modified = True
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()
        self._refresh_layers_panel()

    def reorder_layers(self, ordered_layer_ids: list[str]) -> None:
        """Reorder document layers according to bottom-to-top layer IDs."""
        by_id = {layer.id: layer for layer in self._document.layers}
        if len(ordered_layer_ids) != len(by_id) or set(ordered_layer_ids) != set(by_id):
            return
        if [layer.id for layer in self._document.layers] == ordered_layer_ids:
            return
        self._document.layers = [by_id[layer_id] for layer_id in ordered_layer_ids]
        sync_document_layout(self._document)
        self._mark_modified_and_redraw()
        self._refresh_layers_panel()

    # ------------------------------------------------------------------
    # Canvas interactions
    # ------------------------------------------------------------------

    def _on_cell_drag_painted(self, cell_key: str) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or not layer.visible or layer.locked:
            return
        if not is_fabric_only_grid(layer.grid_spec.grid_type):
            return
        if self._paint_fabric_cell(layer, cell_key, record_history=False):
            self._paint_stroke_dirty = True

    def _on_paint_stroke_finished(self) -> None:
        if self._paint_stroke_dirty:
            self._paint_stroke_dirty = False
            self._mark_modified("Paint Fabric", record_history=True)

    def _on_cell_clicked(
        self,
        cell_key: str,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            return
        if not layer.visible:
            self.statusBar().showMessage("Active layer is hidden.", 2000)
            return
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return

        tool = self.canvas.active_tool
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        poly_match = self._active_block_matches_polygon_grid(layer)
        fabric_only = is_fabric_only_grid(layer.grid_spec.grid_type) and poly_match is None

        if tool == CanvasTool.PLACE_BLOCK:
            if fabric_only:
                if button == Qt.MouseButton.LeftButton:
                    self._paint_fabric_cell(layer, cell_key, record_history=True)
                return
            if button == Qt.MouseButton.RightButton:
                self._rotate_cell(cell_key, ccw=shift_held)
                return
            if button == Qt.MouseButton.LeftButton:
                self._place_or_rotate_cell(cell_key, ccw=shift_held)
                return

        if self._is_recolor_click(tool, button) and fabric_only:
            if cell_key not in layer.cells:
                self._paint_fabric_cell(layer, cell_key, record_history=True)
            return

        if tool == CanvasTool.ROTATE:
            existing_cell = layer.cells.get(cell_key)
            existing_blk = (
                self._document.blocks.get(existing_cell.block_key)
                if existing_cell is not None
                else None
            )
            has_pieced_poly = existing_blk is not None and existing_blk.is_polygon_block
            if fabric_only and not has_pieced_poly:
                self.statusBar().showMessage(
                    "Select a matching polygon block to piece and rotate tessellation cells.",
                    2500,
                )
                return
            if button == Qt.MouseButton.LeftButton:
                click_action = self.tool_options.rotate_click_action()
                if click_action == RotateClickAction.ROTATE_CW:
                    self._rotate_cell(cell_key, ccw=shift_held)
                elif click_action == RotateClickAction.ROTATE_CCW:
                    self._rotate_cell(cell_key, ccw=not shift_held)
                elif click_action == RotateClickAction.FLIP_H:
                    self._flip_cell(cell_key, vertical=shift_held)
                elif click_action == RotateClickAction.FLIP_V:
                    self._flip_cell(cell_key, vertical=not shift_held)
            elif button == Qt.MouseButton.RightButton:
                self._flip_cell(cell_key, vertical=shift_held)
            return

        if tool == CanvasTool.CLEAR_CELL and button == Qt.MouseButton.LeftButton:
            targets = [cell_key]
            if (
                self.tool_options.symmetry_paint_enabled()
                and layer.grid_spec.grid_type == "square"
            ):
                targets = [
                    k
                    for k, *_ in symmetric_cell_transforms(
                        layer.grid_spec.cols, layer.grid_spec.rows, cell_key
                    )
                ]
            removed = False
            for tk in targets:
                if tk in layer.cells:
                    del layer.cells[tk]
                    removed = True
            if removed:
                self._mark_modified_and_redraw("Clear Cell")

    def _place_or_rotate_cell(self, cell_key: str, *, ccw: bool = False) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            return
        poly_match = self._active_block_matches_polygon_grid(layer)
        if is_fabric_only_grid(layer.grid_spec.grid_type) and poly_match is None:
            self._paint_fabric_cell(layer, cell_key, record_history=True)
            return
        block = poly_match if poly_match is not None else self.palette.selected_block()
        if block is None:
            return

        block_key = self._ensure_document_block_key(block)
        existing = layer.cells.get(cell_key)
        if existing is not None and existing.block_key == block_key:
            cell_w = layer.grid_spec.cell_width_in
            cell_h = layer.grid_spec.cell_height_in
            rect_cell_matches_block = (
                block.is_rectangular
                and abs(cell_w - cell_h) > 1e-3
                and abs((cell_w / max(1e-6, cell_h)) - block.aspect_ratio) < 0.15
            )
            if block.geometry_family == "hex":
                step = -60 if ccw else 60
            elif block.geometry_family == "triangle":
                step = -120 if ccw else 120
            elif block.geometry_family == "diamond":
                step = 180
            else:
                step = 180 if (rect_cell_matches_block and not ccw) else (-90 if ccw else 90)
            new_rot = (existing.rotation_deg + step) % 360
            new_fh = existing.flip_h
            new_fv = existing.flip_v
            slot_fabrics = dict(existing.slot_fabrics)
            overrides = dict(existing.patch_overrides)
            action_label = "Rotate Block"
        else:
            existing_slots = existing.slot_fabrics if existing is not None else None
            slot_fabrics = self._default_slot_fabrics(block, existing_slots)
            new_rot = self.tool_options.placement_rotation_deg()
            new_fh = self.tool_options.placement_flip_h()
            new_fv = self.tool_options.placement_flip_v()
            overrides = {}
            action_label = f"Place {block.name}"

        if (
            self.tool_options.symmetry_paint_enabled()
            and layer.grid_spec.grid_type == "square"
        ):
            sym_targets = symmetric_cell_transforms(
                layer.grid_spec.cols,
                layer.grid_spec.rows,
                cell_key,
                rotation_deg=new_rot,
                flip_h=new_fh,
                flip_v=new_fv,
            )
            for tk, r_deg, fh, fv in sym_targets:
                layer.cells[tk] = CellPlacement(
                    block_key=block_key,
                    rotation_deg=r_deg,
                    flip_h=fh,
                    flip_v=fv,
                    slot_fabrics=dict(slot_fabrics),
                    patch_overrides=dict(overrides),
                )
        else:
            layer.cells[cell_key] = CellPlacement(
                block_key=block_key,
                rotation_deg=new_rot,
                flip_h=new_fh,
                flip_v=new_fv,
                slot_fabrics=slot_fabrics,
                patch_overrides=overrides,
            )
        self._mark_modified_and_redraw(action_label)
        self._warn_if_below_block_min_size(
            block,
            layer.grid_spec.cell_width_in,
            layer.grid_spec.cell_height_in,
            rotation_deg=new_rot,
            check_aspect=(layer.grid_spec.grid_type == "square"),
        )

    def _warn_if_below_block_min_size(
        self,
        block: Block,
        width_in: float,
        height_in: float,
        *,
        rotation_deg: float = 0.0,
        check_aspect: bool = False,
    ) -> None:
        eff_min = block.effective_min_size_in()
        rot_swapped = round(rotation_deg / 90.0) % 2 == 1
        eff_w, eff_h = (height_in, width_in) if rot_swapped else (width_in, height_in)
        if eff_min is not None:
            min_w, min_h = eff_min
            if eff_w + 1e-4 < min_w or eff_h + 1e-4 < min_h:
                smallest = block.smallest_piece_at_rect_in(eff_w, eff_h)
                min_lbl = f'{min_w:g}"' if abs(min_w - min_h) < 1e-4 else f'{min_w:g}" × {min_h:g}"'
                self.statusBar().showMessage(
                    f'Note: {block.name} at {width_in:.1f}" × {height_in:.1f}" is below its '
                    f'{min_lbl} recommended min (smallest piece ≈ {smallest:.2f}")',
                    5000,
                )
                return
        if check_aspect and block.is_rectangular and width_in > 0 and height_in > 0:
            cell_ratio = eff_w / eff_h
            blk_ratio = block.aspect_ratio
            distortion = max(cell_ratio / blk_ratio, blk_ratio / cell_ratio)
            if distortion > 1.25:
                eff_sugg = block.effective_suggested_size_in()
                sugg_hint = (
                    f' (e.g. {eff_sugg[0]:g}" × {eff_sugg[1]:g}")'
                    if eff_sugg is not None
                    else ""
                )
                ratio_lbl = block.aspect_label()
                self.statusBar().showMessage(
                    f"Tip: {block.name} ({ratio_lbl}) fits best in {ratio_lbl} "
                    f"cells{sugg_hint} or on a Modular grid",
                    5000,
                )

    def _rotate_cell(self, cell_key: str, *, ccw: bool = False) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or cell_key not in layer.cells:
            return
        base = layer.cells[cell_key]
        blk = self._document.blocks.get(base.block_key)
        cell_w = layer.grid_spec.cell_width_in
        cell_h = layer.grid_spec.cell_height_in
        rect_cell_matches_block = (
            blk is not None
            and blk.is_rectangular
            and abs(cell_w - cell_h) > 1e-3
            and abs((cell_w / max(1e-6, cell_h)) - blk.aspect_ratio) < 0.15
        )
        if blk is not None and blk.geometry_family == "hex":
            step = -60 if ccw else 60
        elif blk is not None and blk.geometry_family == "triangle":
            step = -120 if ccw else 120
        elif blk is not None and blk.geometry_family == "diamond":
            step = 180
        else:
            step = 180 if (rect_cell_matches_block and not ccw) else (-90 if ccw else 90)
        base.rotation_deg = (base.rotation_deg + step) % 360
        if (
            self.tool_options.symmetry_paint_enabled()
            and layer.grid_spec.grid_type == "square"
        ):
            for tk, r_deg, fh, fv in symmetric_cell_transforms(
                layer.grid_spec.cols,
                layer.grid_spec.rows,
                cell_key,
                rotation_deg=base.rotation_deg,
                flip_h=base.flip_h,
                flip_v=base.flip_v,
            ):
                if tk != cell_key and tk in layer.cells:
                    layer.cells[tk].rotation_deg = r_deg
                    layer.cells[tk].flip_h = fh
                    layer.cells[tk].flip_v = fv
        self._mark_modified_and_redraw("Rotate Block")

    def _flip_cell(self, cell_key: str, *, vertical: bool = False) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or cell_key not in layer.cells:
            return
        cell = layer.cells[cell_key]
        if vertical:
            cell.flip_v = not cell.flip_v
        else:
            cell.flip_h = not cell.flip_h
        self._mark_modified_and_redraw("Flip Block")

    @staticmethod
    def _is_recolor_click(tool: CanvasTool, button: Qt.MouseButton) -> bool:
        return (tool == CanvasTool.RECOLOR and button == Qt.MouseButton.LeftButton) or (
            tool == CanvasTool.EYEDROPPER and button == Qt.MouseButton.RightButton
        )

    def _on_patch_clicked(
        self,
        layer_id: str,
        cell_key: str,
        patch_index: int,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        tool = self.canvas.active_tool
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if (
            (
                tool == CanvasTool.SELECT_CELLS
                and button == Qt.MouseButton.RightButton
            )
            or (
                tool == CanvasTool.RECOLOR
                and button == Qt.MouseButton.RightButton
                and shift_held
            )
            or (
                tool == CanvasTool.RECOLOR
                and button == Qt.MouseButton.LeftButton
                and self.tool_options.fussy_cut_mode_enabled()
            )
        ):
            self.open_fussy_cut_for_grid_patch(layer_id, cell_key, patch_index)
            return

        if not self._is_recolor_click(tool, button):
            return

        fabric = self.palette.selected_fabric()
        if fabric is None:
            return

        fabric_key = self._ensure_document_fabric_key(fabric)
        result = recolor(
            self._document,
            GridPatchTarget(layer_id=layer_id, cell_key=cell_key, patch_index=patch_index),
            fabric_key,
            self._recolor_scope,
        )
        if result.changed_count > 0:
            self._mark_modified_and_redraw()
        elif result.skipped_locked_layer_ids:
            self.statusBar().showMessage("Target layer is locked.", 2000)

    def _on_sashing_clicked(
        self,
        layer_id: str,
        part: str,
        button: Qt.MouseButton,
        _modifiers: Qt.KeyboardModifiers,
    ) -> None:
        if not self._is_recolor_click(self.canvas.active_tool, button):
            return
        fabric = self.palette.selected_fabric()
        if fabric is None:
            return
        fabric_key = self._ensure_document_fabric_key(fabric)
        target = GridSashingTarget(layer_id=layer_id, part=part)  # type: ignore[arg-type]
        result = recolor(self._document, target, fabric_key, self._recolor_scope)
        if result.changed_count > 0:
            self._mark_modified_and_redraw("Recolor Sashing")
            self._refresh_properties_panel()
        elif result.skipped_locked_layer_ids:
            self.statusBar().showMessage("Target layer is locked.", 2000)

    def _on_border_clicked(
        self,
        layer_id: str,
        region_kind: str,
        region_name: str,
        color_slot: object,
        button: Qt.MouseButton,
        _modifiers: Qt.KeyboardModifiers,
    ) -> None:
        if not self._is_recolor_click(self.canvas.active_tool, button):
            return

        fabric = self.palette.selected_fabric()
        if fabric is None:
            return
        fabric_key = self._ensure_document_fabric_key(fabric)

        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return
        if layer.locked and self._recolor_scope != RecolorScope.ALL_LAYERS:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return

        # Pieced border slot recoloring
        if layer.border_spec.fill_mode == "pieced" and isinstance(color_slot, int):
            old_fab = layer.border_spec.pieced_slot_fabrics.get(
                color_slot,
                layer.border_spec.edge_fabrics.get(region_name),
            )
            if self._recolor_scope in (RecolorScope.PATCH, RecolorScope.BLOCK):
                if layer.border_spec.pieced_slot_fabrics.get(color_slot) != fabric_key:
                    layer.border_spec.pieced_slot_fabrics[color_slot] = fabric_key
                    self._mark_modified_and_redraw()
                return
            if old_fab is not None:
                if self._recolor_scope == RecolorScope.LAYER:
                    res = swap_fabric_in_layer(layer, old_fab, fabric_key)
                else:
                    res = swap_fabric_in_document(self._document, old_fab, fabric_key)
                if res.changed_count > 0:
                    self._mark_modified_and_redraw()
            return

        target: BorderEdgeTarget | BorderCornerstoneTarget
        if region_kind == "cornerstone":
            target = BorderCornerstoneTarget(layer_id=layer_id, corner=region_name)  # type: ignore[arg-type]
        else:
            target = BorderEdgeTarget(layer_id=layer_id, edge=region_name)  # type: ignore[arg-type]

        result = recolor(self._document, target, fabric_key, self._recolor_scope)
        if result.changed_count > 0:
            self._mark_modified_and_redraw()
        elif result.skipped_locked_layer_ids:
            self.statusBar().showMessage("Target layer is locked.", 2000)

    def place_modular_block(
        self,
        x_in: float,
        y_in: float,
        *,
        width_in: float | None = None,
        height_in: float | None = None,
        rotation_deg: float | None = None,
        flip_h: bool | None = None,
        flip_v: bool | None = None,
    ) -> FloatingBlock | None:
        """Place a block of arbitrary size onto an active Modular GridLayer with optional snap."""
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type):
            return None
        if not layer.visible:
            self.statusBar().showMessage("Active layer is hidden.", 2000)
            return None
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return None
        block = self.palette.selected_block()
        if block is None:
            return None

        default_w, default_h = self.tool_options.modular_block_size_in()
        bw = max(1.0, float(width_in if width_in is not None else default_w))
        bh = max(1.0, float(height_in if height_in is not None else default_h))
        rot = float(
            rotation_deg
            if rotation_deg is not None
            else self.tool_options.placement_rotation_deg()
        )
        fh = self.tool_options.placement_flip_h() if flip_h is None else flip_h
        fv = self.tool_options.placement_flip_v() if flip_v is None else flip_v

        bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        rot_swapped = round(rot / 90.0) % 2 == 1
        snap_w, snap_h = (bh, bw) if rot_swapped else (bw, bh)
        cx, cy, _guides = snap_modular_block_position(
            x_in,
            y_in,
            snap_w,
            snap_h,
            layer.modular_blocks,
            bounds=bounds,
            snap_enabled=layer.grid_spec.snap_blocks_together,
            snap_increment_in=layer.grid_spec.snap_increment_in,
        )

        block_key = self._ensure_document_block_key(block)
        slot_fabrics = self._default_slot_fabrics(block)
        taken = {b.id for b in layer.modular_blocks}
        idx = len(layer.modular_blocks) + 1
        while f"mblk_{idx}" in taken:
            idx += 1

        fb = FloatingBlock(
            id=f"mblk_{idx}",
            block_key=block_key,
            name=block.name,
            x_in=cx,
            y_in=cy,
            width_in=bw,
            height_in=bh,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
            slot_fabrics=slot_fabrics,
        )
        layer.modular_blocks.append(fb)
        self._mark_modified_and_redraw(f"Place {block.name}")
        self._warn_if_below_block_min_size(block, bw, bh)
        return fb

    def _on_canvas_point_clicked(
        self,
        x_in: float,
        y_in: float,
        button: Qt.MouseButton,
        _modifiers: Qt.KeyboardModifiers,
    ) -> None:
        if (
            self.canvas.active_tool == CanvasTool.PLACE_BLOCK
            and button == Qt.MouseButton.LeftButton
        ):
            active_grid = self.canvas.active_grid_layer()
            if active_grid is not None and is_modular_grid(active_grid.grid_spec.grid_type):
                self.place_modular_block(x_in, y_in)
            return
        if self.canvas.active_tool != CanvasTool.DRAW_FREEFORM:
            return
        if button != Qt.MouseButton.LeftButton:
            return
        mode = self.tool_options.freeform_draw_mode()
        if mode == FreeformDrawMode.STAMP_APPLIQUE:
            self.stamp_applique_shape(
                x_in,
                y_in,
                self.tool_options.freeform_applique_shape(),
                size_in=self.tool_options.freeform_size_in(),
                rotation_deg=self.tool_options.freeform_rotation_deg(),
            )
        elif mode == FreeformDrawMode.FLOATING_BLOCK:
            self.place_floating_block(
                x_in,
                y_in,
                size_in=self.tool_options.freeform_size_in(),
                rotation_deg=self.tool_options.freeform_rotation_deg(),
            )

    def _on_freeform_polygon_finished(self, points: list[Point]) -> None:
        if len(points) >= 3:
            self.add_freeform_polygon(points, name="Traced Shape")

    def _on_freeform_item_clicked(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        patch_index: object,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        layer = self._document.get_layer(layer_id)
        is_mod = isinstance(layer, GridLayer) and item_kind == "block"
        if not isinstance(layer, FreeformLayer) and not is_mod:
            return
        tool = self.canvas.active_tool
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)

        if (
            (
                tool == CanvasTool.SELECT_CELLS
                and button == Qt.MouseButton.RightButton
            )
            or (
                tool == CanvasTool.RECOLOR
                and button == Qt.MouseButton.RightButton
                and shift_held
            )
            or (
                tool == CanvasTool.RECOLOR
                and button == Qt.MouseButton.LeftButton
                and self.tool_options.fussy_cut_mode_enabled()
            )
        ):
            if item_kind == "polygon":
                self.open_fussy_cut_for_freeform_polygon(layer_id, item_id)
            elif isinstance(patch_index, int):
                self.open_fussy_cut_for_floating_patch(layer_id, item_id, patch_index)
            return

        if self._is_recolor_click(tool, button):
            fabric = self.palette.selected_fabric()
            if fabric is None:
                return
            fab_key = self._ensure_document_fabric_key(fabric)
            target: FreeformPolygonTarget | FloatingBlockPatchTarget
            if item_kind == "polygon":
                target = FreeformPolygonTarget(layer_id=layer_id, item_id=item_id)
            else:
                assert isinstance(patch_index, int)
                target = FloatingBlockPatchTarget(
                    layer_id=layer_id, item_id=item_id, patch_index=patch_index
                )
            res = recolor(self._document, target, fab_key, self._recolor_scope)
            if res.changed_count > 0:
                self._mark_modified_and_redraw()
            elif res.skipped_locked_layer_ids:
                self.statusBar().showMessage("Target layer is locked.", 2000)
            return

        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return

        if is_mod and tool == CanvasTool.PLACE_BLOCK and button == Qt.MouseButton.RightButton:
            assert isinstance(layer, GridLayer)
            fb = layer.get_modular_block(item_id)
            fb.rotation_deg = (fb.rotation_deg + 90.0) % 360.0
            self._mark_modified_and_redraw("Rotate Modular Block")
            return

        if tool == CanvasTool.ROTATE:
            if item_kind == "polygon" and isinstance(layer, FreeformLayer):
                poly = layer.get_polygon(item_id)
                step = -15.0 if shift_held else 15.0
                poly.rotation_deg = (poly.rotation_deg + step) % 360.0
                self._mark_modified_and_redraw()
                self._refresh_properties_panel()
            else:
                fb = (
                    layer.get_block(item_id)
                    if isinstance(layer, FreeformLayer)
                    else layer.get_modular_block(item_id)  # type: ignore[union-attr]
                )
                if button == Qt.MouseButton.RightButton:
                    if shift_held:
                        fb.flip_v = not fb.flip_v
                    else:
                        fb.flip_h = not fb.flip_h
                else:
                    inc = 90.0 if is_mod else 15.0
                    step = -inc if shift_held else inc
                    fb.rotation_deg = (fb.rotation_deg + step) % 360.0
                self._mark_modified_and_redraw()
                self._refresh_properties_panel()
            return

        if tool == CanvasTool.CLEAR_CELL and button == Qt.MouseButton.LeftButton:
            self.delete_freeform_item(layer_id, item_kind, item_id)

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
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()

    # ------------------------------------------------------------------
    # Status bar updates
    # ------------------------------------------------------------------

    def _on_cursor_moved(self, x_in: float, y_in: float, cell_key: str) -> None:
        units = self._document.display_units
        x_str = format_length(x_in, units, decimals=1 if units != "mm" else 0)
        y_str = format_length(y_in, units, decimals=1 if units != "mm" else 0)
        cell_part = f"  [{cell_key}]" if cell_key else ""
        self._coords_label.setText(f"{x_str} × {y_str}{cell_part}")

    def _on_zoom_changed(self, zoom: float) -> None:
        pct = round(zoom * 100.0)
        self._zoom_label.setText(f"{pct}%")
        self._syncing_zoom_slider = True
        try:
            self.zoom_slider.setValue(max(25, min(400, pct)))
        finally:
            self._syncing_zoom_slider = False

    def _on_zoom_slider_changed(self, value: int) -> None:
        if self._syncing_zoom_slider:
            return
        self.canvas.set_zoom(value / 100.0)

    # ------------------------------------------------------------------
    # Studio Theme, Workspaces, QSettings & Discoverability (Milestone 11)
    # ------------------------------------------------------------------

    def apply_theme(self, theme: ThemeName, *, save: bool = True) -> None:
        """Apply Light Studio or Dark Studio theme across window, icons, rulers, and canvas."""
        resolved: ThemeName = "dark" if theme == "dark" else "light"
        self._theme = resolved
        pal = get_studio_palette(resolved)
        self.setStyleSheet(build_studio_stylesheet(resolved))
        self.canvas.set_canvas_surround_color(pal.canvas_surround)
        self.canvas_container.set_theme(resolved)
        self._refresh_theme_icons(dark_mode=(resolved == "dark"))
        self.layers_panel.set_theme(resolved)
        self.palette.set_theme(resolved)
        self.history_panel.set_theme(resolved)
        self.tool_options.set_theme(resolved)
        self.properties_panel.set_theme(resolved)
        self.action_theme_light.setChecked(resolved == "light")
        self.action_theme_dark.setChecked(resolved == "dark")
        self.preferences.theme = resolved
        if save:
            self._settings.setValue("ui/theme", resolved)

    def _refresh_theme_icons(self, *, dark_mode: bool) -> None:
        """Re-render toolbar vector icons for crisp contrast on Light or Dark backgrounds."""
        for action in self.tool_action_group.actions():
            tool = action.data()
            if isinstance(tool, str) and tool:
                action.setIcon(render_tool_icon(tool, dark_mode=dark_mode))
        self.action_design_block.setIcon(render_tool_icon("design_block", dark_mode=dark_mode))
        self.action_add_border.setIcon(render_tool_icon("add_border", dark_mode=dark_mode))
        self.action_fussy_cut_mode.setIcon(render_tool_icon("fussy_cut", dark_mode=dark_mode))
        self.action_toggle_seams.setIcon(render_tool_icon("seams", dark_mode=dark_mode))
        self.action_toggle_grayscale.setIcon(render_tool_icon("grayscale", dark_mode=dark_mode))
        self.action_yardage.setIcon(render_tool_icon("yardage", dark_mode=dark_mode))
        self.action_undo.setIcon(render_ui_icon("undo", size=22, dark_mode=dark_mode))
        self.action_redo.setIcon(render_ui_icon("redo", size=22, dark_mode=dark_mode))
        self.action_zoom_in.setIcon(render_ui_icon("zoom_in", size=22, dark_mode=dark_mode))
        self.action_zoom_out.setIcon(render_ui_icon("zoom_out", size=22, dark_mode=dark_mode))
        self.action_fit_view.setIcon(render_ui_icon("zoom_fit", size=22, dark_mode=dark_mode))

    def apply_workspace(self, preset: str) -> None:
        """Switch between Design, Color & Value, and Canvas Focus workspaces."""
        if preset == "canvas_focus":
            if not self._canvas_focus_active:
                self.toggle_canvas_focus()
            return

        if self._canvas_focus_active:
            self._canvas_focus_active = False
            self.action_ws_canvas_focus.setChecked(False)

        self._workspace_preset = preset
        self.palette_dock.setVisible(True)
        self.layers_dock.setVisible(True)
        self.properties_dock.setVisible(True)
        self.tools_toolbar.setVisible(True)
        self.options_toolbar.setVisible(True)

        if preset == "color_value":
            self.action_toggle_grayscale.setChecked(True)
            self.action_toggle_grid.setChecked(False)
            self.statusBar().showMessage("Workspace: Color & Value Check", 2500)
        else:
            self._workspace_preset = "design"
            self.action_toggle_grayscale.setChecked(False)
            self.action_toggle_grid.setChecked(True)
            self.statusBar().showMessage("Workspace: Design", 2500)

        self._settings.setValue("ui/workspace", self._workspace_preset)

    def toggle_canvas_focus(self) -> None:
        """Toggle Canvas Focus mode (Tab) — hide or restore side docks around canvas."""
        docks = {
            "palette": self.palette_dock,
            "layers": self.layers_dock,
            "history": self.history_dock,
            "properties": self.properties_dock,
        }
        if not self._canvas_focus_active:
            self._pre_focus_dock_visibility = {
                key: dock.isVisible() for key, dock in docks.items()
            }
            for dock in docks.values():
                dock.setVisible(False)
            self._canvas_focus_active = True
            self.action_ws_canvas_focus.setChecked(True)
            self.statusBar().showMessage("Canvas Focus mode (press Tab to restore panels)", 2500)
        else:
            for key, dock in docks.items():
                dock.setVisible(self._pre_focus_dock_visibility.get(key, True))
            self._canvas_focus_active = False
            self.action_ws_canvas_focus.setChecked(False)
            self.statusBar().showMessage("Restored Studio panels", 2000)

    def _on_welcome_startup_toggled(self, checked: bool) -> None:
        self.preferences.show_welcome_on_startup = bool(checked)
        self._settings.setValue(
            "ui/show_welcome_on_startup", self.preferences.show_welcome_on_startup
        )

    def _on_autosave_toggled(self, checked: bool) -> None:
        self.preferences.autosave_enabled = bool(checked)
        self._settings.setValue("autosave/enabled", self.preferences.autosave_enabled)
        self._sync_autosave_timer()

    def _sync_autosave_timer(self) -> None:
        interval_ms = max(15, self.preferences.autosave_interval_sec) * 1000
        self._autosave_timer.setInterval(interval_ms)
        if self._owns_repo and self.preferences.autosave_enabled:
            if not self._autosave_timer.isActive():
                self._autosave_timer.start()
        else:
            self._autosave_timer.stop()

    def apply_preferences(self, prefs: StudioPreferences, *, save: bool = True) -> None:
        """Apply all StudioPreferences immediately across theme, canvas aids, and timers."""
        self.preferences = copy.deepcopy(prefs)
        self.apply_theme(prefs.theme, save=False)

        self.action_welcome_on_startup.blockSignals(True)
        self.action_welcome_on_startup.setChecked(prefs.show_welcome_on_startup)
        self.action_welcome_on_startup.blockSignals(False)

        self.action_autosave_enabled.blockSignals(True)
        self.action_autosave_enabled.setChecked(prefs.autosave_enabled)
        self.action_autosave_enabled.blockSignals(False)

        self.action_toggle_rulers.setChecked(prefs.show_rulers)
        self.action_toggle_grid.setChecked(prefs.show_grid_lines)
        self.action_toggle_seams.setChecked(prefs.show_seam_lines)
        self.action_toggle_snap_guides.setChecked(prefs.snap_guides_enabled)
        self.canvas.set_snap_guides_enabled(prefs.snap_guides_enabled)

        self.history._max_steps = max(20, prefs.undo_history_max_steps)
        if not self._is_modified and self._current_file is None:
            self.set_display_units(prefs.default_display_units, record_history=False)

        self._sync_autosave_timer()
        if save:
            self.preferences.save_to_qsettings(self._settings)

    def restore_studio_settings(self) -> None:
        """Restore persisted preferences and window/dock geometry via QSettings."""
        prefs = StudioPreferences.load_from_qsettings(self._settings)
        self.apply_preferences(prefs, save=False)

        geom = self._settings.value("window/geometry")
        if geom is not None:
            self.restoreGeometry(geom)  # type: ignore[arg-type]
        state = self._settings.value("window/state")
        if state is not None:
            self.restoreState(state)  # type: ignore[arg-type]

    def save_studio_settings(self) -> None:
        """Persist current preferences and window/dock layout via QSettings."""
        self.preferences.theme = self._theme
        self.preferences.show_rulers = self.canvas_container.rulers_visible
        self.preferences.show_grid_lines = self.canvas.show_grid_lines
        self.preferences.show_seam_lines = self.canvas.show_seam_lines
        self.preferences.snap_guides_enabled = self.canvas.snap_guides_enabled
        self.preferences.save_to_qsettings(self._settings)
        self._settings.setValue("ui/workspace", self._workspace_preset)
        self._settings.setValue("window/geometry", self.saveGeometry())
        self._settings.setValue("window/state", self.saveState())
        self._settings.sync()

    def show_settings(self) -> None:
        """Open the Settings / Preferences dialog."""
        dialog = SettingsDialog(
            self.preferences,
            library_path=self._library_repo.db_path,
            swatch_dir=self._swatch_store.root_dir,
            autosave_dir=self._autosave.recovery_file.parent,
            parent=self,
        )
        dialog.preferences_applied.connect(lambda p: self.apply_preferences(p, save=True))
        dialog.exec()

    def maybe_show_startup_welcome(self) -> bool:
        """Show the Welcome Screen on launch if enabled in preferences."""
        if not self.preferences.show_welcome_on_startup:
            return False
        self.show_start_screen()
        return True

    def show_start_screen(self) -> None:
        """Show the Studio Start Screen with standard quilt presets & recent files."""
        dialog = StartScreenDialog(
            recent_files=self._recent_files.list_existing(),
            show_on_startup=self.preferences.show_welcome_on_startup,
            default_seam_allowance_in=self.preferences.default_seam_allowance_in,
            default_display_units=self.preferences.default_display_units,
            parent=self,
        )
        dialog.settings_requested.connect(self.show_settings)
        accepted = dialog.exec() == StartScreenDialog.DialogCode.Accepted
        # Persist any change to "Show Welcome Screen on startup" even on Close
        show_startup = dialog.show_on_startup_check.isChecked()
        if show_startup != self.preferences.show_welcome_on_startup:
            self.action_welcome_on_startup.setChecked(show_startup)
        if not accepted:
            return
        if dialog.request_custom_new:
            self._on_file_new(initial_grid_type=dialog.selected_grid_type)
        elif dialog.selected_document is not None:
            if self._confirm_discard_changes():
                self.load_document(dialog.selected_document, file_path=None)
        elif dialog.selected_open_path is not None:
            if self._confirm_discard_changes():
                self.open_file(dialog.selected_open_path)

    def show_user_guide(self) -> None:
        """Show the built-in searchable Gracie Blue User Guide."""
        dialog = UserGuideDialog(
            dark_mode=self.current_theme == "dark",
            on_open_shortcuts=self.show_shortcuts,
            parent=self,
        )
        dialog.exec()

    def show_shortcuts(self) -> None:
        """Show the interactive searchable Keyboard Shortcuts cheat-sheet."""
        dialog = ShortcutsDialog(parent=self)
        dialog.exec()

    def show_about(self) -> None:
        """Show the About Gracie Blue dialog."""
        dialog = AboutGracieBlueDialog(
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        dialog.exec()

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
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()

    # ------------------------------------------------------------------
    # Undo / Redo, Eyedropper, Display Units, Copy/Paste, Scrappy, Autosave (Milestone 8)
    # ------------------------------------------------------------------

    def _sync_history_actions(self) -> None:
        self.action_undo.setEnabled(self.history.can_undo)
        self.action_redo.setEnabled(self.history.can_redo)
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

    def _on_eyedropper_sampled(self, fabric_key: str, block_key: str) -> None:
        sampled_parts: list[str] = []
        if fabric_key and fabric_key in self._document.fabrics:
            fab = self._document.fabrics[fabric_key]
            if self.palette.select_fabric(fab):
                sampled_parts.append(f"Fabric: {fab.name}")
        if (
            block_key
            and block_key in self._document.blocks
            and self.tool_options.eyedropper_samples_block()
        ):
            blk = self._document.blocks[block_key]
            if self.palette.select_block_by_name(blk.name):
                sampled_parts.append(f"Block: {blk.name}")
        if sampled_parts:
            self.statusBar().showMessage("Sampled " + " | ".join(sampled_parts), 2500)

    def _on_eyedropper_block_coloring_sampled(
        self, block_key: str, slot_fid_map: object
    ) -> None:
        if (
            not block_key
            or block_key not in self._document.blocks
            or not isinstance(slot_fid_map, dict)
            or not self.tool_options.eyedropper_samples_block()
        ):
            return
        blk = self._document.blocks[block_key]
        recipe: dict[int, Fabric] = {}
        for slot_raw, fid in slot_fid_map.items():
            if isinstance(fid, str) and fid in self._document.fabrics:
                recipe[int(slot_raw)] = self._document.fabrics[fid]
        if not recipe:
            return
        self._place_slot_overrides[blk.name] = recipe
        self._refresh_place_block_coloring_bar()
        summary = " / ".join(recipe[s].name for s in sorted(recipe))
        self.statusBar().showMessage(
            f"Sampled {blk.name} coloring: {summary}", 3000
        )

    def set_display_units(
        self,
        units: DisplayUnits,
        *,
        record_history: bool = True,
    ) -> None:
        if units not in ("in", "mm", "cm"):
            return
        changed = self._document.display_units != units
        self._document.display_units = units
        self.canvas_container.set_display_units(units)
        self.properties_panel.set_display_units(units)
        if units in self.unit_actions:
            self.unit_actions[units].setChecked(True)
        self._on_cursor_moved(0.0, 0.0, "")
        if self.canvas.current_measurement() is not None:
            self.canvas._rebuild_measurement_overlay()
            self.tool_options.set_measurement(self.canvas.current_measurement(), units)
        if changed and record_history:
            self._mark_modified(f"Display Units ({units})")

    def cycle_display_units(self) -> None:
        order: tuple[DisplayUnits, ...] = ("in", "mm", "cm")
        cur = self._document.display_units
        nxt = order[(order.index(cur) + 1) % len(order)]
        self.set_display_units(nxt)

    def copy_selected_cells(self) -> bool:
        # 1. Check Modular / Freeform item selection first
        multi_ff = self.canvas.selected_freeform_items
        if multi_ff:
            layer_id = multi_ff[0][0]
            try:
                ff_layer = self._document.get_layer(layer_id)
            except KeyError:
                ff_layer = None
            if ff_layer is not None:
                pairs = [(k, iid) for _lid, k, iid in multi_ff]
                clip = copy_canvas_items(self._document, ff_layer, pairs)
                if clip is not None:
                    self._item_clipboard = clip
                    self.action_paste_cells.setEnabled(True)
                    self.tool_options.set_clipboard_available(True)
                    noun = "block" if isinstance(ff_layer, GridLayer) else "item"
                    suffix = "" if clip.item_count == 1 else "s"
                    self.statusBar().showMessage(
                        f"Copied {clip.item_count} {noun}{suffix} to clipboard", 2500
                    )
                    return True

        # 2. Otherwise copy selected grid cells on fixed GridLayer
        layer = self.canvas.active_grid_layer()
        selected = self.canvas.selected_cells
        if layer is None or not selected:
            self.statusBar().showMessage(
                "Select grid cells, blocks, or shapes to copy first.", 2000
            )
            return False
        clipboard = copy_grid_cells(layer, selected)
        if clipboard is None:
            self.statusBar().showMessage("Selected cells have no placed blocks to copy.", 2000)
            return False
        self._cell_clipboard = clipboard
        self.action_paste_cells.setEnabled(True)
        self.tool_options.set_clipboard_available(True)
        self.statusBar().showMessage(
            f"Copied {len(clipboard.relative_cells)} block(s) to clipboard", 2500
        )
        return True

    def paste_cells(self, target_cell_key: str | None = None) -> list[str]:
        active_id = self.canvas.active_layer_id
        active_layer = None
        if active_id is not None:
            try:
                active_layer = self._document.get_layer(active_id)
            except KeyError:
                active_layer = None

        # 1. Paste Modular / Freeform items when active layer is Modular or Freeform
        is_mod_or_ff = isinstance(active_layer, FreeformLayer) or (
            isinstance(active_layer, GridLayer)
            and is_modular_grid(active_layer.grid_spec.grid_type)
        )
        if is_mod_or_ff and active_layer is not None and self._item_clipboard is not None:
            if active_layer.locked:
                self.statusBar().showMessage("Active layer is locked.", 2000)
                return []
            created = paste_canvas_items(
                self._document,
                active_layer,
                self._item_clipboard,
                snap_flush=True,
            )
            if created:
                self._mark_modified_and_redraw(f"Paste {len(created)} Item(s)")
                self.canvas.set_selected_freeform_items(
                    [(active_layer.id, k, iid) for k, iid in created]
                )
                self._refresh_properties_panel()
                self.statusBar().showMessage(f"Pasted {len(created)} item(s)", 2500)
            return [iid for _k, iid in created]

        # 2. Otherwise paste fixed grid cells
        layer = self.canvas.active_grid_layer()
        if layer is None or self._cell_clipboard is None:
            return []
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return []
        anchor = target_cell_key
        if anchor is None:
            selected = self.canvas.selected_cells
            anchor = selected[0] if selected else "0,0"
        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        valid_keys = set(geom.all_cell_keys())
        pasted = paste_grid_cells(
            layer,
            self._cell_clipboard,
            anchor,
            valid_cell_keys=valid_keys,
        )
        if pasted:
            self._mark_modified_and_redraw("Paste Cells")
            self.canvas.set_selected_cells(pasted)
            self.statusBar().showMessage(f"Pasted {len(pasted)} block(s)", 2500)
        return pasted

    def _on_modular_fill_requested(self, mode: str) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage(
                "Select a Modular layer (or use Layer → Convert Square Grid to Modular).", 3500
            )
            return
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return

        if mode == "quilt_uniform":
            self.modular_fill_quilt()
        elif mode == "quilt_brick":
            self.modular_fill_quilt(brick_offset=True)
        elif mode == "quilt_alt_rotate":
            self.modular_fill_quilt(alternating_rotate=True)
        elif mode == "row":
            self.modular_fill_run("horizontal")
        elif mode == "column":
            self.modular_fill_run("vertical")
        elif mode == "options":
            blk = self.palette.selected_block()
            if blk is None:
                return
            bw, bh = self.tool_options.modular_block_size_in()
            dlg = ModularFillDialog(
                block_name=blk.name,
                width_in=bw,
                height_in=bh,
                parent=self,
            )
            if dlg.exec() != ModularFillDialog.DialogCode.Accepted:
                return
            chosen = dlg.fill_mode()
            if chosen == "quilt":
                self.modular_fill_quilt(
                    brick_offset=dlg.brick_offset(),
                    alternating_rotate=dlg.alternating_rotate(),
                    gutter_in=dlg.gutter_in(),
                    skip_occupied=dlg.skip_occupied(),
                )
            elif chosen == "row":
                self.modular_fill_run(
                    "horizontal",
                    alternating_rotate=dlg.alternating_rotate(),
                    gutter_in=dlg.gutter_in(),
                    stop_at_obstacles=dlg.skip_occupied(),
                )
            elif chosen == "column":
                self.modular_fill_run(
                    "vertical",
                    alternating_rotate=dlg.alternating_rotate(),
                    gutter_in=dlg.gutter_in(),
                    stop_at_obstacles=dlg.skip_occupied(),
                )

    def modular_fill_quilt(
        self,
        *,
        brick_offset: bool = False,
        alternating_rotate: bool = False,
        gutter_in: float = 0.0,
        skip_occupied: bool = True,
    ) -> int:
        """Fill the active Modular GridLayer with the selected block using its W x H size."""
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
            return 0
        block = self.palette.selected_block()
        if block is None:
            return 0
        bw, bh = self.tool_options.modular_block_size_in()
        rot = float(self.tool_options.placement_rotation_deg())
        fh = self.tool_options.placement_flip_h()
        fv = self.tool_options.placement_flip_v()
        block_key = self._ensure_document_block_key(block)
        slot_fabrics = self._default_slot_fabrics(block)
        created = fill_modular_quilt(
            self._document,
            layer,
            block_key,
            slot_fabrics,
            width_in=bw,
            height_in=bh,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
            brick_offset=brick_offset,
            alternating_rotate=alternating_rotate,
            gutter_in=gutter_in,
            skip_occupied=skip_occupied,
        )
        if created:
            self._mark_modified_and_redraw(f"Fill Quilt ({len(created)} Blocks)")
            self.statusBar().showMessage(
                f"Filled quilt with {len(created)} × {block.name}", 3000
            )
        else:
            self.statusBar().showMessage("No open space available for this block size.", 2500)
        return len(created)

    def modular_fill_run(
        self,
        direction: FillRunDirection,
        *,
        alternating_rotate: bool = False,
        gutter_in: float = 0.0,
        stop_at_obstacles: bool = True,
    ) -> int:
        """Fill a horizontal row or vertical column on the active Modular GridLayer."""
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
            return 0

        # If a Modular block is selected, extend that exact block's size/fabrics/band!
        sel = self.canvas.selected_freeform_item
        if sel is not None and sel[0] == layer.id and sel[1] == "block":
            try:
                anchor_fb = layer.get_modular_block(sel[2])
            except KeyError:
                anchor_fb = None
        else:
            anchor_fb = None

        if anchor_fb is not None:
            block_key = anchor_fb.block_key
            slot_fabrics = dict(anchor_fb.slot_fabrics)
            bw = anchor_fb.width_in * anchor_fb.scale
            bh = anchor_fb.height_in * anchor_fb.scale
            rot = anchor_fb.rotation_deg
            fh = anchor_fb.flip_h
            fv = anchor_fb.flip_v
            ax, ay = anchor_fb.x_in, anchor_fb.y_in
            blk_name = anchor_fb.name or block_key
        else:
            block = self.palette.selected_block()
            if block is None:
                return 0
            bw, bh = self.tool_options.modular_block_size_in()
            rot = float(self.tool_options.placement_rotation_deg())
            fh = self.tool_options.placement_flip_h()
            fv = self.tool_options.placement_flip_v()
            block_key = self._ensure_document_block_key(block)
            slot_fabrics = self._default_slot_fabrics(block)
            rot_odd = round(rot / 90.0) % 2 == 1
            fw, f_h = (bh, bw) if rot_odd else (bw, bh)
            ax, ay = fw * 0.5, f_h * 0.5
            blk_name = block.name

        created = fill_modular_run(
            self._document,
            layer,
            direction,
            block_key,
            slot_fabrics,
            anchor_x_in=ax,
            anchor_y_in=ay,
            width_in=bw,
            height_in=bh,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
            alternating_rotate=alternating_rotate,
            gutter_in=gutter_in,
            stop_at_obstacles=stop_at_obstacles,
        )
        if created:
            label = "Fill Horizontal Row" if direction == "horizontal" else "Fill Vertical Column"
            self._mark_modified_and_redraw(label)
            self.statusBar().showMessage(
                f"Added {len(created)} × {blk_name} along {direction} run", 3000
            )
        else:
            self.statusBar().showMessage(f"No open room along {direction} run.", 2500)
        return len(created)

    def align_selected_canvas_items(self, mode: str) -> int:
        """Align or evenly distribute 2+ selected Modular blocks or Freeform items."""
        multi = self.canvas.selected_freeform_items
        if len(multi) < 2:
            return 0
        layer_id = multi[0][0]
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return 0
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return 0
        pairs = [(k, iid) for _lid, k, iid in multi]
        if mode == "distribute_h":
            moved = distribute_canvas_items(layer, pairs, "horizontal")
            label = "Distribute Horizontally"
        elif mode == "distribute_v":
            moved = distribute_canvas_items(layer, pairs, "vertical")
            label = "Distribute Vertically"
        else:
            align_mode: AlignMode = mode  # type: ignore[assignment]
            moved = align_canvas_items(layer, pairs, align_mode)
            label = f"Align ({mode})"
        if moved > 0:
            self._mark_modified_and_redraw(label)
            self._refresh_properties_panel()
        return moved

    def convert_active_grid_to_modular(self) -> int:
        """Convert the active non-modular GridLayer into a Modular multi-size layout."""
        layer = self.canvas.active_grid_layer()
        if layer is None:
            self.statusBar().showMessage("Select a Grid layer to convert.", 2500)
            return 0
        if is_modular_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage("Active layer is already a Modular layout.", 2500)
            return 0
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return 0
        count = convert_square_grid_to_modular(self._document, layer)
        self.canvas.set_selected_cells([])
        self._mark_modified_and_redraw("Convert Grid to Modular")
        self._sync_grid_mode_ui()
        self._refresh_layers_panel()
        self._refresh_properties_panel()
        self.statusBar().showMessage(
            f"Converted '{layer.name}' to Modular layout ({count} block(s) preserved)", 3500
        )
        return count

    def modular_fill_empty_region_at(self, x_in: float, y_in: float) -> int:
        """Fill the open rectangular gap around ``(x_in, y_in)`` on the active Modular layer."""
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
            return 0
        block = self.palette.selected_block()
        if block is None:
            return 0
        bw, bh = self.tool_options.modular_block_size_in()
        rot = float(self.tool_options.placement_rotation_deg())
        fh = self.tool_options.placement_flip_h()
        fv = self.tool_options.placement_flip_v()
        block_key = self._ensure_document_block_key(block)
        slot_fabrics = self._default_slot_fabrics(block)
        created = fill_modular_empty_region(
            self._document,
            layer,
            x_in,
            y_in,
            block_key,
            slot_fabrics,
            width_in=bw,
            height_in=bh,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
        )
        if created:
            self._mark_modified_and_redraw(f"Fill Empty Region ({len(created)} Blocks)")
            self.statusBar().showMessage(
                f"Filled empty region with {len(created)} × {block.name}", 3000
            )
        else:
            self.statusBar().showMessage("No open space fits the selected block here.", 2500)
        return len(created)

    # ------------------------------------------------------------------
    # Right-Click Context Menus (Blocks Palette, Layers Panel, Canvas Select/Move)
    # ------------------------------------------------------------------

    def _on_use_block_from_context_menu(self, block: Block) -> None:
        self.palette.select_block_by_name(block.name)
        self.set_tool(CanvasTool.PLACE_BLOCK)

    def _on_fill_with_block_from_context_menu(self, block: Block) -> None:
        self.palette.select_block_by_name(block.name)
        layer = self.canvas.active_grid_layer()
        if layer is not None and is_modular_grid(layer.grid_spec.grid_type):
            self.modular_fill_quilt()
        else:
            self.fill_empty_cells_on_active_layer()

    def _on_export_single_block(self, block: Block) -> None:
        safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in block.name).strip(
            "_"
        )
        default_name = f"{safe or 'block'}.gracieblock"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            f"Export '{block.name}' Block Pack",
            default_name,
            BLOCK_PACK_FILE_FILTER,
        )
        if not selected:
            return
        target = Path(selected)
        if not target.suffix:
            target = target.with_suffix(".gracieblock")
        export_blocks_pack([block], target)
        self.statusBar().showMessage(f"Exported '{block.name}' to {target.name}", 3000)

    def _on_layer_grid_color_from_context_menu(self, layer_id: str) -> None:
        if self.canvas.active_layer_id != layer_id:
            self.select_active_layer(layer_id)
        self.properties_panel._on_pick_grid_line_color()

    def _on_layer_convert_to_modular_from_context_menu(self, layer_id: str) -> None:
        if self.canvas.active_layer_id != layer_id:
            self.select_active_layer(layer_id)
        self.convert_active_grid_to_modular()

    def _rotate_selected_modular_blocks(self, delta_deg: float) -> None:
        multi = self.canvas.selected_freeform_items
        if not multi:
            return
        layer_id = multi[0][0]
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        if not isinstance(layer, GridLayer) or layer.locked:
            return
        changed = False
        for _lid, kind, iid in multi:
            if kind != "block":
                continue
            try:
                fb = layer.get_modular_block(iid)
            except KeyError:
                continue
            fb.rotation_deg = (fb.rotation_deg + delta_deg) % 360.0
            changed = True
        if changed:
            self._mark_modified_and_redraw("Rotate Block")
            self._refresh_properties_panel()

    def _flip_selected_modular_blocks(self, axis: str) -> None:
        multi = self.canvas.selected_freeform_items
        if not multi:
            return
        layer_id = multi[0][0]
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        if not isinstance(layer, GridLayer) or layer.locked:
            return
        changed = False
        for _lid, kind, iid in multi:
            if kind != "block":
                continue
            try:
                fb = layer.get_modular_block(iid)
            except KeyError:
                continue
            if axis == "h":
                fb.flip_h = not fb.flip_h
            else:
                fb.flip_v = not fb.flip_v
            changed = True
        if changed:
            self._mark_modified_and_redraw("Flip Block")
            self._refresh_properties_panel()

    def _add_align_submenu(self, parent_menu: QMenu) -> QMenu:
        align_menu = parent_menu.addMenu("Align && Distribute")
        align_menu.addAction(
            "Align Left Edges", lambda: self.align_selected_canvas_items("left")
        )
        align_menu.addAction(
            "Align Centers Horizontally", lambda: self.align_selected_canvas_items("center_x")
        )
        align_menu.addAction(
            "Align Right Edges", lambda: self.align_selected_canvas_items("right")
        )
        align_menu.addSeparator()
        align_menu.addAction(
            "Align Top Edges", lambda: self.align_selected_canvas_items("top")
        )
        align_menu.addAction(
            "Align Centers Vertically", lambda: self.align_selected_canvas_items("center_y")
        )
        align_menu.addAction(
            "Align Bottom Edges", lambda: self.align_selected_canvas_items("bottom")
        )
        align_menu.addSeparator()
        align_menu.addAction(
            "Distribute Horizontally", lambda: self.align_selected_canvas_items("distribute_h")
        )
        align_menu.addAction(
            "Distribute Vertically", lambda: self.align_selected_canvas_items("distribute_v")
        )
        return align_menu

    def build_canvas_context_menu(self, hit_info: dict[str, object]) -> QMenu:
        """Build a context-aware right-click menu for Select / Move mode on the canvas."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        kind = str(hit_info.get("kind", "empty"))
        layer_id = str(hit_info.get("layer_id", "") or self.canvas.active_layer_id or "")
        item_id = str(hit_info.get("item_id", ""))
        cell_key = str(hit_info.get("cell_key", ""))
        patch_idx = hit_info.get("patch_index")
        x_in = float(hit_info.get("x_in", 0.0))  # type: ignore[arg-type]
        y_in = float(hit_info.get("y_in", 0.0))  # type: ignore[arg-type]

        target_layer = None
        if layer_id:
            try:
                target_layer = self._document.get_layer(layer_id)
            except KeyError:
                target_layer = None

        multi_sel = self.canvas.selected_freeform_items
        sel_count = len(multi_sel)
        locked = target_layer.locked if target_layer is not None else False

        # 1. Modular Block(s)
        if kind == "block" and isinstance(target_layer, GridLayer):
            copy_act = menu.addAction("Copy (Ctrl+C)", self.copy_selected_cells)
            copy_act.setEnabled(sel_count > 0)
            paste_act = menu.addAction("Paste (Ctrl+V)", self.paste_cells)
            paste_act.setEnabled(self._item_clipboard is not None and not locked)
            dup_act = menu.addAction(
                "Duplicate (Ctrl+D)", self._on_duplicate_selected_freeform
            )
            dup_act.setEnabled(not locked)

            menu.addSeparator()
            rot_act = menu.addAction(
                "Rotate 90° CW", lambda: self._rotate_selected_modular_blocks(90.0)
            )
            rot_act.setEnabled(not locked)
            fh_act = menu.addAction(
                "Flip Horizontal", lambda: self._flip_selected_modular_blocks("h")
            )
            fh_act.setEnabled(not locked)
            fv_act = menu.addAction(
                "Flip Vertical", lambda: self._flip_selected_modular_blocks("v")
            )
            fv_act.setEnabled(not locked)

            menu.addSeparator()
            if sel_count == 1:
                row_act = menu.addAction(
                    "Fill Horizontally (Row Run)", lambda: self.modular_fill_run("horizontal")
                )
                row_act.setEnabled(not locked)
                col_act = menu.addAction(
                    "Fill Vertically (Column Run)", lambda: self.modular_fill_run("vertical")
                )
                col_act.setEnabled(not locked)
                if isinstance(patch_idx, int) and item_id:
                    fc_act = menu.addAction(
                        "Fussy Cut This Patch…",
                        lambda lid=layer_id, iid=item_id, pi=patch_idx: (
                            self.open_fussy_cut_for_floating_patch(lid, iid, pi)
                        ),
                    )
                    fc_act.setEnabled(not locked)
            else:
                align_m = self._add_align_submenu(menu)
                align_m.setEnabled(not locked)

            menu.addSeparator()
            del_act = menu.addAction(
                f"Delete ({sel_count} Blocks)" if sel_count > 1 else "Delete Block",
                self._on_delete_selected_freeform,
            )
            del_act.setEnabled(not locked)
            return menu

        # 2. Freeform / Appliqué shape(s) or floating block(s)
        if kind in ("polygon", "block") and isinstance(target_layer, FreeformLayer):
            if kind == "polygon" and sel_count == 1:
                edit_pts = menu.addAction(
                    "Exit Edit Points"
                    if self.canvas.freeform_node_edit_mode
                    else "Edit Points",
                    lambda: self.canvas.set_freeform_node_edit_mode(
                        not self.canvas.freeform_node_edit_mode
                    ),
                )
                edit_pts.setEnabled(not locked)
                menu.addSeparator()

            menu.addAction("Copy (Ctrl+C)", self.copy_selected_cells)
            paste_act = menu.addAction("Paste (Ctrl+V)", self.paste_cells)
            paste_act.setEnabled(self._item_clipboard is not None and not locked)
            dup_act = menu.addAction(
                "Duplicate (Ctrl+D)", self._on_duplicate_selected_freeform
            )
            dup_act.setEnabled(not locked)

            menu.addSeparator()
            if sel_count == 1:
                fh_act = menu.addAction(
                    "Flip Horizontal", lambda: self._on_flip_selected_freeform("h")
                )
                fh_act.setEnabled(not locked)
                fv_act = menu.addAction(
                    "Flip Vertical", lambda: self._on_flip_selected_freeform("v")
                )
                fv_act.setEnabled(not locked)
                fwd_act = menu.addAction(
                    "Bring Forward", lambda: self._on_reorder_selected_freeform("forward")
                )
                fwd_act.setEnabled(not locked)
                bwd_act = menu.addAction(
                    "Send Backward", lambda: self._on_reorder_selected_freeform("backward")
                )
                bwd_act.setEnabled(not locked)
                ctr_act = menu.addAction("Center on Quilt", self._on_center_selected_freeform)
                ctr_act.setEnabled(not locked)
                if kind == "polygon" and item_id:
                    fc_act = menu.addAction(
                        "Fussy Cut Fabric…",
                        lambda lid=layer_id, pid=item_id: (
                            self.open_fussy_cut_for_freeform_polygon(lid, pid)
                        ),
                    )
                    fc_act.setEnabled(not locked)
                elif kind == "block" and isinstance(patch_idx, int) and item_id:
                    fc_act = menu.addAction(
                        "Fussy Cut This Patch…",
                        lambda lid=layer_id, iid=item_id, pi=patch_idx: (
                            self.open_fussy_cut_for_floating_patch(lid, iid, pi)
                        ),
                    )
                    fc_act.setEnabled(not locked)
            else:
                align_m = self._add_align_submenu(menu)
                align_m.setEnabled(not locked)

            menu.addSeparator()
            del_act = menu.addAction(
                f"Delete ({sel_count} Items)" if sel_count > 1 else "Delete",
                self._on_delete_selected_freeform,
            )
            del_act.setEnabled(not locked)
            return menu

        # 3. Fixed Grid Cell
        if kind == "grid_cell" and isinstance(target_layer, GridLayer) and cell_key:
            has_block = cell_key in target_layer.cells
            if has_block:
                rot_act = menu.addAction(
                    "Rotate 90° CW", lambda ck=cell_key: self._rotate_cell(ck, ccw=False)
                )
                rot_act.setEnabled(not locked)
                fh_act = menu.addAction(
                    "Flip Horizontal", lambda ck=cell_key: self._flip_cell(ck, vertical=False)
                )
                fh_act.setEnabled(not locked)
                fv_act = menu.addAction(
                    "Flip Vertical", lambda ck=cell_key: self._flip_cell(ck, vertical=True)
                )
                fv_act.setEnabled(not locked)
                menu.addSeparator()
                menu.addAction("Copy Selected Cells (Ctrl+C)", self.copy_selected_cells)
            paste_act = menu.addAction("Paste Cells (Ctrl+V)", self.paste_cells)
            paste_act.setEnabled(self._cell_clipboard is not None and not locked)
            if has_block:
                save_blk = menu.addAction(
                    "Save Selection as Block…", self._on_save_selection_as_block
                )
                save_blk.setEnabled(bool(self.canvas.selected_cells))
                if isinstance(patch_idx, int):
                    fc_act = menu.addAction(
                        "Fussy Cut This Patch…",
                        lambda lid=layer_id, ck=cell_key, pi=patch_idx: (
                            self.open_fussy_cut_for_grid_patch(lid, ck, pi)
                        ),
                    )
                    fc_act.setEnabled(not locked)
                menu.addSeparator()
                clr_act = menu.addAction(
                    "Clear Cell", lambda ck=cell_key: self._clear_cell(ck)
                )
                clr_act.setEnabled(not locked)
            else:
                fill_act = menu.addAction(
                    "Fill Empty Cells", self.fill_empty_cells_on_active_layer
                )
                fill_act.setEnabled(not locked)
            return menu

        # 4. Border Layer Piece
        if kind == "border" and isinstance(target_layer, BorderLayer):
            menu.addAction(
                f"Select Border Layer ({target_layer.name})",
                lambda lid=layer_id: self.select_active_layer(lid),
            )
            menu.addSeparator()
            menu.addAction("Fit Quilt in View", self.canvas.fit_quilt_in_view)
            return menu

        # 5. Empty Canvas Space
        is_mod_active = isinstance(target_layer, GridLayer) and is_modular_grid(
            target_layer.grid_spec.grid_type
        )
        is_ff_active = isinstance(target_layer, FreeformLayer)
        if (is_mod_active or is_ff_active) and self._item_clipboard is not None:
            p_act = menu.addAction("Paste (Ctrl+V)", self.paste_cells)
            p_act.setEnabled(not locked)
            menu.addSeparator()
        elif isinstance(target_layer, GridLayer) and self._cell_clipboard is not None:
            p_act = menu.addAction("Paste Cells (Ctrl+V)", self.paste_cells)
            p_act.setEnabled(not locked)
            menu.addSeparator()

        if is_mod_active:
            reg_act = menu.addAction(
                "Fill Empty Region Here",
                lambda x=x_in, y=y_in: self.modular_fill_empty_region_at(x, y),
            )
            reg_act.setEnabled(not locked)
            fq_act = menu.addAction(
                "Fill Quilt with Block…", lambda: self._on_modular_fill_requested("options")
            )
            fq_act.setEnabled(not locked)
            row_act = menu.addAction(
                "Fill Horizontally (Row Run)", lambda: self.modular_fill_run("horizontal")
            )
            row_act.setEnabled(not locked)
            col_act = menu.addAction(
                "Fill Vertically (Column Run)", lambda: self.modular_fill_run("vertical")
            )
            col_act.setEnabled(not locked)
            menu.addSeparator()

        menu.addAction("Fit Quilt in View", self.canvas.fit_quilt_in_view)
        menu.addAction(self.action_toggle_grid)
        menu.addAction(self.action_toggle_seams)
        return menu

    def _on_canvas_context_menu_requested(
        self,
        global_pos: QPoint,
        hit_info: dict[str, object],
    ) -> None:
        menu = self.build_canvas_context_menu(hit_info)
        menu.exec(global_pos)

    def _scrappy_fabric_pools(self) -> dict[str, tuple[str, list[Fabric]]]:
        visible = self.palette.visible_fabrics()
        in_stash = self._library_repo.query_fabrics(in_stash_only=True)
        favorites = self._library_repo.query_fabrics(favorites_only=True)
        in_quilt = list(self._document.fabrics.values())
        all_lib = self._library_repo.list_fabrics()
        return {
            "visible_palette": ("Current Palette Filter", visible),
            "in_stash": ("In My Stash Only", in_stash),
            "favorites": ("★ Favorites Only", favorites),
            "in_quilt": ("Used in This Quilt", in_quilt),
            "all_library": ("All Library Fabrics", all_lib),
        }

    def _on_scrappy_randomize(self) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            self.statusBar().showMessage("Select a Grid layer to randomize.", 2000)
            return
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return
        if not layer.cells:
            self.statusBar().showMessage("Place blocks or fill cells before randomizing.", 2500)
            return

        selected = [k for k in self.canvas.selected_cells if k in layer.cells]
        target_summary = (
            f"Target: {len(selected)} selected cell(s) on '{layer.name}'"
            if selected
            else f"Target: All {len(layer.cells)} filled cell(s) on '{layer.name}'"
        )
        pools = self._scrappy_fabric_pools()
        all_fabs = self.palette.all_fabrics()
        dialog = ScrappyRandomizeDialog(
            source_pools=pools,
            all_fabrics=all_fabs,
            target_summary=target_summary,
            is_wedding_ring=layer.grid_spec.grid_type == "wedding_ring",
            parent=self,
        )
        if dialog.exec() != ScrappyRandomizeDialog.DialogCode.Accepted:
            return

        self.scrappy_randomize_active_layer(
            fabrics=dialog.selected_fabrics(),
            keep_background_slot=dialog.keep_background_slot(),
            background_fabric=dialog.background_fabric(),
        )

    def scrappy_randomize_active_layer(
        self,
        *,
        fabrics: list[Fabric] | None = None,
        keep_background_slot: int | None = None,
        background_fabric: Fabric | None = None,
        seed: int | None = None,
    ) -> int:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            self.statusBar().showMessage("Select a Grid layer to randomize.", 2000)
            return 0
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return 0

        if fabrics is not None:
            chosen_pool = list(fabrics)
        else:
            # Default to currently visible palette filter, falling back to full library
            chosen_pool = self.palette.visible_fabrics() or self._library_repo.list_fabrics()

        fabric_keys = [self._ensure_document_fabric_key(fab) for fab in chosen_pool]
        if not fabric_keys:
            fabric_keys = list(self._document.fabrics.keys())

        bg_key = (
            self._ensure_document_fabric_key(background_fabric)
            if background_fabric is not None
            else None
        )
        target_cells = self.canvas.selected_cells or None
        count = scrappy_randomize_cells(
            self._document,
            layer,
            fabric_keys,
            cell_keys=target_cells,
            keep_background_slot=keep_background_slot,
            background_fabric_key=bg_key,
            seed=seed,
        )
        if count > 0:
            self._mark_modified_and_redraw("Scrappy Randomize")
            self.statusBar().showMessage(f"Randomized fabrics in {count} block(s)", 2500)
        return count

    # ------------------------------------------------------------------
    # Colorways, Alternating A/B Layout, Quilting Overlay & Pattern PDF (Milestone 12)
    # ------------------------------------------------------------------

    def save_current_colorway(self, name: str) -> ColorwayVariation:
        cw = save_colorway(self._document, name)
        self._mark_modified(f"Save Colorway '{cw.name}'")
        self.statusBar().showMessage(f"Saved colorway '{cw.name}'", 2500)
        return cw

    def switch_colorway(self, colorway_id: str) -> ColorwayVariation:
        cw = apply_colorway(self._document, colorway_id)
        self._mark_modified_and_redraw(f"Colorway: {cw.name}")
        self._refresh_properties_panel()
        self.statusBar().showMessage(f"Switched to colorway '{cw.name}'", 2500)
        return cw

    def toggle_next_colorway(self) -> ColorwayVariation | None:
        cw = cycle_next_colorway(self._document)
        if cw is None:
            self.statusBar().showMessage(
                "Save at least one colorway first (Pattern → Colorways).", 2500
            )
            return None
        self._mark_modified_and_redraw(f"Colorway: {cw.name}")
        self._refresh_properties_panel()
        self.statusBar().showMessage(f"Colorway: {cw.name}", 2500)
        return cw

    def _on_manage_colorways(self) -> None:
        dialog = ColorwaysDialog(self._document, parent=self)
        dialog.colorways_changed.connect(self._on_colorways_updated)
        dialog.exec()

    def _on_colorways_updated(self) -> None:
        self._mark_modified_and_redraw("Colorway Update")
        self._refresh_properties_panel()

    def apply_alternating_layout(
        self,
        block_a: Block,
        block_b: Block,
        *,
        rot_a: int = 0,
        rot_b: int = 0,
        flip_h_a: bool = False,
        flip_v_a: bool = False,
        flip_h_b: bool = False,
        flip_v_b: bool = False,
        only_empty: bool = False,
    ) -> int:
        layer = self.canvas.active_grid_layer()
        if layer is None or layer.locked or not layer.visible:
            return 0
        if is_fabric_only_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage(
                "Alternating A/B block layouts apply to Square and On-Point grids.", 2500
            )
            return 0
        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        key_a = self._ensure_document_block_key(block_a)
        key_b = self._ensure_document_block_key(block_b)
        slots_a = self._default_slot_fabrics(block_a)
        slots_b = self._default_slot_fabrics(block_b)
        placed = fill_alternating_checkerboard(
            layer,
            block_a_key=key_a,
            slots_a=slots_a,
            block_b_key=key_b,
            slots_b=slots_b,
            rotation_a_deg=rot_a,
            rotation_b_deg=rot_b,
            flip_h_a=flip_h_a,
            flip_v_a=flip_v_a,
            flip_h_b=flip_h_b,
            flip_v_b=flip_v_b,
            cell_keys=geom.all_cell_keys(),
            only_empty=only_empty,
        )
        if placed > 0:
            self._mark_modified_and_redraw("Alternating A/B Layout")
            self.statusBar().showMessage(f"Placed {placed} alternating A/B block(s)", 2500)
        return placed

    def _on_alternating_layout(self) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or is_fabric_only_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage(
                "Select a Square or On-Point grid layer for Alternating A/B Layout.", 2500
            )
            return
        sel = self.palette.selected_block()
        dialog = AlternatingLayoutDialog(
            self._library_repo.list_blocks(),
            default_block_a_name=sel.name if sel is not None else None,
            parent=self,
        )
        if dialog.exec() != AlternatingLayoutDialog.DialogCode.Accepted:
            return
        cfg = dialog.build_config()
        blk_a = cfg["block_a"]
        blk_b = cfg["block_b"]
        if isinstance(blk_a, Block) and isinstance(blk_b, Block):
            self.apply_alternating_layout(
                blk_a,
                blk_b,
                rot_a=int(cfg["rot_a"]),  # type: ignore[arg-type]
                rot_b=int(cfg["rot_b"]),  # type: ignore[arg-type]
                flip_h_a=bool(cfg["flip_h_a"]),
                flip_v_a=bool(cfg["flip_v_a"]),
                flip_h_b=bool(cfg["flip_h_b"]),
                flip_v_b=bool(cfg["flip_v_b"]),
                only_empty=bool(cfg["only_empty"]),
            )

    def set_quilting_overlay(
        self,
        spec: QuiltingOverlaySpec,
        *,
        record_history: bool = True,
    ) -> None:
        self._document.quilting_overlay = copy.deepcopy(spec)
        self._mark_modified_and_redraw("Quilting Preview", record_history=record_history)

    def _on_quilting_overlay(self) -> None:
        before = copy.deepcopy(self._document.quilting_overlay)
        dialog = QuiltingOverlayDialog(self._document.quilting_overlay, parent=self)
        dialog.overlay_changed.connect(
            lambda sp: self.set_quilting_overlay(sp, record_history=False)
        )
        dialog.exec()
        if self._document.quilting_overlay != before:
            self._mark_modified("Quilting Preview", record_history=True)

    def export_pattern_summary(
        self,
        path: Path | str,
        *,
        page_size: PdfPageSizeName = "letter",
        waste_factor: float = 1.15,
    ) -> int:
        pages = export_pattern_summary_pdf(
            self._document,
            path,
            page_size=page_size,
            waste_factor=waste_factor,
        )
        self.statusBar().showMessage(
            f"Exported Pattern Summary PDF ({pages} page(s)) to {Path(path).name}", 3500
        )
        return pages

    def _on_export_pattern_summary_pdf(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Pattern Summary & Cutting Guide PDF",
            f"{self._document.name}_pattern_guide.pdf",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        try:
            self.export_pattern_summary(
                selected,
                page_size=self.preferences.default_pdf_page_size,
                waste_factor=1.0 + self.preferences.default_waste_buffer_pct / 100.0,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Pattern PDF Export Failed", str(exc))

    def _refresh_recent_files_menu(self) -> None:
        self.recent_files_menu.clear()
        recent = self._recent_files.list_existing()
        if not recent:
            empty = QAction("(No Recent Files)", self)
            empty.setEnabled(False)
            self.recent_files_menu.addAction(empty)
            return
        for idx, path in enumerate(recent):
            act = QAction(f"&{idx + 1}. {path.name}", self)
            act.setToolTip(str(path))
            act.triggered.connect(lambda _c=False, p=path: self._open_recent_file(p))
            self.recent_files_menu.addAction(act)
        self.recent_files_menu.addSeparator()
        clear_act = QAction("Clear Recent Files", self)
        clear_act.triggered.connect(self._clear_recent_files)
        self.recent_files_menu.addAction(clear_act)

    def _open_recent_file(self, path: Path) -> None:
        if not self._confirm_discard_changes():
            return
        self.open_file(path)

    def _clear_recent_files(self) -> None:
        self._recent_files.clear()
        self._refresh_recent_files_menu()

    def _on_autosave_tick(self) -> None:
        if self._is_modified:
            self.autosave_now()

    def autosave_now(self) -> Path:
        return self._autosave.write_recovery(
            self._document, source_path=self._current_file
        )

    def has_autosave_recovery(self) -> bool:
        return self._autosave.has_recovery()

    def recover_autosave(self) -> bool:
        recovered = self._autosave.load_recovery()
        if recovered is None:
            return False
        doc, src_path = recovered
        self.load_document(doc, file_path=src_path)
        self._is_modified = True
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()
        self.statusBar().showMessage("Recovered unsaved quilt from autosave", 4000)
        return True

    def check_and_offer_recovery(self) -> bool:
        """Offer crash recovery interactively on desktop startup if a snapshot exists."""
        if not self.has_autosave_recovery():
            return False
        meta = self._autosave.recovery_metadata() or {}
        qname = meta.get("quilt_name") or "Untitled Quilt"
        choice = QMessageBox.question(
            self,
            "Recover Unsaved Quilt?",
            f"An autosaved recovery snapshot for '{qname}' was found.\n"
            "Would you like to restore it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if choice == QMessageBox.StandardButton.Yes:
            return self.recover_autosave()
        self._autosave.clear_recovery()
        return False

    # ------------------------------------------------------------------
    # FPP (Foundation Paper Piecing), Yardage & Export (Milestone 7)
    # ------------------------------------------------------------------

    def _on_add_fpp_layer(self) -> None:
        blocks = self._library_repo.list_blocks()
        if not blocks:
            self.statusBar().showMessage("No blocks available to convert to FPP.", 3000)
            return
        existing_fpp = sum(1 for layer in self._document.layers if isinstance(layer, FPPLayer))
        default_label = chr(ord("A") + (existing_fpp % 26))
        dialog = AddFPPSectionDialog(
            blocks=blocks,
            default_name=f"FPP Section {default_label}",
            default_label=default_label,
            parent=self,
        )
        if dialog.exec() != AddFPPSectionDialog.DialogCode.Accepted:
            return
        cfg = dialog.build_config()
        block = cfg.get("block")
        if not isinstance(block, Block):
            return
        self.add_fpp_layer_from_block(
            block,
            name=str(cfg["name"]),
            label=str(cfg["label"]),
            width_in=float(cfg["width_in"]),  # type: ignore[arg-type]
            height_in=float(cfg["height_in"]),  # type: ignore[arg-type]
        )

    def add_fpp_layer_from_block(
        self,
        block: Block,
        *,
        name: str | None = None,
        label: str = "A",
        width_in: float = 12.0,
        height_in: float = 12.0,
        x_in: float | None = None,
        y_in: float | None = None,
    ) -> FPPLayer:
        """Create a numbered FPPLayer from any Block and select it as active."""
        existing_ids = {layer.id for layer in self._document.layers}
        idx = 1
        while f"fpp_{idx}" in existing_ids:
            idx += 1
        layer_id = f"fpp_{idx}"
        layer_name = name or f"FPP {block.name}"

        slot_fabrics = self._default_slot_fabrics(block)
        px = (
            x_in
            if x_in is not None
            else max(0.0, (self._document.width_in - width_in) / 2.0)
        )
        py = (
            y_in
            if y_in is not None
            else max(0.0, (self._document.height_in - height_in) / 2.0)
        )
        section = fpp_section_from_block(
            block,
            section_id=f"sec_{idx}",
            label=label,
            x_in=px,
            y_in=py,
            width_in=width_in,
            height_in=height_in,
            slot_fabrics=slot_fabrics,
        )
        layer = FPPLayer(id=layer_id, name=layer_name, sections=[section], show_numbers=True)
        self._document.layers.append(layer)
        self.canvas.set_active_layer(layer.id)
        self._refresh_layers_panel()
        self._mark_modified()
        self.statusBar().showMessage(
            f"Added FPP layer '{layer.name}' ({len(section.pieces)} numbered pieces)", 3500
        )
        return layer

    def open_fpp_designer(
        self,
        initial_pattern: FPPPattern | None = None,
        *,
        reference_photo_path: str = "",
    ) -> FPPPattern | None:
        """Open the dedicated FPP Designer Workshop to create or edit an FPPPattern."""
        pat_arg = initial_pattern if isinstance(initial_pattern, FPPPattern) else None
        dialog = FPPDesignerDialog(
            initial_pattern=pat_arg,
            fabrics=self._library_repo.list_fabrics(),
            blocks=self._library_repo.list_blocks(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            dark_mode=(self.current_theme == "dark"),
            parent=self,
        )
        if reference_photo_path:
            if dialog.canvas.load_reference_image(reference_photo_path, opacity=0.35):
                dialog.canvas.fit_reference_photo_to_canvas()
                dialog._sync_ref_controls()
        if dialog.exec() != FPPDesignerDialog.DialogCode.Accepted:
            return None
        built = dialog.build_pattern()
        saved = self._save_fpp_pattern_to_library(
            built, existing_id=dialog.editing_library_id
        )
        self._refresh_palette()
        self.palette.upper_tabs.setCurrentIndex(1)
        if dialog.place_after_save:
            self.place_fpp_pattern_on_quilt(saved)
        return saved

    def open_photo_to_quilt_studio(self) -> None:
        """Launch the Photo-to-Quilt Studio (Stage 1 Mosaic/HST & Stage 2 Geometric FPP)."""
        dialog = PhotoToQuiltDialog(
            library_fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        if dialog.exec() != PhotoToQuiltDialog.DialogCode.Accepted:
            return

        choice = dialog.action_choice
        if choice == "create_quilt" and dialog.mosaic_result is not None:
            if not self._confirm_discard_changes():
                return
            doc = dialog.mosaic_result.document
            self.load_document(doc, file_path=None)
            self._is_modified = True
            self._update_window_title()
            self.statusBar().showMessage(
                f"Created mosaic quilt '{doc.name}' "
                f"({dialog.mosaic_result.cols}×{dialog.mosaic_result.rows} cells).",
                3500,
            )
        elif dialog.fpp_result is not None:
            pat = dialog.fpp_result.pattern
            if choice == "open_fpp_designer":
                self.open_fpp_designer(pat, reference_photo_path=dialog.photo_path)
            elif choice == "save_fpp":
                self._save_fpp_pattern_to_library(pat)
                self._refresh_palette()
                self.palette.upper_tabs.setCurrentIndex(1)
            elif choice == "place_fpp":
                saved = self._save_fpp_pattern_to_library(pat)
                self._refresh_palette()
                self.palette.upper_tabs.setCurrentIndex(1)
                self.place_fpp_pattern_on_quilt(saved)

    def _save_fpp_pattern_to_library(
        self, pattern: FPPPattern, *, existing_id: int | None = None
    ) -> FPPPattern:
        if existing_id is not None:
            saved = self._library_repo.update_fpp_pattern(existing_id, pattern)
            self.statusBar().showMessage(f"Updated FPP pattern '{saved.name}'.", 3000)
            return saved
        # Deduplicate name cleanly if a pattern with that name already exists
        base_name = pattern.name.strip() or "Custom FPP Pattern"
        candidate = base_name
        suffix = 2
        while self._library_repo.get_fpp_pattern_by_name(candidate) is not None:
            candidate = f"{base_name} ({suffix})"
            suffix += 1
        pattern.name = candidate
        saved = self._library_repo.add_fpp_pattern(pattern)
        self.statusBar().showMessage(f"Saved FPP pattern '{saved.name}' to FPP Library.", 3000)
        return saved

    def _on_edit_fpp_pattern(self, pattern: object) -> None:
        if isinstance(pattern, FPPPattern):
            self.open_fpp_designer(pattern)

    def _on_delete_fpp_pattern(self, pattern: object) -> None:
        if (
            not isinstance(pattern, FPPPattern)
            or pattern.is_builtin
            or pattern.source_library_id is None
        ):
            return
        if self._library_repo.delete_fpp_pattern(pattern.source_library_id):
            self._refresh_palette()
            self.statusBar().showMessage(f"Deleted FPP pattern '{pattern.name}'.", 2500)

    def _on_export_fpp_pattern_pdf(self, pattern: object) -> None:
        from gracie_blue.storage.export import export_fpp_pattern_pdf

        if not isinstance(pattern, FPPPattern):
            return
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export FPP Assembly Key, Instructions & Tiled Templates PDF",
            f"{pattern.name}_fpp.pdf",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        fab_map = {f.name: f for f in self._library_repo.list_fabrics()}
        pages = export_fpp_pattern_pdf(
            pattern,
            selected,
            seam_allowance_in=self._document.seam_allowance_in,
            fabrics_by_name=fab_map,
        )
        self.statusBar().showMessage(
            f"Exported {pages}-page FPP PDF (Key + Instructions + 1:1 Tiles) to "
            f"{Path(selected).name}.",
            4000,
        )

    def place_fpp_pattern_on_quilt(
        self,
        pattern: object,
        *,
        x_in: float | None = None,
        y_in: float | None = None,
    ) -> FPPLayer | None:
        """Place a saved multi-section FPPPattern onto the quilt canvas as an FPPLayer."""
        if not isinstance(pattern, FPPPattern) or not pattern.sections:
            return None
        existing_ids = {layer.id for layer in self._document.layers}
        idx = 1
        while f"fpp_{idx}" in existing_ids:
            idx += 1
        layer_id = f"fpp_{idx}"

        px = (
            x_in
            if x_in is not None
            else max(0.0, (self._document.width_in - pattern.width_in) / 2.0)
        )
        py = (
            y_in
            if y_in is not None
            else max(0.0, (self._document.height_in - pattern.height_in) / 2.0)
        )

        # Build lookup from fabric name -> document fabric key, with palette slot fallbacks
        lib_by_name = {f.name: f for f in self._library_repo.list_fabrics()}
        palette_fabs = self.palette.all_fabrics()
        primary = self.palette.selected_fabric()
        secondary = self.palette.secondary_fabric()
        slot_pool: list[Fabric] = []
        if primary is not None:
            slot_pool.append(primary)
        if secondary is not None and secondary not in slot_pool:
            slot_pool.append(secondary)
        for fab in palette_fabs:
            if fab not in slot_pool:
                slot_pool.append(fab)

        def _resolve_piece_fabric(piece: FPPPiece) -> str | None:
            if piece.fabric_id and piece.fabric_id in self._document.fabrics:
                return piece.fabric_id
            if piece.fabric_id and piece.fabric_id in lib_by_name:
                return self._ensure_document_fabric_key(lib_by_name[piece.fabric_id])
            if slot_pool:
                chosen = slot_pool[(max(1, piece.color_slot) - 1) % len(slot_pool)]
                return self._ensure_document_fabric_key(chosen)
            return None

        placed_sections: list[FPPSection] = []
        for s_idx, src in enumerate(pattern.sections, start=1):
            pieces = [
                FPPPiece(
                    piece_number=p.piece_number,
                    points=list(p.points),
                    color_slot=p.color_slot,
                    fabric_id=_resolve_piece_fabric(p),
                    label=p.label,
                )
                for p in sorted(src.pieces, key=lambda x: x.piece_number)
            ]
            placed_sections.append(
                FPPSection(
                    id=f"{layer_id}_sec_{s_idx}",
                    label=src.label,
                    x_in=px + src.x_in,
                    y_in=py + src.y_in,
                    width_in=src.width_in,
                    height_in=src.height_in,
                    rotation_deg=src.rotation_deg,
                    pieces=pieces,
                )
            )

        layer = FPPLayer(
            id=layer_id,
            name=pattern.name,
            sections=placed_sections,
            show_numbers=True,
        )
        self._document.layers.append(layer)
        self.canvas.set_active_layer(layer.id)
        self._refresh_layers_panel()
        self._mark_modified_and_redraw(f"Place FPP Pattern '{pattern.name}'")
        self.statusBar().showMessage(
            f"Placed FPP pattern '{pattern.name}' ({len(placed_sections)} section(s), "
            f"{pattern.total_piece_count} pieces).",
            3500,
        )
        return layer

    def _on_import_fpp_pack(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import FPP Pattern Pack", "", FPP_PACK_FILE_FILTER
        )
        if not selected:
            return
        try:
            patterns = import_fpp_pack(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Import FPP Pack Failed", str(exc))
            return
        count = 0
        for pat in patterns:
            self._save_fpp_pattern_to_library(pat)
            count += 1
        if count > 0:
            self._refresh_palette()
            self.palette.upper_tabs.setCurrentIndex(1)
            self.statusBar().showMessage(f"Imported {count} FPP pattern(s).", 3500)

    def _on_export_fpp_pack(self) -> None:
        custom = [p for p in self._library_repo.list_fpp_patterns() if not p.is_builtin]
        pool = custom or self._library_repo.list_fpp_patterns()
        if not pool:
            self.statusBar().showMessage("No FPP patterns available to export.", 2500)
            return
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export FPP Pattern Pack",
            "gracie_fpp_pack.graciefpp",
            FPP_PACK_FILE_FILTER,
        )
        if not selected:
            return
        if not selected.lower().endswith((".graciefpp", ".json")):
            selected += ".graciefpp"
        export_fpp_pack(pool, selected)
        self.statusBar().showMessage(
            f"Exported {len(pool)} FPP pattern(s) to {Path(selected).name}.", 3500
        )

    def set_fpp_show_numbers(self, layer_id: str, show_numbers: bool) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FPPLayer):
            return
        if layer.show_numbers == show_numbers:
            return
        layer.show_numbers = show_numbers
        self.canvas.rebuild_scene()
        self._mark_modified()

    def update_fpp_section(
        self,
        layer_id: str,
        section_id: str,
        label: str,
        x_in: float,
        y_in: float,
        width_in: float,
        height_in: float,
        rotation_deg: float,
    ) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FPPLayer) or layer.locked:
            return
        sec = layer.get_section(section_id)
        sec.label = label.strip() or sec.label
        sec.x_in = x_in
        sec.y_in = y_in
        sec.width_in = max(1.0, width_in)
        sec.height_in = max(1.0, height_in)
        sec.rotation_deg = rotation_deg % 360.0
        self.canvas.rebuild_scene()
        self._refresh_properties_panel()
        self._mark_modified()

    def swap_fpp_sewing_order(
        self,
        layer_id: str,
        section_id: str,
        piece_num_a: int,
        piece_num_b: int,
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FPPLayer) or layer.locked:
            return False
        sec = layer.get_section(section_id)
        swapped = swap_fpp_piece_order(sec, piece_num_a, piece_num_b)
        if swapped:
            self.canvas.rebuild_scene()
            self._refresh_properties_panel()
            self._mark_modified()
            self.statusBar().showMessage(
                f"Swapped FPP sewing order: #{piece_num_a} ↔ #{piece_num_b}", 2500
            )
        return swapped

    def _on_fpp_piece_clicked(
        self,
        layer_id: str,
        section_id: str,
        piece_number: int,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        tool = self.canvas.active_tool
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if (
            (
                tool == CanvasTool.SELECT_CELLS
                and button == Qt.MouseButton.RightButton
            )
            or (
                tool == CanvasTool.RECOLOR
                and button == Qt.MouseButton.RightButton
                and shift_held
            )
            or (
                tool == CanvasTool.RECOLOR
                and button == Qt.MouseButton.LeftButton
                and self.tool_options.fussy_cut_mode_enabled()
            )
        ):
            self.open_fussy_cut_for_fpp_piece(layer_id, section_id, piece_number)
            return

        if not self._is_recolor_click(tool, button):
            return
        selected_fabric = self.palette.selected_fabric()
        if selected_fabric is None:
            return
        fabric_key = self._ensure_document_fabric_key(selected_fabric)
        target = FPPPieceTarget(
            layer_id=layer_id,
            section_id=section_id,
            piece_number=piece_number,
        )
        result = recolor(self._document, target, fabric_key, self._recolor_scope)
        if result.changed_count > 0:
            self.canvas.rebuild_scene()
            self._mark_modified()
            scope_label = RECOLOR_SCOPE_LABELS.get(self._recolor_scope, "Patch")
            self.statusBar().showMessage(
                f"Recolored FPP piece ({scope_label}) with {selected_fabric.name}",
                2500,
            )

    def _on_activate_fussy_cut_mode(self, checked: bool = True) -> None:
        if checked or not self.tool_options.fussy_cut_mode_enabled():
            self.set_tool(CanvasTool.RECOLOR)
            self.tool_options.set_fussy_cut_mode(True)
            self._sync_fussy_cut_action_checked()
            self.statusBar().showMessage(
                "Fussy Cut Mode: Click any patch, appliqué shape, or FPP piece to position & align "
                "its fabric print.",
                4500,
            )
        else:
            self.tool_options.set_fussy_cut_mode(False)
            self._sync_fussy_cut_action_checked()
            self.statusBar().showMessage("Fussy Cut Mode disabled.", 2000)

    def _apply_fussy_cut_dialog_result(
        self,
        *,
        fabric_key: str,
        dlg: FussyCutDialog,
    ) -> None:
        """Apply optional newly loaded print image onto the document's fabric entry."""
        if dlg.fabric_image_changed and fabric_key in self._document.fabrics:
            self._document.fabrics[fabric_key] = dlg.updated_fabric

    def apply_fussy_cut_grid_patch(
        self,
        layer_id: str,
        cell_key: str,
        patch_index: int,
        transform: FussyCutTransform | None,
        *,
        scope: FussyCutApplyScope = FussyCutApplyScope.PATCH,
    ) -> int:
        """Apply (or clear if None) a FussyCutTransform on a grid patch with optional scope."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, GridLayer) or layer.locked or cell_key not in layer.cells:
            return 0
        placement = layer.cells[cell_key]
        target_fab_id = resolve_patch_fabric(self._document, layer, cell_key, patch_index)
        changed = 0

        if scope == FussyCutApplyScope.PATCH:
            targets = [(cell_key, patch_index)]
        elif scope == FussyCutApplyScope.SAME_BLOCK_PATCH:
            targets = [
                (ck, patch_index)
                for ck, pl in layer.cells.items()
                if pl.block_key == placement.block_key
            ]
        else:
            targets = []
            for ck, pl in layer.cells.items():
                blk = self._document.blocks.get(pl.block_key)
                if blk is None:
                    continue
                for p in blk.patches:
                    if (
                        resolve_patch_fabric(self._document, layer, ck, p.patch_index)
                        == target_fab_id
                    ):
                        targets.append((ck, p.patch_index))

        for ck, pidx in targets:
            pl = layer.cells[ck]
            if transform is None:
                if pidx in pl.fussy_cuts:
                    del pl.fussy_cuts[pidx]
                    changed += 1
            else:
                pl.fussy_cuts[pidx] = copy.deepcopy(transform)
                changed += 1

        if changed > 0:
            self._mark_modified_and_redraw("Fussy Cut Fabric")
        return changed

    def open_fussy_cut_for_grid_patch(
        self, layer_id: str, cell_key: str, patch_index: int
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, GridLayer):
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        placement = layer.cells.get(cell_key)
        if placement is None or placement.block_key not in self._document.blocks:
            return False
        fab_id = resolve_patch_fabric(self._document, layer, cell_key, patch_index)
        if fab_id is None or fab_id not in self._document.fabrics:
            self.statusBar().showMessage(
                "Assign a fabric to this patch before fussy cutting.", 2500
            )
            return False
        fabric = self._document.fabrics[fab_id]
        block = self._document.blocks[placement.block_key]
        patch = next((p for p in block.patches if p.patch_index == patch_index), None)
        if patch is None:
            return False

        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        cell_poly = geom.cell_polygon(cell_key)
        unclipped = (
            geom.unclipped_cell_polygon(cell_key)
            if hasattr(geom, "unclipped_cell_polygon")
            else cell_poly
        )
        clip_poly = geom.clip_polygon() if hasattr(geom, "clip_polygon") else None
        patch_pts = map_patch_to_cell(
            patch.points,
            unclipped,
            rotation_deg=placement.rotation_deg,
            flip_h=placement.flip_h,
            flip_v=placement.flip_v,
            clip_polygon=clip_poly,
            geometry_family=block.geometry_family,
        )
        if len(patch_pts) < 3:
            return False

        dlg = FussyCutDialog(
            fabric=fabric,
            patch_points_in=patch_pts,
            initial_transform=placement.fussy_cuts.get(patch_index),
            seam_allowance_in=self._document.seam_allowance_in,
            allow_block_scope=True,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FussyCutDialog.DialogCode.Accepted:
            return False
        self._apply_fussy_cut_dialog_result(fabric_key=fab_id, dlg=dlg)
        count = self.apply_fussy_cut_grid_patch(
            layer_id,
            cell_key,
            patch_index,
            dlg.result_transform(),
            scope=dlg.apply_scope,
        )
        if count == 0 and dlg.fabric_image_changed:
            self._mark_modified_and_redraw("Update Fabric Swatch")
        self.statusBar().showMessage(
            f"Updated fussy cut on {max(1, count)} patch(es).", 2500
        )
        return True

    def open_fussy_cut_for_floating_patch(
        self, layer_id: str, item_id: str, patch_index: int
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, (FreeformLayer, GridLayer)):
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        fb = (
            layer.get_block(item_id)
            if isinstance(layer, FreeformLayer)
            else layer.get_modular_block(item_id)
        )
        block = self._document.blocks.get(fb.block_key)
        if block is None:
            return False
        fab_id = resolve_floating_patch_fabric(self._document, layer, item_id, patch_index)
        if fab_id is None or fab_id not in self._document.fabrics:
            self.statusBar().showMessage(
                "Assign a fabric to this patch before fussy cutting.", 2500
            )
            return False
        patch = next((p for p in block.patches if p.patch_index == patch_index), None)
        if patch is None:
            return False
        patch_pts = map_patch_to_cell(
            patch.points,
            fb.cell_polygon(),
            flip_h=fb.flip_h,
            flip_v=fb.flip_v,
            geometry_family=block.geometry_family,
        )
        if len(patch_pts) < 3:
            return False

        dlg = FussyCutDialog(
            fabric=self._document.fabrics[fab_id],
            patch_points_in=patch_pts,
            initial_transform=fb.fussy_cuts.get(patch_index),
            seam_allowance_in=self._document.seam_allowance_in,
            allow_block_scope=True,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FussyCutDialog.DialogCode.Accepted:
            return False
        self._apply_fussy_cut_dialog_result(fabric_key=fab_id, dlg=dlg)
        res = dlg.result_transform()
        blocks_list = layer.blocks if isinstance(layer, FreeformLayer) else layer.modular_blocks
        scope = dlg.apply_scope
        if scope == FussyCutApplyScope.PATCH:
            target_pairs = [(fb, patch_index)]
        elif scope == FussyCutApplyScope.SAME_BLOCK_PATCH:
            target_pairs = [(b, patch_index) for b in blocks_list if b.block_key == fb.block_key]
        else:
            target_pairs = []
            for b in blocks_list:
                b_def = self._document.blocks.get(b.block_key)
                if b_def is None:
                    continue
                for p in b_def.patches:
                    if (
                        resolve_floating_patch_fabric(self._document, layer, b.id, p.patch_index)
                        == fab_id
                    ):
                        target_pairs.append((b, p.patch_index))
        for target_fb, pidx in target_pairs:
            if res is None:
                target_fb.fussy_cuts.pop(pidx, None)
            else:
                target_fb.fussy_cuts[pidx] = copy.deepcopy(res)
        self._mark_modified_and_redraw("Fussy Cut Fabric")
        return True

    def open_fussy_cut_for_freeform_polygon(self, layer_id: str, poly_id: str) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer):
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        poly = layer.get_polygon(poly_id)
        fab_id = poly.fabric_id
        if fab_id is None or fab_id not in self._document.fabrics:
            self.statusBar().showMessage(
                "Assign a fabric to this shape before fussy cutting.", 2500
            )
            return False
        dlg = FussyCutDialog(
            fabric=self._document.fabrics[fab_id],
            patch_points_in=poly.world_points(),
            initial_transform=poly.fussy_cut,
            seam_allowance_in=self._document.seam_allowance_in,
            allow_block_scope=False,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FussyCutDialog.DialogCode.Accepted:
            return False
        self._apply_fussy_cut_dialog_result(fabric_key=fab_id, dlg=dlg)
        res = dlg.result_transform()
        targets = (
            [p for p in layer.polygons if p.fabric_id == fab_id]
            if dlg.apply_scope == FussyCutApplyScope.FABRIC_LAYER
            else [poly]
        )
        for p in targets:
            p.fussy_cut = copy.deepcopy(res) if res is not None else None
        self._mark_modified_and_redraw("Fussy Cut Fabric")
        return True

    def open_fussy_cut_for_fpp_piece(
        self, layer_id: str, section_id: str, piece_number: int
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FPPLayer):
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        sec = layer.get_section(section_id)
        piece = sec.get_piece(piece_number)
        fab_id = piece.fabric_id
        if fab_id is None or fab_id not in self._document.fabrics:
            self.statusBar().showMessage(
                "Assign a fabric to this FPP piece before fussy cutting.", 2500
            )
            return False
        pts_in = next(
            (pts for p, pts in world_fpp_piece_polygons(sec) if p.piece_number == piece_number),
            None,
        )
        if not pts_in or len(pts_in) < 3:
            return False
        dlg = FussyCutDialog(
            fabric=self._document.fabrics[fab_id],
            patch_points_in=pts_in,
            initial_transform=piece.fussy_cut,
            seam_allowance_in=self._document.seam_allowance_in,
            allow_block_scope=False,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FussyCutDialog.DialogCode.Accepted:
            return False
        self._apply_fussy_cut_dialog_result(fabric_key=fab_id, dlg=dlg)
        res = dlg.result_transform()
        if dlg.apply_scope == FussyCutApplyScope.FABRIC_LAYER:
            for s in layer.sections:
                for p in s.pieces:
                    if p.fabric_id == fab_id:
                        p.fussy_cut = copy.deepcopy(res) if res is not None else None
        else:
            piece.fussy_cut = copy.deepcopy(res) if res is not None else None
        self._mark_modified_and_redraw("Fussy Cut Fabric")
        return True

    def estimate_current_yardage(
        self,
        *,
        waste_factor: float = 1.15,
        include_hidden: bool = False,
    ) -> QuiltYardageReport:
        return estimate_yardage(
            self._document,
            waste_factor=waste_factor,
            include_hidden=include_hidden,
        )

    def _on_edit_project_spec(self) -> None:
        dialog = ProjectSpecDialog(self._document, parent=self)
        if dialog.exec() == ProjectSpecDialog.DialogCode.Accepted:
            if dialog.apply_to_document():
                self._mark_modified("Update Project Spec Card")
                self.statusBar().showMessage("Updated Project Spec Card.", 2500)

    def _on_show_yardage(self) -> None:
        dialog = YardageDialog(
            self._document,
            parent=self,
            library_repo=self._library_repo,
        )
        dialog.waste_spin.setValue(self.preferences.default_waste_buffer_pct)
        dialog.stash_changed.connect(self.refresh_stash_indicators)
        dialog.checklist_changed.connect(
            lambda: self._mark_modified("Update Cutting Checklist", record_history=False)
        )
        dialog.spec_card_changed.connect(
            lambda: self._mark_modified("Update Project Spec Card")
        )
        dialog.exec()
        self.refresh_stash_indicators()

    def export_png(self, path: Path | str, *, dpi: int = 100) -> tuple[int, int]:
        dims = export_quilt_png(
            self._document,
            path,
            dpi=dpi,
            show_grid_lines=False,
            show_fpp_numbers=True,
        )
        self.statusBar().showMessage(
            f"Exported PNG ({dims[0]}×{dims[1]} px) to {Path(path).name}", 3500
        )
        return dims

    def export_svg(self, path: Path | str) -> str:
        svg = export_quilt_svg(self._document, path, show_fpp_numbers=True)
        self.statusBar().showMessage(f"Exported SVG to {Path(path).name}", 3500)
        return svg

    def export_pdf(
        self,
        path: Path | str,
        *,
        page_size: PdfPageSizeName = "letter",
        margin_in: float = 0.5,
        overlap_in: float = 0.25,
        fpp_mode: bool = False,
        mirror_fpp: bool = True,
        fpp_layer_id: str | None = None,
        fpp_section_id: str | None = None,
        include_color_fills: bool = True,
        include_assembly_guide: bool = False,
    ) -> int:
        pages = export_tiled_pdf(
            self._document,
            path,
            page_size=page_size,
            margin_in=margin_in,
            overlap_in=overlap_in,
            fpp_mode=fpp_mode,
            mirror_fpp=mirror_fpp,
            fpp_layer_id=fpp_layer_id,
            fpp_section_id=fpp_section_id,
            include_color_fills=include_color_fills,
            include_assembly_guide=include_assembly_guide,
        )
        kind = "FPP PDF" if fpp_mode else "Tiled PDF"
        self.statusBar().showMessage(
            f"Exported {kind} ({pages} page(s)) to {Path(path).name}", 3500
        )
        return pages

    def _on_export_png(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Quilt as PNG",
            f"{self._document.name}.png",
            "PNG Images (*.png);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".png"):
            selected += ".png"
        try:
            self.export_png(selected, dpi=150)
        except Exception as exc:
            QMessageBox.critical(self, "PNG Export Failed", str(exc))

    def _on_export_svg(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Quilt as SVG",
            f"{self._document.name}.svg",
            SVG_FILE_FILTER,
        )
        if not selected:
            return
        if not selected.lower().endswith(".svg"):
            selected += ".svg"
        try:
            self.export_svg(selected)
        except Exception as exc:
            QMessageBox.critical(self, "SVG Export Failed", str(exc))

    def _on_export_pdf(
        self,
        *,
        default_fpp: bool = False,
        fpp_layer_id: str | None = None,
        fpp_section_id: str | None = None,
    ) -> None:
        dialog = ExportPdfDialog(
            self._document,
            default_fpp_mode=default_fpp,
            parent=self,
        )
        if dialog.exec() != ExportPdfDialog.DialogCode.Accepted:
            return
        cfg = dialog.build_config()
        suffix = "_fpp_templates.pdf" if cfg["fpp_mode"] else "_pattern_1to1.pdf"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export 1:1 Tiled Printable PDF",
            f"{self._document.name}{suffix}",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        try:
            self.export_pdf(
                selected,
                page_size=cfg["page_size"],  # type: ignore[arg-type]
                margin_in=float(cfg["margin_in"]),  # type: ignore[arg-type]
                overlap_in=float(cfg["overlap_in"]),  # type: ignore[arg-type]
                fpp_mode=bool(cfg["fpp_mode"]),
                mirror_fpp=bool(cfg["mirror_fpp"]),
                fpp_layer_id=fpp_layer_id if cfg["fpp_mode"] else None,
                fpp_section_id=fpp_section_id if cfg["fpp_mode"] else None,
                include_color_fills=bool(cfg["include_color_fills"]),
                include_assembly_guide=bool(cfg.get("include_assembly_guide", True)),
            )
        except Exception as exc:
            QMessageBox.critical(self, "PDF Export Failed", str(exc))

    def export_portable_bundle(self, path: Path | str) -> Path:
        out = save_portable_project(self._document, path)
        self.statusBar().showMessage(f"Exported portable bundle to {out.name}", 3500)
        return out

    def _on_export_portable_bundle(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Portable Quilt Bundle (.gracie ZIP)",
            f"{self._document.name}_portable.gracie",
            GRACIE_FILE_FILTER,
        )
        if not selected:
            return
        if not selected.lower().endswith(".gracie"):
            selected += ".gracie"
        try:
            self.export_portable_bundle(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Bundle Export Failed", str(exc))

    def _on_export_fpp_section_pdf(self, layer_id: str, section_id: str) -> None:
        self._on_export_pdf(
            default_fpp=True,
            fpp_layer_id=layer_id,
            fpp_section_id=section_id,
        )

    # ------------------------------------------------------------------
    # File operations (New / Open / Save / Save As)
    # ------------------------------------------------------------------

    def load_document(self, document: QuiltDocument, *, file_path: Path | None = None) -> None:
        self._document = document
        self._current_file = file_path
        self._is_modified = False
        self._refresh_palette()
        self.canvas.set_document(self._document, fit_view=True)
        self.set_display_units(self._document.display_units, record_history=False)
        self._refresh_layers_panel()
        self.history.reset(
            self._document,
            active_layer_id=self.canvas.active_layer_id,
            label="Opened" if file_path else "New Quilt",
        )
        self._sync_history_actions()
        if file_path is not None:
            self._recent_files.add(file_path)
            self._refresh_recent_files_menu()
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()

    def open_file(self, path: Path | str) -> bool:
        target = Path(path)
        try:
            doc = load_project(target)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Failed to Open Quilt",
                f"Could not open '{target}':\n{exc}",
            )
            return False
        self.load_document(doc, file_path=target)
        self.statusBar().showMessage(f"Opened {target.name}", 3000)
        return True

    def save_file(self, path: Path | str | None = None) -> bool:
        target = Path(path) if path is not None else self._current_file
        if target is None:
            return self._on_file_save_as()
        if target.suffix.lower() != ".gracie":
            target = target.with_suffix(".gracie")
        try:
            save_project(self._document, target)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Failed to Save Quilt",
                f"Could not save '{target}':\n{exc}",
            )
            return False
        self._current_file = target
        self._is_modified = False
        self._recent_files.add(target)
        self._refresh_recent_files_menu()
        self._autosave.clear_recovery()
        self._update_window_title()
        self.update_live_stash_meter()
        self._refresh_place_block_coloring_bar()
        self.statusBar().showMessage(f"Saved {target.name}", 3000)
        return True

    def _confirm_discard_changes(self) -> bool:
        if not self._is_modified:
            return True
        choice = QMessageBox.question(
            self,
            "Unsaved Changes",
            f"Save changes to '{self._document.name}' before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Save:
            return self.save_file()
        if choice == QMessageBox.StandardButton.Discard:
            return True
        return False

    def _on_file_new(
        self,
        _checked: bool = False,
        *,
        initial_grid_type: str = "modular",
    ) -> None:
        if not self._confirm_discard_changes():
            return
        dialog = NewQuiltDialog(self, initial_grid_type=initial_grid_type)
        if dialog.exec() == NewQuiltDialog.DialogCode.Accepted:
            self.load_document(dialog.build_document(), file_path=None)

    def _on_file_open(self) -> None:
        if not self._confirm_discard_changes():
            return
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Open Quilt Project",
            str(self._current_file.parent) if self._current_file else "",
            GRACIE_FILE_FILTER,
        )
        if selected:
            self.open_file(selected)

    def _on_file_open_example(self) -> None:
        from gracie_blue.paths import examples_dir

        ex_dir = examples_dir()
        if ex_dir is None:
            QMessageBox.information(
                self,
                "Example Quilts Not Found",
                "Bundled example quilts were not found alongside this installation.",
            )
            return
        if not self._confirm_discard_changes():
            return
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Open Example Quilt",
            str(ex_dir),
            GRACIE_FILE_FILTER,
        )
        if selected:
            self.open_file(selected)

    def _on_file_save(self) -> bool:
        return self.save_file()

    def _on_file_save_as(self) -> bool:
        default_dir = (
            str(self._current_file)
            if self._current_file
            else f"{self._document.name}.gracie"
        )
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Save Quilt Project",
            default_dir,
            GRACIE_FILE_FILTER,
        )
        if not selected:
            return False
        return self.save_file(selected)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._confirm_discard_changes():
            event.ignore()
            return
        self.save_studio_settings()
        self._autosave_timer.stop()
        self._autosave.clear_recovery()
        if self._temp_session_dir is not None and self._temp_session_dir.exists():
            import shutil

            shutil.rmtree(self._temp_session_dir, ignore_errors=True)
        if self._owns_repo:
            self._library_repo.close()
        event.accept()
