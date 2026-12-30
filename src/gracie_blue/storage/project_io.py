from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from gracie_blue.models.assets import (
    Block,
    Fabric,
    Patch,
    deserialize_slot_specs,
    serialize_slot_specs,
)
from gracie_blue.models.document import (
    CURRENT_SCHEMA_VERSION,
    CanvasBackgroundSpec,
    ColorwayVariation,
    ProjectSpecCard,
    QuiltDocument,
    QuiltingOverlaySpec,
)
from gracie_blue.models.layers import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    FloatingBlock,
    FPPLayer,
    FPPPiece,
    FPPSection,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    Layer,
    LayerGroup,
    RectBounds,
    ReferenceLayer,
)
from gracie_blue.storage.fpp_io import (
    _deserialize_fpp_pattern,
    _deserialize_fussy_cut,
    _serialize_fpp_pattern,
    _serialize_fussy_cut,
)

_MAX_ZIP_MEMBER_BYTES = 50 * 1024 * 1024


def _safe_arc_component(raw: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", str(raw).strip()).strip("._")
    return cleaned or "asset"


def _serialize_fabric(fabric: Fabric) -> dict[str, Any]:
    data: dict[str, Any] = {
        "source_library_id": fabric.source_library_id,
        "name": fabric.name,
        "color_hex": fabric.color_hex,
        "image_path": fabric.image_path,
        "swatch_scale_in": fabric.swatch_scale_in,
        "width_in": fabric.width_in,
        "fabric_type": fabric.fabric_type,
    }
    if fabric.manufacturer is not None:
        data["manufacturer"] = fabric.manufacturer
    if fabric.notes is not None:
        data["notes"] = fabric.notes
    if fabric.collection is not None:
        data["collection"] = fabric.collection
    if fabric.swatch_hash is not None:
        data["swatch_hash"] = fabric.swatch_hash
    if fabric.thumb_path is not None:
        data["thumb_path"] = fabric.thumb_path
    if fabric.color_hue is not None:
        data["color_hue"] = fabric.color_hue
    if fabric.color_value is not None:
        data["color_value"] = fabric.color_value
    if fabric.is_favorite:
        data["is_favorite"] = True
    if fabric.tags:
        data["tags"] = list(fabric.tags)
    return data


def _deserialize_fabric(data: dict[str, Any]) -> Fabric:
    if not isinstance(data, dict):
        raise ValueError("Invalid fabric entry: expected JSON object.")
    raw_hue = data.get("color_hue")
    raw_val = data.get("color_value")
    raw_tags = data.get("tags", [])
    if not isinstance(raw_tags, list):
        raise ValueError("Invalid fabric 'tags': expected list.")
    raw_type = data.get("fabric_type")
    return Fabric(
        source_library_id=data.get("source_library_id"),
        name=str(data["name"]),
        color_hex=str(data.get("color_hex", "#CCCCCC")),
        manufacturer=data.get("manufacturer"),
        image_path=data.get("image_path"),
        swatch_scale_in=float(data.get("swatch_scale_in", 4.0)),
        width_in=float(data.get("width_in", 42.0)),
        notes=data.get("notes"),
        collection=data.get("collection"),
        fabric_type=str(raw_type) if raw_type is not None else "solid",
        swatch_hash=data.get("swatch_hash"),
        thumb_path=data.get("thumb_path"),
        color_hue=float(raw_hue) if raw_hue is not None else None,
        color_value=float(raw_val) if raw_val is not None else None,
        is_favorite=bool(data.get("is_favorite", False)),
        tags=[str(t) for t in raw_tags],
    )


def _serialize_patch(patch: Patch) -> dict[str, Any]:
    out: dict[str, Any] = {
        "patch_index": patch.patch_index,
        "shape_type": patch.shape_type,
        "points": [[pt[0], pt[1]] for pt in patch.points],
        "color_slot": patch.color_slot,
    }
    if patch.fpp_section_label:
        out["fpp_section_label"] = patch.fpp_section_label
    if patch.fpp_piece_number is not None:
        out["fpp_piece_number"] = patch.fpp_piece_number
    if patch.fpp_label:
        out["fpp_label"] = patch.fpp_label
    return out


def _deserialize_patch(data: dict[str, Any]) -> Patch:
    raw_num = data.get("fpp_piece_number")
    return Patch(
        patch_index=int(data["patch_index"]),
        shape_type=str(data.get("shape_type", "polygon")),
        points=[(float(pt[0]), float(pt[1])) for pt in data["points"]],
        color_slot=int(data.get("color_slot", 1)),
        fpp_section_label=str(data.get("fpp_section_label", "")),
        fpp_piece_number=int(raw_num) if raw_num is not None else None,
        fpp_label=str(data.get("fpp_label", "")),
    )


def _serialize_block(block: Block) -> dict[str, Any]:
    out: dict[str, Any] = {
        "source_library_id": block.source_library_id,
        "name": block.name,
        "geometry_family": block.geometry_family,
        "grid_cols": block.grid_cols,
        "grid_rows": block.grid_rows,
        "patches": [_serialize_patch(patch) for patch in block.patches],
    }
    if block.is_builtin:
        out["is_builtin"] = True
    if block.suggested_size_in is not None:
        out["suggested_size_in"] = block.suggested_size_in
    if block.min_size_in is not None:
        out["min_size_in"] = block.min_size_in
    if block.suggested_height_in is not None:
        out["suggested_height_in"] = block.suggested_height_in
    if block.min_height_in is not None:
        out["min_height_in"] = block.min_height_in
    if block.fpp_pattern is not None:
        pat_dict = _serialize_fpp_pattern(block.fpp_pattern)
        pat_dict["is_builtin"] = block.fpp_pattern.is_builtin
        pat_dict["source_library_id"] = block.fpp_pattern.source_library_id
        out["fpp_pattern"] = pat_dict
    if block.slot_specs:
        serialized_specs = serialize_slot_specs(block.slot_specs)
        if serialized_specs:
            out["slot_specs"] = serialized_specs
    return out


def _deserialize_block(data: dict[str, Any]) -> Block:
    if not isinstance(data, dict):
        raise ValueError("Invalid block entry: expected JSON object.")
    raw_sugg = data.get("suggested_size_in")
    raw_min = data.get("min_size_in")
    raw_sugg_h = data.get("suggested_height_in")
    raw_min_h = data.get("min_height_in")
    raw_fpp = data.get("fpp_pattern")
    fpp_pat = None
    if raw_fpp is not None:
        if not isinstance(raw_fpp, dict):
            raise ValueError("Invalid block 'fpp_pattern': expected JSON object.")
        fpp_pat = _deserialize_fpp_pattern(raw_fpp)
        fpp_pat.is_builtin = bool(raw_fpp.get("is_builtin", False))
        fpp_pat.source_library_id = raw_fpp.get("source_library_id")
    raw_patches = data.get("patches", [])
    if not isinstance(raw_patches, list):
        raise ValueError("Invalid block 'patches': expected list.")
    return Block(
        source_library_id=data.get("source_library_id"),
        name=str(data["name"]),
        geometry_family=str(data.get("geometry_family", "square")),
        grid_cols=int(data.get("grid_cols", 3)),
        grid_rows=int(data.get("grid_rows", 3)),
        is_builtin=bool(data.get("is_builtin", False)),
        suggested_size_in=float(raw_sugg) if raw_sugg is not None else None,
        min_size_in=float(raw_min) if raw_min is not None else None,
        suggested_height_in=float(raw_sugg_h) if raw_sugg_h is not None else None,
        min_height_in=float(raw_min_h) if raw_min_h is not None else None,
        patches=[_deserialize_patch(patch) for patch in raw_patches],
        fpp_pattern=fpp_pat,
        slot_specs=deserialize_slot_specs(data.get("slot_specs")),
    )


def _serialize_floating_block(fb: FloatingBlock) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": fb.id,
        "name": fb.name,
        "block_key": fb.block_key,
        "x_in": fb.x_in,
        "y_in": fb.y_in,
        "width_in": fb.width_in,
        "height_in": fb.height_in,
        "scale": fb.scale,
        "rotation_deg": fb.rotation_deg,
        "flip_h": fb.flip_h,
        "flip_v": fb.flip_v,
        "slot_fabrics": {str(k): v for k, v in fb.slot_fabrics.items()},
        "patch_overrides": {str(k): v for k, v in fb.patch_overrides.items()},
    }
    if fb.fussy_cuts:
        out["fussy_cuts"] = {
            str(k): _serialize_fussy_cut(fc) for k, fc in fb.fussy_cuts.items()
        }
    return out


