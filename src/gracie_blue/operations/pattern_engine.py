from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from gracie_blue.geometry import StripGrid, build_border_pieces, create_grid_geometry
from gracie_blue.models import (
    Block,
    BorderLayer,
    CellPlacement,
    GridLayer,
    Patch,
    QuiltDocument,
    RectBounds,
    border_patch_override_key,
)
from gracie_blue.operations.layout_helpers import parse_cell_key

LayoutSequenceMode = Literal[
    "uniform",
    "checkerboard",
    "row_ab",
    "col_ab",
    "aab",
    "abb",
    "diagonal",
    "brick",
    "abc",
]

LAYOUT_SEQUENCE_MODES: tuple[LayoutSequenceMode, ...] = (
    "uniform",
    "checkerboard",
    "row_ab",
    "col_ab",
    "aab",
    "abb",
    "diagonal",
    "brick",
    "abc",
)

LAYOUT_SEQUENCE_LABELS: dict[LayoutSequenceMode, str] = {
    "uniform": "Uniform (All Block A)",
    "checkerboard": "Alternating A / B Checkerboard",
    "row_ab": "Alternating Columns (A | B)",
    "col_ab": "Alternating Rows (A / B)",
    "aab": "Repeating A-A-B Sequence",
    "abb": "Repeating A-B-B Sequence",
    "diagonal": "Diagonal Stepped Sequence",
    "brick": "Half-Drop Brick Offset",
    "abc": "3-Block A-B-C Sequence",
}

LayoutSymmetryMode = Literal[
    "none",
    "pinwheel",
    "mirror_h",
    "mirror_v",
    "mirror_4way",
    "quilt_mirror_4way",
    "alt_180",
]

LAYOUT_SYMMETRY_MODES: tuple[LayoutSymmetryMode, ...] = (
    "none",
    "pinwheel",
    "mirror_h",
    "mirror_v",
    "mirror_4way",
    "quilt_mirror_4way",
    "alt_180",
)

LAYOUT_SYMMETRY_LABELS: dict[LayoutSymmetryMode, str] = {
    "none": "None (Base Block Transform)",
    "pinwheel": "Pinwheel (4-Patch Clockwise Turn)",
    "mirror_h": "Mirror Columns (Book-Fold H)",
    "mirror_v": "Mirror Rows (Book-Fold V)",
    "mirror_4way": "4-Way Pinwheel Mirror (2×2)",
    "quilt_mirror_4way": "Whole-Area 4-Way Quadrant Mirror",
    "alt_180": "Alternating 180° Spin",
}

ScrappyCycleMode = Literal["random", "sequential", "row_cycle", "diagonal_cycle"]

SCRAPPY_CYCLE_MODES: tuple[ScrappyCycleMode, ...] = (
    "random",
    "sequential",
    "row_cycle",
    "diagonal_cycle",
)

SCRAPPY_CYCLE_LABELS: dict[ScrappyCycleMode, str] = {
    "random": "Seeded Scrappy Random (No Adjacent Repeats)",
    "sequential": "Sequential Palette Cycle",
    "row_cycle": "Cycle by Row / Band",
    "diagonal_cycle": "Diagonal Color Wash",
}


@dataclass(frozen=True)
class LayoutPatternSpec:
    """Shared specification for grid, selection, and scrappy pattern generation."""

    sequence_mode: LayoutSequenceMode = "checkerboard"
    symmetry_mode: LayoutSymmetryMode = "none"
    rotations: tuple[int, ...] = (0, 0, 0)
    flips_h: tuple[bool, ...] = (False, False, False)
    flips_v: tuple[bool, ...] = (False, False, False)
    only_empty: bool = False
    scrappy_enabled: bool = False
    scrappy_cycle_mode: ScrappyCycleMode = "random"
    scrappy_seed: int | None = None
    keep_background_slot: int | None = None
    background_fabric_key: str | None = None


def sequence_block_index(
    col: int,
    row: int,
    *,
    mode: LayoutSequenceMode,
    num_blocks: int = 2,
) -> int:
    """Return the 0-based block index (clamped to ``num_blocks``) at ``(col, row)``."""
    n = max(1, int(num_blocks))
    if mode == "uniform" or n == 1:
        return 0
    if mode == "checkerboard":
        return (col + row) % min(2, n)
    if mode == "row_ab":
        return col % min(2, n)
    if mode == "col_ab":
        return row % min(2, n)
    if mode == "aab":
        return 1 if ((col + row) % 3 == 2 and n >= 2) else 0
    if mode == "abb":
        return 0 if (col + row) % 3 == 0 else (1 if n >= 2 else 0)
    if mode == "diagonal":
        return (col - row) % n
    if mode == "brick":
        return (col + (row % 2)) % n
    if mode == "abc":
        return (col + row) % min(3, n)
    return 0


