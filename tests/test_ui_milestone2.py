from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.models import GridLayer
from gracie_blue.operations import resolve_patch_fabric
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    CanvasTool,
    MainWindow,
    NewQuiltDialog,
    create_new_quilt_document,
)


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def window(qapp: QApplication) -> Iterator[MainWindow]:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    yield win
    win._is_modified = False  # avoid modal prompt on teardown
    win.close()
    repo.close()


def test_main_window_populates_palette_and_default_grid(window: MainWindow) -> None:
    assert window.palette.block_list.count() == 16
    assert window.palette.fabric_list.count() >= 60
    assert window.palette.selected_block() is not None
    assert window.palette.selected_block().name == "Half-Square Triangle"
    assert window.canvas.active_tool == CanvasTool.PLACE_BLOCK

    layer = window.canvas.active_grid_layer()
    assert isinstance(layer, GridLayer)
    assert layer.grid_spec.cols == 4
    assert layer.grid_spec.rows == 4
    assert window.canvas.patch_items() == []
    assert not window.is_modified


def test_place_rotate_flip_and_clear_block(window: MainWindow) -> None:
    layer = window.canvas.active_grid_layer()
    assert layer is not None

    # Left-click inside cell (0, 0) (which spans [0..12, 0..12] in)
    window.canvas.click_inch_point(3.0, 3.0)
    assert "0,0" in layer.cells
    assert layer.cells["0,0"].rotation_deg == 0
    assert len(window.canvas.patch_items()) == 2  # HST has 2 triangles
    assert window.is_modified
    assert window.windowTitle().endswith("*")

    # Two slots received contrasting fabrics
    slot_fabrics = layer.cells["0,0"].slot_fabrics
    assert slot_fabrics[1] != slot_fabrics[2]

    # Clicking the same cell again with the same block rotates 90 deg CW
    window.canvas.click_inch_point(3.0, 3.0)
    assert layer.cells["0,0"].rotation_deg == 90

    # Right-click rotates another 90 deg CW; Shift+Right-click rotates CCW
    window.canvas.click_inch_point(3.0, 3.0, button=Qt.MouseButton.RightButton)
    assert layer.cells["0,0"].rotation_deg == 180
    window.canvas.click_inch_point(
        3.0,
        3.0,
        button=Qt.MouseButton.RightButton,
        modifiers=Qt.KeyboardModifier.ShiftModifier,
    )
    assert layer.cells["0,0"].rotation_deg == 90

    # Rotate tool flips on right-click
    window.set_tool(CanvasTool.ROTATE)
    window.canvas.click_inch_point(3.0, 3.0, button=Qt.MouseButton.RightButton)
    assert layer.cells["0,0"].flip_h is True
    window.canvas.click_inch_point(
        3.0,
        3.0,
        button=Qt.MouseButton.RightButton,
        modifiers=Qt.KeyboardModifier.ShiftModifier,
    )
    assert layer.cells["0,0"].flip_v is True

    # Clear cell tool removes the block
    window.set_tool(CanvasTool.CLEAR_CELL)
    window.canvas.click_inch_point(3.0, 3.0)
    assert "0,0" not in layer.cells
    assert window.canvas.patch_items() == []


def test_recolor_clicked_patch_updates_model_and_scene(window: MainWindow) -> None:
    layer = window.canvas.active_grid_layer()
    assert layer is not None

    # Place HST at cell (0, 0):
    # patch 0 is top-left triangle [(0,0),(1,0),(0,1)] -> contains (2, 2) in
    # patch 1 is bottom-right triangle [(1,0),(1,1),(0,1)] -> contains (10, 10) in
    window.canvas.click_inch_point(6.0, 6.0)
    assert len(window.canvas.patch_items()) == 2

    # Switch to Recolor tool and select Kona Terracotta
    assert window.palette.select_fabric_by_name("Kona Terracotta")
    window.set_tool(CanvasTool.RECOLOR)
    window.canvas.click_inch_point(10.0, 10.0)  # hits patch 1

    fab_p0 = resolve_patch_fabric(window.document, layer, "0,0", 0)
    fab_p1 = resolve_patch_fabric(window.document, layer, "0,0", 1)
    assert fab_p0 is not None
    assert fab_p1 is not None
    assert window.document.fabrics[fab_p1].name == "Kona Terracotta"
    assert window.document.fabrics[fab_p0].name != "Kona Terracotta"

    # Rendered PatchGraphicsItem brush matches the new hex color
    patch_1_item = next(
        item for item in window.canvas.patch_items() if item.patch_index == 1
    )
    assert patch_1_item.brush().color().name().lower() == "#c45b43"


def test_zoom_and_grid_line_toggle(window: MainWindow) -> None:
    initial_zoom = window.canvas.current_zoom()
    window.canvas.zoom_in()
    assert window.canvas.current_zoom() > initial_zoom
    window.canvas.zoom_out()
    assert window.canvas.current_zoom() == pytest.approx(initial_zoom)

    window.action_toggle_grid.setChecked(False)
    assert window.canvas.show_grid_lines is False
    window.action_toggle_grid.setChecked(True)
    assert window.canvas.show_grid_lines is True


def test_new_save_and_open_gracie_roundtrip(window: MainWindow, tmp_path: Path) -> None:
    # Configure a new document via NewQuiltDialog
    dialog = NewQuiltDialog(window)
    dialog.name_edit.setText("Starburst Throw")
    dialog.cols_spin.setValue(3)
    dialog.rows_spin.setValue(2)
    dialog.cell_width_spin.setValue(10.0)
    dialog.cell_height_spin.setValue(10.0)
    built = dialog.build_document()
    assert built.name == "Starburst Throw"
    assert built.width_in == 30.0
    assert built.height_in == 20.0

    window.load_document(built)
    assert window.palette.select_block_by_name("Nine-Patch")
    window.set_tool(CanvasTool.PLACE_BLOCK)
    window.canvas.click_inch_point(5.0, 5.0)  # cell 0,0 -> 9 patches
    assert len(window.canvas.patch_items()) == 9

    # Save (auto-appends .gracie extension)
    saved_path = tmp_path / "starburst_throw"
    assert window.save_file(saved_path) is True
    expected_file = tmp_path / "starburst_throw.gracie"
    assert expected_file.exists()
    assert window.current_file == expected_file
    assert not window.is_modified

    # Replace with blank quilt, then reopen saved .gracie file
    window.load_document(create_new_quilt_document(name="Blank"))
    assert window.canvas.patch_items() == []

    assert window.open_file(expected_file) is True
    assert window.document.name == "Starburst Throw"
    assert window.current_file == expected_file
    assert not window.is_modified
    assert len(window.canvas.patch_items()) == 9
