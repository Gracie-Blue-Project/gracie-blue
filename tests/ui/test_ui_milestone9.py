from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from gracie_blue.models import Fabric, GridLayer
from gracie_blue.storage import (
    AutosaveManager,
    LibraryRepository,
    RecentFilesStore,
    SwatchStore,
    is_portable_project,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.swatch_importer import BatchImportFabricsDialog, SwatchImportDialog


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


@pytest.fixture
def main_window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    repo = LibraryRepository(":memory:")
    win = MainWindow(
        library_repo=repo,
        recent_files_store=RecentFilesStore(tmp_path / "recent.json"),
        autosave_manager=AutosaveManager(tmp_path / "autosave"),
        swatch_store=SwatchStore(tmp_path / "swatches"),
    )
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def test_virtualized_palette_handles_5000_fabrics_search_sort_and_favorites(
    main_window: MainWindow,
) -> None:
    bulk = [
        Fabric(
            name=f"Color {i:04d}" + (" Starlight Indigo" if i == 2500 else ""),
            color_hex="#204080" if i % 2 == 0 else "#EFEFEF",
            manufacturer="Moda" if i % 5 == 0 else "Robert Kaufman",
            fabric_type="print" if i % 4 == 0 else "solid",
            tags=["celestial"] if i == 2500 else [],
        )
        for i in range(5000)
    ]
    added = main_window.batch_add_fabrics_to_library(bulk)
    assert added == 5000
    assert main_window.palette.fabric_list.count() >= 5000
    assert main_window.palette.fabric_model.cache_size() <= 512

    # Instant FTS5 search
    main_window.palette.fabric_search_edit.setText("starlight")
    assert main_window.palette.fabric_list.count() == 1
    assert main_window.palette.selected_fabric() is not None
    assert "Starlight Indigo" in main_window.palette.selected_fabric().name

    # Toggle favorite on selected fabric and filter to Favorites
    main_window.palette.favorite_button.click()
    main_window.palette.fabric_search_edit.clear()
    fav_idx = main_window.palette.fabric_filter_combo.findData("favorites")
    main_window.palette.fabric_filter_combo.setCurrentIndex(fav_idx)
    assert main_window.palette.fabric_list.count() == 1

    # Switch to grid view mode and sort by Value
    main_window.palette.clear_fabric_filters()
    main_window.palette.grid_mode_button.setChecked(True)
    val_idx = main_window.palette.fabric_sort_combo.findData("value_desc")
    main_window.palette.fabric_sort_combo.setCurrentIndex(val_idx)
    first_fab = main_window.palette.fabric_model.fabric_at(0)
    assert first_fab is not None
    assert first_fab.color_value > 80.0


def test_swatch_import_dialog_ruler_calibration_and_batch_dialog(
    main_window: MainWindow,
    tmp_path: Path,
) -> None:
    swatch_img = tmp_path / "gingham.png"
    Image.new("RGB", (400, 400), (60, 120, 180)).save(swatch_img)

    dlg = SwatchImportDialog(parent=main_window)
    dlg.image_path_edit.setText(str(swatch_img))
    dlg.name_edit.setText("Blue Gingham")
    dlg.manufacturer_edit.setText("Moda")
    dlg.tags_edit.setText("gingham, blue")
    dlg.ruler_known_in_spin.setValue(2.0)
    # 200px = 2.0" on a 400px crop -> 4.0" swatch repeat!
    dlg.calibrator.set_ruler_segment_px((50.0, 100.0), (250.0, 100.0))
    assert dlg.scale_spin.value() == pytest.approx(4.0)

    fab = dlg.build_fabric(main_window._swatch_store)
    dlg.close()

    assert fab.name == "Blue Gingham"
    assert fab.swatch_hash is not None
    assert fab.image_path and Path(fab.image_path).is_file()
    assert fab.thumb_path and Path(fab.thumb_path).is_file()
    assert fab.tags == ["gingham", "blue"]

    # Test BatchImportFabricsDialog with solids CSV
    csv_file = tmp_path / "card.csv"
    csv_file.write_text("name,hex\nTest Mint,#98D8C8\nTest Plum,#6B3E6B\n", encoding="utf-8")
    bdlg = BatchImportFabricsDialog(parent=main_window)
    bdlg.tabs.setCurrentIndex(1)
    bdlg.solids_file_edit.setText(str(csv_file))
    bdlg.solids_mfr_edit.setText("Kona")
    imported = bdlg.run_import(main_window._swatch_store)
    bdlg.close()
    assert len(imported) == 2
    assert {f.name for f in imported} == {"Test Mint", "Test Plum"}


def test_history_palette_dock_click_to_jump_and_portable_export(
    main_window: MainWindow,
    tmp_path: Path,
) -> None:
    # Make 3 distinct edits on the canvas
    main_window.set_tool(CanvasTool.PLACE_BLOCK)
    main_window.canvas.click_inch_point(6.0, 6.0)
    main_window.canvas.click_inch_point(18.0, 6.0)
    main_window.canvas.click_inch_point(30.0, 6.0)

    assert main_window.history_panel.list_widget.count() == 4  # Initial + 3 edits
    assert main_window.history.current_index == 3

    # Click step 1 in History Palette to jump directly back to 1 placed block
    main_window.history_panel.list_widget.setCurrentRow(1)
    assert main_window.history.current_index == 1
    grid = main_window.document.layers[0]
    assert isinstance(grid, GridLayer)
    assert set(grid.cells.keys()) == {"0,0"}

    # Click step 3 in History Palette to jump directly forward to all 3 blocks
    main_window.history_panel.list_widget.setCurrentRow(3)
    assert main_window.history.current_index == 3
    grid_fwd = main_window.document.layers[0]
    assert isinstance(grid_fwd, GridLayer)
    assert set(grid_fwd.cells.keys()) == {"0,0", "1,0", "2,0"}

    # Export portable .gracie ZIP bundle and re-open it cleanly
    bundle_path = tmp_path / "quilt_bundle.gracie"
    main_window.export_portable_bundle(bundle_path)
    assert is_portable_project(bundle_path)
    assert main_window.open_file(bundle_path) is True
    assert len(main_window.document.layers[0].cells) == 3  # type: ignore[union-attr]
