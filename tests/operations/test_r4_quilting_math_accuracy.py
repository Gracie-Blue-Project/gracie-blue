from __future__ import annotations

import math

from gracie_blue.geometry.border_pieced import (
    analyze_pieced_border_fit,
)
from gracie_blue.geometry.borders import (
    build_border_pieces,
    outermost_shaped_border_layer,
)
from gracie_blue.models.assets import Block, Fabric, Patch
from gracie_blue.models.document import CanvasBackgroundSpec, QuiltDocument
from gracie_blue.models.layers import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    GridLayer,
    GridSpec,
    RectBounds,
)
from gracie_blue.models.stash import StashItem
from gracie_blue.operations.cut_nesting import CutSheetConfig, build_nested_cut_plan
from gracie_blue.operations.cut_pieces import (
    collect_quilt_cut_pieces,
    polygon_outward_offset_bbox,
)
from gracie_blue.operations.stash_planner.backing_precuts import find_backing_stash_candidates
from gracie_blue.operations.yardage import (
    _estimate_backing_yards,
    _estimate_binding,
    build_wof_cutting_diagram,
    compute_on_point_setting_triangles,
    estimate_yardage,
)
from gracie_blue.storage.library import LibraryRepository


def test_exact_outward_offset_cut_sizes_for_non_rectangular_shapes() -> None:
    sa = 0.25
    # 4" square -> 4.5" x 4.5"
    short_s, long_s = polygon_outward_offset_bbox([(0, 0), (4, 0), (4, 4), (0, 4)], sa)
    assert math.isclose(short_s, 4.5, abs_tol=1e-4)
    assert math.isclose(long_s, 4.5, abs_tol=1e-4)

    # 4" HST -> leg = 4 + (2 + sqrt(2))*0.25 = 4.85355"
    short_s, long_s = polygon_outward_offset_bbox([(0, 0), (4, 0), (0, 4)], sa)
    expected_hst = 4.0 + (2.0 + math.sqrt(2.0)) * sa
    assert long_s >= expected_hst - 1e-3 or short_s >= expected_hst - 1e-3
    assert max(short_s, long_s) >= 4.85

    # 4" QST (base 4, height 2) -> base = 4 + 2*(1+sqrt(2))*0.25 = 5.207", height = 2.604"
    short_s, long_s = polygon_outward_offset_bbox([(0, 0), (4, 0), (2, 2)], sa)
    assert math.isclose(short_s, 2.0 + (1.0 + math.sqrt(2.0)) * sa, abs_tol=1e-2)
    assert math.isclose(long_s, 4.0 + 2.0 * (1.0 + math.sqrt(2.0)) * sa, abs_tol=1e-2)

    # 48" + 4" mitered border (outer 56", inner 48", height 4") -> outer >= 57.207"
    short_s, long_s = polygon_outward_offset_bbox([(0, 0), (56, 0), (52, 4), (4, 4)], sa)
    assert math.isclose(short_s, 4.5, abs_tol=1e-2)
    assert long_s >= 56.0 + 2.0 * (1.0 + math.sqrt(2.0)) * sa - 1e-2

    # 60° equilateral triangle side 4"
    h60 = 4.0 * math.sqrt(3.0) / 2.0
    short_s, long_s = polygon_outward_offset_bbox([(0, 0), (4, 0), (2, h60)], sa)
    assert math.isclose(short_s, h60 + 3.0 * sa, abs_tol=1e-2)
    assert math.isclose(long_s, 4.0 + 2.0 * math.sqrt(3.0) * sa, abs_tol=1e-2)


def test_zero_sa_sliver_no_zerodivision() -> None:
    doc = QuiltDocument(
        name="Tiny Sliver",
        width_in=20.0,
        height_in=20.0,
        seam_allowance_in=0.0,
        fabrics={"f": Fabric(name="Cotton", color_hex="#336699")},
        blocks={
            "sliver": Block(
                name="Sliver",
                patches=[
                    Patch(
                        patch_index=0,
                        points=[(0.0, 0.0), (1.0, 0.0), (1.0, 0.002), (0.0, 0.002)],
                        color_slot=1,
                    )
                ],
            )
        },
        layers=[
            GridLayer(
                id="g1",
                name="Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=1, rows=1, cell_width_in=10.0, cell_height_in=10.0
                ),
                cells={"0,0": CellPlacement(block_key="sliver", slot_fabrics={1: "f"})},
            )
        ],
    )
    report = estimate_yardage(doc)
    assert report.total_recommended_yards > 0


