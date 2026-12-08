from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication, QMenu

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from gracie_blue.models import (
    FPPLayer,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    StashItem,
)
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    UI_ICON_NAMES,
    BlockDesignerDialog,
    MainWindow,
    StashManagerDialog,
    build_studio_stylesheet,
    render_tool_icon,
    render_ui_icon,
)
from gracie_blue.ui.layers_panel import format_layer_type
from gracie_blue.ui.stash_dialog import format_stash_reason


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def studio_window(tmp_path: Path, qt_app: QApplication) -> Generator[MainWindow]:
    repo = LibraryRepository(tmp_path / "library.db")
    win = MainWindow(library_repo=repo)
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def test_vector_ui_and_tool_icons_render_light_and_dark(qt_app: object) -> None:
    for icon_name in UI_ICON_NAMES:
        for dark in (False, True):
            icon = render_ui_icon(icon_name, size=18, dark_mode=dark)
            assert not icon.isNull(), f"Icon {icon_name!r} (dark={dark}) is null"
            pm = icon.pixmap(QSize(18, 18))
            assert not pm.isNull() and pm.width() == 18 and pm.height() == 18

    tool_names = (
        "place_block",
        "rotate",
        "recolor",
        "clear_cell",
        "select_cells",
        "design_block",
        "add_border",
        "draw_freeform",
        "eyedropper",
    )
    for tname in tool_names:
        for dark in (False, True):
            icon = render_tool_icon(tname, size=24, dark_mode=dark)
            assert not icon.isNull()
            assert not icon.pixmap(QSize(24, 24)).isNull()


def test_layers_panel_icon_first_controls_and_clean_types(studio_window: MainWindow) -> None:
    lp = studio_window.layers_panel
    for btn in (lp.move_up_button, lp.move_down_button, lp.rename_button, lp.delete_button):
        assert btn.text() == ""
        assert btn.property("iconOnly") is True
        assert not btn.icon().isNull()
        assert len(btn.toolTip()) >= 12
        assert btn.width() >= 28 and btn.height() >= 28

    assert not lp.add_layer_button.icon().isNull()
    assert lp.add_layer_menu.toolTipsVisible() is True
    assert "Add Layer" in lp.add_layer_button.toolTip()

    assert format_layer_type("fpp") == "FPP"
    assert format_layer_type("grid") == "Grid"
    assert "_" not in format_layer_type("custom_layer")

    fpp_layer = FPPLayer(id="fpp_1", name="Star FPP", sections=[])
    lp.set_layers([*studio_window.document.layers, fpp_layer], active_layer_id="fpp_1")
    top_item = lp.tree.topLevelItem(0)
    assert top_item is not None
    assert top_item.text(3) == "FPP"
    assert "(FPP)" in lp.active_layer_badge.text()


def test_palette_and_history_panels_icon_first_controls(studio_window: MainWindow) -> None:
    pal = studio_window.palette
    header_buttons = (
        pal.design_block_button,
        pal.edit_block_button,
        pal.delete_block_button,
        pal.favorite_button,
        pal.grid_mode_button,
        pal.stash_button,
        pal.add_fabric_button,
        pal.batch_import_button,
    )
    for btn in header_buttons:
        assert btn.text() == ""
        assert btn.property("iconOnly") is True
        assert not btn.icon().isNull()
        assert len(btn.toolTip()) >= 12
        assert btn.height() >= 26

    # Toggling view mode updates icon cleanly without raising
    pal.grid_mode_button.setChecked(True)
    assert not pal.grid_mode_button.icon().isNull()
    pal.grid_mode_button.setChecked(False)
    assert not pal.grid_mode_button.icon().isNull()

    hp = studio_window.history_panel
    for btn in (hp.undo_button, hp.redo_button):
        assert btn.text() == ""
        assert btn.property("iconOnly") is True
        assert not btn.icon().isNull()
        assert "Ctrl+" in btn.toolTip()


