from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QWidget,
)

if TYPE_CHECKING:
    from gracie_blue.storage.ruler_detect import DetectedRuler


def _qimage_to_pil(qimg: QImage) -> Image.Image:
    converted = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = converted.width(), converted.height()
    ptr = converted.constBits()
    raw = bytes(ptr[: converted.sizeInBytes()])  # type: ignore[index]
    return Image.frombytes("RGBA", (w, h), raw).convert("RGB")


def _pil_to_qpixmap(img: Image.Image) -> QPixmap:
    rgba = img.convert("RGBA")
    w, h = rgba.size
    qimg = QImage(
        rgba.tobytes("raw", "RGBA"),
        w,
        h,
        w * 4,
        QImage.Format.Format_RGBA8888,
    ).copy()
    return QPixmap.fromImage(qimg)


class SwatchCropCalibratorWidget(QWidget):
    """Interactive preview for swatch crop, scale ruler, 4-corner flatten & white-balance."""

    crop_changed = Signal(tuple)  # (nx, ny, nw, nh)
    ruler_measured = Signal(float, float)  # pixel_distance, crop_width_px
    perspective_corners_selected = Signal(list)  # list[tuple[float, float]]
    white_balance_sampled = Signal(tuple)  # (r, g, b)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(220, 220)
        self.setMouseTracking(True)
        self._source_image: Image.Image | None = None
        self._display_pixmap: QPixmap | None = None
        self._crop_norm: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
        self._square_lock: bool = True
        self._detected_ruler: DetectedRuler | None = None
        self._ruler_mode: bool = False
        self._perspective_mode: bool = False
        self._wb_mode: bool = False
        self._perspective_corners: list[QPointF] = []
        self._ruler_start_img: QPointF | None = None
        self._ruler_end_img: QPointF | None = None
        self._dragging_ruler: bool = False
        self._drag_mode: str | None = None
        self._drag_start_img: QPointF | None = None
        self._drag_start_px_box: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
        self._img_rect = QRectF()

    def set_source_image(self, img: Image.Image | None) -> None:
        self._source_image = img.convert("RGB") if img is not None else None
        self._display_pixmap = _pil_to_qpixmap(self._source_image) if self._source_image else None
        self._ruler_start_img = None
        self._ruler_end_img = None
        self._detected_ruler = None
        self._perspective_corners.clear()
        self._drag_mode = None
        self.update()

    def crop_norm(self) -> tuple[float, float, float, float]:
        return self._crop_norm

    def set_square_lock(self, locked: bool) -> None:
        self._square_lock = bool(locked)
        self.update()

    def set_detected_ruler(self, ruler: DetectedRuler | None) -> None:
        self._detected_ruler = ruler
        self.update()

    def ruler_segment_px(self) -> tuple[tuple[float, float], tuple[float, float]] | None:
        if self._ruler_start_img is None or self._ruler_end_img is None:
            return None
        return (
            (self._ruler_start_img.x(), self._ruler_start_img.y()),
            (self._ruler_end_img.x(), self._ruler_end_img.y()),
        )

    def set_crop_norm(self, x: float, y: float, w: float, h: float) -> None:
        nw = max(0.05, min(1.0, float(w)))
        nh = max(0.05, min(1.0, float(h)))
        nx = max(0.0, min(1.0 - nw, float(x)))
        ny = max(0.0, min(1.0 - nh, float(y)))
        self._crop_norm = (nx, ny, nw, nh)
        self.update()

    def _compute_img_rect(self) -> QRectF:
        if self._display_pixmap is None:
            return QRectF()
        pad = 6.0
        avail = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)
        pix_w = float(self._display_pixmap.width())
        pix_h = float(self._display_pixmap.height())
        scale = min(avail.width() / max(1.0, pix_w), avail.height() / max(1.0, pix_h))
        dw, dh = pix_w * scale, pix_h * scale
        ox = avail.left() + (avail.width() - dw) / 2.0
        oy = avail.top() + (avail.height() - dh) / 2.0
        return QRectF(ox, oy, dw, dh)

    def _crop_rect_widget(self, img_rect: QRectF | None = None) -> QRectF:
        ir = img_rect if img_rect is not None else self._img_rect
        if ir.isNull() or ir.width() <= 0 or ir.height() <= 0:
            ir = self._compute_img_rect()
        nx, ny, nw, nh = self._crop_norm
        return QRectF(
            ir.left() + nx * ir.width(),
            ir.top() + ny * ir.height(),
            nw * ir.width(),
            nh * ir.height(),
        )

    def _hit_test_crop_handle(self, pos: QPointF) -> str | None:
        if self._source_image is None:
            return None
        cr = self._crop_rect_widget()
        if cr.isNull():
            return None
        tol = 9.0
        cx, cy = cr.center().x(), cr.center().y()
        handles = (
            ("tl", cr.topLeft()),
            ("tr", cr.topRight()),
            ("bl", cr.bottomLeft()),
            ("br", cr.bottomRight()),
            ("t", QPointF(cx, cr.top())),
            ("b", QPointF(cx, cr.bottom())),
            ("l", QPointF(cr.left(), cy)),
            ("r", QPointF(cr.right(), cy)),
        )
        for name, hpt in handles:
            if abs(pos.x() - hpt.x()) <= tol and abs(pos.y() - hpt.y()) <= tol:
                return name
        if cr.contains(pos):
            return "move"
        return None

    @staticmethod
    def _cursor_for_handle(handle: str | None) -> Qt.CursorShape:
        if handle in ("tl", "br"):
            return Qt.CursorShape.SizeFDiagCursor
        if handle in ("tr", "bl"):
            return Qt.CursorShape.SizeBDiagCursor
        if handle in ("l", "r"):
            return Qt.CursorShape.SizeHorCursor
        if handle in ("t", "b"):
            return Qt.CursorShape.SizeVerCursor
        if handle == "move":
            return Qt.CursorShape.SizeAllCursor
        return Qt.CursorShape.ArrowCursor

    def set_ruler_mode(self, enabled: bool) -> None:
        self._ruler_mode = enabled
        if enabled:
            self._perspective_mode = False
            self._wb_mode = False
        self._sync_cursor()
        self.update()

    def set_perspective_mode(self, enabled: bool) -> None:
        self._perspective_mode = enabled
        self._perspective_corners.clear()
        if enabled:
            self._ruler_mode = False
            self._wb_mode = False
        self._sync_cursor()
        self.update()

    def set_white_balance_mode(self, enabled: bool) -> None:
        self._wb_mode = enabled
        if enabled:
            self._ruler_mode = False
            self._perspective_mode = False
        self._sync_cursor()
        self.update()

    def _sync_cursor(self, hover_pos: QPointF | None = None) -> None:
        active = self._ruler_mode or self._perspective_mode or self._wb_mode
        if active:
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
        if hover_pos is not None:
            handle = self._hit_test_crop_handle(hover_pos)
            self.setCursor(self._cursor_for_handle(handle))
            return
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def set_ruler_segment_px(
        self,
        p0: tuple[float, float],
        p1: tuple[float, float],
    ) -> None:
        """Programmatically set a ruler calibration segment in source image pixels."""
        self._ruler_start_img = QPointF(p0[0], p0[1])
        self._ruler_end_img = QPointF(p1[0], p1[1])
        self._emit_ruler_measurement()
        self.update()

    def _emit_ruler_measurement(self) -> None:
        if (
            self._source_image is None
            or self._ruler_start_img is None
            or self._ruler_end_img is None
        ):
            return
        dx = self._ruler_end_img.x() - self._ruler_start_img.x()
        dy = self._ruler_end_img.y() - self._ruler_start_img.y()
        dist_px = math.hypot(dx, dy)
        crop_w_px = self._crop_norm[2] * self._source_image.width
        if dist_px > 2.0 and crop_w_px > 1.0:
            self.ruler_measured.emit(dist_px, crop_w_px)

    def _widget_to_image_px(self, pos: QPointF) -> QPointF | None:
        ir = self._img_rect if not self._img_rect.isNull() else self._compute_img_rect()
        if self._source_image is None or ir.width() <= 0 or ir.height() <= 0:
            return None
        self._img_rect = ir
        nx = (pos.x() - ir.left()) / ir.width()
        ny = (pos.y() - ir.top()) / ir.height()
        nx = max(0.0, min(1.0, nx))
        ny = max(0.0, min(1.0, ny))
        return QPointF(nx * self._source_image.width, ny * self._source_image.height)

    def _image_px_to_widget(self, pt: QPointF) -> QPointF:
        assert self._source_image is not None
        ir = self._img_rect if not self._img_rect.isNull() else self._compute_img_rect()
        nx = pt.x() / max(1, self._source_image.width)
        ny = pt.y() / max(1, self._source_image.height)
        return QPointF(
            ir.left() + nx * ir.width(),
            ir.top() + ny * ir.height(),
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            img_pt = self._widget_to_image_px(event.position())
            if self._wb_mode and img_pt is not None and self._source_image is not None:
                px_x = max(0, min(self._source_image.width - 1, int(img_pt.x())))
                px_y = max(0, min(self._source_image.height - 1, int(img_pt.y())))
                rgb = self._source_image.getpixel((px_x, px_y))
                assert isinstance(rgb, tuple)
                self.white_balance_sampled.emit((int(rgb[0]), int(rgb[1]), int(rgb[2])))
                event.accept()
                return
            if self._perspective_mode and img_pt is not None:
                self._perspective_corners.append(img_pt)
                self.update()
                if len(self._perspective_corners) == 4:
                    pts = [(p.x(), p.y()) for p in self._perspective_corners]
                    self._perspective_corners.clear()
                    self.perspective_corners_selected.emit(pts)
                event.accept()
                return
            if self._ruler_mode and img_pt is not None:
                self._ruler_start_img = img_pt
                self._ruler_end_img = img_pt
                self._dragging_ruler = True
                self.update()
                event.accept()
                return
            if self._source_image is not None and img_pt is not None:
                handle = self._hit_test_crop_handle(event.position())
                if handle is not None:
                    w, h = float(self._source_image.width), float(self._source_image.height)
                    nx, ny, nw, nh = self._crop_norm
                    self._drag_mode = handle
                    self._drag_start_img = img_pt
                    self._drag_start_px_box = (nx * w, ny * h, (nx + nw) * w, (ny + nh) * h)
                    self.setCursor(self._cursor_for_handle(handle))
                    event.accept()
                    return
        super().mousePressEvent(event)

    def _apply_crop_drag(self, cur_px: QPointF) -> None:
        if self._source_image is None or self._drag_mode is None or self._drag_start_img is None:
            return
        img_w = float(self._source_image.width)
        img_h = float(self._source_image.height)
        min_px = max(8.0, min(img_w, img_h) * 0.05)
        x0, y0, x1, y1 = self._drag_start_px_box
        mode = self._drag_mode

        if mode == "move":
            dx = cur_px.x() - self._drag_start_img.x()
            dy = cur_px.y() - self._drag_start_img.y()
            bw = x1 - x0
            bh = y1 - y0
            nx0 = max(0.0, min(img_w - bw, x0 + dx))
            ny0 = max(0.0, min(img_h - bh, y0 + dy))
            nx1, ny1 = nx0 + bw, ny0 + bh
        elif not self._square_lock:
            nx0, ny0, nx1, ny1 = x0, y0, x1, y1
            if "l" in mode:
                nx0 = max(0.0, min(x1 - min_px, cur_px.x()))
            if "r" in mode:
                nx1 = min(img_w, max(x0 + min_px, cur_px.x()))
            if "t" in mode:
                ny0 = max(0.0, min(y1 - min_px, cur_px.y()))
            if "b" in mode:
                ny1 = min(img_h, max(y0 + min_px, cur_px.y()))
        else:
            # Square-locked resize anchored cleanly to opposite corner or opposite edge
            if mode in ("tl", "tr", "bl", "br"):
                ax = x1 if "l" in mode else x0
                ay = y1 if "t" in mode else y0
                avail_x = ax if "l" in mode else (img_w - ax)
                avail_y = ay if "t" in mode else (img_h - ay)
                max_side = max(min_px, min(avail_x, avail_y))
                req = max(abs(cur_px.x() - ax), abs(cur_px.y() - ay))
                side = max(min_px, min(max_side, req))
                nx0 = ax - side if "l" in mode else ax
                nx1 = ax if "l" in mode else ax + side
                ny0 = ay - side if "t" in mode else ay
                ny1 = ay if "t" in mode else ay + side
            elif mode in ("l", "r"):
                ax = x1 if mode == "l" else x0
                cy = (y0 + y1) * 0.5
                avail_x = ax if mode == "l" else (img_w - ax)
                max_side = max(min_px, min(avail_x, img_h))
                side = max(min_px, min(max_side, abs(cur_px.x() - ax)))
                nx0 = ax - side if mode == "l" else ax
                nx1 = ax if mode == "l" else ax + side
                ny0 = max(0.0, min(img_h - side, cy - side * 0.5))
                ny1 = ny0 + side
            else:  # "t" or "b"
                ay = y1 if mode == "t" else y0
                cx = (x0 + x1) * 0.5
                avail_y = ay if mode == "t" else (img_h - ay)
                max_side = max(min_px, min(avail_y, img_w))
                side = max(min_px, min(max_side, abs(cur_px.y() - ay)))
                ny0 = ay - side if mode == "t" else ay
                ny1 = ay if mode == "t" else ay + side
                nx0 = max(0.0, min(img_w - side, cx - side * 0.5))
                nx1 = nx0 + side

        self._crop_norm = (
            nx0 / img_w,
            ny0 / img_h,
            max(0.05, (nx1 - nx0) / img_w),
            max(0.05, (ny1 - ny0) / img_h),
        )
        self.update()
        self.crop_changed.emit(self._crop_norm)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging_ruler:
            img_pt = self._widget_to_image_px(event.position())
            if img_pt is not None:
                self._ruler_end_img = img_pt
                self._emit_ruler_measurement()
                self.update()
                event.accept()
                return
        if self._drag_mode is not None:
            img_pt = self._widget_to_image_px(event.position())
            if img_pt is not None:
                self._apply_crop_drag(img_pt)
                event.accept()
                return
        self._sync_cursor(event.position())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging_ruler and event.button() == Qt.MouseButton.LeftButton:
            self._dragging_ruler = False
            self._emit_ruler_measurement()
            self.update()
            event.accept()
            return
        if self._drag_mode is not None and event.button() == Qt.MouseButton.LeftButton:
            self._drag_mode = None
            self._drag_start_img = None
            self._sync_cursor(event.position())
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        win_bg = self.palette().window().color()
        is_dark = win_bg.lightness() < 128
        bg_col = QColor("#262930") if is_dark else QColor("#E5E7EB")
        fg_col = QColor("#9CA3AF") if is_dark else QColor("#6B7280")
        painter.fillRect(self.rect(), bg_col)

        if self._display_pixmap is None or self._source_image is None:
            painter.setPen(fg_col)
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Choose a swatch image\n(or leave blank for solid)",
            )
            painter.end()
            return

        self._img_rect = self._compute_img_rect()
        ox, oy = self._img_rect.left(), self._img_rect.top()
        dw, dh = self._img_rect.width(), self._img_rect.height()
        painter.drawPixmap(self._img_rect.toRect(), self._display_pixmap)

        crop_rect = self._crop_rect_widget(self._img_rect)

        # Dim areas outside the active crop box
        mask_col = QColor(0, 0, 0, 105)
        painter.fillRect(QRectF(ox, oy, dw, max(0.0, crop_rect.top() - oy)), mask_col)
        painter.fillRect(
            QRectF(
                ox,
                crop_rect.bottom(),
                dw,
                max(0.0, self._img_rect.bottom() - crop_rect.bottom()),
            ),
            mask_col,
        )
        painter.fillRect(
            QRectF(ox, crop_rect.top(), max(0.0, crop_rect.left() - ox), crop_rect.height()),
            mask_col,
        )
        painter.fillRect(
            QRectF(
                crop_rect.right(),
                crop_rect.top(),
                max(0.0, self._img_rect.right() - crop_rect.right()),
                crop_rect.height(),
            ),
            mask_col,
        )

        # Auto-detected ruler overlay (amber strip + green major tick marks)
        if self._detected_ruler is not None:
            rx, ry, rw, rh = self._detected_ruler.ruler_box_norm
            r_rect = QRectF(ox + rx * dw, oy + ry * dh, rw * dw, rh * dh)
            painter.fillRect(r_rect, QColor(245, 158, 11, 55))
            painter.setPen(QPen(QColor("#F59E0B"), 1.5))
            painter.drawRect(r_rect)
            painter.setPen(QPen(QColor("#10B981"), 2.0))
            for t_px in self._detected_ruler.tick_positions_px:
                if self._detected_ruler.edge in ("top", "bottom"):
                    wx = ox + (t_px / max(1, self._source_image.width)) * dw
                    y_edge = (
                        r_rect.bottom()
                        if self._detected_ruler.edge == "top"
                        else r_rect.top()
                    )
                    y_in = y_edge - 8.0 if self._detected_ruler.edge == "top" else y_edge + 8.0
                    painter.drawLine(QPointF(wx, y_edge), QPointF(wx, y_in))
                else:
                    wy = oy + (t_px / max(1, self._source_image.height)) * dh
                    x_edge = (
                        r_rect.right()
                        if self._detected_ruler.edge == "left"
                        else r_rect.left()
                    )
                    x_in = x_edge - 8.0 if self._detected_ruler.edge == "left" else x_edge + 8.0
                    painter.drawLine(QPointF(x_edge, wy), QPointF(x_in, wy))

        # Crop box border, subtle 2x2 guides, and 8 corner/edge handles
        painter.setPen(QPen(QColor(255, 255, 255, 95), 1.0, Qt.PenStyle.DotLine))
        painter.drawLine(
            QPointF(crop_rect.center().x(), crop_rect.top()),
            QPointF(crop_rect.center().x(), crop_rect.bottom()),
        )
        painter.drawLine(
            QPointF(crop_rect.left(), crop_rect.center().y()),
            QPointF(crop_rect.right(), crop_rect.center().y()),
        )
        painter.setPen(QPen(QColor("#2563EB"), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(crop_rect)

        painter.setPen(QPen(QColor("#2563EB"), 1.2))
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        cx, cy = crop_rect.center().x(), crop_rect.center().y()
        for pt in (
            crop_rect.topLeft(),
            crop_rect.topRight(),
            crop_rect.bottomLeft(),
            crop_rect.bottomRight(),
            QPointF(cx, crop_rect.top()),
            QPointF(cx, crop_rect.bottom()),
            QPointF(crop_rect.left(), cy),
            QPointF(crop_rect.right(), cy),
        ):
            painter.drawRect(QRectF(pt.x() - 3.0, pt.y() - 3.0, 6.0, 6.0))

        # Pixel size pill
        _, _, nw, nh = self._crop_norm
        crop_pw = round(nw * self._source_image.width)
        crop_ph = round(nh * self._source_image.height)
        pill_rect = QRectF(crop_rect.left() + 4.0, crop_rect.bottom() - 20.0, 82.0, 16.0)
        if crop_rect.width() >= 90 and crop_rect.height() >= 28:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(17, 24, 39, 175)))
            painter.drawRoundedRect(pill_rect, 3.0, 3.0)
            painter.setPen(QColor("#F9FAFB"))
            fnt = painter.font()
            fnt.setPointSize(max(7, fnt.pointSize() - 2))
            painter.setFont(fnt)
            painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, f"{crop_pw}×{crop_ph} px")

        # Calibration ruler segment
        if self._ruler_start_img is not None and self._ruler_end_img is not None:
            w0 = self._image_px_to_widget(self._ruler_start_img)
            w1 = self._image_px_to_widget(self._ruler_end_img)
            painter.setPen(QPen(QColor("#EF4444"), 2.5))
            painter.drawLine(w0, w1)
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            painter.drawEllipse(w0, 4.0, 4.0)
            painter.drawEllipse(w1, 4.0, 4.0)

        # 4-corner perspective markers
        if self._perspective_corners:
            painter.setPen(QPen(QColor("#10B981"), 2.0))
            painter.setBrush(QBrush(QColor("#FFFFFF")))
            w_pts = [self._image_px_to_widget(pt) for pt in self._perspective_corners]
            for i in range(len(w_pts) - 1):
                painter.drawLine(w_pts[i], w_pts[i + 1])
            for pt in w_pts:
                painter.drawEllipse(pt, 5.0, 5.0)

        painter.end()


