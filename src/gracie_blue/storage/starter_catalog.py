from __future__ import annotations

import math
from functools import lru_cache

from gracie_blue.geometry.block_builder import (
    BlockDesignerState,
    SubUnitKind,
    SymmetryMode,
)
from gracie_blue.models.assets import Block, Fabric, Patch
from gracie_blue.models.layers import FPPPattern, FPPPiece, FPPSection


def _fabric(
    name: str,
    color_hex: str,
    *,
    manufacturer: str = "Robert Kaufman",
    collection: str = "Kona Cotton Solids",
    fabric_type: str = "solid",
    width_in: float = 42.0,
    tags: list[str] | None = None,
) -> Fabric:
    return Fabric(
        name=name,
        manufacturer=manufacturer,
        collection=collection,
        fabric_type=fabric_type,
        color_hex=color_hex,
        swatch_scale_in=4.0,
        width_in=width_in,
        tags=tags or [],
    )


def builtin_starter_fabrics() -> list[Fabric]:
    """Return a rich curated starter catalog of quilting solids, blenders, and widebacks."""
    return [
        # --- Original 8 Kona Cotton Solids (preserved first for compatibility) ---
        _fabric("Kona Indigo", "#2B4C7E", tags=["blue", "dark"]),
        _fabric("Kona Snow", "#F7F7F4", tags=["white", "neutral", "light"]),
        _fabric("Kona Ochre", "#C88A2B", tags=["yellow", "gold", "warm"]),
        _fabric("Kona Sage", "#7A9A7E", tags=["green", "muted"]),
        _fabric("Kona Terracotta", "#C45B43", tags=["red", "orange", "warm"]),
        _fabric("Kona Charcoal", "#3A3D40", tags=["gray", "neutral", "dark"]),
        _fabric("Kona Butter", "#F2D479", tags=["yellow", "pastel", "light"]),
        _fabric("Kona Slate", "#6B8299", tags=["blue", "gray", "muted"]),
        # --- Expanded Kona Cotton Solids: Whites, Creams & Neutrals ---
        _fabric("Kona White", "#FFFFFF", tags=["white", "neutral", "light"]),
        _fabric("Kona Bone", "#EDE9DF", tags=["cream", "neutral", "light"]),
        _fabric("Kona Natural", "#E6DEC8", tags=["cream", "neutral", "warm"]),
        _fabric("Kona Sand", "#D6C5A9", tags=["tan", "neutral", "warm"]),
        _fabric("Kona Fog", "#D5D9DC", tags=["gray", "neutral", "light"]),
        _fabric("Kona Ash", "#A6ACB2", tags=["gray", "neutral"]),
        _fabric("Kona Pepper", "#4A4E52", tags=["gray", "neutral", "dark"]),
        _fabric("Kona Black", "#1C1D1F", tags=["black", "neutral", "dark"]),
        _fabric("Kona Espresso", "#4B362A", tags=["brown", "neutral", "dark"]),
        _fabric("Kona Driftwood", "#9E8B78", tags=["brown", "neutral", "muted"]),
        # --- Kona Cotton Solids: Reds, Corals & Pinks ---
        _fabric("Kona Crimson", "#9E1B32", tags=["red", "dark", "warm"]),
        _fabric("Kona Poppy", "#D93829", tags=["red", "bright", "warm"]),
        _fabric("Kona Coral", "#E87461", tags=["coral", "pink", "warm"]),
        _fabric("Kona Blush Pink", "#F3C6C6", tags=["pink", "pastel", "light"]),
        _fabric("Kona Dusty Rose", "#C88E93", tags=["pink", "muted"]),
        _fabric("Kona Peony", "#DF7E9F", tags=["pink", "bright"]),
        _fabric("Kona Berry", "#8E2852", tags=["pink", "purple", "dark"]),
        _fabric("Kona Sangria", "#6A1E35", tags=["red", "purple", "dark"]),
        # --- Kona Cotton Solids: Oranges & Yellows ---
        _fabric("Kona Tangerine", "#E66C2C", tags=["orange", "bright", "warm"]),
        _fabric("Kona Papaya", "#F29E6D", tags=["orange", "peach", "warm"]),
        _fabric("Kona Marigold", "#E8A225", tags=["yellow", "orange", "warm"]),
        _fabric("Kona Sunflower", "#F4C430", tags=["yellow", "bright", "warm"]),
        _fabric("Kona Mustard", "#B8862D", tags=["yellow", "gold", "warm"]),
        # --- Kona Cotton Solids: Greens & Teals ---
        _fabric("Kona Chartreuse", "#B7C84B", tags=["green", "yellow", "bright"]),
        _fabric("Kona Moss", "#6E7F4F", tags=["green", "muted", "earth"]),
        _fabric("Kona Olive", "#55633B", tags=["green", "dark", "earth"]),
        _fabric("Kona Forest", "#2F5238", tags=["green", "dark"]),
        _fabric("Kona Pine", "#1F4437", tags=["green", "teal", "dark"]),
        _fabric("Kona Seafoam", "#A7D3C5", tags=["teal", "green", "pastel"]),
        _fabric("Kona Teal", "#1E7F8C", tags=["teal", "blue", "bright"]),
        _fabric("Kona Peacock", "#0E5A6D", tags=["teal", "blue", "dark"]),
        # --- Kona Cotton Solids: Blues & Purples ---
        _fabric("Kona Sky", "#9CC5E3", tags=["blue", "pastel", "light"]),
        _fabric("Kona Cornflower", "#5D87B8", tags=["blue", "cool"]),
        _fabric("Kona Cobalt", "#1F56A5", tags=["blue", "bright", "cool"]),
        _fabric("Kona Navy", "#1B2A49", tags=["blue", "dark", "cool"]),
        _fabric("Kona Periwinkle", "#7A89C2", tags=["blue", "purple", "cool"]),
        _fabric("Kona Lavender", "#B9A5D1", tags=["purple", "pastel", "light"]),
        _fabric("Kona Plum", "#6B3869", tags=["purple", "dark"]),
        _fabric("Kona Eggplant", "#422245", tags=["purple", "dark"]),
        # --- Moda Bella Solids ---
        _fabric(
            "Bella Porcelain",
            "#F5F1E8",
            manufacturer="Moda",
            collection="Bella Solids",
            tags=["white", "cream", "neutral"],
        ),
        _fabric(
            "Bella Etchings Stone",
            "#B8B2A6",
            manufacturer="Moda",
            collection="Bella Solids",
            tags=["gray", "taupe", "neutral"],
        ),
        _fabric(
            "Bella Robin's Egg",
            "#8FC7CE",
            manufacturer="Moda",
            collection="Bella Solids",
            tags=["teal", "blue", "pastel"],
        ),
        _fabric(
            "Bella Admiral Blue",
            "#223A5E",
            manufacturer="Moda",
            collection="Bella Solids",
            tags=["blue", "navy", "dark"],
        ),
        _fabric(
            "Bella Barn Red",
            "#9B2C2C",
            manufacturer="Moda",
            collection="Bella Solids",
            tags=["red", "traditional", "warm"],
        ),
        _fabric(
            "Bella Mustard Seed",
            "#C99636",
            manufacturer="Moda",
            collection="Bella Solids",
            tags=["yellow", "gold", "warm"],
        ),
        _fabric(
            "Bella Olive Branch",
            "#63734C",
            manufacturer="Moda",
            collection="Bella Solids",
            tags=["green", "earth"],
        ),
        # --- Art Gallery Pure Solids ---
        _fabric(
            "AGF Pure Snow",
            "#FAF9F6",
            manufacturer="Art Gallery",
            collection="Pure Solids",
            tags=["white", "neutral", "light"],
        ),
        _fabric(
            "AGF Blush",
            "#EAB6B0",
            manufacturer="Art Gallery",
            collection="Pure Solids",
            tags=["pink", "peach", "pastel"],
        ),
        _fabric(
            "AGF Terracotta Tile",
            "#B95C42",
            manufacturer="Art Gallery",
            collection="Pure Solids",
            tags=["orange", "terracotta", "earth"],
        ),
        _fabric(
            "AGF Honey",
            "#DDA64B",
            manufacturer="Art Gallery",
            collection="Pure Solids",
            tags=["yellow", "gold", "warm"],
        ),
        _fabric(
            "AGF Pine Lullaby",
            "#3B5E53",
            manufacturer="Art Gallery",
            collection="Pure Solids",
            tags=["green", "teal", "muted"],
        ),
        _fabric(
            "AGF Denim Blues",
            "#4C6A87",
            manufacturer="Art Gallery",
            collection="Pure Solids",
            tags=["blue", "denim", "cool"],
        ),
        _fabric(
            "AGF Night Sea",
            "#21344D",
            manufacturer="Art Gallery",
            collection="Pure Solids",
            tags=["blue", "navy", "dark"],
        ),
        # --- Linen Blenders & 108" Widebacks ---
        _fabric(
            "Essex Linen Flax",
            "#C9BCA5",
            manufacturer="Robert Kaufman",
            collection="Essex Linen",
            fabric_type="blender",
            width_in=44.0,
            tags=["linen", "neutral", "woven"],
        ),
        _fabric(
            "Essex Linen Indigo",
            "#374B66",
            manufacturer="Robert Kaufman",
            collection="Essex Linen",
            fabric_type="blender",
            width_in=44.0,
            tags=["linen", "blue", "woven"],
        ),
        _fabric(
            "Kona Wideback Snow",
            "#F7F7F4",
            manufacturer="Robert Kaufman",
            collection="Kona 108\" Wideback",
            fabric_type="wideback",
            width_in=108.0,
            tags=["backing", "white", "wideback"],
        ),
        _fabric(
            "Kona Wideback Charcoal",
            "#3A3D40",
            manufacturer="Robert Kaufman",
            collection="Kona 108\" Wideback",
            fabric_type="wideback",
            width_in=108.0,
            tags=["backing", "gray", "wideback"],
        ),
    ]


