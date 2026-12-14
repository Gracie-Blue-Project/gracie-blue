from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    BackgroundLayer,
    Fabric,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations import (
    BackgroundTarget,
    RecolorScope,
    apply_colorway,
    capture_colorway,
    compute_quilt_value_distribution,
    estimate_yardage,
    recolor,
    swap_fabric_in_document,
)
from gracie_blue.storage import LibraryRepository, load_project, save_project
from gracie_blue.storage.export import _collect_render_groups, export_quilt_png, export_quilt_svg
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.properties_panel.widgets import PAGE_BACKGROUND


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_background_layer_model_validation_and_persistence(tmp_path: Path) -> None:
    bg_fit = BackgroundLayer(
        id="bg_1",
        name="Full Canvas",
        fabric_id="fab_1",
        fit_to_canvas=True,
        yardage_mode="whole_piece",
    )
    assert bg_fit.effective_bounds_in(60.0, 72.0) == RectBounds(0.0, 0.0, 60.0, 72.0)
    assert bg_fit.polygon_points(60.0, 72.0) == [
        (0.0, 0.0),
        (60.0, 0.0),
        (60.0, 72.0),
        (0.0, 72.0),
    ]

    bg_panel = BackgroundLayer(
        id="bg_2",
        name="Split Panel",
        fabric_id="fab_2",
        fit_to_canvas=False,
        x_in=10.0,
        y_in=12.0,
        width_in=20.0,
        height_in=30.0,
        yardage_mode="visual_only",
    )
    assert bg_panel.effective_bounds_in(60.0, 72.0) == RectBounds(10.0, 12.0, 20.0, 30.0)

    with pytest.raises(ValueError, match="type='background'"):
        BackgroundLayer(id="bad1", name="Bad", type="grid")
    with pytest.raises(ValueError, match="positive"):
        BackgroundLayer(id="bad2", name="Bad", width_in=0.0)
    with pytest.raises(ValueError, match="yardage_mode"):
        BackgroundLayer(id="bad3", name="Bad", yardage_mode="invalid")  # type: ignore[arg-type]

    doc = QuiltDocument(name="BG Roundtrip", width_in=60.0, height_in=72.0)
    doc.add_fabric(Fabric(name="Linen", color_hex="#F4EFE6"), key="fab_1")
    doc.add_fabric(Fabric(name="Navy", color_hex="#1E3A5F"), key="fab_2")
    doc.add_layer(bg_fit)
    doc.add_layer(bg_panel)

    out_path = tmp_path / "bg_test.gracie"
    save_project(doc, out_path)
    loaded = load_project(out_path)

    assert len(loaded.layers) == 2
    l0, l1 = loaded.layers[0], loaded.layers[1]
    assert isinstance(l0, BackgroundLayer)
    assert l0.fit_to_canvas is True
    assert l0.fabric_id == "fab_1"
    assert l0.yardage_mode == "whole_piece"

    assert isinstance(l1, BackgroundLayer)
    assert l1.fit_to_canvas is False
    assert (l1.x_in, l1.y_in, l1.width_in, l1.height_in) == (10.0, 12.0, 20.0, 30.0)
    assert l1.fabric_id == "fab_2"
    assert l1.yardage_mode == "visual_only"


