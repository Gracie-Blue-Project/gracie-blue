"""Generate curated showcase example quilts in ``examples/`` using built-in blocks & fabrics.

Run with:
    uv run python scripts/generate_examples.py
"""

from __future__ import annotations

import copy
import math
from pathlib import Path

from gracie_blue.geometry import (
    add_stacked_border_layer,
    create_grid_geometry,
    grid_bounds_in,
    sync_document_layout,
    wedding_ring_region_kind,
)
from gracie_blue.models import (
    Block,
    BorderWidths,
    CellPlacement,
    Fabric,
    FloatingBlock,
    FPPLayer,
    FPPPattern,
    GridLayer,
    GridSpec,
    ProjectSpecCard,
    QuiltDocument,
    QuiltingOverlaySpec,
)
from gracie_blue.operations.colorways import save_colorway
from gracie_blue.storage import LibraryRepository, save_project


class _Catalog:
    """Lookup helper for built-in blocks, fabrics, and FPP patterns."""

    def __init__(self, repo: LibraryRepository) -> None:
        self.blocks: dict[str, Block] = {b.name: b for b in repo.list_blocks()}
        self.fabrics: dict[str, Fabric] = {f.name: f for f in repo.list_fabrics()}
        self.fpps: dict[str, FPPPattern] = {p.name: p for p in repo.list_fpp_patterns()}

    def add_fab(self, doc: QuiltDocument, name: str) -> str:
        return doc.ensure_library_fabric(self.fabrics[name])

    def add_blk(self, doc: QuiltDocument, name: str) -> str:
        return doc.ensure_library_block(self.blocks[name])


