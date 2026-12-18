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
from gracie_blue.storage.starter_blocks_extra import build_extra_starter_blocks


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
    """Build the curated 16 built-in classic quilt block templates.

    Color slot convention across built-in blocks:
    - Slot 1: primary / foreground (renders Indigo by default)
    - Slot 2: background / secondary (renders Snow by default)
    - Slot 3: center / accent (renders Ochre by default)
    """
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
        # 4. Four-Patch
        Block(
            name="Four-Patch",
            geometry_family="square",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            patches=_checkerboard_patches(2),
        ),
        # 5. Nine-Patch
        Block(
            name="Nine-Patch",
            geometry_family="square",
            grid_cols=3,
            grid_rows=3,
            is_builtin=True,
            patches=_checkerboard_patches(3),
        ),
    ]

    # 6. Rail Fence (3 horizontal strips)
    s = BlockDesignerState(grid_cols=3, grid_rows=3)
    s.add_seam((0.0, 1.0 / 3.0), (1.0, 1.0 / 3.0))
    s.add_seam((0.0, 2.0 / 3.0), (1.0, 2.0 / 3.0))
    _paint(s, (0.5, 0.5), 2)
    _paint(s, (0.5, 0.85), 3)
    blocks.append(_builtin_from_designer("Rail Fence", s))

    # 7. Flying Geese (primary goose pointing up + 2 background sky corners)
    s = BlockDesignerState(grid_cols=1, grid_rows=1)
    s.stamp_subunit(0, 0, SubUnitKind.FLYING_GEESE, rotation_deg=0)
    _paint(s, (0.15, 0.25), 2)
    _paint(s, (0.85, 0.25), 2)
    blocks.append(_builtin_from_designer("Flying Geese", s))

    # 8. Pinwheel (4 spinning HST blades radiating from the center)
    s = BlockDesignerState(grid_cols=2, grid_rows=2, symmetry=SymmetryMode.ROTATE_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=90)
    _paint(s, (0.15, 0.35), 2, sym=True)
    blocks.append(_builtin_from_designer("Pinwheel", s))

    # 9. Sawtooth Star (4x4 authentic 8-point star: 4 corners + 4 flying geese + 2x2 center)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.25, 0.0), (0.25, 1.0))
    s.add_seam((0.0, 0.25), (1.0, 0.25))
    # Flying geese notches along each side create 8 outward-pointing star tips
    s.add_seam((0.25, 0.0), (0.5, 0.25))
    s.add_seam((0.0, 0.25), (0.25, 0.5))
    _paint(s, (0.125, 0.125), 2, sym=True)  # 4 background corners
    _paint(s, (0.5, 0.08), 2, sym=True)  # top/bottom background V-notches
    _paint(s, (0.08, 0.5), 2, sym=True)  # left/right background V-notches
    _paint(s, (0.5, 0.5), 3)  # accent center square
    blocks.append(_builtin_from_designer("Sawtooth Star", s))

    # 10. Ohio Star (3x3: 4 background corners + 4 QST star-point units + accent center)
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.SQUARE)
    s.stamp_subunit(1, 0, SubUnitKind.QST)
    s.stamp_subunit(0, 1, SubUnitKind.QST)
    _paint(s, (0.15, 0.15), 2, sym=True)  # 4 background corners
    _paint(s, (0.5, 0.06), 2, sym=True)  # top/bottom outer QST background triangles
    _paint(s, (0.06, 0.5), 2, sym=True)  # left/right outer QST background triangles
    _paint(s, (0.5, 0.28), 2, sym=True)  # top/bottom inner QST background triangles
    _paint(s, (0.28, 0.5), 2, sym=True)  # left/right inner QST background triangles
    _paint(s, (0.5, 0.5), 3)  # accent center square
    blocks.append(_builtin_from_designer("Ohio Star", s))

    # 11. Churn Dash (3x3: 4 corner HSTs + 4 outer dash bars around open background center)
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    s.stamp_subunit(1, 0, SubUnitKind.HALF_SPLIT, rotation_deg=0)
    s.stamp_subunit(0, 1, SubUnitKind.HALF_SPLIT, rotation_deg=90)
    _paint(s, (0.08, 0.08), 2, sym=True)  # 4 outer corner background triangles
    _paint(s, (0.5, 0.25), 2, sym=True)  # top/bottom inner background bars
    _paint(s, (0.25, 0.5), 2, sym=True)  # left/right inner background bars
    _paint(s, (0.5, 0.5), 2)  # center background square
    blocks.append(_builtin_from_designer("Churn Dash", s))

    # 12. Shoo Fly (3x3: 4 corner HSTs pointing to a contrasting center square)
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    s.stamp_subunit(1, 1, SubUnitKind.SQUARE)
    _paint(s, (0.08, 0.08), 2, sym=True)  # 4 outer corner background triangles
    _paint(s, (0.5, 0.15), 2, sym=True)  # top/bottom background side squares
    _paint(s, (0.15, 0.5), 2, sym=True)  # left/right background side squares
    blocks.append(_builtin_from_designer("Shoo Fly", s))

    # 13. Economy Block (Square-in-a-Square-in-a-Square)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.5, 0.0), (0.0, 0.5))
    s.add_seam((0.25, 0.25), (0.75, 0.25))
    s.add_seam((0.25, 0.25), (0.25, 0.75))
    _paint(s, (0.5, 0.15), 2, sym=True)  # top/bottom middle diamond triangles
    _paint(s, (0.15, 0.5), 2, sym=True)  # left/right middle diamond triangles
    _paint(s, (0.5, 0.5), 3)  # center square
    blocks.append(_builtin_from_designer("Economy Block", s))

    # 14. Snowball (Folded-corner octagon)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.25, 0.0), (0.0, 0.25))
    _paint(s, (0.08, 0.08), 2, sym=True)
    blocks.append(_builtin_from_designer("Snowball", s))

    # 15. Log Cabin (5x5 spiraling logs around center hearth)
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
    for light_pt in ((0.7, 0.55), (0.45, 0.7), (0.9, 0.55), (0.45, 0.9)):
        _paint(s, light_pt, 2)
    blocks.append(_builtin_from_designer("Log Cabin", s))

    # 16. Drunkard's Path (smooth quarter-circle arc, r = 0.65)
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

    # 17. Flying Geese (2:1) — classic rectangular 2:1 flying goose unit
    blocks.append(
        Block(
            name="Flying Geese (2:1)",
            geometry_family="square",
            grid_cols=2,
            grid_rows=1,
            is_builtin=True,
            suggested_size_in=8.0,
            suggested_height_in=4.0,
            min_size_in=4.0,
            min_height_in=2.0,
            patches=[
                Patch(patch_index=0, points=[(0.0, 0.0), (0.5, 0.0), (0.0, 1.0)], color_slot=2),
                Patch(patch_index=1, points=[(0.5, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=1),
                Patch(patch_index=2, points=[(0.5, 0.0), (1.0, 0.0), (1.0, 1.0)], color_slot=2),
            ],
        )
    )

    # 18. Brick Tile (2:1) — clean solid 2:1 rectangle for subway/brick & strip layouts
    blocks.append(
        Block(
            name="Brick Tile (2:1)",
            geometry_family="square",
            grid_cols=2,
            grid_rows=1,
            is_builtin=True,
            suggested_size_in=8.0,
            suggested_height_in=4.0,
            min_size_in=4.0,
            min_height_in=2.0,
            patches=[
                Patch(
                    patch_index=0,
                    points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                    color_slot=1,
                ),
            ],
        )
    )

    # 19. Tall House (3:4) — traditional vertical house block with 45° gable roof & centered door
    t1 = 1.0 / 3.0
    t2 = 2.0 / 3.0
    blocks.append(
        Block(
            name="Tall House (3:4)",
            geometry_family="square",
            grid_cols=3,
            grid_rows=4,
            is_builtin=True,
            suggested_size_in=9.0,
            suggested_height_in=12.0,
            min_size_in=6.0,
            min_height_in=8.0,
            patches=[
                Patch(patch_index=0, points=[(0.0, 0.0), (0.5, 0.0), (0.0, 0.375)], color_slot=2),
                Patch(patch_index=1, points=[(0.5, 0.0), (1.0, 0.375), (0.0, 0.375)], color_slot=3),
                Patch(patch_index=2, points=[(0.5, 0.0), (1.0, 0.0), (1.0, 0.375)], color_slot=2),
                Patch(
                    patch_index=3,
                    points=[(0.0, 0.375), (1.0, 0.375), (1.0, 0.5), (0.0, 0.5)],
                    color_slot=1,
                ),
                Patch(
                    patch_index=4,
                    points=[(0.0, 0.5), (t1, 0.5), (t1, 1.0), (0.0, 1.0)],
                    color_slot=1,
                ),
                Patch(
                    patch_index=5,
                    points=[(t1, 0.5), (t2, 0.5), (t2, 1.0), (t1, 1.0)],
                    color_slot=3,
                ),
                Patch(
                    patch_index=6,
                    points=[(t2, 0.5), (1.0, 0.5), (1.0, 1.0), (t2, 1.0)],
                    color_slot=1,
                ),
            ],
        )
    )

    # 20. Hexagon Star (Hex) — classic 6-pointed star inside a pointy-top hexagon (12 patches)
    hex_v = [
        (0.5, 0.0),
        (1.0, 0.25),
        (1.0, 0.75),
        (0.5, 1.0),
        (0.0, 0.75),
        (0.0, 0.25),
    ]
    hex_c = (0.5, 0.5)
    hex_notches = [
        (
            0.5 * (hex_c[0] + 0.5 * (hex_v[i][0] + hex_v[(i + 1) % 6][0])),
            0.5 * (hex_c[1] + 0.5 * (hex_v[i][1] + hex_v[(i + 1) % 6][1])),
        )
        for i in range(6)
    ]
    hex_star_patches: list[Patch] = []
    for i in range(6):
        hex_star_patches.append(
            Patch(
                patch_index=i,
                points=[hex_c, hex_notches[(i - 1) % 6], hex_v[i], hex_notches[i]],
                color_slot=1 if i % 2 == 0 else 3,
            )
        )
    for i in range(6):
        hex_star_patches.append(
            Patch(
                patch_index=6 + i,
                points=[hex_v[i], hex_v[(i + 1) % 6], hex_notches[i]],
                color_slot=2,
            )
        )
    blocks.append(
        Block(
            name="Hexagon Star (Hex)",
            geometry_family="hex",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            suggested_size_in=8.0,
            suggested_height_in=9.25,
            min_size_in=4.0,
            min_height_in=4.5,
            patches=hex_star_patches,
        )
    )

    # 21. Kaleidoscope Wedge (60° Tri) — 4 equilateral sub-triangles (forms 6-point kaleidoscopes)
    blocks.append(
        Block(
            name="Kaleidoscope Wedge (60° Tri)",
            geometry_family="triangle",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            suggested_size_in=8.0,
            suggested_height_in=7.0,
            min_size_in=4.0,
            min_height_in=3.5,
            patches=[
                Patch(patch_index=0, points=[(0.5, 0.0), (0.75, 0.5), (0.25, 0.5)], color_slot=1),
                Patch(patch_index=1, points=[(0.25, 0.5), (0.75, 0.5), (0.5, 1.0)], color_slot=3),
                Patch(patch_index=2, points=[(0.25, 0.5), (0.5, 1.0), (0.0, 1.0)], color_slot=2),
                Patch(patch_index=3, points=[(0.75, 0.5), (1.0, 1.0), (0.5, 1.0)], color_slot=2),
            ],
        )
    )

    # 22. Tumbling Star (60° Dia) — 2x2 pieced Lone Star / nested 60° diamond
    blocks.append(
        Block(
            name="Tumbling Star (60° Dia)",
            geometry_family="diamond",
            grid_cols=2,
            grid_rows=2,
            is_builtin=True,
            suggested_size_in=6.0,
            suggested_height_in=10.5,
            min_size_in=3.0,
            min_height_in=5.25,
            patches=[
                Patch(
                    patch_index=0,
                    points=[(0.5, 0.0), (0.75, 0.25), (0.5, 0.5), (0.25, 0.25)],
                    color_slot=1,
                ),
                Patch(
                    patch_index=1,
                    points=[(0.75, 0.25), (1.0, 0.5), (0.75, 0.75), (0.5, 0.5)],
                    color_slot=3,
                ),
                Patch(
                    patch_index=2,
                    points=[(0.5, 0.5), (0.75, 0.75), (0.5, 1.0), (0.25, 0.75)],
                    color_slot=1,
                ),
                Patch(
                    patch_index=3,
                    points=[(0.25, 0.25), (0.5, 0.5), (0.25, 0.75), (0.0, 0.5)],
                    color_slot=2,
                ),
            ],
        )
    )

    # Assign ruler-friendly suggested & minimum sewable sizes for all 16 built-in square blocks
    starter_sizes: dict[str, tuple[float, float]] = {
        "Solid Square": (2.0, 6.0),
        "Half-Square Triangle": (2.0, 6.0),
        "Quarter-Square Triangle": (3.0, 6.0),
        "Four-Patch": (3.0, 6.0),
        "Nine-Patch": (4.5, 9.0),
        "Rail Fence": (4.5, 9.0),
        "Flying Geese": (3.0, 6.0),
        "Pinwheel": (4.0, 8.0),
        "Sawtooth Star": (6.0, 12.0),
        "Ohio Star": (6.0, 12.0),
        "Churn Dash": (6.0, 9.0),
        "Shoo Fly": (4.5, 9.0),
        "Economy Block": (6.0, 12.0),
        "Snowball": (4.0, 8.0),
        "Log Cabin": (5.0, 10.0),
        "Drunkard's Path": (4.0, 6.0),
    }
    for blk in blocks:
        if blk.name in starter_sizes:
            blk.min_size_in, blk.suggested_size_in = starter_sizes[blk.name]

    blocks.extend(build_extra_starter_blocks())
    return tuple(blocks)


def builtin_starter_blocks() -> list[Block]:
    """Return fresh copies of the curated built-in classic quilt block templates."""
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


def builtin_starter_palettes() -> list[tuple[str, str, list[tuple[str, str, str]]]]:
    """Return curated starter ColorPalette blueprints ``(name, notes, entries)``.

    Each entry tuple is ``(fabric_name, fallback_hex, role)``.
    """
    return [
        (
            "Gracie Indigo & Linen",
            "Signature crisp indigo blues paired with warm linen whites and slate accents.",
            [
                ("Kona Snow", "#F7F7F4", "Background"),
                ("Kona Indigo", "#2B4C7E", "Primary Dark"),
                ("Kona Slate", "#6B8299", "Medium Accent"),
                ("Kona Bone", "#EDE9DF", "Secondary Light"),
                ("Kona Pepper", "#4A4E52", "Anchor Contrast"),
            ],
        ),
        (
            "Autumn Harvest",
            "Warm terracotta, golden ochre, sage botanicals, and cream grounding neutrals.",
            [
                ("Kona Natural", "#E6DEC8", "Background"),
                ("Kona Terracotta", "#C45B43", "Hero Warm"),
                ("Kona Ochre", "#C88A2B", "Gold Accent"),
                ("Kona Sage", "#7A9A7E", "Muted Leaf"),
                ("Kona Espresso", "#4B362A", "Deep Contrast"),
            ],
        ),
        (
            "Modern High-Contrast",
            "Clean graphic white and charcoal contrast with warm butter and terracotta pops.",
            [
                ("Kona White", "#FFFFFF", "Background"),
                ("Kona Black", "#1C1D1F", "Graphic Dark"),
                ("Kona Fog", "#D5D9DC", "Cool Light"),
                ("Kona Butter", "#F2D479", "Bright Pop"),
                ("Kona Terracotta", "#C45B43", "Focal Accent"),
            ],
        ),
        (
            "Coastal Meadow",
            "Soft sunlit butter, sea-slate blues, sage greens, and sandy neutrals.",
            [
                ("Kona Snow", "#F7F7F4", "Light Base"),
                ("Kona Sand", "#D6C5A9", "Warm Neutral"),
                ("Kona Sage", "#7A9A7E", "Mid Green"),
                ("Kona Slate", "#6B8299", "Sea Blue"),
                ("Kona Indigo", "#2B4C7E", "Deep Navy"),
            ],
        ),
        (
            "Warm Studio Neutrals",
            "Monochromatic low-volume neutrals from crisp bone to deep espresso charcoal.",
            [
                ("Kona White", "#FFFFFF", "Highlight"),
                ("Kona Bone", "#EDE9DF", "Low Volume"),
                ("Kona Driftwood", "#9E8B78", "Warm Taupe"),
                ("Kona Charcoal", "#3A3D40", "Deep Gray"),
                ("Kona Espresso", "#4B362A", "Dark Brown"),
            ],
        ),
    ]
