from __future__ import annotations

from pathlib import Path

import pytest

from gracie_blue.geometry import (
    AppliqueShapeKind,
    applique_shape_points,
    polygon_signed_area,
)
from gracie_blue.models import (
    CellPlacement,
    Fabric,
    FloatingBlock,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    QuiltDocument,
    ReferenceLayer,
)
from gracie_blue.operations import (
    FloatingBlockPatchTarget,
    FreeformPolygonTarget,
    RecolorScope,
    recolor,
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
    resolve_target_fabric,
)
from gracie_blue.storage import builtin_starter_blocks, load_project, save_project


@pytest.mark.parametrize("shape_kind", list(AppliqueShapeKind))
def test_applique_shape_generators(shape_kind: AppliqueShapeKind) -> None:
    pts = applique_shape_points(shape_kind, size_in=10.0)
    assert len(pts) >= 4
    assert abs(polygon_signed_area(pts)) > 1.0


def test_freeform_polygon_and_floating_block_transforms() -> None:
    poly = FreeformPolygon(
        id="poly_1",
        name="Diamond",
        points=[(0.0, -2.0), (1.0, 0.0), (0.0, 2.0), (-1.0, 0.0)],
        x_in=10.0,
        y_in=20.0,
        scale=2.0,
        rotation_deg=90.0,
        fabric_id="fab_1",
    )
    world = poly.world_points()
    # (0, -2) * 2 = (0, -4), rotated 90 deg CW -> (4, 0), translated -> (14, 20)
    assert world[0] == pytest.approx((14.0, 20.0))

    fb = FloatingBlock(
        id="fblk_1",
        block_key="blk_hst",
        x_in=24.0,
        y_in=24.0,
        width_in=10.0,
        height_in=10.0,
        scale=1.5,
        rotation_deg=45.0,
    )
    quad = fb.cell_polygon()
    assert len(quad) == 4
    # 15" x 15" rotated square has exact area 225.0 sq in
    assert abs(polygon_signed_area(quad)) == pytest.approx(225.0, abs=1e-4)


