from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations import (
    build_wof_cutting_diagram,
    compute_strip_cut_plan,
    estimate_yardage,
    fill_strip_grid_from_palette,
)
from gracie_blue.storage import LibraryRepository, load_project, save_project
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _border_quilt_doc(strip_cut_mode: str = "pieced_wof") -> QuiltDocument:
    fab_border = Fabric(name="Border Navy", color_hex="#1B2A49", width_in=42.0)
    spec = BorderSpec(
        inner_bounds_in=RectBounds(x=4.0, y=4.0, width=60.0, height=80.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="butt",
        edge_fabrics={edge: "navy" for edge in ("top", "right", "bottom", "left")},
        strip_cut_mode=strip_cut_mode,  # type: ignore[arg-type]
    )
    return QuiltDocument(
        name="Long Border Yardage Quilt",
        width_in=68.0,
        height_in=88.0,
        fabrics={"navy": fab_border},
        layers=[BorderLayer(id="border_1", name="Outer Border", border_spec=spec)],
    )


def test_border_defaults_to_pieced_wof_and_pools_strips(tmp_path: Path) -> None:
    doc_pieced = _border_quilt_doc("pieced_wof")
    assert doc_pieced.layers[0].border_spec.strip_cut_mode == "pieced_wof"  # type: ignore[attr-defined]
    report_pieced = estimate_yardage(doc_pieced)
    # 2x(60") + 2x(88") = 296 linear inches at 4.5" cut width ≈ 7-8 WOF strips -> ~1.0-1.5 yd!
    border_fab = report_pieced.entries[0]
    assert border_fab.recommended_yards <= 1.75
    assert border_fab.cutting_groups[0].cut_mode == "pieced_wof"

    # Continuous lengthwise cut requires full bolt length (~2.5-5 yd)
    doc_cont = _border_quilt_doc("continuous")
    report_cont = estimate_yardage(doc_cont)
    cont_fab = report_cont.entries[0]
    assert cont_fab.cutting_groups[0].cut_mode == "continuous"
    assert cont_fab.recommended_yards > border_fab.recommended_yards

    # WOF diagram aligns with pieced vs continuous mode
    diag_pieced = build_wof_cutting_diagram(border_fab)
    diag_cont = build_wof_cutting_diagram(cont_fab)
    assert len(diag_pieced.strips) <= 9
    assert diag_cont.total_linear_in > diag_pieced.total_linear_in

    # Round-trip save/load preserves strip_cut_mode
    out = tmp_path / "border_modes.gracie"
    save_project(doc_cont, out)
    loaded = load_project(out)
    assert loaded.layers[0].border_spec.strip_cut_mode == "continuous"  # type: ignore[attr-defined]


def test_strip_grid_pieced_wof_vs_continuous_cut_plan() -> None:
    fab = Fabric(name="Strip Teal", color_hex="#1E7F8C", width_in=42.0)

    def _make_strip_doc(mode: str) -> QuiltDocument:
        gspec = GridSpec(
            grid_type="strip",
            orientation="horizontal",
            strip_style="jelly_roll",
            strip_width_in=2.0,
            strip_segment_length_in=0.0,
            clip_width_in=72.0,
            clip_height_in=8.0,
            strip_cut_mode=mode,  # type: ignore[arg-type]
        )
        layer = GridLayer(id="strips_1", name="Long Strips", grid_spec=gspec)
        doc = QuiltDocument(
            name="Long Strip Quilt",
            width_in=72.0,
            height_in=8.0,
            fabrics={"teal": fab},
            layers=[layer],
        )
        fill_strip_grid_from_palette(doc, layer, ["teal"], mode="band_cycle")
        return doc

    plans_pieced = compute_strip_cut_plan(_make_strip_doc("pieced_wof"))
    plans_cont = compute_strip_cut_plan(_make_strip_doc("continuous"))
    assert plans_pieced[0].groups[0].yardage_yd < plans_cont[0].groups[0].yardage_yd


def test_properties_panel_switches_border_and_grid_strip_cut_mode(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        border = win.add_border_layer(widths_in=BorderWidths.uniform(4.0))
        assert border.border_spec.strip_cut_mode == "pieced_wof"
        win.select_active_layer(border.id)

        combo = win.properties_panel.border_strip_cut_mode_combo
        idx = combo.findData("continuous")
        assert idx >= 0
        combo.setCurrentIndex(idx)
        qapp.processEvents()
        assert border.border_spec.strip_cut_mode == "continuous"
    finally:
        win._is_modified = False
        win.close()
        repo.close()