def test_binding_diagonal_join_and_backing_seam_boundaries() -> None:
    # 94" x 100" quilt -> perimeter 388" + 12" overage = 400"
    # On 40" usable WOF with 2.5" diagonal join loss (eff = 37.5"):
    # 10 strips give only 10*40 - 9*2.5 = 377.5" (< 388" perimeter!)
    strips, _yards = _estimate_binding(94.0, 100.0, binding_wof_in=42.0, trim_in=2.0)
    assert strips == 11
    net_len = strips * 40.0 - (strips - 1) * 2.5
    assert net_len >= 400.0

    # 72" x 80" quilt -> backing 80" x 88" on 40" usable WOF with 1/2" seam (1.0" loss/join):
    # 2 panels only yield 79.0" (< 80"), so 3 panels are required!
    bw, bh, backing_yd = _estimate_backing_yards(72.0, 80.0, backing_wof_in=42.0, trim_in=2.0)
    assert (bw, bh) == (80.0, 88.0)
    # 3 horizontal panels * 80" = 240" = 6.667 yd -> 6 3/4 yd (cheaper than 3*88" = 264")
    assert math.isclose(backing_yd, 6.75, abs_tol=1e-6)


def test_backing_stash_candidates_reject_false_positives(tmp_path) -> None:
    with LibraryRepository(tmp_path / "stash.db", seed=False) as repo:
        f_two_cuts = repo.add_fabric(
            Fabric(name="Two Remnants", color_hex="#112233", width_in=108.0)
        )
        f_mixed = repo.add_fabric(Fabric(name="Mixed Widths", color_hex="#445566", width_in=108.0))
        assert f_two_cuts.source_library_id is not None
        assert f_mixed.source_library_id is not None

        # Two separate 1.5-yd wideback remnants cannot make a 1-piece seamless 2.5-yd backing
        repo.add_stash_item(
            StashItem(
                fabric_id=f_two_cuts.source_library_id,
                cut_kind="remnant",
                width_in=108.0,
                length_in=54.0,
                quantity=1,
            )
        )
        repo.add_stash_item(
            StashItem(
                fabric_id=f_two_cuts.source_library_id,
                cut_kind="remnant",
                width_in=108.0,
                length_in=54.0,
                quantity=1,
            )
        )

        # One 108" x 18" strip + one 65" x 90" cut cannot make a 1-piece seamless 80" x 88" backing
        repo.add_stash_item(
            StashItem(
                fabric_id=f_mixed.source_library_id,
                cut_kind="remnant",
                width_in=108.0,
                length_in=18.0,
                quantity=1,
            )
        )
        repo.add_stash_item(
            StashItem(
                fabric_id=f_mixed.source_library_id,
                cut_kind="yardage",
                width_in=65.0,
                length_in=90.0,
                quantity=1,
            )
        )

        cands = find_backing_stash_candidates(72.0, 80.0, repo, include_insufficient=True)
        for c in cands:
            assert not (c.is_seamless and c.is_sufficient)


def test_cutter_nesting_zero_drop_and_skips_wholecloth_background() -> None:
    fab = Fabric(name="Blue", color_hex="#2B5B9E")
    sq_blk = Block(
        name="Square",
        patches=[Patch(patch_index=0, points=[(0, 0), (1, 0), (1, 1), (0, 1)], color_slot=1)],
    )
    # 10" x 10" finished -> 10.5" x 10.5" cut on 11.5" x 11.5" Cricut mat (usable 11" x 11")
    doc_cricut = QuiltDocument(
        name="Cricut Tight Fit",
        width_in=10.0,
        height_in=10.0,
        fabrics={"f": fab},
        blocks={"sq": sq_blk},
        canvas_background=CanvasBackgroundSpec(
            mode="fabric", fabric_id="f", include_in_yardage=True
        ),
        layers=[
            GridLayer(
                id="g",
                name="Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=1, rows=1, cell_width_in=10.0, cell_height_in=10.0
                ),
                cells={"0,0": CellPlacement(block_key="sq", slot_fabrics={1: "f"})},
            ),
        ],
    )
    plan = build_nested_cut_plan(
        doc_cricut,
        CutSheetConfig(sheet_width_in=11.5, sheet_height_in=11.5, include_calibration_square=True),
    )
    assert plan.total_piece_count == 1
    assert all(len(s.pieces) >= 1 for s in plan.sheets)

    # Oversized 20" x 2" border strip -> 20.5" x 2.5" cut with calibration square enabled
    doc_over = QuiltDocument(
        name="Oversized Strip",
        width_in=20.0,
        height_in=2.0,
        fabrics={"f": fab},
        blocks={"sq": sq_blk},
        layers=[
            GridLayer(
                id="g",
                name="Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=1, rows=1, cell_width_in=20.0, cell_height_in=2.0
                ),
                cells={"0,0": CellPlacement(block_key="sq", slot_fabrics={1: "f"})},
            )
        ],
    )
    plan_over = build_nested_cut_plan(
        doc_over,
        CutSheetConfig(
            sheet_width_in=11.5,
            sheet_height_in=11.5,
            grain_mode="locked_0_180",
            include_calibration_square=True,
        ),
    )
    assert plan_over.total_piece_count == 1
    assert all(len(s.pieces) >= 1 for s in plan_over.sheets)


