from __future__ import annotations

from pathlib import Path

import pytest

from gracie_blue.geometry import (
    BlockDesignerState,
    SubUnitKind,
    SymmetryMode,
    polygon_signed_area,
)
from gracie_blue.models import (
    Block,
    CellPlacement,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
)
from gracie_blue.operations import compose_block_from_cells
from gracie_blue.storage import (
    LibraryRepository,
    builtin_starter_blocks,
    export_blocks_pack,
    extract_blocks_from_project,
    import_block_from_svg,
    import_block_from_svg_text,
    import_blocks_pack,
    save_project,
)


def _assert_valid_unit_square_block(
    block: Block,
    *,
    expected_patches: int,
    expected_slots: set[int] | None = None,
) -> None:
    """Assert that a block tiles [0, 1] x [0, 1] cleanly with exact total area 1.0."""
    assert len(block.patches) == expected_patches
    total_area = 0.0
    for patch in block.patches:
        for x, y in patch.points:
            assert -1e-6 <= x <= 1.0 + 1e-6
            assert -1e-6 <= y <= 1.0 + 1e-6
        area = polygon_signed_area(patch.points)
        assert area > 1e-6
        total_area += area
    assert total_area == pytest.approx(1.0, abs=1e-4)
    if expected_slots is not None:
        assert set(block.color_slots()) == expected_slots