def compute_pattern_transform(
    col: int,
    row: int,
    *,
    symmetry_mode: LayoutSymmetryMode,
    base_rotation_deg: int = 0,
    base_flip_h: bool = False,
    base_flip_v: bool = False,
    cols: int = 1,
    rows: int = 1,
) -> tuple[int, bool, bool]:
    """Compute ``(rotation_deg, flip_h, flip_v)`` for a cell under a symmetry rule."""
    rot = int(base_rotation_deg) % 360
    fh = bool(base_flip_h)
    fv = bool(base_flip_v)

    if symmetry_mode == "none":
        return (rot, fh, fv)
    if symmetry_mode == "pinwheel":
        quad_map = {
            (0, 0): 0,
            (1, 0): 90,
            (1, 1): 180,
            (0, 1): 270,
        }
        delta = quad_map[(col % 2, row % 2)]
        return ((rot + delta) % 360, fh, fv)
    if symmetry_mode == "mirror_h":
        if col % 2 == 1:
            return ((-rot) % 360, not fh, fv)
        return (rot, fh, fv)
    if symmetry_mode == "mirror_v":
        if row % 2 == 1:
            return ((-rot) % 360, fh, not fv)
        return (rot, fh, fv)
    if symmetry_mode == "mirror_4way":
        q = (col % 2, row % 2)
        if q == (1, 0):
            return ((-rot) % 360, not fh, fv)
        if q == (0, 1):
            return ((-rot) % 360, fh, not fv)
        if q == (1, 1):
            return ((rot + 180) % 360, fh, fv)
        return (rot, fh, fv)
    if symmetry_mode == "quilt_mirror_4way":
        right_half = cols > 1 and col >= (cols + 1) // 2
        bottom_half = rows > 1 and row >= (rows + 1) // 2
        if right_half and bottom_half:
            return ((rot + 180) % 360, fh, fv)
        if right_half:
            return ((-rot) % 360, not fh, fv)
        if bottom_half:
            return ((-rot) % 360, fh, not fv)
        return (rot, fh, fv)
    if symmetry_mode == "alt_180":
        if (col + row) % 2 == 1:
            return ((rot + 180) % 360, fh, fv)
        return (rot, fh, fv)
    return (rot, fh, fv)


def choose_scrappy_slot_fabrics(
    slots: Sequence[int],
    fabric_pool: Sequence[str],
    *,
    rng: random.Random,
    cycle_mode: ScrappyCycleMode = "random",
    col: int = 0,
    row: int = 0,
    keep_background_slot: int | None = None,
    background_fabric_key: str | None = None,
    existing_slots: dict[int, str] | None = None,
    avoid_primary: str | None = None,
) -> dict[int, str]:
    """Choose coordinated scrappy fabric keys for a block or pieced border unit."""
    if not slots or not fabric_pool:
        return {}

    locked_bg_slot: int | None = None
    locked_bg_fab: str | None = None
    if (
        keep_background_slot is not None
        and len(slots) > 1
        and keep_background_slot in slots
    ):
        locked_bg_slot = keep_background_slot
        existing_val = existing_slots.get(locked_bg_slot) if existing_slots else None
        locked_bg_fab = background_fabric_key or existing_val

    fg_candidates = [
        f for f in fabric_pool if locked_bg_fab is None or f != locked_bg_fab
    ]
    if not fg_candidates:
        fg_candidates = list(fabric_pool)

    n_fg = len(fg_candidates)
    if cycle_mode == "sequential":
        start = (col + row) % n_fg
        ordered_pool = [fg_candidates[(start + i) % n_fg] for i in range(n_fg)]
    elif cycle_mode == "row_cycle":
        start = row % n_fg
        ordered_pool = [fg_candidates[(start + i) % n_fg] for i in range(n_fg)]
    elif cycle_mode == "diagonal_cycle":
        start = (col - row) % n_fg
        ordered_pool = [fg_candidates[(start + i) % n_fg] for i in range(n_fg)]
    else:
        ordered_pool = list(fg_candidates)
        rng.shuffle(ordered_pool)
        if avoid_primary is not None and len(ordered_pool) > 1 and ordered_pool[0] == avoid_primary:
            ordered_pool.append(ordered_pool.pop(0))

    new_slots: dict[int, str] = {}
    fg_idx = 0
    for slot in slots:
        if slot == locked_bg_slot and locked_bg_fab is not None:
            new_slots[slot] = locked_bg_fab
            continue
        if fg_idx < len(ordered_pool):
            new_slots[slot] = ordered_pool[fg_idx]
        elif cycle_mode == "random":
            new_slots[slot] = rng.choice(fg_candidates)
        else:
            new_slots[slot] = ordered_pool[fg_idx % len(ordered_pool)]
        fg_idx += 1
    return new_slots


