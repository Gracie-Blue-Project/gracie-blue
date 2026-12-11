from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.models import FPPLayer
from gracie_blue.operations import RecolorScope
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.dialogs import ExportPdfDialog, YardageDialog
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.properties_panel import PAGE_FPP


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


@pytest.fixture
def main_window(qapp: QApplication) -> MainWindow:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def test_fpp_layer_creation_properties_reordering_and_recolor(main_window: MainWindow) -> None:
    blocks = {b.name: b for b in main_window._library_repo.list_blocks()}
    star = blocks["Nine-Patch"]

    fpp_layer = main_window.add_fpp_layer_from_block(
        star,
        name="Center Star FPP",
        label="A",
        width_in=12.0,
        height_in=12.0,
        x_in=18.0,
        y_in=18.0,
    )
    assert isinstance(fpp_layer, FPPLayer)
    assert main_window.properties_panel.type_stack.currentIndex() == PAGE_FPP
    assert len(main_window.canvas.fpp_items()) == len(star.patches)

    # Toggle show_numbers in properties
    main_window.properties_panel.fpp_show_numbers_check.setChecked(False)
    assert fpp_layer.show_numbers is False
    main_window.properties_panel.fpp_show_numbers_check.setChecked(True)
    assert fpp_layer.show_numbers is True

    # Edit section label & size in properties
    main_window.properties_panel.fpp_label_edit.setText("STAR")
    main_window.properties_panel._on_fpp_section_edited()
    assert fpp_layer.sections[0].label == "STAR"

    # Reorder sewing sequence via Properties buttons (#1 <-> #2)
    sec = fpp_layer.sections[0]
    orig_first_pts = list(sec.get_piece(1).points)
    orig_second_pts = list(sec.get_piece(2).points)
    main_window.properties_panel.fpp_piece_list.setCurrentRow(0)
    main_window.properties_panel.fpp_move_down_btn.click()
    assert sec.get_piece(1).points == orig_second_pts
    assert sec.get_piece(2).points == orig_first_pts

    # Recolor an FPP piece by clicking it with the Recolor tool
    main_window.set_tool(CanvasTool.RECOLOR)
    main_window.set_recolor_scope(RecolorScope.PATCH)
    main_window.palette.select_fabric_by_name("Kona Terracotta")
    first_item = main_window.canvas.fpp_items()[0]
    center_scene = first_item.boundingRect().center()
    cx_in, cy_in = main_window.canvas.scene_to_inches(center_scene)
    main_window.canvas.click_inch_point(cx_in, cy_in)

    coral_keys = [
        k for k, f in main_window.document.fabrics.items() if f.name == "Kona Terracotta"
    ]
    assert len(coral_keys) == 1
    assert any(p.fabric_id == coral_keys[0] for p in sec.pieces)


def test_yardage_dialog_and_export_dialogs_from_main_window(
    main_window: MainWindow,
    tmp_path: Path,
) -> None:
    # Populate a few grid cells + an FPP layer
    main_window.set_tool(CanvasTool.PLACE_BLOCK)
    main_window.canvas.click_inch_point(6.0, 6.0)
    main_window.canvas.click_inch_point(18.0, 6.0)

    blocks = {b.name: b for b in main_window._library_repo.list_blocks()}
    main_window.add_fpp_layer_from_block(
        blocks["Quarter-Square Triangle"],
        name="QST FPP",
        label="G",
        width_in=6.0,
        height_in=6.0,
    )

    # Open YardageDialog and verify live recalculation on waste buffer change
    ydlg = YardageDialog(main_window.document, parent=main_window)
    assert ydlg.table.rowCount() >= 2
    base_yards = ydlg.report.entries[0].linear_inches
    ydlg.waste_spin.setValue(35)
    assert ydlg.report.entries[0].linear_inches > base_yards
    ydlg.close()

    # Open ExportPdfDialog and verify mode switching + tile estimate preview
    pdlg = ExportPdfDialog(main_window.document, default_fpp_mode=True, parent=main_window)
    cfg_fpp = pdlg.build_config()
    assert cfg_fpp["fpp_mode"] is True
    assert cfg_fpp["mirror_fpp"] is True
    assert "FPP template page" in pdlg.preview_label.text()

    pdlg.mode_combo.setCurrentIndex(0)
    cfg_full = pdlg.build_config()
    assert cfg_full["fpp_mode"] is False
    assert "tiled page" in pdlg.preview_label.text()
    pdlg.close()

    # Run MainWindow export helpers end-to-end
    png_out = tmp_path / "ui_quilt.png"
    svg_out = tmp_path / "ui_quilt.svg"
    pdf_out = tmp_path / "ui_fpp.pdf"

    dims = main_window.export_png(png_out, dpi=20)
    assert dims == (960, 960)
    assert png_out.is_file()

    svg_text = main_window.export_svg(svg_out)
    assert "<svg" in svg_text
    assert svg_out.is_file()

    pages = main_window.export_pdf(pdf_out, fpp_mode=True, mirror_fpp=True)
    assert pages == 1  # 6.5" x 6.5" FPP template fits on 1 US Letter sheet
    assert pdf_out.read_bytes().startswith(b"%PDF-")