def _make_01_indigo_star_sampler(cat: _Catalog) -> QuiltDocument:
    """Classic 4x4 Sawtooth & Ohio Star sampler with sashing, double borders & 2 colorways."""
    doc = QuiltDocument(
        name="Indigo & Ochre Starlight Throw",
        width_in=48.0,
        height_in=48.0,
        project_spec=ProjectSpecCard(
            recipient="Living Room Couch",
            occasion="Heirloom Throw",
            maker="Gracie Blue Studio",
            batting="Quilters Dream Cotton Select",
            thread="Aurifil 50wt #2021 Natural White",
            backing_notes='Kona Wideback Snow (2 yds) + 2.5" Kona Indigo binding',
            care_notes="Machine wash cold, tumble dry low",
            assembly_notes=(
                "Alternates Sawtooth Star and Ohio Star blocks separated by 1.5\" sashing "
                "with Ochre cornerstones. Includes two saved colorways in Design -> Colorways."
            ),
        ),
    )

    # Indigo & Gold colorway fabrics
    f_indigo = cat.add_fab(doc, "Kona Indigo")
    f_navy = cat.add_fab(doc, "AGF Night Sea")
    f_snow = cat.add_fab(doc, "Kona Snow")
    f_ochre = cat.add_fab(doc, "Kona Ochre")
    f_slate = cat.add_fab(doc, "Kona Slate")

    b_sawtooth = cat.add_blk(doc, "Sawtooth Star")
    b_ohio = cat.add_blk(doc, "Ohio Star")

    grid = GridLayer(
        id="layer_stars",
        name="Star Sampler Grid",
        grid_spec=GridSpec(
            grid_type="square",
            cols=4,
            rows=4,
            cell_width_in=10.0,
            cell_height_in=10.0,
            sashing_width_in=1.5,
            sashing_fabric_id=f_snow,
            sashing_cornerstones=True,
            sashing_cornerstone_fabric_id=f_ochre,
            sashing_outer_edges=False,
        ),
    )
    for r in range(4):
        for c in range(4):
            if (r + c) % 2 == 0:
                grid.cells[f"{c},{r}"] = CellPlacement(
                    block_key=b_sawtooth,
                    slot_fabrics={1: f_indigo, 2: f_snow, 3: f_ochre},
                )
            else:
                grid.cells[f"{c},{r}"] = CellPlacement(
                    block_key=b_ohio,
                    slot_fabrics={1: f_navy, 2: f_snow, 3: f_slate},
                )
    doc.add_layer(grid)
    sync_document_layout(doc)

    # Inner accent border + outer framing border with cornerstones
    add_stacked_border_layer(
        doc,
        layer_id="border_inner",
        name="Ochre Stop Border",
        widths_in=BorderWidths.uniform(1.5),
        corner_style="mitered",
        edge_fabrics={e: f_ochre for e in ("top", "right", "bottom", "left")},
    )
    add_stacked_border_layer(
        doc,
        layer_id="border_outer",
        name="Indigo Outer Border",
        widths_in=BorderWidths.uniform(4.0),
        corner_style="cornerstone",
        edge_fabrics={e: f_indigo for e in ("top", "right", "bottom", "left")},
        cornerstone_fabrics={
            c: f_ochre for c in ("top_left", "top_right", "bottom_right", "bottom_left")
        },
    )

    # Save Primary Colorway ("Indigo & Gold")
    cw1 = save_colorway(doc, "Indigo & Gold")

    # Build Second Colorway ("Autumn Terracotta") by swapping fabrics cleanly
    f_terra = cat.add_fab(doc, "AGF Terracotta Tile")
    f_espresso = cat.add_fab(doc, "Kona Espresso")
    f_porcelain = cat.add_fab(doc, "Bella Porcelain")
    f_honey = cat.add_fab(doc, "AGF Honey")
    f_olive = cat.add_fab(doc, "Bella Olive Branch")

    swap_map = {
        f_indigo: f_terra,
        f_navy: f_espresso,
        f_snow: f_porcelain,
        f_ochre: f_honey,
        f_slate: f_olive,
    }
    grid.grid_spec.sashing_fabric_id = f_porcelain
    grid.grid_spec.sashing_cornerstone_fabric_id = f_honey
    for cell in grid.cells.values():
        cell.slot_fabrics = {s: swap_map.get(fk, fk) for s, fk in cell.slot_fabrics.items()}
    for b_id in ("border_inner", "border_outer"):
        bl = doc.get_layer(b_id)
        assert hasattr(bl, "border_spec")
        bs = bl.border_spec  # type: ignore[attr-defined]
        bs.edge_fabrics = {e: swap_map.get(fk, fk) for e, fk in bs.edge_fabrics.items()}
        bs.cornerstone_fabrics = {
            c: swap_map.get(fk, fk) for c, fk in bs.cornerstone_fabrics.items()
        }
    save_colorway(doc, "Autumn Terracotta")

    # Restore primary "Indigo & Gold" as active colorway
    from gracie_blue.operations.colorways import apply_colorway

    apply_colorway(doc, cw1.id)
    return doc


