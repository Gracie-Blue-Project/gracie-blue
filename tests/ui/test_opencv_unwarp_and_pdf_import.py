from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw
from PySide6.QtCore import QSizeF, Qt
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter, QPen
from PySide6.QtWidgets import QApplication

from gracie_blue.models import ReferenceLayer
from gracie_blue.operations.perspective_unwarp import (
    detect_perspective_quad_opencv,
    order_quad_corners,
    unwarp_perspective_opencv,
)
from gracie_blue.storage import LibraryRepository
from gracie_blue.storage.pdf_import import inspect_pdf_pages, render_pdf_page_to_png
from gracie_blue.ui.block_designer.dialog import BlockDesignerDialog
from gracie_blue.ui.dialogs.pdf_page_picker import PdfPagePickerDialog
from gracie_blue.ui.fpp_designer.dialog import FPPDesignerDialog
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.swatch_importer import SwatchImportDialog


def _make_tilted_cutting_mat_image() -> Image.Image:
    base = np.full((600, 600, 3), (38, 92, 62), dtype=np.uint8)
    # Draw crisp white 1-inch cutting-mat grid (6x6 cells spanning 100..500)
    for x in range(100, 501, 66):
        cv2.line(base, (x, 100), (x, 496), (235, 240, 235), 3)
    for y in range(100, 501, 66):
        cv2.line(base, (100, y), (496, y), (235, 240, 235), 3)
    src = np.asarray([[100, 100], [496, 100], [496, 496], [100, 496]], dtype=np.float32)
    dst = np.asarray([[125, 110], [500, 85], [535, 510], [70, 490]], dtype=np.float32)
    mat = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(base, mat, (600, 600), borderValue=(22, 40, 30))
    return Image.fromarray(warped, mode="RGB")


def _make_tilted_card_image() -> Image.Image:
    img = Image.new("RGB", (600, 500), (28, 30, 35))
    draw = ImageDraw.Draw(img)
    draw.polygon([(140, 90), (470, 120), (495, 390), (110, 370)], fill=(212, 162, 110))
    return img


def _make_two_page_pdf(path: Path) -> Path:
    writer = QPdfWriter(str(path))
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QSizeF(6.0, 8.0), QPageSize.Unit.Inch))
    painter = QPainter(writer)
    try:
        painter.setPen(QPen(Qt.GlobalColor.black, 3))
        painter.drawRect(36, 36, 360, 504)
        painter.drawLine(36, 36, 396, 540)

        writer.setPageSize(QPageSize(QSizeF(8.5, 11.0), QPageSize.Unit.Inch))
        writer.newPage()
        painter.drawEllipse(72, 72, 240, 240)
    finally:
        painter.end()
    return path


def test_opencv_grid_and_contour_quad_detection_and_unwarp(
    tmp_path: Path, qapp: QApplication
) -> None:
    # 1. Cutting-mat orthogonal grid detection
    mat_img = _make_tilted_cutting_mat_image()
    quad_grid = detect_perspective_quad_opencv(mat_img, grid_step_in=1.0)
    assert quad_grid is not None
    assert quad_grid.method == "grid_hough"
    assert len(order_quad_corners(quad_grid.corners_px)) == 4
    flat_grid, px_per_in = unwarp_perspective_opencv(
        mat_img,
        quad_grid.corners_px,
        width_in=quad_grid.width_in,
        height_in=quad_grid.height_in,
        max_px=512,
    )
    assert max(flat_grid.size) == 512
    assert px_per_in is not None and px_per_in > 0

    # 2. 4-corner swatch card contour fallback
    card_img = _make_tilted_card_image()
    quad_card = detect_perspective_quad_opencv(card_img)
    assert quad_card is not None
    assert quad_card.method == "contour_quad"
    flat_card, _ = unwarp_perspective_opencv(card_img, quad_card.corners_px, max_px=512)
    assert max(flat_card.size) == 512

    # 3. SingleSwatchImportDialog Auto-Flatten hook
    dlg = SwatchImportDialog()
    try:
        dlg.show()
        dlg.load_pil_image(card_img, source_label="tilted_card.png")
        qapp.processEvents()
        assert dlg.auto_flatten_perspective() is True
        assert "Auto-flattened" in dlg.dpi_status_label.text()
    finally:
        dlg.close()


def test_qtpdf_inspect_render_picker_and_tracing_entry_points(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "gracie_blue.storage.pdf_import.default_data_dir", lambda: tmp_path / "app_data"
    )
    pdf_path = _make_two_page_pdf(tmp_path / "sample_pattern.pdf")

    pages = inspect_pdf_pages(pdf_path)
    assert len(pages) == 2
    assert pages[0].width_in == pytest.approx(6.0, abs=0.05)
    assert pages[0].height_in == pytest.approx(8.0, abs=0.05)
    assert pages[1].width_in == pytest.approx(8.5, abs=0.05)
    assert pages[1].height_in == pytest.approx(11.0, abs=0.05)

    png_path, w_in, h_in = render_pdf_page_to_png(
        pdf_path, page_index=0, dpi=100, out_png_path=tmp_path / "p1.png"
    )
    assert png_path.is_file()
    assert w_in == pytest.approx(6.0, abs=0.05)
    assert h_in == pytest.approx(8.0, abs=0.05)
    with Image.open(png_path) as im:
        arr = np.asarray(im.convert("RGB"))
        # Opaque white background composited properly + dark vector ink present
        assert tuple(int(v) for v in arr[5, 5]) == (255, 255, 255)
        assert int(arr.min()) < 40

    # PdfPagePickerDialog fits 1280x720 and switches pages
    picker = PdfPagePickerDialog(pdf_path)
    try:
        picker.show()
        qapp.processEvents()
        assert picker.width() <= 1240 and picker.height() <= 690
        assert picker.page_list.count() == 2
        picker.page_list.setCurrentRow(1)
        qapp.processEvents()
        assert picker.selected_page_index == 1
        out_p2, w2, h2 = picker.render_selected_page(out_dir=tmp_path / "out")
        assert out_p2.is_file()
        assert w2 == pytest.approx(8.5, abs=0.05)
        assert h2 == pytest.approx(11.0, abs=0.05)
    finally:
        picker.close()

    # MainWindow exact 1:1 physical ReferenceLayer placement
    repo = LibraryRepository(tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        win.resize(1280, 800)
        ref = win.add_reference_from_pdf(pdf_path, page_index=0, dpi=100, true_scale=True)
        assert isinstance(ref, ReferenceLayer)
        assert ref.width_in == pytest.approx(6.0, abs=0.05)
        assert ref.height_in == pytest.approx(8.0, abs=0.05)
    finally:
        win._is_modified = False
        win.close()
        repo.close()

    # FPP Designer direct PDF tracing reference
    fpp_dlg = FPPDesignerDialog()
    try:
        assert fpp_dlg.load_reference_photo(str(pdf_path), page_index=0, dpi=100) is True
        assert fpp_dlg.canvas.has_reference_photo is True
    finally:
        fpp_dlg.close()

    # Block Designer direct PDF tracing reference
    blk_dlg = BlockDesignerDialog()
    try:
        assert blk_dlg.load_reference_image(pdf_path, page_index=0, dpi=100) is True
        assert blk_dlg.clear_ref_btn.isEnabled() is True
    finally:
        blk_dlg.close()