def _deserialize_floating_block(raw: dict[str, Any]) -> FloatingBlock:
    if not isinstance(raw, dict):
        raise ValueError("Invalid floating block entry: expected JSON object.")
    raw_slots = raw.get("slot_fabrics", {})
    raw_overrides = raw.get("patch_overrides", {})
    raw_fc = raw.get("fussy_cuts", {})
    if not isinstance(raw_slots, dict) or not isinstance(raw_overrides, dict):
        raise ValueError("Invalid floating block fabric maps: expected JSON objects.")
    if not isinstance(raw_fc, dict):
        raise ValueError("Invalid floating block 'fussy_cuts': expected JSON object.")
    return FloatingBlock(
        id=str(raw["id"]),
        name=str(raw.get("name", "")),
        block_key=str(raw["block_key"]),
        x_in=float(raw.get("x_in", 0.0)),
        y_in=float(raw.get("y_in", 0.0)),
        width_in=float(raw.get("width_in", 12.0)),
        height_in=float(raw.get("height_in", 12.0)),
        scale=float(raw.get("scale", 1.0)),
        rotation_deg=float(raw.get("rotation_deg", 0.0)),
        flip_h=bool(raw.get("flip_h", False)),
        flip_v=bool(raw.get("flip_v", False)),
        slot_fabrics={int(k): str(v) for k, v in raw_slots.items()},
        patch_overrides={int(k): str(v) for k, v in raw_overrides.items()},
        fussy_cuts={
            int(k): fc
            for k, v in raw_fc.items()
            if (fc := _deserialize_fussy_cut(v)) is not None
        },
    )


def _serialize_cell(cell: CellPlacement) -> dict[str, Any]:
    data: dict[str, Any] = {
        "block_key": cell.block_key,
        "rotation_deg": cell.rotation_deg,
        "flip_h": cell.flip_h,
        "flip_v": cell.flip_v,
        "slot_fabrics": {str(k): v for k, v in cell.slot_fabrics.items()},
        "patch_overrides": {str(k): v for k, v in cell.patch_overrides.items()},
    }
    if cell.fussy_cuts:
        data["fussy_cuts"] = {
            str(k): _serialize_fussy_cut(fc) for k, fc in cell.fussy_cuts.items()
        }
    if cell.custom_width_in is not None:
        data["custom_width_in"] = cell.custom_width_in
    if cell.custom_height_in is not None:
        data["custom_height_in"] = cell.custom_height_in
    if abs(cell.offset_x_in) > 1e-6:
        data["offset_x_in"] = cell.offset_x_in
    if abs(cell.offset_y_in) > 1e-6:
        data["offset_y_in"] = cell.offset_y_in
    if cell.free_rotation_deg is not None:
        data["free_rotation_deg"] = cell.free_rotation_deg
    return data


def _deserialize_cell(data: dict[str, Any]) -> CellPlacement:
    raw_fc = data.get("fussy_cuts", {})
    fussy_cuts = {
        int(k): fc
        for k, v in raw_fc.items()
        if (fc := _deserialize_fussy_cut(v)) is not None
    }
    raw_cw = data.get("custom_width_in")
    raw_ch = data.get("custom_height_in")
    raw_free_rot = data.get("free_rotation_deg")
    return CellPlacement(
        block_key=str(data["block_key"]),
        rotation_deg=int(data.get("rotation_deg", 0)),
        flip_h=bool(data.get("flip_h", False)),
        flip_v=bool(data.get("flip_v", False)),
        slot_fabrics={int(k): str(v) for k, v in data.get("slot_fabrics", {}).items()},
        patch_overrides={int(k): str(v) for k, v in data.get("patch_overrides", {}).items()},
        fussy_cuts=fussy_cuts,
        custom_width_in=float(raw_cw) if raw_cw is not None else None,
        custom_height_in=float(raw_ch) if raw_ch is not None else None,
        offset_x_in=float(data.get("offset_x_in", 0.0)),
        offset_y_in=float(data.get("offset_y_in", 0.0)),
        free_rotation_deg=float(raw_free_rot) if raw_free_rot is not None else None,
    )


