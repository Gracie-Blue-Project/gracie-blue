from __future__ import annotations

import os
from collections.abc import Generator

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    BLOCK_GRID_TYPES,
    FABRIC_ONLY_GRID_TYPES,
    create_grid_geometry,
    is_fabric_only_grid,
    polygon_interior_point,
    wedding_ring_region_kind,
)
from gracie_blue.models import GridLayer, RectBounds
from gracie_blue.operations import GridPatchTarget, RecolorScope, recolor, resolve_patch_fabric
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.dialogs import create_new_quilt_document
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


def test_grid_role_classification_and_wedding_ring_regions() -> None:
    assert BLOCK_GRID_TYPES == frozenset({"square", "on_point", "modular"})
    assert FABRIC_ONLY_GRID_TYPES == frozenset(
        {
            "hex",
            "diamond",
            "triangle",
            "wedding_ring",
            "clamshell",
            "apple_core",
            "tumbler",
            "strip",
        }
    )
    assert not is_fabric_only_grid("square")
    assert not is_fabric_only_grid("on_point")
    assert not is_fabric_only_grid("modular")
    for gtype in (
        "hex",
        "diamond",
        "triangle",
        "wedding_ring",
        "clamshell",
        "apple_core",
        "tumbler",
        "strip",
    ):
        assert is_fabric_only_grid(gtype)

    assert wedding_ring_region_kind("c:0,0") == "center"
    assert wedding_ring_region_kind("x:1,2") == "cornerstone"
    assert wedding_ring_region_kind("mh:0,1") == "melon"
    assert wedding_ring_region_kind("mv:2,0") == "melon"
    assert wedding_ring_region_kind("aht:0,0:2") == "arc"
    assert wedding_ring_region_kind("ahb:1,0:0") == "arc"
    assert wedding_ring_region_kind("avl:0,1:1") == "arc"
    assert wedding_ring_region_kind("avr:2,2:0") == "arc"
    assert wedding_ring_region_kind("1,1") is None


def test_tool_options_adapt_between_block_and_fabric_grids(window: MainWindow) -> None:
    # Default square grid -> block mode
    assert not window.tool_options.fabric_grid_mode
    assert window.tool_options.tool_badge.text() == "Place Block"
    assert not window.tool_options.place_block_combo.isHidden()
    assert window.tool_options.place_fabric_combo.isHidden()

    # Load hex grid -> fabric paint mode
    hex_doc = create_new_quilt_document(
        name="Hex Test", cols=3, rows=3, cell_width_in=6.0, cell_height_in=6.0, grid_type="hex"
    )
    window.load_document(hex_doc)
    assert window.tool_options.fabric_grid_mode
    assert window.tool_options.tool_badge.text() == "Paint Fabric"
    assert window.tool_options.place_block_combo.isHidden()
    assert not window.tool_options.place_fabric_combo.isHidden()
    assert window.tool_options.fill_empty_button.text() == "Fill Empty Cells"

    # Load wedding_ring grid -> fabric paint mode + Auto-Color Rings & Region scope button
    wr_doc = create_new_quilt_document(
        name="Wedding Ring Test",
        cols=2,
        rows=2,
        cell_width_in=12.0,
        cell_height_in=12.0,
        grid_type="wedding_ring",
    )
    window.load_document(wr_doc)
    assert window.tool_options.fabric_grid_mode
    assert window.tool_options.fill_empty_button.text() == "Auto-Color Rings"
    assert window.tool_options.scope_buttons[RecolorScope.BLOCK].text() == "Region"

    # Switch to on_point -> back to block mode!
    op_doc = create_new_quilt_document(
        name="On-Point Test",
        cols=3,
        rows=3,
        cell_width_in=8.0,
        cell_height_in=8.0,
        grid_type="on_point",
    )
    window.load_document(op_doc)
    assert not window.tool_options.fabric_grid_mode
    assert window.tool_options.tool_badge.text() == "Place Block"
    assert not window.tool_options.place_block_combo.isHidden()
    assert window.tool_options.scope_buttons[RecolorScope.BLOCK].text() == "Block"