def apply_layout_pattern_to_grid(
    doc: QuiltDocument,
    layer: GridLayer,
    *,
    block_keys: Sequence[str],
    default_slots_per_block: Sequence[dict[int, str]],
    pattern_spec: LayoutPatternSpec,
    all_cell_keys: Sequence[str] | None = None,
    cell_keys: Sequence[str] | None = None,
    scrappy_fabric_keys: Sequence[str] | None = None,
) -> int:
    """Apply sequence + symmetry + optional seeded scrappy fabrics to grid or selection."""
    if layer.locked or not block_keys:
        return 0

    if cell_keys is not None and len(cell_keys) > 0:
        keys = list(cell_keys)
    elif all_cell_keys is not None:
        keys = list(all_cell_keys)
    else:
        keys = [
            f"{c},{r}"
            for r in range(layer.grid_spec.rows)
            for c in range(layer.grid_spec.cols)
        ]
    if not keys:
        return 0

    parsed = [(k, parse_cell_key(k)) for k in keys]
    coords = [p for _, p in parsed if p is not None]
    min_c = min((c for c, _ in coords), default=0)
    min_r = min((r for _, r in coords), default=0)
    max_c = max((c for c, _ in coords), default=0)
    max_r = max((r for _, r in coords), default=0)
    span_cols = max(1, (max_c - min_c) + 1)
    span_rows = max(1, (max_r - min_r) + 1)

    valid_scrappy = [k for k in dict.fromkeys(scrappy_fabric_keys or ()) if k in doc.fabrics]
    bg_override = (
        pattern_spec.background_fabric_key
        if pattern_spec.background_fabric_key in doc.fabrics
        else None
    )
    rng = random.Random(pattern_spec.scrappy_seed)
    prev_primary_by_row: dict[int, str] = {}
    placed = 0

    for idx, (key, cr) in enumerate(parsed):
        if pattern_spec.only_empty and key in layer.cells:
            continue
        col = (cr[0] - min_c) if cr is not None else idx
        row = (cr[1] - min_r) if cr is not None else 0

        b_idx = sequence_block_index(
            col, row, mode=pattern_spec.sequence_mode, num_blocks=len(block_keys)
        )
        blk_key = block_keys[b_idx]
        base_slots = dict(default_slots_per_block[b_idx])
        base_rot = (
            pattern_spec.rotations[b_idx]
            if b_idx < len(pattern_spec.rotations)
            else 0
        )
        base_fh = (
            pattern_spec.flips_h[b_idx]
            if b_idx < len(pattern_spec.flips_h)
            else False
        )
        base_fv = (
            pattern_spec.flips_v[b_idx]
            if b_idx < len(pattern_spec.flips_v)
            else False
        )

        rot, fh, fv = compute_pattern_transform(
            col,
            row,
            symmetry_mode=pattern_spec.symmetry_mode,
            base_rotation_deg=base_rot,
            base_flip_h=base_fh,
            base_flip_v=base_fv,
            cols=span_cols,
            rows=span_rows,
        )

        slot_fabrics = base_slots
        if pattern_spec.scrappy_enabled and valid_scrappy:
            blk = doc.blocks.get(blk_key)
            slots = (
                sorted({p.color_slot for p in blk.patches})
                if blk is not None
                else sorted(base_slots.keys())
            )
            if slots:
                chosen = choose_scrappy_slot_fabrics(
                    slots,
                    valid_scrappy,
                    rng=rng,
                    cycle_mode=pattern_spec.scrappy_cycle_mode,
                    col=col,
                    row=row,
                    keep_background_slot=pattern_spec.keep_background_slot,
                    background_fabric_key=bg_override,
                    existing_slots=base_slots,
                    avoid_primary=prev_primary_by_row.get(row),
                )
                if chosen:
                    slot_fabrics = chosen
                    first_key = next(iter(chosen.values()), None)
                    if first_key is not None:
                        prev_primary_by_row[row] = first_key

        layer.cells[key] = CellPlacement(
            block_key=blk_key,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
            slot_fabrics=slot_fabrics,
            patch_overrides={},
        )
        placed += 1

    return placed