def _checkerboard_patches(n: int) -> list[Patch]:
    step = 1.0 / n
    patches: list[Patch] = []
    idx = 0
    for row in range(n):
        for col in range(n):
            x0, x1 = col * step, (col + 1) * step
            y0, y1 = row * step, (row + 1) * step
            color_slot = 1 if (row + col) % 2 == 0 else 2
            patches.append(
                Patch(
                    patch_index=idx,
                    points=[(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
                    color_slot=color_slot,
                    shape_type="polygon",
                )
            )
            idx += 1
    return patches


def _paint(
    state: BlockDesignerState,
    pt: tuple[float, float],
    slot: int,
    *,
    sym: bool = False,
) -> None:
    idx = state.patch_index_at(pt)
    if idx is not None:
        state.paint_patch_slot(idx, slot, use_symmetry=sym)


def _builtin_from_designer(name: str, state: BlockDesignerState) -> Block:
    blk = state.to_block(name)
    blk.is_builtin = True
    return blk


@lru_cache(maxsize=1)
def _build_all_starter_blocks_cached() -> tuple[Block, ...]:
    blocks: list[Block] = [
        # 1. Solid Square
        Block(
            name="Solid Square",
            geometry_family="square",
            grid_cols=1,
            grid_rows=1,
            is_builtin=True,
            patches=[
                Patch(
                    patch_index=0,
                    points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                    color_slot=1,
                )
            ],
        ),
        # 2. Half-Square Triangle (HST)
        Block(
            name="Half-Square Triangle",
            geometry_family="square",
            grid_cols=1,
            grid_rows=1,
            is_builtin=True,
            patches=[
                Patch(
                    patch_index=0,
                    points=[(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)],
                    color_slot=1,
                ),
                Patch(
                    patch_index=1,
                    points=[(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                    color_slot=2,
                ),
            ],
        ),
        # 3. Quarter-Square Triangle (QST / Hourglass)
        Block(
            name="Quarter-Square Triangle",
            geometry_family="square",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            patches=[
                Patch(patch_index=0, points=[(0.0, 0.0), (1.0, 0.0), (0.5, 0.5)], color_slot=1),
                Patch(patch_index=1, points=[(1.0, 0.0), (1.0, 1.0), (0.5, 0.5)], color_slot=2),
                Patch(patch_index=2, points=[(1.0, 1.0), (0.0, 1.0), (0.5, 0.5)], color_slot=1),
                Patch(patch_index=3, points=[(0.0, 1.0), (0.0, 0.0), (0.5, 0.5)], color_slot=2),
            ],
        ),
        # 4. Nine-Patch
        Block(
            name="Nine-Patch",
            geometry_family="square",
            grid_cols=3,
            grid_rows=3,
            is_builtin=True,
            patches=_checkerboard_patches(3),
        ),
        # 5. Four-Patch
        Block(
            name="Four-Patch",
            geometry_family="square",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            patches=_checkerboard_patches(2),
        ),
        # 6. Sixteen-Patch
        Block(
            name="Sixteen-Patch",
            geometry_family="square",
            grid_cols=4,
            grid_rows=4,
            is_builtin=True,
            patches=_checkerboard_patches(4),
        ),
    ]

    # 7. Rail Fence (3 horizontal strips)
    s = BlockDesignerState(grid_cols=3, grid_rows=3)
    s.add_seam((0.0, 1.0 / 3.0), (1.0, 1.0 / 3.0))
    s.add_seam((0.0, 2.0 / 3.0), (1.0, 2.0 / 3.0))
    _paint(s, (0.5, 0.5), 2)
    _paint(s, (0.5, 0.85), 3)
    blocks.append(_builtin_from_designer("Rail Fence", s))

    # 8. Flying Geese
    s = BlockDesignerState(grid_cols=1, grid_rows=1)
    s.stamp_subunit(0, 0, SubUnitKind.FLYING_GEESE, rotation_deg=0)
    _paint(s, (0.5, 0.7), 2)
    blocks.append(_builtin_from_designer("Flying Geese", s))

    # 9. Pinwheel
    s = BlockDesignerState(grid_cols=2, grid_rows=2, symmetry=SymmetryMode.ROTATE_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    _paint(s, (0.15, 0.15), 2, sym=True)
    blocks.append(_builtin_from_designer("Pinwheel", s))

    # 10. Sawtooth Star
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.25, 0.0), (0.25, 1.0))
    s.add_seam((0.0, 0.25), (1.0, 0.25))
    s.add_seam((0.5, 0.0), (0.25, 0.25))
    s.add_seam((0.0, 0.5), (0.25, 0.25))
    _paint(s, (0.5, 0.18), 2, sym=True)
    _paint(s, (0.18, 0.5), 2, sym=True)
    _paint(s, (0.5, 0.5), 3)
    blocks.append(_builtin_from_designer("Sawtooth Star", s))

    # 11. Ohio Star
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.SQUARE)
    s.stamp_subunit(1, 0, SubUnitKind.QST)
    s.stamp_subunit(0, 1, SubUnitKind.QST)
    _paint(s, (0.5, 0.28), 2, sym=True)
    _paint(s, (0.28, 0.5), 2, sym=True)
    _paint(s, (0.5, 0.5), 3)
    blocks.append(_builtin_from_designer("Ohio Star", s))

    # 12. Churn Dash
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    s.stamp_subunit(1, 0, SubUnitKind.HALF_SPLIT, rotation_deg=0)
    s.stamp_subunit(0, 1, SubUnitKind.HALF_SPLIT, rotation_deg=90)
    _paint(s, (0.28, 0.28), 2, sym=True)
    _paint(s, (0.5, 0.25), 2, sym=True)
    _paint(s, (0.25, 0.5), 2, sym=True)
    blocks.append(_builtin_from_designer("Churn Dash", s))

    # 13. Shoo Fly
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    s.stamp_subunit(1, 1, SubUnitKind.SQUARE)
    _paint(s, (0.28, 0.28), 2, sym=True)
    _paint(s, (0.5, 0.5), 2)
    blocks.append(_builtin_from_designer("Shoo Fly", s))

    # 14. Economy Block (Square-in-a-Square)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.5, 0.0), (0.0, 0.5))
    s.add_seam((0.25, 0.25), (0.75, 0.25))
    s.add_seam((0.25, 0.25), (0.25, 0.75))
    _paint(s, (0.5, 0.15), 2, sym=True)
    _paint(s, (0.5, 0.5), 3)
    blocks.append(_builtin_from_designer("Economy Block", s))

    # 15. Diamond in a Square
    s = BlockDesignerState(grid_cols=2, grid_rows=2, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.5, 0.0), (0.0, 0.5))
    _paint(s, (0.5, 0.5), 2)
    blocks.append(_builtin_from_designer("Diamond in a Square", s))

    # 16. Log Cabin (5x5 spiraling logs around center hearth)
    s = BlockDesignerState(grid_cols=5, grid_rows=5)
    s.add_seam((0.4, 0.4), (0.6, 0.4))
    s.add_seam((0.6, 0.4), (0.6, 0.6))
    s.add_seam((0.6, 0.6), (0.4, 0.6))
    s.add_seam((0.4, 0.6), (0.4, 0.4))
    s.add_seam((0.4, 0.2), (0.4, 0.4))
    s.add_seam((0.6, 0.4), (0.8, 0.4))
    s.add_seam((0.6, 0.6), (0.6, 0.8))
    s.add_seam((0.2, 0.6), (0.4, 0.6))
    s.add_seam((0.2, 0.2), (0.8, 0.2))
    s.add_seam((0.8, 0.2), (0.8, 0.8))
    s.add_seam((0.8, 0.8), (0.2, 0.8))
    s.add_seam((0.2, 0.8), (0.2, 0.2))
    s.add_seam((0.2, 0.0), (0.2, 0.2))
    s.add_seam((0.8, 0.2), (1.0, 0.2))
    s.add_seam((0.8, 0.8), (0.8, 1.0))
    s.add_seam((0.0, 0.8), (0.2, 0.8))
    _paint(s, (0.5, 0.5), 3)
    for dark_pt in ((0.7, 0.55), (0.45, 0.7), (0.9, 0.55), (0.45, 0.9)):
        _paint(s, dark_pt, 2)
    blocks.append(_builtin_from_designer("Log Cabin", s))

    # 17. Courthouse Steps (5x5 balanced opposing steps around center hearth)
    s = BlockDesignerState(grid_cols=5, grid_rows=5)
    s.add_seam((0.4, 0.4), (0.6, 0.4))
    s.add_seam((0.6, 0.4), (0.6, 0.6))
    s.add_seam((0.6, 0.6), (0.4, 0.6))
    s.add_seam((0.4, 0.6), (0.4, 0.4))
    s.add_seam((0.4, 0.2), (0.4, 0.8))
    s.add_seam((0.6, 0.2), (0.6, 0.8))
    s.add_seam((0.2, 0.2), (0.8, 0.2))
    s.add_seam((0.2, 0.8), (0.8, 0.8))
    s.add_seam((0.2, 0.0), (0.2, 1.0))
    s.add_seam((0.8, 0.0), (0.8, 1.0))
    _paint(s, (0.5, 0.5), 3)
    for dark_pt in ((0.3, 0.5), (0.7, 0.5), (0.1, 0.5), (0.9, 0.5)):
        _paint(s, dark_pt, 2)
    blocks.append(_builtin_from_designer("Courthouse Steps", s))

    # 18. Friendship Star
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.ROTATE_4)
    s.stamp_subunit(0, 0, SubUnitKind.SQUARE)
    s.stamp_subunit(1, 0, SubUnitKind.HST, rotation_deg=0)
    _paint(s, (0.55, 0.25), 2, sym=True)
    _paint(s, (0.5, 0.5), 2)
    blocks.append(_builtin_from_designer("Friendship Star", s))

    # 19. Bow Tie
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    s.add_seam((0.5, 0.0), (0.5, 1.0))
    s.add_seam((0.0, 0.5), (1.0, 0.5))
    s.add_seam((0.5, 0.25), (0.75, 0.5))
    s.add_seam((0.25, 0.5), (0.5, 0.75))
    for pt in ((0.2, 0.2), (0.8, 0.8), (0.55, 0.45), (0.45, 0.55)):
        _paint(s, pt, 2)
    blocks.append(_builtin_from_designer("Bow Tie", s))

    # 20. Swiss Cross (Modern Plus)
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.SQUARE)
    _paint(s, (0.5, 0.5), 2)
    blocks.append(_builtin_from_designer("Swiss Cross", s))

    # 21. Broken Dishes (4-quadrant pinwheeling QSTs)
    s = BlockDesignerState(grid_cols=2, grid_rows=2, symmetry=SymmetryMode.ROTATE_4)
    s.stamp_subunit(0, 0, SubUnitKind.QST)
    _paint(s, (0.25, 0.1), 2, sym=True)
    _paint(s, (0.25, 0.4), 2, sym=True)
    blocks.append(_builtin_from_designer("Broken Dishes", s))

    # 22. Dutchman's Puzzle (4 pinwheeling pairs of Flying Geese)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.ROTATE_4)
    s.add_seam((0.5, 0.0), (0.5, 1.0))
    s.add_seam((0.0, 0.5), (1.0, 0.5))
    s.add_seam((0.0, 0.25), (0.5, 0.25))
    # Two stacked flying geese in top-left quadrant
    s.add_seam((0.0, 0.0), (0.25, 0.25))
    s.add_seam((0.5, 0.0), (0.25, 0.25))
    s.add_seam((0.0, 0.25), (0.25, 0.5))
    s.add_seam((0.5, 0.25), (0.25, 0.5))
    _paint(s, (0.25, 0.08), 2, sym=True)
    _paint(s, (0.25, 0.33), 3, sym=True)
    blocks.append(_builtin_from_designer("Dutchman's Puzzle", s))

    # 23. Bear's Paw (classic 3.5-unit proportion simplified on 4x4 grid)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    # Paw pad [0.0..0.5, 0.5..1.0] + sashing strip along right/top + 4 HST claws
    s.add_seam((0.0, 0.25), (0.75, 0.25))
    s.add_seam((0.0, 0.5), (0.75, 0.5))
    s.add_seam((0.5, 0.5), (0.5, 1.0))
    s.add_seam((0.75, 0.0), (0.75, 1.0))
    s.add_seam((0.25, 0.0), (0.25, 0.5))
    s.add_seam((0.5, 0.25), (0.5, 0.5))
    # 4 claws (HSTs along top [0..0.5, 0..0.25] and right [0.5..0.75, 0.25..0.75])
    s.add_seam((0.0, 0.25), (0.25, 0.0))
    s.add_seam((0.25, 0.25), (0.5, 0.0))
    s.add_seam((0.5, 0.25), (0.75, 0.5))
    s.add_seam((0.5, 0.75), (0.75, 0.75))
    s.add_seam((0.5, 0.5), (0.75, 0.75))
    # Paw pad + claws (slot 2), corner sashing accent (slot 3)
    _paint(s, (0.25, 0.75), 2)
    for claw_pt in ((0.2, 0.2), (0.45, 0.2), (0.55, 0.45), (0.55, 0.7)):
        _paint(s, claw_pt, 2)
    _paint(s, (0.85, 0.5), 3)
    blocks.append(_builtin_from_designer("Bear's Paw", s))

    # 24. Irish Chain (Single 5x5 alternating chain)
    s = BlockDesignerState(grid_cols=5, grid_rows=5)
    for k in range(1, 5):
        v = k * 0.2
        s.add_seam((v, 0.0), (v, 1.0))
        s.add_seam((0.0, v), (1.0, v))
    for r in range(5):
        for c in range(5):
            if (r + c) % 2 == 0:
                _paint(s, (c * 0.2 + 0.1, r * 0.2 + 0.1), 2)
    blocks.append(_builtin_from_designer("Irish Chain (Single)", s))

    # --- Creative Grids-style Straight-Line Specialty Trim Tool Blocks ---

    # 25. Pineapple Block (2-ring concentric diamond/strip trim-tool layout)
    s = BlockDesignerState(grid_cols=8, grid_rows=8, symmetry=SymmetryMode.MIRROR_4)
    # Center square [0.375..0.625]
    s.add_seam((0.375, 0.375), (0.625, 0.375))
    s.add_seam((0.375, 0.375), (0.375, 0.625))
    # Ring 1 diagonal corners & orthogonal bars
    s.add_seam((0.375, 0.25), (0.625, 0.25))
    s.add_seam((0.25, 0.375), (0.25, 0.625))
    s.add_seam((0.375, 0.25), (0.25, 0.375))
    s.add_seam((0.375, 0.25), (0.375, 0.375))
    s.add_seam((0.25, 0.375), (0.375, 0.375))
    # Ring 2 outer octagon & corner tips
    s.add_seam((0.25, 0.125), (0.75, 0.125))
    s.add_seam((0.125, 0.25), (0.125, 0.75))
    s.add_seam((0.25, 0.125), (0.125, 0.25))
    s.add_seam((0.25, 0.0), (0.25, 0.125))
    s.add_seam((0.0, 0.25), (0.125, 0.25))
    s.add_seam((0.25, 0.0), (0.0, 0.25))
    s.add_seam((0.25, 0.125), (0.375, 0.25))
    s.add_seam((0.125, 0.25), (0.25, 0.375))
    _paint(s, (0.5, 0.5), 3)  # center hearth
    _paint(s, (0.5, 0.31), 2, sym=True)  # ring 1 side strips
    _paint(s, (0.31, 0.5), 2, sym=True)
    _paint(s, (0.5, 0.06), 2, sym=True)  # outer straight strips
    _paint(s, (0.06, 0.5), 2, sym=True)
    _paint(s, (0.06, 0.06), 3, sym=True)  # corner triangles
    blocks.append(_builtin_from_designer("Pineapple Block", s))

    # 26. Cat's Cradle (asymmetric trim-tool unit)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    s.add_seam((0.0, 0.0), (1.0, 1.0))
    s.add_seam((0.0, 0.5), (0.5, 0.5))
    s.add_seam((0.5, 0.5), (0.5, 1.0))
    s.add_seam((0.5, 0.0), (1.0, 0.5))
    _paint(s, (0.25, 0.75), 2)  # corner square
    _paint(s, (0.65, 0.35), 2)  # main diagonal ribbon
    _paint(s, (0.85, 0.15), 3)  # top-right accent triangle
    blocks.append(_builtin_from_designer("Cat's Cradle", s))

    # 27. 2 Peaks in 1 (Triangle-in-a-Square — Storm at Sea companion)
    s = BlockDesignerState(grid_cols=2, grid_rows=2)
    s.add_seam((0.5, 0.0), (0.0, 1.0))
    s.add_seam((0.5, 0.0), (1.0, 1.0))
    _paint(s, (0.5, 0.65), 2)
    blocks.append(_builtin_from_designer("2 Peaks in 1", s))

    # 28. Wonky Log Cabin (tilted inner hearth + slanted concentric logs)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    # Tilted center hearth
    s.add_seam((0.40, 0.38), (0.62, 0.42))
    s.add_seam((0.62, 0.42), (0.58, 0.64))
    s.add_seam((0.58, 0.64), (0.36, 0.58))
    s.add_seam((0.36, 0.58), (0.40, 0.38))
    # Ring 1 slanted frame meeting hearth corners
    s.add_seam((0.20, 0.16), (0.84, 0.24))
    s.add_seam((0.84, 0.24), (0.78, 0.86))
    s.add_seam((0.78, 0.86), (0.14, 0.78))
    s.add_seam((0.14, 0.78), (0.20, 0.16))
    s.add_seam((0.40, 0.38), (0.42, 0.19))
    s.add_seam((0.62, 0.42), (0.82, 0.44))
    s.add_seam((0.58, 0.64), (0.56, 0.83))
    s.add_seam((0.36, 0.58), (0.16, 0.56))
    # Ring 2 logs to outer unit edges
    s.add_seam((0.20, 0.16), (0.20, 0.0))
    s.add_seam((0.84, 0.24), (1.0, 0.24))
    s.add_seam((0.78, 0.86), (0.78, 1.0))
    s.add_seam((0.14, 0.78), (0.0, 0.78))
    _paint(s, (0.50, 0.50), 3)
    for dark_pt in ((0.70, 0.62), (0.38, 0.72), (0.90, 0.60), (0.40, 0.92)):
        _paint(s, dark_pt, 2)
    blocks.append(_builtin_from_designer("Wonky Log Cabin", s))

    # 29. Spider Web (striped diagonal corner wedges)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    s.add_seam((0.25, 0.0), (0.0, 0.25))
    s.add_seam((0.50, 0.0), (0.0, 0.50))
    s.add_seam((0.75, 0.0), (0.0, 0.75))
    s.add_seam((1.0, 0.0), (0.0, 1.0))
    s.add_seam((1.0, 0.35), (0.35, 1.0))
    _paint(s, (0.08, 0.08), 3)  # web hub triangle
    _paint(s, (0.30, 0.08), 2)
    _paint(s, (0.80, 0.08), 2)
    _paint(s, (0.88, 0.88), 3)  # background corner
    blocks.append(_builtin_from_designer("Spider Web", s))

    # 30. Kitty Cornered (diagonal split with clipped opposing corners)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    s.add_seam((0.0, 0.0), (1.0, 1.0))
    s.add_seam((0.0, 0.5), (0.5, 0.0))
    s.add_seam((0.5, 1.0), (1.0, 0.5))
    _paint(s, (0.15, 0.15), 3)
    _paint(s, (0.85, 0.85), 3)
    _paint(s, (0.70, 0.30), 2)
    blocks.append(_builtin_from_designer("Kitty Cornered", s))

    # 31. Kaleidoscope (8-Slice Octagon Star)
    d = 1.0 - 1.0 / math.sqrt(2.0)  # ~0.2929 for regular octagon
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((d, 0.0), (0.0, d))
    s.add_seam((0.5, 0.5), (0.5, 0.0))
    s.add_seam((0.5, 0.5), (0.0, 0.5))
    s.add_seam((0.5, 0.5), (d / 2.0, d / 2.0))
    _paint(s, (0.42, 0.15), 2, sym=True)
    _paint(s, (0.05, 0.05), 3, sym=True)
    blocks.append(_builtin_from_designer("Kaleidoscope (8-Slice)", s))

    # 32. Snowball (Folded Corner Clipper)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.25, 0.0), (0.0, 0.25))
    _paint(s, (0.08, 0.08), 2, sym=True)
    blocks.append(_builtin_from_designer("Snowball", s))

    # 33. Half-Rectangle Triangle (Paired 2:1 Chevron)
    s = BlockDesignerState(grid_cols=2, grid_rows=2)
    s.add_seam((0.5, 0.0), (0.5, 1.0))
    s.add_seam((0.0, 0.0), (0.5, 1.0))
    s.add_seam((0.5, 1.0), (1.0, 0.0))
    _paint(s, (0.35, 0.25), 2)
    _paint(s, (0.65, 0.25), 2)
    blocks.append(_builtin_from_designer("Half-Rectangle Triangle", s))

    # 34. French Braid (chevron braid strips)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    s.add_seam((0.5, 0.0), (0.5, 1.0))
    s.add_seam((0.0, 0.0), (0.5, 0.5))
    s.add_seam((1.0, 0.0), (0.5, 0.5))
    s.add_seam((0.0, 0.35), (0.5, 0.85))
    s.add_seam((1.0, 0.35), (0.5, 0.85))
    s.add_seam((0.0, 0.70), (0.30, 1.0))
    s.add_seam((1.0, 0.70), (0.70, 1.0))
    _paint(s, (0.30, 0.12), 2)
    _paint(s, (0.70, 0.12), 3)
    _paint(s, (0.20, 0.45), 3)
    _paint(s, (0.80, 0.45), 2)
    _paint(s, (0.10, 0.90), 2)
    _paint(s, (0.90, 0.90), 3)
    blocks.append(_builtin_from_designer("French Braid", s))

    # 35. Scrap Crazy (5-piece angular crazy-quilt template)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    s.add_seam((0.0, 0.32), (1.0, 0.62))
    s.add_seam((0.38, 0.0), (0.64, 1.0))
    s.add_seam((0.0, 0.78), (0.54, 0.48))
    _paint(s, (0.18, 0.15), 2)
    _paint(s, (0.80, 0.20), 3)
    _paint(s, (0.20, 0.90), 4)
    _paint(s, (0.82, 0.82), 2)
    blocks.append(_builtin_from_designer("Scrap Crazy", s))

    # 36. Tumbling Block (60-degree isometric 3-diamond cube)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    cx, cy, r = 0.5, 0.5, 0.46
    hx = r * math.sqrt(3.0) / 2.0
    hy = r * 0.5
    top_v = (cx, cy - r)
    tr_v = (cx + hx, cy - hy)
    br_v = (cx + hx, cy + hy)
    bot_v = (cx, cy + r)
    bl_v = (cx - hx, cy + hy)
    tl_v = (cx - hx, cy - hy)
    for a, b in (
        (top_v, tr_v),
        (tr_v, br_v),
        (br_v, bot_v),
        (bot_v, bl_v),
        (bl_v, tl_v),
        (tl_v, top_v),
        ((cx, cy), top_v),
        ((cx, cy), br_v),
        ((cx, cy), bl_v),
        (tl_v, (0.0, 0.0)),
        (tr_v, (1.0, 0.0)),
        (br_v, (1.0, 1.0)),
        (bl_v, (0.0, 1.0)),
    ):
        s.add_seam(a, b)
    _paint(s, (0.50, 0.25), 2)  # light top face
    _paint(s, (0.35, 0.60), 3)  # medium left face
    _paint(s, (0.65, 0.60), 4)  # dark right face
    blocks.append(_builtin_from_designer("Tumbling Block", s))

    # 37. Mariner's Compass (8-Point Sharp Star)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    # 4 cardinal spines + 4 diagonal spines from center
    s.add_seam((0.5, 0.5), (0.5, 0.0))
    s.add_seam((0.5, 0.5), (0.0, 0.5))
    s.add_seam((0.5, 0.5), (0.12, 0.12))
    # Star point edges meeting inner collar
    s.add_seam((0.5, 0.0), (0.36, 0.36))
    s.add_seam((0.0, 0.5), (0.36, 0.36))
    s.add_seam((0.12, 0.12), (0.36, 0.36))
    s.add_seam((0.12, 0.12), (0.42, 0.26))
    s.add_seam((0.12, 0.12), (0.26, 0.42))
    _paint(s, (0.46, 0.18), 2, sym=True)  # cardinal star blades
    _paint(s, (0.18, 0.46), 2, sym=True)
    _paint(s, (0.28, 0.22), 3, sym=True)  # diagonal star blades
    _paint(s, (0.22, 0.28), 4, sym=True)
    blocks.append(_builtin_from_designer("Mariner's Compass", s))

    # 38. Curvy Log Cabin (thin/thick strips creating optical curves)
    s = BlockDesignerState(grid_cols=6, grid_rows=6)
    # Off-center hearth [0.24..0.44, 0.24..0.44]
    s.add_seam((0.24, 0.24), (0.44, 0.24))
    s.add_seam((0.44, 0.24), (0.44, 0.44))
    s.add_seam((0.44, 0.44), (0.24, 0.44))
    s.add_seam((0.24, 0.44), (0.24, 0.24))
    # Ring 1: thin top/left (0.12), thick bottom/right (0.28) -> [0.12..0.72, 0.12..0.72]
    s.add_seam((0.12, 0.12), (0.72, 0.12))
    s.add_seam((0.72, 0.12), (0.72, 0.72))
    s.add_seam((0.72, 0.72), (0.12, 0.72))
    s.add_seam((0.12, 0.72), (0.12, 0.12))
    s.add_seam((0.24, 0.12), (0.24, 0.24))
    s.add_seam((0.44, 0.24), (0.72, 0.24))
    s.add_seam((0.44, 0.44), (0.44, 0.72))
    s.add_seam((0.12, 0.44), (0.24, 0.44))
    # Ring 2: thin top/left (0.12), thick bottom/right (0.28) -> [0.0..1.0, 0.0..1.0]
    s.add_seam((0.12, 0.0), (0.12, 0.12))
    s.add_seam((0.72, 0.12), (1.0, 0.12))
    s.add_seam((0.72, 0.72), (0.72, 1.0))
    s.add_seam((0.0, 0.72), (0.12, 0.72))
    _paint(s, (0.34, 0.34), 3)  # hearth
    for thick_pt in ((0.58, 0.50), (0.30, 0.58), (0.86, 0.50), (0.40, 0.86)):
        _paint(s, thick_pt, 2)
    blocks.append(_builtin_from_designer("Curvy Log Cabin", s))

    # --- Curved Template Blocks (smooth multi-vertex circular arcs, exact area 1.0) ---

    # 39. Drunkard's Path (quarter-circle arc, r = 0.65)
    r_dp = 0.65
    dp_steps = 24
    dp_arc = [
        (
            r_dp * math.cos(0.5 * math.pi * i / dp_steps),
            r_dp * math.sin(0.5 * math.pi * i / dp_steps),
        )
        for i in range(dp_steps + 1)
    ]
    blocks.append(
        Block(
            name="Drunkard's Path",
            geometry_family="square",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            patches=[
                Patch(patch_index=0, points=[(0.0, 0.0), *dp_arc], color_slot=1),
                Patch(
                    patch_index=1,
                    points=[
                        (1.0, 0.0),
                        (1.0, 1.0),
                        (0.0, 1.0),
                        *reversed(dp_arc),
                    ],
                    color_slot=2,
                ),
            ],
        )
    )

    # 40. Orange Peel (pointed diagonal lens petal)
    op_steps = 20
    op_upper = [
        (
            math.cos(-0.5 * math.pi + 0.5 * math.pi * i / op_steps),
            1.0 + math.sin(-0.5 * math.pi + 0.5 * math.pi * i / op_steps),
        )
        for i in range(op_steps + 1)
    ]
    op_lower = [
        (
            1.0 + math.cos(math.pi - 0.5 * math.pi * i / op_steps),
            math.sin(math.pi - 0.5 * math.pi * i / op_steps),
        )
        for i in range(op_steps + 1)
    ]
    blocks.append(
        Block(
            name="Orange Peel",
            geometry_family="square",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            patches=[
                Patch(
                    patch_index=0,
                    points=[*op_upper, *reversed(op_lower[1:-1])],
                    color_slot=2,
                ),
                Patch(
                    patch_index=1,
                    points=[(1.0, 0.0), *reversed(op_upper)],
                    color_slot=1,
                ),
                Patch(
                    patch_index=2,
                    points=[(0.0, 1.0), *op_lower],
                    color_slot=1,
                ),
            ],
        )
    )

    # 41. Dresden Plate (12-Blade curved petal ring + circular center + 4 quadrant backgrounds)
    r_in, r_out = 0.16, 0.44
    n_blades = 12
    sub = 3  # arc subdivisions per blade
    dresden_patches: list[Patch] = []
    inner_ring: list[tuple[float, float]] = []
    outer_ring: list[tuple[float, float]] = []
    total_pts = n_blades * sub
    for i in range(total_pts):
        ang = 2.0 * math.pi * i / total_pts
        inner_ring.append((0.5 + r_in * math.cos(ang), 0.5 + r_in * math.sin(ang)))
        outer_ring.append((0.5 + r_out * math.cos(ang), 0.5 + r_out * math.sin(ang)))

    # Center button circle (slot 3)
    dresden_patches.append(Patch(patch_index=0, points=list(inner_ring), color_slot=3))
    # 12 alternating curved blades (slots 1 & 2)
    p_idx = 1
    for b in range(n_blades):
        i0 = b * sub
        i1 = (b + 1) * sub
        blade_outer = [outer_ring[k % total_pts] for k in range(i0, i1 + 1)]
        blade_inner = [inner_ring[k % total_pts] for k in range(i1, i0 - 1, -1)]
        dresden_patches.append(
            Patch(
                patch_index=p_idx,
                points=[*blade_outer, *blade_inner],
                color_slot=1 if b % 2 == 0 else 2,
            )
        )
        p_idx += 1
    # 4 quadrant background pieces spanning outer ring cleanly to unit square corners (slot 4)
    q_step = total_pts // 4
    quad_corners = [
        ((1.0, 0.5), (1.0, 1.0), (0.5, 1.0)),
        ((0.5, 1.0), (0.0, 1.0), (0.0, 0.5)),
        ((0.0, 0.5), (0.0, 0.0), (0.5, 0.0)),
        ((0.5, 0.0), (1.0, 0.0), (1.0, 0.5)),
    ]
    for q in range(4):
        i0 = q * q_step
        i1 = (q + 1) * q_step
        arc_rev = [outer_ring[k % total_pts] for k in range(i1, i0 - 1, -1)]
        dresden_patches.append(
            Patch(
                patch_index=p_idx,
                points=[*quad_corners[q], *arc_rev],
                color_slot=4,
            )
        )
        p_idx += 1
    blocks.append(
        Block(
            name="Dresden Plate (12-Blade)",
            geometry_family="square",
            grid_cols=4,
            grid_rows=4,
            is_builtin=True,
            patches=dresden_patches,
        )
    )

    # 42. Clamshell (interlocking scalloped shell arcs)
    cs_half = 12
    # Upper semicircle (0, 0.5) -> (0.5, 0) -> (1, 0.5)
    top_left_arc = [
        (
            0.5 + 0.5 * math.cos(math.pi + 0.5 * math.pi * i / cs_half),
            0.5 + 0.5 * math.sin(math.pi + 0.5 * math.pi * i / cs_half),
        )
        for i in range(cs_half + 1)
    ]
    top_right_arc = [
        (
            0.5 + 0.5 * math.cos(1.5 * math.pi + 0.5 * math.pi * i / cs_half),
            0.5 + 0.5 * math.sin(1.5 * math.pi + 0.5 * math.pi * i / cs_half),
        )
        for i in range(cs_half + 1)
    ]
    # Lower-left quarter-circle (0, 0.5) -> (0.5, 1.0)
    bot_left_arc = [
        (
            0.5 * math.cos(-0.5 * math.pi + 0.5 * math.pi * i / cs_half),
            1.0 + 0.5 * math.sin(-0.5 * math.pi + 0.5 * math.pi * i / cs_half),
        )
        for i in range(cs_half + 1)
    ]
    # Lower-right quarter-circle (0.5, 1.0) -> (1.0, 0.5)
    bot_right_arc = [
        (
            1.0 + 0.5 * math.cos(math.pi + 0.5 * math.pi * i / cs_half),
            1.0 + 0.5 * math.sin(math.pi + 0.5 * math.pi * i / cs_half),
        )
        for i in range(cs_half + 1)
    ]
    blocks.append(
        Block(
            name="Clamshell",
            geometry_family="square",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            patches=[
                Patch(
                    patch_index=0,
                    points=[(0.0, 0.0), *reversed(top_left_arc)],
                    color_slot=1,
                ),
                Patch(
                    patch_index=1,
                    points=[(1.0, 0.0), *reversed(top_right_arc)],
                    color_slot=1,
                ),
                Patch(
                    patch_index=2,
                    points=[
                        *top_left_arc,
                        *top_right_arc[1:],
                        *reversed(bot_right_arc[:-1]),
                        *reversed(bot_left_arc[1:-1]),
                    ],
                    color_slot=2,
                ),
                Patch(
                    patch_index=3,
                    points=[(0.0, 1.0), *bot_left_arc],
                    color_slot=3,
                ),
                Patch(
                    patch_index=4,
                    points=[(1.0, 1.0), *bot_right_arc],
                    color_slot=3,
                ),
            ],
        )
    )

    return tuple(blocks)


