"""Layer relationships, layer grouping operations, and non-blocking overlap detection."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass

from gracie_blue.geometry.borders import sync_document_layout
from gracie_blue.geometry.grid import grid_bounds_in
from gracie_blue.models import (
    BackgroundLayer,
    BorderLayer,
    BorderSpec,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Layer,
    LayerGroup,
    QuiltDocument,
    RectBounds,
    ReferenceLayer,
)


@dataclass(frozen=True)
class LayerOverlapWarning:
    """Non-blocking diagnostic describing an overlap between two visible pieced layers."""

    layer_a_id: str
    layer_b_id: str
    layer_a_name: str
    layer_b_name: str
    overlap_rect_in: RectBounds
    overlap_area_sq_in: float
    message: str


def _border_strip_rects(spec: BorderSpec) -> list[RectBounds]:
    """Decompose a BorderSpec's hollow frame into 4 non-overlapping strip rectangles."""
    inner = spec.inner_bounds_in
    w = spec.widths_in
    outer_x = inner.x - w.left
    outer_y = inner.y - w.top
    outer_w = inner.width + w.left + w.right
    strips: list[RectBounds] = []
    if w.top > 1e-6 and outer_w > 1e-6:
        strips.append(RectBounds(x=outer_x, y=outer_y, width=outer_w, height=w.top))
    if w.bottom > 1e-6 and outer_w > 1e-6:
        strips.append(
            RectBounds(x=outer_x, y=inner.y + inner.height, width=outer_w, height=w.bottom)
        )
    if w.left > 1e-6 and inner.height > 1e-6:
        strips.append(RectBounds(x=outer_x, y=inner.y, width=w.left, height=inner.height))
    if w.right > 1e-6 and inner.height > 1e-6:
        strips.append(
            RectBounds(x=inner.x + inner.width, y=inner.y, width=w.right, height=inner.height)
        )
    return strips


def _layer_occupied_rects(layer: Layer, canvas_bounds: RectBounds) -> list[RectBounds]:
    """Return occupied rectangles (in quilt inches) for pieced layers."""
    if not layer.visible:
        return []
    if isinstance(layer, (BackgroundLayer, ReferenceLayer, FreeformLayer)):
        return []
    if isinstance(layer, GridLayer):
        if layer.grid_spec.grid_type == "modular" and layer.modular_blocks:
            rects: list[RectBounds] = []
            for fb in layer.modular_blocks:
                pts = fb.cell_polygon()
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                rw = max(0.0, max(xs) - min(xs))
                rh = max(0.0, max(ys) - min(ys))
                if rw > 1e-6 and rh > 1e-6:
                    rects.append(RectBounds(x=min(xs), y=min(ys), width=rw, height=rh))
            return rects
        gb = grid_bounds_in(layer.grid_spec, canvas_bounds=canvas_bounds)
        return [gb] if gb.width > 1e-6 and gb.height > 1e-6 else []
    if isinstance(layer, BorderLayer):
        return _border_strip_rects(layer.border_spec)
    if isinstance(layer, FPPLayer):
        return [
            RectBounds(x=s.x_in, y=s.y_in, width=s.width_in, height=s.height_in)
            for s in layer.sections
            if s.width_in > 1e-6 and s.height_in > 1e-6
        ]
    return []