def _build_classic_blocks() -> dict[str, Block]:
    """Construct a suite of 12 classic quilt blocks using BlockDesignerState."""
    blocks: dict[str, Block] = {}

    # 1. Four-Patch (2x2, 4 squares, 2 alternating slots)
    s = BlockDesignerState(grid_cols=2, grid_rows=2)
    s.add_seam((0.5, 0.0), (0.5, 1.0))
    s.add_seam((0.0, 0.5), (1.0, 0.5))
    for pt in ((0.75, 0.25), (0.25, 0.75)):
        idx = s.patch_index_at(pt)
        assert idx is not None
        s.paint_patch_slot(idx, 2)
    blocks["Four-Patch"] = s.to_block("Four-Patch")

    # 2. Rail Fence (3 horizontal strips, 3 color slots)
    s = BlockDesignerState(grid_cols=3, grid_rows=3)
    s.add_seam((0.0, 1.0 / 3.0), (1.0, 1.0 / 3.0))
    s.add_seam((0.0, 2.0 / 3.0), (1.0, 2.0 / 3.0))
    for slot, y in ((1, 0.15), (2, 0.5), (3, 0.85)):
        idx = s.patch_index_at((0.5, y))
        assert idx is not None
        s.paint_patch_slot(idx, slot)
    blocks["Rail Fence"] = s.to_block("Rail Fence")

    # 3. Pinwheel (2x2 HSTs with 4-way rotational symmetry -> 8 triangles)
    s = BlockDesignerState(grid_cols=2, grid_rows=2, symmetry=SymmetryMode.ROTATE_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    idx = s.patch_index_at((0.15, 0.15))
    assert idx is not None
    s.paint_patch_slot(idx, 2, use_symmetry=True)
    blocks["Pinwheel"] = s.to_block("Pinwheel")

    # 4. Flying Geese (1x1 unit -> 3 triangles: goose + 2 sky corners)
    s = BlockDesignerState(grid_cols=1, grid_rows=1)
    s.stamp_subunit(0, 0, SubUnitKind.FLYING_GEESE, rotation_deg=0)
    center_idx = s.patch_index_at((0.5, 0.7))
    assert center_idx is not None
    s.paint_patch_slot(center_idx, 2)
    blocks["Flying Geese"] = s.to_block("Flying Geese")

    # 5. Sawtooth Star (4x4 with 4-way mirror: 4 corners + 4 flying geese + 1 large center = 17)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.25, 0.0), (0.25, 1.0))
    s.add_seam((0.0, 0.25), (1.0, 0.25))
    # Top flying goose spanning x in [0.25, 0.75], y in [0.0, 0.25] -> mirrored to bottom
    s.add_seam((0.5, 0.0), (0.25, 0.25))
    # Left flying goose spanning x in [0.0, 0.25], y in [0.25, 0.75] -> mirrored to right
    s.add_seam((0.0, 0.5), (0.25, 0.25))
    # Paint star points (slot 2) and center square (slot 3)
    for pt in ((0.5, 0.18), (0.18, 0.5)):
        idx = s.patch_index_at(pt)
        assert idx is not None
        s.paint_patch_slot(idx, 2, use_symmetry=True)
    center_idx = s.patch_index_at((0.5, 0.5))
    assert center_idx is not None
    s.paint_patch_slot(center_idx, 3, use_symmetry=False)
    blocks["Sawtooth Star"] = s.to_block("Sawtooth Star")

    # 6. Ohio Star (3x3 with 4-way mirror: 4 corners + 4 QSTs + 1 center = 21 patches)
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.SQUARE)
    s.stamp_subunit(1, 0, SubUnitKind.QST)
    s.stamp_subunit(0, 1, SubUnitKind.QST)
    # Paint star triangles pointing into center & outward
    for pt in ((0.5, 0.28), (0.28, 0.5)):
        idx = s.patch_index_at(pt)
        assert idx is not None
        s.paint_patch_slot(idx, 2, use_symmetry=True)
    center_idx = s.patch_index_at((0.5, 0.5))
    assert center_idx is not None
    s.paint_patch_slot(center_idx, 3, use_symmetry=False)
    blocks["Ohio Star"] = s.to_block("Ohio Star")

    # 7. Churn Dash (3x3 with 4-way mirror: 4 corner HSTs + 4 half-split bars + 1 center = 17)
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    s.stamp_subunit(1, 0, SubUnitKind.HALF_SPLIT, rotation_deg=0)
    s.stamp_subunit(0, 1, SubUnitKind.HALF_SPLIT, rotation_deg=90)
    for pt in ((0.28, 0.28), (0.5, 0.25), (0.25, 0.5)):
        idx = s.patch_index_at(pt)
        assert idx is not None
        s.paint_patch_slot(idx, 2, use_symmetry=True)
    blocks["Churn Dash"] = s.to_block("Churn Dash")

    # 8. Shoo Fly (3x3 with 4-way mirror: 4 corner HSTs + 4 side squares + 1 center = 13)
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.MIRROR_4)
    s.stamp_subunit(0, 0, SubUnitKind.HST, rotation_deg=0)
    s.stamp_subunit(1, 1, SubUnitKind.SQUARE)
    idx_corner = s.patch_index_at((0.28, 0.28))
    idx_center = s.patch_index_at((0.5, 0.5))
    assert idx_corner is not None and idx_center is not None
    s.paint_patch_slot(idx_corner, 2, use_symmetry=True)
    s.paint_patch_slot(idx_center, 2, use_symmetry=False)
    blocks["Shoo Fly"] = s.to_block("Shoo Fly")

    # 9. Economy Block / Square-in-a-Square (double nested diamond -> 9 patches, 3 slots)
    s = BlockDesignerState(grid_cols=4, grid_rows=4, symmetry=SymmetryMode.MIRROR_4)
    s.add_seam((0.5, 0.0), (0.0, 0.5))  # outer diamond
    s.add_seam((0.25, 0.25), (0.75, 0.25))  # inner square top/bottom
    s.add_seam((0.25, 0.25), (0.25, 0.75))  # inner square left/right
    idx_mid = s.patch_index_at((0.5, 0.15))
    idx_center = s.patch_index_at((0.5, 0.5))
    assert idx_mid is not None and idx_center is not None
    s.paint_patch_slot(idx_mid, 2, use_symmetry=True)
    s.paint_patch_slot(idx_center, 3, use_symmetry=False)
    blocks["Economy Block"] = s.to_block("Economy Block")

    # 10. Log Cabin (5x5 concentric logs spiraling around center hearth -> 9 patches, 3 slots)
    s = BlockDesignerState(grid_cols=5, grid_rows=5)
    # Center square [0.4..0.6, 0.4..0.6]
    s.add_seam((0.4, 0.4), (0.6, 0.4))
    s.add_seam((0.6, 0.4), (0.6, 0.6))
    s.add_seam((0.6, 0.6), (0.4, 0.6))
    s.add_seam((0.4, 0.6), (0.4, 0.4))
    # Ring 1 logs around center ([0.2..0.8, 0.2..0.8])
    s.add_seam((0.4, 0.2), (0.4, 0.4))
    s.add_seam((0.6, 0.4), (0.8, 0.4))
    s.add_seam((0.6, 0.6), (0.6, 0.8))
    s.add_seam((0.2, 0.6), (0.4, 0.6))
    s.add_seam((0.2, 0.2), (0.8, 0.2))
    s.add_seam((0.8, 0.2), (0.8, 0.8))
    s.add_seam((0.8, 0.8), (0.2, 0.8))
    s.add_seam((0.2, 0.8), (0.2, 0.2))
    # Ring 2 logs to outer border ([0..1, 0..1])
    s.add_seam((0.2, 0.0), (0.2, 0.2))
    s.add_seam((0.8, 0.2), (1.0, 0.2))
    s.add_seam((0.8, 0.8), (0.8, 1.0))
    s.add_seam((0.0, 0.8), (0.2, 0.8))
    # Center hearth (slot 3), light top/left logs (slot 1), dark bottom/right logs (slot 2)
    hearth = s.patch_index_at((0.5, 0.5))
    assert hearth is not None
    s.paint_patch_slot(hearth, 3)
    for dark_pt in ((0.7, 0.55), (0.45, 0.7), (0.9, 0.55), (0.45, 0.9)):
        idx = s.patch_index_at(dark_pt)
        assert idx is not None
        s.paint_patch_slot(idx, 2)
    blocks["Log Cabin"] = s.to_block("Log Cabin")

    # 11. Friendship Star (3x3 with 4-way rotational symmetry: 4 rotated side HSTs -> 13 patches)
    s = BlockDesignerState(grid_cols=3, grid_rows=3, symmetry=SymmetryMode.ROTATE_4)
    s.stamp_subunit(0, 0, SubUnitKind.SQUARE)
    s.stamp_subunit(1, 0, SubUnitKind.HST, rotation_deg=0)
    idx_star = s.patch_index_at((0.55, 0.25))
    idx_center = s.patch_index_at((0.5, 0.5))
    assert idx_star is not None and idx_center is not None
    s.paint_patch_slot(idx_star, 2, use_symmetry=True)
    s.paint_patch_slot(idx_center, 2, use_symmetry=False)
    blocks["Friendship Star"] = s.to_block("Friendship Star")

    # 12. Bow Tie (2x2 with knot triangles at center -> 6 patches, 2 slots)
    s = BlockDesignerState(grid_cols=4, grid_rows=4)
    s.add_seam((0.5, 0.0), (0.5, 1.0))
    s.add_seam((0.0, 0.5), (1.0, 0.5))
    # Knot triangles in top-right and bottom-left quadrants
    s.add_seam((0.5, 0.25), (0.75, 0.5))
    s.add_seam((0.25, 0.5), (0.5, 0.75))
    for pt in ((0.2, 0.2), (0.8, 0.8), (0.55, 0.45), (0.45, 0.55)):
        idx = s.patch_index_at(pt)
        assert idx is not None
        s.paint_patch_slot(idx, 2)
    blocks["Bow Tie"] = s.to_block("Bow Tie")

    return blocks


