from __future__ import annotations

import copy
import math
from dataclasses import dataclass

from gracie_blue.geometry.applique_motif import stamp_motif_to_freeform_polygons
from gracie_blue.geometry.borders import add_stacked_border_layer, sync_document_layout
from gracie_blue.geometry.grid import create_grid_geometry
from gracie_blue.models import (
    BackgroundLayer,
    Block,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    DisplayUnits,
    Fabric,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations.pattern_engine import fill_strip_grid_from_palette
from gracie_blue.storage.starter_catalog import (
    builtin_starter_blocks,
    builtin_starter_fabrics,
    builtin_starter_fpp_patterns,
)
from gracie_blue.storage.starter_motifs import builtin_starter_motifs


@dataclass(frozen=True)
class QuiltArchetypeSpec:
    """Interactive Start Screen quilt archetype blueprint."""

    key: str
    name: str
    dimensions_label: str
    summary: str
    tags: tuple[str, ...] = ()


QUILT_ARCHETYPES: tuple[QuiltArchetypeSpec, ...] = (
    QuiltArchetypeSpec(
        key="classic_sampler",
        name="Classic Sampler Quilt",
        dimensions_label='62" × 74"',
        summary='4×5 Square Grid of 12" sampler blocks, sashing, cornerstones & 3" border.',
        tags=("traditional", "sampler", "sashing"),
    ),
    QuiltArchetypeSpec(
        key="modern_applique",
        name="Modern Negative-Space + Appliqué",
        dimensions_label='48" × 60"',
        summary="Negative-space background with stamped Baltimore Rose & Leaf Sprig motifs.",
        tags=("modern", "applique", "motif"),
    ),
    QuiltArchetypeSpec(
        key="jelly_roll_strip",
        name="Jelly-Roll Strip Quilt",
        dimensions_label='50" × 60"',
        summary='Brick-staggered 2.5" strip quilt in a 5-fabric colorway + 3" framing border.',
        tags=("strips", "jelly-roll", "fast"),
    ),
    QuiltArchetypeSpec(
        key="on_point_medallion",
        name="On-Point Medallion",
        dimensions_label='52.4" × 52.4"',
        summary="Centered diamond On-Point field with LeMoyne Star (CG) focal & double borders.",
        tags=("on-point", "medallion", "creative-grids"),
    ),
    QuiltArchetypeSpec(
        key="fpp_wall_hanging",
        name="FPP Wall Hanging",
        dimensions_label='24" × 24"',
        summary='Centered multi-section Paper Piecing centerpiece with 3" mitered border.',
        tags=("fpp", "wall-hanging", "paper-piecing"),
    ),
)


def _starter_fabric_map(names: dict[str, str]) -> dict[str, Fabric]:
    by_name = {f.name: f for f in builtin_starter_fabrics()}
    fabrics: dict[str, Fabric] = {}
    for fid, target_name in names.items():
        if target_name in by_name:
            src = by_name[target_name]
            fab = Fabric(
                name=src.name,
                color_hex=src.color_hex,
                manufacturer=src.manufacturer,
                width_in=src.width_in,
                swatch_scale_in=src.swatch_scale_in,
            )
        else:
            fab = Fabric(name=target_name, color_hex="#CBD5E1")
        fabrics[fid] = fab
    return fabrics


def _starter_blocks_by_name(names: list[str]) -> dict[str, Block]:
    by_name = {b.name: b for b in builtin_starter_blocks()}
    out: dict[str, Block] = {}
    for idx, name in enumerate(names):
        if name not in by_name:
            continue
        blk = copy.deepcopy(by_name[name])
        blk.is_builtin = False
        key = f"blk_{idx}_{name.lower().replace(' ', '_').replace('(', '').replace(')', '')}"
        out[key] = blk
    return out


def _build_classic_sampler(sa: float, units: DisplayUnits) -> QuiltDocument:
    # 4 cols * 12 + 3 * 2 sashing = 54"; + 4" L/R borders = 62"
    # 5 rows * 12 + 4 * 2 sashing = 68"; + 3" T/B borders = 74"
    fabrics = _starter_fabric_map(
        {
            "indigo": "Kona Indigo",
            "snow": "Kona Snow",
            "ochre": "Kona Ochre",
            "sage": "Kona Sage",
            "terra": "Kona Terracotta",
            "slate": "Kona Slate",
        }
    )
    sampler_names = [
        "Sawtooth Star",
        "Ohio Star",
        "Churn Dash",
        "Pinwheel",
        "Friendship Star",
        "Shoo Fly",
        "Nine-Patch",
        "Square in a Square",
    ]
    blocks = _starter_blocks_by_name(sampler_names)
    block_keys = list(blocks.keys())

    grid_spec = GridSpec(
        grid_type="square",
        cols=4,
        rows=5,
        cell_width_in=12.0,
        cell_height_in=12.0,
        origin_x_in=4.0,
        origin_y_in=3.0,
        sashing_width_in=2.0,
        sashing_fabric_id="snow",
        sashing_cornerstones=True,
        sashing_cornerstone_fabric_id="ochre",
        fit_to_canvas=False,
    )
    geom = create_grid_geometry(grid_spec)
    cells: dict[str, CellPlacement] = {}
    for idx, key in enumerate(geom.all_cell_keys()):
        bkey = block_keys[idx % len(block_keys)]
        primary = ("indigo", "terra", "sage", "slate")[idx % 4]
        cells[key] = CellPlacement(
            block_key=bkey,
            slot_fabrics={1: primary, 2: "snow", 3: "ochre", 4: "sage"},
        )

    grid_layer = GridLayer(id="sampler_grid", name="Sampler Grid", grid_spec=grid_spec, cells=cells)
    border_layer = BorderLayer(
        id="sampler_border",
        name="Outer Border",
        border_spec=BorderSpec(
            inner_bounds_in=RectBounds(4.0, 3.0, 54.0, 68.0),
            widths_in=BorderWidths(top=3.0, bottom=3.0, left=4.0, right=4.0),
            corner_style="butt",
            fill_mode="solid",
            edge_fabrics={e: "indigo" for e in ("top", "right", "bottom", "left")},
            target_layer_id="sampler_grid",
            strip_cut_mode="pieced_wof",
        ),
    )
    return QuiltDocument(
        name="Classic Sampler Quilt",
        width_in=62.0,
        height_in=74.0,
        seam_allowance_in=sa,
        display_units=units,
        fabrics=fabrics,
        blocks=blocks,
        layers=[grid_layer, border_layer],
    )


def _build_modern_applique(sa: float, units: DisplayUnits) -> QuiltDocument:
    fabrics = _starter_fabric_map(
        {
            "linen": "Bella Porcelain",
            "rose": "Kona Crimson",
            "coral": "Kona Coral",
            "gold": "Kona Marigold",
            "sage": "Kona Moss",
            "teal": "Kona Teal",
        }
    )
    motifs = {m.name: m for m in builtin_starter_motifs()}
    rose = motifs["Baltimore Rose"]
    sprig = motifs["Botanical Leaf Sprig"]

    polys = []
    polys.extend(
        stamp_motif_to_freeform_polygons(
            rose,
            x_in=24.0,
            y_in=24.0,
            width_in=16.0,
            height_in=16.0,
            slot_fabrics={1: "rose", 2: "coral", 3: "gold", 4: "sage"},
        )
    )
    polys.extend(
        stamp_motif_to_freeform_polygons(
            sprig,
            x_in=14.0,
            y_in=44.0,
            width_in=10.0,
            height_in=14.0,
            slot_fabrics={1: "rose", 4: "sage"},
        )
    )
    polys.extend(
        stamp_motif_to_freeform_polygons(
            sprig,
            x_in=34.0,
            y_in=44.0,
            width_in=10.0,
            height_in=14.0,
            slot_fabrics={1: "teal", 4: "sage"},
        )
    )
    bg_layer = BackgroundLayer(
        id="bg_modern",
        name="Negative-Space Background",
        fabric_id="linen",
        yardage_mode="whole_piece",
    )
    ff_layer = FreeformLayer(id="ff_motifs", name="Botanical Appliqué", polygons=polys)
    return QuiltDocument(
        name="Modern Negative-Space + Appliqué",
        width_in=48.0,
        height_in=60.0,
        seam_allowance_in=sa,
        display_units=units,
        fabrics=fabrics,
        layers=[bg_layer, ff_layer],
    )


def _build_jelly_roll_strip(sa: float, units: DisplayUnits) -> QuiltDocument:
    fabrics = _starter_fabric_map(
        {
            "navy": "Kona Navy",
            "teal": "Kona Teal",
            "ochre": "Kona Marigold",
            "coral": "Kona Coral",
            "snow": "Kona Snow",
        }
    )
    gspec = GridSpec(
        grid_type="strip",
        orientation="horizontal",
        strip_style="brick",
        strip_width_in=2.0,
        strip_segment_length_in=11.0,
        strip_stagger_ratio=0.5,
        strip_cut_mode="pieced_wof",
        origin_x_in=3.0,
        origin_y_in=3.0,
        clip_width_in=44.0,
        clip_height_in=54.0,
        fit_to_canvas=False,
    )
    grid_layer = GridLayer(id="jelly_grid", name="Jelly-Roll Strips", grid_spec=gspec)
    doc = QuiltDocument(
        name="Jelly-Roll Strip Quilt",
        width_in=50.0,
        height_in=60.0,
        seam_allowance_in=sa,
        display_units=units,
        fabrics=fabrics,
        layers=[grid_layer],
    )
    fill_strip_grid_from_palette(
        doc,
        grid_layer,
        ["navy", "teal", "ochre", "coral", "snow"],
        mode="band_cycle",
    )
    add_stacked_border_layer(
        doc,
        layer_id="jelly_border",
        name="Framing Border",
        widths_in=BorderWidths.uniform(3.0),
        edge_fabrics={e: "navy" for e in ("top", "right", "bottom", "left")},
        fit_to_canvas=False,
        auto_expand_canvas=False,
        target_layer_id="jelly_grid",
    )
    return doc


def _build_on_point_medallion(sa: float, units: DisplayUnits) -> QuiltDocument:
    fabrics = _starter_fabric_map(
        {
            "indigo": "Kona Indigo",
            "snow": "Kona Snow",
            "ochre": "Kona Ochre",
            "sage": "Kona Sage",
            "terra": "Kona Crimson",
        }
    )
    blocks = _starter_blocks_by_name(["LeMoyne Star (CG)", "Economy Block", "Sawtooth Star"])
    keys = list(blocks.keys())
    center_key = keys[0]
    ring_key = keys[1] if len(keys) > 1 else center_key
    outer_key = keys[2] if len(keys) > 2 else ring_key

    # Exact whole-diamond 3x3 on-point body (3 * cell * sqrt(2)) so all 4 sides & corners match
    # identically and the focal "1,2" diamond sits dead-center inside the 1.5"+3.5" stacked borders.
    cell_size = 10.0
    body = 3.0 * cell_size * math.sqrt(2.0)
    border_total = 5.0
    quilt_size = body + 2.0 * border_total
    gspec = GridSpec(
        grid_type="on_point",
        cols=3,
        rows=3,
        cell_width_in=cell_size,
        cell_height_in=cell_size,
        origin_x_in=border_total,
        origin_y_in=border_total,
        clip_width_in=body,
        clip_height_in=body,
        fit_to_canvas=False,
    )
    geom = create_grid_geometry(gspec)
    cells: dict[str, CellPlacement] = {}
    ring_keys = {"0,1", "1,1", "0,3", "1,3"}
    for ckey in geom.all_cell_keys():
        if ckey == "1,2":
            cells[ckey] = CellPlacement(
                block_key=center_key,
                slot_fabrics={1: "terra", 2: "snow", 3: "ochre", 4: "sage"},
            )
        elif ckey in ring_keys:
            cells[ckey] = CellPlacement(
                block_key=ring_key,
                slot_fabrics={1: "ochre", 2: "snow", 3: "indigo", 4: "sage"},
            )
        else:
            cells[ckey] = CellPlacement(
                block_key=outer_key,
                slot_fabrics={1: "indigo", 2: "snow", 3: "ochre", 4: "sage"},
            )

    grid_layer = GridLayer(
        id="medallion_on_point",
        name="On-Point Field",
        grid_spec=gspec,
        cells=cells,
    )
    doc = QuiltDocument(
        name="On-Point Medallion",
        width_in=quilt_size,
        height_in=quilt_size,
        seam_allowance_in=sa,
        display_units=units,
        fabrics=fabrics,
        blocks=blocks,
        layers=[grid_layer],
    )
    add_stacked_border_layer(
        doc,
        layer_id="med_inner_border",
        name="Inner Accent Border",
        widths_in=BorderWidths.uniform(1.5),
        edge_fabrics={e: "ochre" for e in ("top", "right", "bottom", "left")},
        fit_to_canvas=False,
        auto_expand_canvas=False,
        target_layer_id="medallion_on_point",
    )
    add_stacked_border_layer(
        doc,
        layer_id="med_outer_border",
        name="Outer Medallion Border",
        widths_in=BorderWidths.uniform(3.5),
        edge_fabrics={e: "indigo" for e in ("top", "right", "bottom", "left")},
        fit_to_canvas=False,
        auto_expand_canvas=False,
        target_layer_id="medallion_on_point",
    )
    return doc


def _build_fpp_wall_hanging(sa: float, units: DisplayUnits) -> QuiltDocument:
    fabrics = _starter_fabric_map(
        {
            "cobalt": "Kona Cobalt",
            "snow": "Kona White",
            "sun": "Kona Sunflower",
            "coral": "Kona Poppy",
            "navy": "Kona Navy",
        }
    )
    patterns = {p.name: p for p in builtin_starter_fpp_patterns()}
    pattern = patterns.get("Origami Heart (2-Section FPP)") or next(iter(patterns.values()))
    slot_map = {1: "coral", 2: "snow", 3: "sun", 4: "cobalt"}

    sections = []
    for raw_sec in pattern.sections:
        sec = copy.deepcopy(raw_sec)
        sec.x_in = 3.0
        sec.y_in = 3.0
        sec.width_in = 18.0
        sec.height_in = 18.0
        for piece in sec.pieces:
            piece.fabric_id = slot_map.get(piece.color_slot, "snow")
        sections.append(sec)

    fpp_layer = FPPLayer(id="fpp_focal", name=pattern.name, sections=sections)
    border_layer = BorderLayer(
        id="fpp_border",
        name="Wall Hanging Border",
        border_spec=BorderSpec(
            inner_bounds_in=RectBounds(3.0, 3.0, 18.0, 18.0),
            widths_in=BorderWidths.uniform(3.0),
            corner_style="mitered",
            fill_mode="solid",
            edge_fabrics={e: "navy" for e in ("top", "right", "bottom", "left")},
            strip_cut_mode="pieced_wof",
        ),
    )
    return QuiltDocument(
        name="FPP Wall Hanging",
        width_in=24.0,
        height_in=24.0,
        seam_allowance_in=sa,
        display_units=units,
        fabrics=fabrics,
        layers=[fpp_layer, border_layer],
    )


def build_quilt_from_archetype(
    archetype_key: str,
    *,
    seam_allowance_in: float = 0.25,
    display_units: DisplayUnits = "in",
) -> QuiltDocument:
    """Create a curated, fabric-assigned starter QuiltDocument for a Start Screen archetype."""
    key = archetype_key.strip().lower()
    if key == "classic_sampler":
        doc = _build_classic_sampler(seam_allowance_in, display_units)
    elif key == "modern_applique":
        doc = _build_modern_applique(seam_allowance_in, display_units)
    elif key == "jelly_roll_strip":
        doc = _build_jelly_roll_strip(seam_allowance_in, display_units)
    elif key == "on_point_medallion":
        doc = _build_on_point_medallion(seam_allowance_in, display_units)
    elif key == "fpp_wall_hanging":
        doc = _build_fpp_wall_hanging(seam_allowance_in, display_units)
    else:
        raise ValueError(f"Unknown quilt archetype: {archetype_key!r}")
    sync_document_layout(doc)
    return doc