def _serialize_layer(layer: Layer) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": layer.id,
        "name": layer.name,
        "type": layer.type,
        "visible": layer.visible,
        "locked": layer.locked,
        "opacity": layer.opacity,
    }
    if layer.group_id is not None:
        base["group_id"] = layer.group_id
    if isinstance(layer, GridLayer):
        spec = layer.grid_spec
        grid_dict: dict[str, Any] = {
            "grid_type": spec.grid_type,
            "cols": spec.cols,
            "rows": spec.rows,
            "cell_width_in": spec.cell_width_in,
            "cell_height_in": spec.cell_height_in,
            "origin_x_in": spec.origin_x_in,
            "origin_y_in": spec.origin_y_in,
        }
        if spec.clip_width_in is not None:
            grid_dict["clip_width_in"] = spec.clip_width_in
        if spec.clip_height_in is not None:
            grid_dict["clip_height_in"] = spec.clip_height_in
        if not spec.fit_to_canvas:
            grid_dict["fit_to_canvas"] = False
        if spec.sashing_width_in > 0.0:
            grid_dict["sashing_width_in"] = spec.sashing_width_in
        if spec.sashing_fabric_id is not None:
            grid_dict["sashing_fabric_id"] = spec.sashing_fabric_id
        if spec.sashing_cornerstones:
            grid_dict["sashing_cornerstones"] = True
        if spec.sashing_cornerstone_fabric_id is not None:
            grid_dict["sashing_cornerstone_fabric_id"] = spec.sashing_cornerstone_fabric_id
        if spec.sashing_outer_edges:
            grid_dict["sashing_outer_edges"] = True
        if not spec.snap_blocks_together:
            grid_dict["snap_blocks_together"] = False
        if abs(spec.snap_increment_in - 1.0) > 1e-6:
            grid_dict["snap_increment_in"] = spec.snap_increment_in
        if spec.grid_line_color is not None:
            grid_dict["grid_line_color"] = spec.grid_line_color
        if spec.orientation != "default":
            grid_dict["orientation"] = spec.orientation
        if (
            spec.grid_type == "strip"
            or spec.strip_style != "jelly_roll"
            or abs(spec.strip_width_in - 2.0) > 1e-9
            or abs(spec.strip_segment_length_in - 10.0) > 1e-9
            or spec.strip_variable_widths_in
            or spec.strip_variable_lengths_in
            or abs(spec.strip_stagger_ratio - 0.5) > 1e-6
            or spec.strip_bargello_amplitude != 3
            or spec.strip_rail_count != 3
            or spec.strip_symmetry_mode != "none"
            or spec.strip_cut_mode != "pieced_wof"
        ):
            grid_dict["strip_style"] = spec.strip_style
            grid_dict["strip_width_in"] = spec.strip_width_in
            grid_dict["strip_segment_length_in"] = spec.strip_segment_length_in
            if spec.strip_variable_widths_in:
                grid_dict["strip_variable_widths_in"] = list(spec.strip_variable_widths_in)
            if spec.strip_variable_lengths_in:
                grid_dict["strip_variable_lengths_in"] = list(spec.strip_variable_lengths_in)
            if abs(spec.strip_stagger_ratio - 0.5) > 1e-6:
                grid_dict["strip_stagger_ratio"] = spec.strip_stagger_ratio
            if spec.strip_bargello_amplitude != 3:
                grid_dict["strip_bargello_amplitude"] = spec.strip_bargello_amplitude
            if spec.strip_rail_count != 3:
                grid_dict["strip_rail_count"] = spec.strip_rail_count
            if spec.strip_symmetry_mode != "none":
                grid_dict["strip_symmetry_mode"] = spec.strip_symmetry_mode
            if spec.strip_cut_mode != "pieced_wof":
                grid_dict["strip_cut_mode"] = spec.strip_cut_mode
        base["grid_spec"] = grid_dict
        base["cells"] = {
            cell_key: _serialize_cell(cell) for cell_key, cell in layer.cells.items()
        }
        if layer.modular_blocks:
            base["modular_blocks"] = [
                _serialize_floating_block(fb) for fb in layer.modular_blocks
            ]
        return base

    if isinstance(layer, BorderLayer):
        bspec = layer.border_spec
        border_dict: dict[str, Any] = {
            "inner_bounds_in": {
                "x": bspec.inner_bounds_in.x,
                "y": bspec.inner_bounds_in.y,
                "width": bspec.inner_bounds_in.width,
                "height": bspec.inner_bounds_in.height,
            },
            "widths_in": {
                "top": bspec.widths_in.top,
                "right": bspec.widths_in.right,
                "bottom": bspec.widths_in.bottom,
                "left": bspec.widths_in.left,
            },
            "corner_style": bspec.corner_style,
            "fill_mode": bspec.fill_mode,
            "edge_fabrics": dict(bspec.edge_fabrics),
            "cornerstone_fabrics": dict(bspec.cornerstone_fabrics),
        }
        if bspec.pieced_block_key is not None:
            border_dict["pieced_block_key"] = bspec.pieced_block_key
        if bspec.fill_mode == "pieced" or bspec.pieced_unit_length_in != 4.0:
            border_dict["pieced_unit_length_in"] = bspec.pieced_unit_length_in
        if bspec.pieced_slot_fabrics:
            border_dict["pieced_slot_fabrics"] = {
                str(k): v for k, v in bspec.pieced_slot_fabrics.items()
            }
        if bspec.cornerstone_block_key is not None:
            border_dict["cornerstone_block_key"] = bspec.cornerstone_block_key
        if not bspec.fit_to_canvas:
            border_dict["fit_to_canvas"] = False
        if bspec.edge_shape != "straight":
            border_dict["edge_shape"] = bspec.edge_shape
        if abs(bspec.edge_repeat_in - 6.0) > 1e-9 or bspec.edge_shape != "straight":
            border_dict["edge_repeat_in"] = bspec.edge_repeat_in
        if abs(bspec.edge_depth_in - 1.5) > 1e-9 or bspec.edge_shape != "straight":
            border_dict["edge_depth_in"] = bspec.edge_depth_in
        if bspec.strip_orientation != "top_bottom_full":
            border_dict["strip_orientation"] = bspec.strip_orientation
        if bspec.strip_cut_mode != "pieced_wof":
            border_dict["strip_cut_mode"] = bspec.strip_cut_mode
        if bspec.pieced_lock_unit_size:
            border_dict["pieced_lock_unit_size"] = True
        if bspec.pieced_base_rotation_deg != 0:
            border_dict["pieced_base_rotation_deg"] = bspec.pieced_base_rotation_deg
        if bspec.pieced_alternate_rotation_deg != 0:
            border_dict["pieced_alternate_rotation_deg"] = bspec.pieced_alternate_rotation_deg
        if bspec.pieced_edge_symmetry != "none":
            border_dict["pieced_edge_symmetry"] = bspec.pieced_edge_symmetry
        if bspec.pieced_center_block_key is not None:
            border_dict["pieced_center_block_key"] = bspec.pieced_center_block_key
        if bspec.pieced_quilt_symmetry != "rotational":
            border_dict["pieced_quilt_symmetry"] = bspec.pieced_quilt_symmetry
        if bspec.pieced_corner_mode != "cornerstone":
            border_dict["pieced_corner_mode"] = bspec.pieced_corner_mode
        if bspec.pieced_unit_overrides:
            border_dict["pieced_unit_overrides"] = {
                edge: {str(idx): rot for idx, rot in unit_map.items()}
                for edge, unit_map in bspec.pieced_unit_overrides.items()
            }
        if bspec.pieced_style != "block":
            border_dict["pieced_style"] = bspec.pieced_style
        if bspec.pieced_start_offset_in > 0.0:
            border_dict["pieced_start_offset_in"] = bspec.pieced_start_offset_in
        if bspec.pieced_patch_overrides:
            border_dict["pieced_patch_overrides"] = dict(bspec.pieced_patch_overrides)
        if bspec.pieced_rows != 1:
            border_dict["pieced_rows"] = bspec.pieced_rows
        if bspec.pieced_row_alt_rotation_deg != 0:
            border_dict["pieced_row_alt_rotation_deg"] = bspec.pieced_row_alt_rotation_deg
        if bspec.pieced_row_mirror:
            border_dict["pieced_row_mirror"] = True
        if bspec.pieced_row_half_offset:
            border_dict["pieced_row_half_offset"] = True
        if bspec.pieced_center_half_offset:
            border_dict["pieced_center_half_offset"] = True
        if bspec.target_layer_id is not None:
            border_dict["target_layer_id"] = bspec.target_layer_id
        base["border_spec"] = border_dict
        return base

    if isinstance(layer, FreeformLayer):
        base["polygons"] = [
            {
                "id": poly.id,
                "name": poly.name,
                "points": [[pt[0], pt[1]] for pt in poly.points],
                "x_in": poly.x_in,
                "y_in": poly.y_in,
                "scale": poly.scale,
                "rotation_deg": poly.rotation_deg,
                "fabric_id": poly.fabric_id,
                **(
                    {"holes": [[[pt[0], pt[1]] for pt in ring] for ring in poly.holes]}
                    if poly.holes
                    else {}
                ),
                **(
                    {"motif_group_id": poly.motif_group_id}
                    if poly.motif_group_id is not None
                    else {}
                ),
                **(
                    {"fussy_cut": _serialize_fussy_cut(poly.fussy_cut)}
                    if poly.fussy_cut is not None
                    else {}
                ),
            }
            for poly in layer.polygons
        ]
        base["blocks"] = [_serialize_floating_block(fb) for fb in layer.blocks]
        return base

    if isinstance(layer, ReferenceLayer):
        base["reference_spec"] = {
            "image_path": layer.image_path,
            "x_in": layer.x_in,
            "y_in": layer.y_in,
            "width_in": layer.width_in,
            "height_in": layer.height_in,
            "rotation_deg": layer.rotation_deg,
        }
        return base

    if isinstance(layer, FPPLayer):
        base["show_numbers"] = layer.show_numbers
        base["sections"] = [
            {
                "id": sec.id,
                "label": sec.label,
                "x_in": sec.x_in,
                "y_in": sec.y_in,
                "width_in": sec.width_in,
                "height_in": sec.height_in,
                "rotation_deg": sec.rotation_deg,
                "pieces": [
                    {
                        "piece_number": piece.piece_number,
                        "points": [[pt[0], pt[1]] for pt in piece.points],
                        "color_slot": piece.color_slot,
                        "fabric_id": piece.fabric_id,
                        "label": piece.label,
                        **(
                            {"fussy_cut": _serialize_fussy_cut(piece.fussy_cut)}
                            if piece.fussy_cut is not None
                            else {}
                        ),
                    }
                    for piece in sec.pieces
                ],
            }
            for sec in layer.sections
        ]
        return base

    raise ValueError(f"Unsupported layer class for serialization: {type(layer).__name__}.")


