"""Grid geometries (square, on-point, hex, triangle, curved, modular) and cell mapping."""

from __future__ import annotations

from gracie_blue.geometry.grid.base import BLOCK_GRID_TYPES as BLOCK_GRID_TYPES
from gracie_blue.geometry.grid.base import FABRIC_ONLY_GRID_TYPES as FABRIC_ONLY_GRID_TYPES
from gracie_blue.geometry.grid.base import GRID_TYPES as GRID_TYPES
from gracie_blue.geometry.grid.base import TEMPLATE_GRID_TYPES as TEMPLATE_GRID_TYPES
from gracie_blue.geometry.grid.base import GridGeometry as GridGeometry
from gracie_blue.geometry.grid.base import _bounds_from_polygons as _bounds_from_polygons
from gracie_blue.geometry.grid.base import _parse_col_row_key as _parse_col_row_key
from gracie_blue.geometry.grid.base import _parse_int_pair as _parse_int_pair
from gracie_blue.geometry.grid.base import _point_in_bounds as _point_in_bounds
from gracie_blue.geometry.grid.base import _rect_to_polygon as _rect_to_polygon
from gracie_blue.geometry.grid.base import _resolve_clip_bounds as _resolve_clip_bounds
from gracie_blue.geometry.grid.base import (
    cell_placement_polygon as cell_placement_polygon,
)
from gracie_blue.geometry.grid.base import clip_polygon_to_convex as clip_polygon_to_convex
from gracie_blue.geometry.grid.base import is_fabric_only_grid as is_fabric_only_grid
from gracie_blue.geometry.grid.base import is_modular_grid as is_modular_grid
from gracie_blue.geometry.grid.base import transform_normalized_point as transform_normalized_point
from gracie_blue.geometry.grid.base import (
    transform_normalized_polygon as transform_normalized_polygon,
)
from gracie_blue.geometry.grid.base import wedding_ring_region_kind as wedding_ring_region_kind
from gracie_blue.geometry.grid.curved import AppleCoreGrid as AppleCoreGrid
from gracie_blue.geometry.grid.curved import ClamshellGrid as ClamshellGrid
from gracie_blue.geometry.grid.curved import TumblerGrid as TumblerGrid
from gracie_blue.geometry.grid.curved import _arc_points as _arc_points
from gracie_blue.geometry.grid.factory import create_grid_geometry as create_grid_geometry
from gracie_blue.geometry.grid.factory import grid_bounds_in as grid_bounds_in
from gracie_blue.geometry.grid.hex_triangle import HexGrid as HexGrid
from gracie_blue.geometry.grid.hex_triangle import TriangleGrid as TriangleGrid
from gracie_blue.geometry.grid.mapping import _is_convex_polygon as _is_convex_polygon
from gracie_blue.geometry.grid.mapping import _is_full_unit_square as _is_full_unit_square
from gracie_blue.geometry.grid.mapping import _is_vertical_diamond_quad as _is_vertical_diamond_quad
from gracie_blue.geometry.grid.mapping import _rotate_point_in_aspect as _rotate_point_in_aspect
from gracie_blue.geometry.grid.mapping import (
    _transform_polygon_block_points as _transform_polygon_block_points,
)
from gracie_blue.geometry.grid.mapping import map_patch_to_cell as map_patch_to_cell
from gracie_blue.geometry.grid.modular import ModularGrid as ModularGrid
from gracie_blue.geometry.grid.modular import ModularSnapGuide as ModularSnapGuide
from gracie_blue.geometry.grid.modular import (
    snap_modular_block_position as snap_modular_block_position,
)
from gracie_blue.geometry.grid.modular import snap_modular_block_size as snap_modular_block_size
from gracie_blue.geometry.grid.onpoint_diamond import DiamondGrid as DiamondGrid
from gracie_blue.geometry.grid.onpoint_diamond import OnPointGrid as OnPointGrid
from gracie_blue.geometry.grid.square import SashingPiece as SashingPiece
from gracie_blue.geometry.grid.square import SquareGrid as SquareGrid
from gracie_blue.geometry.grid.square import build_sashing_pieces as build_sashing_pieces
from gracie_blue.geometry.grid.strip import StripGrid as StripGrid
from gracie_blue.geometry.grid.templates import SpecialtyGridTemplate as SpecialtyGridTemplate
from gracie_blue.geometry.grid.templates import _make_template_record as _make_template_record
from gracie_blue.geometry.grid.templates import _offset_simple_polygon as _offset_simple_polygon
from gracie_blue.geometry.grid.templates import (
    build_specialty_grid_templates as build_specialty_grid_templates,
)
from gracie_blue.geometry.grid.wedding_ring import WeddingRingGrid as WeddingRingGrid
from gracie_blue.geometry.grid.wedding_ring import _quad_bezier_pts as _quad_bezier_pts
from gracie_blue.models.layers import RectBounds as RectBounds
