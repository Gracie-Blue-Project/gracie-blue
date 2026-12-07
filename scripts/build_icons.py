"""Generate Windows (.ico), macOS (.icns), and Linux (.png) icons from assets/gracie-blue.svg."""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

REPO_ROOT = Path(__file__).resolve().parents[1]
SVG_PATH = REPO_ROOT / "assets" / "gracie-blue.svg"
OUT_DIR = REPO_ROOT / "packaging" / "icons"


def _render_svg_to_pil(svg_path: Path, size: int) -> Image.Image:
    renderer = QSvgRenderer(QByteArray(svg_path.read_bytes()))
    if not renderer.isValid():
        raise RuntimeError(f"Failed to load SVG icon: {svg_path}")
    qimg = QImage(size, size, QImage.Format.Format_RGBA8888)
    qimg.fill(0)
    painter = QPainter(qimg)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    raw = bytes(qimg.constBits())
    return Image.frombytes("RGBA", (size, size), raw)


def main() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QApplication.instance() or QApplication([])
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    img_1024 = _render_svg_to_pil(SVG_PATH, 1024)
    img_512 = _render_svg_to_pil(SVG_PATH, 512)
    img_256 = _render_svg_to_pil(SVG_PATH, 256)

    png_path = OUT_DIR / "gracie-blue.png"
    img_512.save(png_path, format="PNG", optimize=True)

    ico_path = OUT_DIR / "gracie-blue.ico"
    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    ico_frames = [_render_svg_to_pil(SVG_PATH, s) for s in ico_sizes]
    img_256.save(
        ico_path,
        format="ICO",
        sizes=[(s, s) for s in ico_sizes],
        append_images=ico_frames[:-1],
    )

    icns_path = OUT_DIR / "gracie-blue.icns"
    img_1024.save(icns_path, format="ICNS")

    print(f"Generated:\n  {png_path}\n  {ico_path}\n  {icns_path}")


if __name__ == "__main__":
    main()