def _make_02_barn_raising_log_cabin(cat: _Catalog) -> QuiltDocument:
    """6x6 Log Cabin arranged in a glowing concentric Barn Raising diamond."""
    doc = QuiltDocument(
        name="Sunset Barn Raising Log Cabin",
        width_in=48.0,
        height_in=48.0,
        project_spec=ProjectSpecCard(
            occasion="Cabin Throw",
            maker="Gracie Blue Studio",
            batting="Warm & Natural 100% Cotton",
            thread="Aurifil 50wt #2310 Light Beige",
            assembly_notes=(
                "Rotate Log Cabin blocks outward from center in 4 quadrants to form nested "
                "light-and-dark Barn Raising diamonds."
            ),
        ),
    )

    f_hearth = cat.add_fab(doc, "Kona Crimson")
    f_light_a = cat.add_fab(doc, "Bella Porcelain")
    f_light_b = cat.add_fab(doc, "Kona Natural")
    dark_rings = [
        cat.add_fab(doc, "AGF Terracotta Tile"),
        cat.add_fab(doc, "Kona Ochre"),
        cat.add_fab(doc, "AGF Pine Lullaby"),
        cat.add_fab(doc, "Kona Indigo"),
        cat.add_fab(doc, "AGF Night Sea"),
    ]
    f_frame = cat.add_fab(doc, "AGF Night Sea")

    b_lc = cat.add_blk(doc, "Log Cabin")
    grid = GridLayer(
        id="layer_log_cabin",
        name="Barn Raising Grid",
        grid_spec=GridSpec(
            grid_type="square",
            cols=6,
            rows=6,
            cell_width_in=8.0,
            cell_height_in=8.0,
        ),
    )
    for r in range(6):
        for c in range(6):
            # Log Cabin has slot 1 (dark) at Top+Left, slot 2 (light) at Bottom+Right
            if c < 3 and r < 3:
                rot = 0
            elif c >= 3 and r < 3:
                rot = 90
            elif c >= 3 and r >= 3:
                rot = 180
            else:
                rot = 270
            # Manhattan ring distance from center 2x2 core
            dc = (2 - c) if c < 3 else (c - 3)
            dr = (2 - r) if r < 3 else (r - 3)
            ring = dc + dr
            dark_fab = dark_rings[min(ring, len(dark_rings) - 1)]
            light_fab = f_light_a if ring % 2 == 0 else f_light_b
            grid.cells[f"{c},{r}"] = CellPlacement(
                block_key=b_lc,
                rotation_deg=rot,
                slot_fabrics={1: dark_fab, 2: light_fab, 3: f_hearth},
            )
    doc.add_layer(grid)
    sync_document_layout(doc)

    add_stacked_border_layer(
        doc,
        layer_id="border_stop",
        name="Porcelain Inner Border",
        widths_in=BorderWidths.uniform(2.0),
        corner_style="mitered",
        edge_fabrics={e: f_light_a for e in ("top", "right", "bottom", "left")},
    )
    add_stacked_border_layer(
        doc,
        layer_id="border_outer",
        name="Night Sea Outer Border",
        widths_in=BorderWidths.uniform(4.0),
        corner_style="mitered",
        edge_fabrics={e: f_frame for e in ("top", "right", "bottom", "left")},
    )
    return doc


def _make_03_autumn_on_point(cat: _Catalog) -> QuiltDocument:
    """On-Point (45°) setting alternating Churn Dash and Friendship Star with crosshatch."""
    spec = GridSpec(
        grid_type="on_point",
        cols=3,
        rows=5,
        cell_width_in=10.0,
        cell_height_in=10.0,
    )
    bounds = grid_bounds_in(spec)
    doc = QuiltDocument(
        name="Harvest Stars On-Point",
        width_in=round(bounds.width, 2),
        height_in=round(bounds.height, 2),
        quilting_overlay=QuiltingOverlaySpec(
            enabled=True,
            pattern="crosshatch",
            spacing_in=3.0,
            thread_color_hex="#F5F1E8",
            opacity=0.45,
            angle_deg=45.0,
        ),
        project_spec=ProjectSpecCard(
            occasion="Autumn Table / Wall Quilt",
            maker="Gracie Blue Studio",
            batting="Hobbs Heirloom 80/20",
            thread="Aurifil 50wt #2000 Light Sand",
            assembly_notes=(
                "Blocks are set on-point at 45°. Cut side setting triangles from oversized "
                "squares quartered on both diagonals so outer edges stay on straight grain."
            ),
        ),
    )

    f_porcelain = cat.add_fab(doc, "Bella Porcelain")
    f_terra = cat.add_fab(doc, "AGF Terracotta Tile")
    f_mustard = cat.add_fab(doc, "Bella Mustard Seed")
    f_olive = cat.add_fab(doc, "Bella Olive Branch")
    f_espresso = cat.add_fab(doc, "Kona Espresso")
    f_barn = cat.add_fab(doc, "Bella Barn Red")

    b_churn = cat.add_blk(doc, "Churn Dash")
    b_fstar = cat.add_blk(doc, "Friendship Star")

    spec.sashing_fabric_id = f_porcelain
    grid = GridLayer(id="layer_on_point", name="On-Point Stars", grid_spec=spec)
    for r in range(spec.rows):
        for c in range(spec.cols):
            if (r + c) % 2 == 0:
                accent = f_barn if (r == 2 and c == 1) else f_terra
                grid.cells[f"{c},{r}"] = CellPlacement(
                    block_key=b_churn,
                    slot_fabrics={1: accent, 2: f_porcelain},
                )
            else:
                accent = f_olive if r % 2 == 0 else f_mustard
                grid.cells[f"{c},{r}"] = CellPlacement(
                    block_key=b_fstar,
                    slot_fabrics={1: accent, 2: f_porcelain},
                )
    doc.add_layer(grid)
    sync_document_layout(doc)

    add_stacked_border_layer(
        doc,
        layer_id="border_inner",
        name="Mustard Accent Border",
        widths_in=BorderWidths.uniform(1.5),
        corner_style="mitered",
        edge_fabrics={e: f_mustard for e in ("top", "right", "bottom", "left")},
    )
    add_stacked_border_layer(
        doc,
        layer_id="border_outer",
        name="Espresso Outer Border",
        widths_in=BorderWidths.uniform(3.5),
        corner_style="mitered",
        edge_fabrics={e: f_espresso for e in ("top", "right", "bottom", "left")},
    )
    return doc


