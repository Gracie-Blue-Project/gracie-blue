from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from gracie_blue.geometry.grid import create_grid_geometry, is_modular_grid
from gracie_blue.models import (
    Block,
    Fabric,
    FloatingBlock,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    Layer,
    QuiltDocument,
    RectBounds,
)

AlignMode = Literal["left", "center_x", "right", "top", "center_y", "bottom"]
DistributeAxis = Literal["horizontal", "vertical"]
FillRunDirection = Literal["horizontal", "vertical"]

_EPS = 1e-4


@dataclass
class CanvasItemClipboard:
    """Clipboard payload holding copied Modular blocks and/or Freeform items."""

    blocks: list[FloatingBlock] = field(default_factory=list)
    polygons: list[FreeformPolygon] = field(default_factory=list)
    referenced_blocks: dict[str, Block] = field(default_factory=dict)
    referenced_fabrics: dict[str, Fabric] = field(default_factory=dict)
    bounds_in: RectBounds = field(default_factory=lambda: RectBounds(0.0, 0.0, 12.0, 12.0))
    paste_count: int = 0

    @property
    def item_count(self) -> int:
        return len(self.blocks) + len(self.polygons)


def _floating_block_rect(fb: FloatingBlock) -> RectBounds:
    fw, fh = fb.footprint_size_in()
    return RectBounds(fb.x_in - fw * 0.5, fb.y_in - fh * 0.5, fw, fh)


def _polygon_rect(poly: FreeformPolygon) -> RectBounds:
    pts = poly.world_points()
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return RectBounds(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _rects_overlap(a: RectBounds, b: RectBounds, tol: float = 1e-2) -> bool:
    return (
        (a.x + a.width) > (b.x + tol)
        and (b.x + b.width) > (a.x + tol)
        and (a.y + a.height) > (b.y + tol)
        and (b.y + b.height) > (a.y + tol)
    )


def _next_unique_id(taken: set[str], prefix: str) -> str:
    idx = len(taken) + 1
    while f"{prefix}_{idx}" in taken:
        idx += 1
    new_id = f"{prefix}_{idx}"
    taken.add(new_id)
    return new_id


def item_bounds_in(layer: Layer, kind: str, item_id: str) -> RectBounds | None:
    """Return the axis-aligned world bounds of a Modular block or Freeform item."""
    if kind == "block":
        if isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type):
            try:
                return _floating_block_rect(layer.get_modular_block(item_id))
            except KeyError:
                return None
        if isinstance(layer, FreeformLayer):
            try:
                return _floating_block_rect(layer.get_block(item_id))
            except KeyError:
                return None
    elif kind == "polygon" and isinstance(layer, FreeformLayer):
        try:
            return _polygon_rect(layer.get_polygon(item_id))
        except KeyError:
            return None
    return None


def selection_bounds_in(
    layer: Layer,
    selection: Sequence[tuple[str, str]],
) -> RectBounds | None:
    """Return the combined bounding rectangle of selected ``(kind, item_id)`` items."""
    rects = [
        r
        for kind, item_id in selection
        if (r := item_bounds_in(layer, kind, item_id)) is not None
    ]
    if not rects:
        return None
    min_x = min(r.x for r in rects)
    min_y = min(r.y for r in rects)
    max_x = max(r.x + r.width for r in rects)
    max_y = max(r.y + r.height for r in rects)
    return RectBounds(min_x, min_y, max_x - min_x, max_y - min_y)


