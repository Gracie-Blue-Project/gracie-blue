from __future__ import annotations

import copy
import random
from dataclasses import dataclass

from gracie_blue.models import CellPlacement, GridLayer, QuiltDocument


def parse_cell_key(cell_key: str) -> tuple[int, int] | None:
    """Parse a 'col,row' grid key into (col, row), or None if non-numeric."""
    try:
        col_s, row_s = cell_key.split(",", 1)
        return (int(col_s), int(row_s))
    except ValueError:
        return None


def symmetric_cell_transforms(
    cols: int,
    rows: int,
    cell_key: str,
    *,
    rotation_deg: int = 0,
    flip_h: bool = False,
    flip_v: bool = False,
) -> list[tuple[str, int, bool, bool]]:
    """Return deduplicated 4-way mirror targets for a SquareGrid cell placement.

    Mirrors (col, row) across the horizontal and vertical quilt axes while preserving
    true dihedral D4 block symmetry (mirrors reflections & rotations accurately).
    """
    parsed = parse_cell_key(cell_key)
    if parsed is None:
        return [(cell_key, rotation_deg % 360, flip_h, flip_v)]

    col, row = parsed
    rot = rotation_deg % 360
    mirror_c = (cols - 1) - col
    mirror_r = (rows - 1) - row

    candidates = [
        (f"{col},{row}", rot, flip_h, flip_v),
        (f"{mirror_c},{row}", (-rot) % 360, not flip_h, flip_v),
        (f"{col},{mirror_r}", (-rot) % 360, flip_h, not flip_v),
        (f"{mirror_c},{mirror_r}", (rot + 180) % 360, flip_h, flip_v),
    ]
    seen: set[str] = set()
    result: list[tuple[str, int, bool, bool]] = []
    for key, r_deg, fh, fv in candidates:
        c_row = parse_cell_key(key)
        if c_row is None or not (0 <= c_row[0] < cols and 0 <= c_row[1] < rows):
            continue
        if key not in seen:
            seen.add(key)
            result.append((key, r_deg, fh, fv))
    return result


@dataclass(frozen=True)
class CellClipboard:
    """Relative block-placement clipboard copied from selected grid cells."""

    relative_cells: dict[tuple[int, int], CellPlacement]
    span_cols: int
    span_rows: int


def copy_grid_cells(layer: GridLayer, cell_keys: list[str]) -> CellClipboard | None:
    """Copy placed blocks from the selected cell_keys into a relative CellClipboard."""
    parsed_items: list[tuple[int, int, CellPlacement]] = []
    for key in cell_keys:
        coords = parse_cell_key(key)
        placement = layer.cells.get(key)
        if coords is not None and placement is not None:
            parsed_items.append((coords[0], coords[1], copy.deepcopy(placement)))

    if not parsed_items:
        return None

    min_c = min(c for c, _, _ in parsed_items)
    max_c = max(c for c, _, _ in parsed_items)
    min_r = min(r for _, r, _ in parsed_items)
    max_r = max(r for _, r, _ in parsed_items)

    relative = {
        (c - min_c, r - min_r): placement for c, r, placement in parsed_items
    }
    return CellClipboard(
        relative_cells=relative,
        span_cols=(max_c - min_c) + 1,
        span_rows=(max_r - min_r) + 1,
    )


def paste_grid_cells(
    layer: GridLayer,
    clipboard: CellClipboard,
    target_cell_key: str,
    *,
    valid_cell_keys: set[str] | None = None,
) -> list[str]:
    """Paste a CellClipboard anchored at target_cell_key; return pasted cell keys."""
    if layer.locked:
        return []
    anchor = parse_cell_key(target_cell_key)
    if anchor is None:
        return []

    base_c, base_r = anchor
    pasted: list[str] = []
    for (dc, dr), placement in clipboard.relative_cells.items():
        tc = base_c + dc
        tr = base_r + dr
        tkey = f"{tc},{tr}"
        if valid_cell_keys is not None:
            if tkey not in valid_cell_keys:
                continue
        elif layer.grid_spec.grid_type == "square":
            if not (0 <= tc < layer.grid_spec.cols and 0 <= tr < layer.grid_spec.rows):
                continue
        layer.cells[tkey] = copy.deepcopy(placement)
        pasted.append(tkey)
    return pasted


