from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import AppliqueShapeKind
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    DARK_STUDIO,
    LIGHT_STUDIO,
    QUILT_SIZE_PRESETS,
    CanvasTool,
    MainWindow,
    ShortcutsDialog,
    StartScreenDialog,
)
from gracie_blue.ui.layers_panel import COL_NAME
from gracie_blue.ui.properties_panel.widgets import PAGE_BACKGROUND, PAGE_BORDER, PAGE_GRID


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture()
def window(qapp: QApplication) -> Generator[MainWindow]:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    win.show()
    qapp.processEvents()
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def test_studio_themes_and_qsettings_persistence(qapp: QApplication, tmp_path: Path) -> None:
    ini_path = tmp_path / "studio_prefs.ini"
    repo1 = LibraryRepository(":memory:")
    settings1 = QSettings(str(ini_path), QSettings.Format.IniFormat)
    win1 = MainWindow(library_repo=repo1, settings=settings1)
    assert win1.current_theme == "light"
    bg_light = win1.canvas.backgroundBrush().color().name().lower()
    assert bg_light == LIGHT_STUDIO.canvas_surround.lower()

    # Switch to Dark Studio theme and disable snap guides, then close to persist
    win1.apply_theme("dark")
    assert win1.current_theme == "dark"
    assert win1.action_theme_dark.isChecked()
    bg_dark = win1.canvas.backgroundBrush().color().name().lower()
    assert bg_dark == DARK_STUDIO.canvas_surround.lower()
    win1.action_toggle_snap_guides.setChecked(False)
    win1._is_modified = False
    win1.close()
    repo1.close()

    # Reopen a second MainWindow pointing at the same QSettings -> restores dark theme & snap pref
    repo2 = LibraryRepository(":memory:")
    settings2 = QSettings(str(ini_path), QSettings.Format.IniFormat)
    win2 = MainWindow(library_repo=repo2, settings=settings2)
    assert win2.current_theme == "dark"
    assert win2.action_theme_dark.isChecked()
    assert not win2.canvas.snap_guides_enabled
    win2._is_modified = False
    win2.close()
    repo2.close()


def test_consolidated_layers_menu_active_cues_and_collapsible_properties(
    window: MainWindow,
) -> None:
    lp = window.layers_panel
    # Consolidated + Add Layer menu exposes all 6 layer types
    menu_texts = [act.text() for act in lp.add_layer_menu.actions() if not act.isSeparator()]
    assert len(menu_texts) == 6
    assert any("Grid" in t for t in menu_texts)
    assert any("Border" in t for t in menu_texts)
    assert any("Freeform" in t for t in menu_texts)
    assert any("Background" in t for t in menu_texts)
    assert any("Reference" in t for t in menu_texts)
    assert any("FPP" in t for t in menu_texts)

    # Triggering Freeform via the menu adds a Freeform layer and updates active badge + bold row
    lp.action_add_freeform.trigger()
    assert len(window.document.layers) == 2
    assert "Freeform" in lp.active_layer_badge.text()
    top_item = lp.tree.topLevelItem(0)
    assert top_item is not None
    assert top_item.font(COL_NAME).bold()

    # Collapsible sections in PropertiesPanel toggle cleanly (including all layer-type sections)
    props = window.properties_panel
    assert props.quilt_section.is_expanded()
    assert "▾" in props.quilt_section.toggle_button.text()
    props.quilt_section.set_expanded(False)
    assert not props.quilt_section.is_expanded()
    assert props.quilt_section.body.isHidden()
    assert "▸" in props.quilt_section.toggle_button.text()
    props.quilt_section.set_expanded(True)
    assert not props.quilt_section.body.isHidden()

    for sec in (
        props.grid_section,
        props.border_section,
        props.freeform_section,
        props.reference_section,
        props.fpp_section,
        props.fpp_order_section,
    ):
        assert sec.is_expanded()
        sec.set_expanded(False)
        assert not sec.is_expanded()
        assert sec.body.isHidden()
        sec.set_expanded(True)
    assert not props.grid_sashing_section.is_expanded()  # Collapsed by default when unused