def copy_canvas_items(
    doc: QuiltDocument,
    layer: Layer,
    selection: Sequence[tuple[str, str]],
) -> CanvasItemClipboard | None:
    """Copy one or more selected Modular blocks and/or Freeform items to a clipboard."""
    blocks: list[FloatingBlock] = []
    polygons: list[FreeformPolygon] = []
    ref_blocks: dict[str, Block] = {}
    ref_fabrics: dict[str, Fabric] = {}

    def _capture_fab(fab_id: str | None) -> None:
        if fab_id and fab_id in doc.fabrics and fab_id not in ref_fabrics:
            ref_fabrics[fab_id] = copy.deepcopy(doc.fabrics[fab_id])

    for kind, item_id in selection:
        if kind == "block":
            fb: FloatingBlock | None = None
            if isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type):
                try:
                    fb = layer.get_modular_block(item_id)
                except KeyError:
                    fb = None
            elif isinstance(layer, FreeformLayer):
                try:
                    fb = layer.get_block(item_id)
                except KeyError:
                    fb = None
            if fb is None:
                continue
            blocks.append(copy.deepcopy(fb))
            if fb.block_key in doc.blocks and fb.block_key not in ref_blocks:
                ref_blocks[fb.block_key] = copy.deepcopy(doc.blocks[fb.block_key])
            for fid in fb.slot_fabrics.values():
                _capture_fab(fid)
            for fid in fb.patch_overrides.values():
                _capture_fab(fid)
        elif kind == "polygon" and isinstance(layer, FreeformLayer):
            try:
                poly = layer.get_polygon(item_id)
            except KeyError:
                continue
            polygons.append(copy.deepcopy(poly))
            _capture_fab(poly.fabric_id)

    if not blocks and not polygons:
        return None

    bounds = selection_bounds_in(layer, selection)
    if bounds is None:
        bounds = RectBounds(0.0, 0.0, 12.0, 12.0)

    return CanvasItemClipboard(
        blocks=blocks,
        polygons=polygons,
        referenced_blocks=ref_blocks,
        referenced_fabrics=ref_fabrics,
        bounds_in=bounds,
        paste_count=0,
    )


