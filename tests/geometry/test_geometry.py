from __future__ import annotations

import pytest

from gracie_blue.geometry import (
    GridGeometry,
    SquareGrid,
    create_grid_geometry,
    map_patch_to_cell,
    transform_normalized_point,
    transform_normalized_polygon,
)
from gracie_blue.models import GridSpec, RectBounds


def test_square_grid_implements_protocol_and_keys() -> None:
    spec = GridSpec(
        grid_type="square",
        cols=3,
        rows=2,
        cell_width_in=10.0,
        cell_height_in=8.0,
        origin_x_in=4.0,
        origin_y_in=2.0,
    )
    grid = create_grid_geometry(spec)
    assert isinstance(grid, GridGeometry)
    assert isinstance(grid, SquareGrid)

    assert grid.all_cell_keys() == ["0,0", "1,0", "2,0", "0,1", "1,1", "2,1"]
    assert grid.bounds_in() == RectBounds(x=4.0, y=2.0, width=30.0, height=16.0)


def test_square_grid_cell_polygon_and_errors() -> None:
    grid = SquareGrid(
        cols=4,
        rows=4,
        cell_width_in=12.0,
        cell_height_in=12.0,
        origin_x_in=4.0,
        origin_y_in=4.0,
    )
    assert grid.cell_polygon("0,0") == [(4.0, 4.0), (16.0, 4.0), (16.0, 16.0), (4.0, 16.0)]
    assert grid.cell_polygon("2,1") == [(28.0, 16.0), (40.0, 16.0), (40.0, 28.0), (28.0, 28.0)]

    with pytest.raises(KeyError):
        grid.cell_polygon("4,0")
    with pytest.raises(KeyError):
        grid.cell_polygon("-1,0")
    with pytest.raises(KeyError):
        grid.cell_polygon("not_a_key")


def test_square_grid_cell_at_point() -> None:
    grid = SquareGrid(
        cols=4,
        rows=4,
        cell_width_in=12.0,
        cell_height_in=12.0,
        origin_x_in=4.0,
        origin_y_in=4.0,
    )
    # Inside cells and on top-left boundaries
    assert grid.cell_at_point(4.0, 4.0) == "0,0"
    assert grid.cell_at_point(15.99, 15.99) == "0,0"
    assert grid.cell_at_point(16.0, 4.0) == "1,0"
    assert grid.cell_at_point(40.0, 40.0) == "3,3"
    assert grid.cell_at_point(51.999, 51.999) == "3,3"

    # Outside grid (left/above origin and on/beyond outer right/bottom edges)
    assert grid.cell_at_point(3.99, 4.0) is None
    assert grid.cell_at_point(4.0, 3.99) is None
    assert grid.cell_at_point(52.0, 20.0) is None
    assert grid.cell_at_point(20.0, 52.0) is None


def test_create_grid_geometry_rejects_unimplemented_type() -> None:
    with pytest.raises(ValueError, match="Unsupported grid_type"):
        create_grid_geometry(GridSpec(grid_type="pentagon"))


def test_normalized_patch_transforms_and_cell_mapping() -> None:
    # Top-left corner (0, 0) rotated CW in Y-down coordinates
    assert transform_normalized_point((0.0, 0.0), rotation_deg=0) == (0.0, 0.0)
    assert transform_normalized_point((0.0, 0.0), rotation_deg=90) == (1.0, 0.0)
    assert transform_normalized_point((0.0, 0.0), rotation_deg=180) == (1.0, 1.0)
    assert transform_normalized_point((0.0, 0.0), rotation_deg=270) == (0.0, 1.0)

    # Flips
    assert transform_normalized_point((0.2, 0.3), flip_h=True) == pytest.approx((0.8, 0.3))
    assert transform_normalized_point((0.2, 0.3), flip_v=True) == pytest.approx((0.2, 0.7))

    # Map HST top-left triangle rotated 90 deg CW onto cell (0,0) at origin (4,4) size 12x12
    hst_patch = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)]
    rotated = transform_normalized_polygon(hst_patch, rotation_deg=90)
    assert rotated == [(1.0, 0.0), (1.0, 1.0), (0.0, 0.0)]

    grid = SquareGrid(
        cols=2,
        rows=2,
        cell_width_in=12.0,
        cell_height_in=12.0,
        origin_x_in=4.0,
        origin_y_in=4.0,
    )
    mapped = map_patch_to_cell(hst_patch, grid.cell_polygon("0,0"), rotation_deg=90)
    assert mapped == [(16.0, 4.0), (16.0, 16.0), (4.0, 4.0)]