def builtin_starter_blocks() -> list[Block]:
    """Return fresh copies of all 42 built-in classic & specialty quilt block templates."""
    import copy

    return [copy.deepcopy(b) for b in _build_all_starter_blocks_cached()]


@lru_cache(maxsize=1)
def _build_starter_fpp_patterns_cached() -> tuple[FPPPattern, ...]:
    """Curated built-in multi-section & single-section starter FPP patterns (zero Y-seams)."""
    patterns: list[FPPPattern] = []

    # 1. Flying Geese Stack (1 Section: A, 12 pieces — classic single-section linear FPP)
    geese_pieces: list[FPPPiece] = []
    num = 1
    for i in range(4):
        y0 = i * 0.25
        y1 = (i + 1) * 0.25
        # Center goose triangle sewn first, then left sky, then right sky
        geese_pieces.append(
            FPPPiece(
                piece_number=num,
                points=[(0.5, y0), (1.0, y1), (0.0, y1)],
                color_slot=1 if i % 2 == 0 else 3,
            )
        )
        num += 1
        geese_pieces.append(
            FPPPiece(
                piece_number=num,
                points=[(0.0, y0), (0.5, y0), (0.0, y1)],
                color_slot=2,
            )
        )
        num += 1
        geese_pieces.append(
            FPPPiece(
                piece_number=num,
                points=[(0.5, y0), (1.0, y0), (1.0, y1)],
                color_slot=2,
            )
        )
        num += 1
    patterns.append(
        FPPPattern(
            name="Flying Geese Stack (FPP)",
            width_in=6.0,
            height_in=12.0,
            is_builtin=True,
            notes="Classic 4-tier paper-pieced Flying Geese unit (single section A).",
            sections=[
                FPPSection(
                    id="sec_a",
                    label="A",
                    width_in=6.0,
                    height_in=12.0,
                    pieces=geese_pieces,
                )
            ],
        )
    )

    # 2. Origami Heart (2 Sections: Left half A + Right half B — clean 2-section join)
    left_heart = FPPSection(
        id="sec_a",
        label="A",
        width_in=12.0,
        height_in=12.0,
        pieces=[
            FPPPiece(1, [(0.0, 0.35), (0.5, 0.35), (0.5, 0.90)], color_slot=1),
            FPPPiece(2, [(0.0, 0.35), (0.5, 0.90), (0.0, 0.90)], color_slot=2),
            FPPPiece(3, [(0.0, 0.90), (0.5, 0.90), (0.5, 1.0), (0.0, 1.0)], color_slot=2),
            FPPPiece(4, [(0.0, 0.35), (0.25, 0.12), (0.5, 0.35)], color_slot=1),
            FPPPiece(5, [(0.0, 0.12), (0.25, 0.12), (0.0, 0.35)], color_slot=2),
            FPPPiece(6, [(0.25, 0.12), (0.5, 0.12), (0.5, 0.35)], color_slot=2),
            FPPPiece(7, [(0.0, 0.0), (0.5, 0.0), (0.5, 0.12), (0.0, 0.12)], color_slot=2),
        ],
    )
    right_heart = FPPSection(
        id="sec_b",
        label="B",
        width_in=12.0,
        height_in=12.0,
        pieces=[
            FPPPiece(1, [(0.5, 0.35), (1.0, 0.35), (0.5, 0.90)], color_slot=3),
            FPPPiece(2, [(1.0, 0.35), (1.0, 0.90), (0.5, 0.90)], color_slot=2),
            FPPPiece(3, [(0.5, 0.90), (1.0, 0.90), (1.0, 1.0), (0.5, 1.0)], color_slot=2),
            FPPPiece(4, [(0.5, 0.35), (0.75, 0.12), (1.0, 0.35)], color_slot=3),
            FPPPiece(5, [(0.5, 0.12), (0.75, 0.12), (0.5, 0.35)], color_slot=2),
            FPPPiece(6, [(0.75, 0.12), (1.0, 0.12), (1.0, 0.35)], color_slot=2),
            FPPPiece(7, [(0.5, 0.0), (1.0, 0.0), (1.0, 0.12), (0.5, 0.12)], color_slot=2),
        ],
    )
    patterns.append(
        FPPPattern(
            name="Origami Heart (2-Section FPP)",
            width_in=12.0,
            height_in=12.0,
            is_builtin=True,
            notes="Two mirrored FPP halves (A & B) joined along the vertical center seam.",
            sections=[left_heart, right_heart],
        )
    )

    # 3. Evergreen Pine Tree (3 Horizontal Sections: Top A, Lower Boughs B, Trunk C)
    tree_a = FPPSection(
        id="sec_a",
        label="A",
        width_in=10.0,
        height_in=12.0,
        pieces=[
            FPPPiece(1, [(0.5, 0.05), (0.82, 0.45), (0.18, 0.45)], color_slot=1),
            FPPPiece(2, [(0.0, 0.05), (0.5, 0.05), (0.18, 0.45), (0.0, 0.45)], color_slot=2),
            FPPPiece(3, [(0.5, 0.05), (1.0, 0.05), (1.0, 0.45), (0.82, 0.45)], color_slot=2),
            FPPPiece(4, [(0.0, 0.0), (1.0, 0.0), (1.0, 0.05), (0.0, 0.05)], color_slot=2),
        ],
    )
    tree_b = FPPSection(
        id="sec_b",
        label="B",
        width_in=10.0,
        height_in=12.0,
        pieces=[
            FPPPiece(1, [(0.5, 0.45), (0.92, 0.80), (0.08, 0.80)], color_slot=3),
            FPPPiece(2, [(0.0, 0.45), (0.5, 0.45), (0.08, 0.80), (0.0, 0.80)], color_slot=2),
            FPPPiece(3, [(0.5, 0.45), (1.0, 0.45), (1.0, 0.80), (0.92, 0.80)], color_slot=2),
        ],
    )
    tree_c = FPPSection(
        id="sec_c",
        label="C",
        width_in=10.0,
        height_in=12.0,
        pieces=[
            FPPPiece(1, [(0.42, 0.80), (0.58, 0.80), (0.58, 1.0), (0.42, 1.0)], color_slot=4),
            FPPPiece(2, [(0.0, 0.80), (0.42, 0.80), (0.42, 1.0), (0.0, 1.0)], color_slot=2),
            FPPPiece(3, [(0.58, 0.80), (1.0, 0.80), (1.0, 1.0), (0.58, 1.0)], color_slot=2),
        ],
    )
    patterns.append(
        FPPPattern(
            name="Evergreen Pine Tree (3-Section FPP)",
            width_in=10.0,
            height_in=12.0,
            is_builtin=True,
            notes="Three stacked horizontal FPP sections (Top A, Lower Boughs B, Trunk C).",
            sections=[tree_a, tree_b, tree_c],
        )
    )

    # 4. Compass Quarter Starburst (4 Quadrant Sections: A, B, C, D)
    def _quad_ray_section(
        sec_id: str, lbl: str, x0: float, y0: float, x1: float, y1: float, cx: float, cy: float
    ) -> FPPSection:
        # Three crisp rays radiating from center corner (cx, cy) to opposite corner
        ox = x1 if cx == x0 else x0
        oy = y1 if cy == y0 else y0
        p1 = [(cx, cy), (ox, cy), (ox, (cy + oy) / 2.0)]
        p2 = [(cx, cy), (ox, (cy + oy) / 2.0), (ox, oy)]
        p3 = [(cx, cy), (ox, oy), ((cx + ox) / 2.0, oy)]
        p4 = [(cx, cy), ((cx + ox) / 2.0, oy), (cx, oy)]
        return FPPSection(
            id=sec_id,
            label=lbl,
            width_in=12.0,
            height_in=12.0,
            pieces=[
                FPPPiece(1, p1, color_slot=1),
                FPPPiece(2, p2, color_slot=2),
                FPPPiece(3, p3, color_slot=3),
                FPPPiece(4, p4, color_slot=2),
            ],
        )

    patterns.append(
        FPPPattern(
            name="Compass Starburst (4-Section FPP)",
            width_in=12.0,
            height_in=12.0,
            is_builtin=True,
            notes="Four radial quadrants (A–D) that join cleanly into a 16-ray compass star.",
            sections=[
                _quad_ray_section("sec_a", "A", 0.0, 0.0, 0.5, 0.5, 0.5, 0.5),
                _quad_ray_section("sec_b", "B", 0.5, 0.0, 1.0, 0.5, 0.5, 0.5),
                _quad_ray_section("sec_c", "C", 0.0, 0.5, 0.5, 1.0, 0.5, 0.5),
                _quad_ray_section("sec_d", "D", 0.5, 0.5, 1.0, 1.0, 0.5, 0.5),
            ],
        )
    )

    return tuple(patterns)


def builtin_starter_fpp_patterns() -> list[FPPPattern]:
    """Return fresh copies of built-in starter Foundation Paper Piecing patterns."""
    import copy

    return [copy.deepcopy(p) for p in _build_starter_fpp_patterns_cached()]
