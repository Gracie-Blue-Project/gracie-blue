from __future__ import annotations

import base64
import copy

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtWidgets import QDockWidget, QInputDialog, QMessageBox, QTabBar, QWidget

from gracie_blue.models import (
    DisplayUnits,
)
from gracie_blue.operations import (
    format_length,
)
from gracie_blue.ui.help_dialog import AboutGracieBlueDialog, UserGuideDialog
from gracie_blue.ui.icons import render_tool_icon, render_ui_icon
from gracie_blue.ui.settings_dialog import SettingsDialog, StudioPreferences
from gracie_blue.ui.start_screen import (
    ShortcutsDialog,
    StartScreenDialog,
)
from gracie_blue.ui.theme import ThemeName, build_studio_stylesheet, get_studio_palette
from gracie_blue.ui.workspace_layouts import (
    SavedWorkspaceLayout,
    WorkspaceManagerDialog,
)

WINDOW_STATE_VERSION = 4
CANVAS_WORKSPACE_STATE_VERSION = 2


class MainWindowSettingsMixin:
    """MainWindowSettingsMixin for MainWindow."""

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
        if hasattr(self, "_refresh_stash_meter"):
            self._refresh_stash_meter()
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
        self.action_fpp_designer.setIcon(render_tool_icon("fpp_designer", dark_mode=dark_mode))
        self.action_motif_designer.setIcon(render_tool_icon("motif_designer", dark_mode=dark_mode))
        self.action_fabric_manager.setIcon(render_tool_icon("fabric_manager", dark_mode=dark_mode))
        self.action_photo_to_quilt.setIcon(render_tool_icon("photo_quilt", dark_mode=dark_mode))
        self.action_stash_planner.setIcon(render_tool_icon("stash_planner", dark_mode=dark_mode))
        self.action_hero_palette.setIcon(render_tool_icon("hero_palette", dark_mode=dark_mode))
        self.action_colorways.setIcon(render_tool_icon("colorways", dark_mode=dark_mode))
        self.action_add_border.setIcon(render_tool_icon("add_border", dark_mode=dark_mode))
        self.action_fussy_cut_mode.setIcon(render_tool_icon("fussy_cut", dark_mode=dark_mode))
        self.action_toggle_seams.setIcon(render_tool_icon("seams", dark_mode=dark_mode))
        self.action_toggle_grayscale.setIcon(render_tool_icon("grayscale", dark_mode=dark_mode))
        self.action_yardage.setIcon(render_tool_icon("yardage", dark_mode=dark_mode))
        self.action_undo.setIcon(render_ui_icon("undo", size=22, dark_mode=dark_mode))
        self.action_redo.setIcon(render_ui_icon("redo", size=22, dark_mode=dark_mode))
        self.action_save_snapshot.setIcon(render_ui_icon("snapshot", size=22, dark_mode=dark_mode))
        self.action_clear_history.setIcon(render_ui_icon("clear", size=22, dark_mode=dark_mode))
        self.action_zoom_in.setIcon(render_ui_icon("zoom_in", size=22, dark_mode=dark_mode))
        self.action_zoom_out.setIcon(render_ui_icon("zoom_out", size=22, dark_mode=dark_mode))
        self.action_fit_view.setIcon(render_ui_icon("zoom_fit", size=22, dark_mode=dark_mode))

    def _build_compact_dock_switchers(self) -> None:
        """Create per-dock zero-scroll 2-row pill switchers shown in Compact workspace."""
        from gracie_blue.ui.main_window.dock_switcher import CompactDockSwitcherBar

        self._left_switcher_rows = (
            (("Blocks", self.blocks_dock), ("FPP", self.fpp_dock), ("Motifs", self.motifs_dock)),
            (
                ("Fabrics", self.fabrics_dock),
                ("Colors", self.colors_dock),
                ("Palettes", self.palettes_dock),
            ),
        )
        self._right_switcher_rows = (
            (
                ("Layers", self.layers_dock),
                ("History", self.history_dock),
                ("Inspector", self.properties_dock),
            ),
            (("Transform", self.transform_dock), ("Quilt", self.quilt_dock)),
        )
        self._compact_switchers: dict[str, CompactDockSwitcherBar] = {}
        self._slim_titles: dict[str, QWidget] = {}
        for dock in (
            self.blocks_dock,
            self.fpp_dock,
            self.motifs_dock,
            self.fabrics_dock,
            self.colors_dock,
            self.palettes_dock,
        ):
            sw = CompactDockSwitcherBar(self._left_switcher_rows, parent=dock)
            sw.hide()
            self._compact_switchers[dock.objectName()] = sw
        for dock in (
            self.layers_dock,
            self.history_dock,
            self.properties_dock,
            self.transform_dock,
            self.quilt_dock,
        ):
            sw = CompactDockSwitcherBar(self._right_switcher_rows, parent=dock)
            sw.hide()
            self._compact_switchers[dock.objectName()] = sw
        # Keep representative references for tests & inspection
        self.left_compact_switcher = self._compact_switchers[self.blocks_dock.objectName()]
        self.right_compact_switcher = self._compact_switchers[self.layers_dock.objectName()]

    def _sync_dock_chrome(self) -> None:
        """Eliminate redundant title bars under tabs and show zero-scroll pills in Compact."""
        if not hasattr(self, "_compact_switchers"):
            return
        is_compact = self._workspace_preset == "compact"
        for dock in self._all_studio_docks().values():
            key = dock.objectName()
            switcher = self._compact_switchers.get(key)
            if dock.isFloating():
                if dock.titleBarWidget() is not None:
                    dock.setTitleBarWidget(None)
                if switcher is not None:
                    switcher.hide()
                continue
            tabified = bool(self.tabifiedDockWidgets(dock))
            if is_compact and tabified:
                if switcher is not None and dock.titleBarWidget() is not switcher:
                    dock.setTitleBarWidget(switcher)
                if switcher is not None:
                    switcher.show()
                    switcher.sync_active_states()
            elif tabified:
                slim = self._slim_titles.get(key)
                if slim is None:
                    slim = QWidget(dock)
                    slim.setFixedHeight(2)
                    self._slim_titles[key] = slim
                if dock.titleBarWidget() is not slim:
                    dock.setTitleBarWidget(slim)
                if switcher is not None:
                    switcher.hide()
            else:
                if dock.titleBarWidget() is not None:
                    dock.setTitleBarWidget(None)
                if switcher is not None:
                    switcher.hide()

        for tb in self.findChildren(QTabBar):
            if tb.parent() is self:
                tb.setElideMode(Qt.TextElideMode.ElideNone)
                tb.setExpanding(True)
                tb.setUsesScrollButtons(True)
                hide_bar = is_compact
                tb.setMaximumHeight(0 if hide_bar else 16777215)
                tb.setVisible(not hide_bar)

    def _configure_dock_tab_bars(self) -> None:
        """Ensure dock tab bars expand cleanly without eliding tab names."""
        self._sync_dock_chrome()

    def _all_studio_docks(self) -> dict[str, QDockWidget]:
        return {
            "blocks": self.blocks_dock,
            "fpp": self.fpp_dock,
            "motifs": self.motifs_dock,
            "fabrics": self.fabrics_dock,
            "colors": self.colors_dock,
            "palettes": self.palettes_dock,
            "layers": self.layers_dock,
            "history": self.history_dock,
            "properties": self.properties_dock,
            "transform": self.transform_dock,
            "quilt": self.quilt_dock,
        }

    def _apply_default_dock_layout(self, preset: str = "design") -> None:
        """Arrange the 10 independent studio docks into a built-in workspace layout."""
        docks = self._all_studio_docks()
        for dock in docks.values():
            self.removeDockWidget(dock)

        left_docks = [
            self.blocks_dock,
            self.fpp_dock,
            self.motifs_dock,
            self.fabrics_dock,
            self.colors_dock,
            self.palettes_dock,
        ]
        right_docks = [
            self.layers_dock,
            self.history_dock,
            self.properties_dock,
            self.transform_dock,
            self.quilt_dock,
        ]
        for dock in left_docks:
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        for dock in right_docks:
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        for dock in docks.values():
            dock.setFloating(False)
            dock.setVisible(True)

        if preset == "compact":
            for dock in (
                self.fpp_dock,
                self.motifs_dock,
                self.fabrics_dock,
                self.colors_dock,
                self.palettes_dock,
            ):
                self.tabifyDockWidget(self.blocks_dock, dock)
            for dock in (
                self.properties_dock,
                self.transform_dock,
                self.history_dock,
                self.quilt_dock,
            ):
                self.tabifyDockWidget(self.layers_dock, dock)
            self.blocks_dock.raise_()
            self.layers_dock.raise_()
            self._configure_dock_tab_bars()
            return

        if preset == "wide":
            self.splitDockWidget(self.blocks_dock, self.fabrics_dock, Qt.Orientation.Vertical)
            self.tabifyDockWidget(self.blocks_dock, self.fpp_dock)
            self.tabifyDockWidget(self.blocks_dock, self.motifs_dock)
            self.tabifyDockWidget(self.fabrics_dock, self.colors_dock)
            self.tabifyDockWidget(self.fabrics_dock, self.palettes_dock)

            self.splitDockWidget(self.layers_dock, self.properties_dock, Qt.Orientation.Horizontal)
            self.tabifyDockWidget(self.layers_dock, self.history_dock)
            self.tabifyDockWidget(self.properties_dock, self.transform_dock)
            self.tabifyDockWidget(self.properties_dock, self.quilt_dock)
            self.resizeDocks(
                [self.blocks_dock, self.fabrics_dock], [270, 440], Qt.Orientation.Vertical
            )
            self.resizeDocks(
                [self.layers_dock, self.properties_dock], [240, 270], Qt.Orientation.Horizontal
            )
            self.blocks_dock.raise_()
            self.fabrics_dock.raise_()
            self.layers_dock.raise_()
            self.properties_dock.raise_()
            self._configure_dock_tab_bars()
            return

        # Default ("design"): 2-stack left + 2-stack right
        self.splitDockWidget(self.blocks_dock, self.fabrics_dock, Qt.Orientation.Vertical)
        self.tabifyDockWidget(self.blocks_dock, self.fpp_dock)
        self.tabifyDockWidget(self.blocks_dock, self.motifs_dock)
        self.tabifyDockWidget(self.fabrics_dock, self.colors_dock)
        self.tabifyDockWidget(self.fabrics_dock, self.palettes_dock)

        self.splitDockWidget(self.layers_dock, self.properties_dock, Qt.Orientation.Vertical)
        self.tabifyDockWidget(self.layers_dock, self.history_dock)
        self.tabifyDockWidget(self.properties_dock, self.transform_dock)
        self.tabifyDockWidget(self.properties_dock, self.quilt_dock)

        self.resizeDocks([self.blocks_dock, self.fabrics_dock], [270, 440], Qt.Orientation.Vertical)
        self.resizeDocks(
            [self.layers_dock, self.properties_dock], [240, 460], Qt.Orientation.Vertical
        )
        self.resizeDocks(
            [self.blocks_dock, self.layers_dock], [262, 304], Qt.Orientation.Horizontal
        )
        self.blocks_dock.raise_()
        self.fabrics_dock.raise_()
        self.layers_dock.raise_()
        self.properties_dock.raise_()
        self._configure_dock_tab_bars()

    def apply_workspace(self, preset: str) -> None:
        """Switch between built-in workspaces or load a user-saved custom workspace layout."""
        if preset == "canvas_focus":
            if not self._canvas_focus_active:
                self.toggle_canvas_focus()
            return

        if self._canvas_focus_active:
            self._canvas_focus_active = False
            self.action_ws_canvas_focus.setChecked(False)
            self.canvas_container.set_design_wall_overlay_visible(False)
            self.canvas_container.set_rulers_visible(self._pre_focus_rulers_visible)

        if preset.startswith("custom:"):
            custom_name = preset.removeprefix("custom:")
            if self.load_custom_workspace(custom_name):
                return
            preset = "design"

        if preset in ("design", "compact", "wide"):
            self._workspace_preset = preset
            self._apply_default_dock_layout(preset)
            self.tools_toolbar.setVisible(True)
            self.studios_toolbar.setVisible(True)
            self.options_toolbar.setVisible(True)
            self.action_toggle_grayscale.setChecked(False)
            self.action_toggle_grid.setChecked(True)
            labels = {
                "design": "Workspace: Design (Default)",
                "compact": "Workspace: Compact (Single Rail)",
                "wide": "Workspace: Wide (Dual Column)",
            }
            self.statusBar().showMessage(labels[preset], 2500)
        elif preset == "color_value":
            self._workspace_preset = "color_value"
            for dock in self._all_studio_docks().values():
                dock.setVisible(True)
            self.tools_toolbar.setVisible(True)
            self.studios_toolbar.setVisible(True)
            self.options_toolbar.setVisible(True)
            self.fabrics_dock.raise_()
            self.layers_dock.raise_()
            self.properties_dock.raise_()
            self.action_toggle_grayscale.setChecked(True)
            self.action_toggle_grid.setChecked(False)
            self.statusBar().showMessage("Workspace: Color & Value Check", 2500)
        else:
            if self.load_custom_workspace(preset):
                return
            self._workspace_preset = "design"
            self._apply_default_dock_layout("design")
            self.tools_toolbar.setVisible(True)
            self.studios_toolbar.setVisible(True)
            self.options_toolbar.setVisible(True)
            self.action_toggle_grayscale.setChecked(False)
            self.action_toggle_grid.setChecked(True)
            self.statusBar().showMessage("Workspace: Design (Default)", 2500)

        self._settings.setValue("ui/workspace", self._workspace_preset)
        if hasattr(self, "workspace_menu"):
            self._rebuild_workspace_menu()
        self._configure_dock_tab_bars()

    def _sync_design_wall_bar(self) -> None:
        self.canvas_container.design_wall_bar.sync_state(
            grayscale=self.action_toggle_grayscale.isChecked(),
            grid_visible=self.action_toggle_grid.isChecked(),
            realism=self.action_toggle_realism.isChecked(),
        )

    def _step_back_design_wall(self) -> None:
        """Fit the quilt and step back (~65% zoom) to inspect balance & value from afar."""
        self.canvas.fit_quilt_in_view()
        self.canvas.set_zoom(self.canvas.current_zoom() * 0.65)

    def toggle_design_wall(self) -> None:
        """Toggle Design Wall Mode (Canvas Focus)."""
        self.toggle_canvas_focus()

    def toggle_canvas_focus(self) -> None:
        """Toggle Design Wall / Canvas Focus mode (Tab) — hide or restore panels & chrome."""
        docks = self._all_studio_docks()
        toolbars = {
            "tools": self.tools_toolbar,
            "studios": self.studios_toolbar,
            "options": self.options_toolbar,
        }
        if not self._canvas_focus_active:
            self._pre_focus_dock_visibility = {
                key: not dock.isHidden() for key, dock in docks.items()
            }
            self._pre_focus_raised_docks = [
                key for key, dock in docks.items() if dock.isVisible()
            ]
            self._pre_focus_toolbar_visibility = {
                key: tb.isVisible() for key, tb in toolbars.items()
            }
            self._pre_focus_rulers_visible = self.canvas_container.rulers_visible
            for dock in docks.values():
                dock.setVisible(False)
            for tb in toolbars.values():
                tb.setVisible(False)
            self.canvas_container.set_rulers_visible(False)
            self._sync_design_wall_bar()
            self.canvas_container.set_design_wall_overlay_visible(True)
            self._canvas_focus_active = True
            self.action_ws_canvas_focus.setChecked(True)
            self.statusBar().showMessage(
                "Design Wall Mode (press Tab or Esc to restore panels & toolbars)", 2500
            )
        else:
            self.canvas_container.set_design_wall_overlay_visible(False)
            for key, dock in docks.items():
                dock.setVisible(self._pre_focus_dock_visibility.get(key, True))
            for key in self._pre_focus_raised_docks:
                if key in docks and not docks[key].isHidden():
                    docks[key].raise_()
            for key, tb in toolbars.items():
                tb.setVisible(self._pre_focus_toolbar_visibility.get(key, True))
            self.canvas_container.set_rulers_visible(self._pre_focus_rulers_visible)
            self._canvas_focus_active = False
            self.action_ws_canvas_focus.setChecked(False)
            self.statusBar().showMessage("Restored Studio panels", 2000)

    def save_custom_workspace(self, name: str) -> SavedWorkspaceLayout:
        """Capture and persist the current dock arrangement and view toggles under a name."""
        if self._canvas_focus_active:
            self.toggle_canvas_focus()
        clean = name.strip()
        if not clean:
            raise ValueError("Workspace name must not be empty.")
        layout = SavedWorkspaceLayout(
            name=clean,
            window_state_b64=base64.b64encode(
                bytes(self.saveState(WINDOW_STATE_VERSION))
            ).decode("ascii"),
            canvas_state_b64=base64.b64encode(
                bytes(self.canvas_workspace.saveState(CANVAS_WORKSPACE_STATE_VERSION))
            ).decode("ascii"),
            geometry_b64=base64.b64encode(bytes(self.saveGeometry())).decode("ascii"),
            grayscale=self.action_toggle_grayscale.isChecked(),
            show_grid=self.action_toggle_grid.isChecked(),
            show_rulers=self.canvas_container.rulers_visible,
        )
        self._workspace_store.save(layout)
        self._workspace_preset = f"custom:{clean}"
        self._settings.setValue("ui/workspace", self._workspace_preset)
        if hasattr(self, "workspace_menu"):
            self._rebuild_workspace_menu()
        self.statusBar().showMessage(f"Saved workspace layout '{clean}'", 2500)
        return layout

    def load_custom_workspace(self, name: str) -> bool:
        """Restore a user-saved custom dock arrangement and view toggles."""
        layout = self._workspace_store.get(name)
        if layout is None:
            return False
        if self._canvas_focus_active:
            self._canvas_focus_active = False
            self.action_ws_canvas_focus.setChecked(False)
            self.canvas_container.set_design_wall_overlay_visible(False)
        win_bytes = base64.b64decode(layout.window_state_b64.encode("ascii"))
        self.restoreState(QByteArray(win_bytes), WINDOW_STATE_VERSION)
        if layout.canvas_state_b64:
            ws_bytes = base64.b64decode(layout.canvas_state_b64.encode("ascii"))
            self.canvas_workspace.restoreState(
                QByteArray(ws_bytes), CANVAS_WORKSPACE_STATE_VERSION
            )
        self.action_toggle_grayscale.setChecked(layout.grayscale)
        self.action_toggle_grid.setChecked(layout.show_grid)
        self.canvas_container.set_rulers_visible(layout.show_rulers)
        self.action_toggle_rulers.setChecked(layout.show_rulers)
        self._workspace_preset = f"custom:{layout.name}"
        self._settings.setValue("ui/workspace", self._workspace_preset)
        self._configure_dock_tab_bars()
        if hasattr(self, "workspace_menu"):
            self._rebuild_workspace_menu()
        self.statusBar().showMessage(f"Workspace: {layout.name}", 2500)
        return True

    def delete_custom_workspace(self, name: str) -> bool:
        deleted = self._workspace_store.delete(name)
        if deleted:
            if self._workspace_preset.lower() == f"custom:{name.strip().lower()}":
                self._workspace_preset = "design"
                self._settings.setValue("ui/workspace", "design")
            if hasattr(self, "workspace_menu"):
                self._rebuild_workspace_menu()
        return deleted

    def rename_custom_workspace(self, old_name: str, new_name: str) -> bool:
        renamed = self._workspace_store.rename(old_name, new_name)
        if renamed:
            if self._workspace_preset.lower() == f"custom:{old_name.strip().lower()}":
                self._workspace_preset = f"custom:{new_name.strip()}"
                self._settings.setValue("ui/workspace", self._workspace_preset)
            if hasattr(self, "workspace_menu"):
                self._rebuild_workspace_menu()
        return renamed

    def reset_workspace_layout(self) -> None:
        self.apply_workspace("design")

    def prompt_save_workspace_layout(self) -> SavedWorkspaceLayout | None:
        name, ok = QInputDialog.getText(
            self,
            "Save Workspace Layout",
            "Layout name (e.g. Foundation Piecing, Bargello Studio):",
        )
        clean = name.strip()
        if not ok or not clean:
            return None
        if self._workspace_store.get(clean) is not None:
            ans = QMessageBox.question(
                self,
                "Overwrite Workspace",
                f"A saved layout named '{clean}' already exists. Overwrite it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return None
        return self.save_custom_workspace(clean)

    def open_manage_workspaces_dialog(self) -> None:
        dlg = WorkspaceManagerDialog(
            self._workspace_store,
            on_load=self.load_custom_workspace,
            on_overwrite=self.save_custom_workspace,
            on_rename=self.rename_custom_workspace,
            on_delete=self.delete_custom_workspace,
            on_reset_default=self.reset_workspace_layout,
            parent=self,
        )
        dlg.exec()
        if hasattr(self, "workspace_menu"):
            self._rebuild_workspace_menu()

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
            self.restoreState(state, WINDOW_STATE_VERSION)  # type: ignore[arg-type]
        ws_state = self._settings.value("window/canvas_workspace_state")
        if ws_state is not None:
            self.canvas_workspace.restoreState(ws_state, CANVAS_WORKSPACE_STATE_VERSION)  # type: ignore[arg-type]

        # Defensive guard: never allow outer MainWindow to steal canvas_workspace toolbars
        default_areas = {
            self.tools_toolbar: Qt.ToolBarArea.LeftToolBarArea,
            self.studios_toolbar: Qt.ToolBarArea.TopToolBarArea,
            self.options_toolbar: Qt.ToolBarArea.TopToolBarArea,
        }
        for tb, default_area in default_areas.items():
            if self.toolBarArea(tb) != Qt.ToolBarArea.NoToolBarArea:
                self.removeToolBar(tb)
                self.canvas_workspace.addToolBar(default_area, tb)
                tb.setVisible(True)
        if hasattr(self, "workspace_menu"):
            self._rebuild_workspace_menu()
        self._configure_dock_tab_bars()

    def save_studio_settings(self) -> None:
        """Persist current preferences and window/dock layout via QSettings."""
        if self._canvas_focus_active:
            self.toggle_canvas_focus()
        self.preferences.theme = self._theme
        self.preferences.show_rulers = self.canvas_container.rulers_visible
        self.preferences.show_grid_lines = self.canvas.show_grid_lines
        self.preferences.show_seam_lines = self.canvas.show_seam_lines
        self.preferences.snap_guides_enabled = self.canvas.snap_guides_enabled
        self.preferences.save_to_qsettings(self._settings)
        self._settings.setValue("ui/workspace", self._workspace_preset)
        self._settings.setValue("window/geometry", self.saveGeometry())
        self._settings.setValue("window/state", self.saveState(WINDOW_STATE_VERSION))
        self._settings.setValue(
            "window/canvas_workspace_state",
            self.canvas_workspace.saveState(CANVAS_WORKSPACE_STATE_VERSION),
        )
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