def _make_04_modern_drunkards_path(cat: _Catalog) -> QuiltDocument:
    """Mid-century modern curved quilt using Drunkard's Path circles & sweeping arcs."""
    doc = QuiltDocument(
        name="Mid-Century Modern Curves",
        width_in=48.0,
        height_in=48.0,
        project_spec=ProjectSpecCard(
            occasion="Modern Wall Hanging / Lap Quilt",
            maker="Gracie Blue Studio",
            batting="Quilters Dream Orient Bamboo",
            thread="Aurifil 50wt #2600 Dove Gray",
            assembly_notes=(
                "6×6 Drunkard's Path blocks rotated into interlocking full circles and "
                "sweeping S-curves. Press curved seams toward the background fabric."
            ),
        ),
    )

    f_snow = cat.add_fab(doc, "AGF Pure Snow")
    f_teal = cat.add_fab(doc, "Kona Teal")
    f_peacock = cat.add_fab(doc, "Kona Peacock")
    f_marigold = cat.add_fab(doc, "Kona Marigold")
    f_coral = cat.add_fab(doc, "Kona Coral")
    f_charcoal = cat.add_fab(doc, "Kona Charcoal")

    b_dp = cat.add_blk(doc, "Drunkard's Path")
    grid = GridLayer(
        id="layer_curves",
        name="Modern Curves Grid",
        grid_spec=GridSpec(
            grid_type="square",
            cols=6,
            rows=6,
            cell_width_in=8.0,
            cell_height_in=8.0,
        ),
    )

    # 3x3 clusters of 2x2 Drunkard's Path blocks forming bold mid-century circles & rings
    # In a 2x2 cluster: (0,0)=180, (1,0)=270, (1,1)=0, (0,1)=90 makes a full centered circle!
    cluster_colors = [
        [f_teal, f_marigold, f_coral],
        [f_coral, f_peacock, f_teal],
        [f_marigold, f_teal, f_peacock],
    ]
    circle_rot = {(0, 0): 180, (1, 0): 270, (1, 1): 0, (0, 1): 90}
    inv_rot = {(0, 0): 0, (1, 0): 90, (1, 1): 180, (0, 1): 270}

    for cr in range(3):
        for cc in range(3):
            accent = cluster_colors[cr][cc]
            is_inverted = (cr + cc) % 2 == 1
            for dr in range(2):
                for dc in range(2):
                    c = cc * 2 + dc
                    r = cr * 2 + dr
                    if not is_inverted:
                        rot = circle_rot[(dc, dr)]
                        slots = {1: accent, 2: f_snow}
                    else:
                        # Inverted hourglass/petal curve connecting the circles
                        rot = inv_rot[(dc, dr)]
                        slots = {1: accent, 2: f_snow}
                    grid.cells[f"{c},{r}"] = CellPlacement(
                        block_key=b_dp,
                        rotation_deg=rot,
                        slot_fabrics=slots,
                    )
    doc.add_layer(grid)
    sync_document_layout(doc)

    add_stacked_border_layer(
        doc,
        layer_id="border_gallery",
        name="Charcoal Gallery Frame",
        widths_in=BorderWidths.uniform(3.0),
        corner_style="mitered",
        edge_fabrics={e: f_charcoal for e in ("top", "right", "bottom", "left")},
    )
    return doc


