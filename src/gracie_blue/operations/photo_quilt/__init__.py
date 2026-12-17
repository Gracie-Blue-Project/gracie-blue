"""Photo-to-Quilt mosaic generation and zero-Y-seam BSP Photo-to-FPP vectorization."""

from __future__ import annotations

from gracie_blue.operations.photo_quilt.color_ops import (
    FocusRegion as FocusRegion,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    GenerationCancelledError as GenerationCancelledError,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    PhotoAdjustments as PhotoAdjustments,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    oklab_dist_sq as oklab_dist_sq,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    rgb_tuple_to_oklab as rgb_tuple_to_oklab,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    srgb_to_oklab as srgb_to_oklab,
)
from gracie_blue.operations.photo_quilt.common import FPPSectionLayout as FPPSectionLayout
from gracie_blue.operations.photo_quilt.common import FPPSectionMode as FPPSectionMode
from gracie_blue.operations.photo_quilt.common import MosaicCellStyle as MosaicCellStyle
from gracie_blue.operations.photo_quilt.common import PhotoFitMode as PhotoFitMode
from gracie_blue.operations.photo_quilt.common import PhotoFPPResult as PhotoFPPResult
from gracie_blue.operations.photo_quilt.common import PhotoMosaicResult as PhotoMosaicResult
from gracie_blue.operations.photo_quilt.common import _hex_to_rgb as _hex_to_rgb
from gracie_blue.operations.photo_quilt.common import (
    _load_and_prepare_image as _load_and_prepare_image,
)
from gracie_blue.operations.photo_quilt.common import _nearest_palette_idx as _nearest_palette_idx
from gracie_blue.operations.photo_quilt.common import _rgb_dist_sq as _rgb_dist_sq
from gracie_blue.operations.photo_quilt.common import _rgb_luma as _rgb_luma
from gracie_blue.operations.photo_quilt.common import (
    _select_best_fabric_subset as _select_best_fabric_subset,
)
from gracie_blue.operations.photo_quilt.fpp_bsp import _GRID_ANGLES as _GRID_ANGLES
from gracie_blue.operations.photo_quilt.fpp_bsp import _ORGANIC_ANGLES as _ORGANIC_ANGLES
from gracie_blue.operations.photo_quilt.fpp_bsp import (
    _best_bsp_split_for_leaf as _best_bsp_split_for_leaf,
)
from gracie_blue.operations.photo_quilt.fpp_bsp import _BSPLeaf as _BSPLeaf
from gracie_blue.operations.photo_quilt.fpp_bsp import (
    _build_organic_bsp_sections as _build_organic_bsp_sections,
)
from gracie_blue.operations.photo_quilt.fpp_bsp import _compute_leaf_stats as _compute_leaf_stats
from gracie_blue.operations.photo_quilt.fpp_bsp import _MacroBSPNode as _MacroBSPNode
from gracie_blue.operations.photo_quilt.fpp_bsp import _polygon_is_sewable as _polygon_is_sewable
from gracie_blue.operations.photo_quilt.fpp_bsp import (
    _resolve_section_grid as _resolve_section_grid,
)
from gracie_blue.operations.photo_quilt.fpp_bsp import (
    apply_fpp_piece_override as apply_fpp_piece_override,
)
from gracie_blue.operations.photo_quilt.fpp_bsp import (
    generate_photo_fpp_pattern as generate_photo_fpp_pattern,
)
from gracie_blue.operations.photo_quilt.fpp_bsp import (
    section_index_to_label as section_index_to_label,
)
from gracie_blue.operations.photo_quilt.mosaic import _hst_block as _hst_block
from gracie_blue.operations.photo_quilt.mosaic import _qst_block as _qst_block
from gracie_blue.operations.photo_quilt.mosaic import _solid_hex_block as _solid_hex_block
from gracie_blue.operations.photo_quilt.mosaic import (
    _solid_square_block as _solid_square_block,
)
from gracie_blue.operations.photo_quilt.mosaic import (
    apply_mosaic_region_override as apply_mosaic_region_override,
)
from gracie_blue.operations.photo_quilt.mosaic import (
    generate_photo_mosaic_quilt as generate_photo_mosaic_quilt,
)