def scrappy_randomize_cells(
    doc: QuiltDocument,
    layer: GridLayer,
    fabric_keys: list[str],
    *,
    cell_keys: list[str] | None = None,
    keep_background_slot: int | None = None,
    background_fabric_key: str | None = None,
    seed: int | None = None,
) -> int:
    """Assign scrappy randomized fabrics to color slots across target GridLayer cells.

    Prefers distinct fabrics for different color_slots within the same block whenever
    at least 2 fabrics are available. When ``keep_background_slot`` is provided:
    - On multi-slot blocks, that slot keeps its existing fabric (or uses
      ``background_fabric_key`` if supplied) while all other slots are randomized.
    - On ``wedding_ring`` grids, center (``c:``) and melon (``mh:``/``mv:``) cells act
      as the background and stay consistent while arcs and cornerstones go scrappy.
    """
    if layer.locked:
        return 0
    valid_fabs = [k for k in dict.fromkeys(fabric_keys) if k in doc.fabrics]
    if not valid_fabs:
        return 0

    bg_override = (
        background_fabric_key
        if background_fabric_key is not None and background_fabric_key in doc.fabrics
        else None
    )

    rng = random.Random(seed)
    target_keys = (
        [k for k in cell_keys if k in layer.cells]
        if cell_keys
        else list(layer.cells.keys())
    )
    if not target_keys:
        return 0

    is_wedding_ring = layer.grid_spec.grid_type == "wedding_ring"
    changed = 0
    for key in target_keys:
        cell = layer.cells[key]
        block = doc.blocks.get(cell.block_key)
        if block is None:
            continue
        slots = sorted({patch.color_slot for patch in block.patches})
        if not slots:
            continue

        # On Double Wedding Ring, keep center & melon background regions consistent when asked
        if is_wedding_ring and keep_background_slot is not None and key.startswith(
            ("c:", "mh:", "mv:")
        ):
            if bg_override is not None:
                cell.slot_fabrics = {slot: bg_override for slot in slots}
                cell.patch_overrides.clear()
                changed += 1
            continue

        locked_bg_slot: int | None = None
        locked_bg_fab: str | None = None
        if keep_background_slot is not None and len(slots) > 1 and keep_background_slot in slots:
            locked_bg_slot = keep_background_slot
            locked_bg_fab = bg_override or cell.slot_fabrics.get(locked_bg_slot)

        fg_candidates = [
            f for f in valid_fabs if locked_bg_fab is None or f != locked_bg_fab
        ]
        if not fg_candidates:
            fg_candidates = list(valid_fabs)

        # Sample distinct fabrics per foreground slot where possible for lively contrast
        pool = list(fg_candidates)
        rng.shuffle(pool)
        new_slots: dict[int, str] = {}
        fg_idx = 0
        for slot in slots:
            if slot == locked_bg_slot and locked_bg_fab is not None:
                new_slots[slot] = locked_bg_fab
                continue
            if fg_idx < len(pool):
                new_slots[slot] = pool[fg_idx]
            else:
                new_slots[slot] = rng.choice(fg_candidates)
            fg_idx += 1

        cell.slot_fabrics = new_slots
        cell.patch_overrides.clear()
        changed += 1

    return changed


def fill_alternating_checkerboard(
    layer: GridLayer,
    *,
    block_a_key: str,
    slots_a: dict[int, str],
    block_b_key: str,
    slots_b: dict[int, str],
    rotation_a_deg: int = 0,
    rotation_b_deg: int = 0,
    flip_h_a: bool = False,
    flip_v_a: bool = False,
    flip_h_b: bool = False,
    flip_v_b: bool = False,
    cell_keys: list[str] | None = None,
    only_empty: bool = False,
) -> int:
    """Fill a GridLayer with an alternating A/B checkerboard layout of two blocks."""
    if layer.locked:
        return 0
    if cell_keys is None:
        keys = [
            f"{c},{r}"
            for r in range(layer.grid_spec.rows)
            for c in range(layer.grid_spec.cols)
        ]
    else:
        keys = list(cell_keys)

    placed = 0
    for idx, key in enumerate(keys):
        if only_empty and key in layer.cells:
            continue
        parsed = parse_cell_key(key)
        parity = (parsed[0] + parsed[1]) % 2 if parsed is not None else (idx % 2)
        if parity == 0:
            layer.cells[key] = CellPlacement(
                block_key=block_a_key,
                rotation_deg=rotation_a_deg % 360,
                flip_h=flip_h_a,
                flip_v=flip_v_a,
                slot_fabrics=dict(slots_a),
                patch_overrides={},
            )
        else:
            layer.cells[key] = CellPlacement(
                block_key=block_b_key,
                rotation_deg=rotation_b_deg % 360,
                flip_h=flip_h_b,
                flip_v=flip_v_b,
                slot_fabrics=dict(slots_b),
                patch_overrides={},
            )
        placed += 1
    return placed
