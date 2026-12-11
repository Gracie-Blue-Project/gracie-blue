from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    add_stacked_border_layer,
    analyze_shaped_border,
    build_shaped_outer_silhouette,
    document_outer_silhouette_in,
    outer_silhouette_perimeter_in,
    polygon_signed_area,
)
from gracie_blue.models import BorderLayer, BorderSpec, BorderWidths, RectBounds
from gracie_blue.operations import estimate_yardage
from gracie_blue.storage import (
    LibraryRepository,
    build_quilt_svg,
    export_quilt_png,
    export_shaped_border_templates_pdf,
    load_project,
    save_project,
)
from gracie_blue.ui.dialogs import AddBorderDialog, create_new_quilt_document
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.mark.parametrize("shape", ["scalloped", "rounded", "wavy", "sawtooth"])
def test_shaped_outer_silhouette_bounds_symmetry_and_perimeter(shape: str) -> None:
    spec = BorderSpec(
        inner_bounds_in=RectBounds(x=4.0, y=4.0, width=40.0, height=52.0),
        widths_in=BorderWidths.uniform(4.0),
        edge_shape=shape,  # type: ignore[arg-type]
        edge_repeat_in=6.0,
        edge_depth_in=2.0,
    )
    outer = spec.outer_bounds_in()
    sil = build_shaped_outer_silhouette(spec)
    assert len(sil) >= 16

    # All points stay strictly inside [outer.x..outer.x+W] x [outer.y..outer.y+H]
    for x, y in sil:
        assert outer.x - 1e-5 <= x <= outer.x + outer.width + 1e-5
        assert outer.y - 1e-5 <= y <= outer.y + outer.height + 1e-5

    # Silhouette encloses inner quilt body and has positive area < full rectangle
    area = abs(polygon_signed_area(sil))
    assert 40.0 * 52.0 < area < outer.width * outer.height

    # Analyze info matches perimeter and bias-binding flags
    info = analyze_shaped_border(spec)
    assert info.perimeter_in == pytest.approx(outer_silhouette_perimeter_in(sil), abs=0.05)
    assert info.needs_bias_binding is (shape != "sawtooth")
    if shape in ("scalloped", "wavy", "sawtooth"):
        # Shaped undulating/zig-zag perimeter is strictly longer than straight rectangle perimeter
        assert info.perimeter_in > 2.0 * (outer.width + outer.height)