def test_twelve_classic_quilt_blocks_geometry_and_library_roundtrip(tmp_path: Path) -> None:
    classics = _build_classic_blocks()
    expected_specs: dict[str, tuple[int, set[int]]] = {
        "Four-Patch": (4, {1, 2}),
        "Rail Fence": (3, {1, 2, 3}),
        "Pinwheel": (8, {1, 2}),
        "Flying Geese": (3, {1, 2}),
        "Sawtooth Star": (17, {1, 2, 3}),
        "Ohio Star": (21, {1, 2, 3}),
        "Churn Dash": (17, {1, 2}),
        "Shoo Fly": (13, {1, 2}),
        "Economy Block": (9, {1, 2, 3}),
        "Log Cabin": (9, {1, 2, 3}),
        "Friendship Star": (13, {1, 2}),
        "Bow Tie": (6, {1, 2}),
    }

    assert set(classics) == set(expected_specs)
    for name, (patch_count, slots) in expected_specs.items():
        _assert_valid_unit_square_block(
            classics[name],
            expected_patches=patch_count,
            expected_slots=slots,
        )

    # Persist all 12 classic blocks into SQLite LibraryRepository and verify reload
    with LibraryRepository(":memory:", seed=False) as repo:
        for block in classics.values():
            saved = repo.add_block(block)
            assert saved.source_library_id is not None
            reloaded = repo.get_block_by_name(block.name)
            assert reloaded is not None
            assert len(reloaded.patches) == len(block.patches)
            assert reloaded.color_slots() == block.color_slots()

    # Export all 12 classic blocks as a .gracieblock pack and import them back cleanly
    pack_file = tmp_path / "classic_blocks.gracieblock"
    export_blocks_pack(list(classics.values()), pack_file)
    imported_blocks = import_blocks_pack(pack_file)
    assert len(imported_blocks) == 12
    assert {b.name for b in imported_blocks} == set(expected_specs)
    for block in imported_blocks:
        patch_count, slots = expected_specs[block.name]
        _assert_valid_unit_square_block(
            block, expected_patches=patch_count, expected_slots=slots
        )


