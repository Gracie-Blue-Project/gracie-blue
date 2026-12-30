from __future__ import annotations

import colorsys
import copy
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from PIL import Image

from gracie_blue.models import (
    BorderLayer,
    ColorPalette,
    ColorPaletteEntry,
    ColorwayVariation,
    Fabric,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    QuiltDocument,
    normalize_hex_color,
)
from gracie_blue.operations.color_harmony import (
    _extract_dominant_colors_from_image,
    _rgb_to_hex,
    cielab_distance,
)
from gracie_blue.operations.colorways import save_colorway

PaletteMappingMode = Literal["value_matched", "slot_order", "frequency"]

HARMONY_RULES: tuple[str, ...] = (
    "analogous",
    "complementary",
    "split_complementary",
    "triadic",
    "tetradic",
    "monochromatic",
)

HARMONY_RULE_LABELS: dict[str, str] = {
    "analogous": "Analogous",
    "complementary": "Complementary",
    "split_complementary": "Split-Complementary",
    "triadic": "Triadic",
    "tetradic": "Tetradic",
    "monochromatic": "Monochromatic",
}


@dataclass
class PaletteApplicationResult:
    """Summary of applying a ColorPalette to a document or selection."""

    changed_count: int = 0
    fabric_mapping: dict[str, str] = field(default_factory=dict)
    colorway: ColorwayVariation | None = None


def _luminance(color_hex: str) -> float:
    hx = normalize_hex_color(color_hex).lstrip("#")
    r = int(hx[0:2], 16)
    g = int(hx[2:4], 16)
    b = int(hx[4:6], 16)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _ensure_doc_fabric_key(doc: QuiltDocument, fabric: Fabric) -> str:
    if fabric.source_library_id is not None:
        return doc.ensure_library_fabric(fabric)
    for key, existing in doc.fabrics.items():
        if existing.name == fabric.name and existing.color_hex == fabric.color_hex:
            return key
    return doc.add_fabric(fabric)


def _match_hex_targets_to_fabrics(
    target_hexes: Sequence[str],
    pool: Sequence[Fabric],
    *,
    anchor_fabric: Fabric | None = None,
) -> list[Fabric]:
    candidates = list(pool)
    if not candidates:
        return []
    chosen: list[Fabric] = []
    used_indices: set[int] = set()

    if anchor_fabric is not None:
        for idx, fab in enumerate(candidates):
            if (
                fab.source_library_id is not None
                and fab.source_library_id == anchor_fabric.source_library_id
            ) or (fab.name == anchor_fabric.name and fab.color_hex == anchor_fabric.color_hex):
                used_indices.add(idx)
                break
        chosen.append(anchor_fabric)
        targets = list(target_hexes[1:]) if len(target_hexes) > 1 else []
    else:
        targets = list(target_hexes)

    for target_hex in targets:
        best_idx: int | None = None
        best_dist = float("inf")
        for idx, fab in enumerate(candidates):
            if idx in used_indices:
                continue
            d = cielab_distance(target_hex, fab.color_hex)
            if d < best_dist:
                best_dist = d
                best_idx = idx
        if best_idx is None:
            # Allow reuse if pool is smaller than requested count
            for idx, fab in enumerate(candidates):
                d = cielab_distance(target_hex, fab.color_hex)
                if d < best_dist:
                    best_dist = d
                    best_idx = idx
        if best_idx is not None:
            used_indices.add(best_idx)
            chosen.append(candidates[best_idx])
    return chosen


def _generate_harmony_hexes(base_hex: str, rule: str, count: int) -> list[str]:
    norm = normalize_hex_color(base_hex).lstrip("#")
    r = int(norm[0:2], 16) / 255.0
    g = int(norm[2:4], 16) / 255.0
    b = int(norm[4:6], 16) / 255.0
    h, s, v = colorsys.rgb_to_hsv(r, g, b)

    n = max(2, min(8, int(count)))
    if rule == "complementary":
        hue_offsets = [0.0, 0.5, 0.0, 0.5, 0.05, 0.55, 0.95, 0.45]
    elif rule == "split_complementary":
        hue_offsets = [0.0, 0.42, 0.58, 0.0, 0.42, 0.58, 0.06, 0.50]
    elif rule == "triadic":
        hue_offsets = [0.0, 1.0 / 3.0, 2.0 / 3.0, 0.0, 1.0 / 3.0, 2.0 / 3.0, 0.08, 0.41]
    elif rule == "tetradic":
        hue_offsets = [0.0, 0.25, 0.5, 0.75, 0.0, 0.5, 0.25, 0.75]
    elif rule == "monochromatic":
        hue_offsets = [0.0] * 8
    else:  # analogous
        hue_offsets = [0.0, 0.08, -0.08, 0.16, -0.16, 0.04, -0.04, 0.22]

    val_profile = [v, min(0.95, max(0.75, v + 0.28)), max(0.22, v * 0.45), v, 0.88, 0.34, 0.65, 0.5]
    sat_profile = [s, max(0.08, s * 0.42), min(1.0, s * 1.15), max(0.2, s * 0.8), s * 0.25, s, s, s]

    result: list[str] = [f"#{norm}"]
    for idx in range(1, n):
        hh = (h + hue_offsets[idx % len(hue_offsets)]) % 1.0
        ss = max(0.05, min(1.0, sat_profile[idx % len(sat_profile)]))
        vv = max(0.15, min(0.97, val_profile[idx % len(val_profile)]))
        rr, gg, bb = colorsys.hsv_to_rgb(hh, ss, vv)
        result.append(_rgb_to_hex(round(rr * 255), round(gg * 255), round(bb * 255)))
    return result


