from __future__ import annotations

import math
from pathlib import Path

import pytest

from gracie_blue.geometry import (
    DiamondGrid,
    GridGeometry,
    HexGrid,
    OnPointGrid,
    TriangleGrid,
    add_stacked_border_layer,
    build_border_pieces,
    create_grid_geometry,
    map_patch_to_cell,
    polygon_interior_point,
    polygon_signed_area,
)
from gracie_blue.models import (
    BORDER_CORNERS,
    BORDER_EDGES,
    BorderSpec,
    BorderWidths,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.storage import builtin_starter_blocks, load_project, save_project


def test_on_point_grid_geometry_hit_test_and_isometric_mapping() -> None:
    spec = GridSpec(grid_type="on_point", cols=3, rows=3, cell_width_in=10.0, cell_height_in=10.0)
    grid = create_grid_geometry(spec)
    assert isinstance(grid, GridGeometry)
    assert isinstance(grid, OnPointGrid)
    assert len(grid.all_cell_keys()) == 9

    poly_00 = grid.cell_polygon("0,0")
    assert len(poly_00) == 4
    # Rotated 10x10 square has exact area 100.0
    assert polygon_signed_area(poly_00) == pytest.approx(100.0, abs=1e-4)

    # Center of every cell resolves back to its own key via cell_at_point
    for key in grid.all_cell_keys():
        center = polygon_interior_point(grid.cell_polygon(key))
        assert grid.cell_at_point(*center) == key

    # Mapping HST onto on-point cell yields two equal triangles summing to 100.0 sq in
    hst_p0 = map_patch_to_cell([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], poly_00)
    hst_p1 = map_patch_to_cell([(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], poly_00)
    assert polygon_signed_area(hst_p0) == pytest.approx(50.0, abs=1e-4)
    assert polygon_signed_area(hst_p1) == pytest.approx(50.0, abs=1e-4)


def test_diamond_grid_geometry_and_hit_test() -> None:
    w = 6.0
    h = w * math.sqrt(3.0)
    spec = GridSpec(grid_type="diamond", cols=3, rows=3, cell_width_in=w, cell_height_in=h)
    grid = create_grid_geometry(spec)
    assert isinstance(grid, GridGeometry)
    assert isinstance(grid, DiamondGrid)

    poly_00 = grid.cell_polygon("0,0")
    assert polygon_signed_area(poly_00) == pytest.approx(0.5 * w * h, abs=1e-4)

    for key in grid.all_cell_keys():
        center = polygon_interior_point(grid.cell_polygon(key))
        assert grid.cell_at_point(*center) == key


def test_hex_grid_geometry_and_clipped_patch_mapping() -> None:
    spec = GridSpec(grid_type="hex", cols=3, rows=3, cell_width_in=6.0, cell_height_in=6.0)
    grid = create_grid_geometry(spec)
    assert isinstance(grid, GridGeometry)
    assert isinstance(grid, HexGrid)

    poly_00 = grid.cell_polygon("0,0")
    assert len(poly_00) == 6
    expected_area = 1.5 * math.sqrt(3.0) * (grid.radius_in**2)
    assert polygon_signed_area(poly_00) == pytest.approx(expected_area, abs=1e-4)

    for key in grid.all_cell_keys():
        center = polygon_interior_point(grid.cell_polygon(key))
        assert grid.cell_at_point(*center) == key

    # Solid Square maps and clips to exact hexagon area
    full = map_patch_to_cell([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], poly_00)
    assert len(full) == 6
    assert polygon_signed_area(full) == pytest.approx(expected_area, abs=1e-4)

    # HST splits hexagon into two halves summing to exact hexagon area
    p0 = map_patch_to_cell([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], poly_00)
    p1 = map_patch_to_cell([(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], poly_00)
    assert polygon_signed_area(p0) + polygon_signed_area(p1) == pytest.approx(
        expected_area, abs=1e-4
    )


def test_triangle_grid_geometry_and_clipped_patch_mapping() -> None:
    w = 6.0
    h = w * math.sqrt(3.0) / 2.0
    spec = GridSpec(grid_type="triangle", cols=4, rows=3, cell_width_in=w, cell_height_in=h)
    grid = create_grid_geometry(spec)
    assert isinstance(grid, GridGeometry)
    assert isinstance(grid, TriangleGrid)

    poly_up = grid.cell_polygon("0,0")
    poly_down = grid.cell_polygon("1,0")
    expected_area = 0.5 * w * h
    assert polygon_signed_area(poly_up) == pytest.approx(expected_area, abs=1e-4)
    assert polygon_signed_area(poly_down) == pytest.approx(expected_area, abs=1e-4)

    for key in grid.all_cell_keys():
        center = polygon_interior_point(grid.cell_polygon(key))
        assert grid.cell_at_point(*center) == key

    full = map_patch_to_cell([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], poly_up)
    assert len(full) == 3
    assert polygon_signed_area(full) == pytest.approx(expected_area, abs=1e-4)


@pytest.mark.parametrize(
    "corner_style,expected_count",
    [("butt", 4), ("mitered", 4), ("cornerstone", 8)],
)
def test_solid_border_corner_styles_exact_frame_area(
    corner_style: str,
    expected_count: int,
) -> None:
    spec = BorderSpec(
        inner_bounds_in=RectBounds(x=4.0, y=4.0, width=48.0, height=48.0),
        widths_in=BorderWidths(top=4.0, right=3.0, bottom=5.0, left=4.0),
        corner_style=corner_style,  # type: ignore[arg-type]
        fill_mode="solid",
        edge_fabrics={e: "fab_1" for e in BORDER_EDGES},
        cornerstone_fabrics={c: "fab_2" for c in BORDER_CORNERS},
    )
    pieces = build_border_pieces(spec)
    assert len(pieces) == expected_count

    outer = spec.outer_bounds_in()
    expected_frame_area = (outer.width * outer.height) - (48.0 * 48.0)
    total_area = sum(polygon_signed_area(p.points) for p in pieces)
    assert total_area == pytest.approx(expected_frame_area, abs=1e-4)


def test_pieced_borders_piano_keys_and_repeating_blocks() -> None:
    starters = {b.name: b for b in builtin_starter_blocks()}
    doc = QuiltDocument(
        name="Pieced Border Test",
        width_in=56.0,
        height_in=56.0,
        fabrics={
            "fab_1": Fabric(name="Indigo", color_hex="#2B4C7E"),
            "fab_2": Fabric(name="Snow", color_hex="#F7F7F4"),
            "fab_3": Fabric(name="Ochre", color_hex="#C88A2B"),
        },
        blocks={"blk_hst": starters["Half-Square Triangle"]},
    )

    # 1. Piano Keys border with cornerstones (48" / 4" = 12 keys per edge + 4 corners = 52)
    piano_spec = BorderSpec(
        inner_bounds_in=RectBounds(x=4.0, y=4.0, width=48.0, height=48.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="cornerstone",
        fill_mode="pieced",
        edge_fabrics={e: "fab_1" for e in BORDER_EDGES},
        cornerstone_fabrics={c: "fab_3" for c in BORDER_CORNERS},
        pieced_unit_length_in=4.0,
        pieced_slot_fabrics={1: "fab_1", 2: "fab_2"},
    )
    piano_pieces = build_border_pieces(piano_spec, doc)
    assert len(piano_pieces) == 52
    expected_area = (56.0 * 56.0) - (48.0 * 48.0)
    assert sum(polygon_signed_area(p.points) for p in piano_pieces) == pytest.approx(
        expected_area, abs=1e-4
    )

    # 2. Repeating HST block border with mitered corners (clipped cleanly to miter diagonals)
    hst_border_spec = BorderSpec(
        inner_bounds_in=RectBounds(x=4.0, y=4.0, width=48.0, height=48.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="mitered",
        fill_mode="pieced",
        pieced_block_key="blk_hst",
        pieced_unit_length_in=4.0,
        pieced_slot_fabrics={1: "fab_1", 2: "fab_2"},
    )
    hst_pieces = build_border_pieces(hst_border_spec, doc)
    assert len(hst_pieces) > 40
    assert sum(polygon_signed_area(p.points) for p in hst_pieces) == pytest.approx(
        expected_area, abs=1e-4
    )


def test_stackable_borders_and_gracie_roundtrip(tmp_path: Path) -> None:
    doc = QuiltDocument(
        name="Stacked Borders Quilt",
        width_in=48.0,
        height_in=48.0,
        fabrics={
            "fab_1": Fabric(name="Indigo", color_hex="#2B4C7E"),
            "fab_2": Fabric(name="Snow", color_hex="#F7F7F4"),
            "fab_3": Fabric(name="Ochre", color_hex="#C88A2B"),
        },
        layers=[
            GridLayer(
                id="layer_1",
                name="Main Grid",
                grid_spec=GridSpec(
                    grid_type="on_point", cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0
                ),
            )
        ],
    )
    # Use a 4x4 square grid for exact integer math verification
    doc.layers[0] = GridLayer(
        id="layer_1",
        name="Main Grid",
        grid_spec=GridSpec(
            grid_type="square", cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0
        ),
    )

    inner_b = add_stacked_border_layer(
        doc,
        layer_id="border_1",
        name="Inner Stop Border",
        widths_in=BorderWidths.uniform(2.0),
        corner_style="butt",
        fill_mode="solid",
        edge_fabrics={e: "fab_2" for e in BORDER_EDGES},
    )
    assert doc.width_in == pytest.approx(52.0)
    assert doc.height_in == pytest.approx(52.0)

    outer_b = add_stacked_border_layer(
        doc,
        layer_id="border_2",
        name="Piano Keys Outer Border",
        widths_in=BorderWidths.uniform(4.0),
        corner_style="cornerstone",
        fill_mode="pieced",
        edge_fabrics={e: "fab_1" for e in BORDER_EDGES},
        cornerstone_fabrics={c: "fab_3" for c in BORDER_CORNERS},
        pieced_unit_length_in=4.0,
        pieced_slot_fabrics={1: "fab_1", 2: "fab_2"},
    )
    assert doc.width_in == pytest.approx(60.0)
    assert doc.height_in == pytest.approx(60.0)
    grid = doc.get_layer("layer_1")
    assert isinstance(grid, GridLayer)
    assert grid.grid_spec.origin_x_in == pytest.approx(6.0)
    assert grid.grid_spec.origin_y_in == pytest.approx(6.0)
    assert inner_b.border_spec.inner_bounds_in == RectBounds(x=6.0, y=6.0, width=48.0, height=48.0)
    assert outer_b.border_spec.inner_bounds_in == RectBounds(x=4.0, y=4.0, width=52.0, height=52.0)

    # Save and reload .gracie preserving pieced border fields verbatim
    project_file = tmp_path / "stacked_borders.gracie"
    save_project(doc, project_file)
    reloaded = load_project(project_file)
    assert reloaded == doc


@pytest.mark.parametrize("grid_type", ["on_point", "hex", "diamond", "triangle"])
def test_non_square_grids_fill_and_crop_exactly_to_canvas(grid_type: str) -> None:
    clip = RectBounds(x=4.0, y=6.0, width=40.0, height=32.0)
    spec = GridSpec(
        grid_type=grid_type,
        cols=4,
        rows=4,
        cell_width_in=8.0,
        cell_height_in=8.0,
        origin_x_in=clip.x,
        origin_y_in=clip.y,
        clip_width_in=clip.width,
        clip_height_in=clip.height,
    )
    geom = create_grid_geometry(spec)
    keys = geom.all_cell_keys()
    assert len(keys) > 0

    total_area = 0.0
    for key in keys:
        poly = geom.cell_polygon(key)
        assert len(poly) >= 3
        for x, y in poly:
            assert clip.x - 1e-5 <= x <= clip.x + clip.width + 1e-5
            assert clip.y - 1e-5 <= y <= clip.y + clip.height + 1e-5
        area = polygon_signed_area(poly)
        assert area > 1e-6
        total_area += area

    # Exact gap-free, overlap-free fill of the entire cropped rectangle!
    assert total_area == pytest.approx(clip.width * clip.height, abs=1e-3)

    # All 4 interior corners and center hit valid cropped cells; outside returns None
    for test_pt in (
        (clip.x + 0.25, clip.y + 0.25),
        (clip.x + clip.width - 0.25, clip.y + 0.25),
        (clip.x + clip.width - 0.25, clip.y + clip.height - 0.25),
        (clip.x + 0.25, clip.y + clip.height - 0.25),
        (clip.x + clip.width / 2.0, clip.y + clip.height / 2.0),
    ):
        assert geom.cell_at_point(*test_pt) is not None

    assert geom.cell_at_point(clip.x - 0.5, clip.y + 5.0) is None
    assert geom.cell_at_point(clip.x + clip.width + 0.5, clip.y + 5.0) is None
    assert geom.cell_at_point(clip.x + 5.0, clip.y - 0.5) is None
    assert geom.cell_at_point(clip.x + 5.0, clip.y + clip.height + 0.5) is None