def detect_layer_overlaps(
    doc: QuiltDocument,
    *,
    min_area_sq_in: float = 0.25,
) -> list[LayerOverlapWarning]:
    """Detect non-trivial overlaps between visible pieced layers (Grid, Border, FPP)."""
    canvas_bounds = RectBounds(x=0.0, y=0.0, width=doc.width_in, height=doc.height_in)
    occupied: list[tuple[Layer, list[RectBounds]]] = []
    for layer in doc.layers:
        rects = _layer_occupied_rects(layer, canvas_bounds)
        if rects:
            occupied.append((layer, rects))

    warnings: list[LayerOverlapWarning] = []
    tol = 1e-3
    for i in range(len(occupied)):
        layer_a, rects_a = occupied[i]
        for j in range(i + 1, len(occupied)):
            layer_b, rects_b = occupied[j]
            total_area = 0.0
            min_x = float("inf")
            min_y = float("inf")
            max_x = float("-inf")
            max_y = float("-inf")
            for ra in rects_a:
                ax0, ay0 = ra.x, ra.y
                ax1, ay1 = ra.x + ra.width, ra.y + ra.height
                for rb in rects_b:
                    ix0 = max(ax0, rb.x)
                    iy0 = max(ay0, rb.y)
                    ix1 = min(ax1, rb.x + rb.width)
                    iy1 = min(ay1, rb.y + rb.height)
                    iw = ix1 - ix0
                    ih = iy1 - iy0
                    if iw > tol and ih > tol:
                        total_area += iw * ih
                        min_x = min(min_x, ix0)
                        min_y = min(min_y, iy0)
                        max_x = max(max_x, ix1)
                        max_y = max(max_y, iy1)
            if total_area >= min_area_sq_in and max_x > min_x and max_y > min_y:
                warnings.append(
                    LayerOverlapWarning(
                        layer_a_id=layer_a.id,
                        layer_b_id=layer_b.id,
                        layer_a_name=layer_a.name,
                        layer_b_name=layer_b.name,
                        overlap_rect_in=RectBounds(
                            x=min_x,
                            y=min_y,
                            width=max_x - min_x,
                            height=max_y - min_y,
                        ),
                        overlap_area_sq_in=round(total_area, 2),
                        message=(
                            f'"{layer_a.name}" overlaps "{layer_b.name}" ({total_area:.1f} sq in)'
                        ),
                    )
                )
    return warnings


# ----------------------------------------------------------------------
# Layer Grouping Lifecycle & Operations
# ----------------------------------------------------------------------


def prune_empty_groups(doc: QuiltDocument) -> None:
    """Remove empty LayerGroups and clear stale group_id references on layers."""
    valid_group_ids = {grp.id for grp in doc.layer_groups}
    for layer in doc.layers:
        if layer.group_id is not None and layer.group_id not in valid_group_ids:
            layer.group_id = None
    used_gids = {layer.group_id for layer in doc.layers if layer.group_id is not None}
    doc.layer_groups = [grp for grp in doc.layer_groups if grp.id in used_gids]


def _gather_group_contiguously(doc: QuiltDocument, group_id: str) -> None:
    """Gather all members of ``group_id`` into one contiguous slice at their topmost z-index."""
    member_indices = [i for i, ly in enumerate(doc.layers) if ly.group_id == group_id]
    if len(member_indices) <= 1:
        return
    top_idx = member_indices[-1]
    members = [ly for ly in doc.layers if ly.group_id == group_id]
    before = [ly for i, ly in enumerate(doc.layers) if i <= top_idx and ly.group_id != group_id]
    after = [ly for i, ly in enumerate(doc.layers) if i > top_idx and ly.group_id != group_id]
    doc.layers = before + members + after


def create_layer_group(
    doc: QuiltDocument,
    layer_ids: Sequence[str],
    *,
    name: str | None = None,
    color_hex: str | None = None,
) -> LayerGroup:
    """Group ``layer_ids`` into a new LayerGroup gathered contiguously in the layer stack."""
    wanted = set(layer_ids)
    members = [layer for layer in doc.layers if layer.id in wanted]
    if not members:
        raise ValueError("Cannot create a LayerGroup with no valid layers.")

    existing_gids = {grp.id for grp in doc.layer_groups}
    idx = len(doc.layer_groups) + 1
    while f"grp_{idx}" in existing_gids:
        idx += 1
    gid = f"grp_{idx}"

    cleaned_name = (name or "").strip()
    if not cleaned_name:
        existing_names = {grp.name for grp in doc.layer_groups}
        n_idx = idx
        cleaned_name = f"Group {n_idx}"
        while cleaned_name in existing_names:
            n_idx += 1
            cleaned_name = f"Group {n_idx}"

    group = LayerGroup(id=gid, name=cleaned_name, collapsed=False, color_hex=color_hex)
    for layer in members:
        layer.group_id = group.id
    doc.layer_groups.append(group)
    _gather_group_contiguously(doc, group.id)
    prune_empty_groups(doc)
    sync_document_layout(doc)
    return group


def ungroup_layers(doc: QuiltDocument, group_id: str) -> bool:
    """Dissolve ``group_id`` while leaving its layers in place."""
    had_group = any(grp.id == group_id for grp in doc.layer_groups)
    changed = False
    for layer in doc.layers:
        if layer.group_id == group_id:
            layer.group_id = None
            changed = True
    doc.layer_groups = [grp for grp in doc.layer_groups if grp.id != group_id]
    return had_group or changed