def _deserialize_layer(data: dict[str, Any]) -> Layer:
    layer_type = data.get("type")
    common = {
        "id": str(data["id"]),
        "name": str(data["name"]),
        "visible": bool(data.get("visible", True)),
        "locked": bool(data.get("locked", False)),
        "opacity": float(data.get("opacity", 1.0)),
        "group_id": data.get("group_id"),
    }

    if layer_type == "grid":
        raw_spec = data["grid_spec"]
        clip_w = raw_spec.get("clip_width_in")
        clip_h = raw_spec.get("clip_height_in")
        grid_spec = GridSpec(
            grid_type=str(raw_spec.get("grid_type", "square")),
            cols=int(raw_spec["cols"]),
            rows=int(raw_spec["rows"]),
            cell_width_in=float(raw_spec["cell_width_in"]),
            cell_height_in=float(raw_spec["cell_height_in"]),
            origin_x_in=float(raw_spec.get("origin_x_in", 0.0)),
            origin_y_in=float(raw_spec.get("origin_y_in", 0.0)),
            clip_width_in=float(clip_w) if clip_w is not None else None,
            clip_height_in=float(clip_h) if clip_h is not None else None,
            fit_to_canvas=bool(raw_spec.get("fit_to_canvas", True)),
            sashing_width_in=float(raw_spec.get("sashing_width_in", 0.0)),
            sashing_fabric_id=raw_spec.get("sashing_fabric_id"),
            sashing_cornerstones=bool(raw_spec.get("sashing_cornerstones", False)),
            sashing_cornerstone_fabric_id=raw_spec.get("sashing_cornerstone_fabric_id"),
            sashing_outer_edges=bool(raw_spec.get("sashing_outer_edges", False)),
            snap_blocks_together=bool(raw_spec.get("snap_blocks_together", True)),
            snap_increment_in=float(raw_spec.get("snap_increment_in", 1.0)),
            grid_line_color=raw_spec.get("grid_line_color"),
            orientation=str(raw_spec.get("orientation", "default")),
            strip_style=raw_spec.get("strip_style", "jelly_roll"),
            strip_width_in=float(raw_spec.get("strip_width_in", 2.0)),
            strip_segment_length_in=float(raw_spec.get("strip_segment_length_in", 10.0)),
            strip_variable_widths_in=[
                float(x) for x in raw_spec.get("strip_variable_widths_in", [])
            ],
            strip_variable_lengths_in=[
                float(x) for x in raw_spec.get("strip_variable_lengths_in", [])
            ],
            strip_stagger_ratio=float(raw_spec.get("strip_stagger_ratio", 0.5)),
            strip_bargello_amplitude=int(raw_spec.get("strip_bargello_amplitude", 3)),
            strip_rail_count=int(raw_spec.get("strip_rail_count", 3)),
            strip_symmetry_mode=str(raw_spec.get("strip_symmetry_mode", "none")),
            strip_cut_mode=raw_spec.get("strip_cut_mode", "pieced_wof"),
        )
        cells = {
            str(cell_key): _deserialize_cell(raw_cell)
            for cell_key, raw_cell in data.get("cells", {}).items()
        }
        modular_blocks = [
            _deserialize_floating_block(raw) for raw in data.get("modular_blocks", [])
        ]
        return GridLayer(**common, grid_spec=grid_spec, cells=cells, modular_blocks=modular_blocks)

    if layer_type == "border":
        raw_spec = data["border_spec"]
        raw_bounds = raw_spec["inner_bounds_in"]
        raw_widths = raw_spec["widths_in"]
        border_spec = BorderSpec(
            inner_bounds_in=RectBounds(
                x=float(raw_bounds["x"]),
                y=float(raw_bounds["y"]),
                width=float(raw_bounds["width"]),
                height=float(raw_bounds["height"]),
            ),
            widths_in=BorderWidths(
                top=float(raw_widths["top"]),
                right=float(raw_widths["right"]),
                bottom=float(raw_widths["bottom"]),
                left=float(raw_widths["left"]),
            ),
            corner_style=raw_spec.get("corner_style", "butt"),
            fill_mode=raw_spec.get("fill_mode", "solid"),
            edge_fabrics={str(k): str(v) for k, v in raw_spec.get("edge_fabrics", {}).items()},
            cornerstone_fabrics={
                str(k): str(v) for k, v in raw_spec.get("cornerstone_fabrics", {}).items()
            },
            pieced_block_key=raw_spec.get("pieced_block_key"),
            pieced_unit_length_in=float(raw_spec.get("pieced_unit_length_in", 4.0)),
            pieced_slot_fabrics={
                int(k): str(v) for k, v in raw_spec.get("pieced_slot_fabrics", {}).items()
            },
            cornerstone_block_key=raw_spec.get("cornerstone_block_key"),
            fit_to_canvas=bool(raw_spec.get("fit_to_canvas", True)),
            edge_shape=raw_spec.get("edge_shape", "straight"),
            edge_repeat_in=float(raw_spec.get("edge_repeat_in", 6.0)),
            edge_depth_in=float(raw_spec.get("edge_depth_in", 1.5)),
            strip_orientation=raw_spec.get("strip_orientation", "top_bottom_full"),
            pieced_lock_unit_size=bool(raw_spec.get("pieced_lock_unit_size", False)),
            pieced_base_rotation_deg=int(raw_spec.get("pieced_base_rotation_deg", 0)),
            pieced_alternate_rotation_deg=int(raw_spec.get("pieced_alternate_rotation_deg", 0)),
            pieced_edge_symmetry=raw_spec.get("pieced_edge_symmetry", "none"),
            pieced_center_block_key=raw_spec.get("pieced_center_block_key"),
            pieced_quilt_symmetry=raw_spec.get("pieced_quilt_symmetry", "rotational"),
            pieced_corner_mode=raw_spec.get("pieced_corner_mode", "cornerstone"),
            pieced_unit_overrides={
                str(edge): {int(k): int(v) for k, v in unit_map.items()}
                for edge, unit_map in raw_spec.get("pieced_unit_overrides", {}).items()
            },
            pieced_style=raw_spec.get("pieced_style", "block"),
            pieced_start_offset_in=float(raw_spec.get("pieced_start_offset_in", 0.0)),
            pieced_patch_overrides={
                str(k): str(v) for k, v in raw_spec.get("pieced_patch_overrides", {}).items()
            },
            pieced_rows=int(raw_spec.get("pieced_rows", 1)),
            pieced_row_alt_rotation_deg=int(raw_spec.get("pieced_row_alt_rotation_deg", 0)),
            pieced_row_mirror=bool(raw_spec.get("pieced_row_mirror", False)),
            pieced_row_half_offset=bool(raw_spec.get("pieced_row_half_offset", False)),
            pieced_center_half_offset=bool(raw_spec.get("pieced_center_half_offset", False)),
            target_layer_id=raw_spec.get("target_layer_id"),
            strip_cut_mode=raw_spec.get("strip_cut_mode", "pieced_wof"),
        )
        return BorderLayer(**common, border_spec=border_spec)

    if layer_type == "freeform":
        polygons = [
            FreeformPolygon(
                id=str(raw["id"]),
                name=str(raw.get("name", "Shape")),
                points=[(float(pt[0]), float(pt[1])) for pt in raw["points"]],
                x_in=float(raw.get("x_in", 0.0)),
                y_in=float(raw.get("y_in", 0.0)),
                scale=float(raw.get("scale", 1.0)),
                rotation_deg=float(raw.get("rotation_deg", 0.0)),
                fabric_id=raw.get("fabric_id"),
                holes=[
                    [(float(pt[0]), float(pt[1])) for pt in ring]
                    for ring in raw.get("holes", [])
                ],
                motif_group_id=raw.get("motif_group_id"),
                fussy_cut=_deserialize_fussy_cut(raw.get("fussy_cut")),
            )
            for raw in data.get("polygons", [])
        ]
        blocks = [_deserialize_floating_block(raw) for raw in data.get("blocks", [])]
        return FreeformLayer(**common, polygons=polygons, blocks=blocks)

    if layer_type == "reference":
        ref_spec = data.get("reference_spec", {})
        return ReferenceLayer(
            id=str(data["id"]),
            name=str(data["name"]),
            visible=bool(data.get("visible", True)),
            locked=bool(data.get("locked", True)),
            opacity=float(data.get("opacity", 0.45)),
            group_id=data.get("group_id"),
            image_path=str(ref_spec.get("image_path", "")),
            x_in=float(ref_spec.get("x_in", 0.0)),
            y_in=float(ref_spec.get("y_in", 0.0)),
            width_in=float(ref_spec.get("width_in", 48.0)),
            height_in=float(ref_spec.get("height_in", 48.0)),
            rotation_deg=float(ref_spec.get("rotation_deg", 0.0)),
        )

    if layer_type == "fpp":
        sections = [
            FPPSection(
                id=str(raw_sec["id"]),
                label=str(raw_sec.get("label", "A")),
                x_in=float(raw_sec.get("x_in", 0.0)),
                y_in=float(raw_sec.get("y_in", 0.0)),
                width_in=float(raw_sec.get("width_in", 12.0)),
                height_in=float(raw_sec.get("height_in", 12.0)),
                rotation_deg=float(raw_sec.get("rotation_deg", 0.0)),
                pieces=[
                    FPPPiece(
                        piece_number=int(raw_piece["piece_number"]),
                        points=[(float(pt[0]), float(pt[1])) for pt in raw_piece["points"]],
                        color_slot=int(raw_piece.get("color_slot", 1)),
                        fabric_id=raw_piece.get("fabric_id"),
                        label=str(raw_piece.get("label", "")),
                        fussy_cut=_deserialize_fussy_cut(raw_piece.get("fussy_cut")),
                    )
                    for raw_piece in raw_sec.get("pieces", [])
                ],
            )
            for raw_sec in data.get("sections", [])
        ]
        return FPPLayer(
            **common,
            sections=sections,
            show_numbers=bool(data.get("show_numbers", True)),
        )

    raise ValueError(f"Unsupported layer type: {layer_type!r}.")


