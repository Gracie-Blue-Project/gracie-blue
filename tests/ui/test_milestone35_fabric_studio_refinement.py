from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QRectF, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSplitter

from gracie_blue.models import Fabric
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import SwatchImportDialog, SwatchLightboxDialog, SwatchTilePreviewWidget
from gracie_blue.ui.fabric_manager import FabricManagerDialog, FabricManagerMode


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_swatch_tile_preview_pan_seams_scale_bar_and_lightbox(qt_app: QApplication) -> None:
    img = Image.new("RGB", (128, 128), (45, 95, 165))
    prev = SwatchTilePreviewWidget()
    prev.resize(340, 220)
    prev.set_tile_image(img, solid_hex="#2D5FA5")
    prev.set_swatch_scale_in(4.0)
    prev.show()
    qt_app.processEvents()

    assert prev.show_seams() is True
    prev.set_show_seams(False)
    assert prev.show_seams() is False
    assert prev.swatch_scale_in() == pytest.approx(4.0)

    # Drag-to-pan updates pan offset and reset_zoom resets both zoom & pan
    QTest.mousePress(prev, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    QTest.mouseMove(prev, pos=QPoint(135, 122))
    QTest.mouseRelease(prev, Qt.MouseButton.LeftButton, pos=QPoint(135, 122))
    dx, dy = prev.pan_offset()
    assert dx == pytest.approx(35.0)
    assert dy == pytest.approx(22.0)

    prev.zoom_in()
    assert prev.zoom_percent() == 125
    prev.reset_zoom()
    assert prev.zoom_percent() == 100
    assert prev.pan_offset() == (0.0, 0.0)

    # Double click emits double_clicked signal
    dbl_hits: list[bool] = []
    prev.double_clicked.connect(lambda: dbl_hits.append(True))
    QTest.mouseDClick(prev, Qt.MouseButton.LeftButton, pos=QPoint(120, 110))
    assert dbl_hits == [True]
    prev.close()

    # SwatchLightboxDialog supports live repeat, seams, grayscale, and scale bar
    lb = SwatchLightboxDialog(
        fabric_name="Indigo Print",
        tile_image=img,
        solid_hex="#2D5FA5",
        swatch_scale_in=4.0,
        grayscale=False,
        repeat_count=3,
        show_seams=True,
    )
    lb.show()
    qt_app.processEvents()
    assert lb.preview_widget.swatch_scale_in() == pytest.approx(4.0)
    lb.seams_btn.click()
    assert lb.preview_widget.show_seams() is False
    lb.repeat_btn.click()
    assert lb.repeat_btn.text() == "1× Single"
    assert not lb.seams_btn.isEnabled()
    lb.gray_btn.click()
    assert lb.gray_btn.isChecked()
    lb.close()


def test_fabric_manager_preview_splitter_persistence_and_swatch_import_seams(
    qt_app: QApplication, tmp_path: Path
) -> None:
    img_path = tmp_path / "print_tile.png"
    Image.new("RGB", (96, 96), (180, 70, 90)).save(img_path)

    repo = LibraryRepository(":memory:", seed=False)
    try:
        f1 = repo.add_fabric(
            Fabric(
                name="Crimson Floral",
                color_hex="#B4465A",
                image_path=str(img_path),
                swatch_scale_in=6.0,
            )
        )
        ini_path = tmp_path / "fm_prefs.ini"
        settings1 = QSettings(str(ini_path), QSettings.Format.IniFormat)
        dlg1 = FabricManagerDialog(
            repo,
            initial_fabric_id=f1.source_library_id,
            settings=settings1,
        )
        dlg1.show()
        qt_app.processEvents()

        assert isinstance(dlg1.preview_splitter, QSplitter)
        assert dlg1.preview_splitter.orientation() == Qt.Orientation.Vertical
        # Preview height is no longer hard-capped at 165px
        assert dlg1.preview_widget.maximumHeight() > 165
        assert dlg1.preview_widget.swatch_scale_in() == pytest.approx(6.0)
        assert dlg1.btn_delete_one.property("danger") is True
        assert dlg1.btn_batch_delete.property("danger") is True

        # Editing Tile Scale updates the preview scale bar live
        dlg1.edit_scale_spin.setValue(3.5)
        assert dlg1.preview_widget.swatch_scale_in() == pytest.approx(3.5)

        # Toggle seams & repeat controls
        dlg1.preview_seams_btn.click()
        assert dlg1.preview_widget.show_seams() is False
        dlg1.repeat_toggle_btn.click()
        assert dlg1.repeat_toggle_btn.text() == "1×"
        assert not dlg1.preview_seams_btn.isEnabled()

        # Resize splitter & close to persist into QSettings
        dlg1.preview_splitter.setSizes([340, 220])
        qt_app.processEvents()
        saved_sizes = dlg1.preview_splitter.sizes()
        dlg1._inspector_dirty = False
        dlg1.close()

        settings2 = QSettings(str(ini_path), QSettings.Format.IniFormat)
        dlg2 = FabricManagerDialog(
            repo,
            initial_fabric_id=f1.source_library_id,
            settings=settings2,
        )
        dlg2.show()
        qt_app.processEvents()
        restored = dlg2.preview_splitter.sizes()
        assert restored[0] >= 280
        assert abs(restored[0] - saved_sizes[0]) <= 15
        dlg2.close()
    finally:
        repo.close()

    # SwatchImportDialog also exposes Seams toggle and syncs Tile Scale to preview
    si = SwatchImportDialog()
    assert si.preview_seams_btn.isChecked()
    si.preview_seams_btn.click()
    assert si.tile_preview.show_seams() is False
    si.scale_spin.setValue(5.5)
    assert si.tile_preview.swatch_scale_in() == pytest.approx(5.5)
    si.close()


def test_color_map_lasso_selection_and_value_distribution(qt_app: QApplication) -> None:
    repo = LibraryRepository(":memory:", seed=False)
    try:
        dark = repo.add_fabric(
            Fabric(name="Midnight", color_hex="#182030", color_value=14.0, color_hue=220.0)
        )
        med = repo.add_fabric(
            Fabric(name="Sage", color_hex="#6F8C74", color_value=52.0, color_hue=130.0)
        )
        light = repo.add_fabric(
            Fabric(name="Cream", color_hex="#F4F1EA", color_value=94.0, color_hue=40.0)
        )
        assert dark.source_library_id and med.source_library_id and light.source_library_id

        dlg = FabricManagerDialog(repo, initial_mode=FabricManagerMode.COLOR_MAP)
        dlg.resize(900, 620)
        dlg.show()
        qt_app.processEvents()

        cmap = dlg.color_map_canvas
        assert cmap.value_distribution() == (1, 1, 1)

        # Drag-box across the entire canvas selects all 3 fabrics
        selected = cmap.select_in_rect(QRectF(0.0, 0.0, cmap.width(), cmap.height()))
        assert set(selected) == {
            dark.source_library_id,
            med.source_library_id,
            light.source_library_id,
        }

        # Switch to value_columns layout and verify mouse rubber-band drag works
        cmap.set_layout_mode("value_columns")
        cmap.repaint()
        qt_app.processEvents()
        cmap.select_in_rect(QRectF(-10.0, -10.0, 1.0, 1.0))  # clear
        assert cmap._selected_ids == set()

        QTest.mousePress(cmap, Qt.MouseButton.LeftButton, pos=QPoint(4, 4))
        QTest.mouseMove(cmap, pos=QPoint(cmap.width() - 4, cmap.height() - 36))
        QTest.mouseRelease(
            cmap, Qt.MouseButton.LeftButton, pos=QPoint(cmap.width() - 4, cmap.height() - 36)
        )
        assert len(cmap._selected_ids) == 3
        dlg.close()
    finally:
        repo.close()


def test_compare_board_drag_reorder_preserves_custom_order(qt_app: QApplication) -> None:
    repo = LibraryRepository(":memory:", seed=False)
    try:
        f1 = repo.add_fabric(Fabric(name="First Indigo", color_hex="#2B4C7E"))
        f2 = repo.add_fabric(Fabric(name="Second Ochre", color_hex="#D99B26"))
        f3 = repo.add_fabric(Fabric(name="Third Sage", color_hex="#6D8C72"))
        assert f1.source_library_id and f2.source_library_id and f3.source_library_id

        dlg = FabricManagerDialog(repo, initial_mode=FabricManagerMode.COMPARE)
        dlg.resize(960, 640)
        dlg.show()
        qt_app.processEvents()

        dlg._pin_fabric_ids([f1.source_library_id, f2.source_library_id, f3.source_library_id])
        qt_app.processEvents()
        assert [f.source_library_id for f in dlg.pinned_fabrics()] == [
            f1.source_library_id,
            f2.source_library_id,
            f3.source_library_id,
        ]

        # Drag card 0 onto card 2 via mouse events on compare_canvas
        board = dlg.compare_canvas
        board.repaint()
        qt_app.processEvents()
        assert len(board._card_slot_rects) == 3
        p_start = board._card_slot_rects[0][0].center().toPoint()
        p_end = board._card_slot_rects[2][0].center().toPoint()

        QTest.mousePress(board, Qt.MouseButton.LeftButton, pos=p_start)
        QTest.mouseMove(board, pos=p_end)
        QTest.mouseRelease(board, Qt.MouseButton.LeftButton, pos=p_end)
        qt_app.processEvents()

        assert [f.source_library_id for f in dlg.pinned_fabrics()] == [
            f2.source_library_id,
            f3.source_library_id,
            f1.source_library_id,
        ]
        dlg.close()
    finally:
        repo.close()
