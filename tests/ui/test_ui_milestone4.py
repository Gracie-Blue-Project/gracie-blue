from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import SubUnitKind, SymmetryMode
from gracie_blue.models import GridLayer
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import BlockDesignerDialog, CanvasTool, MainWindow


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
    win._is_modified = False
    win.close()
    repo.close()


def test_block_designer_dialog_build_edit_and_delete_custom_block(window: MainWindow) -> None:
    # Design a Pinwheel inside BlockDesignerDialog
    dialog = BlockDesignerDialog(parent=window)
    dialog.state.grid_cols = 2
    dialog.state.grid_rows = 2
    dialog.state.symmetry = SymmetryMode.ROTATE_4
    assert dialog.state.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    p_idx = dialog.state.patch_index_at((0.15, 0.15))
    assert p_idx is not None
    assert dialog.state.paint_patch_slot(p_idx, 2, use_symmetry=True)
    dialog.name_edit.setText("Studio Pinwheel")
    dialog.canvas.rebuild_scene()
    dialog._sync_ui()

    assert "Patches: 8" in dialog.stats_label.text()
    assert dialog.btn_undo.isEnabled()

    built = dialog.build_block()
    saved = window.save_block_to_library(built)
    assert saved.name == "Studio Pinwheel"
    assert window.palette.selected_block() is not None
    assert window.palette.selected_block().name == "Studio Pinwheel"
    assert window.palette.delete_block_button.isEnabled()

    # Place our newly designed Pinwheel onto the quilt canvas!
    window.set_tool(CanvasTool.PLACE_BLOCK)
    window.canvas.click_inch_point(6.0, 6.0)
    assert len(window.canvas.patch_items()) == 8

    # Edit custom block in-place -> updates existing record rather than duplicating
    edit_dialog = BlockDesignerDialog(initial_block=saved, edit_in_place=True, parent=window)
    edit_dialog.name_edit.setText("Studio Pinwheel v2")
    updated = window.save_block_to_library(edit_dialog.build_block())
    assert updated.source_library_id == saved.source_library_id
    assert updated.name == "Studio Pinwheel v2"

    # Deleting custom block works; built-in blocks cannot be deleted
    assert window.delete_block_from_library(updated) is True
    assert window.palette.select_block_by_name("Nine-Patch")
    nine_patch = window.palette.selected_block()
    assert nine_patch is not None
    assert not window.palette.delete_block_button.isEnabled()
    assert window.delete_block_from_library(nine_patch) is False


def test_select_cells_and_compose_reusable_block_in_main_window(window: MainWindow) -> None:
    # Place 4 rotated HSTs in cells (0,0), (1,0), (1,1), (0,1)
    assert window.palette.select_block_by_name("Half-Square Triangle")
    window.set_tool(CanvasTool.PLACE_BLOCK)

    window.canvas.click_inch_point(6.0, 6.0)  # (0,0) rot 0
    window.canvas.click_inch_point(18.0, 6.0)  # (1,0) rot 0
    window.canvas.click_inch_point(18.0, 6.0)  # (1,0) rot 90
    window.canvas.click_inch_point(18.0, 18.0)  # (1,1) rot 0
    window.canvas.click_inch_point(18.0, 18.0)  # (1,1) rot 90
    window.canvas.click_inch_point(18.0, 18.0)  # (1,1) rot 180
    window.canvas.click_inch_point(6.0, 18.0)  # (0,1) rot 0
    window.canvas.click_inch_point(6.0, 18.0)  # (0,1) rot 90
    window.canvas.click_inch_point(6.0, 18.0)  # (0,1) rot 180
    window.canvas.click_inch_point(6.0, 18.0)  # (0,1) rot 270

    # Select the 2x2 cells -> Save Selection as Block action becomes enabled
    window.set_tool(CanvasTool.SELECT_CELLS)
    assert not window.action_save_selection_block.isEnabled()
    window.canvas.set_selected_cells(["0,0", "1,0", "0,1", "1,1"])
    assert window.action_save_selection_block.isEnabled()

    composed = window.compose_selection_as_block("Canvas Pinwheel")
    saved = window.save_block_to_library(composed)
    assert len(saved.patches) == 8

    # Stamp the newly composed Pinwheel into cell (2,2) as a single block!
    window.set_tool(CanvasTool.PLACE_BLOCK)
    window.canvas.click_inch_point(30.0, 30.0)
    layer = window.canvas.active_grid_layer()
    assert isinstance(layer, GridLayer)
    assert "2,2" in layer.cells
    cell_22_patches = [p for p in window.canvas.patch_items() if p.cell_key == "2,2"]
    assert len(cell_22_patches) == 8


def test_main_window_svg_pack_and_quilt_block_imports(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    svg_file = tmp_path / "custom_shoo_fly.svg"
    svg_file.write_text(
        """
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 90 90">
          <polygon points="0,0 30,0 0,30" fill="#F7F7F4"/>
          <polygon points="30,0 30,30 0,30" fill="#2B4C7E"/>
          <rect x="30" y="0" width="30" height="30" fill="#F7F7F4"/>
          <polygon points="60,0 90,0 90,30" fill="#F7F7F4"/>
          <polygon points="60,0 90,30 60,30" fill="#2B4C7E"/>
          <rect x="0" y="30" width="30" height="30" fill="#F7F7F4"/>
          <rect x="30" y="30" width="30" height="30" fill="#2B4C7E"/>
          <rect x="60" y="30" width="30" height="30" fill="#F7F7F4"/>
          <polygon points="0,60 30,60 0,90" fill="#2B4C7E"/>
          <polygon points="30,60 30,90 0,90" fill="#F7F7F4"/>
          <rect x="30" y="60" width="30" height="30" fill="#F7F7F4"/>
          <polygon points="60,60 90,60 90,90" fill="#2B4C7E"/>
          <polygon points="60,60 90,90 60,90" fill="#F7F7F4"/>
        </svg>
        """,
        encoding="utf-8",
    )

    imported = window.import_svg_block_file(svg_file)
    assert imported.name == "Custom Shoo Fly"
    assert len(imported.patches) == 13
    assert window.palette.selected_block() is not None
    assert window.palette.selected_block().name == "Custom Shoo Fly"

    # Export custom blocks to .gracieblock pack and re-import (auto-deduplicates name!)
    pack_path = tmp_path / "my_blocks.gracieblock"
    exported_count = window.export_custom_blocks_file(pack_path)
    assert exported_count == 1
    assert pack_path.exists()

    reimported = window.import_block_pack_file(pack_path)
    assert len(reimported) == 1
    assert reimported[0].name == "Custom Shoo Fly (2)"

    # Place Custom Shoo Fly in quilt, save .gracie, then extract into library
    window.canvas.click_inch_point(6.0, 6.0)
    quilt_path = tmp_path / "shoo_quilt.gracie"
    assert window.save_file(quilt_path) is True
    extracted = window.import_blocks_from_quilt_file(quilt_path)
    assert len(extracted) == 1
    assert extracted[0].name.startswith("Custom Shoo Fly")