def _serialize_colorway(cw: ColorwayVariation) -> dict[str, Any]:
    return {
        "id": cw.id,
        "name": cw.name,
        "fabrics": {key: _serialize_fabric(fab) for key, fab in cw.fabrics.items()},
        "layer_fabric_state": copy.deepcopy(cw.layer_fabric_state),
    }


def _deserialize_colorway(data: dict[str, Any]) -> ColorwayVariation:
    fabrics = {
        str(key): _deserialize_fabric(raw_fab)
        for key, raw_fab in data.get("fabrics", {}).items()
    }
    raw_state = data.get("layer_fabric_state", {})
    cleaned_state: dict[str, dict[str, Any]] = {}
    if isinstance(raw_state, dict):
        for layer_id, lstate in raw_state.items():
            if not isinstance(lstate, dict):
                continue
            entry = copy.deepcopy(lstate)
            # Normalize integer keys inside grid/freeform slot & override maps
            if "cells" in entry and isinstance(entry["cells"], dict):
                norm_cells: dict[str, dict[str, Any]] = {}
                for ck, cdata in entry["cells"].items():
                    if isinstance(cdata, dict):
                        norm_cells[str(ck)] = {
                            "slot_fabrics": {
                                int(k): str(v)
                                for k, v in cdata.get("slot_fabrics", {}).items()
                            },
                            "patch_overrides": {
                                int(k): str(v)
                                for k, v in cdata.get("patch_overrides", {}).items()
                            },
                        }
                entry["cells"] = norm_cells
            if "pieced_slot_fabrics" in entry and isinstance(
                entry["pieced_slot_fabrics"], dict
            ):
                entry["pieced_slot_fabrics"] = {
                    int(k): str(v) for k, v in entry["pieced_slot_fabrics"].items()
                }
            if "blocks" in entry and isinstance(entry["blocks"], dict):
                norm_blks: dict[str, dict[str, Any]] = {}
                for bid, bdata in entry["blocks"].items():
                    if isinstance(bdata, dict):
                        norm_blks[str(bid)] = {
                            "slot_fabrics": {
                                int(k): str(v)
                                for k, v in bdata.get("slot_fabrics", {}).items()
                            },
                            "patch_overrides": {
                                int(k): str(v)
                                for k, v in bdata.get("patch_overrides", {}).items()
                            },
                        }
                entry["blocks"] = norm_blks
            if "modular_blocks" in entry and isinstance(entry["modular_blocks"], dict):
                norm_mod_blks: dict[str, dict[str, Any]] = {}
                for bid, bdata in entry["modular_blocks"].items():
                    if isinstance(bdata, dict):
                        norm_mod_blks[str(bid)] = {
                            "slot_fabrics": {
                                int(k): str(v)
                                for k, v in bdata.get("slot_fabrics", {}).items()
                            },
                            "patch_overrides": {
                                int(k): str(v)
                                for k, v in bdata.get("patch_overrides", {}).items()
                            },
                        }
                entry["modular_blocks"] = norm_mod_blks
            if "sections" in entry and isinstance(entry["sections"], dict):
                norm_secs: dict[str, dict[int, str | None]] = {}
                for sid, sdata in entry["sections"].items():
                    if isinstance(sdata, dict):
                        norm_secs[str(sid)] = {
                            int(k): (str(v) if v is not None else None)
                            for k, v in sdata.items()
                        }
                entry["sections"] = norm_secs
            cleaned_state[str(layer_id)] = entry
    return ColorwayVariation(
        id=str(data["id"]),
        name=str(data["name"]),
        fabrics=fabrics,
        layer_fabric_state=cleaned_state,
    )


