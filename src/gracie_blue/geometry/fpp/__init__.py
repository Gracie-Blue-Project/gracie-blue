"""FPP polygon splitting/merging, Y-seam validation, designer state, and templates."""

from __future__ import annotations

from gracie_blue.geometry.fpp.assembly import FPPAssemblyConflict as FPPAssemblyConflict
from gracie_blue.geometry.fpp.assembly import FPPAssemblyStep as FPPAssemblyStep
from gracie_blue.geometry.fpp.assembly import FPPAssemblyValidation as FPPAssemblyValidation
from gracie_blue.geometry.fpp.assembly import (
    inter_section_seam_segments as inter_section_seam_segments,
)
from gracie_blue.geometry.fpp.assembly import (
    validate_fpp_section_assembly as validate_fpp_section_assembly,
)
from gracie_blue.geometry.fpp.designer_state import FPPDesignerPiece as FPPDesignerPiece
from gracie_blue.geometry.fpp.designer_state import FPPDesignerState as FPPDesignerState
from gracie_blue.geometry.fpp.designer_state import next_section_label as next_section_label
from gracie_blue.geometry.fpp.designer_state import (
    section_index_to_label as section_index_to_label,
)
from gracie_blue.geometry.fpp.designer_state import (
    section_label_sort_key as section_label_sort_key,
)
from gracie_blue.geometry.fpp.drafting import FPPEditableVertex as FPPEditableVertex
from gracie_blue.geometry.fpp.drafting import FPPPieceWarning as FPPPieceWarning
from gracie_blue.geometry.fpp.drafting import FPPSnapResult as FPPSnapResult
from gracie_blue.geometry.fpp.drafting import (
    analyze_fpp_sewability as analyze_fpp_sewability,
)
from gracie_blue.geometry.fpp.drafting import (
    expand_symmetric_segments as expand_symmetric_segments,
)
from gracie_blue.geometry.fpp.drafting import (
    extend_split_segment_to_bounds as extend_split_segment_to_bounds,
)
from gracie_blue.geometry.fpp.drafting import (
    find_editable_vertices as find_editable_vertices,
)
from gracie_blue.geometry.fpp.drafting import (
    find_shared_seam_at_point as find_shared_seam_at_point,
)
from gracie_blue.geometry.fpp.drafting import line_metrics_in as line_metrics_in
from gracie_blue.geometry.fpp.drafting import snap_fpp_point as snap_fpp_point
from gracie_blue.geometry.fpp.drafting import snap_line_angle as snap_line_angle
from gracie_blue.geometry.fpp.drafting import (
    validate_moved_vertex_pieces as validate_moved_vertex_pieces,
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