def paste_canvas_items(
    doc: QuiltDocument,
    target_layer: Layer,
    clipboard: CanvasItemClipboard,
    *,
    offset_in: tuple[float, float] | None = None,
    snap_flush: bool = True,
) -> list[tuple[str, str]]:
    """Paste copied Modular blocks and/or Freeform items onto ``target_layer``.

    When ``offset_in`` is None and ``snap_flush`` is True, pastes seam-flush beside the
    copied cluster (marching right, wrapping to the next row down when reaching the canvas
    edge, or falling back to a ``(+1", +1")`` nudge if already near the bottom-right).
    """
    is_mod = isinstance(target_layer, GridLayer) and is_modular_grid(
        target_layer.grid_spec.grid_type
    )
    is_ff = isinstance(target_layer, FreeformLayer)
    if not (is_mod or is_ff) or target_layer.locked:
        return []

    # Ensure referenced blocks & fabrics exist in the target document
    for bkey, blk in clipboard.referenced_blocks.items():
        if bkey not in doc.blocks:
            doc.blocks[bkey] = copy.deepcopy(blk)
    for fkey, fab in clipboard.referenced_fabrics.items():
        if fkey not in doc.fabrics:
            doc.fabrics[fkey] = copy.deepcopy(fab)

    step_n = clipboard.paste_count + 1
    if offset_in is not None:
        dx, dy = float(offset_in[0]), float(offset_in[1])
    elif snap_flush and clipboard.bounds_in.width > 0.25 and clipboard.bounds_in.height > 0.25:
        bw = clipboard.bounds_in.width
        bh = clipboard.bounds_in.height
        cand_x = clipboard.bounds_in.x + bw * step_n
        if cand_x + bw <= doc.width_in + 0.05:
            dx, dy = bw * step_n, 0.0
        else:
            # Wrap to flush row(s) below the original cluster
            cols_per_row = max(1, int((doc.width_in + 0.05) // max(0.5, bw)))
            row_idx = step_n // cols_per_row
            col_idx = step_n % cols_per_row
            target_x = col_idx * bw
            target_y = clipboard.bounds_in.y + bh * max(1, row_idx)
            if target_y + bh <= doc.height_in + 0.05:
                dx = target_x - clipboard.bounds_in.x
                dy = target_y - clipboard.bounds_in.y
            else:
                dx = 1.0 * step_n
                dy = 1.0 * step_n
    else:
        dx = 1.0 * step_n
        dy = 1.0 * step_n

    created: list[tuple[str, str]] = []

    if is_mod:
        assert isinstance(target_layer, GridLayer)
        taken_b = {b.id for b in target_layer.modular_blocks}
        for orig_b in clipboard.blocks:
            new_b = copy.deepcopy(orig_b)
            new_b.id = _next_unique_id(taken_b, "mblk")
            new_b.x_in = orig_b.x_in + dx
            new_b.y_in = orig_b.y_in + dy
            target_layer.modular_blocks.append(new_b)
            created.append(("block", new_b.id))
    elif is_ff:
        assert isinstance(target_layer, FreeformLayer)
        taken_p = {p.id for p in target_layer.polygons}
        for orig_p in clipboard.polygons:
            new_p = copy.deepcopy(orig_p)
            new_p.id = _next_unique_id(taken_p, "poly")
            new_p.x_in = orig_p.x_in + dx
            new_p.y_in = orig_p.y_in + dy
            target_layer.polygons.append(new_p)
            created.append(("polygon", new_p.id))
        taken_b = {b.id for b in target_layer.blocks}
        for orig_b in clipboard.blocks:
            new_b = copy.deepcopy(orig_b)
            new_b.id = _next_unique_id(taken_b, "fblk")
            new_b.x_in = orig_b.x_in + dx
            new_b.y_in = orig_b.y_in + dy
            target_layer.blocks.append(new_b)
            created.append(("block", new_b.id))

    if created:
        clipboard.paste_count = step_n
    return created


def fill_modular_quilt(
    doc: QuiltDocument,
    layer: GridLayer,
    block_key: str,
    slot_fabrics: dict[int, str],
    *,
    width_in: float,
    height_in: float,
    rotation_deg: float = 0.0,
    flip_h: bool = False,
    flip_v: bool = False,
    brick_offset: bool = False,
    alternating_rotate: bool = False,
    gutter_in: float = 0.0,
    skip_occupied: bool = True,
    secondary_block_key: str | None = None,
    secondary_slot_fabrics: dict[int, str] | None = None,
    region: RectBounds | None = None,
) -> list[FloatingBlock]:
    """Tile a Modular GridLayer (or sub-region) cleanly with blocks at ``width_in x height_in``."""
    if not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
        return []
    bw = max(0.5, float(width_in))
    bh = max(0.5, float(height_in))
    gap = max(0.0, float(gutter_in))
    rot_odd = round(rotation_deg / 90.0) % 2 == 1
    fw, fh = (bh, bw) if rot_odd else (bw, bh)
    is_rect = abs(fw - fh) > 1e-3

    area = region or RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    existing_rects = [_floating_block_rect(b) for b in layer.modular_blocks]
    taken = {b.id for b in layer.modular_blocks}
    blk_name = doc.blocks[block_key].name if block_key in doc.blocks else block_key
    sec_name = (
        doc.blocks[secondary_block_key].name
        if secondary_block_key and secondary_block_key in doc.blocks
        else (secondary_block_key or blk_name)
    )

    step_x = fw + gap
    step_y = fh + gap
    created: list[FloatingBlock] = []

    row = 0
    while True:
        y0 = area.y + row * step_y
        if y0 + fh > area.y + area.height + 0.05:
            break
        row_shift = (step_x * 0.5) if (brick_offset and row % 2 == 1) else 0.0
        col = 0
        while True:
            x0 = area.x + row_shift + col * step_x
            if x0 + fw > area.x + area.width + 0.05:
                break
            cand_rect = RectBounds(x0, y0, fw, fh)
            if not (skip_occupied and any(_rects_overlap(cand_rect, r) for r in existing_rects)):
                use_sec = secondary_block_key is not None and ((row + col) % 2 == 1)
                bkey = secondary_block_key if use_sec and secondary_block_key else block_key
                bname = sec_name if use_sec else blk_name
                sfab = (
                    dict(secondary_slot_fabrics)
                    if (use_sec and secondary_slot_fabrics is not None)
                    else dict(slot_fabrics)
                )
                if alternating_rotate:
                    rot_inc = 180.0 if is_rect else 90.0
                    rot_steps = (row + col) % (2 if is_rect else 4)
                    tile_rot = (rotation_deg + rot_steps * rot_inc) % 360.0
                else:
                    tile_rot = rotation_deg % 360.0
                fb = FloatingBlock(
                    id=_next_unique_id(taken, "mblk"),
                    block_key=bkey,
                    name=bname,
                    x_in=x0 + fw * 0.5,
                    y_in=y0 + fh * 0.5,
                    width_in=bw,
                    height_in=bh,
                    rotation_deg=tile_rot,
                    flip_h=flip_h,
                    flip_v=flip_v,
                    slot_fabrics=sfab,
                )
                layer.modular_blocks.append(fb)
                existing_rects.append(cand_rect)
                created.append(fb)
            col += 1
        row += 1

    return created


def fill_modular_run(
    doc: QuiltDocument,
    layer: GridLayer,
    direction: FillRunDirection,
    block_key: str,
    slot_fabrics: dict[int, str],
    *,
    anchor_x_in: float,
    anchor_y_in: float,
    width_in: float,
    height_in: float,
    rotation_deg: float = 0.0,
    flip_h: bool = False,
    flip_v: bool = False,
    alternating_rotate: bool = False,
    gutter_in: float = 0.0,
    stop_at_obstacles: bool = True,
) -> list[FloatingBlock]:
    """Fill a horizontal row or vertical column run aligned with ``(anchor_x_in, anchor_y_in)``.

    Expands cleanly in both directions from the anchor center across the quilt canvas,
    skipping occupied spots (or stopping at obstacles when ``stop_at_obstacles`` is True).
    """
    if not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
        return []
    bw = max(0.5, float(width_in))
    bh = max(0.5, float(height_in))
    gap = max(0.0, float(gutter_in))
    rot_odd = round(rotation_deg / 90.0) % 2 == 1
    fw, fh = (bh, bw) if rot_odd else (bw, bh)
    is_rect = abs(fw - fh) > 1e-3

    existing_rects = [_floating_block_rect(b) for b in layer.modular_blocks]
    taken = {b.id for b in layer.modular_blocks}
    blk_name = doc.blocks[block_key].name if block_key in doc.blocks else block_key

    # Clamp anchor band inside quilt bounds
    base_cx = max(fw * 0.5, min(doc.width_in - fw * 0.5, float(anchor_x_in)))
    base_cy = max(fh * 0.5, min(doc.height_in - fh * 0.5, float(anchor_y_in)))

    step = (fw + gap) if direction == "horizontal" else (fh + gap)
    positions: list[tuple[int, float, float]] = []

    def _in_bounds(cx: float, cy: float) -> bool:
        return (
            cx - fw * 0.5 >= -0.05
            and cx + fw * 0.5 <= doc.width_in + 0.05
            and cy - fh * 0.5 >= -0.05
            and cy + fh * 0.5 <= doc.height_in + 0.05
        )

    # Probe origin, then expand +k and -k cleanly
    for sign in (1, -1):
        k = 0 if sign == 1 else 1
        while True:
            idx = sign * k
            cx = base_cx + idx * step if direction == "horizontal" else base_cx
            cy = base_cy if direction == "horizontal" else base_cy + idx * step
            if not _in_bounds(cx, cy):
                break
            cand = RectBounds(cx - fw * 0.5, cy - fh * 0.5, fw, fh)
            occupied = any(_rects_overlap(cand, r) for r in existing_rects)
            if occupied:
                # Never stop on k==0 (that's usually the selected anchor block itself!)
                if stop_at_obstacles and k > 0:
                    break
            else:
                positions.append((idx, cx, cy))
            k += 1

    # Order cleanly left-to-right or top-to-bottom
    positions.sort(key=lambda item: (item[1], item[2]))
    created: list[FloatingBlock] = []
    for idx, cx, cy in positions:
        if alternating_rotate:
            rot_inc = 180.0 if is_rect else 90.0
            tile_rot = (rotation_deg + (abs(idx) % (2 if is_rect else 4)) * rot_inc) % 360.0
        else:
            tile_rot = rotation_deg % 360.0
        fb = FloatingBlock(
            id=_next_unique_id(taken, "mblk"),
            block_key=block_key,
            name=blk_name,
            x_in=cx,
            y_in=cy,
            width_in=bw,
            height_in=bh,
            rotation_deg=tile_rot,
            flip_h=flip_h,
            flip_v=flip_v,
            slot_fabrics=dict(slot_fabrics),
        )
        layer.modular_blocks.append(fb)
        created.append(fb)
    return created


def fill_modular_empty_region(
    doc: QuiltDocument,
    layer: GridLayer,
    x_in: float,
    y_in: float,
    block_key: str,
    slot_fabrics: dict[int, str],
    *,
    width_in: float,
    height_in: float,
    rotation_deg: float = 0.0,
    flip_h: bool = False,
    flip_v: bool = False,
    brick_offset: bool = False,
    alternating_rotate: bool = False,
    gutter_in: float = 0.0,
) -> list[FloatingBlock]:
    """Find the open rectangular gap containing ``(x_in, y_in)`` and tile it cleanly."""
    if not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
        return []
    if not (0.0 <= x_in <= doc.width_in and 0.0 <= y_in <= doc.height_in):
        return []

    rects = [_floating_block_rect(b) for b in layer.modular_blocks]
    for r in rects:
        if (
            r.x + _EPS < x_in < r.x + r.width - _EPS
            and r.y + _EPS < y_in < r.y + r.height - _EPS
        ):
            return []  # Clicked inside an occupied block

    # Expand horizontally first from y_in, then clamp top/bottom within that x-band
    left_x = 0.0
    right_x = doc.width_in
    for r in rects:
        if r.y <= y_in <= r.y + r.height:
            if r.x + r.width <= x_in + _EPS:
                left_x = max(left_x, r.x + r.width)
            if r.x >= x_in - _EPS:
                right_x = min(right_x, r.x)

    top_y = 0.0
    bottom_y = doc.height_in
    for r in rects:
        if r.x + r.width > left_x + _EPS and r.x < right_x - _EPS:
            if r.y + r.height <= y_in + _EPS:
                top_y = max(top_y, r.y + r.height)
            if r.y >= y_in - _EPS:
                bottom_y = min(bottom_y, r.y)

    if right_x - left_x < 0.5 or bottom_y - top_y < 0.5:
        return []

    return fill_modular_quilt(
        doc,
        layer,
        block_key,
        slot_fabrics,
        width_in=width_in,
        height_in=height_in,
        rotation_deg=rotation_deg,
        flip_h=flip_h,
        flip_v=flip_v,
        brick_offset=brick_offset,
        alternating_rotate=alternating_rotate,
        gutter_in=gutter_in,
        skip_occupied=True,
        region=RectBounds(left_x, top_y, right_x - left_x, bottom_y - top_y),
    )


def _move_item_delta(layer: Layer, kind: str, item_id: str, dx: float, dy: float) -> bool:
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return False
    if kind == "block":
        if isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type):
            fb = layer.get_modular_block(item_id)
            fb.x_in += dx
            fb.y_in += dy
            return True
        if isinstance(layer, FreeformLayer):
            fb = layer.get_block(item_id)
            fb.x_in += dx
            fb.y_in += dy
            return True
    elif kind == "polygon" and isinstance(layer, FreeformLayer):
        poly = layer.get_polygon(item_id)
        poly.x_in += dx
        poly.y_in += dy
        return True
    return False


def align_canvas_items(
    layer: Layer,
    selection: Sequence[tuple[str, str]],
    mode: AlignMode,
    *,
    canvas_bounds: RectBounds | None = None,
) -> int:
    """Align 1 selected item to quilt canvas bounds, or 2+ items to their shared bounds."""
    if layer.locked or not selection:
        return 0
    entries: list[tuple[str, str, RectBounds]] = []
    for kind, item_id in selection:
        r = item_bounds_in(layer, kind, item_id)
        if r is not None:
            entries.append((kind, item_id, r))
    if not entries:
        return 0
    if len(entries) == 1:
        if canvas_bounds is None:
            return 0
        min_x = canvas_bounds.x
        max_x = canvas_bounds.x + canvas_bounds.width
        min_y = canvas_bounds.y
        max_y = canvas_bounds.y + canvas_bounds.height
    else:
        min_x = min(r.x for _, _, r in entries)
        max_x = max(r.x + r.width for _, _, r in entries)
        min_y = min(r.y for _, _, r in entries)
        max_y = max(r.y + r.height for _, _, r in entries)
    mid_x = (min_x + max_x) * 0.5
    mid_y = (min_y + max_y) * 0.5

    moved = 0
    for kind, item_id, r in entries:
        dx = 0.0
        dy = 0.0
        if mode == "left":
            dx = min_x - r.x
        elif mode == "right":
            dx = max_x - (r.x + r.width)
        elif mode == "center_x":
            dx = mid_x - (r.x + r.width * 0.5)
        elif mode == "top":
            dy = min_y - r.y
        elif mode == "bottom":
            dy = max_y - (r.y + r.height)
        elif mode == "center_y":
            dy = mid_y - (r.y + r.height * 0.5)
        if _move_item_delta(layer, kind, item_id, dx, dy):
            moved += 1
    return moved


def distribute_canvas_items(
    layer: Layer,
    selection: Sequence[tuple[str, str]],
    axis: DistributeAxis,
) -> int:
    """Evenly distribute 3+ selected Modular blocks or Freeform items between the outer two."""
    if layer.locked or len(selection) < 3:
        return 0
    entries: list[tuple[str, str, RectBounds]] = []
    for kind, item_id in selection:
        r = item_bounds_in(layer, kind, item_id)
        if r is not None:
            entries.append((kind, item_id, r))
    if len(entries) < 3:
        return 0

    if axis == "horizontal":
        entries.sort(key=lambda e: e[2].x + e[2].width * 0.5)
        first_left = entries[0][2].x
        last_right = entries[-1][2].x + entries[-1][2].width
        total_item_w = sum(e[2].width for e in entries)
        gap = (last_right - first_left - total_item_w) / float(len(entries) - 1)
        cursor = first_left
        moved = 0
        for kind, item_id, r in entries:
            dx = cursor - r.x
            if _move_item_delta(layer, kind, item_id, dx, 0.0):
                moved += 1
            cursor += r.width + gap
        return moved

    entries.sort(key=lambda e: e[2].y + e[2].height * 0.5)
    first_top = entries[0][2].y
    last_bottom = entries[-1][2].y + entries[-1][2].height
    total_item_h = sum(e[2].height for e in entries)
    gap = (last_bottom - first_top - total_item_h) / float(len(entries) - 1)
    cursor = first_top
    moved = 0
    for kind, item_id, r in entries:
        dy = cursor - r.y
        if _move_item_delta(layer, kind, item_id, 0.0, dy):
            moved += 1
        cursor += r.height + gap
    return moved


def convert_square_grid_to_modular(doc: QuiltDocument, layer: GridLayer) -> int:
    """Convert a fixed GridLayer into a Modular multi-size GridLayer preserving every block."""
    if layer.locked or is_modular_grid(layer.grid_spec.grid_type):
        return 0

    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
    taken = {b.id for b in layer.modular_blocks}
    converted = 0

    for cell_key in geom.all_cell_keys():
        placement = layer.cells.get(cell_key)
        if placement is None or placement.block_key not in doc.blocks:
            continue
        poly = geom.cell_polygon(cell_key)
        xs = [pt[0] for pt in poly]
        ys = [pt[1] for pt in poly]
        cw = max(0.5, max(xs) - min(xs))
        ch = max(0.5, max(ys) - min(ys))
        cx = (min(xs) + max(xs)) * 0.5
        cy = (min(ys) + max(ys)) * 0.5
        # Keep FloatingBlock width/height in its unrotated frame when placed at 90/270
        rot_odd = (placement.rotation_deg % 180) == 90
        bw, bh = (ch, cw) if rot_odd else (cw, ch)
        blk = doc.blocks[placement.block_key]
        fb = FloatingBlock(
            id=_next_unique_id(taken, "mblk"),
            block_key=placement.block_key,
            name=blk.name,
            x_in=cx,
            y_in=cy,
            width_in=bw,
            height_in=bh,
            rotation_deg=float(placement.rotation_deg),
            flip_h=placement.flip_h,
            flip_v=placement.flip_v,
            slot_fabrics=dict(placement.slot_fabrics),
            patch_overrides=dict(placement.patch_overrides),
            fussy_cuts=copy.deepcopy(placement.fussy_cuts),
        )
        layer.modular_blocks.append(fb)
        converted += 1

    layer.cells.clear()
    layer.grid_spec.grid_type = "modular"
    layer.grid_spec.sashing_width_in = 0.0
    layer.grid_spec.sashing_cornerstones = False
    layer.grid_spec.sashing_outer_edges = False
    layer.grid_spec.snap_blocks_together = True
    return converted
