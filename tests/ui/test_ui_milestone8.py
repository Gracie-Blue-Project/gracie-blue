from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.models import Fabric, GridLayer
from gracie_blue.operations import RecolorScope
from gracie_blue.storage import AutosaveManager, LibraryRepository, RecentFilesStore
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.textures import build_fabric_brush


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


@pytest.fixture
def main_window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    repo = LibraryRepository(":memory:")
    recent = RecentFilesStore(tmp_path / "recent.json")
    autosave = AutosaveManager(tmp_path / "autosave")
    win = MainWindow(
        library_repo=repo,
        recent_files_store=recent,
        autosave_manager=autosave,
    )
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def test_global_undo_and_redo_across_edits(main_window: MainWindow) -> None:
    assert not main_window.action_undo.isEnabled()
    assert not main_window.action_redo.isEnabled()

    # 1. Place a block at (0, 0)
    main_window.set_tool(CanvasTool.PLACE_BLOCK)
    main_window.canvas.click_inch_point(6.0, 6.0)
    grid = main_window.document.layers[0]
    assert isinstance(grid, GridLayer)
    assert "0,0" in grid.cells
    assert main_window.action_undo.isEnabled()

    # 2. Place a second block at (1, 0)
    main_window.canvas.click_inch_point(18.0, 6.0)
    assert set(grid.cells.keys()) == {"0,0", "1,0"}

    # 3. Recolor patch on (0, 0)
    main_window.set_tool(CanvasTool.RECOLOR)
    main_window.set_recolor_scope(RecolorScope.PATCH)
    main_window.palette.select_fabric_by_name("Kona Terracotta")
    main_window.canvas.click_inch_point(2.0, 2.0)

    # Undo back step by step
    assert main_window.undo() is True  # undo recolor
    assert main_window.undo() is True  # undo second block
    grid_after_2 = main_window.document.layers[0]
    assert isinstance(grid_after_2, GridLayer)
    assert set(grid_after_2.cells.keys()) == {"0,0"}

    assert main_window.undo() is True  # undo first block
    grid_initial = main_window.document.layers[0]
    assert isinstance(grid_initial, GridLayer)
    assert grid_initial.cells == {}
    assert not main_window.action_undo.isEnabled()
    assert main_window.action_redo.isEnabled()

    # Redo forward
    assert main_window.redo() is True
    assert main_window.redo() is True
    grid_redone = main_window.document.layers[0]
    assert isinstance(grid_redone, GridLayer)
    assert set(grid_redone.cells.keys()) == {"0,0", "1,0"}


def test_eyedropper_tool_and_alt_click_quick_sample(main_window: MainWindow) -> None:
    # Place Nine-Patch at (0,0) and recolor a patch with Kona Terracotta
    main_window.palette.select_block_by_name("Nine-Patch")
    main_window.set_tool(CanvasTool.PLACE_BLOCK)
    main_window.canvas.click_inch_point(6.0, 6.0)

    main_window.set_tool(CanvasTool.RECOLOR)
    main_window.palette.select_fabric_by_name("Kona Terracotta")
    main_window.canvas.click_inch_point(2.0, 2.0)

    # Switch away to a different block & fabric
    main_window.palette.select_block_by_name("Solid Square")
    main_window.palette.select_fabric_by_name("Kona Slate")

    # Sample with Eyedropper tool (I)
    main_window.set_tool(CanvasTool.EYEDROPPER)
    main_window.canvas.click_inch_point(2.0, 2.0)
    assert main_window.palette.selected_fabric() is not None
    assert main_window.palette.selected_fabric().name == "Kona Terracotta"
    assert main_window.palette.selected_block() is not None
    assert main_window.palette.selected_block().name == "Nine-Patch"

    # Switch away again and sample via Alt+Click from SELECT_CELLS tool
    main_window.palette.select_fabric_by_name("Kona Ochre")
    main_window.set_tool(CanvasTool.SELECT_CELLS)
    main_window.canvas.click_inch_point(
        2.0, 2.0, modifiers=Qt.KeyboardModifier.AltModifier
    )
    assert main_window.palette.selected_fabric().name == "Kona Terracotta"


def test_grayscale_value_preview_and_seam_line_toggle(
    main_window: MainWindow,
    tmp_path: Path,
) -> None:
    # Verify brush grayscale conversion for solid & image swatch
    solid_fab = Fabric(name="Red", color_hex="#CC2233")
    gray_brush = build_fabric_brush(solid_fab, grayscale=True)
    col = gray_brush.color()
    assert col.red() == col.green() == col.blue()

    swatch_file = tmp_path / "swatch.png"
    Image.new("RGB", (16, 16), (200, 40, 60)).save(swatch_file)
    img_fab = Fabric(name="Print", color_hex="#C8283C", image_path=str(swatch_file))
    gray_img_brush = build_fabric_brush(img_fab, grayscale=True)
    assert not gray_img_brush.texture().isNull()
    sample_px = gray_img_brush.texture().toImage().pixelColor(4, 4)
    assert sample_px.red() == sample_px.green() == sample_px.blue()

    # Toggle Grayscale & Hide Seam Lines on live MainWindow canvas
    main_window.set_tool(CanvasTool.PLACE_BLOCK)
    main_window.canvas.click_inch_point(6.0, 6.0)
    assert len(main_window.canvas.patch_items()) > 0
    assert main_window.canvas.patch_items()[0].pen().style() != Qt.PenStyle.NoPen

    main_window.action_toggle_seams.setChecked(False)
    assert main_window.canvas.show_seam_lines is False
    assert main_window.canvas.patch_items()[0].pen().style() == Qt.PenStyle.NoPen

    main_window.action_toggle_grayscale.setChecked(True)
    assert main_window.canvas.grayscale_mode is True
    p_col = main_window.canvas.patch_items()[0].brush().color()
    assert p_col.red() == p_col.green() == p_col.blue()


