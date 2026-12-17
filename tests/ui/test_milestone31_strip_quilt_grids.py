from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    StripGrid,
    create_grid_geometry,
    polygon_interior_point,
)
from gracie_blue.models import (
    STRIP_STYLES,
    STRIP_SYMMETRY_MODES,
    Fabric,
    GridLayer,
    GridSpec,
    RectBounds,
)
from gracie_blue.operations import (
    build_palette_from_fabrics,
    compute_strip_cut_plan,
    estimate_yardage,
    fill_strip_grid_from_palette,
)
from gracie_blue.storage import (
    LibraryRepository,
    export_quilt_png,
    export_quilt_svg,
    load_project,
    save_project,
)
from gracie_blue.ui.dialogs import (
    AddGridLayerDialog,
    NewQuiltDialog,
    YardageDialog,
    create_new_quilt_document,
)
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture()
def window(qapp: QApplication) -> Generator[MainWindow]:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    win.show()
    qapp.processEvents()
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def _make_sample_fabrics(count: int = 5) -> list[Fabric]:
    specs = [
        ("Azure Sky", "#2B5B9E"),
        ("Soft Mist", "#9CC2E6"),
        ("Cream Linen", "#F5F0E6"),
        ("Rosewood", "#B84A62"),
        ("Forest Pine", "#2E6F40"),
        ("Golden Wheat", "#D9A441"),
    ]
    return [Fabric(name=name, color_hex=hex_c) for name, hex_c in specs[:count]]


def test_strip_grid_styles_orientations_and_hit_testing() -> None:
    bounds = RectBounds(0.0, 0.0, 24.0, 24.0)
    for style in STRIP_STYLES:
        for orient in ("horizontal", "vertical"):
            spec = GridSpec(
                grid_type="strip",
                strip_style=style,
                orientation=orient,
                strip_width_in=2.0,
                strip_segment_length_in=6.0,
                strip_variable_widths_in=[1.0, 2.0, 3.0],
                strip_variable_lengths_in=[6.0, 12.0, 6.0],
                strip_stagger_ratio=0.5,
                strip_bargello_amplitude=2,
                strip_rail_count=3,
                clip_width_in=24.0,
                clip_height_in=24.0,
            )
            geom = create_grid_geometry(spec, canvas_bounds=bounds)
            assert isinstance(geom, StripGrid)
            keys = geom.all_cell_keys()
            assert len(keys) >= 4
            for k in keys:
                poly = geom.cell_polygon(k)
                assert len(poly) >= 4
                pt = polygon_interior_point(poly)
                assert pt is not None
                hit = geom.cell_at_point(pt[0], pt[1])
                assert hit == k, f"hit mismatch for style={style} orient={orient} key={k}"
                fin_w, fin_l = geom.cell_dimensions_in(k)
                assert fin_w > 0.0 and fin_l > 0.0

    # Verify exact Jelly Roll (2.0" finished) & Honeybun (1.0" finished) full-width strips
    jr_spec = GridSpec(
        grid_type="strip",
        strip_style="jelly_roll",
        orientation="horizontal",
        strip_width_in=2.0,
        strip_segment_length_in=0.0,
        clip_width_in=24.0,
        clip_height_in=10.0,
    )
    jr_geom = create_grid_geometry(jr_spec, canvas_bounds=RectBounds(0.0, 0.0, 24.0, 10.0))
    assert isinstance(jr_geom, StripGrid)
    assert len(jr_geom.all_cell_keys()) == 5
    assert jr_geom.cell_dimensions_in("0,0") == (2.0, 24.0)

    hb_spec = GridSpec(
        grid_type="strip",
        strip_style="jelly_roll",
        orientation="horizontal",
        strip_width_in=1.0,
        strip_segment_length_in=0.0,
        clip_width_in=20.0,
        clip_height_in=6.0,
    )
    hb_geom = create_grid_geometry(hb_spec, canvas_bounds=RectBounds(0.0, 0.0, 20.0, 6.0))
    assert isinstance(hb_geom, StripGrid)
    assert len(hb_geom.all_cell_keys()) == 6
    assert hb_geom.cell_dimensions_in("0,0") == (1.0, 20.0)