def _make_05_flower_garden_hex(cat: _Catalog) -> QuiltDocument:
    """Grandmother's Flower Garden EPP Hexagon quilt with multi-colored floral rosettes."""
    spec = GridSpec(
        grid_type="hex",
        cols=11,
        rows=9,
        cell_width_in=3.0,
        cell_height_in=3.0,
    )
    bounds = grid_bounds_in(spec)
    doc = QuiltDocument(
        name="Grandmother's Flower Garden (EPP)",
        width_in=round(bounds.width, 2),
        height_in=round(bounds.height, 2),
        project_spec=ProjectSpecCard(
            occasion="English Paper Piecing Showcase",
            maker="Gracie Blue Studio",
            batting="Quilters Dream Wool",
            assembly_notes=(
                "3\" hexagon rosettes with Sunflower centers surrounded by pastel petal rings "
                "and linked by a Snow & Sage garden path."
            ),
        ),
    )

    f_snow = cat.add_fab(doc, "Kona Snow")
    f_sage = cat.add_fab(doc, "Kona Sage")
    f_sunflower = cat.add_fab(doc, "Kona Sunflower")
    petal_palette = [
        cat.add_fab(doc, "Kona Coral"),
        cat.add_fab(doc, "Bella Robin's Egg"),
        cat.add_fab(doc, "Kona Lavender"),
        cat.add_fab(doc, "Kona Blush Pink"),
        cat.add_fab(doc, "Kona Periwinkle"),
        cat.add_fab(doc, "Kona Peony"),
    ]
    b_solid = cat.add_blk(doc, "Solid Square")

    hg = create_grid_geometry(spec)
    all_keys = hg.all_cell_keys()

    # Precompute centroids so rosette rings are geometrically exact
    centers: dict[str, tuple[float, float]] = {}
    for k in all_keys:
        poly = hg.cell_polygon(k)
        centers[k] = (
            sum(x for x, _ in poly) / len(poly),
            sum(y for _, y in poly) / len(poly),
        )

    # Pick 6 well-spaced flower centers across the 11x9 hex field
    rosette_centers = [
        ("2,2", petal_palette[0]),
        ("5,2", petal_palette[1]),
        ("8,2", petal_palette[2]),
        ("3,6", petal_palette[3]),
        ("6,6", petal_palette[4]),
        ("9,6", petal_palette[5]),
    ]

    grid = GridLayer(id="layer_hex", name="Flower Garden Hexagons", grid_spec=spec)

    # Default background: crisp Kona Snow path with subtle Sage outer edge accents
    for k in all_keys:
        col_s, row_s = k.split(",")
        col, row = int(col_s), int(row_s)
        is_edge = col == 0 or col == 10 or row == 0 or row == 8
        bg = f_sage if is_edge else f_snow
        grid.cells[k] = CellPlacement(block_key=b_solid, slot_fabrics={1: bg})

    # Paint each rosette center + its 6 exact immediate neighbors
    for center_key, petal_fab in rosette_centers:
        if center_key not in centers:
            continue
        cx, cy = centers[center_key]
        grid.cells[center_key] = CellPlacement(block_key=b_solid, slot_fabrics={1: f_sunflower})
        for k, (x, y) in centers.items():
            if k == center_key:
                continue
            dist = math.hypot(x - cx, y - cy)
            if dist <= spec.cell_width_in * 1.15:
                grid.cells[k] = CellPlacement(block_key=b_solid, slot_fabrics={1: petal_fab})

    doc.add_layer(grid)
    sync_document_layout(doc)
    return doc


