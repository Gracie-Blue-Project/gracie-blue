from __future__ import annotations

import copy
from typing import Any

from gracie_blue.models import (
    BorderLayer,
    ColorwayVariation,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    QuiltDocument,
)


def _next_colorway_id(doc: QuiltDocument) -> str:
    taken = {cw.id for cw in doc.colorways}
    idx = len(doc.colorways) + 1
    while f"cw_{idx}" in taken:
        idx += 1
    return f"cw_{idx}"


def capture_colorway(
    doc: QuiltDocument,
    name: str,
    *,
    colorway_id: str | None = None,
) -> ColorwayVariation:
    """Capture all fabric assignments across every layer without duplicating layout geometry."""
    layer_state: dict[str, dict[str, Any]] = {}
    for layer in doc.layers:
        if isinstance(layer, GridLayer):
            layer_state[layer.id] = {
                "cells": {
                    ck: {
                        "slot_fabrics": dict(cell.slot_fabrics),
                        "patch_overrides": dict(cell.patch_overrides),
                    }
                    for ck, cell in layer.cells.items()
                },
                "modular_blocks": {
                    fb.id: {
                        "slot_fabrics": dict(fb.slot_fabrics),
                        "patch_overrides": dict(fb.patch_overrides),
                    }
                    for fb in layer.modular_blocks
                },
                "sashing_fabric_id": layer.grid_spec.sashing_fabric_id,
                "sashing_cornerstone_fabric_id": layer.grid_spec.sashing_cornerstone_fabric_id,
            }
        elif isinstance(layer, BorderLayer):
            bs = layer.border_spec
            layer_state[layer.id] = {
                "edge_fabrics": dict(bs.edge_fabrics),
                "cornerstone_fabrics": dict(bs.cornerstone_fabrics),
                "pieced_slot_fabrics": dict(bs.pieced_slot_fabrics),
                "pieced_patch_overrides": dict(bs.pieced_patch_overrides),
            }
        elif isinstance(layer, FreeformLayer):
            layer_state[layer.id] = {
                "polygons": {p.id: p.fabric_id for p in layer.polygons},
                "blocks": {
                    fb.id: {
                        "slot_fabrics": dict(fb.slot_fabrics),
                        "patch_overrides": dict(fb.patch_overrides),
                    }
                    for fb in layer.blocks
                },
            }
        elif isinstance(layer, FPPLayer):
            layer_state[layer.id] = {
                "sections": {
                    sec.id: {piece.piece_number: piece.fabric_id for piece in sec.pieces}
                    for sec in layer.sections
                }
            }
    layer_state["__canvas_background__"] = {
        "mode": doc.canvas_background.mode,
        "color_hex": doc.canvas_background.color_hex,
        "fabric_id": doc.canvas_background.fabric_id,
        "include_in_yardage": doc.canvas_background.include_in_yardage,
    }

    return ColorwayVariation(
        id=colorway_id or _next_colorway_id(doc),
        name=name.strip(),
        fabrics=copy.deepcopy(doc.fabrics),
        layer_fabric_state=layer_state,
    )


def save_colorway(
    doc: QuiltDocument,
    name: str,
    *,
    update_existing_id: str | None = None,
) -> ColorwayVariation:
    """Save the document's current fabrics as a named colorway (or update an existing one)."""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Colorway name must not be empty.")
    if update_existing_id is not None:
        for idx, existing in enumerate(doc.colorways):
            if existing.id == update_existing_id:
                updated = capture_colorway(doc, cleaned, colorway_id=update_existing_id)
                doc.colorways[idx] = updated
                doc.active_colorway_id = updated.id
                return updated

    cw = capture_colorway(doc, cleaned)
    doc.colorways.append(cw)
    doc.active_colorway_id = cw.id
    return cw