def test_strip_grid_symmetry_modes() -> None:
    bounds = RectBounds(0.0, 0.0, 24.0, 12.0)
    spec = GridSpec(
        grid_type="strip",
        strip_style="brick",
        orientation="horizontal",
        strip_width_in=2.0,
        strip_segment_length_in=6.0,
        strip_stagger_ratio=0.0,
        clip_width_in=24.0,
        clip_height_in=12.0,
    )
    geom = create_grid_geometry(spec, canvas_bounds=bounds)
    assert isinstance(geom, StripGrid)
    for mode in STRIP_SYMMETRY_MODES:
        targets = geom.symmetric_cell_keys("0,0", mode)
        assert "0,0" in targets
        if mode in ("none", "wave_repeat"):
            assert targets == ["0,0"]
        elif mode in ("mirror_h", "mirror_v"):
            assert len(targets) >= 2
        elif mode == "mirror_4way":
            assert len(targets) >= 4


def test_strip_grid_project_io_round_trip(tmp_path: Path) -> None:
    doc = create_new_quilt_document(
        name="Variable Bargello Strip Quilt",
        grid_type="strip",
        quilt_width_in=36.0,
        quilt_height_in=48.0,
        orientation="vertical",
        strip_style="bargello",
        strip_width_in=1.5,
        strip_segment_length_in=9.0,
        strip_symmetry_mode="mirror_4way",
    )
    layer = doc.layers[0]
    assert isinstance(layer, GridLayer)
    layer.grid_spec = GridSpec(
        grid_type="strip",
        orientation="vertical",
        clip_width_in=36.0,
        clip_height_in=48.0,
        strip_style="bargello",
        strip_width_in=1.5,
        strip_segment_length_in=9.0,
        strip_variable_widths_in=[1.0, 2.0, 1.5],
        strip_variable_lengths_in=[6.0, 12.0],
        strip_stagger_ratio=0.35,
        strip_bargello_amplitude=4,
        strip_rail_count=4,
        strip_symmetry_mode="mirror_4way",
    )
    fpath = tmp_path / "strip_roundtrip.gracie"
    save_project(doc, fpath)
    loaded = load_project(fpath)
    loaded_layer = loaded.layers[0]
    assert isinstance(loaded_layer, GridLayer)
    gs = loaded_layer.grid_spec
    assert gs.grid_type == "strip"
    assert gs.orientation == "vertical"
    assert gs.strip_style == "bargello"
    assert gs.strip_width_in == pytest.approx(1.5)
    assert gs.strip_segment_length_in == pytest.approx(9.0)
    assert gs.strip_variable_widths_in == [1.0, 2.0, 1.5]
    assert gs.strip_variable_lengths_in == [6.0, 12.0]
    assert gs.strip_stagger_ratio == pytest.approx(0.35)
    assert gs.strip_bargello_amplitude == 4
    assert gs.strip_rail_count == 4
    assert gs.strip_symmetry_mode == "mirror_4way"


