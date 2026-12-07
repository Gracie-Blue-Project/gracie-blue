from __future__ import annotations

import pytest

from gracie_blue.models import (
    Block,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    Layer,
    Patch,
    QuiltDocument,
    RectBounds,
)


def test_fabric_validation() -> None:
    fab = Fabric(name="Kona Indigo", color_hex="#2B4C7E", manufacturer="Robert Kaufman")
    assert fab.swatch_scale_in == 4.0
    assert fab.width_in == 42.0

    with pytest.raises(ValueError):
        Fabric(name="   ")
    with pytest.raises(ValueError):
        Fabric(name="Bad Scale", swatch_scale_in=0.0)
    with pytest.raises(ValueError):
        Fabric(name="Bad Width", width_in=-42.0)


def test_patch_and_block_validation_and_helpers() -> None:
    p0 = Patch(patch_index=0, points=[(0, 0), (1, 0), (0, 1)], color_slot=2)
    p1 = Patch(patch_index=1, points=[(1, 0), (1, 1), (0, 1)], color_slot=1)
    assert p0.points == [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)]

    hst = Block(name="HST", patches=[p0, p1], grid_cols=1, grid_rows=1)
    assert hst.color_slots() == [1, 2]
    assert hst.patch_by_index(1) is p1

    with pytest.raises(KeyError):
        hst.patch_by_index(99)

    with pytest.raises(ValueError):
        Patch(patch_index=-1, points=[(0, 0), (1, 0), (0, 1)])
    with pytest.raises(ValueError):
        Patch(patch_index=0, points=[(0, 0), (1, 0)])
    with pytest.raises(ValueError):
        Patch(patch_index=0, points=[(0, 0), (1, 0), (0, 1)], color_slot=0)
    with pytest.raises(ValueError):
        Block(name="Dup", patches=[p0, Patch(patch_index=0, points=[(0, 0), (1, 0), (1, 1)])])


def test_layer_cell_and_border_models() -> None:
    cell = CellPlacement(
        block_key="blk_hst",
        rotation_deg=450,
        slot_fabrics={"1": "fab_1"},  # type: ignore[dict-item]
        patch_overrides={"0": "fab_2"},  # type: ignore[dict-item]
    )
    assert cell.rotation_deg == 90
    assert cell.slot_fabrics == {1: "fab_1"}
    assert cell.patch_overrides == {0: "fab_2"}

    border_spec = BorderSpec(
        inner_bounds_in=RectBounds(x=4.0, y=4.0, width=48.0, height=48.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="cornerstone",
        fill_mode="solid",
        edge_fabrics={"top": "fab_1"},
        cornerstone_fabrics={"top_left": "fab_3"},
    )
    assert border_spec.outer_bounds_in() == RectBounds(x=0.0, y=0.0, width=56.0, height=56.0)

    border_layer = BorderLayer(id="layer_2", name="Outer Border", border_spec=border_spec)
    assert border_layer.type == "border"

    with pytest.raises(ValueError):
        Layer(id="l1", name="Bad Opacity", opacity=1.5)
    with pytest.raises(ValueError):
        GridSpec(cols=0, rows=4)
    with pytest.raises(ValueError):
        BorderSpec(edge_fabrics={"invalid_edge": "fab_1"})
    with pytest.raises(ValueError):
        BorderSpec(corner_style="round")  # type: ignore[arg-type]


def test_quilt_document_snapshotting_and_layers() -> None:
    doc = QuiltDocument(name="Test Quilt", width_in=48.0, height_in=48.0)

    source_fab = Fabric(name="Kona Snow", color_hex="#F7F7F4", source_library_id=2)
    key1 = doc.ensure_library_fabric(source_fab)
    assert key1 == "fab_1"
    # Re-ensuring the same library fabric returns the same document key
    assert doc.ensure_library_fabric(source_fab) == "fab_1"
    # Mutating the source fabric does not mutate the snapshotted fabric
    source_fab.color_hex = "#000000"
    assert doc.fabrics[key1].color_hex == "#F7F7F4"

    source_block = Block(
        name="Solid Square",
        source_library_id=1,
        patches=[Patch(0, [(0, 0), (1, 0), (1, 1), (0, 1)], color_slot=1)],
    )
    blk_key = doc.ensure_library_block(source_block)
    assert blk_key == "blk_1"
    assert doc.ensure_library_block(source_block) == "blk_1"
    source_block.patches[0].color_slot = 9
    assert doc.blocks[blk_key].patches[0].color_slot == 1

    grid = GridLayer(id="layer_1", name="Main Grid")
    doc.add_layer(grid)
    assert doc.get_layer("layer_1") is grid

    with pytest.raises(ValueError):
        doc.add_layer(GridLayer(id="layer_1", name="Duplicate ID"))
    with pytest.raises(KeyError):
        doc.get_layer("missing")