def apply_symmetry_to_cells(
    layer: GridLayer,
    symmetry_mode: LayoutSymmetryMode,
    *,
    cell_keys: Sequence[str] | None = None,
) -> int:
    """Apply symmetry rotation/flip transforms to existing placed blocks on a grid/selection."""
    if layer.locked:
        return 0
    targets = (
        [k for k in cell_keys if k in layer.cells]
        if cell_keys
        else list(layer.cells.keys())
    )
    if not targets:
        return 0
    parsed = [(k, parse_cell_key(k)) for k in targets]
    coords = [p for _, p in parsed if p is not None]
    min_c = min((c for c, _ in coords), default=0)
    min_r = min((r for _, r in coords), default=0)
    max_c = max((c for c, _ in coords), default=0)
    max_r = max((r for _, r in coords), default=0)
    span_cols = max(1, (max_c - min_c) + 1)
    span_rows = max(1, (max_r - min_r) + 1)

    updated = 0
    for idx, (key, cr) in enumerate(parsed):
        cell = layer.cells[key]
        col = (cr[0] - min_c) if cr is not None else idx
        row = (cr[1] - min_r) if cr is not None else 0
        rot, fh, fv = compute_pattern_transform(
            col,
            row,
            symmetry_mode=symmetry_mode,
            base_rotation_deg=cell.rotation_deg,
            base_flip_h=cell.flip_h,
            base_flip_v=cell.flip_v,
            cols=span_cols,
            rows=span_rows,
        )
        cell.rotation_deg = rot
        cell.flip_h = fh
        cell.flip_v = fv
        updated += 1
    return updated


def apply_scrappy_to_pieced_border(
    doc: QuiltDocument,
    border_layer: BorderLayer,
    fabric_keys: Sequence[str],
    *,
    seed: int | None = None,
    cycle_mode: ScrappyCycleMode = "random",
    keep_background_slot: int | None = None,
    background_fabric_key: str | None = None,
) -> int:
    """Assign seeded scrappy fabrics across all units & rows of a pieced BorderLayer."""
    if border_layer.locked or border_layer.border_spec.fill_mode != "pieced":
        return 0
    valid_fabs = [k for k in dict.fromkeys(fabric_keys) if k in doc.fabrics]
    if not valid_fabs:
        return 0
    bg_override = (
        background_fabric_key
        if background_fabric_key is not None and background_fabric_key in doc.fabrics
        else None
    )

    spec = border_layer.border_spec
    pieces = build_border_pieces(spec, doc)
    unit_groups: dict[tuple[str, int], list[tuple[int, int, str | None, int]]] = defaultdict(list)
    for piece in pieces:
        if (
            piece.region_kind == "edge"
            and piece.unit_index is not None
            and piece.patch_index is not None
        ):
            slot = piece.color_slot if piece.color_slot is not None else 1
            unit_groups[(piece.region_name, piece.unit_index)].append(
                (piece.patch_index, slot, piece.fabric_id, piece.row_index)
            )
    if not unit_groups:
        return 0

    edge_order = {"top": 0, "right": 1, "bottom": 2, "left": 3}
    rng = random.Random(seed)
    prev_primary: str | None = None
    updated_units = 0

    sorted_keys = sorted(
        unit_groups.keys(),
        key=lambda kr: (edge_order.get(kr[0], 9), kr[1]),
    )
    for seq_idx, (edge, encoded_uid) in enumerate(sorted_keys):
        patch_entries = unit_groups[(edge, encoded_uid)]
        slots = sorted({slot for _pidx, slot, _fab, _row in patch_entries})
        existing_slots = {slot: (fab or "") for _pidx, slot, fab, _row in patch_entries if fab}
        row_idx = patch_entries[0][3]
        chosen = choose_scrappy_slot_fabrics(
            slots,
            valid_fabs,
            rng=rng,
            cycle_mode=cycle_mode,
            col=seq_idx,
            row=row_idx,
            keep_background_slot=keep_background_slot,
            background_fabric_key=bg_override,
            existing_slots=existing_slots,
            avoid_primary=prev_primary,
        )
        if not chosen:
            continue
        for pidx, slot, _fab, _row in patch_entries:
            new_fab = chosen.get(slot)
            if new_fab is not None:
                ov_key = border_patch_override_key("edge", edge, encoded_uid, pidx)
                spec.pieced_patch_overrides[ov_key] = new_fab
        first_fab = next(iter(chosen.values()), None)
        if first_fab is not None:
            prev_primary = first_fab
        updated_units += 1

    return updated_units


