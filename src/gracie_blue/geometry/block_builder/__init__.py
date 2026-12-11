"""Block Designer geometric primitives, planar face extraction, and editor state."""

from __future__ import annotations

from gracie_blue.geometry.block_builder.primitives import EPS as EPS
from gracie_blue.geometry.block_builder.primitives import (
    UNIT_SQUARE_BOUNDARY as UNIT_SQUARE_BOUNDARY,
)
from gracie_blue.geometry.block_builder.primitives import Segment as Segment
from gracie_blue.geometry.block_builder.primitives import SubUnitKind as SubUnitKind
from gracie_blue.geometry.block_builder.primitives import SymmetryMode as SymmetryMode
from gracie_blue.geometry.block_builder.primitives import _boundary_segments as _boundary_segments
from gracie_blue.geometry.block_builder.primitives import _clamp01 as _clamp01
from gracie_blue.geometry.block_builder.primitives import (
    _clip_segment_to_boundary as _clip_segment_to_boundary,
)
from gracie_blue.geometry.block_builder.primitives import (
    _clip_segment_to_convex_polygon as _clip_segment_to_convex_polygon,
)
from gracie_blue.geometry.block_builder.primitives import (
    _clip_segment_to_unit_square as _clip_segment_to_unit_square,
)
from gracie_blue.geometry.block_builder.primitives import _dist as _dist
from gracie_blue.geometry.block_builder.primitives import (
    _is_boundary_segment as _is_boundary_segment,
)
from gracie_blue.geometry.block_builder.primitives import _point_key as _point_key
from gracie_blue.geometry.block_builder.primitives import (
    _point_to_segment_distance as _point_to_segment_distance,
)
from gracie_blue.geometry.block_builder.primitives import _rotate_norm_aspect as _rotate_norm_aspect
from gracie_blue.geometry.block_builder.primitives import (
    _segment_intersection_params as _segment_intersection_params,
)
from gracie_blue.geometry.block_builder.primitives import _simplify_collinear as _simplify_collinear
from gracie_blue.geometry.block_builder.primitives import (
    _transform_point_symmetry_list as _transform_point_symmetry_list,
)
from gracie_blue.geometry.block_builder.primitives import (
    apply_symmetry_to_curve as apply_symmetry_to_curve,
)
from gracie_blue.geometry.block_builder.primitives import (
    apply_symmetry_to_point as apply_symmetry_to_point,
)
from gracie_blue.geometry.block_builder.primitives import (
    apply_symmetry_to_segment as apply_symmetry_to_segment,
)
from gracie_blue.geometry.block_builder.primitives import (
    extract_planar_faces as extract_planar_faces,
)
from gracie_blue.geometry.block_builder.primitives import point_in_polygon as point_in_polygon
from gracie_blue.geometry.block_builder.primitives import polygon_grid_lines as polygon_grid_lines
from gracie_blue.geometry.block_builder.primitives import (
    polygon_interior_point as polygon_interior_point,
)
from gracie_blue.geometry.block_builder.primitives import polygon_signed_area as polygon_signed_area
from gracie_blue.geometry.block_builder.primitives import polygon_snap_points as polygon_snap_points
from gracie_blue.geometry.block_builder.primitives import (
    quadratic_bezier_segments as quadratic_bezier_segments,
)
from gracie_blue.geometry.block_builder.primitives import subunit_segments as subunit_segments
from gracie_blue.geometry.block_builder.state import BlockDesignerState as BlockDesignerState
from gracie_blue.geometry.block_builder.state import _DesignerSnapshot as _DesignerSnapshot
from gracie_blue.geometry.block_builder.state import _seg_key as _seg_key
