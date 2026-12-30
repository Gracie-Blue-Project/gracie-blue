from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import build_quilting_paths
from gracie_blue.models import GridLayer, QuiltingOverlaySpec
from gracie_blue.operations import (
    build_wof_cutting_diagram,
    estimate_yardage,
    resolve_patch_fabric,
    swap_fabric_in_document,
)
from gracie_blue.storage import (
    LibraryRepository,
    export_pattern_summary_pdf,
    load_project,
    save_project,
)
from gracie_blue.ui import (
    AlternatingLayoutDialog,
    ColorwaysDialog,
    MainWindow,
    QuiltingOverlayDialog,
    YardageDialog,
)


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


def test_saved_colorways_ab_toggle_preserves_geometry_and_roundtrips(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    assert window.palette.select_block_by_name("Half-Square Triangle")
    assert window.palette.select_fabric_by_name("Kona Indigo")
    assert window.fill_empty_cells_on_active_layer() == 16

    grid = window.document.layers[0]
    assert isinstance(grid, GridLayer)
    indigo_key = resolve_patch_fabric(window.document, grid, "0,0", 0)
    assert indigo_key is not None
    assert window.document.fabrics[indigo_key].name == "Kona Indigo"

    # Save Colorway A
    cw_a = window.save_current_colorway("Indigo Classic")
    assert cw_a.id == window.document.active_colorway_id

    # Swap Indigo -> Ochre globally and save Colorway B
    ochre_fab = next(f for f in window.palette.all_fabrics() if f.name == "Kona Ochre")
    ochre_key = window.document.ensure_library_fabric(ochre_fab)
    res = swap_fabric_in_document(window.document, indigo_key, ochre_key)
    assert res.changed_count > 0
    cw_b = window.save_current_colorway("Autumn Ochre")
    assert len(window.document.colorways) == 2

    # Mutate layout geometry (rotate cell 0,0 by 90°) AFTER saving colorways
    grid.cells["0,0"].rotation_deg = 90

    # A/B toggle back to Indigo Classic -> fabric reverts to Indigo while rotation stays 90°!
    toggled = window.toggle_next_colorway()
    assert toggled is not None and toggled.id == cw_a.id
    assert resolve_patch_fabric(window.document, grid, "0,0", 0) == indigo_key
    assert grid.cells["0,0"].rotation_deg == 90

    # Toggle again -> back to Autumn Ochre
    toggled2 = window.toggle_next_colorway()
    assert toggled2 is not None and toggled2.id == cw_b.id
    assert resolve_patch_fabric(window.document, grid, "0,0", 0) == ochre_key

    # Save & reload .gracie -> colorways and active_colorway_id persist losslessly
    out_file = tmp_path / "colorway_test.gracie"
    save_project(window.document, out_file)
    reloaded = load_project(out_file)
    assert len(reloaded.colorways) == 2
    assert reloaded.active_colorway_id == cw_b.id
    assert [c.name for c in reloaded.colorways] == ["Indigo Classic", "Autumn Ochre"]

    # Verify ColorwaysDialog save/toggle/delete
    dlg = ColorwaysDialog(window.document, parent=window)
    assert dlg.list_widget.count() == 2
    dlg.name_edit.setText("Third Look")
    new_id = dlg.save_new_colorway()
    assert new_id is not None and len(window.document.colorways) == 3
    dlg.delete_selected()
    assert len(window.document.colorways) == 2
    dlg.close()


def test_alternating_checkerboard_layout_and_dialog(window: MainWindow) -> None:
    blocks = window._library_repo.list_blocks()
    star = next(b for b in blocks if b.name == "Sawtooth Star")
    nine = next(b for b in blocks if b.name == "Nine-Patch")

    placed = window.apply_alternating_layout(
        star,
        nine,
        rot_a=0,
        rot_b=90,
        only_empty=False,
    )
    assert placed == 16
    grid = window.document.layers[0]
    assert isinstance(grid, GridLayer)
    for r in range(4):
        for c in range(4):
            cell = grid.cells[f"{c},{r}"]
            blk = window.document.blocks[cell.block_key]
            if (c + r) % 2 == 0:
                assert blk.name == "Sawtooth Star"
                assert cell.rotation_deg == 0
            else:
                assert blk.name == "Nine-Patch"
                assert cell.rotation_deg == 90

    # Verify AlternatingLayoutDialog builds clean config
    dlg = AlternatingLayoutDialog(blocks, default_block_a_name="Sawtooth Star", parent=window)
    cfg = dlg.build_config()
    assert cfg["block_a"] is not None
    assert cfg["block_b"] is not None
    dlg.close()


def test_wof_cutting_diagrams_and_pattern_summary_pdf(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    assert window.palette.select_block_by_name("Nine-Patch")
    assert window.fill_empty_cells_on_active_layer() == 16
    window.add_border_layer(name="Outer Border")

    report = estimate_yardage(window.document)
    assert len(report.entries) >= 2

    for entry in report.entries:
        diag = build_wof_cutting_diagram(entry)
        assert len(diag.strips) >= 1
        assert diag.total_linear_in > 0.0
        for strip in diag.strips:
            for piece in strip.pieces:
                assert piece.x_in + piece.width_in <= diag.usable_wof_in + 1e-3

    # YardageDialog WOF Cutting Diagrams & Rotary Sub-Cuts tabs render cleanly
    yd = YardageDialog(window.document, parent=window, library_repo=window._library_repo)
    assert yd.tabs.count() == 3
    assert yd.diagram_fabric_combo.count() == len(report.entries)
    assert yd.strip_list_widget.count() >= 1
    yd.close()

    # Export multi-page Pattern Summary & Cutting Guide PDF
    pdf_path = tmp_path / "pattern_summary.pdf"
    pages = export_pattern_summary_pdf(window.document, pdf_path)
    assert pages >= 2
    assert pdf_path.is_file()
    raw = pdf_path.read_bytes()
    assert raw.startswith(b"%PDF")
    assert len(raw) > 2000


@pytest.mark.parametrize("pattern", ["matchstick", "crosshatch", "echo", "stipple"])
def test_quilting_overlay_patterns_canvas_rendering_and_json_roundtrip(
    window: MainWindow,
    tmp_path: Path,
    pattern: str,
) -> None:
    spec = QuiltingOverlaySpec(
        enabled=True,
        pattern=pattern,  # type: ignore[arg-type]
        spacing_in=3.0,
        thread_color_hex="#FDE68A",
        opacity=0.75,
        angle_deg=45.0,
    )
    paths = build_quilting_paths(48.0, 48.0, spec)
    assert len(paths) >= 4
    for poly in paths:
        assert len(poly) >= 2
        for x, y in poly:
            assert -1e-6 <= x <= 48.0 + 1e-6
            assert -1e-6 <= y <= 48.0 + 1e-6

    window.set_quilting_overlay(spec)
    # Thread path + subtle stitch dimple shadow path (show_stitch_shadow=True by default)
    assert len(window.canvas.quilting_overlay_items()) == 2

    # Roundtrip in .gracie file
    out_file = tmp_path / f"quilt_{pattern}.gracie"
    save_project(window.document, out_file)
    reloaded = load_project(out_file)
    assert reloaded.quilting_overlay.enabled is True
    assert reloaded.quilting_overlay.pattern == pattern
    assert reloaded.quilting_overlay.spacing_in == pytest.approx(3.0)
    assert reloaded.quilting_overlay.thread_color_hex == "#FDE68A"

    # QuiltingOverlayDialog disables overlay live
    dlg = QuiltingOverlayDialog(window.document.quilting_overlay, parent=window)
    dlg.overlay_changed.connect(
        lambda sp: window.set_quilting_overlay(sp, record_history=False)
    )
    dlg.enabled_check.setChecked(False)
    assert window.document.quilting_overlay.enabled is False
    assert window.canvas.quilting_overlay_items() == []
    dlg.close()