StripFillMode = Literal[
    "bargello_wave",
    "band_cycle",
    "mirror_bands",
    "brick_scrappy",
    "random",
]

STRIP_FILL_MODES: tuple[StripFillMode, ...] = (
    "bargello_wave",
    "band_cycle",
    "mirror_bands",
    "brick_scrappy",
    "random",
)

STRIP_FILL_MODE_LABELS: dict[StripFillMode, str] = {
    "bargello_wave": "Bargello Wave Flow",
    "band_cycle": "Band-by-Band Palette Cycle",
    "mirror_bands": "Symmetrical Mirrored Bands",
    "brick_scrappy": "Seeded Scrappy Brick Mix",
    "random": "Seeded Scrappy Random",
}


def _ensure_solid_strip_block_key(doc: QuiltDocument) -> str:
    for bkey, blk in doc.blocks.items():
        if len(blk.patches) == 1 and blk.patches[0].points == [
            (0.0, 0.0),
            (1.0, 0.0),
            (1.0, 1.0),
            (0.0, 1.0),
        ]:
            return bkey
    return doc.add_block(
        Block(
            name="Solid Strip Segment",
            grid_cols=1,
            grid_rows=1,
            patches=[Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=1)],
        )
    )


def fill_strip_grid_from_palette(
    doc: QuiltDocument,
    layer: GridLayer,
    fabric_keys: Sequence[str],
    *,
    mode: StripFillMode = "bargello_wave",
    seed: int | None = None,
    cell_keys: Sequence[str] | None = None,
) -> int:
    """Paint all (or selected) cells of a StripGrid using a palette/fabric sequence."""
    if layer.locked or layer.grid_spec.grid_type != "strip":
        return 0
    valid_fabs = [k for k in dict.fromkeys(fabric_keys) if k in doc.fabrics]
    if not valid_fabs:
        return 0

    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
    if not isinstance(geom, StripGrid):
        return 0

    all_keys = geom.all_cell_keys()
    targets = [k for k in cell_keys if k in set(all_keys)] if cell_keys else all_keys
    if not targets:
        return 0

    solid_key = _ensure_solid_strip_block_key(doc)
    rng = random.Random(seed)
    n_fabs = len(valid_fabs)
    mirror_pal = list(valid_fabs) + (
        list(reversed(valid_fabs[:-1])) if n_fabs > 2 else list(reversed(valid_fabs))
    )
    prev_key: str | None = None
    filled = 0

    for _idx, ckey in enumerate(targets):
        band_idx, seg_idx = geom.cell_band_index(ckey)
        if mode in ("bargello_wave", "band_cycle"):
            fab_key = valid_fabs[band_idx % n_fabs]
        elif mode == "mirror_bands":
            fab_key = mirror_pal[band_idx % len(mirror_pal)]
        elif mode == "brick_scrappy":
            offset_idx = (band_idx * 2 + seg_idx) % n_fabs
            candidates = list(valid_fabs)
            if seed is not None:
                rng_local = random.Random(seed + band_idx * 31 + seg_idx * 7)
                fab_key = rng_local.choice(candidates)
            else:
                fab_key = candidates[offset_idx]
        else:  # "random"
            pool = [f for f in valid_fabs if f != prev_key] if n_fabs > 1 else valid_fabs
            fab_key = rng.choice(pool)

        prev_key = fab_key
        layer.cells[ckey] = CellPlacement(
            block_key=solid_key,
            slot_fabrics={1: fab_key},
            patch_overrides={},
        )
        filled += 1

    return filled
