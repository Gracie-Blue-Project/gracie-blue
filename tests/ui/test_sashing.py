from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    SquareGrid,
    build_sashing_pieces,
    polygon_signed_area,
    sync_document_layout,
)
from gracie_blue.models import CellPlacement, Fabric, GridLayer, GridSpec, QuiltDocument
from gracie_blue.operations import (
    GridSashingTarget,
    RecolorScope,
    estimate_yardage,
    recolor,
)
from gracie_blue.storage import (
    LibraryRepository,
    build_quilt_svg,
    builtin_starter_blocks,
    load_project,
    save_project,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


@pytest.mark.parametrize("cornerstones", [False, True])
@pytest.mark.parametrize("outer_edges", [False, True])
def test_sashing_geometry_exact_area_and_hit_testing(
    cornerstones: bool,
    outer_edges: bool,
) -> None:
    spec = GridSpec(
        grid_type="square",
        cols=3,
        rows=2,
        cell_width_in=10.0,
        cell_height_in=10.0,
        sashing_width_in=2.0,
        sashing_fabric_id="sash",
        sashing_cornerstones=cornerstones,
        sashing_cornerstone_fabric_id="corner",
        sashing_outer_edges=outer_edges,
        fit_to_canvas=False,
    )
    grid = SquareGrid.from_spec(spec)
    bounds = grid.bounds_in()
    expected_w = 3 * 10.0 + (4 if outer_edges else 2) * 2.0
    expected_h = 2 * 10.0 + (3 if outer_edges else 1) * 2.0
    assert bounds.width == pytest.approx(expected_w)
    assert bounds.height == pytest.approx(expected_h)

    # Exact non-overlapping area check: sashing + cells == total bounds area
    pieces = build_sashing_pieces(spec)
    sash_area = sum(abs(polygon_signed_area(p.points)) for p in pieces)
    cells_area = 3 * 2 * 10.0 * 10.0
    assert sash_area + cells_area == pytest.approx(expected_w * expected_h)

    if cornerstones:
        cs_pieces = [p for p in pieces if p.part == "cornerstone"]
        expected_cs = (4 * 3) if outer_edges else (2 * 1)
        assert len(cs_pieces) == expected_cs
        assert all(p.fabric_id == "corner" for p in cs_pieces)
    else:
        assert all(p.part == "strip" for p in pieces)

    # Hit-test lands cleanly on cell (0,0) and returns None inside sashing gap
    c00 = grid.cell_polygon("0,0")
    cx0 = (c00[0][0] + c00[2][0]) / 2.0
    cy0 = (c00[0][1] + c00[2][1]) / 2.0
    assert grid.cell_at_point(cx0, cy0) == "0,0"
    # Gap immediately to the right of cell (0,0)
    gap_x = c00[1][0] + 1.0
    assert grid.cell_at_point(gap_x, cy0) is None
    # Next cell (1,0) starts after the 2" gap
    assert grid.cell_at_point(c00[1][0] + 3.0, cy0) == "1,0"


def test_constrained_sashing_layout_roundtrip_recolor_yardage_and_svg(tmp_path: Path) -> None:
    blocks = {b.name: b for b in builtin_starter_blocks()}
    hst = blocks["Half-Square Triangle"]
    hst.is_builtin = False

    doc = QuiltDocument(
        name="Sashed Quilt",
        width_in=48.0,
        height_in=48.0,
        fabrics={
            "navy": Fabric(name="Navy", color_hex="#1E3A8A"),
            "snow": Fabric(name="Snow", color_hex="#F7F7F4"),
            "gold": Fabric(name="Gold", color_hex="#C88A2B"),
            "sage": Fabric(name="Sage", color_hex="#5F8575"),
        },
        blocks={"hst": hst},
        layers=[
            GridLayer(
                id="grid_1",
                name="Main Grid",
                grid_spec=GridSpec(
                    cols=4,
                    rows=4,
                    cell_width_in=12.0,
                    cell_height_in=12.0,
                    fit_to_canvas=True,
                    sashing_width_in=2.0,
                    sashing_fabric_id="snow",
                    sashing_cornerstones=True,
                    sashing_cornerstone_fabric_id="gold",
                    sashing_outer_edges=False,
                ),
                cells={"0,0": CellPlacement(block_key="hst", slot_fabrics={1: "navy", 2: "snow"})},
            )
        ],
    )

    # sync_document_layout keeps 48x48 quilt exact: (48 - 3*2) / 4 = 10.5" cells
    sync_document_layout(doc)
    grid_layer = doc.get_layer("grid_1")
    assert isinstance(grid_layer, GridLayer)
    assert grid_layer.grid_spec.cell_width_in == pytest.approx(10.5)
    assert grid_layer.grid_spec.cell_height_in == pytest.approx(10.5)
    bounds = SquareGrid.from_spec(grid_layer.grid_spec).bounds_in()
    assert (bounds.width, bounds.height) == pytest.approx((48.0, 48.0))

    # .gracie save/load round-trip
    out_file = tmp_path / "sashed.gracie"
    save_project(doc, out_file)
    loaded = load_project(out_file)
    assert loaded == doc

    # Recolor sashing strips & cornerstones + layer swap
    res_cs = recolor(
        doc,
        GridSashingTarget(layer_id="grid_1", part="cornerstone"),
        "sage",
        RecolorScope.PATCH,
    )
    assert res_cs.changed_count == 1
    assert grid_layer.grid_spec.sashing_cornerstone_fabric_id == "sage"

    res_layer = recolor(
        doc,
        GridSashingTarget(layer_id="grid_1", part="strip"),
        "gold",
        RecolorScope.LAYER,
    )
    assert res_layer.changed_count >= 2  # swapped snow in both sashing AND grid cell
    assert grid_layer.grid_spec.sashing_fabric_id == "gold"

    # Yardage estimator includes Sashing pieces
    report = estimate_yardage(doc)
    sources = {
        src for entry in report.entries for grp in entry.cutting_groups for src in grp.sources
    }
    assert "Sashing" in sources
    assert report.entry_by_fabric_id("sage").piece_count == 9  # 3x3 interior cornerstones

    # SVG export contains sashing polygons
    svg = build_quilt_svg(doc)
    assert svg.count("<polygon") >= 2 + len(build_sashing_pieces(grid_layer.grid_spec))


def test_ui_square_grid_sashing_properties_recolor_and_eyedropper(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        # Enable 2" sashing with cornerstones via Properties panel
        win.properties_panel.grid_sashing_width_spin.setValue(2.0)
        win.properties_panel.grid_sashing_cornerstones_check.setChecked(True)

        grid = win.document.layers[0]
        assert isinstance(grid, GridLayer)
        assert grid.grid_spec.sashing_width_in == pytest.approx(2.0)
        assert grid.grid_spec.sashing_cornerstones is True
        assert grid.grid_spec.sashing_fabric_id is not None
        assert grid.grid_spec.sashing_cornerstone_fabric_id is not None
        # Constrained layout adjusted cells to 10.5" inside 48" canvas
        assert grid.grid_spec.cell_width_in == pytest.approx(10.5)
        assert len(win.canvas.sashing_items()) == len(build_sashing_pieces(grid.grid_spec))

        # Click a sashing strip with Recolor tool
        win.set_tool(CanvasTool.RECOLOR)
        win.set_recolor_scope(RecolorScope.PATCH)
        win.palette.select_fabric_by_name("Kona Terracotta")
        strip_item = next(it for it in win.canvas.sashing_items() if it.part == "strip")
        cx_in, cy_in = win.canvas.scene_to_inches(strip_item.boundingRect().center())
        win.canvas.click_inch_point(cx_in, cy_in)

        sash_fab = win.document.fabrics[grid.grid_spec.sashing_fabric_id]
        assert sash_fab.name == "Kona Terracotta"

        # Eyedropper samples sashing strip fabric cleanly
        win.palette.select_fabric_by_name("Kona Slate")
        win.set_tool(CanvasTool.EYEDROPPER)
        win.canvas.click_inch_point(cx_in, cy_in)
        assert win.palette.selected_fabric().name == "Kona Terracotta"

        # Switching grid type to Hex disables Square Grid sashing group
        hex_idx = win.properties_panel.grid_type_combo.findData("hex")
        win.properties_panel.grid_type_combo.setCurrentIndex(hex_idx)
        assert win.properties_panel.grid_sashing_group.isEnabled() is False
    finally:
        win._is_modified = False
        win.close()
        repo.close()