def test_main_window_toolbar_icons_and_comprehensive_menu_tooltips(
    studio_window: MainWindow,
) -> None:
    # Every action on the vertical left Tools toolbar must have an icon and rich tooltip
    for action in studio_window.tools_toolbar.actions():
        if action.isSeparator():
            continue
        assert not action.icon().isNull(), f"Toolbar action {action.text()!r} missing icon"
        assert len(action.toolTip()) >= 10, f"Toolbar action {action.text()!r} missing tooltip"

    # Walk all menus and verify tooltips are visible and populated
    def _walk_menu(menu: QMenu) -> None:
        assert menu.toolTipsVisible() is True, f"Menu {menu.title()!r} has toolTipsVisible=False"
        for act in menu.actions():
            if act.isSeparator():
                continue
            sub = act.menu()
            if sub is not None:
                _walk_menu(sub)
            elif act.text() and act.text() != "(No recent files)":
                # Skip auto-generated Qt dock/toolbar toggleViewActions
                if menu.title().replace("&", "").startswith("Panels"):
                    continue
                assert act.toolTip(), f"Menu action {act.text()!r} in {menu.title()!r} has no tip"

    for top_action in studio_window.menuBar().actions():
        menu = top_action.menu()
        if menu is not None:
            _walk_menu(menu)

    # Shortcut accuracy check on Place Block / Paint Fabric mode switching
    assert "(B)" in studio_window.action_tool_place.toolTip()
    hex_layer = GridLayer(
        id="hex_1",
        name="Hexagons",
        grid_spec=GridSpec(grid_type="hex", cols=4, rows=4, cell_width_in=4.0, cell_height_in=4.0),
    )
    studio_window.document.layers.append(hex_layer)
    studio_window.select_active_layer("hex_1")
    assert "(B)" in studio_window.action_tool_place.toolTip()
    assert "Paint Fabric" in studio_window.action_tool_place.toolTip()

    # Switching Light <-> Dark Studio refreshes icons cleanly across window & panels
    studio_window.apply_theme("dark", save=False)
    assert not studio_window.action_zoom_in.icon().isNull()
    assert not studio_window.layers_panel.move_up_button.icon().isNull()
    rot_img = studio_window.action_tool_rotate.icon().pixmap(QSize(24, 24)).toImage()
    rot_lit = [
        rot_img.pixelColor(x, y).lightness()
        for y in range(rot_img.height())
        for x in range(rot_img.width())
        if rot_img.pixelColor(x, y).alpha() > 128
    ]
    assert rot_lit and max(rot_lit) >= 220, "Rotate toolbar icon did not update to bright dark-mode"
    studio_window.apply_theme("light", save=False)
    assert not studio_window.action_zoom_in.icon().isNull()


def test_properties_freeform_and_stash_labels_have_no_underscores(
    tmp_path: Path,
    studio_window: MainWindow,
) -> None:
    ff = FreeformLayer(
        id="freeform_1",
        name="Appliqué",
        polygons=[
            FreeformPolygon(
                id="poly_1",
                name="North Star",
                points=[(0.0, 0.0), (4.0, 0.0), (2.0, 4.0)],
            )
        ],
    )
    studio_window.document.layers.append(ff)
    studio_window.select_active_layer("freeform_1")
    studio_window.properties_panel.set_layer(ff, document=studio_window.document)
    combo_text = studio_window.properties_panel.freeform_item_combo.itemText(0)
    assert combo_text == "North Star"
    assert "_" not in combo_text

    # Reference browse and FPP sewing order buttons use vector icons
    props = studio_window.properties_panel
    assert props.ref_browse_btn.text() == ""
    assert not props.ref_browse_btn.icon().isNull()
    assert not props.fpp_move_up_btn.icon().isNull()
    assert not props.fpp_move_down_btn.icon().isNull()
    assert "▲" not in props.fpp_move_up_btn.text()
    assert "▼" not in props.fpp_move_down_btn.text()

    # Stash Manager formats transaction reasons without snake_case underscores
    assert format_stash_reason("project_cut") == "Project Cut"
    assert format_stash_reason("added") == "Added"
    repo = LibraryRepository(tmp_path / "stash_ui.db")
    try:
        fab = repo.list_fabrics()[0]
        assert fab.source_library_id is not None
        item = repo.add_stash_item(
            StashItem(
                fabric_id=fab.source_library_id,
                cut_kind="yardage",
                width_in=44.0,
                length_in=72.0,
                quantity=1,
            )
        )
        repo.deduct_project_from_stash("Test Quilt", {fab.source_library_id: 0.5})
        assert item.id is not None
        dlg = StashManagerDialog(repo, parent=studio_window)
        reasons = [
            dlg.tx_table.item(r, 2).text()  # type: ignore[union-attr]
            for r in range(dlg.tx_table.rowCount())
        ]
        assert "Project Cut" in reasons
        assert all("_" not in r for r in reasons)
        dlg.close()
    finally:
        repo.close()


def test_block_designer_icon_buttons_and_theme_qss(studio_window: MainWindow) -> None:
    dlg = BlockDesignerDialog(parent=studio_window)
    for btn in (
        dlg.btn_draw,
        dlg.btn_curve,
        dlg.btn_stamp,
        dlg.btn_paint,
        dlg.btn_erase,
        dlg.btn_undo,
        dlg.btn_redo,
        dlg.btn_clear,
        dlg.btn_rotate_block,
        dlg.btn_flip_h,
        dlg.btn_flip_v,
        dlg.btn_rot_stamp,
    ):
        assert btn.text() == ""
        assert btn.property("iconOnly") is True
        assert not btn.icon().isNull()
        assert len(btn.toolTip()) >= 12
    dlg.close()

    for theme in ("light", "dark"):
        qss = build_studio_stylesheet(theme)
        assert 'iconOnly="true"' in qss
        assert "QToolTip" in qss
        assert "QCheckBox::indicator" in qss
        assert "QTreeWidget::indicator" in qss
        assert "checkmark.svg" in qss