def test_shaped_border_persistence_bias_binding_svg_png_and_1to1_templates(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    repo = LibraryRepository(":memory:")
    try:
        doc = create_new_quilt_document(
            name="Scalloped Heirloom",
            cols=4,
            rows=4,
            cell_width_in=10.0,
            cell_height_in=10.0,
        )
        indigo = next(f for f in repo.list_fabrics() if f.name == "Kona Indigo")
        snow = next(f for f in repo.list_fabrics() if f.name == "Kona Snow")
        f1 = doc.ensure_library_fabric(indigo)
        f2 = doc.ensure_library_fabric(snow)

        add_stacked_border_layer(
            doc,
            layer_id="border_outer",
            name="Scalloped Outer",
            widths_in=BorderWidths.uniform(4.0),
            corner_style="mitered",
            edge_fabrics={"top": f1, "right": f1, "bottom": f1, "left": f1},
            cornerstone_fabrics={"top_left": f2},
            auto_expand_canvas=True,
            edge_shape="scalloped",
            edge_repeat_in=6.0,
            edge_depth_in=1.75,
        )
        assert document_outer_silhouette_in(doc) is not None

        # 1. .gracie save/load round-trip preserves edge_shape, repeat, depth
        gracie_file = tmp_path / "scalloped.gracie"
        save_project(doc, gracie_file)
        loaded = load_project(gracie_file)
        assert loaded.layers == doc.layers
        b_layer = next(lyr for lyr in loaded.layers if isinstance(lyr, BorderLayer))
        assert b_layer.border_spec.edge_shape == "scalloped"
        assert b_layer.border_spec.edge_depth_in == pytest.approx(1.75)

        # 2. Yardage flags Bias Binding Required with true curved perimeter
        report = estimate_yardage(loaded)
        assert report.binding_is_bias is True
        assert report.binding_edge_shape == "scalloped"
        assert report.binding_perimeter_in > 2.0 * (loaded.width_in + loaded.height_in)
        assert "Bias Binding Required" in report.format_text_report()

        # 3. SVG export includes outer silhouette clipPath
        svg = build_quilt_svg(loaded)
        assert 'clipPath id="quilt-outer-silhouette"' in svg
        assert 'clip-path="url(#quilt-outer-silhouette)"' in svg

        # 4. PNG export has transparent corner cutouts outside the scalloped silhouette
        png_path = tmp_path / "scalloped.png"
        pw, ph = export_quilt_png(loaded, png_path, dpi=20)
        assert png_path.exists()
        img = QImage(str(png_path))
        assert img.width() == pw and img.height() == ph
        # Pixel at extreme outer corner (0, 0) is cut away -> transparent!
        assert img.pixelColor(0, 0).alpha() == 0

        # 5. 1:1 Shaped Border Marking Templates PDF exports 2 sheets (Corner + Edge Repeat)
        pdf_path = tmp_path / "scalloped_templates.pdf"
        pages = export_shaped_border_templates_pdf(loaded, pdf_path)
        assert pages == 2
        assert pdf_path.exists()
        assert pdf_path.stat().st_size > 1000
    finally:
        repo.close()


def test_ui_add_border_dialog_and_properties_shaped_border_controls(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        # 1. AddBorderDialog builds scalloped config cleanly
        dlg = AddBorderDialog(
            fabrics=repo.list_fabrics(),
            blocks=repo.list_blocks(),
            parent=win,
        )
        try:
            assert dlg.edge_repeat_spin.isEnabled() is False
            assert dlg.edge_depth_spin.isEnabled() is False
            sc_idx = dlg.edge_shape_combo.findData("scalloped")
            assert sc_idx >= 0
            dlg.edge_shape_combo.setCurrentIndex(sc_idx)
            assert dlg.edge_repeat_spin.isEnabled() is True
            assert dlg.edge_depth_spin.isEnabled() is True
            dlg.edge_repeat_spin.setValue(5.5)
            dlg.edge_depth_spin.setValue(1.5)
            cfg = dlg.build_config()
            assert cfg["edge_shape"] == "scalloped"
            assert cfg["edge_repeat_in"] == pytest.approx(5.5)
            assert cfg["edge_depth_in"] == pytest.approx(1.5)
        finally:
            dlg.close()

        # 2. Add a border on MainWindow and toggle shapes live in Border Properties
        border = win.add_border_layer(
            name="Outer Border",
            widths_in=BorderWidths.uniform(4.0),
            edge_shape="scalloped",
            edge_repeat_in=6.0,
            edge_depth_in=1.5,
        )
        assert border.border_spec.edge_shape == "scalloped"
        win.select_active_layer(border.id)
        assert win.properties_panel.border_edge_shape_combo.currentData() == "scalloped"

        # Switch to Rounded Corners -> repeat disables, depth stays enabled
        rnd_idx = win.properties_panel.border_edge_shape_combo.findData("rounded")
        win.properties_panel.border_edge_shape_combo.setCurrentIndex(rnd_idx)
        assert border.border_spec.edge_shape == "rounded"
        assert win.properties_panel.border_edge_repeat_spin.isEnabled() is False
        assert win.properties_panel.border_edge_depth_spin.isEnabled() is True

        # Switch to Sawtooth / Prairie-Point
        saw_idx = win.properties_panel.border_edge_shape_combo.findData("sawtooth")
        win.properties_panel.border_edge_shape_combo.setCurrentIndex(saw_idx)
        assert border.border_spec.edge_shape == "sawtooth"
        assert document_outer_silhouette_in(win.document) is not None
    finally:
        win._is_modified = False
        win.close()
        repo.close()
