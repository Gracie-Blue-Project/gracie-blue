from __future__ import annotations

import os
from collections.abc import Iterator

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import create_grid_geometry, polygon_interior_point
from gracie_blue.models import BorderLayer, BorderWidths, GridLayer
from gracie_blue.operations import resolve_patch_fabric
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    AddBorderDialog,
    AddGridLayerDialog,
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
    win._is_modified = False
    win.close()
    repo.close()


@pytest.mark.parametrize("grid_type", ["on_point", "hex", "diamond", "triangle"])
def test_custom_grids_place_and_render_on_canvas(window: MainWindow, grid_type: str) -> None:
    doc = create_new_quilt_document(
        name=f"Test {grid_type}",
        cols=3,
        rows=3,
        cell_width_in=8.0,
        cell_height_in=8.0,
        grid_type=grid_type,
    )
    window.load_document(doc)
    layer = window.canvas.active_grid_layer()
    assert isinstance(layer, GridLayer)
    assert layer.grid_spec.grid_type == grid_type

    geom = create_grid_geometry(layer.grid_spec)
    center = polygon_interior_point(geom.cell_polygon("1,1"))

    assert window.palette.select_block_by_name("Half-Square Triangle")
    window.set_tool(CanvasTool.PLACE_BLOCK)
    window.canvas.click_inch_point(*center)

    assert "1,1" in layer.cells
    expected_patches = 2 if grid_type == "on_point" else 1
    assert len(window.canvas.patch_items()) == expected_patches


def test_dialogs_and_interactive_stacked_borders_with_recolor(window: MainWindow) -> None:
    # Verify NewQuiltDialog supports selecting non-square grid geometry
    nq = NewQuiltDialog(window)
    hex_idx = nq.grid_type_combo.findData("hex")
    assert hex_idx >= 0
    nq.grid_type_combo.setCurrentIndex(hex_idx)
    hex_doc = nq.build_document()
    assert isinstance(hex_doc.layers[0], GridLayer)
    assert hex_doc.layers[0].grid_spec.grid_type == "hex"

    # Verify AddGridLayerDialog produces a custom grid spec
    gd = AddGridLayerDialog(default_name="Diamond Overlay", parent=window)
    dia_idx = gd.grid_type_combo.findData("diamond")
    gd.grid_type_combo.setCurrentIndex(dia_idx)
    gname, gspec = gd.build_name_and_spec()
    assert gname == "Diamond Overlay"
    assert gspec.grid_type == "diamond"

    # Place an HST on the default 4x4 square grid using Kona Indigo
    assert window.palette.select_fabric_by_name("Kona Indigo")
    assert window.palette.select_block_by_name("Half-Square Triangle")
    window.set_tool(CanvasTool.PLACE_BLOCK)
    window.canvas.click_inch_point(6.0, 6.0)

    # Stack Border 1 (2" solid cornerstone) via AddBorderDialog config
    bd = AddBorderDialog(
        fabrics=window.palette.all_fabrics(),
        blocks=window._library_repo.list_blocks(),
        default_name="Inner Border",
        parent=window,
    )
    bd.top_spin.setValue(2.0)  # linked -> all 4 widths become 2.0
    assert bd.left_spin.value() == pytest.approx(2.0)
    cs_idx = bd.corner_style_combo.findData("cornerstone")
    bd.corner_style_combo.setCurrentIndex(cs_idx)
    cfg = bd.build_config()

    b1 = window.add_border_layer(
        name=str(cfg["name"]),
        widths_in=cfg["widths_in"],  # type: ignore[arg-type]
        corner_style=cfg["corner_style"],  # type: ignore[arg-type]
        fill_mode=cfg["fill_mode"],  # type: ignore[arg-type]
        primary_fabric=cfg["primary_fabric"],  # type: ignore[arg-type]
        secondary_fabric=cfg["secondary_fabric"],  # type: ignore[arg-type]
    )
    assert isinstance(b1, BorderLayer)
    assert len(window.canvas.border_items()) == 8  # 4 edges + 4 cornerstones

    # Stack Border 2 (4" pieced Piano Keys around Border 1 — default keeps quilt at 48"x48")
    b2 = window.add_border_layer(
        name="Piano Keys Outer",
        widths_in=BorderWidths.uniform(4.0),
        corner_style="butt",
        fill_mode="pieced",
        pieced_unit_length_in=4.0,
    )
    assert isinstance(b2, BorderLayer)
    # Guided default: quilt stays 48x48; b2 outer [0..48], b1 inner [4..44], grid [6..42]
    assert window.document.width_in == pytest.approx(48.0)
    assert len(window.canvas.border_items()) > 45

    # Recolor top-left cornerstone of Border 1 in PATCH scope
    # Border 1 outer bounds are (4, 4) to (44, 44), so its top-left cornerstone is [4..6, 4..6]
    window.select_active_layer(b1.id)
    window.set_tool(CanvasTool.RECOLOR)
    window.action_scope_patch.trigger()
    assert window.palette.select_fabric_by_name("Kona Terracotta")
    window.canvas.click_inch_point(5.0, 5.0)
    fab_tl = b1.border_spec.cornerstone_fabrics["top_left"]
    fab_tr = b1.border_spec.cornerstone_fabrics["top_right"]
    assert window.document.fabrics[fab_tl].name == "Kona Terracotta"
    assert window.document.fabrics[fab_tr].name != "Kona Terracotta"

    # Global ALL_LAYERS recolor on Border 1 top edge (Kona Indigo) -> swaps grid_1 AND border_1!
    window.action_scope_all.trigger()
    assert window.palette.select_fabric_by_name("Kona Sage")
    window.canvas.click_inch_point(20.0, 5.0)  # Border 1 top edge [6..42, 4..6]
    assert window.document.fabrics[b1.border_spec.edge_fabrics["top"]].name == "Kona Sage"
    grid = window.document.get_layer("layer_1")
    assert isinstance(grid, GridLayer)
    grid_fab_id = resolve_patch_fabric(window.document, grid, "0,0", 0)
    assert grid_fab_id is not None
    assert window.document.fabrics[grid_fab_id].name == "Kona Sage"