def _serialize_quilting_overlay(spec: QuiltingOverlaySpec) -> dict[str, Any]:
    return {
        "enabled": spec.enabled,
        "pattern": spec.pattern,
        "spacing_in": spec.spacing_in,
        "thread_color_hex": spec.thread_color_hex,
        "opacity": spec.opacity,
        "angle_deg": spec.angle_deg,
        "stitch_style": spec.stitch_style,
        "show_stitch_shadow": spec.show_stitch_shadow,
    }


def _deserialize_quilting_overlay(data: dict[str, Any] | None) -> QuiltingOverlaySpec:
    if not isinstance(data, dict):
        return QuiltingOverlaySpec()
    return QuiltingOverlaySpec(
        enabled=bool(data.get("enabled", False)),
        pattern=data.get("pattern", "crosshatch"),
        spacing_in=float(data.get("spacing_in", 2.0)),
        thread_color_hex=str(data.get("thread_color_hex", "#FFFFFF")),
        opacity=float(data.get("opacity", 0.65)),
        angle_deg=float(data.get("angle_deg", 45.0)),
        stitch_style=data.get("stitch_style", "running"),
        show_stitch_shadow=bool(data.get("show_stitch_shadow", True)),
    )


def _serialize_project_spec(spec: ProjectSpecCard) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for attr in (
        "recipient",
        "occasion",
        "maker",
        "batting",
        "thread",
        "backing_notes",
        "start_date",
        "finish_date",
        "care_notes",
        "assembly_notes",
    ):
        val = getattr(spec, attr, "")
        if isinstance(val, str) and val.strip():
            out[attr] = val
    return out


def _deserialize_project_spec(data: dict[str, Any] | None) -> ProjectSpecCard:
    if not isinstance(data, dict):
        return ProjectSpecCard()
    return ProjectSpecCard(
        recipient=str(data.get("recipient", "")),
        occasion=str(data.get("occasion", "")),
        maker=str(data.get("maker", "")),
        batting=str(data.get("batting", "")),
        thread=str(data.get("thread", "")),
        backing_notes=str(data.get("backing_notes", "")),
        start_date=str(data.get("start_date", "")),
        finish_date=str(data.get("finish_date", "")),
        care_notes=str(data.get("care_notes", "")),
        assembly_notes=str(data.get("assembly_notes", "")),
    )


