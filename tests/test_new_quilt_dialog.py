from __future__ import annotations

import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.models import GridLayer
from gracie_blue.ui.dialogs import NewQuiltDialog
from gracie_blue.ui.studio_dialogs import StartScreenDialog


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_new_quilt_dialog_modular_direct_dimensions_and_presets(qapp: QApplication) -> None:
    dlg = NewQuiltDialog(initial_grid_type="modular")
    try:
        assert dlg.grid_type_combo.currentData() == "modular"
        assert dlg.quilt_width_spin.isEnabled()
        assert dlg.quilt_height_spin.isEnabled()

        # Choose Lap / Throw preset (60" x 72")
        throw_idx = next(
            i
            for i in range(dlg.size_preset_combo.count())
            if dlg.size_preset_combo.itemData(i) == (60.0, 72.0)
        )
        dlg.size_preset_combo.setCurrentIndex(throw_idx)
        assert dlg.quilt_width_spin.value() == pytest.approx(60.0)
        assert dlg.quilt_height_spin.value() == pytest.approx(72.0)

        # Custom non-square size switches preset back to Custom (index 0)
        dlg.quilt_width_spin.setValue(42.5)
        dlg.quilt_height_spin.setValue(55.5)
        assert dlg.size_preset_combo.currentIndex() == 0

        dlg.snap_together_check.setChecked(False)
        half_idx = dlg.snap_increment_combo.findData(0.5)
        assert half_idx >= 0
        dlg.snap_increment_combo.setCurrentIndex(half_idx)

        doc = dlg.build_document()
        assert doc.width_in == pytest.approx(42.5)
        assert doc.height_in == pytest.approx(55.5)
        layer = doc.layers[0]
        assert isinstance(layer, GridLayer)
        assert layer.grid_spec.grid_type == "modular"
        assert layer.grid_spec.clip_width_in == pytest.approx(42.5)
        assert layer.grid_spec.clip_height_in == pytest.approx(55.5)
        assert layer.grid_spec.snap_blocks_together is False
        assert layer.grid_spec.snap_increment_in == pytest.approx(0.5)
    finally:
        dlg.close()


def test_new_quilt_dialog_square_grid_bidirectional_and_locked_size(qapp: QApplication) -> None:
    dlg = NewQuiltDialog(initial_grid_type="square")
    try:
        # Preset 60" x 72" fits 5 x 6 of 12" blocks cleanly
        throw_idx = next(
            i
            for i in range(dlg.size_preset_combo.count())
            if dlg.size_preset_combo.itemData(i) == (60.0, 72.0)
        )
        dlg.size_preset_combo.setCurrentIndex(throw_idx)
        assert dlg.cols_spin.value() == 5
        assert dlg.rows_spin.value() == 6
        assert dlg.cell_width_spin.value() == pytest.approx(12.0)
        assert dlg.cell_height_spin.value() == pytest.approx(12.0)

        # Lock quilt size at 50" x 60" and change cols -> block width adapts cleanly
        dlg.quilt_width_spin.setValue(50.0)
        dlg.quilt_height_spin.setValue(60.0)
        dlg.lock_quilt_size_check.setChecked(True)
        dlg.cols_spin.setValue(5)
        assert dlg.cell_width_spin.value() == pytest.approx(10.0)
        assert dlg.quilt_width_spin.value() == pytest.approx(50.0)

        # Unlock and edit cols/rows/block size -> updates quilt dimensions
        dlg.lock_quilt_size_check.setChecked(False)
        dlg.cols_spin.setValue(4)
        dlg.rows_spin.setValue(3)
        dlg.cell_width_spin.setValue(9.0)
        dlg.cell_height_spin.setValue(8.0)
        assert dlg.square_cells_check.isChecked() is False

        doc = dlg.build_document()
        assert doc.width_in == pytest.approx(36.0)
        assert doc.height_in == pytest.approx(24.0)
    finally:
        dlg.close()


def test_new_quilt_dialog_tessellations_preserve_exact_quilt_size_and_60_deg(
    qapp: QApplication,
) -> None:
    dlg = NewQuiltDialog(initial_grid_type="hex")
    try:
        dlg.quilt_width_spin.setValue(60.0)
        dlg.quilt_height_spin.setValue(72.0)
        dlg.cell_width_spin.setValue(3.0)
        hex_doc = dlg.build_document()
        assert hex_doc.width_in == pytest.approx(60.0)
        assert hex_doc.height_in == pytest.approx(72.0)
        hspec = hex_doc.layers[0].grid_spec
        assert isinstance(hex_doc.layers[0], GridLayer)
        assert hspec.grid_type == "hex"
        assert hspec.cell_width_in == pytest.approx(3.0)
        assert hspec.clip_width_in == pytest.approx(60.0)
        assert hspec.clip_height_in == pytest.approx(72.0)

        # Switch to 60° Triangle: Exact 60° auto-sets height = W * sqrt(3)/2
        tri_idx = dlg.grid_type_combo.findData("triangle")
        dlg.grid_type_combo.setCurrentIndex(tri_idx)
        dlg.cell_width_spin.setValue(6.0)
        assert dlg.exact_60_check.isChecked() is True
        assert dlg.cell_height_spin.value() == pytest.approx(
            round(6.0 * math.sqrt(3.0) / 2.0, 2)
        )
        tri_doc = dlg.build_document()
        assert tri_doc.width_in == pytest.approx(60.0)
        assert tri_doc.height_in == pytest.approx(72.0)

        # Switch to 60° Diamond: Exact 60° auto-sets height = W * sqrt(3), unlockable
        dia_idx = dlg.grid_type_combo.findData("diamond")
        dlg.grid_type_combo.setCurrentIndex(dia_idx)
        dlg.cell_width_spin.setValue(6.0)
        assert dlg.cell_height_spin.value() == pytest.approx(round(6.0 * math.sqrt(3.0), 2))
        dlg.cell_height_spin.setValue(9.0)
        assert dlg.exact_60_check.isChecked() is False
        dia_doc = dlg.build_document()
        assert dia_doc.width_in == pytest.approx(60.0)
        assert dia_doc.height_in == pytest.approx(72.0)
        assert dia_doc.layers[0].grid_spec.cell_height_in == pytest.approx(9.0)

        # On-Point & Double Wedding Ring also preserve exact W x H
        for gtype in ("on_point", "wedding_ring"):
            idx = dlg.grid_type_combo.findData(gtype)
            dlg.grid_type_combo.setCurrentIndex(idx)
            dlg.cell_width_spin.setValue(12.0)
            doc = dlg.build_document()
            assert doc.width_in == pytest.approx(60.0)
            assert doc.height_in == pytest.approx(72.0)
            assert doc.layers[0].grid_spec.grid_type == gtype
    finally:
        dlg.close()


def test_start_screen_carries_layout_mode_to_custom_new(qapp: QApplication) -> None:
    start = StartScreenDialog()
    try:
        hex_idx = start.grid_type_combo.findData("hex")
        assert hex_idx >= 0
        start.grid_type_combo.setCurrentIndex(hex_idx)
        start._on_custom_new()
        assert start.request_custom_new is True
        assert start.selected_grid_type == "hex"
    finally:
        start.close()