def test_drag_painting_on_hex_grid_uses_single_undo_step(window: MainWindow) -> None:
    doc = create_new_quilt_document(
        name="Hex Paint Stroke",
        cols=4,
        rows=4,
        cell_width_in=6.0,
        cell_height_in=6.0,
        grid_type="hex",
    )
    window.load_document(doc)
    layer = window.canvas.active_grid_layer()
    assert isinstance(layer, GridLayer)

    assert window.palette.select_fabric_by_name("Kona Indigo")
    window.set_tool(CanvasTool.PLACE_BLOCK)

    bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    geom = create_grid_geometry(layer.grid_spec, canvas_bounds=bounds)
    keys = [k for k in ("0,0", "1,0", "2,0") if k in set(geom.all_cell_keys())]
    assert len(keys) == 3
    pts = [polygon_interior_point(geom.cell_polygon(k)) for k in keys]

    history_before = window.history.current_index
    window.canvas.paint_drag_inch_points(pts)

    # All 3 cells painted with Solid Square and Indigo, committed as ONE Undo step
    assert all(k in layer.cells for k in keys)
    for k in keys:
        blk = window.document.blocks[layer.cells[k].block_key]
        assert blk.name == "Solid Square"
        fab_key = resolve_patch_fabric(window.document, layer, k, 0)
        assert fab_key is not None
        assert window.document.fabrics[fab_key].name == "Kona Indigo"
    assert window.history.current_index == history_before + 1

    # Single Undo reverts the entire drag stroke
    assert window.undo()
    reverted_layer = window.canvas.active_grid_layer()
    assert isinstance(reverted_layer, GridLayer)
    assert reverted_layer.cells == {}


def test_recolor_tool_paints_empty_cells_and_wedding_ring_region_recolor(
    window: MainWindow,
) -> None:
    # 1. RECOLOR tool clicks an empty triangle cell and paints it directly
    tri_doc = create_new_quilt_document(
        name="Triangle Empty Paint",
        cols=3,
        rows=3,
        cell_width_in=6.0,
        cell_height_in=6.0,
        grid_type="triangle",
    )
    window.load_document(tri_doc)
    tri_layer = window.canvas.active_grid_layer()
    assert isinstance(tri_layer, GridLayer)
    bounds = RectBounds(0.0, 0.0, tri_doc.width_in, tri_doc.height_in)
    tri_geom = create_grid_geometry(tri_layer.grid_spec, canvas_bounds=bounds)
    sample_key = tri_geom.all_cell_keys()[0]
    pt = polygon_interior_point(tri_geom.cell_polygon(sample_key))

    assert window.palette.select_fabric_by_name("Kona Ochre")
    window.set_tool(CanvasTool.RECOLOR)
    window.canvas.click_inch_point(*pt)

    assert sample_key in tri_layer.cells
    fab_key = resolve_patch_fabric(window.document, tri_layer, sample_key, 0)
    assert fab_key is not None
    assert window.document.fabrics[fab_key].name == "Kona Ochre"

    # 2. Double Wedding Ring: RecolorScope.BLOCK ("Region") recolors all cornerstones together
    wr_doc = create_new_quilt_document(
        name="DWR Region Recolor",
        cols=2,
        rows=2,
        cell_width_in=12.0,
        cell_height_in=12.0,
        grid_type="wedding_ring",
    )
    window.load_document(wr_doc)
    filled = window.fill_empty_cells_on_active_layer()
    assert filled > 0

    wr_layer = window.canvas.active_grid_layer()
    assert isinstance(wr_layer, GridLayer)
    cornerstones = [k for k in wr_layer.cells if k.startswith("x:")]
    centers = [k for k in wr_layer.cells if k.startswith("c:")]
    assert len(cornerstones) >= 4
    assert len(centers) >= 4

    orig_center_fab = resolve_patch_fabric(window.document, wr_layer, centers[0], 0)
    assert window.palette.select_fabric_by_name("Kona Crimson")
    crimson_fab = window.palette.selected_fabric()
    assert crimson_fab is not None
    crimson_key = window.document.ensure_library_fabric(crimson_fab)

    res = recolor(
        window.document,
        GridPatchTarget(layer_id=wr_layer.id, cell_key=cornerstones[0], patch_index=0),
        crimson_key,
        RecolorScope.BLOCK,
    )
    assert res.changed_count >= len(cornerstones)
    for cs_key in cornerstones:
        assert resolve_patch_fabric(window.document, wr_layer, cs_key, 0) == crimson_key
    # Centers should remain untouched
    assert resolve_patch_fabric(window.document, wr_layer, centers[0], 0) == orig_center_fab

    # Meanwhile RecolorScope.PATCH paints only a single cornerstone
    assert window.palette.select_fabric_by_name("Kona Coral")
    coral_fab = window.palette.selected_fabric()
    assert coral_fab is not None
    coral_key = window.document.ensure_library_fabric(coral_fab)
    res_patch = recolor(
        window.document,
        GridPatchTarget(layer_id=wr_layer.id, cell_key=cornerstones[0], patch_index=0),
        coral_key,
        RecolorScope.PATCH,
    )
    assert res_patch.changed_count == 1
    assert resolve_patch_fabric(window.document, wr_layer, cornerstones[0], 0) == coral_key
    assert resolve_patch_fabric(window.document, wr_layer, cornerstones[1], 0) == crimson_key