def add_layer_to_group(doc: QuiltDocument, layer_id: str, group_id: str) -> bool:
    """Add an existing layer to an existing LayerGroup."""
    doc.get_group(group_id)
    layer = doc.get_layer(layer_id)
    if layer.group_id == group_id:
        return False
    layer.group_id = group_id
    _gather_group_contiguously(doc, group_id)
    prune_empty_groups(doc)
    sync_document_layout(doc)
    return True


def remove_layer_from_group(doc: QuiltDocument, layer_id: str) -> bool:
    """Detach ``layer_id`` from its current LayerGroup."""
    layer = doc.get_layer(layer_id)
    if layer.group_id is None:
        return False
    layer.group_id = None
    prune_empty_groups(doc)
    return True


def rename_layer_group(doc: QuiltDocument, group_id: str, new_name: str) -> bool:
    """Rename ``group_id`` if ``new_name`` is non-empty and changed."""
    cleaned = new_name.strip()
    if not cleaned:
        return False
    grp = doc.get_group(group_id)
    if grp.name == cleaned:
        return False
    grp.name = cleaned
    return True


def set_group_visible(doc: QuiltDocument, group_id: str, visible: bool) -> bool:
    """Set visibility for every layer in ``group_id``."""
    doc.get_group(group_id)
    changed = False
    for layer in doc.layers:
        if layer.group_id == group_id and layer.visible != bool(visible):
            layer.visible = bool(visible)
            changed = True
    return changed


def set_group_locked(doc: QuiltDocument, group_id: str, locked: bool) -> bool:
    """Set lock state for every layer in ``group_id``."""
    doc.get_group(group_id)
    changed = False
    for layer in doc.layers:
        if layer.group_id == group_id and layer.locked != bool(locked):
            layer.locked = bool(locked)
            changed = True
    return changed


def move_layer_group_in_stack(doc: QuiltDocument, group_id: str, delta: int) -> bool:
    """Move a LayerGroup up (``delta > 0``) or down (``delta < 0``) in z-order as a unit."""
    doc.get_group(group_id)
    if delta == 0:
        return False
    _gather_group_contiguously(doc, group_id)
    indices = [i for i, ly in enumerate(doc.layers) if ly.group_id == group_id]
    if not indices:
        return False
    start, end = indices[0], indices[-1]
    group_slice = doc.layers[start : end + 1]
    rest = doc.layers[:start] + doc.layers[end + 1 :]

    if delta > 0:
        if end >= len(doc.layers) - 1:
            return False
        insert_pos = start
        steps = delta
        while steps > 0 and insert_pos < len(rest):
            neighbor_gid = rest[insert_pos].group_id
            if neighbor_gid is not None:
                while insert_pos < len(rest) and rest[insert_pos].group_id == neighbor_gid:
                    insert_pos += 1
            else:
                insert_pos += 1
            steps -= 1
    else:
        if start <= 0:
            return False
        insert_pos = start
        steps = -delta
        while steps > 0 and insert_pos > 0:
            neighbor_gid = rest[insert_pos - 1].group_id
            if neighbor_gid is not None:
                while insert_pos > 0 and rest[insert_pos - 1].group_id == neighbor_gid:
                    insert_pos -= 1
            else:
                insert_pos -= 1
            steps -= 1

    new_layers = rest[:insert_pos] + group_slice + rest[insert_pos:]
    if [ly.id for ly in new_layers] == [ly.id for ly in doc.layers]:
        return False
    doc.layers = new_layers
    sync_document_layout(doc)
    return True