def build_palette_from_fabrics(
    name: str,
    fabrics: Sequence[Fabric],
    *,
    source: str = "custom",
    notes: str = "",
    tags: Sequence[str] = (),
) -> ColorPalette:
    """Create an unsaved ColorPalette from an ordered sequence of Fabrics."""
    entries = [
        ColorPaletteEntry(
            fabric_library_id=fab.source_library_id,
            color_hex=fab.color_hex,
            name=fab.name,
        )
        for fab in fabrics
    ]
    return ColorPalette(
        name=name.strip() or "New Palette",
        entries=entries,
        source=source,
        notes=notes,
        tags=list(tags),
    )


def _walk_scope_fabric_keys(
    doc: QuiltDocument,
    *,
    scope: Literal["quilt", "selection"] = "quilt",
    active_layer_id: str | None = None,
    selected_cells: Sequence[str] | None = None,
    selected_freeform_items: Sequence[tuple[str, str, str]] | None = None,
    replacement: dict[str, str] | None = None,
) -> tuple[Counter[str], list[str], int]:
    """Collect fabric key counts/order in scope, or apply replacement mapping."""
    counts: Counter[str] = Counter()
    order: list[str] = []
    changed = 0

    def _visit(key: str | None) -> str | None:
        nonlocal changed
        if not key:
            return key
        counts[key] += 1
        if key not in order:
            order.append(key)
        if replacement is not None and key in replacement and replacement[key] != key:
            changed += 1
            return replacement[key]
        return key

    def _visit_slot_map(mapping: dict[int, str]) -> None:
        for slot in list(mapping.keys()):
            new_val = _visit(mapping[slot])
            if new_val is not None:
                mapping[slot] = new_val

    def _visit_str_map(mapping: dict[str, str]) -> None:
        for k in list(mapping.keys()):
            new_val = _visit(mapping[k])
            if new_val is not None:
                mapping[k] = new_val

    sel_cells = set(selected_cells or ())
    sel_ff = set(selected_freeform_items or ())

    for layer in doc.layers:
        if isinstance(layer, GridLayer):
            for ck, cell in layer.cells.items():
                if scope == "selection" and (layer.id != active_layer_id or ck not in sel_cells):
                    continue
                _visit_slot_map(cell.slot_fabrics)
                _visit_slot_map(cell.patch_overrides)
            for fb in layer.modular_blocks:
                if scope == "selection" and (layer.id, "modular", fb.id) not in sel_ff:
                    continue
                _visit_slot_map(fb.slot_fabrics)
                _visit_slot_map(fb.patch_overrides)
            if scope == "quilt":
                layer.grid_spec.sashing_fabric_id = _visit(layer.grid_spec.sashing_fabric_id)
                layer.grid_spec.sashing_cornerstone_fabric_id = _visit(
                    layer.grid_spec.sashing_cornerstone_fabric_id
                )
        elif isinstance(layer, BorderLayer) and scope == "quilt":
            bs = layer.border_spec
            _visit_str_map(bs.edge_fabrics)
            _visit_str_map(bs.cornerstone_fabrics)
            _visit_slot_map(bs.pieced_slot_fabrics)
            _visit_str_map(bs.pieced_patch_overrides)
        elif isinstance(layer, FreeformLayer):
            for poly in layer.polygons:
                if scope == "selection" and (layer.id, "polygon", poly.id) not in sel_ff:
                    continue
                poly.fabric_id = _visit(poly.fabric_id)
            for fb in layer.blocks:
                if scope == "selection" and (layer.id, "block", fb.id) not in sel_ff:
                    continue
                _visit_slot_map(fb.slot_fabrics)
                _visit_slot_map(fb.patch_overrides)
        elif isinstance(layer, FPPLayer) and scope == "quilt":
            for sec in layer.sections:
                for piece in sec.pieces:
                    piece.fabric_id = _visit(piece.fabric_id)
    if (
        scope == "quilt"
        and doc.canvas_background.mode == "fabric"
        and doc.canvas_background.fabric_id
    ):
        doc.canvas_background.fabric_id = _visit(doc.canvas_background.fabric_id)

    return counts, order, changed