def test_seam_erasing_dangling_lines_and_undo_redo() -> None:
    state = BlockDesignerState(grid_cols=2, grid_rows=2)

    # Half-drawn dangling line does not split the unit square
    assert state.add_seam((0.5, 0.0), (0.5, 0.5))
    assert len(state.patches) == 1

    # Completing the seam splits into 2 halves
    assert state.add_seam((0.5, 0.5), (0.5, 1.0))
    assert len(state.patches) == 2

    # Paint right half slot 2, then split horizontally -> both right quadrants inherit slot 2!
    right_idx = state.patch_index_at((0.75, 0.5))
    assert right_idx is not None
    assert state.paint_patch_slot(right_idx, 2)
    assert state.add_seam((0.0, 0.5), (1.0, 0.5))
    assert len(state.patches) == 4
    tr_idx = state.patch_index_at((0.75, 0.25))
    br_idx = state.patch_index_at((0.75, 0.75))
    assert tr_idx is not None and br_idx is not None
    assert state.patches[tr_idx].color_slot == 2
    assert state.patches[br_idx].color_slot == 2

    # Erase horizontal seam -> merges cleanly back into 2 vertical halves
    assert state.erase_seam_near((0.25, 0.5))
    assert len(state.patches) == 2

    # Undo restores the 4-patch; Redo merges back to 2-patch
    assert state.undo()
    assert len(state.patches) == 4
    assert state.redo()
    assert len(state.patches) == 2


def test_compose_block_from_canvas_selection_pinwheel_and_empty_cells() -> None:
    starters = {b.name: b for b in builtin_starter_blocks()}
    doc = QuiltDocument(
        name="Pinwheel Source Quilt",
        width_in=48.0,
        height_in=48.0,
        fabrics={
            "fab_dark": Fabric(name="Kona Indigo", color_hex="#2B4C7E"),
            "fab_light": Fabric(name="Kona Snow", color_hex="#F7F7F4"),
        },
        blocks={"blk_hst": starters["Half-Square Triangle"]},
        layers=[
            GridLayer(
                id="layer_1",
                name="Main Grid",
                grid_spec=GridSpec(cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0),
                cells={
                    "0,0": CellPlacement(
                        block_key="blk_hst",
                        rotation_deg=0,
                        slot_fabrics={1: "fab_dark", 2: "fab_light"},
                    ),
                    "1,0": CellPlacement(
                        block_key="blk_hst",
                        rotation_deg=90,
                        slot_fabrics={1: "fab_dark", 2: "fab_light"},
                    ),
                    "1,1": CellPlacement(
                        block_key="blk_hst",
                        rotation_deg=180,
                        slot_fabrics={1: "fab_dark", 2: "fab_light"},
                    ),
                    "0,1": CellPlacement(
                        block_key="blk_hst",
                        rotation_deg=270,
                        slot_fabrics={1: "fab_dark", 2: "fab_light"},
                    ),
                },
            )
        ],
    )
    layer = doc.get_layer("layer_1")
    assert isinstance(layer, GridLayer)

    pinwheel = compose_block_from_cells(
        doc, layer, ["0,0", "1,0", "0,1", "1,1"], name="Composed Pinwheel"
    )
    _assert_valid_unit_square_block(pinwheel, expected_patches=8, expected_slots={1, 2})
    assert pinwheel.grid_cols == 2
    assert pinwheel.grid_rows == 2

    # Composing a selection containing an empty cell fills the empty cell cleanly
    partial = compose_block_from_cells(
        doc, layer, ["1,0", "2,0"], name="Half Filled"
    )
    _assert_valid_unit_square_block(partial, expected_patches=3, expected_slots={1, 2, 3})