def translate_layer_group(
    doc: QuiltDocument,
    group_id: str,
    dx_in: float,
    dy_in: float,
) -> bool:
    """Spatially translate every member layer of ``group_id`` by ``(dx_in, dy_in)`` inches."""
    doc.get_group(group_id)
    members = doc.group_layers(group_id)
    if not members or (abs(dx_in) <= 1e-9 and abs(dy_in) <= 1e-9):
        return False

    member_ids = {m.id for m in members}
    canvas_bounds = RectBounds(x=0.0, y=0.0, width=doc.width_in, height=doc.height_in)

    for layer in members:
        if isinstance(layer, GridLayer):
            if layer.grid_spec.fit_to_canvas:
                gb = grid_bounds_in(layer.grid_spec, canvas_bounds=canvas_bounds)
                if layer.grid_spec.grid_type != "square":
                    if layer.grid_spec.clip_width_in is None:
                        layer.grid_spec.clip_width_in = gb.width
                    if layer.grid_spec.clip_height_in is None:
                        layer.grid_spec.clip_height_in = gb.height
                layer.grid_spec.fit_to_canvas = False
            layer.grid_spec.origin_x_in += dx_in
            layer.grid_spec.origin_y_in += dy_in
            for fb in layer.modular_blocks:
                fb.x_in += dx_in
                fb.y_in += dy_in
        elif isinstance(layer, BorderLayer):
            if layer.border_spec.target_layer_id in member_ids:
                # Target grid is inside this group; sync_document_layout keeps it aligned
                continue
            layer.border_spec.fit_to_canvas = False
            layer.border_spec.inner_bounds_in.x += dx_in
            layer.border_spec.inner_bounds_in.y += dy_in
        elif isinstance(layer, FPPLayer):
            for sec in layer.sections:
                sec.x_in += dx_in
                sec.y_in += dy_in
        elif isinstance(layer, FreeformLayer):
            for poly in layer.polygons:
                poly.x_in += dx_in
                poly.y_in += dy_in
            for fb in layer.blocks:
                fb.x_in += dx_in
                fb.y_in += dy_in
        elif isinstance(layer, ReferenceLayer):
            layer.x_in += dx_in
            layer.y_in += dy_in
        elif isinstance(layer, BackgroundLayer):
            if layer.fit_to_canvas:
                layer.width_in = doc.width_in
                layer.height_in = doc.height_in
                layer.fit_to_canvas = False
            layer.x_in += dx_in
            layer.y_in += dy_in

    sync_document_layout(doc)
    return True


def duplicate_layer_group(
    doc: QuiltDocument,
    group_id: str,
) -> tuple[LayerGroup, list[Layer]] | None:
    """Duplicate a LayerGroup and all its member layers directly above the source group."""
    src_grp = doc.get_group(group_id)
    members = doc.group_layers(group_id)
    if not members:
        return None

    existing_gids = {grp.id for grp in doc.layer_groups}
    g_idx = len(doc.layer_groups) + 1
    while f"grp_{g_idx}" in existing_gids:
        g_idx += 1
    new_gid = f"grp_{g_idx}"

    existing_gnames = {grp.name for grp in doc.layer_groups}
    g_base = f"{src_grp.name} Copy"
    new_gname = g_base
    cnum = 2
    while new_gname in existing_gnames:
        new_gname = f"{g_base} {cnum}"
        cnum += 1

    new_group = LayerGroup(
        id=new_gid,
        name=new_gname,
        collapsed=src_grp.collapsed,
        color_hex=src_grp.color_hex,
    )

    prefix_map = {
        "background": "bg",
        "grid": "layer",
        "border": "border",
        "freeform": "freeform",
        "reference": "ref",
        "fpp": "fpp",
    }
    existing_ids = {ly.id for ly in doc.layers}
    existing_names = {ly.name for ly in doc.layers}
    id_map: dict[str, str] = {}
    cloned_layers: list[Layer] = []

    for src in members:
        cloned = copy.deepcopy(src)
        prefix = prefix_map.get(src.type, "layer")
        n = len(existing_ids) + 1
        while f"{prefix}_{n}" in existing_ids:
            n += 1
        new_lid = f"{prefix}_{n}"
        existing_ids.add(new_lid)
        id_map[src.id] = new_lid
        cloned.id = new_lid

        l_base = f"{src.name} Copy"
        l_name = l_base
        lnum = 2
        while l_name in existing_names:
            l_name = f"{l_base} {lnum}"
            lnum += 1
        existing_names.add(l_name)
        cloned.name = l_name
        cloned.group_id = new_group.id
        cloned_layers.append(cloned)

    # Remap intra-group grid-bound border targets to cloned grids
    for cloned in cloned_layers:
        if isinstance(cloned, BorderLayer):
            tid = cloned.border_spec.target_layer_id
            if tid is not None and tid in id_map:
                cloned.border_spec.target_layer_id = id_map[tid]

    top_idx = max(i for i, ly in enumerate(doc.layers) if ly.group_id == group_id)
    doc.layers = doc.layers[: top_idx + 1] + cloned_layers + doc.layers[top_idx + 1 :]
    doc.layer_groups.append(new_group)
    sync_document_layout(doc)
    return (new_group, cloned_layers)