def test_workspaces_canvas_focus_and_status_zoom_slider(window: MainWindow) -> None:
    # Color & Value workspace enables grayscale preview and hides grid lines
    window.apply_workspace("color_value")
    assert window.current_workspace == "color_value"
    assert window.canvas.grayscale_mode
    assert not window.canvas.show_grid_lines

    # Design workspace restores color and grid lines
    window.apply_workspace("design")
    assert window.current_workspace == "design"
    assert not window.canvas.grayscale_mode
    assert window.canvas.show_grid_lines

    # Canvas Focus (Tab) hides side docks and restores them on second toggle
    assert not window.palette_dock.isHidden()
    assert not window.layers_dock.isHidden()
    window.toggle_canvas_focus()
    assert window.canvas_focus_active
    assert window.palette_dock.isHidden()
    assert window.layers_dock.isHidden()
    assert window.properties_dock.isHidden()

    window.toggle_canvas_focus()
    assert not window.canvas_focus_active
    assert not window.palette_dock.isHidden()
    assert not window.layers_dock.isHidden()
    assert not window.properties_dock.isHidden()

    # Status-bar zoom slider syncs bidirectionally with canvas zoom
    window.zoom_slider.setValue(175)
    assert window.canvas.current_zoom() == pytest.approx(1.75, abs=0.02)
    assert window._zoom_label.text() == "175%"

    window.canvas.set_zoom(0.8)
    assert window.zoom_slider.value() == 80


def test_alignment_snap_guides_on_freeform_drag(window: MainWindow) -> None:
    # Default quilt is 48" x 48" -> center is (24.0, 24.0)
    star = window.stamp_applique_shape(12.0, 12.0, AppliqueShapeKind.STAR, size_in=8.0)
    window.set_tool(CanvasTool.SELECT_CELLS)

    # Drag Star near quilt center (23.7, 24.3) -> snaps cleanly to (24.0, 24.0)
    window.canvas.drag_inch_points((12.0, 12.0), (23.7, 24.3))
    assert star.x_in == pytest.approx(24.0)
    assert star.y_in == pytest.approx(24.0)
    assert ("v", 24.0) in window.canvas.active_snap_guides()
    assert ("h", 24.0) in window.canvas.active_snap_guides()

    # Holding Ctrl bypasses snapping
    window.canvas.drag_inch_points(
        (24.0, 24.0),
        (24.35, 24.35),
        modifiers=Qt.KeyboardModifier.ControlModifier,
    )
    assert star.x_in == pytest.approx(24.35)
    assert star.y_in == pytest.approx(24.35)
    assert window.canvas.active_snap_guides() == []


def test_start_screen_presets_and_shortcuts_dialog(window: MainWindow, tmp_path: Path) -> None:
    sample_file = tmp_path / "star_quilt.gracie"
    sample_file.write_text("{}", encoding="utf-8")
    window._recent_files.add(sample_file)
    start = StartScreenDialog(recent_files=window._recent_files.list_existing(), parent=window)
    assert not start.mascot_label.pixmap().isNull()
    assert len(QUILT_SIZE_PRESETS) == 6
    assert set(start.preset_buttons) == {"baby", "crib", "throw", "twin", "queen", "king"}
    assert start.recent_list.count() == 1

    # Choose Throw preset (60" x 72")
    throw_preset = next(p for p in QUILT_SIZE_PRESETS if p.key == "throw")
    doc = start.choose_preset(throw_preset)
    assert doc.width_in == pytest.approx(60.0)
    assert doc.height_in == pytest.approx(72.0)
    assert start.selected_document is doc
    start.close()

    # Interactive Shortcuts dialog filters cleanly
    shortcuts = ShortcutsDialog(parent=window)
    total_rows = shortcuts.table.rowCount()
    assert total_rows >= 20
    shortcuts.search_edit.setText("Canvas Focus")
    assert shortcuts.table.rowCount() == 1
    assert shortcuts.table.item(0, 1).text() == "Tab"  # type: ignore[union-attr]
    shortcuts.close()