def serialize_document(doc: QuiltDocument) -> dict[str, Any]:
    """Convert a QuiltDocument into a JSON-serializable dictionary."""
    out: dict[str, Any] = {
        "schema_version": doc.schema_version,
        "quilt": {
            "name": doc.name,
            "display_units": doc.display_units,
            "width_in": doc.width_in,
            "height_in": doc.height_in,
            "seam_allowance_in": doc.seam_allowance_in,
        },
        "fabrics": {key: _serialize_fabric(fab) for key, fab in doc.fabrics.items()},
        "blocks": {key: _serialize_block(blk) for key, blk in doc.blocks.items()},
        "layers": [_serialize_layer(layer) for layer in doc.layers],
    }
    if doc.colorways:
        out["colorways"] = [_serialize_colorway(cw) for cw in doc.colorways]
    if doc.active_colorway_id is not None:
        out["active_colorway_id"] = doc.active_colorway_id
    if doc.canvas_background != CanvasBackgroundSpec():
        out["canvas_background"] = {
            "mode": doc.canvas_background.mode,
            "color_hex": doc.canvas_background.color_hex,
            "fabric_id": doc.canvas_background.fabric_id,
            "include_in_yardage": doc.canvas_background.include_in_yardage,
        }
    if doc.quilting_overlay.enabled or doc.quilting_overlay != QuiltingOverlaySpec():
        out["quilting_overlay"] = _serialize_quilting_overlay(doc.quilting_overlay)
    if doc.project_spec.has_content():
        out["project_spec"] = _serialize_project_spec(doc.project_spec)
    if doc.completed_cut_keys:
        out["completed_cut_keys"] = list(dict.fromkeys(doc.completed_cut_keys))
    if doc.layer_groups:
        out["layer_groups"] = [
            {
                "id": grp.id,
                "name": grp.name,
                "collapsed": grp.collapsed,
                **({"color_hex": grp.color_hex} if grp.color_hex is not None else {}),
            }
            for grp in doc.layer_groups
        ]
    return out


def deserialize_document(data: dict[str, Any]) -> QuiltDocument:
    """Reconstruct a QuiltDocument from a parsed .gracie JSON dictionary."""
    if not isinstance(data, dict):
        raise ValueError("Project JSON root must be an object.")

    raw_version = data.get("schema_version", 0)
    try:
        schema_version = int(raw_version)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid .gracie schema_version: {raw_version!r}.") from exc
    if schema_version != CURRENT_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported .gracie schema_version: {schema_version} "
            f"(expected {CURRENT_SCHEMA_VERSION})."
        )

    quilt_meta = data.get("quilt")
    if not isinstance(quilt_meta, dict):
        raise ValueError("Project JSON must contain a 'quilt' metadata object.")

    raw_fabrics = data.get("fabrics", {})
    raw_blocks = data.get("blocks", {})
    raw_layers = data.get("layers", [])
    raw_colorways = data.get("colorways", [])
    if not isinstance(raw_fabrics, dict):
        raise ValueError("Project JSON 'fabrics' must be an object.")
    if not isinstance(raw_blocks, dict):
        raise ValueError("Project JSON 'blocks' must be an object.")
    if not isinstance(raw_layers, list):
        raise ValueError("Project JSON 'layers' must be a list.")
    if not isinstance(raw_colorways, list):
        raise ValueError("Project JSON 'colorways' must be a list.")

    try:
        fabrics = {
            str(key): _deserialize_fabric(raw_fab)
            for key, raw_fab in raw_fabrics.items()
        }
        blocks = {
            str(key): _deserialize_block(raw_blk)
            for key, raw_blk in raw_blocks.items()
        }
        legacy_bg_entries = [
            rl
            for rl in raw_layers
            if isinstance(rl, dict) and rl.get("type") == "background"
        ]
        layers = [
            _deserialize_layer(raw_layer)
            for raw_layer in raw_layers
            if not (isinstance(raw_layer, dict) and raw_layer.get("type") == "background")
        ]
        raw_canvas_bg = data.get("canvas_background")
        if isinstance(raw_canvas_bg, dict):
            canvas_background = CanvasBackgroundSpec(
                mode=raw_canvas_bg.get("mode", "color"),
                color_hex=str(raw_canvas_bg.get("color_hex", "#FCFCFA")),
                fabric_id=raw_canvas_bg.get("fabric_id"),
                include_in_yardage=bool(raw_canvas_bg.get("include_in_yardage", True)),
            )
        else:
            # Migrate legacy BackgroundLayer entries cleanly on load
            canvas_background = CanvasBackgroundSpec()
            for raw_bg in legacy_bg_entries:
                if not raw_bg.get("visible", True):
                    continue
                bg_spec = raw_bg.get("background_spec", {}) or {}
                fab_id = bg_spec.get("fabric_id")
                ym = bg_spec.get("yardage_mode", "whole_piece")
                canvas_background = CanvasBackgroundSpec(
                    mode="fabric" if fab_id else "color",
                    fabric_id=fab_id,
                    include_in_yardage=(ym == "whole_piece"),
                )
                break
        colorways = [
            _deserialize_colorway(raw_cw)
            for raw_cw in raw_colorways
            if isinstance(raw_cw, dict)
        ]
        active_cw = data.get("active_colorway_id")
        quilting_overlay = _deserialize_quilting_overlay(data.get("quilting_overlay"))
        project_spec = _deserialize_project_spec(data.get("project_spec"))
        raw_cuts = data.get("completed_cut_keys", [])
        completed_cut_keys = (
            [str(k) for k in raw_cuts if isinstance(k, str) and k]
            if isinstance(raw_cuts, list)
            else []
        )
        raw_groups = data.get("layer_groups", [])
        layer_groups = (
            [
                LayerGroup(
                    id=str(raw_grp["id"]),
                    name=str(raw_grp["name"]),
                    collapsed=bool(raw_grp.get("collapsed", False)),
                    color_hex=raw_grp.get("color_hex"),
                )
                for raw_grp in raw_groups
                if isinstance(raw_grp, dict) and raw_grp.get("id") and raw_grp.get("name")
            ]
            if isinstance(raw_groups, list)
            else []
        )
        return QuiltDocument(
            schema_version=schema_version,
            name=str(quilt_meta["name"]),
            display_units=quilt_meta.get("display_units", "in"),
            width_in=float(quilt_meta["width_in"]),
            height_in=float(quilt_meta["height_in"]),
            seam_allowance_in=float(quilt_meta.get("seam_allowance_in", 0.25)),
            fabrics=fabrics,
            blocks=blocks,
            layers=layers,
            colorways=colorways,
            active_colorway_id=str(active_cw) if active_cw is not None else None,
            canvas_background=canvas_background,
            quilting_overlay=quilting_overlay,
            project_spec=project_spec,
            completed_cut_keys=completed_cut_keys,
            layer_groups=layer_groups,
        )
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Invalid .gracie project structure: {exc}") from exc


def document_to_json(doc: QuiltDocument, *, indent: int = 2) -> str:
    return json.dumps(serialize_document(doc), indent=indent, allow_nan=False)


def document_from_json(raw_json: str) -> QuiltDocument:
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid .gracie JSON: {exc}") from exc
    return deserialize_document(parsed)


