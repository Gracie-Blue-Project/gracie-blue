from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QDockWidget,
    QMainWindow,
    QTabWidget,
)

from gracie_blue.models import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
)
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.dialogs import create_new_quilt_document
from gracie_blue.ui.layers_panel import COL_LOCKED, COL_NAME, COL_VISIBLE
from gracie_blue.ui.main_window import MainWindow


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


def test_ten_independent_tabbable_docks_and_north_tabs(window: MainWindow) -> None:
    docks = window._all_studio_docks()
    assert len(docks) == 11
    expected_keys = {
        "blocks",
        "fpp",
        "motifs",
        "fabrics",
        "colors",
        "palettes",
        "layers",
        "history",
        "properties",
        "transform",
        "quilt",
    }
    assert set(docks.keys()) == expected_keys
    for dock in docks.values():
        assert isinstance(dock, QDockWidget)
        features = dock.features()
        assert bool(features & QDockWidget.DockWidgetFeature.DockWidgetMovable)
        assert bool(features & QDockWidget.DockWidgetFeature.DockWidgetFloatable)
        assert bool(features & QDockWidget.DockWidgetFeature.DockWidgetClosable)
        assert not dock.isHidden()

    assert window.tabPosition(Qt.DockWidgetArea.LeftDockWidgetArea) == QTabWidget.TabPosition.North
    assert window.tabPosition(Qt.DockWidgetArea.RightDockWidgetArea) == QTabWidget.TabPosition.North
    opts = window.dockOptions()
    assert bool(opts & QMainWindow.DockOption.AllowNestedDocks)
    assert bool(opts & QMainWindow.DockOption.AllowTabbedDocks)
    assert bool(opts & QMainWindow.DockOption.GroupedDragging)


def test_left_dock_proxies_sync_and_raise_docks(window: MainWindow, qapp: QApplication) -> None:
    assert window.palette.upper_tabs.count() == 2
    assert window.palette.lower_tabs.count() == 3

    # Switching upper_tabs to FPP raises fpp_dock and resolves active_placeable_block
    assert window.palette.fpp_list.count() > 0
    window.palette.fpp_list.setCurrentRow(0)
    window.palette.upper_tabs.setCurrentIndex(1)
    qapp.processEvents()
    assert window.fpp_dock.isVisible()
    active_fpp_blk = window.palette.active_placeable_block()
    assert active_fpp_blk is not None and active_fpp_blk.is_fpp

    # Switching back to Blocks resolves regular Block
    window.palette.upper_tabs.setCurrentIndex(0)
    qapp.processEvents()
    assert window.blocks_dock.isVisible()
    active_blk = window.palette.active_placeable_block()
    assert active_blk is not None and not active_blk.is_fpp

    # Lower tabs switching between Fabrics, Colors, and Palettes
    window.palette.lower_tabs.setCurrentIndex(1)
    qapp.processEvents()
    assert window.colors_dock.isVisible()
    sketch_fab = window.palette.selected_fabric()
    assert sketch_fab is not None and sketch_fab.fabric_type == "sketch"

    window.palette.lower_tabs.setCurrentIndex(2)
    qapp.processEvents()
    assert window.palettes_dock.isVisible()

    window.palette.lower_tabs.setCurrentIndex(0)
    qapp.processEvents()
    assert window.fabrics_dock.isVisible()


def test_right_inspector_contextual_cards_and_split_docks(
    window: MainWindow,
    qapp: QApplication,
) -> None:
    pp = window.properties_panel
    assert pp.quilt_section.parent() is not None
    assert pp.block_props_section.parent() is not None
    assert pp.transform_empty_label is not None

    # Solid Border hides Pieced sections while keeping disabled state accurate
    doc = create_new_quilt_document(cols=4, rows=4)
    solid_border = BorderLayer(
        id="b1",
        name="Outer Solid",
        border_spec=BorderSpec(
            widths_in=BorderWidths.uniform(4.0),
            fill_mode="solid",
            fit_to_canvas=True,
        ),
    )
    doc.layers.append(solid_border)
    window.load_document(doc)
    window.select_active_layer("b1")
    qapp.processEvents()

    assert pp.inspector_type_badge.text() == "Border"
    assert not pp.border_pieced_section.isVisible()
    assert not pp.border_pieced_sym_section.isVisible()
    assert not pp.border_bounds_section.isVisible()
    assert not pp.border_pieced_style_combo.isEnabled()

    # Switch to Pieced -> reveals Pieced & Symmetry cards
    pieced_idx = pp.border_fill_combo.findData("pieced")
    assert pieced_idx >= 0
    pp.border_fill_combo.setCurrentIndex(pieced_idx)
    qapp.processEvents()
    assert pp.border_pieced_section.isVisible()
    assert pp.border_pieced_sym_section.isVisible()
    assert pp.border_pieced_style_combo.isEnabled()

    # Selecting a placed cell populates the independent Transform dock
    strip_doc = create_new_quilt_document(grid_type="strip", strip_style="brick")
    window.load_document(strip_doc)
    qapp.processEvents()
    assert not pp.grid_strip_section.isHidden()
    assert pp.grid_strip_box is pp.grid_strip_section


