from __future__ import annotations

import pytest

from gracie_blue.models import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations import (
    BorderCornerstoneTarget,
    BorderEdgeTarget,
    GridPatchTarget,
    RecolorScope,
    recolor,
    resolve_patch_fabric,
    resolve_target_fabric,
    swap_fabric_in_document,
)
from gracie_blue.storage import builtin_starter_blocks


def _make_sample_document() -> QuiltDocument:
    blocks = {b.name: b for b in builtin_starter_blocks()}
    doc = QuiltDocument(
        name="Recolor Test Quilt",
        width_in=56.0,
        height_in=56.0,
        fabrics={
            "fab_indigo": Fabric(name="Kona Indigo", color_hex="#2B4C7E"),
            "fab_snow": Fabric(name="Kona Snow", color_hex="#F7F7F4"),
            "fab_ochre": Fabric(name="Kona Ochre", color_hex="#C88A2B"),
            "fab_sage": Fabric(name="Kona Sage", color_hex="#7A9A7E"),
            "fab_terra": Fabric(name="Kona Terracotta", color_hex="#C45B43"),
        },
        blocks={
            "blk_9p": blocks["Nine-Patch"],
            "blk_hst": blocks["Half-Square Triangle"],
        },
        layers=[
            GridLayer(
                id="grid_1",
                name="Main Grid",
                grid_spec=GridSpec(cols=2, rows=2, cell_width_in=12.0, cell_height_in=12.0),
                cells={
                    "0,0": CellPlacement(
                        block_key="blk_9p",
                        slot_fabrics={1: "fab_indigo", 2: "fab_snow"},
                        patch_overrides={0: "fab_ochre", 1: "fab_sage"},
                    ),
                    "1,0": CellPlacement(
                        block_key="blk_hst",
                        slot_fabrics={1: "fab_indigo", 2: "fab_snow"},
                        patch_overrides={},
                    ),
                },
            ),
            GridLayer(
                id="grid_2",
                name="Accent Grid",
                grid_spec=GridSpec(cols=1, rows=1, cell_width_in=12.0, cell_height_in=12.0),
                cells={
                    "0,0": CellPlacement(
                        block_key="blk_hst",
                        slot_fabrics={1: "fab_indigo", 2: "fab_ochre"},
                    )
                },
            ),
            BorderLayer(
                id="border_1",
                name="Outer Border",
                border_spec=BorderSpec(
                    inner_bounds_in=RectBounds(x=4.0, y=4.0, width=48.0, height=48.0),
                    widths_in=BorderWidths.uniform(4.0),
                    corner_style="cornerstone",
                    fill_mode="solid",
                    edge_fabrics={
                        "top": "fab_indigo",
                        "right": "fab_indigo",
                        "bottom": "fab_indigo",
                        "left": "fab_snow",
                    },
                    cornerstone_fabrics={
                        "top_left": "fab_ochre",
                        "top_right": "fab_ochre",
                        "bottom_right": "fab_ochre",
                        "bottom_left": "fab_indigo",
                    },
                ),
            ),
        ],
    )
    return doc


def test_fabric_resolution_precedence() -> None:
    doc = _make_sample_document()
    grid = doc.get_layer("grid_1")
    assert isinstance(grid, GridLayer)

    # Patch 0 has explicit override -> fab_ochre (even though slot 1 is fab_indigo)
    assert resolve_patch_fabric(doc, grid, "0,0", 0) == "fab_ochre"
    # Patch 2 has slot 1 and no override -> fab_indigo
    assert resolve_patch_fabric(doc, grid, "0,0", 2) == "fab_indigo"
    # Patch 3 has slot 2 and no override -> fab_snow
    assert resolve_patch_fabric(doc, grid, "0,0", 3) == "fab_snow"

    # Unassigned slot falls back to fallback_fabric_id
    del grid.cells["1,0"].slot_fabrics[2]
    assert resolve_patch_fabric(doc, grid, "1,0", 1, fallback_fabric_id="fab_sage") == "fab_sage"
    assert resolve_patch_fabric(doc, grid, "1,0", 1) is None


