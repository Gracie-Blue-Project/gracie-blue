"""FPP polygon splitting/merging, Y-seam validation, designer state, and templates."""

from __future__ import annotations

from gracie_blue.geometry.fpp.designer_state import FPPDesignerPiece as FPPDesignerPiece
from gracie_blue.geometry.fpp.designer_state import FPPDesignerState as FPPDesignerState
from gracie_blue.geometry.fpp.designer_state import next_section_label as next_section_label
from gracie_blue.geometry.fpp.designer_state import (
    section_index_to_label as section_index_to_label,
)
from gracie_blue.geometry.fpp.designer_state import (
    section_label_sort_key as section_label_sort_key,
)
from gracie_blue.geometry.fpp.polygon_ops import FPPSectionValidation as FPPSectionValidation
from gracie_blue.geometry.fpp.polygon_ops import FPPTemplateGeometry as FPPTemplateGeometry
from gracie_blue.geometry.fpp.polygon_ops import FPPTemplatePiece as FPPTemplatePiece
from gracie_blue.geometry.fpp.polygon_ops import _clean_polygon as _clean_polygon
from gracie_blue.geometry.fpp.polygon_ops import _clip_polygon_halfplane as _clip_polygon_halfplane
from gracie_blue.geometry.fpp.polygon_ops import _collinear_overlap as _collinear_overlap
from gracie_blue.geometry.fpp.polygon_ops import _point_on_segment as _point_on_segment
from gracie_blue.geometry.fpp.polygon_ops import _segments_are_collinear as _segments_are_collinear
from gracie_blue.geometry.fpp.polygon_ops import _shared_seam_segments as _shared_seam_segments
from gracie_blue.geometry.fpp.polygon_ops import auto_number_fpp_section as auto_number_fpp_section
from gracie_blue.geometry.fpp.polygon_ops import merge_adjacent_polygons as merge_adjacent_polygons
from gracie_blue.geometry.fpp.polygon_ops import split_polygon_by_line as split_polygon_by_line
from gracie_blue.geometry.fpp.polygon_ops import (
    validate_fpp_section_sewing_order as validate_fpp_section_sewing_order,
)
from gracie_blue.geometry.fpp.templates import block_from_fpp_pattern as block_from_fpp_pattern
from gracie_blue.geometry.fpp.templates import build_fpp_template as build_fpp_template
from gracie_blue.geometry.fpp.templates import convex_hull_polygon as convex_hull_polygon
from gracie_blue.geometry.fpp.templates import fpp_section_from_block as fpp_section_from_block
from gracie_blue.geometry.fpp.templates import offset_polygon_outward as offset_polygon_outward
from gracie_blue.geometry.fpp.templates import swap_fpp_piece_order as swap_fpp_piece_order
from gracie_blue.geometry.fpp.templates import world_fpp_piece_polygons as world_fpp_piece_polygons
