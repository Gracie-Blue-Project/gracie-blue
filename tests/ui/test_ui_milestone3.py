from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.models import Fabric, GridLayer
from gracie_blue.operations import RecolorScope, resolve_patch_fabric
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    AddFabricDialog,
    CanvasTool,
    MainWindow,
    average_image_hex,
    build_fabric_brush,
    clear_texture_cache,
    render_fabric_icon,
)
from gracie_blue.ui.canvas import SCENE_UNITS_PER_INCH
from gracie_blue.ui.layers_panel import COL_LOCKED, COL_VISIBLE


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def window(qapp: QApplication) -> Iterator[MainWindow]:
    clear_texture_cache()
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def test_layers_panel_add_rename_reorder_visibility_lock_opacity_delete(
    window: MainWindow,
) -> None:
    assert window.layers_panel.displayed_layer_ids() == ["layer_1"]
    assert not window.layers_panel.delete_button.isEnabled()

    # Place a block on layer_1 at (0,0)
    window.canvas.click_inch_point(4.0, 4.0)
    assert len(window.canvas.patch_items()) == 2

    # Add a second grid layer via panel button
    window.layers_panel.add_button.click()
    assert [layer.id for layer in window.document.layers] == ["layer_1", "layer_2"]
    assert window.layers_panel.displayed_layer_ids() == ["layer_2", "layer_1"]
    assert window.canvas.active_layer_id == "layer_2"
    assert window.layers_panel.delete_button.isEnabled()

    # Place a block on layer_2 at (1,0) (x in [12..24], y in [0..12])
    window.canvas.click_inch_point(16.0, 4.0)
    assert len(window.canvas.patch_items()) == 4

    # Rename layer_2
    window.rename_layer("layer_2", "Overlay Accent")
    assert window.document.get_layer("layer_2").name == "Overlay Accent"
    top_item = window.layers_panel.tree.topLevelItem(0)
    assert top_item is not None
    assert top_item.text(2) == "Overlay Accent"

    # Change opacity via slider -> updates model and rendered patch items
    window.layers_panel.set_selected_opacity(0.45)
    assert window.document.get_layer("layer_2").opacity == pytest.approx(0.45)
    layer2_patches = [p for p in window.canvas.patch_items() if p.layer_id == "layer_2"]
    assert len(layer2_patches) == 2
    assert all(p.opacity() == pytest.approx(0.45) for p in layer2_patches)

    # Toggle visibility OFF via checkbox -> removes layer_2 patches from scene
    top_item = window.layers_panel.tree.topLevelItem(0)
    assert top_item is not None
    top_item.setCheckState(COL_VISIBLE, Qt.CheckState.Unchecked)
    assert window.document.get_layer("layer_2").visible is False
    assert all(p.layer_id == "layer_1" for p in window.canvas.patch_items())

    # Toggle visibility back ON
    top_item = window.layers_panel.tree.topLevelItem(0)
    assert top_item is not None
    top_item.setCheckState(COL_VISIBLE, Qt.CheckState.Checked)
    assert window.document.get_layer("layer_2").visible is True

    # Lock layer_2 via checkbox -> blocks placement on layer_2
    top_item = window.layers_panel.tree.topLevelItem(0)
    assert top_item is not None
    top_item.setCheckState(COL_LOCKED, Qt.CheckState.Checked)
    assert window.document.get_layer("layer_2").locked is True
    window.canvas.click_inch_point(30.0, 4.0)  # cell 2,0 should stay empty
    layer2 = window.document.get_layer("layer_2")
    assert isinstance(layer2, GridLayer)
    assert "2,0" not in layer2.cells

    # Reorder: move layer_2 down -> doc order becomes [layer_2, layer_1]
    window.layers_panel.move_selected_down()
    assert [layer.id for layer in window.document.layers] == ["layer_2", "layer_1"]
    assert window.layers_panel.displayed_layer_ids() == ["layer_1", "layer_2"]
    z_layer1 = next(p.zValue() for p in window.canvas.patch_items() if p.layer_id == "layer_1")
    z_layer2 = next(p.zValue() for p in window.canvas.patch_items() if p.layer_id == "layer_2")
    assert z_layer1 > z_layer2

    # Move layer_2 back up
    window.layers_panel.move_selected_up()
    assert [layer.id for layer in window.document.layers] == ["layer_1", "layer_2"]

    # Delete layer_2 via delete button -> cannot delete final remaining layer
    window.layers_panel.delete_button.click()
    assert [layer.id for layer in window.document.layers] == ["layer_1"]
    assert not window.layers_panel.delete_button.isEnabled()
    assert window.delete_layer("layer_1") is False