class SwatchTilePreviewWidget(QWidget):
    """Live 3x3 (or 1x1) repeat preview with zoom controls so users can inspect weave & seams."""

    zoom_changed = Signal(int)  # percent (50..300)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(180, 180)
        self._tile_pixmap: QPixmap | None = None
        self._solid_hex: str = "#2B4C7E"
        self._repeat_count: int = 3
        self._zoom: float = 1.0

    def set_repeat_count(self, count: int) -> None:
        self._repeat_count = 1 if int(count) <= 1 else 3
        self.update()

    def set_tile_image(self, img: Image.Image | None, *, solid_hex: str = "#CCCCCC") -> None:
        self._solid_hex = solid_hex
        self._tile_pixmap = _pil_to_qpixmap(img) if img is not None else None
        self.update()

    def zoom(self) -> float:
        return self._zoom

    def zoom_percent(self) -> int:
        return round(self._zoom * 100.0)

    def set_zoom(self, factor: float) -> None:
        clamped = max(0.5, min(3.0, round(float(factor), 2)))
        if abs(clamped - self._zoom) < 1e-4:
            return
        self._zoom = clamped
        self.zoom_changed.emit(self.zoom_percent())
        self.update()

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom + 0.25)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom - 0.25)

    def reset_zoom(self) -> None:
        self.set_zoom(1.0)

    def wheelEvent(self, event: QWheelEvent) -> None:
        dy = event.angleDelta().y()
        if dy != 0:
            self.set_zoom(self._zoom + (0.15 if dy > 0 else -0.15))
            event.accept()
            return
        super().wheelEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        max_w = max(40.0, float(self.width() - 8))
        max_h = max(40.0, float(self.height() - 8))
        if self._tile_pixmap is not None and not self._tile_pixmap.isNull():
            ar = self._tile_pixmap.width() / max(1.0, float(self._tile_pixmap.height()))
            if max_w / max_h >= ar:
                fh = max_h
                fw = fh * ar
            else:
                fw = max_w
                fh = fw / max(0.1, ar)
        else:
            fw = fh = min(max_w, max_h)
        ox = (self.width() - fw) * 0.5
        oy = (self.height() - fh) * 0.5
        frame = QRectF(ox, oy, fw, fh)

        if self._tile_pixmap is None:
            col = QColor(self._solid_hex)
            if not col.isValid():
                col = QColor("#CCCCCC")
            painter.fillRect(frame, col)
        else:
            n = self._repeat_count
            cw = max(6.0, (fw / float(n)) * self._zoom)
            ch = max(6.0, (fh / float(n)) * self._zoom)
            cx = ox + fw * 0.5
            cy = oy + fh * 0.5
            half_cols = int(math.ceil((fw * 0.5) / cw)) + 1
            half_rows = int(math.ceil((fh * 0.5) / ch)) + 1
            start_x = cx - (cw * (n * 0.5))
            start_y = cy - (ch * (n * 0.5))
            min_c = -half_cols
            max_c = n + half_cols
            min_r = -half_rows
            max_r = n + half_rows
            painter.save()
            painter.setClipRect(frame)
            for r in range(min_r, max_r):
                ry = start_y + r * ch
                if ry > frame.bottom() or ry + ch < frame.top():
                    continue
                for c in range(min_c, max_c):
                    rx = start_x + c * cw
                    if rx > frame.right() or rx + cw < frame.left():
                        continue
                    painter.drawPixmap(QRectF(rx, ry, cw, ch).toRect(), self._tile_pixmap)
            if n > 1:
                painter.setPen(QPen(QColor(255, 255, 255, 110), 1.0, Qt.PenStyle.DotLine))
                for c in range(min_c, max_c + 1):
                    gx = start_x + c * cw
                    if frame.left() < gx < frame.right():
                        painter.drawLine(QPointF(gx, oy), QPointF(gx, oy + fh))
                for r in range(min_r, max_r + 1):
                    gy = start_y + r * ch
                    if frame.top() < gy < frame.bottom():
                        painter.drawLine(QPointF(ox, gy), QPointF(ox + fw, gy))
            painter.restore()

        painter.setPen(QPen(QColor("#374151"), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(frame)
        painter.end()