def _make_06_heirloom_wedding_ring(cat: _Catalog) -> QuiltDocument:
    """3x3 Heirloom Double Wedding Ring with pastel & jewel-toned segmented arcs."""
    spec = GridSpec(
        grid_type="wedding_ring",
        cols=3,
        rows=3,
        cell_width_in=14.0,
        cell_height_in=14.0,
        fit_to_canvas=True,
    )
    doc = QuiltDocument(
        name="Heirloom Double Wedding Ring",
        width_in=42.0,
        height_in=42.0,
        project_spec=ProjectSpecCard(
            occasion="Wedding Gift Quilt",
            maker="Gracie Blue Studio",
            batting="Quilters Dream Cotton Request",
            thread="Aurifil 50wt #2024 White",
            assembly_notes=(
                "3×3 interlocking Double Wedding Ring arcs in scrappy heirloom shades "
                "with Porcelain centers & melons and Indigo cornerstones."
            ),
        ),
    )

    f_porcelain = cat.add_fab(doc, "Bella Porcelain")
    f_indigo = cat.add_fab(doc, "Kona Indigo")
    arc_fabs = [
        cat.add_fab(doc, "Kona Cornflower"),
        cat.add_fab(doc, "Kona Dusty Rose"),
        cat.add_fab(doc, "Kona Sage"),
        cat.add_fab(doc, "Kona Butter"),
        cat.add_fab(doc, "Kona Terracotta"),
        cat.add_fab(doc, "Bella Robin's Egg"),
    ]
    b_solid = cat.add_blk(doc, "Solid Square")

    wr = create_grid_geometry(spec)
    grid = GridLayer(id="layer_dwr", name="Double Wedding Ring", grid_spec=spec)

    for k in wr.all_cell_keys():
        kind = wedding_ring_region_kind(k)
        if kind in ("center", "melon"):
            fab = f_porcelain
        elif kind == "cornerstone":
            fab = f_indigo
        else:
            parts = k.split(":")
            seg_idx = int(parts[-1]) if len(parts) >= 3 and parts[-1].isdigit() else 0
            coord = parts[1] if len(parts) >= 2 else "0,0"
            c_idx, r_idx = (int(v) for v in coord.split(",")) if "," in coord else (0, 0)
            fab = arc_fabs[(seg_idx + c_idx * 2 + r_idx * 3) % len(arc_fabs)]
        grid.cells[k] = CellPlacement(block_key=b_solid, slot_fabrics={1: fab})

    doc.add_layer(grid)
    sync_document_layout(doc)

    add_stacked_border_layer(
        doc,
        layer_id="border_dwr",
        name="Porcelain Scallop Frame",
        widths_in=BorderWidths.uniform(3.0),
        corner_style="mitered",
        edge_fabrics={e: f_porcelain for e in ("top", "right", "bottom", "left")},
    )
    return doc


