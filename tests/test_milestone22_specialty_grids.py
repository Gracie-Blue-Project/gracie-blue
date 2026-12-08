from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    AppleCoreGrid,
    ClamshellGrid,
    TumblerGrid,
    build_specialty_grid_templates,
    create_grid_geometry,
    polygon_interior_point,
    polygon_signed_area,
)
from gracie_blue.models import CellPlacement, Fabric, GridLayer, GridSpec, QuiltDocument, RectBounds
from gracie_blue.operations import estimate_yardage
from gracie_blue.storage import (
    LibraryRepository,
    build_quilt_svg,
    builtin_starter_blocks,
    export_specialty_templates_pdf,
    load_project,
    save_project,
)
from gracie_blue.ui.dialogs import AddGridLayerDialog, NewQuiltDialog
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.mark.parametrize(
    ("grid_type", "cls", "cw", "ch", "expected_unit_area"),
    [
        ("clamshell", ClamshellGrid, 6.0, 6.0, 18.0),  # 2 * R^2 = 2 * 9 = 18
        ("apple_core", AppleCoreGrid, 6.0, 6.0, 36.0),  # S^2 = 36
        ("tumbler", TumblerGrid, 4.0, 5.0, 20.0),  # W * H = 20
    ],
)
def test_specialty_interlocking_grids_exact_area_partition_and_hit_testing(
    grid_type: str,
    cls: type,
    cw: float,
    ch: float,
    expected_unit_area: float,
) -> None:
    # 1. Unclipped single tile has exact theoretical area
    raw_spec = GridSpec(grid_type=grid_type, cols=2, rows=2, cell_width_in=cw, cell_height_in=ch)
    raw_geom = create_grid_geometry(raw_spec)
    assert isinstance(raw_geom, cls)
    for k in raw_geom.all_cell_keys():
        poly = raw_geom.cell_polygon(k)
        assert abs(polygon_signed_area(poly)) == pytest.approx(expected_unit_area, rel=1e-2)
        pt = polygon_interior_point(poly)
        assert raw_geom.cell_at_point(*pt) == k

    # 2. Clipped quilt canvas has exact zero-gap, zero-overlap partition (sum == W * H)
    canvas = RectBounds(x=0.0, y=0.0, width=30.0, height=24.0)
    clip_spec = GridSpec(
        grid_type=grid_type,
        cols=5,
        rows=4,
        cell_width_in=cw,
        cell_height_in=ch,
        clip_width_in=30.0,
        clip_height_in=24.0,
    )
    clip_geom = create_grid_geometry(clip_spec, canvas_bounds=canvas)
    keys = clip_geom.all_cell_keys()
    assert len(keys) >= 12
    total_area = sum(abs(polygon_signed_area(clip_geom.cell_polygon(k))) for k in keys)
    assert total_area == pytest.approx(30.0 * 24.0, rel=1e-2)

    # Interior hit-test works on clipped cells too
    for k in keys[:8]:
        pt = polygon_interior_point(clip_geom.cell_polygon(k))
        assert clip_geom.cell_at_point(*pt) == k


