from __future__ import annotations

import copy
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry.grid import create_grid_geometry
from gracie_blue.models import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CanvasBackgroundSpec,
    CellPlacement,
    Fabric,
    FPPLayer,
    FPPPiece,
    FPPSection,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
    StashItem,
)
from gracie_blue.operations import (
    QUILT_ARCHETYPES,
    build_quilt_from_archetype,
    collect_quilt_cut_pieces,
    estimate_yardage,
    run_quilt_preflight,
)
from gracie_blue.storage import (
    LibraryRepository,
    build_quilt_svg,
    builtin_starter_blocks,
    load_project,
    save_project,
)
from gracie_blue.ui import (
    MainWindow,
    StartScreenDialog,
    YardageDialog,
)
from gracie_blue.ui.preflight_dialog import PreflightCheckDialog


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_unified_cut_piece_collector_across_all_layer_types() -> None:
    blocks = {b.name: b for b in builtin_starter_blocks()}
    hst = copy.deepcopy(blocks["Half-Square Triangle"])
    hst.is_builtin = False
    fab_a = Fabric(name="Navy", color_hex="#1B2A49")
    fab_b = Fabric(name="Snow", color_hex="#F7F7F4")
    fab_c = Fabric(name="Gold", color_hex="#C88A2B")

    # Multi-layer doc covering Grid, Strip, Border, Freeform (hole), FPP, and Background
    sq_spec = GridSpec(
        grid_type="square",
        cols=2,
        rows=2,
        cell_width_in=6.0,
        cell_height_in=6.0,
        sashing_width_in=1.0,
        sashing_fabric_id="snow",
        sashing_cornerstones=True,
        sashing_cornerstone_fabric_id="gold",
        fit_to_canvas=False,
    )
    grid_layer = GridLayer(
        id="grid_1",
        name="Square Grid",
        grid_spec=sq_spec,
        cells={"0,0": CellPlacement(block_key="hst", slot_fabrics={1: "navy", 2: "snow"})},
    )
    strip_spec = GridSpec(
        grid_type="strip",
        orientation="horizontal",
        strip_style="jelly_roll",
        strip_width_in=2.0,
        strip_segment_length_in=0.0,
        clip_width_in=12.0,
        clip_height_in=4.0,
        fit_to_canvas=False,
    )
    strip_layer = GridLayer(
        id="strip_1",
        name="Strips",
        grid_spec=strip_spec,
        cells={
            "0,0": CellPlacement(block_key="solid", slot_fabrics={1: "gold"}),
            "0,1": CellPlacement(block_key="solid", slot_fabrics={1: "navy"}),
        },
    )
    solid_blk = copy.deepcopy(blocks["Solid Square"])
    solid_blk.is_builtin = False
    border_layer = BorderLayer(
        id="border_1",
        name="Outer Border",
        border_spec=BorderSpec(
            inner_bounds_in=RectBounds(2.0, 2.0, 12.0, 12.0),
            widths_in=BorderWidths.uniform(2.0),
            fill_mode="solid",
            edge_fabrics={e: "navy" for e in ("top", "right", "bottom", "left")},
        ),
    )
    ff_poly = FreeformPolygon(
        id="ff_ring",
        name="Halo Ring",
        points=[(-2.0, -2.0), (2.0, -2.0), (2.0, 2.0), (-2.0, 2.0)],
        holes=[[(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]],
        x_in=8.0,
        y_in=8.0,
        fabric_id="gold",
    )
    ff_layer = FreeformLayer(id="ff_1", name="Appliqué", polygons=[ff_poly])
    fpp_layer = FPPLayer(
        id="fpp_1",
        name="FPP Corner",
        sections=[
            FPPSection(
                id="sec_a",
                label="A",
                width_in=4.0,
                height_in=4.0,
                pieces=[
                    FPPPiece(1, [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], fabric_id="navy"),
                    FPPPiece(2, [(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], fabric_id="snow"),
                ],
            )
        ],
    )
    doc = QuiltDocument(
        name="All Layers Bundle",
        width_in=16.0,
        height_in=16.0,
        fabrics={"navy": fab_a, "snow": fab_b, "gold": fab_c},
        blocks={"hst": hst, "solid": solid_blk},
        canvas_background=CanvasBackgroundSpec(
            mode="fabric",
            fabric_id="snow",
            include_in_yardage=True,
        ),
        layers=[grid_layer, strip_layer, border_layer, ff_layer, fpp_layer],
    )

    bundle_poly = collect_quilt_cut_pieces(doc, need_polygons=True)
    bundle_fast = collect_quilt_cut_pieces(doc, need_polygons=False)
    report = estimate_yardage(doc)

    assert bundle_poly.total_count == bundle_fast.total_count == report.total_piece_count
    kinds = {p.kind for p in bundle_poly.pieces}
    assert {
        "grid_patch",
        "sashing",
        "border_solid",
        "freeform_polygon",
        "fpp_piece",
        "background",
    }.issubset(kinds)
    # Freeform ring subtracts inner 2x2 hole from outer 4x4 square -> 12.0 sq in
    ring_piece = next(p for p in bundle_poly.pieces if p.kind == "freeform_polygon")
    assert len(ring_piece.points_in) == 4
    assert len(ring_piece.holes_in) == 1
    assert ring_piece.finished_area_sq_in == pytest.approx(12.0, abs=1e-4)


def test_preflight_check_detects_all_issue_categories(tmp_path: Path) -> None:
    # 1. Empty quilt produces warning
    empty_doc = QuiltDocument(name="Empty Quilt", width_in=24.0, height_in=24.0, layers=[])
    rep_empty = run_quilt_preflight(empty_doc)
    assert not rep_empty.is_ready
    assert {i.code for i in rep_empty.issues} == {"empty_quilt"}

    # 2. Multi-issue quilt triggering unassigned, sketch, overlap, border, FPP, size & stash
    blocks = {b.name: b for b in builtin_starter_blocks()}
    star = copy.deepcopy(blocks["Sawtooth Star"])  # min_size_in == 6.0"
    star.is_builtin = False

    with LibraryRepository(tmp_path / "pf.db") as repo:
        lib_navy = repo.add_fabric(Fabric(name="PF Navy", color_hex="#1B2A49"))
        assert lib_navy.source_library_id is not None
        repo.add_stash_item(
            StashItem(fabric_id=lib_navy.source_library_id, cut_kind="yardage", length_in=4.5)
        )
        sketch_fab = Fabric(name="Concept Sky", color_hex="#93C5FD", fabric_type="sketch")

        # 4" cell (< 6" min for Sawtooth Star) + overlapping pieced border + tiny sharp FPP sliver
        grid1 = GridLayer(
            id="g_small",
            name="Tiny Star Grid",
            grid_spec=GridSpec(
                grid_type="square",
                cols=3,
                rows=3,
                cell_width_in=4.0,
                cell_height_in=4.0,
                fit_to_canvas=False,
            ),
            cells={
                "0,0": CellPlacement(block_key="star", slot_fabrics={1: "navy", 2: "sketch"}),
                "0,1": CellPlacement(block_key="star", slot_fabrics={1: "missing_id"}),
            },
        )
        border = BorderLayer(
            id="b_mismatch",
            name="Mismatch Border",
            border_spec=BorderSpec(
                inner_bounds_in=RectBounds(2.0, 2.0, 10.5, 10.5),
                widths_in=BorderWidths.uniform(2.0),
                fill_mode="pieced",
                pieced_block_key="star",
                pieced_unit_length_in=4.0,  # 10.5" doesn't divide evenly by 4.0"
                pieced_slot_fabrics={1: "navy", 2: "navy"},
                fit_to_canvas=False,
            ),
        )
        fpp_layer = FPPLayer(
            id="fpp_tiny",
            name="Tiny FPP",
            sections=[
                FPPSection(
                    id="sec_t",
                    label="A",
                    width_in=4.0,
                    height_in=4.0,
                    pieces=[
                        # Narrow 0.25" wide sharp sliver
                        FPPPiece(1, [(0.0, 0.0), (1.0, 0.0), (0.0, 0.06)], fabric_id="navy"),
                    ],
                )
            ],
        )
        doc = QuiltDocument(
            name="Issue Quilt",
            width_in=20.0,
            height_in=20.0,
            fabrics={"navy": lib_navy, "sketch": sketch_fab},
            blocks={"star": star},
            layers=[grid1, border, fpp_layer],
        )
        rep = run_quilt_preflight(doc, library_repo=repo)
        codes = {issue.code for issue in rep.issues}
        assert {
            "unassigned_fabrics",
            "sketch_colors",
            "layer_overlap",
            "border_unit_mismatch",
            "fpp_tiny_piece",
            "block_below_min_size",
            "stash_shortfall",
        }.issubset(codes)
        text = rep.format_text_report()
        assert "Pre-Flight Readiness Check — Issue Quilt" in text


def test_all_five_start_screen_archetypes_build_roundtrip_and_export(tmp_path: Path) -> None:
    assert len(QUILT_ARCHETYPES) == 5
    for spec in QUILT_ARCHETYPES:
        doc = build_quilt_from_archetype(spec.key)
        assert doc.layers
        yardage = estimate_yardage(doc)
        assert yardage.total_piece_count > 0, spec.key
        pf = run_quilt_preflight(doc)
        assert pf.error_count == 0, spec.key

        # .gracie round-trip + SVG build work cleanly for every archetype
        out_path = tmp_path / f"{spec.key}.gracie"
        save_project(doc, out_path)
        reloaded = load_project(out_path)
        assert reloaded == doc
        svg = build_quilt_svg(reloaded)
        assert "<svg" in svg


def test_on_point_medallion_archetype_is_exact_centered_and_symmetric() -> None:
    doc = build_quilt_from_archetype("on_point_medallion")
    grid_layer = next(layer for layer in doc.layers if isinstance(layer, GridLayer))
    geom = create_grid_geometry(grid_layer.grid_spec)
    bounds = geom.bounds_in()
    assert bounds.x + bounds.width / 2.0 == pytest.approx(doc.width_in / 2.0, abs=1e-4)
    assert bounds.y + bounds.height / 2.0 == pytest.approx(doc.height_in / 2.0, abs=1e-4)

    focal_placement = grid_layer.cells["1,2"]
    assert doc.blocks[focal_placement.block_key].name == "LeMoyne Star (CG)"
    focal_poly = geom.cell_polygon("1,2")
    xs = [pt[0] for pt in focal_poly]
    ys = [pt[1] for pt in focal_poly]
    assert (min(xs) + max(xs)) / 2.0 == pytest.approx(doc.width_in / 2.0, abs=1e-3)
    assert (min(ys) + max(ys)) / 2.0 == pytest.approx(doc.height_in / 2.0, abs=1e-3)

    corner_sizes = []
    for ck in ("-1,-1", "2,-1", "-1,5", "2,5"):
        cpoly = geom.cell_polygon(ck)
        cxs = [pt[0] for pt in cpoly]
        cys = [pt[1] for pt in cpoly]
        corner_sizes.append((round(max(cxs) - min(cxs), 4), round(max(cys) - min(cys), 4)))
    assert len(set(corner_sizes)) == 1

    outer_border = [layer for layer in doc.layers if isinstance(layer, BorderLayer)][-1]
    ob = outer_border.border_spec.outer_bounds_in()
    assert ob.x == pytest.approx(0.0, abs=1e-4)
    assert ob.y == pytest.approx(0.0, abs=1e-4)
    assert ob.width == pytest.approx(doc.width_in, abs=1e-4)
    assert ob.height == pytest.approx(doc.height_in, abs=1e-4)


def test_ui_start_screen_archetypes_and_preflight_dialog(qapp: QApplication) -> None:
    start = StartScreenDialog()
    try:
        assert start.start_tabs.count() == 2
        assert len(start.archetype_buttons) == 5
        doc = start.choose_archetype("jelly_roll_strip")
        assert start.selected_document is doc
        assert doc.name == "Jelly-Roll Strip Quilt"
    finally:
        start.close()

    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo, document=build_quilt_from_archetype("classic_sampler"))
    try:
        win.show()
        qapp.processEvents()
        pf_dlg = PreflightCheckDialog(
            win.document,
            library_repo=repo,
            show_continue_export=True,
            parent=win,
        )
        try:
            rep = pf_dlg.report()
            assert rep.total_pieces > 20
            pf_dlg.refresh_report()
        finally:
            pf_dlg.close()

        yd_dlg = YardageDialog(win.document, library_repo=repo, parent=win)
        try:
            assert hasattr(yd_dlg, "preflight_button")
        finally:
            yd_dlg.close()
    finally:
        win._is_modified = False
        win.close()
        repo.close()
