from __future__ import annotations

from gracie_blue.geometry import SquareGrid, create_grid_geometry, map_patch_to_cell
from gracie_blue.models import Block, GridLayer, Patch, Point, QuiltDocument
from gracie_blue.operations.recolor import resolve_patch_fabric


def _parse_square_key(cell_key: str) -> tuple[int, int]:
    col_str, row_str = cell_key.split(",")
    return int(col_str), int(row_str)


def _clamp01(value: float) -> float:
    if abs(value) <= 1e-6:
        return 0.0
    if abs(value - 1.0) <= 1e-6:
        return 1.0
    return max(0.0, min(1.0, value))


def compose_block_from_cells(
    doc: QuiltDocument,
    layer: GridLayer,
    cell_keys: list[str],
    *,
    name: str,
) -> Block:
    """Normalize a rectangular selection of cells into a single reusable [0, 1] Block.

    Every placed cell's patches (with rotation and flips applied) are mapped into the
    selection's bounding box and normalized to [0.0, 1.0]. Distinct resolved fabrics are
    assigned sequential integer color slots (1, 2, 3...). Empty cells within the bounding
    rectangle become background square patches so the composed block remains gap-free.
    """
    if not cell_keys:
        raise ValueError("Cannot compose a block from an empty cell selection.")
    if not name or not name.strip():
        raise ValueError("Composed block name must not be empty.")

    geom = create_grid_geometry(layer.grid_spec)
    if not isinstance(geom, SquareGrid):
        raise ValueError("Block composition currently supports SquareGrid layers.")

    parsed = [_parse_square_key(k) for k in cell_keys]
    min_col = min(c for c, _ in parsed)
    max_col = max(c for c, _ in parsed)
    min_row = min(r for _, r in parsed)
    max_row = max(r for _, r in parsed)

    span_cols = max_col - min_col + 1
    span_rows = max_row - min_row + 1

    # Bounding box in quilt inches
    top_left_poly = geom.cell_polygon(f"{min_col},{min_row}")
    bottom_right_poly = geom.cell_polygon(f"{max_col},{max_row}")
    min_x, min_y = top_left_poly[0]
    max_x, max_y = bottom_right_poly[2]
    total_w = max_x - min_x
    total_h = max_y - min_y
    if total_w <= 0 or total_h <= 0:
        raise ValueError("Selection bounding box must have positive dimensions.")

    fabric_to_slot: dict[str, int] = {}

    def slot_for_fabric(fabric_id: str | None) -> int:
        key = fabric_id if fabric_id is not None else "__unassigned__"
        slot = fabric_to_slot.get(key)
        if slot is None:
            slot = len(fabric_to_slot) + 1
            fabric_to_slot[key] = slot
        return slot

    def normalize_pts(pts_in: list[Point]) -> list[Point]:
        return [
            (_clamp01((x - min_x) / total_w), _clamp01((y - min_y) / total_h))
            for x, y in pts_in
        ]

    patches: list[Patch] = []
    patch_index = 0
    for row in range(min_row, max_row + 1):
        for col in range(min_col, max_col + 1):
            key = f"{col},{row}"
            cell_poly = geom.cell_polygon(key)
            placement = layer.cells.get(key)
            if placement is not None and placement.block_key in doc.blocks:
                block = doc.blocks[placement.block_key]
                for patch in block.patches:
                    mapped_in = map_patch_to_cell(
                        patch.points,
                        cell_poly,
                        rotation_deg=placement.rotation_deg,
                        flip_h=placement.flip_h,
                        flip_v=placement.flip_v,
                    )
                    fab_id = resolve_patch_fabric(doc, layer, key, patch.patch_index)
                    patches.append(
                        Patch(
                            patch_index=patch_index,
                            points=normalize_pts(mapped_in),
                            color_slot=slot_for_fabric(fab_id),
                            shape_type=patch.shape_type,
                        )
                    )
                    patch_index += 1
            else:
                patches.append(
                    Patch(
                        patch_index=patch_index,
                        points=normalize_pts(cell_poly),
                        color_slot=slot_for_fabric(None),
                        shape_type="polygon",
                    )
                )
                patch_index += 1

    return Block(
        name=name.strip(),
        patches=patches,
        geometry_family="square",
        grid_cols=span_cols,
        grid_rows=span_rows,
        is_builtin=False,
    )