def save_project(doc: QuiltDocument, path: Path | str) -> None:
    """Atomically write a QuiltDocument to a .gracie JSON file."""
    target_path = Path(path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    payload = document_to_json(doc) + "\n"

    fd, tmp_name = tempfile.mkstemp(
        dir=str(target_path.parent),
        prefix=f".{target_path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, target_path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def load_project(
    path: Path | str,
    *,
    extract_swatches_dir: Path | str | None = None,
) -> QuiltDocument:
    """Load a QuiltDocument from either a JSON .gracie file or a portable .gracie ZIP bundle."""
    target_path = Path(path)
    if zipfile.is_zipfile(target_path):
        try:
            return _load_portable_project(target_path, extract_swatches_dir=extract_swatches_dir)
        except (zipfile.BadZipFile, UnicodeDecodeError, RuntimeError, OSError) as exc:
            raise ValueError(f"Corrupt portable .gracie archive: {exc}") from exc
    try:
        raw_json = target_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Corrupt or non-UTF-8 .gracie file: {exc}") from exc
    return document_from_json(raw_json)


def is_portable_project(path: Path | str) -> bool:
    """Return True if path is a portable ZIP-packaged .gracie archive."""
    target_path = Path(path)
    return target_path.is_file() and zipfile.is_zipfile(target_path)


def save_portable_project(doc: QuiltDocument, path: Path | str) -> Path:
    """Save a QuiltDocument as a portable ZIP .gracie bundle with embedded swatches & refs."""
    target_path = Path(path)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    bundled_doc = copy.deepcopy(doc)
    bundle_files: dict[str, Path] = {}
    used_arc_names: set[str] = set()
    src_to_arc: dict[Path, str] = {}

    def _register_file(prefix: str, key: str, raw_path: str) -> str | None:
        src = Path(raw_path)
        if not src.is_file():
            return None
        resolved = src.resolve()
        if resolved in src_to_arc:
            return src_to_arc[resolved]
        safe_key = _safe_arc_component(key)
        safe_name = _safe_arc_component(src.name)
        candidate = f"{prefix}/{safe_key}_{safe_name}"
        counter = 1
        while candidate in used_arc_names:
            stem = Path(safe_name).stem
            suffix = Path(safe_name).suffix
            candidate = f"{prefix}/{safe_key}_{stem}_{counter}{suffix}"
            counter += 1
        used_arc_names.add(candidate)
        bundle_files[candidate] = src
        src_to_arc[resolved] = candidate
        return candidate

    for fab_key, fabric in bundled_doc.fabrics.items():
        if not fabric.image_path:
            continue
        arc_name = _register_file("swatches", fab_key, fabric.image_path)
        if arc_name is not None:
            fabric.image_path = arc_name

    for cw in bundled_doc.colorways:
        for fab_key, fabric in cw.fabrics.items():
            if not fabric.image_path:
                continue
            arc_name = _register_file("swatches", f"{cw.id}_{fab_key}", fabric.image_path)
            if arc_name is not None:
                fabric.image_path = arc_name

    for layer in bundled_doc.layers:
        if isinstance(layer, ReferenceLayer) and layer.image_path:
            arc_name = _register_file("references", layer.id, layer.image_path)
            if arc_name is not None:
                layer.image_path = arc_name

    payload = document_to_json(bundled_doc) + "\n"

    fd, tmp_name = tempfile.mkstemp(
        dir=str(target_path.parent),
        prefix=f".{target_path.name}.",
        suffix=".tmp",
    )
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_name, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("quilt.json", payload.encode("utf-8"))
            for arc_name, src_path in bundle_files.items():
                zf.write(src_path, arcname=arc_name)
        os.replace(tmp_name, target_path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return target_path


def _extract_member_safely(
    zf: zipfile.ZipFile,
    member_name: str,
    dest_root: Path,
    *,
    subdir: str,
) -> str | None:
    if not member_name or ".." in Path(member_name).parts:
        raise ValueError(f"Unsafe archive member path: {member_name!r}.")
    safe_name = Path(member_name).name
    if not safe_name or safe_name in {".", ".."}:
        raise ValueError(f"Unsafe archive member name: {member_name!r}.")
    if member_name not in zf.namelist():
        return None
    info = zf.getinfo(member_name)
    if info.file_size > _MAX_ZIP_MEMBER_BYTES:
        raise ValueError(
            f"Archive member {member_name!r} exceeds maximum allowed size "
            f"({_MAX_ZIP_MEMBER_BYTES} bytes)."
        )
    target_dir = (dest_root / subdir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    out_file = (target_dir / safe_name).resolve()
    if not out_file.is_relative_to(target_dir):
        raise ValueError(f"Archive member escapes extraction directory: {member_name!r}.")
    with zf.open(info, "r") as src_stream:
        data = src_stream.read(_MAX_ZIP_MEMBER_BYTES + 1)
    if len(data) > _MAX_ZIP_MEMBER_BYTES:
        raise ValueError(
            f"Archive member {member_name!r} exceeds maximum allowed size "
            f"({_MAX_ZIP_MEMBER_BYTES} bytes)."
        )
    out_file.write_bytes(data)
    return str(out_file)


def _load_portable_project(
    archive_path: Path,
    *,
    extract_swatches_dir: Path | str | None = None,
) -> QuiltDocument:
    from gracie_blue.storage.swatches import default_swatch_dir

    with zipfile.ZipFile(archive_path, "r") as zf:
        if "quilt.json" not in zf.namelist():
            raise ValueError("Portable .gracie archive is missing 'quilt.json'.")
        json_info = zf.getinfo("quilt.json")
        if json_info.file_size > _MAX_ZIP_MEMBER_BYTES:
            raise ValueError("Portable .gracie 'quilt.json' exceeds maximum allowed size.")
        raw_bytes = zf.read("quilt.json")
        doc = document_from_json(raw_bytes.decode("utf-8"))

        if extract_swatches_dir is not None:
            dest_root = Path(extract_swatches_dir)
        else:
            bundle_id = hashlib.sha256(
                str(archive_path.resolve()).encode("utf-8") + raw_bytes[:512]
            ).hexdigest()[:16]
            dest_root = default_swatch_dir() / "extracted" / bundle_id

        for fabric in doc.fabrics.values():
            if not fabric.image_path or not fabric.image_path.startswith("swatches/"):
                continue
            extracted = _extract_member_safely(zf, fabric.image_path, dest_root, subdir="swatches")
            fabric.image_path = extracted

        for cw in doc.colorways:
            for fabric in cw.fabrics.values():
                if not fabric.image_path or not fabric.image_path.startswith("swatches/"):
                    continue
                extracted = _extract_member_safely(
                    zf, fabric.image_path, dest_root, subdir="swatches"
                )
                fabric.image_path = extracted

        for layer in doc.layers:
            if (
                isinstance(layer, ReferenceLayer)
                and layer.image_path
                and layer.image_path.startswith("references/")
            ):
                extracted = _extract_member_safely(
                    zf, layer.image_path, dest_root, subdir="references"
                )
                layer.image_path = extracted or ""

    return doc
