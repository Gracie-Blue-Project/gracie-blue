from __future__ import annotations

import os
import time
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path

from PIL import Image
from PySide6.QtGui import QBrush, QColor, QImage, QPixmap, QTransform

from gracie_blue.models import Fabric, FussyCutTransform, Point

FALLBACK_FABRIC_HEX = "#E6E4DF"

# Cache of loaded QPixmaps keyed by (path_str, mtime_ns, size_bytes) with bounded LRU eviction
MAX_PIXMAP_CACHE_ENTRIES = 256
_PIXMAP_CACHE: OrderedDict[tuple[str, int, int], QPixmap] = OrderedDict()
_GRAY_PIXMAP_CACHE: OrderedDict[tuple[str, int, int], QPixmap] = OrderedDict()
# Short-TTL stat cache avoids thousands of os.stat()/Path.resolve() syscalls per redraw
_STAT_TTL_SEC = 0.5
_PATH_STAT_CACHE: dict[str, tuple[float, int, int]] = {}


def clear_texture_cache() -> None:
    """Clear the in-memory fabric swatch pixmap cache."""
    _PIXMAP_CACHE.clear()
    _GRAY_PIXMAP_CACHE.clear()
    _PATH_STAT_CACHE.clear()


def color_to_grayscale(color: QColor) -> QColor:
    """Convert a QColor to its perceptual luminance grayscale equivalent."""
    raw = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    lum = max(0, min(255, round(raw)))
    return QColor(lum, lum, lum, color.alpha())


def load_swatch_pixmap(
    image_path: str | Path | None,
    *,
    grayscale: bool = False,
) -> QPixmap | None:
    """Load a fabric swatch image via Pillow into a cached QPixmap, or None on failure."""
    if not image_path:
        return None
    path_str = os.fspath(image_path)
    now = time.monotonic()
    stat_entry = _PATH_STAT_CACHE.get(path_str)
    if stat_entry is not None and (now - stat_entry[0]) <= _STAT_TTL_SEC:
        mtime_ns, size_bytes = stat_entry[1], stat_entry[2]
    else:
        try:
            st = os.stat(path_str)
        except OSError:
            _PATH_STAT_CACHE.pop(path_str, None)
            return None
        # Ensure it's a regular file (S_IFREG = 0o100000)
        if not os.path.isfile(path_str):
            return None
        mtime_ns, size_bytes = st.st_mtime_ns, st.st_size
        _PATH_STAT_CACHE[path_str] = (now, mtime_ns, size_bytes)

    cache_key = (path_str, mtime_ns, size_bytes)
    cache = _GRAY_PIXMAP_CACHE if grayscale else _PIXMAP_CACHE
    cached = cache.get(cache_key)
    if cached is not None:
        cache.move_to_end(cache_key)
        return cached

    try:
        with Image.open(path_str) as img:
            if grayscale:
                rgba = img.convert("L").convert("RGBA")
            else:
                rgba = img.convert("RGBA")
            width, height = rgba.size
            raw_bytes = rgba.tobytes("raw", "RGBA")
            qimg = QImage(
                raw_bytes,
                width,
                height,
                width * 4,
                QImage.Format.Format_RGBA8888,
            ).copy()
    except Exception:
        return None

    pixmap = QPixmap.fromImage(qimg)
    if pixmap.isNull():
        return None

    cache[cache_key] = pixmap
    cache.move_to_end(cache_key)
    while len(cache) > MAX_PIXMAP_CACHE_ENTRIES:
        cache.popitem(last=False)
    return pixmap


def average_image_hex(image_path: str | Path) -> str | None:
    """Compute a representative average hex color from an image file for fallback rendering."""
    path = Path(image_path)
    if not path.is_file():
        return None
    try:
        with Image.open(path) as img:
            small = img.convert("RGB").resize((1, 1), Image.Resampling.BILINEAR)
            pixel = small.getpixel((0, 0))
            assert isinstance(pixel, tuple)
            r, g, b = int(pixel[0]), int(pixel[1]), int(pixel[2])
            return f"#{r:02X}{g:02X}{b:02X}"
    except Exception:
        return None


def polygon_bounds_center(points: Sequence[Point]) -> Point:
    """Return the bounding-box center (cx, cy) of a polygon for stable fussy-cut anchoring."""
    if not points:
        return (0.0, 0.0)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return ((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5)


def build_fabric_brush(
    fabric: Fabric | None,
    *,
    units_per_inch: float = 24.0,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    grayscale: bool = False,
    fussy_cut: FussyCutTransform | None = None,
    anchor_in: Point | None = None,
) -> QBrush:
    """Build a QBrush for a Fabric: tiled image texture (with optional fussy cut) or solid color."""
    if fabric is None:
        fallback = QColor(FALLBACK_FABRIC_HEX)
        return QBrush(color_to_grayscale(fallback) if grayscale else fallback)

    pixmap = load_swatch_pixmap(fabric.image_path, grayscale=grayscale)
    if pixmap is not None and pixmap.width() > 0:
        brush = QBrush(pixmap)
        target_repeat_units = fabric.swatch_scale_in * units_per_inch
        base_scale = target_repeat_units / float(pixmap.width())
        transform = QTransform()
        if fussy_cut is not None:
            ax = (anchor_in[0] * units_per_inch) if anchor_in is not None else 0.0
            ay = (anchor_in[1] * units_per_inch) if anchor_in is not None else 0.0
            transform.translate(
                ax + offset_x + fussy_cut.offset_x_in * units_per_inch,
                ay + offset_y + fussy_cut.offset_y_in * units_per_inch,
            )
            if abs(fussy_cut.rotation_deg) > 1e-6:
                transform.rotate(fussy_cut.rotation_deg)
            eff_scale = base_scale * fussy_cut.scale
            sx = -eff_scale if fussy_cut.flip_h else eff_scale
            transform.scale(sx, eff_scale)
            transform.translate(-pixmap.width() * 0.5, -pixmap.height() * 0.5)
        else:
            transform.translate(offset_x, offset_y)
            transform.scale(base_scale, base_scale)
        brush.setTransform(transform)
        return brush

    color = QColor(fabric.color_hex)
    if not color.isValid():
        color = QColor(FALLBACK_FABRIC_HEX)
    if grayscale:
        color = color_to_grayscale(color)
    return QBrush(color)