def build_palette_from_document(
    doc: QuiltDocument,
    *,
    name: str | None = None,
) -> ColorPalette:
    """Extract active fabrics used in a QuiltDocument ordered by usage frequency."""
    counts, order, _ = _walk_scope_fabric_keys(doc, scope="quilt")
    ranked_keys = [k for k, _ in counts.most_common()]
    for k in order:
        if k not in ranked_keys:
            ranked_keys.append(k)
    if not ranked_keys:
        ranked_keys = list(doc.fabrics.keys())

    fabrics = [doc.fabrics[k] for k in ranked_keys if k in doc.fabrics]
    pal_name = (name or "").strip() or f"{doc.name} Palette"
    return build_palette_from_fabrics(
        pal_name,
        fabrics,
        source="quilt",
        notes=f"Extracted from quilt '{doc.name}'.",
    )


def build_palette_from_stash(
    library_fabrics: Sequence[Fabric],
    stash_ids: set[int],
    *,
    name: str = "Stash Palette",
    max_colors: int = 6,
    rule: str = "analogous",
) -> ColorPalette:
    """Build a coordinated palette strictly from fabrics owned in stash."""
    stash_pool = [
        f
        for f in library_fabrics
        if f.source_library_id is not None and f.source_library_id in stash_ids
    ]
    if not stash_pool:
        stash_pool = list(library_fabrics)
    if not stash_pool:
        return ColorPalette(name=name, source="stash")

    anchor = stash_pool[0]
    target_hexes = _generate_harmony_hexes(anchor.color_hex, rule, max_colors)
    matched = _match_hex_targets_to_fabrics(target_hexes, stash_pool, anchor_fabric=anchor)
    return build_palette_from_fabrics(
        name,
        matched,
        source="stash",
        notes=f"Curated from personal stash ({HARMONY_RULE_LABELS.get(rule, rule)}).",
    )


def build_palette_from_harmony(
    base_fabric: Fabric,
    library_fabrics: Sequence[Fabric],
    *,
    rule: str = "analogous",
    count: int = 5,
    stash_ids: set[int] | None = None,
    name: str | None = None,
) -> ColorPalette:
    """Generate a coordinated ColorPalette around a seed fabric using a color harmony rule."""
    pool = list(library_fabrics)
    if stash_ids:
        stash_only = [f for f in pool if f.source_library_id in stash_ids]
        if len(stash_only) >= 2:
            pool = stash_only
    target_hexes = _generate_harmony_hexes(base_fabric.color_hex, rule, count)
    matched = _match_hex_targets_to_fabrics(target_hexes, pool, anchor_fabric=base_fabric)
    rule_lbl = HARMONY_RULE_LABELS.get(rule, rule.replace("_", " ").title())
    pal_name = (name or "").strip() or f"{base_fabric.name} ({rule_lbl})"
    return build_palette_from_fabrics(
        pal_name,
        matched,
        source="harmony",
        notes=f"Generated with {rule_lbl} harmony from {base_fabric.name}.",
    )


def build_palette_from_image(
    image_path: str | Path,
    library_fabrics: Sequence[Fabric],
    *,
    count: int = 5,
    stash_ids: set[int] | None = None,
    name: str | None = None,
) -> ColorPalette:
    """Extract dominant colors from an image file and match them to library fabrics."""
    path = Path(image_path)
    with Image.open(path) as img:
        extracted = _extract_dominant_colors_from_image(img, num_colors=count)
    pool = list(library_fabrics)
    if stash_ids:
        stash_only = [f for f in pool if f.source_library_id in stash_ids]
        if len(stash_only) >= 2:
            pool = stash_only
    target_hexes = [c.color_hex for c in extracted]
    matched = _match_hex_targets_to_fabrics(target_hexes, pool)
    pal_name = (name or "").strip() or f"{path.stem} Palette"
    return build_palette_from_fabrics(
        pal_name,
        matched,
        source="photo",
        notes=f"Extracted from image '{path.name}'.",
    )