def test_rulers_and_display_units_switching(main_window: MainWindow) -> None:
    assert main_window.canvas_container.rulers_visible is True
    assert main_window.document.display_units == "in"
    assert main_window.properties_panel.quilt_width_spin.value() == pytest.approx(48.0)

    # Switch to millimeters -> Properties spinboxes & rulers update cleanly
    main_window.set_display_units("mm")
    assert main_window.document.display_units == "mm"
    assert main_window.canvas_container.h_ruler.display_units == "mm"
    assert main_window.properties_panel.quilt_width_spin.value() == pytest.approx(48.0 * 25.4)

    # Cycle units (mm -> cm -> in)
    main_window.cycle_display_units()
    assert main_window.document.display_units == "cm"
    assert main_window.properties_panel.quilt_width_spin.value() == pytest.approx(48.0 * 2.54)
    main_window.cycle_display_units()
    assert main_window.document.display_units == "in"

    # Toggle rulers visibility
    main_window.action_toggle_rulers.setChecked(False)
    assert main_window.canvas_container.rulers_visible is False


def test_symmetry_copy_paste_scrappy_recent_and_autosave_in_ui(
    main_window: MainWindow,
    tmp_path: Path,
) -> None:
    # 1. 4-Way Symmetry painting places mirrored blocks in all 4 corners on 4x4 grid
    main_window.set_tool(CanvasTool.PLACE_BLOCK)
    main_window.tool_options.place_symmetry_check.setChecked(True)
    main_window.canvas.click_inch_point(6.0, 6.0)
    grid = main_window.document.layers[0]
    assert isinstance(grid, GridLayer)
    assert set(grid.cells.keys()) == {"0,0", "3,0", "0,3", "3,3"}
    assert grid.cells["3,0"].flip_h is True
    assert grid.cells["0,3"].flip_v is True
    assert grid.cells["3,3"].rotation_deg == 180

    # 2. Copy/Paste selected cell
    main_window.canvas.set_selected_cells(["0,0"])
    assert main_window.copy_selected_cells() is True
    pasted = main_window.paste_cells("1,1")
    assert pasted == ["1,1"]
    assert "1,1" in grid.cells

    # 3. Scrappy Randomize
    randomized = main_window.scrappy_randomize_active_layer(seed=123)
    assert randomized >= 1

    # 4. Recent Files & Autosave Recovery
    save_path = tmp_path / "m8_quilt.gracie"
    assert main_window.save_file(save_path) is True
    assert save_path.resolve() in main_window._recent_files.list_existing()
    assert not main_window.has_autosave_recovery()

    # Make an unsaved edit and trigger autosave, then recover into a fresh window
    main_window.document.name = "Recovered Quilt"
    main_window._is_modified = True
    main_window.autosave_now()
    assert main_window.has_autosave_recovery()

    assert main_window.recover_autosave() is True
    assert main_window.document.name == "Recovered Quilt"
    assert main_window.current_file == save_path.resolve()


def test_scrappy_randomize_palette_filter_and_consistent_background(
    main_window: MainWindow,
) -> None:
    from gracie_blue.ui import ScrappyRandomizeDialog

    # Fill 4x4 grid with 2-slot Half-Square Triangles (Slot 1 = foreground, Slot 2 = background)
    assert main_window.palette.select_block_by_name("Half-Square Triangle")
    assert main_window.fill_empty_cells_on_active_layer() == 16
    grid = main_window.document.layers[0]
    assert isinstance(grid, GridLayer)

    # Filter Fabric Palette to a small subset via search ("Warm" tag -> warm fabrics only)
    warm_idx = main_window.palette.fabric_tag_combo.findData("warm")
    assert warm_idx >= 0
    main_window.palette.fabric_tag_combo.setCurrentIndex(warm_idx)
    visible_names = {f.name for f in main_window.palette.visible_fabrics()}
    assert 2 <= len(visible_names) < len(main_window.palette.all_fabrics())

    snow = next(f for f in main_window.palette.all_fabrics() if f.name == "Kona Snow")
    count = main_window.scrappy_randomize_active_layer(
        keep_background_slot=2,
        background_fabric=snow,
        seed=99,
    )
    assert count == 16

    # Every cell kept Kona Snow in Slot 2 and drew Slot 1 strictly from the visible warm pool!
    slot1_names: set[str] = set()
    for cell in grid.cells.values():
        bg_fab = main_window.document.fabrics[cell.slot_fabrics[2]]
        fg_fab = main_window.document.fabrics[cell.slot_fabrics[1]]
        assert bg_fab.name == "Kona Snow"
        assert fg_fab.name in visible_names
        slot1_names.add(fg_fab.name)
    assert len(slot1_names) >= 2

    # Verify ScrappyRandomizeDialog exposes the 5 base pools + saved palettes & bg controls
    pools = main_window._scrappy_fabric_pools()
    dlg = ScrappyRandomizeDialog(
        source_pools=pools,
        all_fabrics=main_window.palette.all_fabrics(),
        target_summary="Target: All 16 filled cell(s)",
        parent=main_window,
    )
    combo_keys = {dlg.source_combo.itemData(i) for i in range(dlg.source_combo.count())}
    assert {"visible_palette", "in_stash", "favorites", "in_quilt", "all_library"} <= combo_keys
    assert dlg.source_combo.count() >= 5
    assert dlg.keep_background_slot() == 2
    assert {f.name for f in dlg.selected_fabrics()} == visible_names
    dlg.keep_bg_check.setChecked(False)
    assert dlg.keep_background_slot() is None
    dlg.close()