def test_scope_patch_grid_and_border() -> None:
    doc = _make_sample_document()

    # Recolor only patch 2 in cell 0,0 (slot 1); leaves patch 4 (slot 1) untouched
    result = recolor(
        doc,
        GridPatchTarget(layer_id="grid_1", cell_key="0,0", patch_index=2),
        "fab_terra",
        RecolorScope.PATCH,
    )
    assert result.changed_count == 1
    assert result.affected_layer_ids == ["grid_1"]

    grid = doc.get_layer("grid_1")
    assert isinstance(grid, GridLayer)
    assert grid.cells["0,0"].patch_overrides[2] == "fab_terra"
    assert resolve_patch_fabric(doc, grid, "0,0", 2) == "fab_terra"
    assert resolve_patch_fabric(doc, grid, "0,0", 4) == "fab_indigo"
    assert resolve_patch_fabric(doc, grid, "1,0", 0) == "fab_indigo"

    # Border edge and cornerstone single-patch recolor
    recolor(doc, BorderEdgeTarget("border_1", "top"), "fab_terra", RecolorScope.PATCH)
    recolor(doc, BorderCornerstoneTarget("border_1", "top_left"), "fab_sage", RecolorScope.PATCH)
    assert resolve_target_fabric(doc, BorderEdgeTarget("border_1", "top")) == "fab_terra"
    assert resolve_target_fabric(doc, BorderEdgeTarget("border_1", "right")) == "fab_indigo"
    assert resolve_target_fabric(doc, BorderCornerstoneTarget("border_1", "top_left")) == "fab_sage"
    assert (
        resolve_target_fabric(doc, BorderCornerstoneTarget("border_1", "top_right"))
        == "fab_ochre"
    )


def test_scope_block_clears_matching_slot_overrides_only() -> None:
    doc = _make_sample_document()
    grid = doc.get_layer("grid_1")
    assert isinstance(grid, GridLayer)

    # In cell 0,0 (Nine-Patch):
    # - patch 0 is slot 1, overridden to fab_ochre
    # - patch 1 is slot 2, overridden to fab_sage
    # - patch 2, 4, 6, 8 are slot 1 (fab_indigo)
    result = recolor(
        doc,
        GridPatchTarget(layer_id="grid_1", cell_key="0,0", patch_index=2),
        "fab_terra",
        RecolorScope.BLOCK,
    )
    assert result.changed_count == 2  # slot 1 updated + patch 0 override cleared
    assert result.affected_layer_ids == ["grid_1"]

    cell = grid.cells["0,0"]
    assert cell.slot_fabrics[1] == "fab_terra"
    assert 0 not in cell.patch_overrides  # slot 1 override cleared
    assert cell.patch_overrides[1] == "fab_sage"  # slot 2 override preserved!
    for slot1_idx in (0, 2, 4, 6, 8):
        assert resolve_patch_fabric(doc, grid, "0,0", slot1_idx) == "fab_terra"

    # Neighbor cell 1,0 is untouched
    assert resolve_patch_fabric(doc, grid, "1,0", 0) == "fab_indigo"

    # Block scope on border edges updates all 4 edges without touching cornerstones
    recolor(doc, BorderEdgeTarget("border_1", "left"), "fab_terra", RecolorScope.BLOCK)
    border = doc.get_layer("border_1")
    assert isinstance(border, BorderLayer)
    assert border.border_spec.edge_fabrics == {
        "top": "fab_terra",
        "right": "fab_terra",
        "bottom": "fab_terra",
        "left": "fab_terra",
    }
    assert border.border_spec.cornerstone_fabrics["top_left"] == "fab_ochre"


def test_scope_layer_swaps_on_active_layer_only() -> None:
    doc = _make_sample_document()

    # Click patch 2 on grid_1 (resolved fabric = fab_indigo) and swap to fab_terra on layer scope
    result = recolor(
        doc,
        GridPatchTarget(layer_id="grid_1", cell_key="0,0", patch_index=2),
        "fab_terra",
        RecolorScope.LAYER,
    )
    assert result.affected_layer_ids == ["grid_1"]
    assert result.changed_count == 2  # cell 0,0 slot 1 + cell 1,0 slot 1

    grid1 = doc.get_layer("grid_1")
    grid2 = doc.get_layer("grid_2")
    border1 = doc.get_layer("border_1")
    assert isinstance(grid1, GridLayer)
    assert isinstance(grid2, GridLayer)
    assert isinstance(border1, BorderLayer)

    # All fab_indigo on grid_1 swapped to fab_terra, while patch 0 override (fab_ochre) preserved!
    assert resolve_patch_fabric(doc, grid1, "0,0", 0) == "fab_ochre"
    assert resolve_patch_fabric(doc, grid1, "0,0", 2) == "fab_terra"
    assert resolve_patch_fabric(doc, grid1, "1,0", 0) == "fab_terra"
    assert resolve_patch_fabric(doc, grid1, "1,0", 1) == "fab_snow"

    # Other layers untouched
    assert resolve_patch_fabric(doc, grid2, "0,0", 0) == "fab_indigo"
    assert border1.border_spec.edge_fabrics["top"] == "fab_indigo"

    # Layer scope on border_1 swaps fab_indigo -> fab_sage across BOTH edges and cornerstones
    border_result = recolor(
        doc,
        BorderEdgeTarget("border_1", "top"),
        "fab_sage",
        RecolorScope.LAYER,
    )
    assert border_result.changed_count == 4  # top, right, bottom edges + bottom_left cornerstone
    assert border1.border_spec.edge_fabrics == {
        "top": "fab_sage",
        "right": "fab_sage",
        "bottom": "fab_sage",
        "left": "fab_snow",
    }
    assert border1.border_spec.cornerstone_fabrics["bottom_left"] == "fab_sage"
    assert border1.border_spec.cornerstone_fabrics["top_left"] == "fab_ochre"


