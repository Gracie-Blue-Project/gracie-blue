from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gracie_blue.models import Fabric
from gracie_blue.storage import SwatchStore
from gracie_blue.ui.swatch_importer import SwatchImportDialog


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _save_patterned_swatch_with_bottom_ruler(
    path: Path,
    *,
    width: int = 800,
    height: int = 700,
    px_per_in: int = 100,
    ruler_h: int = 76,
) -> None:
    img = Image.new("RGB", (width, height), (45, 78, 125))
    draw = ImageDraw.Draw(img)
    for y in range(20, height - ruler_h - 10, 40):
        for x in range(20, width - 10, 40):
            draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=(210, 190, 120))
    y0 = height - ruler_h
    draw.rectangle((0, y0, width, height), fill=(248, 246, 240))
    draw.line((0, y0, width, y0), fill=(150, 150, 145), width=2)
    step = px_per_in / 8.0
    for i in range(int(width / step) + 1):
        tx = round(i * step)
        if i % 8 == 0:
            tlen, lw = int(ruler_h * 0.72), 3
        elif i % 4 == 0:
            tlen, lw = int(ruler_h * 0.48), 2
        else:
            tlen, lw = int(ruler_h * 0.25), 1
        draw.line((tx, y0, tx, y0 + tlen), fill=(20, 20, 24), width=lw)
    img.save(path)


def test_interactive_crop_box_freeform_and_manual_scale_lock(
    qt_app: QApplication,
    tmp_path: Path,
) -> None:
    img_path = tmp_path / "floral.png"
    Image.new("RGB", (800, 600), (90, 140, 110)).save(img_path)

    dlg = SwatchImportDialog()
    dlg.show()
    qt_app.processEvents()
    try:
        dlg.image_path_edit.setText(str(img_path))
        qt_app.processEvents()

        # Default square crop on 800x600 -> 600x600 centered
        assert dlg._processed_preview is not None
        assert dlg._processed_preview.size == (600, 600)

        # Manual scale sets px/in; resizing crop box keeps physical scale locked
        dlg.scale_spin.setValue(6.0)  # 600px = 6.0" -> 100 px/in
        assert dlg._calibrated_px_per_in == pytest.approx(100.0)

        dlg.crop_size_slider.setValue(50)  # 300px square -> 3.0" wide
        assert dlg._processed_preview.size == (300, 300)
        assert dlg.scale_spin.value() == pytest.approx(3.0, abs=0.05)

        # Uncheck 1:1 square lock and simulate dragging/setting freeform rectangular crop
        dlg.square_crop_check.setChecked(False)
        dlg._on_calibrator_crop_changed((0.1, 0.2, 0.5, 0.4))
        assert dlg._processed_preview.size == (400, 240)
        # 400px at 100 px/in -> 4.00" wide
        assert dlg.scale_spin.value() == pytest.approx(4.0, abs=0.05)

        # Interactive mouse drag on calibrator moves crop box
        dlg.calibrator.repaint()
        cr = dlg.calibrator._crop_rect_widget()
        start_pt = cr.center().toPoint()
        end_pt = (cr.center() + QPointF(24.0, 0.0)).toPoint()
        QTest.mousePress(dlg.calibrator, Qt.MouseButton.LeftButton, pos=start_pt)
        QTest.mouseMove(dlg.calibrator, pos=end_pt)
        QTest.mouseRelease(dlg.calibrator, Qt.MouseButton.LeftButton, pos=end_pt)
        assert dlg.calibrator.crop_norm()[0] > 0.1

        fab = dlg.build_fabric(SwatchStore(tmp_path / "store"))
        assert fab.swatch_scale_in == pytest.approx(dlg.scale_spin.value(), abs=0.02)
    finally:
        dlg.close()