@pytest.mark.parametrize("grid_type", ["on_point", "hex", "diamond", "triangle"])
def test_non_square_canvas_fill_clips_rendered_patches_and_supports_borders(
    window: MainWindow,
    grid_type: str,
) -> None:
    from gracie_blue.geometry import polygon_signed_area
    from gracie_blue.ui.canvas import SCENE_UNITS_PER_INCH

    doc = create_new_quilt_document(
        name=f"Filled {grid_type}",
        cols=3,
        rows=3,
        cell_width_in=10.0,
        cell_height_in=10.0,
        grid_type=grid_type,
    )
    window.load_document(doc)
    assert doc.width_in == pytest.approx(30.0)
    assert doc.height_in == pytest.approx(30.0)

    # Fill every cell (including cropped corner/edge setting cells) with HST
    assert window.palette.select_block_by_name("Half-Square Triangle")
    filled = window.fill_empty_cells_on_active_layer()
    assert filled > 9  # includes cropped edge/corner cells beyond interior 3x3

    # Every rendered PatchGraphicsItem stays strictly within [0, 30] x [0, 30] inches
    # and their areas sum to the exact quilt canvas area 900.0 sq in!
    total_patch_area_in = 0.0
    for item in window.canvas.patch_items():
        poly = item.polygon()
        pts_in = [(pt.x() / SCENE_UNITS_PER_INCH, pt.y() / SCENE_UNITS_PER_INCH) for pt in poly]
        for x, y in pts_in:
            assert -1e-4 <= x <= 30.0 + 1e-4
            assert -1e-4 <= y <= 30.0 + 1e-4
        total_patch_area_in += abs(polygon_signed_area(pts_in))
    assert total_patch_area_in == pytest.approx(900.0, abs=1e-2)

    # Stacking a 3" border in default guided mode keeps quilt at 30x30 and crops inner grid to 24x24
    b1 = window.add_border_layer(
        name="Outer Frame",
        widths_in=BorderWidths.uniform(3.0),
        corner_style="mitered",
    )
    assert window.document.width_in == pytest.approx(30.0)
    assert window.document.height_in == pytest.approx(30.0)
    grid = window.document.get_layer("layer_1")
    assert isinstance(grid, GridLayer)
    assert grid.grid_spec.origin_x_in == pytest.approx(3.0)
    assert grid.grid_spec.clip_width_in == pytest.approx(24.0)
    assert grid.grid_spec.clip_height_in == pytest.approx(24.0)

    # Deleting the border automatically expands the constrained grid back to 30x30 at (0, 0)
    assert window.delete_layer(b1.id) is True
    assert grid.grid_spec.origin_x_in == pytest.approx(0.0)
    assert grid.grid_spec.clip_width_in == pytest.approx(30.0)

    # Explicit auto_expand_canvas=True expands quilt outward to 36x36 while keeping 30x30 inner grid
    window.add_border_layer(
        name="Expanded Frame",
        widths_in=BorderWidths.uniform(3.0),
        corner_style="mitered",
        auto_expand_canvas=True,
    )
    assert window.document.width_in == pytest.approx(36.0)
    assert window.document.height_in == pytest.approx(36.0)
    assert grid.grid_spec.origin_x_in == pytest.approx(3.0)
    assert grid.grid_spec.clip_width_in == pytest.approx(30.0)
