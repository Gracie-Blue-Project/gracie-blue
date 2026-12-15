from __future__ import annotations

import copy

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

WINDOW_STATE_VERSION = 2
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

    def apply_workspace(self, preset: str) -> None:
        """Switch between Design, Color & Value, and Canvas Focus workspaces."""
        if preset == "canvas_focus":
            if not self._canvas_focus_active:
                self.toggle_canvas_focus()
            return

        if self._canvas_focus_active:
            self._canvas_focus_active = False
            self.action_ws_canvas_focus.setChecked(False)
            self.canvas_container.set_design_wall_overlay_visible(False)
            self.canvas_container.set_rulers_visible(self._pre_focus_rulers_visible)

        self._workspace_preset = preset
        self.palette_dock.setVisible(True)
        self.layers_dock.setVisible(True)
        self.properties_dock.setVisible(True)
        self.tools_toolbar.setVisible(True)
        self.studios_toolbar.setVisible(True)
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

    def _sync_design_wall_bar(self) -> None:
        self.canvas_container.design_wall_bar.sync_state(
            grayscale=self.action_toggle_grayscale.isChecked(),
            grid_visible=self.action_toggle_grid.isChecked(),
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
        docks = {
            "palette": self.palette_dock,
            "layers": self.layers_dock,
            "history": self.history_dock,
            "properties": self.properties_dock,
        }
        toolbars = {
            "tools": self.tools_toolbar,
            "studios": self.studios_toolbar,
            "options": self.options_toolbar,
        }
        if not self._canvas_focus_active:
            self._pre_focus_dock_visibility = {
                key: dock.isVisible() for key, dock in docks.items()
            }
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
                "Design Wall Mode (press Tab to restore panels & toolbars)", 2500
            )
        else:
            self.canvas_container.set_design_wall_overlay_visible(False)
            for key, dock in docks.items():
                dock.setVisible(self._pre_focus_dock_visibility.get(key, True))
            for key, tb in toolbars.items():
                tb.setVisible(self._pre_focus_toolbar_visibility.get(key, True))
            self.canvas_container.set_rulers_visible(self._pre_focus_rulers_visible)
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
            self.restoreState(state, WINDOW_STATE_VERSION)  # type: ignore[arg-type]
        ws_state = self._settings.value("window/canvas_workspace_state")
        if ws_state is not None:
            self.canvas_workspace.restoreState(ws_state, CANVAS_WORKSPACE_STATE_VERSION)  # type: ignore[arg-type]

        # Defensive guard: never allow outer MainWindow to steal canvas_workspace toolbars
        from PySide6.QtCore import Qt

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