def test_freeform_four_scope_recoloring_and_locks() -> None:
    starters = {b.name: b for b in builtin_starter_blocks()}
    doc = QuiltDocument(
        name="Freeform Recolor Quilt",
        width_in=48.0,
        height_in=48.0,
        fabrics={
            "fab_indigo": Fabric(name="Indigo", color_hex="#2B4C7E"),
            "fab_snow": Fabric(name="Snow", color_hex="#F7F7F4"),
            "fab_ochre": Fabric(name="Ochre", color_hex="#C88A2B"),
            "fab_sage": Fabric(name="Sage", color_hex="#7A9A7E"),
            "fab_terra": Fabric(name="Terracotta", color_hex="#C45B43"),
        },
        blocks={"blk_9p": starters["Nine-Patch"], "blk_hst": starters["Half-Square Triangle"]},
        layers=[
            GridLayer(
                id="grid_1",
                name="Main Grid",
                grid_spec=GridSpec(cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0),
                cells={
                    "0,0": CellPlacement(
                        block_key="blk_hst",
                        slot_fabrics={1: "fab_indigo", 2: "fab_snow"},
                    )
                },
            ),
            FreeformLayer(
                id="free_1",
                name="Appliqué Layer",
                polygons=[
                    FreeformPolygon(
                        id="poly_1",
                        points=applique_shape_points(AppliqueShapeKind.STAR, size_in=8.0),
                        x_in=24.0,
                        y_in=24.0,
                        fabric_id="fab_indigo",
                    ),
                    FreeformPolygon(
                        id="poly_2",
                        points=applique_shape_points(AppliqueShapeKind.HEART, size_in=6.0),
                        x_in=36.0,
                        y_in=12.0,
                        fabric_id="fab_ochre",
                    ),
                ],
                blocks=[
                    FloatingBlock(
                        id="fblk_1",
                        block_key="blk_9p",
                        x_in=18.0,
                        y_in=34.0,
                        slot_fabrics={1: "fab_indigo", 2: "fab_snow"},
                        patch_overrides={0: "fab_ochre"},
                    )
                ],
            ),
        ],
    )
    free_layer = doc.get_layer("free_1")
    grid_layer = doc.get_layer("grid_1")
    assert isinstance(free_layer, FreeformLayer)
    assert isinstance(grid_layer, GridLayer)

    # 1. PATCH scope on floating block patch 2 (slot 1) -> local override only
    recolor(doc, FloatingBlockPatchTarget("free_1", "fblk_1", 2), "fab_sage", RecolorScope.PATCH)
    assert resolve_floating_patch_fabric(doc, free_layer, "fblk_1", 2) == "fab_sage"
    assert resolve_floating_patch_fabric(doc, free_layer, "fblk_1", 4) == "fab_indigo"

    # 2. BLOCK scope on floating block patch 4 (slot 1) -> clears slot-1 overrides (0 and 2)
    recolor(doc, FloatingBlockPatchTarget("free_1", "fblk_1", 4), "fab_terra", RecolorScope.BLOCK)
    assert free_layer.get_block("fblk_1").slot_fabrics[1] == "fab_terra"
    assert 0 not in free_layer.get_block("fblk_1").patch_overrides
    assert 2 not in free_layer.get_block("fblk_1").patch_overrides

    # 3. LAYER scope on poly_1 (fab_indigo) -> swaps only on free_1, not grid_1
    recolor(doc, FreeformPolygonTarget("free_1", "poly_1"), "fab_sage", RecolorScope.LAYER)
    assert resolve_target_fabric(doc, FreeformPolygonTarget("free_1", "poly_1")) == "fab_sage"
    assert resolve_patch_fabric(doc, grid_layer, "0,0", 0) == "fab_indigo"

    # 4. ALL_LAYERS scope on floating block slot 2 (fab_snow) -> swaps on BOTH free_1 and grid_1
    recolor(
        doc,
        FloatingBlockPatchTarget("free_1", "fblk_1", 1),
        "fab_ochre",
        RecolorScope.ALL_LAYERS,
    )
    assert resolve_floating_patch_fabric(doc, free_layer, "fblk_1", 1) == "fab_ochre"
    assert resolve_patch_fabric(doc, grid_layer, "0,0", 1) == "fab_ochre"


def test_freeform_and_reference_layers_gracie_roundtrip(tmp_path: Path) -> None:
    starters = {b.name: b for b in builtin_starter_blocks()}
    hst = starters["Half-Square Triangle"]
    hst.is_builtin = False
    doc = QuiltDocument(
        name="Applique & Reference Quilt",
        width_in=48.0,
        height_in=48.0,
        fabrics={"fab_1": Fabric(name="Indigo", color_hex="#2B4C7E")},
        blocks={"blk_hst": hst},
        layers=[
            ReferenceLayer(
                id="ref_1",
                name="Sketch Underlay",
                image_path="/tmp/sketch.png",
                x_in=2.0,
                y_in=3.0,
                width_in=44.0,
                height_in=42.0,
                rotation_deg=15.0,
                opacity=0.4,
                locked=True,
            ),
            FreeformLayer(
                id="free_1",
                name="Applique Stars",
                polygons=[
                    FreeformPolygon(
                        id="poly_1",
                        name="Center Star",
                        points=applique_shape_points(AppliqueShapeKind.STAR, size_in=12.0),
                        x_in=24.0,
                        y_in=24.0,
                        scale=1.2,
                        rotation_deg=30.0,
                        fabric_id="fab_1",
                    )
                ],
                blocks=[
                    FloatingBlock(
                        id="fblk_1",
                        block_key="blk_hst",
                        x_in=12.0,
                        y_in=12.0,
                        width_in=8.0,
                        height_in=8.0,
                        scale=1.1,
                        rotation_deg=22.5,
                        flip_h=True,
                        slot_fabrics={1: "fab_1"},
                        patch_overrides={1: "fab_1"},
                    )
                ],
            ),
        ],
    )

    out_path = tmp_path / "freeform_ref.gracie"
    save_project(doc, out_path)
    loaded = load_project(out_path)
    assert loaded == doc
