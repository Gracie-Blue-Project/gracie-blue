from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    WeddingRingGrid,
    create_grid_geometry,
    map_patch_to_cell,
    polygon_interior_point,
    polygon_signed_area,
)
from gracie_blue.models import (
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
    block_boundary_polygon,
)
from gracie_blue.operations import estimate_yardage
from gracie_blue.storage import (
    LibraryRepository,
    build_quilt_svg,
    builtin_starter_blocks,
    load_project,
    save_project,
)
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_all_curated_starter_blocks_have_exact_unit_area() -> None:
    blocks = builtin_starter_blocks()
    assert len(blocks) == 52
    by_name = {b.name: b for b in blocks}

    expected_blocks = {
        "Solid Square",
        "Half-Square Triangle",
        "Quarter-Square Triangle",
        "Four-Patch",
        "Nine-Patch",
        "Rail Fence",
        "Flying Geese",
        "Pinwheel",
        "Sawtooth Star",
        "Ohio Star",
        "Churn Dash",
        "Shoo Fly",
        "Economy Block",
        "Snowball",
        "Log Cabin",
        "Drunkard's Path",
        "Flying Geese (2:1)",
        "Brick Tile (2:1)",
        "Tall House (3:4)",
        "Hexagon Star (Hex)",
        "Kaleidoscope Wedge (60° Tri)",
        "Tumbling Star (60° Dia)",
    }
    assert expected_blocks.issubset(set(by_name.keys()))

    for blk in blocks:
        assert len(blk.patches) >= 1
        total_area = 0.0
        for patch in blk.patches:
            for x, y in patch.points:
                assert -1e-6 <= x <= 1.0 + 1e-6, f"{blk.name} out of [0,1]: {(x, y)}"
                assert -1e-6 <= y <= 1.0 + 1e-6, f"{blk.name} out of [0,1]: {(x, y)}"
            area = abs(polygon_signed_area(patch.points))
            assert area > 1e-5, f"{blk.name} patch {patch.patch_index} has tiny area {area}"
            total_area += area
        expected_area = abs(polygon_signed_area(block_boundary_polygon(blk.geometry_family)))
        assert total_area == pytest.approx(expected_area, abs=1e-3), (
            f"{blk.name} total area was {total_area}, expected {expected_area}"
        )


def test_wedding_ring_grid_exact_canvas_partition_hit_test_and_concave_mapping(
    tmp_path: Path,
) -> None:
    canvas_bounds = RectBounds(x=0.0, y=0.0, width=36.0, height=24.0)
    spec = GridSpec(
        grid_type="wedding_ring",
        cols=3,
        rows=2,
        cell_width_in=12.0,
        cell_height_in=12.0,
    )
    geom = create_grid_geometry(spec, canvas_bounds=canvas_bounds)
    assert isinstance(geom, WeddingRingGrid)

    keys = geom.all_cell_keys()
    # Verify all 4 authentic Double Wedding Ring cell kinds exist
    assert any(k.startswith("c:") for k in keys)
    assert any(k.startswith("x:") for k in keys)
    assert any(k.startswith("mh:") or k.startswith("mv:") for k in keys)
    assert any(k.startswith(("aht:", "ahb:", "avl:", "avr:")) for k in keys)

    # Exact zero-gap, zero-overlap area sum == full quilt canvas (36 * 24 = 864 sq in)
    total_area = sum(abs(polygon_signed_area(geom.cell_polygon(k))) for k in keys)
    assert total_area == pytest.approx(36.0 * 24.0, rel=1e-3)

    # Hit-test interior point of each cell type returns the exact key
    sample_center = next(k for k in keys if k.startswith("c:"))
    sample_corner = next(k for k in keys if k.startswith("x:"))
    sample_melon = next(k for k in keys if k.startswith("mh:"))
    sample_arc = next(k for k in keys if k.startswith("aht:"))

    for target_key in (sample_center, sample_corner, sample_melon, sample_arc):
        pt = polygon_interior_point(geom.cell_polygon(target_key))
        assert geom.cell_at_point(*pt) == target_key

    # Solid Square preserves exact concave silhouette of a Wedding Ring Center
    unit_sq = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    center_poly = geom.unclipped_cell_polygon(sample_center)
    mapped_center = map_patch_to_cell(unit_sq, center_poly, clip_polygon=geom.clip_polygon())
    assert abs(polygon_signed_area(mapped_center)) == pytest.approx(
        abs(polygon_signed_area(geom.cell_polygon(sample_center))), rel=1e-4
    )

    # Full pipeline: .gracie save/load, yardage, and SVG export
    solid_blk = next(b for b in builtin_starter_blocks() if b.name == "Solid Square")
    solid_blk.is_builtin = False
    doc = QuiltDocument(
        name="Double Wedding Ring Quilt",
        width_in=36.0,
        height_in=24.0,
        fabrics={
            "snow": Fabric(name="Kona Snow", color_hex="#F7F7F4"),
            "navy": Fabric(name="Kona Indigo", color_hex="#2B4C7E"),
        },
        blocks={"solid": solid_blk},
        layers=[
            GridLayer(
                id="grid_wr",
                name="Wedding Ring",
                grid_spec=spec,
                cells={
                    k: CellPlacement(
                        block_key="solid",
                        slot_fabrics={1: "snow" if k.startswith(("c:", "mh:", "mv:")) else "navy"},
                    )
                    for k in keys
                },
            )
        ],
    )
    out = tmp_path / "wedding_ring.gracie"
    save_project(doc, out)
    assert load_project(out) == doc

    report = estimate_yardage(doc)
    assert report.total_piece_count == len(keys)
    svg = build_quilt_svg(doc)
    assert svg.count("<polygon") >= len(keys)


def test_ui_wedding_ring_grid_smart_fill_and_block_search(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        # Blocks search bar filters curated starter blocks cleanly
        assert win.palette.block_list.count() == 52
        win.palette.block_search_edit.setText("drunkard")
        assert win.palette.block_list.count() == 1
        assert win.palette.selected_block() is not None
        assert win.palette.selected_block().name == "Drunkard's Path"
        win.palette.block_search_edit.clear()
        assert win.palette.block_list.count() == 52

        # Switch grid to Double Wedding Ring in Properties & click Fill Empty Cells
        wr_idx = win.properties_panel.grid_type_combo.findData("wedding_ring")
        assert wr_idx >= 0
        win.properties_panel.grid_type_combo.setCurrentIndex(wr_idx)

        grid = win.document.layers[0]
        assert isinstance(grid, GridLayer)
        assert grid.grid_spec.grid_type == "wedding_ring"

        filled = win.fill_empty_cells_on_active_layer()
        assert filled > 20
        assert len(win.canvas.patch_items()) == filled
        # Smart fill assigns contrasting fabrics across centers vs arc wedges
        used_fabrics = {
            cell.slot_fabrics.get(1) for cell in grid.cells.values()
        }
        assert len(used_fabrics) >= 2
    finally:
        win._is_modified = False
        win.close()
        repo.close()
