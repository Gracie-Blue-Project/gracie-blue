from __future__ import annotations

import math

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
)
from PySide6.QtWidgets import (
    QWidget,
)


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
    """Interactive preview for square crop, scale ruler, 4-corner flatten & white-balance."""

    ruler_measured = Signal(float, float)  # pixel_distance, crop_width_px
    perspective_corners_selected = Signal(list)  # list[tuple[float, float]]
    white_balance_sampled = Signal(tuple)  # (r, g, b)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(220, 220)
        self._source_image: Image.Image | None = None
        self._display_pixmap: QPixmap | None = None
        self._crop_norm: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
        self._ruler_mode: bool = False
        self._perspective_mode: bool = False
        self._wb_mode: bool = False
        self._perspective_corners: list[QPointF] = []
        self._ruler_start_img: QPointF | None = None
        self._ruler_end_img: QPointF | None = None
        self._dragging_ruler: bool = False
        self._img_rect = QRectF()

    def set_source_image(self, img: Image.Image | None) -> None:
        self._source_image = img.convert("RGB") if img is not None else None
        self._display_pixmap = _pil_to_qpixmap(self._source_image) if self._source_image else None
        self._ruler_start_img = None
        self._ruler_end_img = None
        self._perspective_corners.clear()
        self.update()

    def set_crop_norm(self, x: float, y: float, w: float, h: float) -> None:
        self._crop_norm = (
            max(0.0, min(0.95, x)),
            max(0.0, min(0.95, y)),
            max(0.05, min(1.0, w)),
            max(0.05, min(1.0, h)),
        )
        self.update()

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

    def _sync_cursor(self) -> None:
        active = self._ruler_mode or self._perspective_mode or self._wb_mode
        self.setCursor(Qt.CursorShape.CrossCursor if active else Qt.CursorShape.ArrowCursor)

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
        if (
            self._source_image is None
            or self._img_rect.width() <= 0
            or self._img_rect.height() <= 0
        ):
            return None
        nx = (pos.x() - self._img_rect.left()) / self._img_rect.width()
        ny = (pos.y() - self._img_rect.top()) / self._img_rect.height()
        nx = max(0.0, min(1.0, nx))
        ny = max(0.0, min(1.0, ny))
        return QPointF(nx * self._source_image.width, ny * self._source_image.height)

    def _image_px_to_widget(self, pt: QPointF) -> QPointF:
        assert self._source_image is not None
        nx = pt.x() / max(1, self._source_image.width)
        ny = pt.y() / max(1, self._source_image.height)
        return QPointF(
            self._img_rect.left() + nx * self._img_rect.width(),
            self._img_rect.top() + ny * self._img_rect.height(),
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
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging_ruler:
            img_pt = self._widget_to_image_px(event.position())
            if img_pt is not None:
                self._ruler_end_img = img_pt
                self._emit_ruler_measurement()
                self.update()
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging_ruler and event.button() == Qt.MouseButton.LeftButton:
            self._dragging_ruler = False
            self._emit_ruler_measurement()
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

        pad = 6.0
        avail = QRectF(pad, pad, self.width() - 2 * pad, self.height() - 2 * pad)
        pix_w = float(self._display_pixmap.width())
        pix_h = float(self._display_pixmap.height())
        scale = min(avail.width() / max(1.0, pix_w), avail.height() / max(1.0, pix_h))
        dw, dh = pix_w * scale, pix_h * scale
        ox = avail.left() + (avail.width() - dw) / 2.0
        oy = avail.top() + (avail.height() - dh) / 2.0
        self._img_rect = QRectF(ox, oy, dw, dh)

        painter.drawPixmap(self._img_rect.toRect(), self._display_pixmap)

        # Crop box overlay
        nx, ny, nw, nh = self._crop_norm
        crop_rect = QRectF(ox + nx * dw, oy + ny * dh, nw * dw, nh * dh)
        painter.setPen(QPen(QColor("#2563EB"), 2.0, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(crop_rect)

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
    """Live 3x3 repeat preview so users can check tiling seams before importing."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(180, 180)
        self._tile_pixmap: QPixmap | None = None
        self._solid_hex: str = "#2B4C7E"

    def set_tile_image(self, img: Image.Image | None, *, solid_hex: str = "#CCCCCC") -> None:
        self._solid_hex = solid_hex
        self._tile_pixmap = _pil_to_qpixmap(img) if img is not None else None
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        side = min(self.width(), self.height()) - 8
        ox = (self.width() - side) // 2
        oy = (self.height() - side) // 2
        frame = QRectF(ox, oy, side, side)

        if self._tile_pixmap is None:
            col = QColor(self._solid_hex)
            if not col.isValid():
                col = QColor("#CCCCCC")
            painter.fillRect(frame, col)
        else:
            cell = side / 3.0
            for r in range(3):
                for c in range(3):
                    cell_rect = QRectF(ox + c * cell, oy + r * cell, cell, cell)
                    painter.drawPixmap(cell_rect.toRect(), self._tile_pixmap)
            # Subtle 3x3 guide hairlines
            painter.setPen(QPen(QColor(255, 255, 255, 110), 1.0, Qt.PenStyle.DotLine))
            for i in (1, 2):
                painter.drawLine(
                    QPointF(ox + i * cell, oy), QPointF(ox + i * cell, oy + side)
                )
                painter.drawLine(
                    QPointF(ox, oy + i * cell), QPointF(ox + side, oy + i * cell)
                )

        painter.setPen(QPen(QColor("#374151"), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(frame)
        painter.end()