def _make_07_alpine_medallion_fpp(cat: _Catalog) -> QuiltDocument:
    """48\"x48\" Modular mixed-size medallion featuring a 24\" FPP Compass Starburst center."""
    doc = QuiltDocument(
        name="Alpine Starburst Medallion (Modular + FPP)",
        width_in=48.0,
        height_in=48.0,
        project_spec=ProjectSpecCard(
            occasion="Modern Medallion Wall / Throw Quilt",
            maker="Gracie Blue Studio",
            batting="Quilters Dream 80/20",
            assembly_notes=(
                "Combines a 24\"×24\" 4-section FPP Compass Starburst centerpiece with a "
                "Modular mixed-size block frame (12\" Sawtooth Stars, 12\"×6\" Flying Geese, "
                "and 6\" Pinwheel accents). Export the FPP layer directly as 1:1 mirrored "
                "templates!"
            ),
        ),
    )

    f_snow = cat.add_fab(doc, "AGF Pure Snow")
    f_navy = cat.add_fab(doc, "Kona Navy")
    f_pine = cat.add_fab(doc, "Kona Pine")
    f_lullaby = cat.add_fab(doc, "AGF Pine Lullaby")
    f_sky = cat.add_fab(doc, "Kona Sky")
    f_honey = cat.add_fab(doc, "AGF Honey")

    b_star = cat.add_blk(doc, "Sawtooth Star")
    b_geese = cat.add_blk(doc, "Flying Geese")
    b_pinwheel = cat.add_blk(doc, "Pinwheel")

    # 1. Modular / Mixed-Size Block Frame (48x48, leaving center [12..36, 12..36] for FPP!)
    # Note: FloatingBlock.x_in / y_in is the CENTER of the block!
    mod_grid = GridLayer(
        id="layer_modular",
        name="Modular Medallion Frame",
        grid_spec=GridSpec(
            grid_type="modular",
            cols=8,
            rows=8,
            cell_width_in=6.0,
            cell_height_in=6.0,
            snap_blocks_together=True,
            snap_increment_in=2.0,
        ),
    )

    def _add_mod(
        bid: str,
        left: float,
        top: float,
        box_w: float,
        box_h: float,
        rot: float,
        bkey: str,
        slots: dict[int, str],
    ) -> None:
        # When rotated 90° or 270°, swap local width/height so the visual footprint is box_w x box_h
        is_quarter = round(rot) % 180 == 90
        local_w = box_h if is_quarter else box_w
        local_h = box_w if is_quarter else box_h
        mod_grid.modular_blocks.append(
            FloatingBlock(
                id=bid,
                block_key=bkey,
                x_in=left + box_w * 0.5,
                y_in=top + box_h * 0.5,
                width_in=local_w,
                height_in=local_h,
                rotation_deg=rot,
                slot_fabrics=slots,
                name=bid,
            )
        )

    # Four 12x12 Sawtooth Stars in the four outer corners
    for idx, (lx, ty) in enumerate(((0.0, 0.0), (36.0, 0.0), (0.0, 36.0), (36.0, 36.0)), start=1):
        _add_mod(
            f"corner_star_{idx}",
            lx,
            ty,
            12.0,
            12.0,
            0.0,
            b_star,
            {1: f_pine, 2: f_snow, 3: f_honey},
        )

    # Mixed-size sides: outer 6" band of 6x6 Pinwheels + inner 6" band of 12x6 Flying Geese!
    side_specs = [
        # Top side (x=12..36, y=0..12)
        ("pw_t1", 12.0, 0.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_sky, 2: f_snow}),
        ("pw_t2", 18.0, 0.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_navy, 2: f_snow}),
        ("pw_t3", 24.0, 0.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_navy, 2: f_snow}),
        ("pw_t4", 30.0, 0.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_sky, 2: f_snow}),
        ("fg_t1", 12.0, 6.0, 12.0, 6.0, 180.0, b_geese, {1: f_lullaby, 2: f_snow}),
        ("fg_t2", 24.0, 6.0, 12.0, 6.0, 180.0, b_geese, {1: f_lullaby, 2: f_snow}),
        # Bottom side (x=12..36, y=36..48)
        ("fg_b1", 12.0, 36.0, 12.0, 6.0, 0.0, b_geese, {1: f_lullaby, 2: f_snow}),
        ("fg_b2", 24.0, 36.0, 12.0, 6.0, 0.0, b_geese, {1: f_lullaby, 2: f_snow}),
        ("pw_b1", 12.0, 42.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_sky, 2: f_snow}),
        ("pw_b2", 18.0, 42.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_navy, 2: f_snow}),
        ("pw_b3", 24.0, 42.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_navy, 2: f_snow}),
        ("pw_b4", 30.0, 42.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_sky, 2: f_snow}),
        # Left side (x=0..12, y=12..36)
        ("pw_l1", 0.0, 12.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_sky, 2: f_snow}),
        ("pw_l2", 0.0, 18.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_navy, 2: f_snow}),
        ("pw_l3", 0.0, 24.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_navy, 2: f_snow}),
        ("pw_l4", 0.0, 30.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_sky, 2: f_snow}),
        ("fg_l1", 6.0, 12.0, 6.0, 12.0, 90.0, b_geese, {1: f_lullaby, 2: f_snow}),
        ("fg_l2", 6.0, 24.0, 6.0, 12.0, 90.0, b_geese, {1: f_lullaby, 2: f_snow}),
        # Right side (x=36..48, y=12..36)
        ("fg_r1", 36.0, 12.0, 6.0, 12.0, 270.0, b_geese, {1: f_lullaby, 2: f_snow}),
        ("fg_r2", 36.0, 24.0, 6.0, 12.0, 270.0, b_geese, {1: f_lullaby, 2: f_snow}),
        ("pw_r1", 42.0, 12.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_sky, 2: f_snow}),
        ("pw_r2", 42.0, 18.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_navy, 2: f_snow}),
        ("pw_r3", 42.0, 24.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_navy, 2: f_snow}),
        ("pw_r4", 42.0, 30.0, 6.0, 6.0, 0.0, b_pinwheel, {1: f_sky, 2: f_snow}),
    ]
    for bid, lx, ty, bw, bh, brot, bkey, bslots in side_specs:
        _add_mod(bid, lx, ty, bw, bh, brot, bkey, bslots)
    doc.add_layer(mod_grid)

    # 2. Central 24"x24" FPP Compass Starburst placed squarely at (12, 12)
    compass_pat = cat.fpps["Compass Starburst (4-Section FPP)"]
    fpp_slot_map = {1: f_navy, 2: f_snow, 3: f_honey, 4: f_pine}
    fpp_sections = []
    for sec in compass_pat.sections:
        sc = copy.deepcopy(sec)
        sc.x_in = 12.0
        sc.y_in = 12.0
        sc.width_in = 24.0
        sc.height_in = 24.0
        for pc in sc.pieces:
            pc.fabric_id = fpp_slot_map.get(pc.color_slot, f_snow)
        fpp_sections.append(sc)
    doc.add_layer(
        FPPLayer(
            id="layer_fpp_center",
            name="Compass Starburst Center (FPP)",
            sections=fpp_sections,
            show_numbers=False,
        )
    )
    sync_document_layout(doc)

    add_stacked_border_layer(
        doc,
        layer_id="border_alpine",
        name="Navy Framing Border",
        widths_in=BorderWidths.uniform(3.0),
        corner_style="cornerstone",
        edge_fabrics={e: f_navy for e in ("top", "right", "bottom", "left")},
        cornerstone_fabrics={
            c: f_honey for c in ("top_left", "top_right", "bottom_right", "bottom_left")
        },
    )
    return doc