def apply_colorway(doc: QuiltDocument, colorway_id: str) -> ColorwayVariation:
    """Apply a saved colorway's fabric assignments without altering layout geometry."""
    target = next((cw for cw in doc.colorways if cw.id == colorway_id), None)
    if target is None:
        raise KeyError(f"Colorway '{colorway_id}' not found in document '{doc.name}'.")

    # Ensure all fabrics referenced by this colorway exist in doc.fabrics
    for fab_key, fab in target.fabrics.items():
        if fab_key not in doc.fabrics:
            doc.fabrics[fab_key] = copy.deepcopy(fab)

    for layer in doc.layers:
        state = target.layer_fabric_state.get(layer.id)
        if not isinstance(state, dict):
            continue
        if isinstance(layer, GridLayer):
            saved_cells = state.get("cells", {})
            if isinstance(saved_cells, dict):
                for ck, cell in layer.cells.items():
                    cdata = saved_cells.get(ck)
                    if isinstance(cdata, dict):
                        cell.slot_fabrics = {
                            int(k): str(v) for k, v in cdata.get("slot_fabrics", {}).items()
                        }
                        cell.patch_overrides = {
                            int(k): str(v) for k, v in cdata.get("patch_overrides", {}).items()
                        }
            saved_mod = state.get("modular_blocks", {})
            if isinstance(saved_mod, dict):
                for fb in layer.modular_blocks:
                    mdata = saved_mod.get(fb.id)
                    if isinstance(mdata, dict):
                        fb.slot_fabrics = {
                            int(k): str(v) for k, v in mdata.get("slot_fabrics", {}).items()
                        }
                        fb.patch_overrides = {
                            int(k): str(v) for k, v in mdata.get("patch_overrides", {}).items()
                        }
            if "sashing_fabric_id" in state:
                layer.grid_spec.sashing_fabric_id = state["sashing_fabric_id"]
            if "sashing_cornerstone_fabric_id" in state:
                layer.grid_spec.sashing_cornerstone_fabric_id = state[
                    "sashing_cornerstone_fabric_id"
                ]
        elif isinstance(layer, BorderLayer):
            bs = layer.border_spec
            if isinstance(state.get("edge_fabrics"), dict):
                bs.edge_fabrics = {str(k): str(v) for k, v in state["edge_fabrics"].items()}
            if isinstance(state.get("cornerstone_fabrics"), dict):
                bs.cornerstone_fabrics = {
                    str(k): str(v) for k, v in state["cornerstone_fabrics"].items()
                }
            if isinstance(state.get("pieced_slot_fabrics"), dict):
                bs.pieced_slot_fabrics = {
                    int(k): str(v) for k, v in state["pieced_slot_fabrics"].items()
                }
            if isinstance(state.get("pieced_patch_overrides"), dict):
                bs.pieced_patch_overrides = {
                    str(k): str(v) for k, v in state["pieced_patch_overrides"].items() if k and v
                }
            else:
                bs.pieced_patch_overrides = {}
        elif isinstance(layer, FreeformLayer):
            saved_polys = state.get("polygons", {})
            if isinstance(saved_polys, dict):
                for poly in layer.polygons:
                    if poly.id in saved_polys:
                        poly.fabric_id = saved_polys[poly.id]
            saved_blks = state.get("blocks", {})
            if isinstance(saved_blks, dict):
                for fb in layer.blocks:
                    bdata = saved_blks.get(fb.id)
                    if isinstance(bdata, dict):
                        fb.slot_fabrics = {
                            int(k): str(v) for k, v in bdata.get("slot_fabrics", {}).items()
                        }
                        fb.patch_overrides = {
                            int(k): str(v) for k, v in bdata.get("patch_overrides", {}).items()
                        }
        elif isinstance(layer, FPPLayer):
            saved_secs = state.get("sections", {})
            if isinstance(saved_secs, dict):
                for sec in layer.sections:
                    sdata = saved_secs.get(sec.id)
                    if isinstance(sdata, dict):
                        for piece in sec.pieces:
                            if piece.piece_number in sdata:
                                piece.fabric_id = sdata[piece.piece_number]
    saved_cb = target.layer_fabric_state.get("__canvas_background__")
    if isinstance(saved_cb, dict):
        if "mode" in saved_cb and saved_cb["mode"] in ("color", "fabric"):
            doc.canvas_background.mode = saved_cb["mode"]
        if "color_hex" in saved_cb and saved_cb["color_hex"]:
            doc.canvas_background.color_hex = str(saved_cb["color_hex"]).upper()
        if "fabric_id" in saved_cb:
            doc.canvas_background.fabric_id = saved_cb["fabric_id"]
        if "include_in_yardage" in saved_cb:
            doc.canvas_background.include_in_yardage = bool(saved_cb["include_in_yardage"])

    doc.active_colorway_id = target.id
    return target


def cycle_next_colorway(doc: QuiltDocument) -> ColorwayVariation | None:
    """Instant A/B toggle to the next saved colorway in the document."""
    if not doc.colorways:
        return None
    if doc.active_colorway_id is None:
        return apply_colorway(doc, doc.colorways[0].id)
    ids = [cw.id for cw in doc.colorways]
    if doc.active_colorway_id not in ids:
        return apply_colorway(doc, doc.colorways[0].id)
    nxt = ids[(ids.index(doc.active_colorway_id) + 1) % len(ids)]
    return apply_colorway(doc, nxt)


def delete_colorway(doc: QuiltDocument, colorway_id: str) -> bool:
    before = len(doc.colorways)
    doc.colorways = [cw for cw in doc.colorways if cw.id != colorway_id]
    if len(doc.colorways) == before:
        return False
    if doc.active_colorway_id == colorway_id:
        doc.active_colorway_id = doc.colorways[0].id if doc.colorways else None
    return True