def test_recolor_scopes_toolbar_end_to_end(window: MainWindow) -> None:
    # Layer 1: Nine-Patch at (0,0) and HST at (1,0), both starting with Kona Indigo (slot 1)
    assert window.palette.select_fabric_by_name("Kona Indigo")
    assert window.palette.select_block_by_name("Nine-Patch")
    window.canvas.click_inch_point(6.0, 6.0)  # cell 0,0 on layer_1

    assert window.palette.select_block_by_name("Half-Square Triangle")
    window.canvas.click_inch_point(18.0, 6.0)  # cell 1,0 on layer_1

    # Layer 2: HST at (2,0) also using Kona Indigo (slot 1)
    window.add_grid_layer("Top Layer")
    window.canvas.click_inch_point(30.0, 6.0)  # cell 2,0 on layer_2

    layer1 = window.document.get_layer("layer_1")
    layer2 = window.document.get_layer("layer_2")
    assert isinstance(layer1, GridLayer)
    assert isinstance(layer2, GridLayer)

    # Switch back to layer_1 and Recolor tool
    window.select_active_layer("layer_1")
    window.set_tool(CanvasTool.RECOLOR)

    def _fabric_name(layer: GridLayer, cell_key: str, patch_idx: int) -> str:
        fab_id = resolve_patch_fabric(window.document, layer, cell_key, patch_idx)
        assert fab_id is not None
        return window.document.fabrics[fab_id].name

    # 1) Patch scope: click top-left square (2, 2) of Nine-Patch -> paints only patch 0
    window.action_scope_patch.trigger()
    assert window.recolor_scope == RecolorScope.PATCH
    assert window.palette.select_fabric_by_name("Kona Ochre")
    window.canvas.click_inch_point(2.0, 2.0)
    assert _fabric_name(layer1, "0,0", 0) == "Kona Ochre"
    assert _fabric_name(layer1, "0,0", 2) == "Kona Indigo"

    # 2) Block scope: click top-right square (10, 2) (patch 2, slot 1) -> paints all slot 1 in 0,0
    window.action_scope_block.trigger()
    assert window.recolor_scope == RecolorScope.BLOCK
    assert window.palette.select_fabric_by_name("Kona Sage")
    window.canvas.click_inch_point(10.0, 2.0)
    for slot1_idx in (0, 2, 4, 6, 8):
        assert _fabric_name(layer1, "0,0", slot1_idx) == "Kona Sage"
    # Neighbor cell 1,0 on layer_1 is still Kona Indigo
    assert _fabric_name(layer1, "1,0", 0) == "Kona Indigo"

    # 3) Layer scope: click slot 2 (Kona Snow) in cell 0,0 -> swaps across layer_1 only
    window.action_scope_layer.trigger()
    assert window.recolor_scope == RecolorScope.LAYER
    assert window.palette.select_fabric_by_name("Kona Butter")
    window.canvas.click_inch_point(6.0, 2.0)
    assert _fabric_name(layer1, "0,0", 1) == "Kona Butter"
    assert _fabric_name(layer1, "1,0", 1) == "Kona Butter"
    # Layer 2's Kona Snow patch is untouched
    assert _fabric_name(layer2, "2,0", 1) == "Kona Snow"

    # 4) All Layers scope: click Kona Indigo in cell 1,0 -> swaps on BOTH layer_1 and layer_2
    window.action_scope_all.trigger()
    assert window.recolor_scope == RecolorScope.ALL_LAYERS
    assert window.palette.select_fabric_by_name("Kona Terracotta")
    window.canvas.click_inch_point(14.0, 2.0)
    assert _fabric_name(layer1, "1,0", 0) == "Kona Terracotta"
    assert _fabric_name(layer2, "2,0", 0) == "Kona Terracotta"


def test_tiled_fabric_image_texture_and_fallback(window: MainWindow, tmp_path: Path) -> None:
    # Create a small 64x64 two-tone gingham swatch PNG with Pillow
    swatch_path = tmp_path / "blue_gingham.png"
    img = Image.new("RGB", (64, 64), (40, 90, 160))
    for y in range(32):
        for x in range(32):
            img.putpixel((x, y), (220, 235, 250))
    img.save(swatch_path)

    avg_hex = average_image_hex(swatch_path)
    assert avg_hex is not None and avg_hex.startswith("#")

    # Build fabric via AddFabricDialog
    dialog = AddFabricDialog(window)
    dialog.name_edit.setText("Blue Gingham")
    dialog.manufacturer_edit.setText("Gracie Studio")
    dialog.image_path_edit.setText(str(swatch_path))
    dialog.scale_spin.setValue(3.0)
    dialog.set_color_hex(avg_hex)
    built_fabric = dialog.build_fabric()

    saved = window.add_fabric_to_library(built_fabric)
    assert saved.image_path == str(swatch_path)
    assert window.palette.selected_fabric() is not None
    assert window.palette.selected_fabric().name == "Blue Gingham"

    # Icon renders cleanly for image-backed fabric
    icon = render_fabric_icon(saved, 32)
    assert not icon.isNull()

    # Place Solid Square using Blue Gingham -> verify scaled TexturePattern QBrush
    assert window.palette.select_block_by_name("Solid Square")
    window.set_tool(CanvasTool.PLACE_BLOCK)
    window.canvas.click_inch_point(6.0, 6.0)

    items = window.canvas.patch_items()
    assert len(items) == 1
    brush = items[0].brush()
    assert brush.style() == Qt.BrushStyle.TexturePattern
    expected_scale = (3.0 * SCENE_UNITS_PER_INCH) / 64.0
    assert brush.transform().m11() == pytest.approx(expected_scale)
    assert brush.transform().m22() == pytest.approx(expected_scale)

    # Missing image path falls back gracefully to solid color brush
    missing_fab = Fabric(
        name="Missing Swatch",
        color_hex="#ABCDEF",
        image_path=str(tmp_path / "does_not_exist.png"),
    )
    fallback_brush = build_fabric_brush(missing_fab)
    assert fallback_brush.style() == Qt.BrushStyle.SolidPattern
    assert fallback_brush.color().name().lower() == "#abcdef"