def test_wof_diagram_continuous_batch_and_wholecloth_orientation() -> None:
    fab = Fabric(name="Border Fab", color_hex="#334455", width_in=42.0)
    doc = QuiltDocument(
        name="Wholecloth Test",
        width_in=30.0,
        height_in=50.0,
        fabrics={"f": fab},
        canvas_background=CanvasBackgroundSpec(
            mode="fabric", fabric_id="f", include_in_yardage=True
        ),
    )
    report = estimate_yardage(doc, waste_factor=1.0)
    # 30.5" x 50.5" fits in 1 single lengthwise panel (50.5" <= 40" usable width) -> 1.5 yd
    assert math.isclose(report.entries[0].exact_yards, 50.5 / 36.0, abs_tol=1e-4)

    # build_wof_cutting_diagram with count=10, per_w=8 (5" wide on 40" WOF) -> 10 pieces, NOT 16
    from gracie_blue.operations.yardage import CuttingGroup, FabricYardageEntry

    entry = FabricYardageEntry(
        fabric_id="f",
        fabric_name="Border",
        color_hex="#334455",
        width_in=42.0,
        usable_wof_in=40.0,
        piece_count=10,
        finished_area_sq_in=0.0,
        cut_area_sq_in=0.0,
        linear_inches=120.0,
        exact_yards=3.33,
        recommended_yards=3.375,
        cutting_groups=[
            CuttingGroup(
                cut_width_in=5.0,
                cut_height_in=60.0,
                count=10,
                sources=("Border",),
                cut_mode="continuous",
            )
        ],
    )
    diag = build_wof_cutting_diagram(entry)
    drawn = [p for s in diag.strips for p in s.pieces]
    assert len(drawn) == 10
    assert all(math.isclose(p.height_in, 60.0, abs_tol=1e-3) for p in drawn)


def test_pieced_border_fractional_offset_fit_and_on_point_bounds() -> None:
    fab = Fabric(name="Red", color_hex="#AA3333")
    blk = Block(
        name="Tri",
        patches=[Patch(patch_index=0, points=[(0, 0), (1, 0), (0, 1)], color_slot=1)],
    )
    spec_short = BorderSpec(
        inner_bounds_in=RectBounds(0, 0, 3.0, 3.0),
        widths_in=BorderWidths(2.0, 2.0, 2.0, 2.0),
        fill_mode="pieced",
        pieced_block_key="b",
        pieced_unit_length_in=4.0,
    )
    fit = analyze_pieced_border_fit(spec_short)
    assert fit.edges["top"].is_exact is False
    assert fit.edges["top"].remainder_in > 0.5

    spec_frac = BorderSpec(
        inner_bounds_in=RectBounds(0, 0, 24.0, 24.0),
        widths_in=BorderWidths(4.0, 4.0, 4.0, 4.0),
        corner_style="cornerstone",
        fill_mode="pieced",
        pieced_block_key="b",
        pieced_unit_length_in=4.0,
        pieced_rows=2,
        pieced_corner_mode="continuous",
        pieced_center_half_offset=True,
        pieced_edge_symmetry="mirror_inward",
        pieced_quilt_symmetry="rotational",
    )
    doc = QuiltDocument(
        name="Border Test",
        width_in=32.0,
        height_in=32.0,
        fabrics={"f": fab},
        blocks={"b": blk},
        layers=[BorderLayer(id="b1", name="Pieced", border_spec=spec_frac)],
    )
    pieces = build_border_pieces(spec_frac, doc)
    assert len(pieces) > 0
    corners = [p for p in pieces if p.region_kind == "cornerstone"]
    # 4 corners * 2 concentric rows = 8 corner pieces
    assert len(corners) == 8

    # Grid-bound inner shaped border must NOT be returned as outermost quilt shaped border
    doc_shaped = QuiltDocument(
        name="Inner Shaped",
        width_in=40.0,
        height_in=40.0,
        layers=[
            BorderLayer(
                id="inner_s",
                name="Inner Scallop",
                border_spec=BorderSpec(
                    inner_bounds_in=RectBounds(10, 10, 20, 20),
                    widths_in=BorderWidths(2, 2, 2, 2),
                    edge_shape="scalloped",
                    target_layer_id="g1",
                ),
            )
        ],
    )
    assert outermost_shaped_border_layer(doc_shaped) is None

    # On-Point setting triangles respect clip bounds and 1x1 gives 0 side triangles
    op_1x1 = GridLayer(
        id="op",
        name="1x1 On Point",
        grid_spec=GridSpec(
            grid_type="on_point",
            cols=1,
            rows=1,
            cell_width_in=10.0,
            cell_height_in=10.0,
            clip_width_in=14.14,
            clip_height_in=14.14,
        ),
    )
    op_spec = compute_on_point_setting_triangles(
        op_1x1,
        seam_allowance_in=0.25,
        canvas_bounds=RectBounds(0, 0, 80.0, 80.0),
    )
    assert op_spec.side_triangle_count == 0
    assert op_spec.side_squares_to_cut == 0

    bundle = collect_quilt_cut_pieces(doc, seam_allowance_in=0.25)
    assert bundle.total_count == len(pieces)