def test_auto_detect_ruler_scales_and_crops_ruler_out(
    qt_app: QApplication,
    tmp_path: Path,
) -> None:
    img_path = tmp_path / "swatch_with_ruler.png"
    _save_patterned_swatch_with_bottom_ruler(
        img_path, width=800, height=700, px_per_in=100, ruler_h=76
    )

    dlg = SwatchImportDialog()
    dlg.show()
    qt_app.processEvents()
    try:
        dlg.image_path_edit.setText(str(img_path))
        detected = dlg.auto_detect_ruler()
        assert detected is not None
        assert detected.edge == "bottom"
        assert detected.unit == "in"
        assert detected.px_per_in == pytest.approx(100.0, rel=0.05)

        # Crop must exclude the white ruler strip (no bright white ruler background pixels)
        assert dlg._processed_preview is not None
        pw, ph = dlg._processed_preview.size
        assert pw == ph
        assert ph <= 624
        bottom_px = dlg._processed_preview.getpixel((pw // 2, ph - 2))
        assert isinstance(bottom_px, tuple)
        assert bottom_px[0] < 160  # fabric blue/gold, NOT white ruler (248)

        # Scale matches physical crop width at 100 px/in
        assert dlg.scale_spin.value() == pytest.approx(pw / 100.0, abs=0.35)

        # Switching unit combo to cm rescales crop width using cm interpretation
        in_val = dlg.scale_spin.value()
        cm_idx = dlg.ruler_unit_combo.findData("cm")
        dlg.ruler_unit_combo.setCurrentIndex(cm_idx)
        assert dlg.scale_spin.value() == pytest.approx(in_val / 2.54, abs=0.15)
    finally:
        dlg.close()


def test_manual_ruler_cm_and_crop_ruler_out(
    qt_app: QApplication,
    tmp_path: Path,
) -> None:
    img_path = tmp_path / "manual_ruler.png"
    _save_patterned_swatch_with_bottom_ruler(
        img_path, width=800, height=640, px_per_in=100, ruler_h=80
    )

    dlg = SwatchImportDialog()
    try:
        dlg.image_path_edit.setText(str(img_path))
        cm_idx = dlg.ruler_unit_combo.findData("cm")
        dlg.ruler_unit_combo.setCurrentIndex(cm_idx)
        dlg.ruler_known_in_spin.setValue(10.0)  # 10 cm = 3.937"
        # 400 px = 10 cm -> 101.6 px/in; initial 640px square -> 6.299"
        dlg.calibrator.set_ruler_segment_px((100.0, 562.0), (500.0, 562.0))
        assert dlg.crop_ruler_out_btn.isEnabled() is True
        assert dlg.scale_spin.value() == pytest.approx(640.0 / (400.0 / (10.0 / 2.54)), abs=0.15)

        # Crop ruler out trims bottom ruler and updates scale_spin to remaining ~549px square
        assert dlg.crop_out_ruler() is True
        assert dlg._processed_preview is not None
        assert dlg._processed_preview.height < 560
        bottom_px = dlg._processed_preview.getpixel((100, dlg._processed_preview.height - 2))
        assert isinstance(bottom_px, tuple)
        assert bottom_px[0] < 160
    finally:
        dlg.close()


def test_edit_existing_fabric_preserves_calibration(
    qt_app: QApplication,
    tmp_path: Path,
) -> None:
    tile_path = tmp_path / "tile.png"
    Image.new("RGB", (400, 400), (120, 80, 150)).save(tile_path)
    fab = Fabric(
        source_library_id=7,
        name="Plum Linen",
        color_hex="#785096",
        image_path=str(tile_path),
        swatch_scale_in=5.5,
        width_in=44.0,
        tags=["linen"],
    )
    dlg = SwatchImportDialog(initial_fabric=fab)
    try:
        assert dlg.scale_spin.value() == pytest.approx(5.5)
        dlg.crop_size_slider.setValue(50)  # 200px square -> 2.75"
        assert dlg.scale_spin.value() == pytest.approx(2.75, abs=0.05)
        rebuilt = dlg.build_fabric(SwatchStore(tmp_path / "store"))
        assert rebuilt.source_library_id == 7
        assert rebuilt.swatch_scale_in == pytest.approx(2.75, abs=0.05)
    finally:
        dlg.close()