EXAMPLE_BUILDERS = (
    ("01_indigo_star_sampler.gracie", _make_01_indigo_star_sampler),
    ("02_barn_raising_log_cabin.gracie", _make_02_barn_raising_log_cabin),
    ("03_autumn_on_point_stars.gracie", _make_03_autumn_on_point),
    ("04_modern_drunkards_path.gracie", _make_04_modern_drunkards_path),
    ("05_grandmothers_flower_garden.gracie", _make_05_flower_garden_hex),
    ("06_heirloom_wedding_ring.gracie", _make_06_heirloom_wedding_ring),
    ("07_alpine_starburst_medallion.gracie", _make_07_alpine_medallion_fpp),
)


def generate_all_examples(output_dir: Path | None = None) -> list[Path]:
    root = Path(__file__).resolve().parent.parent
    out = output_dir or (root / "examples")
    out.mkdir(parents=True, exist_ok=True)
    repo = LibraryRepository(":memory:")
    saved: list[Path] = []
    try:
        cat = _Catalog(repo)
        for filename, builder in EXAMPLE_BUILDERS:
            doc = builder(cat)
            dest = out / filename
            save_project(doc, dest)
            saved.append(dest)
    finally:
        repo.close()
    return saved


if __name__ == "__main__":
    paths = generate_all_examples()
    for p in paths:
        print(f"Created {p}")