def test_background_yardage_value_colorways_recolor_and_exports(tmp_path: Path) -> None:
    doc = QuiltDocument(name="Modern BG", width_in=40.0, height_in=50.0)
    doc.add_fabric(Fabric(name="Cream", color_hex="#F8F5EE"), key="fab_cream")
    doc.add_fabric(Fabric(name="Charcoal", color_hex="#262A30"), key="fab_dark")
    doc.add_fabric(Fabric(name="Coral", color_hex="#E06D53"), key="fab_coral")

    bg = BackgroundLayer(
        id="bg_1",
        name="Background",
        fabric_id="fab_cream",
        fit_to_canvas=True,
        yardage_mode="whole_piece",
    )
    doc.add_layer(bg)
    doc.add_layer(
        GridLayer(
            id="grid_1",
            name="Top Grid",
            grid_spec=GridSpec(cols=4, rows=5, cell_width_in=10.0, cell_height_in=10.0),
        )
    )

    # 1. Yardage & Value Distribution: whole_piece counts full 40x50 = 2000 sq in
    rep_whole = estimate_yardage(doc, waste_factor=1.0)
    assert len(rep_whole.entries) == 1
    assert rep_whole.entries[0].fabric_id == "fab_cream"
    assert rep_whole.entries[0].finished_area_sq_in == pytest.approx(2000.0)
    assert "Background" in rep_whole.entries[0].cutting_groups[0].sources

    val_whole = compute_quilt_value_distribution(doc, report=rep_whole)
    assert val_whole.light_pct > 90.0

    # Switching to visual_only excludes it from yardage
    bg.yardage_mode = "visual_only"
    rep_vis = estimate_yardage(doc, waste_factor=1.0)
    assert rep_vis.entries == []

    # 2. Colorways capture & apply
    cw_light = capture_colorway(doc, "Light BG")
    doc.colorways.append(cw_light)

    # 3. Recolor across scopes & lock respect
    res_patch = recolor(doc, BackgroundTarget("bg_1"), "fab_dark", RecolorScope.PATCH)
    assert res_patch.changed_count == 1
    assert bg.fabric_id == "fab_dark"

    cw_dark = capture_colorway(doc, "Dark BG")
    doc.colorways.append(cw_dark)

    apply_colorway(doc, cw_light.id)
    assert bg.fabric_id == "fab_cream"
    apply_colorway(doc, cw_dark.id)
    assert bg.fabric_id == "fab_dark"

    bg.locked = True
    locked_res = recolor(doc, BackgroundTarget("bg_1"), "fab_coral", RecolorScope.LAYER)
    assert locked_res.changed_count == 0
    assert locked_res.skipped_locked_layer_ids == ["bg_1"]
    assert bg.fabric_id == "fab_dark"

    bg.locked = False
    swap_res = swap_fabric_in_document(doc, "fab_dark", "fab_coral")
    assert swap_res.changed_count == 1
    assert bg.fabric_id == "fab_coral"

    # 4. Export render collection, PNG, and SVG
    groups = _collect_render_groups(doc)
    assert groups[0].layer_type == "background"
    assert len(groups[0].polygons) == 1
    assert groups[0].polygons[0].fabric is not None
    assert groups[0].polygons[0].fabric.name == "Coral"

    png_path = tmp_path / "bg_export.png"
    svg_path = tmp_path / "bg_export.svg"
    export_quilt_png(doc, png_path, dpi=24)
    export_quilt_svg(doc, svg_path)
    assert png_path.is_file() and png_path.stat().st_size > 0
    svg_text = svg_path.read_text(encoding="utf-8")
    assert "#E06D53" in svg_text.upper()


def test_background_layer_main_window_workflow(tmp_path: Path, qt_app: QApplication) -> None:
    repo = LibraryRepository(db_path=tmp_path / "bg_ui.db")
    win = MainWindow(library_repo=repo)
    try:
        # Adding background layer inserts at bottom beneath Main Grid and opens Background props
        bg = win.add_background_layer("Quilt Ground")
        qt_app.processEvents()

        assert isinstance(win._document.layers[0], BackgroundLayer)
        assert win._document.layers[0].id == bg.id
        assert win.canvas.active_layer_id == bg.id
        assert win.properties_panel.type_stack.currentIndex() == PAGE_BACKGROUND
        assert win.properties_panel.bg_fit_canvas_check.isChecked() is True
        assert win.properties_panel.bg_w_spin.isEnabled() is False

        # Layers panel displays "Background" type label
        bg_row = next(
            win.layers_panel.tree.topLevelItem(i)
            for i in range(win.layers_panel.tree.topLevelItemCount())
            if win.layers_panel.tree.topLevelItem(i).data(2, Qt.ItemDataRole.UserRole) == bg.id
        )
        assert bg_row.text(3) == "Background"

        # Toggle Fit to Quilt Canvas off & adjust custom bounds + visual_only yardage
        win.properties_panel.bg_fit_canvas_check.setChecked(False)
        win.properties_panel.bg_x_spin.set_inches(4.0)
        win.properties_panel.bg_w_spin.set_inches(28.0)
        vis_idx = win.properties_panel.bg_yardage_mode_combo.findData("visual_only")
        win.properties_panel.bg_yardage_mode_combo.setCurrentIndex(vis_idx)
        qt_app.processEvents()

        assert bg.fit_to_canvas is False
        assert bg.x_in == pytest.approx(4.0)
        assert bg.width_in == pytest.approx(28.0)
        assert bg.yardage_mode == "visual_only"

        # Recolor via canvas click on BackgroundGraphicsItem
        fab = repo.list_fabrics()[1]
        win.palette.select_fabric_by_name(fab.name)
        win.set_tool(CanvasTool.RECOLOR)
        win._on_background_clicked(bg.id, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        assert bg.fabric_id is not None
        assert win._document.fabrics[bg.fabric_id].name == fab.name

        # Context menu on exposed background offers Select & Change Background Fabric
        bg_menu = win.build_canvas_context_menu(
            {"kind": "background", "layer_id": bg.id, "x_in": 10.0, "y_in": 10.0}
        )
        actions = [a.text() for a in bg_menu.actions() if not a.isSeparator()]
        assert f"Select Background Layer ({bg.name})" in actions
        assert "Change Background Fabric / Color…" in actions

        # Duplicate layer creates a second BackgroundLayer
        dup = win.duplicate_layer(bg.id)
        assert isinstance(dup, BackgroundLayer)
        assert sum(1 for lyr in win._document.layers if isinstance(lyr, BackgroundLayer)) == 2
    finally:
        win._is_modified = False
        win.close()
        repo.close()
