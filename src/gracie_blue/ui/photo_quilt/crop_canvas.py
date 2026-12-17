"""Interactive source photo canvas with crop box, focus box, and focus brush controls."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from gracie_blue.operations.photo_quilt import FocusRegion, PhotoAdjustments, PhotoFitMode
from gracie_blue.operations.photo_quilt.color_ops import apply_photo_adjustments
from gracie_blue.ui.theme import StudioPalette, resolve_parent_palette

InteractionMode = Literal["crop", "focus_box", "focus_brush"]


def _pil_to_qpixmap(img: Image.Image) -> QPixmap:
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


class PhotoCropFocusCanvas(QWidget):
    """Interactive photo viewport supporting crop framing, focus box, and focus brush."""

    crop_changed = Signal(tuple)  # (nx, ny, nw, nh)
    focus_changed = Signal(object)  # FocusRegion

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(240, 260)
        self.setMouseTracking(True)
        self._palette: StudioPalette = resolve_parent_palette(parent)
        self._source_full_size: tuple[int, int] = (1, 1)
        self._preview_base: Image.Image | None = None
        self._display_pixmap: QPixmap | None = None
        self._adjustments = PhotoAdjustments()

        self._mode: InteractionMode = "crop"
        self._crop_norm: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
        self._fit_mode: PhotoFitMode = "crop"
        self._target_aspect: float | None = None

        self._focus_rect_src: tuple[float, float, float, float] | None = None
        self._focus_brush_src: list[tuple[float, float, float]] = []
        self._focus_weight: float = 4.0
        self._brush_radius_norm: float = 0.06

        self._img_rect = QRectF()
        self._drag_kind: str | None = None
        self._drag_start_pt = QPointF()
        self._drag_start_crop: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
        self._last_brush_pt: tuple[float, float] | None = None

    def set_studio_palette(self, pal: StudioPalette) -> None:
        self._palette = pal
        self.update()

    def interaction_mode(self) -> InteractionMode:
        return self._mode

    def set_interaction_mode(self, mode: InteractionMode) -> None:
        self._mode = mode
        if mode == "focus_brush":
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif mode == "focus_box":
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def set_framing(self, fit_mode: PhotoFitMode, target_aspect: float | None) -> None:
        self._fit_mode = fit_mode
        self._target_aspect = target_aspect
        self.update()

    def set_focus_weight(self, weight: float) -> None:
        self._focus_weight = max(1.0, min(8.0, float(weight)))
        if self._focus_rect_src is not None or self._focus_brush_src:
            self.focus_changed.emit(self.focus_region())
        self.update()

    def set_brush_radius_norm(self, radius: float) -> None:
        self._brush_radius_norm = max(0.015, min(0.25, float(radius)))

    def set_source_photo(self, source: Path | str | Image.Image | None) -> None:
        if source is None:
            self._preview_base = None
            self._display_pixmap = None
            self.update()
            return
        if isinstance(source, Image.Image):
            raw = source.convert("RGB")
        else:
            with Image.open(source) as im:
                raw = ImageOps.exif_transpose(im).convert("RGB")
        self._source_full_size = raw.size
        base = raw.copy()
        base.thumbnail((560, 560), Image.Resampling.BILINEAR)
        self._preview_base = base
        self._crop_norm = (0.0, 0.0, 1.0, 1.0)
        self._focus_rect_src = None
        self._focus_brush_src.clear()
        self._rebuild_pixmap()

    def set_adjustments(self, adjustments: PhotoAdjustments) -> None:
        self._adjustments = adjustments
        self._rebuild_pixmap()

    def _rebuild_pixmap(self) -> None:
        if self._preview_base is None:
            self._display_pixmap = None
            self.update()
            return
        tonal_only = PhotoAdjustments(
            crop_norm=None,
            brightness=self._adjustments.brightness,
            contrast=self._adjustments.contrast,
            saturation=self._adjustments.saturation,
            pre_smooth=self._adjustments.pre_smooth,
        )
        adjusted = apply_photo_adjustments(self._preview_base, tonal_only, max_smooth_dim=480)
        self._display_pixmap = _pil_to_qpixmap(adjusted)
        self.update()

    def crop_norm(self) -> tuple[float, float, float, float]:
        return self._crop_norm

    def set_crop_norm(self, x: float, y: float, w: float, h: float, *, emit: bool = False) -> None:
        nw = max(0.05, min(1.0, float(w)))
        nh = max(0.05, min(1.0, float(h)))
        nx = max(0.0, min(1.0 - nw, float(x)))
        ny = max(0.0, min(1.0 - nh, float(y)))
        self._crop_norm = (nx, ny, nw, nh)
        if emit:
            self.crop_changed.emit(self._crop_norm)
        self.update()

    def reset_crop(self) -> None:
        self.set_crop_norm(0.0, 0.0, 1.0, 1.0, emit=True)

    def set_focus_rect_norm(
        self,
        rect: tuple[float, float, float, float] | None,
        *,
        emit: bool = False,
    ) -> None:
        if rect is None:
            self._focus_rect_src = None
        else:
            rx, ry, rw, rh = (float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3]))
            rw = max(0.02, min(1.0, rw))
            rh = max(0.02, min(1.0, rh))
            rx = max(0.0, min(1.0 - rw, rx))
            ry = max(0.0, min(1.0 - rh, ry))
            self._focus_rect_src = (rx, ry, rw, rh)
        if emit:
            self.focus_changed.emit(self.focus_region())
        self.update()

    def add_focus_brush_point(
        self,
        u: float,
        v: float,
        radius: float | None = None,
        *,
        emit: bool = False,
    ) -> None:
        rad = self._brush_radius_norm if radius is None else float(radius)
        self._focus_brush_src.append(
            (max(0.0, min(1.0, float(u))), max(0.0, min(1.0, float(v))), max(0.01, min(0.5, rad)))
        )
        if emit:
            self.focus_changed.emit(self.focus_region())
        self.update()

    def clear_focus(self) -> None:
        self._focus_rect_src = None
        self._focus_brush_src.clear()
        self.focus_changed.emit(self.focus_region())
        self.update()

    def _effective_prepared_rect_src(self) -> tuple[float, float, float, float]:
        """Compute the final prepared-photo sub-rect in source [0, 1]^2 space."""
        cx, cy, cw, ch = self._crop_norm
        if self._fit_mode != "crop" or self._target_aspect is None or self._target_aspect <= 0:
            return (cx, cy, cw, ch)
        iw, ih = self._source_full_size
        crop_aspect = (cw * max(1, iw)) / max(1e-6, ch * max(1, ih))
        if abs(crop_aspect - self._target_aspect) <= 1e-3:
            return (cx, cy, cw, ch)
        if crop_aspect > self._target_aspect:
            new_cw = cw * (self._target_aspect / crop_aspect)
            new_cx = cx + (cw - new_cw) * 0.5
            return (new_cx, cy, new_cw, ch)
        new_ch = ch * (crop_aspect / self._target_aspect)
        new_cy = cy + (ch - new_ch) * 0.5
        return (cx, new_cy, cw, new_ch)

    def focus_region(self) -> FocusRegion:
        """Return FocusRegion mapped into prepared/cropped image [0, 1]^2 coordinates."""
        if self._focus_rect_src is None and not self._focus_brush_src:
            return FocusRegion(weight=self._focus_weight)

        ex, ey, ew, eh = self._effective_prepared_rect_src()
        mapped_rect: tuple[float, float, float, float] | None = None
        if self._focus_rect_src is not None:
            fx, fy, fw, fh = self._focus_rect_src
            ix0 = max(ex, fx)
            iy0 = max(ey, fy)
            ix1 = min(ex + ew, fx + fw)
            iy1 = min(ey + eh, fy + fh)
            if ix1 - ix0 > 1e-3 and iy1 - iy0 > 1e-3:
                mapped_rect = (
                    (ix0 - ex) / max(1e-6, ew),
                    (iy0 - ey) / max(1e-6, eh),
                    (ix1 - ix0) / max(1e-6, ew),
                    (iy1 - iy0) / max(1e-6, eh),
                )

        mapped_brush: list[tuple[float, float, float]] = []
        scale_r = 1.0 / max(1e-6, min(ew, eh))
        for bu, bv, br in self._focus_brush_src:
            if ex - br <= bu <= ex + ew + br and ey - br <= bv <= ey + eh + br:
                mapped_brush.append(
                    (
                        max(0.0, min(1.0, (bu - ex) / max(1e-6, ew))),
                        max(0.0, min(1.0, (bv - ey) / max(1e-6, eh))),
                        max(0.01, min(0.5, br * scale_r)),
                    )
                )

        return FocusRegion(
            rect_norm=mapped_rect,
            brush_points=tuple(mapped_brush),
            weight=self._focus_weight,
        )

    def _compute_image_rect(self) -> QRectF:
        if self._display_pixmap is None or self._display_pixmap.isNull():
            return QRectF()
        margin = 8.0
        avail_w = max(10.0, self.width() - 2 * margin)
        avail_h = max(10.0, self.height() - 2 * margin)
        pw = float(self._display_pixmap.width())
        ph = float(self._display_pixmap.height())
        scale = min(avail_w / max(1.0, pw), avail_h / max(1.0, ph))
        dw = pw * scale
        dh = ph * scale
        dx = (self.width() - dw) * 0.5
        dy = (self.height() - dh) * 0.5
        return QRectF(dx, dy, dw, dh)

    def _norm_rect_to_widget(self, rect_norm: tuple[float, float, float, float]) -> QRectF:
        nx, ny, nw, nh = rect_norm
        return QRectF(
            self._img_rect.left() + nx * self._img_rect.width(),
            self._img_rect.top() + ny * self._img_rect.height(),
            nw * self._img_rect.width(),
            nh * self._img_rect.height(),
        )

    def _widget_to_norm(self, pt: QPointF) -> tuple[float, float]:
        if self._img_rect.width() <= 1e-6 or self._img_rect.height() <= 1e-6:
            return (0.5, 0.5)
        u = (pt.x() - self._img_rect.left()) / self._img_rect.width()
        v = (pt.y() - self._img_rect.top()) / self._img_rect.height()
        return (max(0.0, min(1.0, u)), max(0.0, min(1.0, v)))

    def _crop_handles(self, crop_r: QRectF) -> dict[str, QRectF]:
        s = 8.0
        hs = s * 0.5
        left, top, right, bottom = crop_r.left(), crop_r.top(), crop_r.right(), crop_r.bottom()
        cx, cy = (left + right) * 0.5, (top + bottom) * 0.5
        pts = {
            "nw": (left, top),
            "n": (cx, top),
            "ne": (right, top),
            "e": (right, cy),
            "se": (right, bottom),
            "s": (cx, bottom),
            "sw": (left, bottom),
            "w": (left, cy),
        }
        return {k: QRectF(px - hs, py - hs, s, s) for k, (px, py) in pts.items()}

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(self._palette.canvas_surround))

        if self._display_pixmap is None or self._display_pixmap.isNull():
            painter.setPen(QColor(self._palette.text_secondary))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Load a photo to begin")
            return

        self._img_rect = self._compute_image_rect()
        painter.drawPixmap(self._img_rect.toRect(), self._display_pixmap)

        crop_r = self._norm_rect_to_widget(self._crop_norm)
        # Darken outside crop region
        veil = QColor(15, 23, 42, 130)
        ir = self._img_rect
        if crop_r.top() > ir.top():
            painter.fillRect(QRectF(ir.left(), ir.top(), ir.width(), crop_r.top() - ir.top()), veil)
        if crop_r.bottom() < ir.bottom():
            painter.fillRect(
                QRectF(ir.left(), crop_r.bottom(), ir.width(), ir.bottom() - crop_r.bottom()), veil
            )
        if crop_r.left() > ir.left():
            painter.fillRect(
                QRectF(ir.left(), crop_r.top(), crop_r.left() - ir.left(), crop_r.height()), veil
            )
        if crop_r.right() < ir.right():
            painter.fillRect(
                QRectF(crop_r.right(), crop_r.top(), ir.right() - crop_r.right(), crop_r.height()),
                veil,
            )

        # Draw focus brush strokes
        if self._focus_brush_src:
            gold = QColor(self._palette.gold_highlight)
            fill_gold = QColor(gold.red(), gold.green(), gold.blue(), 64)
            painter.setPen(QPen(gold, 1.5))
            painter.setBrush(QBrush(fill_gold))
            scale_px = min(ir.width(), ir.height())
            for bu, bv, br in self._focus_brush_src:
                cx = ir.left() + bu * ir.width()
                cy = ir.top() + bv * ir.height()
                rad_px = br * scale_px
                painter.drawEllipse(QPointF(cx, cy), rad_px, rad_px)

        # Draw focus box
        if self._focus_rect_src is not None:
            fr = self._norm_rect_to_widget(self._focus_rect_src)
            gold = QColor(self._palette.gold_highlight)
            painter.fillRect(fr, QColor(gold.red(), gold.green(), gold.blue(), 48))
            painter.setPen(QPen(gold, 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(fr)

        # Draw crop rectangle & rule-of-thirds when dragging crop
        accent = QColor(self._palette.accent)
        painter.setPen(QPen(QColor("#FFFFFF"), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(crop_r)
        painter.setPen(QPen(accent, 1.25, Qt.PenStyle.DashLine))
        painter.drawRect(crop_r)

        if self._drag_kind is not None and self._mode == "crop":
            painter.setPen(QPen(QColor(255, 255, 255, 130), 1.0))
            for frac in (1.0 / 3.0, 2.0 / 3.0):
                tx = crop_r.left() + crop_r.width() * frac
                ty = crop_r.top() + crop_r.height() * frac
                painter.drawLine(QPointF(tx, crop_r.top()), QPointF(tx, crop_r.bottom()))
                painter.drawLine(QPointF(crop_r.left(), ty), QPointF(crop_r.right(), ty))

        # Handles when in crop mode
        if self._mode == "crop":
            painter.setPen(QPen(accent, 1.0))
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            for hrect in self._crop_handles(crop_r).values():
                painter.drawRect(hrect)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._display_pixmap is None:
            return
        pos = event.position()
        if not self._img_rect.contains(pos) and self._mode != "crop":
            return
        u, v = self._widget_to_norm(pos)
        self._drag_start_pt = QPointF(u, v)

        if self._mode == "crop":
            crop_r = self._norm_rect_to_widget(self._crop_norm)
            self._drag_start_crop = self._crop_norm
            for hname, hrect in self._crop_handles(crop_r).items():
                if hrect.adjusted(-4, -4, 4, 4).contains(pos):
                    self._drag_kind = f"handle:{hname}"
                    return
            if crop_r.contains(pos):
                self._drag_kind = "move_crop"
            else:
                self._drag_kind = "new_crop"
        elif self._mode == "focus_box":
            self._drag_kind = "focus_box"
            self._focus_rect_src = (u, v, 0.02, 0.02)
            self.update()
        elif self._mode == "focus_brush":
            self._drag_kind = "focus_brush"
            self._last_brush_pt = (u, v)
            self.add_focus_brush_point(u, v, emit=True)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._display_pixmap is None:
            return
        pos = event.position()
        u, v = self._widget_to_norm(pos)

        if self._drag_kind is None:
            if self._mode == "crop":
                crop_r = self._norm_rect_to_widget(self._crop_norm)
                cursor = Qt.CursorShape.ArrowCursor
                for hname, hrect in self._crop_handles(crop_r).items():
                    if hrect.adjusted(-4, -4, 4, 4).contains(pos):
                        if hname in ("nw", "se"):
                            cursor = Qt.CursorShape.SizeFDiagCursor
                        elif hname in ("ne", "sw"):
                            cursor = Qt.CursorShape.SizeBDiagCursor
                        elif hname in ("n", "s"):
                            cursor = Qt.CursorShape.SizeVerCursor
                        else:
                            cursor = Qt.CursorShape.SizeHorCursor
                        break
                else:
                    if crop_r.contains(pos):
                        cursor = Qt.CursorShape.SizeAllCursor
                self.setCursor(cursor)
            return

        su, sv = self._drag_start_pt.x(), self._drag_start_pt.y()
        if self._drag_kind == "move_crop":
            cx, cy, cw, ch = self._drag_start_crop
            nx = max(0.0, min(1.0 - cw, cx + (u - su)))
            ny = max(0.0, min(1.0 - ch, cy + (v - sv)))
            self.set_crop_norm(nx, ny, cw, ch)
        elif self._drag_kind == "new_crop":
            x0, x1 = min(su, u), max(su, u)
            y0, y1 = min(sv, v), max(sv, v)
            self.set_crop_norm(x0, y0, max(0.05, x1 - x0), max(0.05, y1 - y0))
        elif self._drag_kind.startswith("handle:"):
            hname = self._drag_kind.split(":", 1)[1]
            cx, cy, cw, ch = self._drag_start_crop
            x0, y0, x1, y1 = cx, cy, cx + cw, cy + ch
            min_s = 0.05
            if "w" in hname:
                x0 = max(0.0, min(x1 - min_s, u))
            if "e" in hname:
                x1 = min(1.0, max(x0 + min_s, u))
            if "n" in hname:
                y0 = max(0.0, min(y1 - min_s, v))
            if "s" in hname:
                y1 = min(1.0, max(y0 + min_s, v))
            self.set_crop_norm(x0, y0, x1 - x0, y1 - y0)
        elif self._drag_kind == "focus_box":
            x0, x1 = min(su, u), max(su, u)
            y0, y1 = min(sv, v), max(sv, v)
            self._focus_rect_src = (x0, y0, max(0.02, x1 - x0), max(0.02, y1 - y0))
            self.update()
        elif self._drag_kind == "focus_brush":
            if self._last_brush_pt is None or (
                math.hypot(u - self._last_brush_pt[0], v - self._last_brush_pt[1])
                >= self._brush_radius_norm * 0.25
            ):
                self._last_brush_pt = (u, v)
                self.add_focus_brush_point(u, v, emit=False)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._drag_kind is None:
            return
        kind = self._drag_kind
        self._drag_kind = None
        self._last_brush_pt = None
        if kind == "move_crop" or kind == "new_crop" or kind.startswith("handle:"):
            self.crop_changed.emit(self._crop_norm)
        elif kind in ("focus_box", "focus_brush"):
            self.focus_changed.emit(self.focus_region())
        self.update()