def test_strip_cutting_ffd_wof_packing_and_yardage_integration() -> None:
    doc = create_new_quilt_document(
        name="Jelly Roll Brick",
        grid_type="strip",
        quilt_width_in=40.0,
        quilt_height_in=12.0,
        orientation="horizontal",
        strip_style="brick",
        strip_width_in=2.0,  # 2.5" cut with 0.25" SA
        strip_segment_length_in=10.0,  # 10.5" cut per segment (3 fit in 41" WOF!)
    )
    fab_a, fab_b = _make_sample_fabrics(2)
    doc.fabrics = {"f1": fab_a, "f2": fab_b}
    layer = doc.layers[0]
    assert isinstance(layer, GridLayer)
    layer.grid_spec.strip_stagger_ratio = 0.0
    filled = fill_strip_grid_from_palette(
        doc, layer, ["f1", "f2"], mode="band_cycle"
    )
    assert filled == 6 * 4  # 6 strips (2" high in 12") × 4 segments (10" in 40")

    plans = compute_strip_cut_plan(doc, wof_in=42.0, seam_allowance_in=0.25)
    assert len(plans) == 2
    for plan in plans:
        assert len(plan.groups) == 1
        grp = plan.groups[0]
        assert grp.cut_width_in == pytest.approx(2.5)
        assert grp.finished_width_in == pytest.approx(2.0)
        assert grp.piece_count == 12
        # 12 pieces × 10.5" cut: 3 fit per 41" usable WOF -> 4 WOF strips
        assert grp.wof_strips_needed == 4
        assert grp.jelly_roll_strips_equiv == 4
        assert grp.yardage_yd == pytest.approx(0.375)  # 4 * 2.5" = 10" / 36 = 0.277 -> 3/8 yd

    report = estimate_yardage(doc)
    assert len(report.strip_cut_plans) == 2
    txt = report.format_text_report()
    assert "Strip Quilt WOF Cutting Plan:" in txt
    assert '2.50" cut × 4 WOF strip(s)' in txt

    # Honeybun (1.0" fin -> 1.5" cut)
    hb_doc = create_new_quilt_document(
        name="Honeybun",
        grid_type="strip",
        quilt_width_in=20.0,
        quilt_height_in=4.0,
        orientation="horizontal",
        strip_style="jelly_roll",
        strip_width_in=1.0,
    )
    hb_doc.fabrics = {"f1": fab_a}
    hb_layer = hb_doc.layers[0]
    assert isinstance(hb_layer, GridLayer)
    fill_strip_grid_from_palette(hb_doc, hb_layer, ["f1"], mode="band_cycle")
    hb_plans = compute_strip_cut_plan(hb_doc)
    assert hb_plans[0].groups[0].cut_width_in == pytest.approx(1.5)


def test_new_quilt_and_add_layer_dialogs_strip_mode(qapp: QApplication) -> None:
    dlg = NewQuiltDialog()
    idx = dlg.grid_type_combo.findData("strip")
    assert idx >= 0
    dlg.grid_type_combo.setCurrentIndex(idx)
    assert dlg._strip_container.isVisible() or not dlg._modular_container.isVisible()
    # Select Honeybun preset (1.0" fin / 1.5" cut)
    hb_idx = dlg.strip_width_preset_combo.findData(1.0)
    assert hb_idx >= 0
    dlg.strip_width_preset_combo.setCurrentIndex(hb_idx)
    assert dlg.strip_width_spin.value() == pytest.approx(1.0)
    assert '1.5"' in dlg._strip_cut_hint.text()
    v_idx = dlg.strip_orientation_combo.findData("vertical")
    dlg.strip_orientation_combo.setCurrentIndex(v_idx)
    b_idx = dlg.strip_style_combo.findData("bargello")
    dlg.strip_style_combo.setCurrentIndex(b_idx)
    doc = dlg.build_document()
    layer = doc.layers[0]
    assert isinstance(layer, GridLayer)
    assert layer.grid_spec.grid_type == "strip"
    assert layer.grid_spec.orientation == "vertical"
    assert layer.grid_spec.strip_style == "bargello"
    assert layer.grid_spec.strip_width_in == pytest.approx(1.0)

    add_dlg = AddGridLayerDialog()
    s_idx = add_dlg.grid_type_combo.findData("strip")
    assert s_idx >= 0
    add_dlg.grid_type_combo.setCurrentIndex(s_idx)
    assert add_dlg.strip_style_combo.isEnabled()
    assert not add_dlg.cols_spin.isEnabled()
    jr_idx = add_dlg.strip_preset_combo.findData(2.0)
    add_dlg.strip_preset_combo.setCurrentIndex(jr_idx)
    rf_idx = add_dlg.strip_style_combo.findData("rail_fence")
    add_dlg.strip_style_combo.setCurrentIndex(rf_idx)
    name, spec = add_dlg.build_name_and_spec()
    assert name == "Custom Grid"
    assert spec.grid_type == "strip"
    assert spec.strip_style == "rail_fence"
    assert spec.strip_width_in == pytest.approx(2.0)


