from __future__ import annotations

import copy
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication
from shapely.geometry import Polygon as ShapelyPolygon

from gracie_blue.models import (
    CellPlacement,
    Fabric,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    QuiltDocument,
)
from gracie_blue.operations import (
    CutSheetConfig,
    build_nested_cut_plan,
    build_quilt_from_archetype,
    offset_cut_geometry,
)
from gracie_blue.storage import (
    LibraryRepository,
    build_cut_sheet_dxf,
    build_cut_sheet_svg,
    builtin_starter_blocks,
    export_cutter_sheets,
)
from gracie_blue.ui import ExportCutterSheetsDialog, MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_offset_cut_geometry_dog_ears_and_interior_holes() -> None:
    # 4" right triangle (HST): blunted dog-ears clip acute 45° tips (< unblunted area/span)
    tri = [(0.0, 0.0), (4.0, 0.0), (0.0, 4.0)]
    cut_blunt, score_poly = offset_cut_geometry(tri, seam_allowance_in=0.25, blunt_dog_ears=True)
    cut_sharp, _ = offset_cut_geometry(tri, seam_allowance_in=0.25, blunt_dog_ears=False)
    assert score_poly.area == pytest.approx(8.0, abs=1e-4)
    assert cut_blunt.area < cut_sharp.area
    assert (cut_blunt.bounds[2] - cut_blunt.bounds[0]) < (cut_sharp.bounds[2] - cut_sharp.bounds[0])

    # 90-degree square preserves exact razor-sharp offset (1.414 < mitre_limit=1.65)
    sq = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
    cut_sq, _ = offset_cut_geometry(sq, seam_allowance_in=0.25, blunt_dog_ears=True)
    assert cut_sq.area == pytest.approx(4.5 * 4.5, abs=1e-4)

    # Ring with interior hole shrinks hole inward by SA
    ring_outer = [(0.0, 0.0), (6.0, 0.0), (6.0, 6.0), (0.0, 6.0)]
    ring_hole = ((2.0, 2.0), (4.0, 2.0), (4.0, 4.0), (2.0, 4.0))
    cut_ring, score_ring = offset_cut_geometry(ring_outer, (ring_hole,), seam_allowance_in=0.25)
    assert len(score_ring.interiors) == 1
    assert len(cut_ring.interiors) == 1
    assert ShapelyPolygon(cut_ring.interiors[0]).area == pytest.approx(1.5 * 1.5, abs=1e-3)