def test_settings_dialog_preferences_roundtrip_and_startup_welcome(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    from gracie_blue.ui import SettingsDialog, StudioPreferences

    ini_path = tmp_path / "full_prefs.ini"
    repo1 = LibraryRepository(":memory:")
    win1 = MainWindow(
        library_repo=repo1,
        settings=QSettings(str(ini_path), QSettings.Format.IniFormat),
    )

    # Defaults: Welcome Screen enabled on startup, Light Studio, 15% waste buffer, Letter PDF
    assert win1.preferences.show_welcome_on_startup is True
    assert win1.action_welcome_on_startup.isChecked() is True

    # Open SettingsDialog, tweak preferences across all 3 tabs, and apply
    dlg = SettingsDialog(
        win1.preferences,
        library_path=repo1.db_path,
        swatch_dir=win1._swatch_store.root_dir,
        autosave_dir=win1._autosave.recovery_file.parent,
        parent=win1,
    )
    dlg.theme_combo.setCurrentIndex(dlg.theme_combo.findData("dark"))
    dlg.units_combo.setCurrentIndex(dlg.units_combo.findData("cm"))
    dlg.show_welcome_check.setChecked(False)
    dlg.show_seams_check.setChecked(False)
    dlg.seam_allowance_spin.setValue(0.375)
    dlg.waste_buffer_spin.setValue(20)
    dlg.pdf_page_size_combo.setCurrentIndex(dlg.pdf_page_size_combo.findData("a4"))
    dlg.autosave_interval_spin.setValue(120)
    dlg.undo_steps_spin.setValue(150)

    built_prefs = dlg.build_preferences()
    win1.apply_preferences(built_prefs, save=True)
    dlg.close()

    assert win1.current_theme == "dark"
    assert win1.document.display_units == "cm"
    assert not win1.canvas.show_seam_lines
    assert win1.maybe_show_startup_welcome() is False
    assert win1._autosave_timer.interval() == 120_000

    win1._is_modified = False
    win1.close()
    repo1.close()

    # Reopen -> all preferences restored from QSettings
    repo2 = LibraryRepository(":memory:")
    win2 = MainWindow(
        library_repo=repo2,
        settings=QSettings(str(ini_path), QSettings.Format.IniFormat),
    )
    assert isinstance(win2.preferences, StudioPreferences)
    assert win2.current_theme == "dark"
    assert win2.preferences.show_welcome_on_startup is False
    assert win2.preferences.default_display_units == "cm"
    assert win2.preferences.default_seam_allowance_in == pytest.approx(0.375)
    assert win2.preferences.default_waste_buffer_pct == 20
    assert win2.preferences.default_pdf_page_size == "a4"
    assert win2.preferences.autosave_interval_sec == 120
    assert win2.preferences.undo_history_max_steps == 150
    win2._is_modified = False
    win2.close()
    repo2.close()


def test_properties_panel_type_stack_tracks_active_page_height(window: MainWindow) -> None:
    app = QApplication.instance()
    assert app is not None
    window.resize(1280, 860)
    window.show()
    window.fill_empty_cells_on_active_layer()
    window.canvas.set_selected_cells(["0,0"])
    app.processEvents()

    props = window.properties_panel
    assert props.type_stack.currentIndex() == PAGE_GRID
    assert props.block_props_section.isVisible()

    grid_page = props.type_stack.widget(PAGE_GRID)
    border_page = props.type_stack.widget(PAGE_BORDER)
    assert props.type_stack.sizeHint().height() <= grid_page.sizeHint().height() + 4
    assert props.type_stack.sizeHint().height() < border_page.sizeHint().height()
    gap = props.block_props_section.y() - (props.type_stack.y() + props.type_stack.height())
    assert gap < 24

    # Switching to shorter Background page shrinks type_stack further
    window.add_background_layer("Ground")
    app.processEvents()
    assert props.type_stack.currentIndex() == PAGE_BACKGROUND
    bg_page = props.type_stack.widget(PAGE_BACKGROUND)
    assert props.type_stack.sizeHint().height() <= bg_page.sizeHint().height() + 4
    assert props.type_stack.sizeHint().height() < grid_page.sizeHint().height()

    # Collapsing grid_section while on PAGE_GRID shrinks type_stack immediately
    window.select_active_layer(window._document.layers[1].id)
    app.processEvents()
    before_collapse_h = props.type_stack.sizeHint().height()
    props.grid_section.set_expanded(False)
    app.processEvents()
    assert props.type_stack.sizeHint().height() < before_collapse_h
