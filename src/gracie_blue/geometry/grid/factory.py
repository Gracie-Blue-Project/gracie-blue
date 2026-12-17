from __future__ import annotations

from gracie_blue.geometry.grid.base import GridGeometry, _bounds_from_polygons
from gracie_blue.geometry.grid.curved import AppleCoreGrid, ClamshellGrid, TumblerGrid
from gracie_blue.geometry.grid.hex_triangle import HexGrid, TriangleGrid
from gracie_blue.geometry.grid.modular import ModularGrid
from gracie_blue.geometry.grid.onpoint_diamond import DiamondGrid, OnPointGrid
from gracie_blue.geometry.grid.square import SquareGrid
from gracie_blue.geometry.grid.strip import StripGrid
from gracie_blue.geometry.grid.wedding_ring import WeddingRingGrid
from gracie_blue.models.layers import GridSpec, RectBounds


def create_grid_geometry(
    spec: GridSpec,
    *,
    canvas_bounds: RectBounds | None = None,
) -> GridGeometry:
    """Factory that constructs the appropriate GridGeometry for a GridSpec."""
    if spec.grid_type == "square":
        return SquareGrid.from_spec(spec)
    if spec.grid_type == "on_point":
        return OnPointGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "modular":
        return ModularGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "hex":
        return HexGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "diamond":
        return DiamondGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "triangle":
        return TriangleGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "wedding_ring":
        return WeddingRingGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "clamshell":
        return ClamshellGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "apple_core":
        return AppleCoreGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "tumbler":
        return TumblerGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "strip":
        return StripGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    raise ValueError(f"Unsupported grid_type: {spec.grid_type!r}.")


def grid_bounds_in(
    spec: GridSpec,
    *,
    canvas_bounds: RectBounds | None = None,
) -> RectBounds:
    """Compute the tight bounding rectangle in quilt inches for any GridSpec."""
    geom = create_grid_geometry(spec, canvas_bounds=canvas_bounds)
    if hasattr(geom, "bounds_in"):
        return geom.bounds_in()  # type: ignore[no-any-return]
    return _bounds_from_polygons(
        [geom.cell_polygon(k) for k in geom.all_cell_keys()],
        spec.origin_x_in,
        spec.origin_y_in,
    )