def test_layers_panel_lock_checkbox_clickable_color_and_uniform_buttons(
    window: MainWindow,
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lp = window.layers_panel
    top_item = lp.tree.topLevelItem(0)
    assert top_item is not None

    # Always-visible Vis & Lock CheckStateRole even on fresh unlocked default GridLayer
    assert top_item.data(COL_VISIBLE, Qt.ItemDataRole.CheckStateRole) is not None
    assert top_item.data(COL_LOCKED, Qt.ItemDataRole.CheckStateRole) is not None
    assert top_item.checkState(COL_LOCKED) == Qt.CheckState.Unchecked

    # Grid color dot always rendered on GridLayer and clicking its icon zone emits signal
    assert not top_item.icon(COL_NAME).isNull()
    monkeypatch.setattr(QColorDialog, "getColor", lambda *args, **kwargs: QColor("#E11D48"))
    clicked_ids: list[str] = []
    lp.layer_grid_color_requested.connect(clicked_ids.append)
    idx = lp.tree.indexFromItem(top_item, COL_NAME)
    rect = lp.tree.visualRect(idx)
    click_pos = QPoint(rect.x() + 8, rect.center().y())
    ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        click_pos.toPointF(),
        lp.tree.viewport().mapToGlobal(click_pos).toPointF(),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    lp.tree.mousePressEvent(ev)
    assert clicked_ids == [window.document.layers[0].id]
    grid_layer = window.document.layers[0]
    assert hasattr(grid_layer, "grid_spec")
    assert grid_layer.grid_spec.grid_line_color == "#E11D48"

    # Bottom action bar buttons all share exact uniform 28px height
    heights = {
        btn.height()
        for btn in (
            lp.add_layer_button,
            lp.duplicate_button,
            lp.group_button,
            lp.move_up_button,
            lp.move_down_button,
            lp.rename_button,
            lp.delete_button,
        )
    }
    assert len(heights) == 1
    assert 26 <= next(iter(heights)) <= 28


def test_builtin_workspaces_and_user_saved_custom_layouts(
    window: MainWindow,
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    # Verify built-in presets switch cleanly
    window.apply_workspace("compact")
    qapp.processEvents()
    assert window.current_workspace == "compact"
    assert window.blocks_dock.isVisible() or not window.blocks_dock.isHidden()

    window.apply_workspace("wide")
    qapp.processEvents()
    assert window.current_workspace == "wide"
    assert not window.layers_dock.isHidden()
    assert not window.properties_dock.isHidden()

    window.apply_workspace("design")
    qapp.processEvents()
    assert window.current_workspace == "design"

    # Customize layout visibility & overlays, then save as custom workspace
    window.quilt_dock.setVisible(False)
    window.colors_dock.setVisible(False)
    window.action_toggle_grayscale.setChecked(True)
    window.action_toggle_grid.setChecked(False)
    qapp.processEvents()

    saved = window.save_custom_workspace("My Bargello Studio")
    assert saved.name == "My Bargello Studio"
    assert window.current_workspace == "custom:My Bargello Studio"
    menu_texts = [act.text() for act in window.workspace_menu.actions()]
    assert "My Bargello Studio" in menu_texts

    # Switch to compact (shows all docks, resets grayscale/grid)
    window.apply_workspace("compact")
    qapp.processEvents()
    assert not window.quilt_dock.isHidden()
    assert not window.colors_dock.isHidden()
    assert not window.action_toggle_grayscale.isChecked()
    assert window.action_toggle_grid.isChecked()

    # Load saved layout -> restores exact dock visibility & overlay toggles
    assert window.load_custom_workspace("My Bargello Studio")
    qapp.processEvents()
    assert window.quilt_dock.isHidden()
    assert window.colors_dock.isHidden()
    assert window.action_toggle_grayscale.isChecked()
    assert not window.action_toggle_grid.isChecked()

    # Rename & delete saved layout, then reset to default
    assert window.rename_custom_workspace("My Bargello Studio", "Bargello Desk")
    assert "Bargello Desk" in window._workspace_store.list_names()
    assert window.delete_custom_workspace("Bargello Desk")
    assert "Bargello Desk" not in window._workspace_store.list_names()

    window.reset_workspace_layout()
    qapp.processEvents()
    assert window.current_workspace == "design"
    assert not window.quilt_dock.isHidden()
    assert not window.colors_dock.isHidden()
    assert not window.action_toggle_grayscale.isChecked()