def test_specialty_templates_seam_allowance_notches_yardage_svg_and_pdf(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    solid_blk = next(b for b in builtin_starter_blocks() if b.name == "Solid Square")
    solid_blk.is_builtin = False

    for gtype, cw, ch, min_notches in (
        ("clamshell", 6.0, 6.0, 6),
        ("apple_core", 6.0, 6.0, 4),
        ("tumbler", 4.0, 5.0, 4),
    ):
        spec = GridSpec(
            grid_type=gtype,
            cols=4,
            rows=4,
            cell_width_in=cw,
            cell_height_in=ch,
            clip_width_in=24.0,
            clip_height_in=24.0,
        )
        templates = build_specialty_grid_templates(spec, seam_allowance_in=0.25)
        assert len(templates) == 1
        tmpl = templates[0]
        assert len(tmpl.notches) >= min_notches
        assert tmpl.cut_width_in > tmpl.finished_width_in + 0.2
        assert tmpl.cut_height_in > tmpl.finished_height_in + 0.2
        assert abs(polygon_signed_area(tmpl.cut_points)) > abs(
            polygon_signed_area(tmpl.finished_points)
        )

        # Full pipeline: .gracie save/load, yardage, SVG export, and 1:1 Template PDF export
        geom = create_grid_geometry(spec, canvas_bounds=RectBounds(0.0, 0.0, 24.0, 24.0))
        keys = geom.all_cell_keys()
        doc = QuiltDocument(
            name=f"{gtype.title()} Quilt",
            width_in=24.0,
            height_in=24.0,
            fabrics={
                "f1": Fabric(name="Kona Indigo", color_hex="#2B4C7E"),
                "f2": Fabric(name="Kona Snow", color_hex="#F7F7F4"),
            },
            blocks={"solid": solid_blk},
            layers=[
                GridLayer(
                    id=f"grid_{gtype}",
                    name=f"{gtype.title()} Layer",
                    grid_spec=spec,
                    cells={
                        k: CellPlacement(
                            block_key="solid",
                            slot_fabrics={1: "f1" if i % 2 == 0 else "f2"},
                        )
                        for i, k in enumerate(keys)
                    },
                )
            ],
        )
        gracie_path = tmp_path / f"{gtype}.gracie"
        save_project(doc, gracie_path)
        loaded = load_project(gracie_path)
        assert loaded == doc

        report = estimate_yardage(loaded)
        assert report.total_piece_count == len(keys)
        total_fin_area = sum(e.finished_area_sq_in for e in report.entries)
        assert total_fin_area == pytest.approx(24.0 * 24.0, rel=1e-2)

        svg = build_quilt_svg(loaded)
        assert svg.count("<polygon") >= len(keys)

        pdf_path = tmp_path / f"{gtype}_templates.pdf"
        pages = export_specialty_templates_pdf(loaded, pdf_path)
        assert pages >= 1
        assert pdf_path.exists()
        assert pdf_path.stat().st_size > 500


def test_ui_specialty_grids_dialogs_properties_and_alternating_fills(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        # 1. NewQuiltDialog supports Clamshell, Apple Core, Tumbler with exact W x H
        for gtype, expected_h_enabled in (
            ("clamshell", False),
            ("apple_core", False),
            ("tumbler", True),
        ):
            nq = NewQuiltDialog(initial_grid_type=gtype)
            try:
                assert nq.grid_type_combo.currentData() == gtype
                assert nq.cell_height_spin.isEnabled() is expected_h_enabled
                nq.quilt_width_spin.setValue(48.0)
                nq.quilt_height_spin.setValue(60.0)
                nq.cell_width_spin.setValue(6.0)
                if expected_h_enabled:
                    nq.cell_height_spin.setValue(7.5)
                built = nq.build_document()
                assert built.width_in == pytest.approx(48.0)
                assert built.height_in == pytest.approx(60.0)
                assert isinstance(built.layers[0], GridLayer)
                assert built.layers[0].grid_spec.grid_type == gtype
            finally:
                nq.close()

        # 2. AddGridLayerDialog supports Tumbler height
        agd = AddGridLayerDialog()
        try:
            agd.grid_type_combo.setCurrentIndex(agd.grid_type_combo.findData("tumbler"))
            assert agd.cell_height_spin.isEnabled() is True
            _, spec = agd.build_name_and_spec()
            assert spec.grid_type == "tumbler"
        finally:
            agd.close()

        # 3. MainWindow switching & one-click Fill Alternate Rows / Fill Alternating
        for gtype, expected_btn in (
            ("clamshell", "Fill Alternate Rows"),
            ("apple_core", "Fill Alternating"),
            ("tumbler", "Fill Alternating"),
        ):
            idx = win.properties_panel.grid_type_combo.findData(gtype)
            assert idx >= 0
            win.properties_panel.grid_type_combo.setCurrentIndex(idx)
            assert win.tool_options.fabric_grid_mode is True
            assert win.tool_options.fill_empty_button.text() == expected_btn
            win.clear_all_cells_on_active_layer()
            filled = win.fill_empty_cells_on_active_layer()
            assert filled > 10
            grid = win.document.layers[0]
            assert isinstance(grid, GridLayer)
            used_fabs = {c.slot_fabrics.get(1) for c in grid.cells.values()}
            assert len(used_fabs) >= 2
            assert win.fit_grid_units_to_inner_body(grid.id) is True
    finally:
        win._is_modified = False
        win.close()
        repo.close()