def test_svg_import_classic_blocks_and_transforms(tmp_path: Path) -> None:
    # 1. Economy Block SVG using <rect>, <polygon>, <path>, and viewBox
    economy_svg = """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
      <polygon points="0,0 50,0 0,50" fill="#2B4C7E"/>
      <polygon points="50,0 100,0 100,50" fill="#2B4C7E"/>
      <polygon points="100,50 100,100 50,100" fill="#2B4C7E"/>
      <polygon points="0,50 50,100 0,100" fill="#2B4C7E"/>
      <path d="M 50 0 L 100 50 L 50 100 L 0 50 Z" style="fill: #C88A2B; stroke: #000"/>
    </svg>
    """
    economy = import_block_from_svg_text(economy_svg, name="SVG Economy Block")
    _assert_valid_unit_square_block(economy, expected_patches=5, expected_slots={1, 2})

    # 2. Rail Fence SVG with <g transform="translate(...) scale(...)"> and <rect>
    rail_svg = """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">
      <g transform="translate(0, 0) scale(2, 2)">
        <rect x="0" y="0" width="60" height="20" fill="#2B4C7E"/>
        <rect x="0" y="20" width="60" height="20" fill="#F7F7F4"/>
        <rect x="0" y="40" width="60" height="20" fill="#C45B43"/>
      </g>
    </svg>
    """
    rail_file = tmp_path / "rail_fence.svg"
    rail_file.write_text(rail_svg, encoding="utf-8")
    rail = import_block_from_svg(rail_file)
    assert rail.name == "Rail Fence"
    _assert_valid_unit_square_block(rail, expected_patches=3, expected_slots={1, 2, 3})

    # 3. Four-Patch SVG using relative path commands (m, h, v, z)
    four_patch_svg = """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">
      <path d="M 0 0 h 100 v 100 h -100 z" fill="navy"/>
      <path d="M 100 0 h 100 v 100 h -100 z" fill="ivory"/>
      <path d="M 0 100 h 100 v 100 h -100 z" fill="ivory"/>
      <path d="M 100 100 h 100 v 100 h -100 z" fill="navy"/>
    </svg>
    """
    four_patch = import_block_from_svg_text(four_patch_svg, name="SVG Four-Patch")
    _assert_valid_unit_square_block(four_patch, expected_patches=4, expected_slots={1, 2})

    with pytest.raises(ValueError, match="No closed polygon shapes"):
        import_block_from_svg_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>")


def test_extract_blocks_from_gracie_project(tmp_path: Path) -> None:
    classics = _build_classic_blocks()
    doc = QuiltDocument(name="Sampler Quilt")
    doc.add_block(classics["Sawtooth Star"], key="blk_sawtooth")
    doc.add_block(classics["Churn Dash"], key="blk_churn")
    project_file = tmp_path / "sampler.gracie"
    save_project(doc, project_file)

    extracted = extract_blocks_from_project(project_file)
    assert {b.name for b in extracted} == {"Sawtooth Star", "Churn Dash"}
    assert all(b.source_library_id is None for b in extracted)