def test_properties_panel_and_yardage_dialog_strip_controls(window: MainWindow) -> None:
    doc = create_new_quilt_document(
        name="Strip Inspector",
        grid_type="strip",
        quilt_width_in=24.0,
        quilt_height_in=24.0,
        strip_style="variable",
        strip_width_in=2.0,
    )
    fabs = _make_sample_fabrics(3)
    for i, fab in enumerate(fabs, start=1):
        doc.fabrics[f"f{i}"] = fab
    window.load_document(doc)
    window._refresh_properties_panel()
    pp = window.properties_panel
    layer = doc.layers[0]
    assert isinstance(layer, GridLayer)

    assert not pp.grid_strip_box.isHidden()
    assert pp.grid_strip_cut_label.text() == 'Cut: 2.5"'
    assert pp.grid_strip_var_widths_edit.isEnabled()
    assert not pp.grid_strip_stagger_spin.isEnabled()

    emitted: list[GridSpec] = []
    pp.grid_spec_changed.connect(lambda _lid, gs: emitted.append(gs))
    pp.grid_strip_var_widths_edit.setText("1.0, 2.0, 3.0")
    pp.grid_strip_var_widths_edit.editingFinished.emit()
    assert emitted and emitted[-1].strip_variable_widths_in == [1.0, 2.0, 3.0]

    # Check YardageDialog WOF Strip Cut box before and after filling
    empty_yd = YardageDialog(doc)
    assert not empty_yd.strip_cut_box.isVisible()

    window.fill_strip_layer_from_palette(["f1", "f2", "f3"], mode="bargello_wave")
    filled_yd = YardageDialog(doc)
    assert not filled_yd.strip_cut_box.isHidden()
    assert "WOF strip(s)" in filled_yd.strip_cut_label.text()
    empty_yd.close()
    filled_yd.close()


def test_mainwindow_strip_symmetry_palette_fill_undo_and_export(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    doc = create_new_quilt_document(
        name="Bargello M32 Flow",
        grid_type="strip",
        quilt_width_in=24.0,
        quilt_height_in=12.0,
        orientation="horizontal",
        strip_style="brick",
        strip_width_in=2.0,
        strip_segment_length_in=6.0,
        strip_symmetry_mode="mirror_4way",
    )
    doc.layers[0].grid_spec.strip_stagger_ratio = 0.0  # clean 4-way grid alignment
    fabs = _make_sample_fabrics(4)
    stored_fabs = [window._library_repo.add_fabric(f) for f in fabs]
    palette = build_palette_from_fabrics("Coastal Strip Palette", stored_fabs)
    saved_pal = window._library_repo.add_color_palette(palette)
    pools = window._scrappy_fabric_pools()
    assert f"palette:{saved_pal.source_library_id}" in pools

    window.load_document(doc)
    window.palette.select_fabric(stored_fabs[0])
    layer = doc.layers[0]
    assert isinstance(layer, GridLayer)

    # Symmetric click-painting paints all 4 book-fold mirror segments at once
    window._on_cell_clicked("0,0", Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    assert len(window._document.layers[0].cells) == 4  # type: ignore[attr-defined]
    window.undo()
    assert len(window._document.layers[0].cells) == 0  # type: ignore[attr-defined]

    # Fill from M32 saved palette -> undo -> redo
    pal_keys = [window._ensure_document_fabric_key(f) for f in stored_fabs]
    filled = window.fill_strip_layer_from_palette(pal_keys, mode="bargello_wave")
    assert filled == 6 * 4
    assert len(window._document.layers[0].cells) == 24  # type: ignore[attr-defined]
    window.undo()
    assert len(window._document.layers[0].cells) == 0  # type: ignore[attr-defined]
    window.redo()
    assert len(window._document.layers[0].cells) == 24  # type: ignore[attr-defined]

    # Scrappy randomize works directly on StripGrid
    rand_count = window.scrappy_randomize_active_layer(fabrics=stored_fabs, seed=7)
    assert rand_count == 24

    # PNG and SVG exports render cleanly
    png_path = tmp_path / "strip_quilt.png"
    svg_path = tmp_path / "strip_quilt.svg"
    export_quilt_png(window._document, png_path, dpi=20)
    export_quilt_svg(window._document, svg_path)
    assert png_path.exists() and png_path.stat().st_size > 200
    svg_text = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_text and "<polygon" in svg_text