def test_dark_theme_undo_icon_is_bright_and_readable_when_disabled(qt_app: QApplication) -> None:
    from PySide6.QtGui import QIcon

    icon = render_ui_icon("undo", size=18, dark_mode=True)
    for mode, min_lightness in ((QIcon.Mode.Normal, 220), (QIcon.Mode.Disabled, 120)):
        img = icon.pixmap(QSize(18, 18), mode).toImage()
        lit_pixels = [
            img.pixelColor(x, y).lightness()
            for y in range(img.height())
            for x in range(img.width())
            if img.pixelColor(x, y).alpha() > 128
        ]
        assert lit_pixels, f"No visible pixels for undo icon in mode {mode}"
        assert max(lit_pixels) >= min_lightness


def test_expanded_tools_rail_pan_and_tape_measure_tools(studio_window: MainWindow) -> None:
    from PySide6.QtCore import Qt

    from gracie_blue.ui.canvas import CanvasTool

    toolbar_actions = studio_window.tools_toolbar.actions()
    # Add Border was removed from the toolbar (belongs in Layers panel / menu)
    assert studio_window.action_add_border not in toolbar_actions

    # Universal tools & quick toggles are present on the left Tools rail
    for act in (
        studio_window.action_tool_place,
        studio_window.action_tool_rotate,
        studio_window.action_tool_recolor,
        studio_window.action_tool_eyedropper,
        studio_window.action_fussy_cut_mode,
        studio_window.action_tool_clear,
        studio_window.action_tool_select,
        studio_window.action_tool_freeform,
        studio_window.action_tool_pan,
        studio_window.action_tool_measure,
        studio_window.action_toggle_seams,
        studio_window.action_toggle_grayscale,
        studio_window.action_undo,
        studio_window.action_redo,
        studio_window.action_design_block,
        studio_window.action_yardage,
        studio_window.action_fit_view,
    ):
        assert act in toolbar_actions
        assert not act.icon().isNull()

    # 1. Hand / Pan tool switches cursor & top options bar cleanly
    studio_window.set_tool(CanvasTool.PAN)
    assert studio_window.canvas.active_tool == CanvasTool.PAN
    assert studio_window.canvas.viewport().cursor().shape() == Qt.CursorShape.OpenHandCursor
    assert studio_window.tool_options.tool_badge.text() == "Hand / Pan"

    # 2. Tape Measure computes exact distance, ΔX, ΔY, angle & respects unit changes
    studio_window.set_tool(CanvasTool.MEASURE)
    assert studio_window.canvas.active_tool == CanvasTool.MEASURE
    assert studio_window.tool_options.tool_badge.text() == "Tape Measure"
    m = studio_window.canvas.measure_between((2.0, 3.0), (5.0, 7.0))
    assert m.distance_in == pytest.approx(5.0)
    assert m.dx_in == pytest.approx(3.0)
    assert m.dy_in == pytest.approx(4.0)
    assert '5.00"' in studio_window.tool_options.measure_readout_label.text()
    assert studio_window.tool_options.measure_clear_button.isEnabled()

    # 45° Shift-snap constraint
    snapped = studio_window.canvas._constrain_measure_point(
        (0.0, 0.0), (10.0, 1.2), Qt.KeyboardModifier.ShiftModifier
    )
    assert snapped[1] == pytest.approx(0.0, abs=1e-6)

    # Unit change updates readout live
    studio_window.set_display_units("cm", record_history=False)
    assert "cm" in studio_window.tool_options.measure_readout_label.text()
    studio_window.set_display_units("in", record_history=False)

    # Clearing measurement & switching tools removes overlay cleanly
    studio_window.canvas.clear_measurement()
    assert studio_window.canvas.current_measurement() is None
    assert not studio_window.tool_options.measure_clear_button.isEnabled()

    # 3. Fussy Cut action stays checked in sync with Recolor Fussy Cut mode
    studio_window.action_fussy_cut_mode.setChecked(True)
    studio_window._on_activate_fussy_cut_mode(True)
    assert studio_window.action_fussy_cut_mode.isChecked()
    assert studio_window.tool_options.fussy_cut_mode_enabled()
    studio_window.set_tool(CanvasTool.PLACE_BLOCK)
    assert not studio_window.action_fussy_cut_mode.isChecked()
    assert not studio_window.tool_options.fussy_cut_mode_enabled()