def apply_palette_to_document(
    doc: QuiltDocument,
    palette_fabrics: Sequence[Fabric],
    *,
    scope: Literal["quilt", "selection"] = "quilt",
    mapping_mode: PaletteMappingMode = "value_matched",
    active_layer_id: str | None = None,
    selected_cells: Sequence[str] | None = None,
    selected_freeform_items: Sequence[tuple[str, str, str]] | None = None,
    save_as_colorway_name: str | None = None,
) -> PaletteApplicationResult:
    """Map and apply a palette of fabrics across the whole quilt or current selection."""
    if not palette_fabrics:
        return PaletteApplicationResult()

    if save_as_colorway_name and scope == "quilt" and not doc.colorways:
        save_colorway(doc, "Original")

    palette_keys: list[str] = []
    for fab in palette_fabrics:
        key = _ensure_doc_fabric_key(doc, fab)
        if key not in palette_keys:
            palette_keys.append(key)
    if not palette_keys:
        return PaletteApplicationResult()

    counts, order, _ = _walk_scope_fabric_keys(
        doc,
        scope=scope,
        active_layer_id=active_layer_id,
        selected_cells=selected_cells,
        selected_freeform_items=selected_freeform_items,
    )
    if not order:
        return PaletteApplicationResult()

    if mapping_mode == "frequency":
        existing_sorted = [k for k, _ in counts.most_common()]
        target_ordered = list(palette_keys)
    elif mapping_mode == "slot_order":
        existing_sorted = list(order)
        target_ordered = list(palette_keys)
    else:
        # "value_matched": preserve light / medium / dark contrast hierarchy
        existing_sorted = sorted(
            order,
            key=lambda k: _luminance(
                doc.fabrics[k].color_hex if k in doc.fabrics else "#808080"
            ),
        )
        target_ordered = sorted(
            palette_keys,
            key=lambda k: _luminance(
                doc.fabrics[k].color_hex if k in doc.fabrics else "#808080"
            ),
        )

    mapping: dict[str, str] = {}
    n_existing = len(existing_sorted)
    n_target = len(target_ordered)
    for idx, old_key in enumerate(existing_sorted):
        if mapping_mode == "value_matched" and n_existing > 1 and n_target > 1:
            t_idx = round(idx * (n_target - 1) / (n_existing - 1))
        else:
            t_idx = idx % n_target
        mapping[old_key] = target_ordered[t_idx]

    _, _, changed = _walk_scope_fabric_keys(
        doc,
        scope=scope,
        active_layer_id=active_layer_id,
        selected_cells=selected_cells,
        selected_freeform_items=selected_freeform_items,
        replacement=mapping,
    )

    created_cw: ColorwayVariation | None = None
    if save_as_colorway_name and scope == "quilt":
        created_cw = save_colorway(doc, save_as_colorway_name)

    return PaletteApplicationResult(
        changed_count=changed,
        fabric_mapping=mapping,
        colorway=created_cw,
    )


def create_colorway_from_palette(
    doc: QuiltDocument,
    palette: ColorPalette,
    palette_fabrics: Sequence[Fabric],
    *,
    mapping_mode: PaletteMappingMode = "value_matched",
    colorway_name: str | None = None,
    apply_immediately: bool = False,
) -> ColorwayVariation:
    """Create a saved ColorwayVariation from a ColorPalette without altering geometry."""
    desired_name = (colorway_name or "").strip() or palette.name
    existing_names = {cw.name for cw in doc.colorways}
    if desired_name in existing_names:
        idx = 2
        while f"{desired_name} ({idx})" in existing_names:
            idx += 1
        desired_name = f"{desired_name} ({idx})"

    if apply_immediately:
        res = apply_palette_to_document(
            doc,
            palette_fabrics,
            scope="quilt",
            mapping_mode=mapping_mode,
            save_as_colorway_name=desired_name,
        )
        assert res.colorway is not None
        return res.colorway

    if not doc.colorways:
        save_colorway(doc, "Original")

    scratch = copy.deepcopy(doc)
    res = apply_palette_to_document(
        scratch,
        palette_fabrics,
        scope="quilt",
        mapping_mode=mapping_mode,
        save_as_colorway_name=desired_name,
    )
    cw = res.colorway
    assert cw is not None
    # Give cw an ID unique to the live document
    taken_ids = {c.id for c in doc.colorways}
    idx = len(doc.colorways) + 1
    while f"cw_{idx}" in taken_ids:
        idx += 1
    cw.id = f"cw_{idx}"
    for fkey, fab in cw.fabrics.items():
        if fkey not in doc.fabrics:
            doc.fabrics[fkey] = copy.deepcopy(fab)
    doc.colorways.append(cw)
    return cw
