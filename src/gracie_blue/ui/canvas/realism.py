"""Procedural cotton-weave texture, batched pressed-seam bevels & realistic quilting stitches."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence

import numpy as np
from PySide6.QtCore import QPointF
from PySide6.QtGui import QBrush, QColor, QImage, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem, QGraphicsScene

from gracie_blue.models.document import QuiltingOverlaySpec
from gracie_blue.ui.textures import color_to_grayscale

_MAX_WEAVE_CACHE = 128
_WEAVE_TILE_CACHE: OrderedDict[tuple[int, int, int, int], QPixmap] = OrderedDict()


def clear_realism_cache() -> None:
    _WEAVE_TILE_CACHE.clear()


def build_cotton_weave_pixmap(color: QColor, *, tile_px: int = 64) -> QPixmap:
    """Generate a subtle seamless plain-weave cotton texture tile tinted around ``color``."""
    r0, g0, b0 = color.red(), color.green(), color.blue()
    key = (r0, g0, b0, tile_px)
    cached = _WEAVE_TILE_CACHE.get(key)
    if cached is not None:
        _WEAVE_TILE_CACHE.move_to_end(key)
        return cached

    n = max(16, int(tile_px))
    yy, xx = np.mgrid[0:n, 0:n]
    # Classic 1x1 plain-weave warp/weft modulation (~±4.5% luminance)
    warp = np.sin(xx * (np.pi * 0.5))
    weft = np.sin(yy * (np.pi * 0.5))
    checker = ((xx // 2 + yy // 2) % 2) * 2.0 - 1.0
    weave = 0.45 * warp + 0.45 * weft + 0.35 * checker

    # Deterministic subtle slub / cotton fiber grain
    rng = np.random.default_rng(seed=(r0 * 73856093 ^ g0 * 19349663 ^ b0 * 83492791) & 0xFFFFFFFF)
    grain = rng.normal(0.0, 0.35, size=(n, n)).astype(np.float32)

    delta = np.clip((weave * 7.5 + grain * 4.5), -16.0, 16.0).astype(np.float32)
    rgb = np.empty((n, n, 4), dtype=np.uint8)
    rgb[:, :, 0] = np.clip(float(r0) + delta, 0.0, 255.0).astype(np.uint8)
    rgb[:, :, 1] = np.clip(float(g0) + delta, 0.0, 255.0).astype(np.uint8)
    rgb[:, :, 2] = np.clip(float(b0) + delta, 0.0, 255.0).astype(np.uint8)
    rgb[:, :, 3] = np.uint8(color.alpha())

    qimg = QImage(rgb.data, n, n, n * 4, QImage.Format.Format_RGBA8888).copy()
    pm = QPixmap.fromImage(qimg)
    _WEAVE_TILE_CACHE[key] = pm
    _WEAVE_TILE_CACHE.move_to_end(key)
    while len(_WEAVE_TILE_CACHE) > _MAX_WEAVE_CACHE:
        _WEAVE_TILE_CACHE.popitem(last=False)
    return pm


def build_cotton_weave_brush(
    color: QColor,
    *,
    units_per_inch: float,
    grayscale: bool = False,
) -> QBrush:
    """Return a QBrush tiled with subtle woven cotton grain scaled for physical inches."""
    resolved = color_to_grayscale(color) if grayscale else color
    pm = build_cotton_weave_pixmap(resolved, tile_px=64)
    brush = QBrush(pm)
    # ~1.1" repeat across 64px gives ~56 visible woven threads per inch without moire
    scale = (1.1 * max(1.0, units_per_inch)) / float(pm.width())
    tx = QTransform()
    tx.scale(scale, scale)
    brush.setTransform(tx)
    return brush


def add_batched_seam_bevels(
    scene: QGraphicsScene,
    shadow_path: QPainterPath,
    highlight_path: QPainterPath,
    *,
    z_value: float,
    opacity: float = 1.0,
    is_applique: bool = False,
) -> list[QGraphicsItem]:
    """Add two batched QGraphicsPathItems simulating pressed seams or appliqué loft."""
    items: list[QGraphicsItem] = []
    if not shadow_path.isEmpty():
        sh = QGraphicsPathItem(shadow_path)
        sh_pen = QPen(
            QColor(15, 23, 42, 72 if is_applique else 52),
            2.4 if is_applique else 1.4,
        )
        sh_pen.setCosmetic(True)
        sh.setPen(sh_pen)
        sh.setOpacity(opacity)
        sh.setZValue(z_value)
        scene.addItem(sh)
        items.append(sh)

    if not highlight_path.isEmpty():
        hi = QGraphicsPathItem(highlight_path)
        hi_pen = QPen(QColor(255, 255, 255, 58 if is_applique else 48), 1.0)
        hi_pen.setCosmetic(True)
        hi.setPen(hi_pen)
        hi.setOpacity(opacity)
        hi.setZValue(z_value + 0.05)
        scene.addItem(hi)
        items.append(hi)
    return items


def render_realistic_quilting_overlay(
    scene: QGraphicsScene,
    paths_scene: Sequence[Sequence[QPointF]],
    spec: QuiltingOverlaySpec,
    *,
    realism: bool,
    z_value: float = 900.0,
) -> list[QGraphicsItem]:
    """Render quilting stitch lines with optional stitch dimple shadow and stitch style."""
    from PySide6.QtCore import Qt

    qpath = QPainterPath()
    for poly in paths_scene:
        if len(poly) < 2:
            continue
        qpath.moveTo(poly[0])
        for pt in poly[1:]:
            qpath.lineTo(pt)
    if qpath.isEmpty():
        return []

    items: list[QGraphicsItem] = []
    style = getattr(spec, "stitch_style", "running")
    use_shadow = bool(realism or getattr(spec, "show_stitch_shadow", True))

    if style == "continuous":
        width = 1.35
        dash: list[float] | None = None
    elif style == "triple_bean":
        width = 2.0
        dash = [4.5, 2.2]
    else:  # "running"
        width = 1.25
        dash = [3.5, 2.5]

    if use_shadow:
        sh_path = qpath.translated(0.9, 1.0)
        sh_item = QGraphicsPathItem(sh_path)
        sh_pen = QPen(QColor(15, 23, 42, 70), width + 0.5)
        sh_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if dash is not None:
            sh_pen.setDashPattern(dash)
        sh_pen.setCosmetic(True)
        sh_item.setPen(sh_pen)
        sh_item.setBrush(QBrush(QColor(0, 0, 0, 0)))
        sh_item.setOpacity(spec.opacity * 0.85)
        sh_item.setZValue(z_value - 0.1)
        scene.addItem(sh_item)
        items.append(sh_item)

    thread_col = QColor(spec.thread_color_hex)
    if not thread_col.isValid():
        thread_col = QColor("#FFFFFF")
    pen = QPen(thread_col, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    if dash is not None:
        pen.setDashPattern(dash)
    pen.setCosmetic(True)

    item = QGraphicsPathItem(qpath)
    item.setPen(pen)
    item.setBrush(QBrush(QColor(0, 0, 0, 0)))
    item.setOpacity(spec.opacity)
    item.setZValue(z_value)
    scene.addItem(item)
    items.append(item)
    return items