def test_scope_layer_swaps_matching_patch_overrides_too() -> None:
    doc = _make_sample_document()
    # Click patch 0 in cell 0,0 (overridden to fab_ochre) and swap fab_ochre -> fab_terra on grid_1
    result = recolor(
        doc,
        GridPatchTarget(layer_id="grid_1", cell_key="0,0", patch_index=0),
        "fab_terra",
        RecolorScope.LAYER,
    )
    assert result.changed_count == 1
    grid1 = doc.get_layer("grid_1")
    assert isinstance(grid1, GridLayer)
    assert resolve_patch_fabric(doc, grid1, "0,0", 0) == "fab_terra"
    assert resolve_patch_fabric(doc, grid1, "0,0", 2) == "fab_indigo"


def test_scope_all_layers_global_swap_and_locks() -> None:
    doc = _make_sample_document()
    doc.get_layer("grid_2").locked = True

    # Trigger global swap of fab_indigo -> fab_terra from border_1
    result = recolor(
        doc,
        BorderEdgeTarget("border_1", "top"),
        "fab_terra",
        RecolorScope.ALL_LAYERS,
    )
    assert result.affected_layer_ids == ["grid_1", "border_1"]
    assert result.skipped_locked_layer_ids == ["grid_2"]
    assert result.changed_count == 6  # 2 on grid_1 + 4 on border_1

    grid1 = doc.get_layer("grid_1")
    grid2 = doc.get_layer("grid_2")
    border1 = doc.get_layer("border_1")
    assert isinstance(grid1, GridLayer)
    assert isinstance(grid2, GridLayer)
    assert isinstance(border1, BorderLayer)

    assert resolve_patch_fabric(doc, grid1, "0,0", 2) == "fab_terra"
    assert resolve_patch_fabric(doc, grid1, "1,0", 0) == "fab_terra"
    assert border1.border_spec.edge_fabrics["top"] == "fab_terra"
    assert border1.border_spec.cornerstone_fabrics["bottom_left"] == "fab_terra"
    # Locked grid_2 was skipped
    assert resolve_patch_fabric(doc, grid2, "0,0", 0) == "fab_indigo"

    # Explicit respect_locks=False swaps locked layers too
    forced = swap_fabric_in_document(doc, "fab_indigo", "fab_sage", respect_locks=False)
    assert forced.affected_layer_ids == ["grid_2"]
    assert resolve_patch_fabric(doc, grid2, "0,0", 0) == "fab_sage"


def test_recolor_locked_single_layer_and_error_cases() -> None:
    doc = _make_sample_document()
    doc.get_layer("grid_1").locked = True

    res = recolor(
        doc,
        GridPatchTarget("grid_1", "0,0", 2),
        "fab_terra",
        RecolorScope.PATCH,
    )
    assert res.changed_count == 0
    assert res.skipped_locked_layer_ids == ["grid_1"]

    with pytest.raises(KeyError, match="not found in document"):
        recolor(
            doc,
            GridPatchTarget("grid_1", "0,0", 2),
            "fab_nonexistent",
            RecolorScope.PATCH,
        )

    with pytest.raises(TypeError, match="not a GridLayer"):
        recolor(
            doc,
            GridPatchTarget("border_1", "0,0", 0),
            "fab_terra",
            RecolorScope.PATCH,
        )
