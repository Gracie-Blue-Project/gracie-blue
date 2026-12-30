"""Direct multi-page PDF pattern inspection & rasterization via built-in PySide6.QtPdf."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPdf import QPdfDocument

from gracie_blue.storage.session import default_data_dir

_PT_PER_INCH = 72.0


@dataclass(frozen=True)
class PdfPageSpec:
    """Physical page metadata for a single page inside a PDF pattern file."""

    page_index: int
    label: str
    width_pt: float
    height_pt: float
    width_in: float
    height_in: float


def _open_pdf(pdf_path: Path | str) -> QPdfDocument:
    path = Path(pdf_path)
    if not path.is_file():
        raise ValueError(f"PDF file not found: {path}")
    doc = QPdfDocument(None)
    err = doc.load(str(path))
    if err != QPdfDocument.Error.None_ or doc.pageCount() <= 0:
        doc.close()
        raise ValueError(f"Unable to read PDF '{path.name}' (error: {err}).")
    return doc


def inspect_pdf_pages(pdf_path: Path | str) -> list[PdfPageSpec]:
    """Return physical dimensions and labels for every page in ``pdf_path``."""
    doc = _open_pdf(pdf_path)
    try:
        pages: list[PdfPageSpec] = []
        for idx in range(doc.pageCount()):
            sz = doc.pagePointSize(idx)
            w_pt = max(1.0, float(sz.width()))
            h_pt = max(1.0, float(sz.height()))
            raw_lbl = doc.pageLabel(idx) if hasattr(doc, "pageLabel") else ""
            label = (
                raw_lbl.strip()
                if isinstance(raw_lbl, str) and raw_lbl.strip()
                else str(idx + 1)
            )
            pages.append(
                PdfPageSpec(
                    page_index=idx,
                    label=label,
                    width_pt=w_pt,
                    height_pt=h_pt,
                    width_in=w_pt / _PT_PER_INCH,
                    height_in=h_pt / _PT_PER_INCH,
                )
            )
        return pages
    finally:
        doc.close()


def render_pdf_page_to_qimage(
    pdf_path: Path | str,
    page_index: int = 0,
    *,
    dpi: int = 250,
    max_dim_px: int = 4096,
) -> tuple[QImage, float, float]:
    """Render one PDF page onto an opaque white QImage; returns ``(image, width_in, height_in)``."""
    doc = _open_pdf(pdf_path)
    try:
        if page_index < 0 or page_index >= doc.pageCount():
            raise ValueError(
                f"Page index {page_index} out of range (0..{doc.pageCount() - 1})."
            )
        sz = doc.pagePointSize(page_index)
        width_in = max(0.1, float(sz.width()) / _PT_PER_INCH)
        height_in = max(0.1, float(sz.height()) / _PT_PER_INCH)
        eff_dpi = max(36.0, min(600.0, float(dpi)))
        px_w = max(16, int(round(width_in * eff_dpi)))
        px_h = max(16, int(round(height_in * eff_dpi)))
        longest = max(px_w, px_h)
        if longest > max_dim_px:
            scale = max_dim_px / float(longest)
            px_w = max(16, int(round(px_w * scale)))
            px_h = max(16, int(round(px_h * scale)))

        rendered = doc.render(page_index, QSize(px_w, px_h))
        if rendered.isNull():
            raise ValueError(f"Failed to rasterize PDF page {page_index + 1}.")

        canvas = QImage(px_w, px_h, QImage.Format.Format_ARGB32)
        canvas.fill(Qt.GlobalColor.white)
        painter = QPainter(canvas)
        try:
            painter.drawImage(0, 0, rendered)
        finally:
            painter.end()
        return canvas, width_in, height_in
    finally:
        doc.close()


def render_pdf_page_to_png(
    pdf_path: Path | str,
    page_index: int = 0,
    *,
    dpi: int = 250,
    out_png_path: Path | str | None = None,
    max_dim_px: int = 4096,
) -> tuple[Path, float, float]:
    """Render one PDF page to a white-backed PNG; returns ``(png_path, width_in, height_in)``."""
    src = Path(pdf_path)
    image, width_in, height_in = render_pdf_page_to_qimage(
        src, page_index=page_index, dpi=dpi, max_dim_px=max_dim_px
    )
    if out_png_path is not None:
        dest = Path(out_png_path)
    else:
        digest = hashlib.sha256(str(src.resolve()).encode("utf-8")).hexdigest()[:8]
        out_dir = default_data_dir() / "pdf_imports"
        safe_stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in src.stem)[:48]
        dest = out_dir / f"{safe_stem}_p{page_index + 1}_{digest}_{dpi}dpi.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(dest), "PNG"):
        raise ValueError(f"Failed to write rendered PDF page to '{dest}'.")
    return dest, width_in, height_in