def test_nested_cut_plan_grain_modes_collision_pagination_and_svg_dxf(tmp_path: Path) -> None:
    blocks = {b.name: b for b in builtin_starter_blocks()}
    hst = copy.deepcopy(blocks["Half-Square Triangle"])
    hst.is_builtin = False
    fab_a = Fabric(name="Kona Navy", color_hex="#1B2A49")
    fab_b = Fabric(name="Kona Snow", color_hex="#F7F7F4")

    cells = {
        f"{r},{c}": CellPlacement(
            block_key="hst",
            rotation_deg=((r + c) % 4) * 90,
            slot_fabrics={1: "navy", 2: "snow"},
        )
        for r in range(3)
        for c in range(3)
    }
    ring_poly = FreeformPolygon(
        id="ring_1",
        name="Halo",
        points=[(-1.5, -1.5), (1.5, -1.5), (1.5, 1.5), (-1.5, 1.5)],
        holes=[[(-0.7, -0.7), (0.7, -0.7), (0.7, 0.7), (-0.7, 0.7)]],
        x_in=9.0,
        y_in=9.0,
        fabric_id="navy",
    )
    doc = QuiltDocument(
        name="Nesting Test Quilt",
        width_in=18.0,
        height_in=18.0,
        seam_allowance_in=0.25,
        fabrics={"navy": fab_a, "snow": fab_b},
        blocks={"hst": hst},
        layers=[
            GridLayer(
                id="g1",
                name="HST Field",
                grid_spec=GridSpec(
                    grid_type="square",
                    cols=3,
                    rows=3,
                    cell_width_in=6.0,
                    cell_height_in=6.0,
                ),
                cells=cells,
            ),
            FreeformLayer(id="ff1", name="Applique", polygons=[ring_poly]),
        ],
    )

    # Small 11.5"x11.5" Cricut mat forces multi-sheet pagination per fabric
    cfg_rot = CutSheetConfig(
        sheet_width_in=11.5,
        sheet_height_in=11.5,
        margin_in=0.25,
        kerf_spacing_in=0.125,
        grain_mode="rot_90",
        blunt_dog_ears=True,
    )
    plan_rot = build_nested_cut_plan(doc, cfg_rot)
    assert plan_rot.total_piece_count == 19
    assert len(plan_rot.sheets) >= 4
    for sh in plan_rot.sheets:
        assert all(p.rotation_deg in (0.0, 90.0, 180.0, 270.0) for p in sh.pieces)
        # Disjoint cut polygons respecting kerf gap + inside sheet margin + clear of calibration box
        cal_poly = (
            ShapelyPolygon(
                [
                    (sh.calibration_rect_in[0], sh.calibration_rect_in[1]),
                    (sh.calibration_rect_in[0] + 1.0, sh.calibration_rect_in[1]),
                    (sh.calibration_rect_in[0] + 1.0, sh.calibration_rect_in[1] + 1.0),
                    (sh.calibration_rect_in[0], sh.calibration_rect_in[1] + 1.0),
                ]
            )
            if sh.calibration_rect_in is not None
            else None
        )
        geoms = [
            ShapelyPolygon(p.cut_outline_in, [list(h) for h in p.cut_holes_in])
            for p in sh.pieces
        ]
        for i, ga in enumerate(geoms):
            bx0, by0, bx1, by1 = ga.bounds
            assert bx0 >= sh.margin_in - 1e-4
            assert by0 >= sh.margin_in - 1e-4
            assert bx1 <= sh.sheet_width_in - sh.margin_in + 1e-4
            assert by1 <= sh.sheet_height_in - sh.margin_in + 1e-4
            if cal_poly is not None:
                assert ga.distance(cal_poly) >= cfg_rot.kerf_spacing_in - 0.02
            for gb in geoms[i + 1 :]:
                assert ga.distance(gb) >= cfg_rot.kerf_spacing_in - 0.02

    # Locked grain mode only uses 0 / 180 deg
    cfg_locked = CutSheetConfig(
        sheet_width_in=24.0, sheet_height_in=18.0, grain_mode="locked_0_180"
    )
    plan_locked = build_nested_cut_plan(doc, cfg_locked)
    for sh in plan_locked.sheets:
        assert all(p.rotation_deg in (0.0, 180.0) for p in sh.pieces)

    # SVG + DXF export output checks
    out_plan, written = export_cutter_sheets(doc, tmp_path / "cam_out", config=cfg_rot)
    assert len(written) == len(out_plan.sheets) * 2
    first_svg = build_cut_sheet_svg(out_plan.sheets[0], config=cfg_rot)
    assert 'width="11.5000in"' in first_svg
    assert 'stroke="#FF0000"' in first_svg
    assert 'stroke="#0000FF"' in first_svg
    assert 'id="calibration"' in first_svg

    cfg_no_score = CutSheetConfig(include_score_lines=False, include_labels=False)
    svg_clean = build_cut_sheet_svg(out_plan.sheets[0], config=cfg_no_score)
    assert 'id="score-seam-lines"' not in svg_clean
    assert 'id="labels"' not in svg_clean

    dxf_txt = build_cut_sheet_dxf(out_plan.sheets[0], config=cfg_rot)
    for token in ("AC1009", "TABLES", "LAYER", "CUT", "SCORE", "CALIBRATION", "POLYLINE", "EOF"):
        assert token in dxf_txt


def test_oversized_piece_pagination_and_ui_cutter_dialog(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    doc = build_quilt_from_archetype("jelly_roll_strip")
    # Small Cricut mat triggers oversized border handling gracefully
    small_cfg = CutSheetConfig(sheet_width_in=11.5, sheet_height_in=11.5)
    plan = build_nested_cut_plan(doc, small_cfg)
    assert len(plan.oversized_piece_ids) >= 1
    assert plan.total_piece_count > 10

    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo, document=doc)
    try:
        win.show()
        qapp.processEvents()
        assert hasattr(win, "action_export_cutter_sheets")

        dlg = ExportCutterSheetsDialog(win.document, library_repo=repo, parent=win)
        try:
            assert dlg.plan().total_piece_count > 10
            assert dlg.selected_formats() == ("svg", "dxf")
            cricut_idx = dlg.bed_preset_combo.findData("cricut_12x24")
            assert cricut_idx >= 0
            dlg.bed_preset_combo.setCurrentIndex(cricut_idx)
            qapp.processEvents()
            assert dlg.width_spin.value() == pytest.approx(11.5)
            assert dlg.height_spin.value() == pytest.approx(23.5)
        finally:
            dlg.close()

        exported_plan, files = win.export_cutter_cut_sheets(tmp_path / "ui_cam")
        assert len(files) == len(exported_plan.sheets) * 2
        assert all(p.is_file() for p in files)
    finally:
        win._is_modified = False
        win.close()
        repo.close()
