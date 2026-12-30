from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QToolBar,
)

from gracie_blue.geometry import (
    is_fabric_only_grid,
    is_modular_grid,
)
from gracie_blue.models import (
    Block,
    GridLayer,
)
from gracie_blue.operations import (
    RecolorScope,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.color_harmony_dialog import ValueDistributionBarWidget
from gracie_blue.ui.main_window.constants import (
    SCOPE_HINTS,
    TOOL_HINTS,
    TOOL_TOOLTIPS,
)
from gracie_blue.ui.tool_options import FreeformDrawMode, ToolOptionsBar


class MainWindowMenusMixin:
    """MainWindowMenusMixin for MainWindow."""

    def _create_menus(self) -> None:
        all_menus: list[QMenu] = []

        file_menu = self.menuBar().addMenu("&File")
        all_menus.append(file_menu)
        file_menu.addAction(self.action_start_screen)
        file_menu.addAction(self.action_new)
        file_menu.addAction(self.action_open)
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
        export_menu.addAction(self.action_export_cutter_sheets)
        export_menu.addSeparator()
        export_menu.addAction(self.action_export_portable)
        file_menu.addSeparator()
        file_menu.addAction(self.action_quit)

        edit_menu = self.menuBar().addMenu("&Edit")
        all_menus.append(edit_menu)
        edit_menu.addAction(self.action_undo)
        edit_menu.addAction(self.action_redo)
        edit_menu.addAction(self.action_save_snapshot)
        edit_menu.addAction(self.action_clear_history)
        edit_menu.addSeparator()
        edit_menu.addAction(self.action_copy_cells)
        edit_menu.addAction(self.action_paste_cells)
        edit_menu.addAction(self.action_duplicate_freeform)
        edit_menu.addSeparator()
        layout_helpers_menu = edit_menu.addMenu("Layout &Helpers")
        all_menus.append(layout_helpers_menu)
        layout_helpers_menu.addAction(self.action_pattern_layout)
        layout_helpers_menu.addAction(self.action_alternating_layout)
        layout_helpers_menu.addAction(self.action_scrappy_randomize)
        sym_menu = layout_helpers_menu.addMenu("Apply &Symmetry to Selection")
        all_menus.append(sym_menu)
        sym_menu.addAction(self.action_sym_pinwheel)
        sym_menu.addAction(self.action_sym_mirror_h)
        sym_menu.addAction(self.action_sym_mirror_v)
        sym_menu.addAction(self.action_sym_mirror_4way)
        layout_helpers_menu.addSeparator()
        layout_helpers_menu.addAction(self.action_modular_fill_quilt)
        layout_helpers_menu.addAction(self.action_modular_fill_row)
        layout_helpers_menu.addAction(self.action_modular_fill_col)

        layer_menu = self.menuBar().addMenu("&Layer")
        all_menus.append(layer_menu)
        layer_menu.addAction(self.action_add_layer)
        layer_menu.addAction(self.action_add_custom_grid)
        layer_menu.addAction(self.action_convert_to_modular)
        layer_menu.addAction(self.action_duplicate_layer)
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
        color_tools_menu.addAction(self.action_new_palette)
        color_tools_menu.addAction(self.action_save_quilt_palette)
        color_tools_menu.addSeparator()
        color_tools_menu.addAction(self.action_colorways)
        color_tools_menu.addAction(self.action_compare_colorways)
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
        planning_menu.addSeparator()
        planning_menu.addAction(self.action_preflight_check)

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
        fpp_sub.addAction(self.action_duplicate_fpp)
        fpp_sub.addSeparator()
        fpp_sub.addAction(self.action_import_fpp_pack)
        fpp_sub.addAction(self.action_export_fpp_pack)

        motifs_sub = library_menu.addMenu("Appliqué &Motifs")
        all_menus.append(motifs_sub)
        motifs_sub.addAction(self.action_motif_designer)
        motifs_sub.addSeparator()
        motifs_sub.addAction(self.action_import_motif_pack)
        motifs_sub.addAction(self.action_export_motif_pack)

        fabrics_sub = library_menu.addMenu("Fabrics && &Swatches")
        all_menus.append(fabrics_sub)
        fabrics_sub.addAction(self.action_fabric_manager)
        fabrics_sub.addSeparator()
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
        guides_menu.addAction(self.action_toggle_fpp_numbers)
        guides_menu.addAction(self.action_toggle_rulers)
        guides_menu.addAction(self.action_toggle_snap_guides)
        guides_menu.addSeparator()
        guides_menu.addAction(self.action_toggle_grayscale)
        guides_menu.addAction(self.action_toggle_realism)
        guides_menu.addAction(self.action_quilting_overlay)
        view_menu.addSeparator()

        self.workspace_menu = view_menu.addMenu("&Workspace")
        all_menus.append(self.workspace_menu)
        self._rebuild_workspace_menu()

        panels_menu = view_menu.addMenu("&Panels && Toolbars")
        all_menus.append(panels_menu)
        panels_menu.addAction(self.tools_toolbar.toggleViewAction())
        panels_menu.addAction(self.studios_toolbar.toggleViewAction())
        panels_menu.addAction(self.options_toolbar.toggleViewAction())
        snap_tb_menu = panels_menu.addMenu("Toolbar &Docking")
        all_menus.append(snap_tb_menu)
        for tb_label, tb_obj, areas in (
            (
                "Tools",
                self.tools_toolbar,
                (
                    ("Canvas Inside Left", Qt.ToolBarArea.LeftToolBarArea),
                    ("Canvas Inside Right", Qt.ToolBarArea.RightToolBarArea),
                    ("Canvas Top", Qt.ToolBarArea.TopToolBarArea),
                    ("Canvas Bottom", Qt.ToolBarArea.BottomToolBarArea),
                ),
            ),
            (
                "Designers && Studios",
                self.studios_toolbar,
                (
                    ("Canvas Top", Qt.ToolBarArea.TopToolBarArea),
                    ("Canvas Bottom", Qt.ToolBarArea.BottomToolBarArea),
                    ("Canvas Inside Left", Qt.ToolBarArea.LeftToolBarArea),
                    ("Canvas Inside Right", Qt.ToolBarArea.RightToolBarArea),
                ),
            ),
            (
                "Tool Options",
                self.options_toolbar,
                (
                    ("Canvas Top", Qt.ToolBarArea.TopToolBarArea),
                    ("Canvas Bottom", Qt.ToolBarArea.BottomToolBarArea),
                ),
            ),
        ):
            tb_sub = snap_tb_menu.addMenu(tb_label)
            all_menus.append(tb_sub)
            for edge_label, area in areas:
                act = tb_sub.addAction(f"Snap to {edge_label}")
                act.setToolTip(f"Dock the {tb_label.replace('&&', '&')} bar along {edge_label}")
                act.triggered.connect(
                    lambda _c=False, tb=tb_obj, ar=area: self.snap_toolbar_to_canvas_edge(tb, ar)
                )
        panels_menu.addSeparator()
        left_panels_header = panels_menu.addAction("Left Panels (Library && Assets)")
        left_panels_header.setEnabled(False)
        panels_menu.addAction(self.blocks_dock.toggleViewAction())
        panels_menu.addAction(self.fpp_dock.toggleViewAction())
        panels_menu.addAction(self.motifs_dock.toggleViewAction())
        panels_menu.addAction(self.fabrics_dock.toggleViewAction())
        panels_menu.addAction(self.colors_dock.toggleViewAction())
        panels_menu.addAction(self.palettes_dock.toggleViewAction())
        panels_menu.addSeparator()
        right_panels_header = panels_menu.addAction("Right Panels (Layout && Inspector)")
        right_panels_header.setEnabled(False)
        panels_menu.addAction(self.layers_dock.toggleViewAction())
        panels_menu.addAction(self.history_dock.toggleViewAction())
        panels_menu.addAction(self.properties_dock.toggleViewAction())
        panels_menu.addAction(self.transform_dock.toggleViewAction())
        panels_menu.addAction(self.quilt_dock.toggleViewAction())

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

    def _rebuild_workspace_menu(self) -> None:
        menu = self.workspace_menu
        menu.clear()
        menu.setToolTipsVisible(True)
        for act, key in (
            (self.action_ws_design, "design"),
            (self.action_ws_compact, "compact"),
            (self.action_ws_wide, "wide"),
            (self.action_ws_color_value, "color_value"),
        ):
            act.setCheckable(True)
            act.setChecked(self._workspace_preset == key and not self._canvas_focus_active)
            menu.addAction(act)
        menu.addSeparator()
        menu.addAction(self.action_ws_canvas_focus)

        saved_layouts = self._workspace_store.list_layouts()
        if saved_layouts:
            menu.addSeparator()
            hdr = menu.addAction("Saved Layouts")
            hdr.setEnabled(False)
            for layout in saved_layouts:
                c_act = menu.addAction(layout.name)
                c_act.setCheckable(True)
                c_act.setChecked(
                    self._workspace_preset.lower() == f"custom:{layout.name.lower()}"
                    and not self._canvas_focus_active
                )
                c_act.triggered.connect(
                    lambda _c=False, lname=layout.name: self.load_custom_workspace(lname)
                )

        menu.addSeparator()
        menu.addAction(self.action_ws_save_layout)
        menu.addAction(self.action_ws_manage_layouts)
        menu.addAction(self.action_ws_reset_layout)

    def snap_toolbar_to_canvas_edge(
        self,
        toolbar: QToolBar,
        area: Qt.ToolBarArea,
    ) -> bool:
        """Snap a studio toolbar directly to an inside/top/bottom edge around the canvas."""
        if not bool(toolbar.allowedAreas() & area):
            return False
        ws = self.canvas_workspace
        if self.toolBarArea(toolbar) != Qt.ToolBarArea.NoToolBarArea:
            self.removeToolBar(toolbar)
        ws.removeToolBarBreak(toolbar)
        ws.addToolBar(area, toolbar)
        # Keep Studios and Tool Options cleanly stacked on separate rows when sharing Top/Bottom
        if area in (Qt.ToolBarArea.TopToolBarArea, Qt.ToolBarArea.BottomToolBarArea):
            studios_area = ws.toolBarArea(self.studios_toolbar)
            options_area = ws.toolBarArea(self.options_toolbar)
            if studios_area == area and options_area == area:
                ws.removeToolBarBreak(self.studios_toolbar)
                ws.removeToolBarBreak(self.options_toolbar)
                ws.addToolBar(area, self.studios_toolbar)
                ws.addToolBarBreak(area)
                ws.addToolBar(area, self.options_toolbar)
        toolbar.setVisible(True)
        return True

    def _on_studios_toolbar_orientation_changed(self, orientation: Qt.Orientation) -> None:
        if orientation == Qt.Orientation.Vertical:
            self.studios_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        else:
            self.studios_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

    def _on_toolbar_context_menu(self, toolbar: QToolBar, pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        areas = (
            ("Snap to Canvas Inside Left", Qt.ToolBarArea.LeftToolBarArea),
            ("Snap to Canvas Inside Right", Qt.ToolBarArea.RightToolBarArea),
            ("Snap to Canvas Top", Qt.ToolBarArea.TopToolBarArea),
            ("Snap to Canvas Bottom", Qt.ToolBarArea.BottomToolBarArea),
        )
        for label, area in areas:
            if bool(toolbar.allowedAreas() & area):
                act = menu.addAction(label)
                act.setCheckable(True)
                act.setChecked(self.canvas_workspace.toolBarArea(toolbar) == area)
                act.setToolTip(f"{label} around the quilt canvas")
                act.triggered.connect(
                    lambda _c=False, tb=toolbar, ar=area: self.snap_toolbar_to_canvas_edge(tb, ar)
                )
        menu.exec(toolbar.mapToGlobal(pos))

    def _create_toolbar(self) -> None:
        host = self.canvas_workspace
        # 1. Movable / floatable Tools toolbar docked along the canvas inside edge
        self.tools_toolbar = QToolBar("Tools", host)
        self.tools_toolbar.setObjectName("CanvasToolsToolBar")
        self.tools_toolbar.setMovable(True)
        self.tools_toolbar.setFloatable(True)
        self.tools_toolbar.setAllowedAreas(Qt.ToolBarArea.AllToolBarAreas)
        self.tools_toolbar.setIconSize(QSize(20, 20))
        self.tools_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.tools_toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tools_toolbar.customContextMenuRequested.connect(
            lambda pos: self._on_toolbar_context_menu(self.tools_toolbar, pos)
        )
        host.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.tools_toolbar)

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

        # 2. Dedicated Designers & Studios quick-launch toolbar (movable/floatable)
        self.studios_toolbar = QToolBar("Designers & Studios", host)
        self.studios_toolbar.setObjectName("CanvasStudiosToolBar")
        self.studios_toolbar.setMovable(True)
        self.studios_toolbar.setFloatable(True)
        self.studios_toolbar.setAllowedAreas(Qt.ToolBarArea.AllToolBarAreas)
        self.studios_toolbar.setIconSize(QSize(16, 16))
        self.studios_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.studios_toolbar.orientationChanged.connect(
            self._on_studios_toolbar_orientation_changed
        )
        self.studios_toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.studios_toolbar.customContextMenuRequested.connect(
            lambda pos: self._on_toolbar_context_menu(self.studios_toolbar, pos)
        )
        self.studios_toolbar.addAction(self.action_design_block)
        self.studios_toolbar.addAction(self.action_fpp_designer)
        self.studios_toolbar.addAction(self.action_motif_designer)
        self.studios_toolbar.addAction(self.action_fabric_manager)
        self.studios_toolbar.addAction(self.action_photo_to_quilt)
        self.studios_toolbar.addSeparator()
        self.studios_toolbar.addAction(self.action_stash_planner)
        self.studios_toolbar.addAction(self.action_hero_palette)
        self.studios_toolbar.addAction(self.action_colorways)
        self.studios_toolbar.addSeparator()
        self.studios_toolbar.addAction(self.action_yardage)
        host.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.studios_toolbar)
        host.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)

        # 3. Context-sensitive Tool Options toolbar (horizontally scrollable so docks fit cleanly)
        self.options_toolbar = QToolBar("Tool Options", host)
        self.options_toolbar.setObjectName("CanvasOptionsToolBar")
        self.options_toolbar.setMovable(True)
        self.options_toolbar.setFloatable(True)
        self.options_toolbar.setAllowedAreas(
            Qt.ToolBarArea.TopToolBarArea | Qt.ToolBarArea.BottomToolBarArea
        )
        self.options_toolbar.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.options_toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.options_toolbar.customContextMenuRequested.connect(
            lambda pos: self._on_toolbar_context_menu(self.options_toolbar, pos)
        )
        self.tool_options = ToolOptionsBar(self)
        self.options_scroll_area = QScrollArea(self.options_toolbar)
        self.options_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.options_scroll_area.setWidgetResizable(True)
        self.options_scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.options_scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.options_scroll_area.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.options_scroll_area.setMinimumWidth(160)
        self.options_scroll_area.setFixedHeight(48)
        self.options_scroll_area.setWidget(self.tool_options)
        self.options_toolbar.addWidget(self.options_scroll_area)
        host.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.options_toolbar)

    def _create_status_bar(self) -> None:
        self._hint_label = QLabel()
        self._coords_label = QLabel('0.0" × 0.0"')
        self._coords_label.setProperty("role", "numeric")
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(25, 400)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(110)
        self.zoom_slider.setToolTip("Canvas Zoom (25% – 400%)")
        self.zoom_slider.valueChanged.connect(self._on_zoom_slider_changed)
        self._zoom_label = QLabel("100%")
        self._zoom_label.setProperty("role", "numeric")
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
        if is_mod:
            active_blk = self.palette.active_placeable_block()
            if (
                active_blk is not None
                and active_blk.is_fpp
                and self.tool_options.fpp_use_suggested_size()
            ):
                eff_sugg = active_blk.effective_suggested_size_in()
                if eff_sugg is not None:
                    self.tool_options.set_active_fpp_suggested_size(
                        eff_sugg,
                        reset_to_suggested=True,
                    )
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
        if hasattr(self, "_refresh_block_fpp_properties"):
            self._refresh_block_fpp_properties()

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
        if hasattr(self, "_refresh_block_fpp_properties"):
            self._refresh_block_fpp_properties()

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
        self.canvas.set_fussy_cut_loupe_mode(active)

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
        if hasattr(self, "_refresh_block_fpp_properties"):
            self._refresh_block_fpp_properties()
