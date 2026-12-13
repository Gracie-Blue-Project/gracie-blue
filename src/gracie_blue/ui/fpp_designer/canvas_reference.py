from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QPainter,
    QPixmap,
    QTransform,
)

from gracie_blue.ui.textures import load_swatch_pixmap


class FPPReferenceMixin:
    """Reference photo loading, transform, and cropping for FPP canvas."""

    @property
    def has_reference_photo(self) -> bool:
        return self._ref_pixmap is not None and not self._ref_pixmap.isNull()

    @property
    def reference_photo_locked(self) -> bool:
        return self._ref_locked

    @property
    def reference_cropped_pixmap(self) -> QPixmap | None:
        return self._ref_cropped_pixmap

    @property
    def reference_photo_visible(self) -> bool:
        return self._ref_visible

    def set_reference_photo_visible(self, visible: bool) -> None:
        self._ref_visible = bool(visible)
        self.rebuild()
        self.ref_transform_changed.emit()

    def toggle_reference_photo_visible(self) -> bool:
        self._ref_visible = not self._ref_visible
        self.rebuild()
        self.ref_transform_changed.emit()
        return self._ref_visible

    def load_reference_image(self, path: str, *, opacity: float | None = None) -> bool:
        """Load an unmodified reference photo (original size & aspect ratio) for positioning."""
        if not path:
            self.clear_reference_image()
            return False
        pix = load_swatch_pixmap(path)
        if pix is None or pix.isNull():
            return False
        self._ref_image_path = path
        self._ref_pixmap = pix
        self._ref_cropped_pixmap = None
        self._ref_locked = False
        self._ref_offset_x = 0.0
        self._ref_offset_y = 0.0
        self._ref_scale = 1.0
        self._ref_rotation_deg = 0.0
        self._ref_flip_h = False
        self._ref_visible = True
        if opacity is not None:
            self._ref_opacity = max(0.05, min(1.0, float(opacity)))
        self.rebuild()
        self.ref_transform_changed.emit()
        return True

    def clear_reference_image(self) -> None:
        self._ref_image_path = ""
        self._ref_pixmap = None
        self._ref_cropped_pixmap = None
        self._ref_locked = False
        self._ref_visible = False
        self._ref_handles.clear()
        self._ref_drag_mode = None
        self.rebuild()
        self.ref_transform_changed.emit()

    def set_reference_image(
        self, path: str, *, opacity: float | None = None, visible: bool | None = None
    ) -> None:
        """Backward-compatible helper to load or update reference image opacity/visibility."""
        if path != self._ref_image_path:
            if path:
                self.load_reference_image(path, opacity=opacity)
            else:
                self.clear_reference_image()
            return
        if opacity is not None:
            self._ref_opacity = max(0.05, min(1.0, float(opacity)))
        if visible is not None:
            self._ref_visible = bool(visible)
        self.rebuild()

    def set_reference_transform(
        self,
        *,
        offset_x: float | None = None,
        offset_y: float | None = None,
        scale: float | None = None,
        rotation_deg: float | None = None,
        flip_h: bool | None = None,
    ) -> None:
        if offset_x is not None:
            self._ref_offset_x = float(offset_x)
        if offset_y is not None:
            self._ref_offset_y = float(offset_y)
        if scale is not None:
            self._ref_scale = max(0.05, min(6.0, float(scale)))
        if rotation_deg is not None:
            rot = float(rotation_deg)
            while rot > 180.0:
                rot -= 360.0
            while rot < -180.0:
                rot += 360.0
            self._ref_rotation_deg = rot
        if flip_h is not None:
            self._ref_flip_h = bool(flip_h)
        if self._ref_locked:
            self._ref_cropped_pixmap = self._render_cropped_reference()
        self.rebuild()
        self.ref_transform_changed.emit()

    def fit_reference_photo_to_canvas(self) -> None:
        """Proportionally scale photo to fit inside the FPP frame without distorting aspect."""
        if not self.has_reference_photo or self._ref_pixmap is None:
            return
        rect = self._canvas_rect()
        pw = max(1.0, float(self._ref_pixmap.width()))
        ph = max(1.0, float(self._ref_pixmap.height()))
        fit_scale = min(rect.width() / pw, rect.height() / ph)
        self.set_reference_transform(offset_x=0.0, offset_y=0.0, scale=fit_scale, rotation_deg=0.0)

    def reset_reference_photo_transform(self) -> None:
        """Reset photo to exact unmodified native 100% scale, centered, zero rotation."""
        self.set_reference_transform(
            offset_x=0.0, offset_y=0.0, scale=1.0, rotation_deg=0.0, flip_h=False
        )

    def _reference_photo_transform(self, target_rect: QRectF) -> QTransform:
        """Build QTransform mapping native pixmap pixels into scene coordinates."""
        assert self._ref_pixmap is not None
        cx = target_rect.center().x() + self._ref_offset_x
        cy = target_rect.center().y() + self._ref_offset_y
        hw = self._ref_pixmap.width() * 0.5
        hh = self._ref_pixmap.height() * 0.5
        sx = -self._ref_scale if self._ref_flip_h else self._ref_scale
        sy = self._ref_scale
        t = QTransform()
        t.translate(cx, cy)
        t.rotate(self._ref_rotation_deg)
        t.scale(sx, sy)
        t.translate(-hw, -hh)
        return t

    def _render_cropped_reference(self) -> QPixmap | None:
        """Bake the currently transformed photo cropped cleanly to the FPP pattern rectangle."""
        if not self.has_reference_photo or self._ref_pixmap is None:
            return None
        rect = self._canvas_rect()
        hi_scale = 2.0
        out_w = max(1, round(rect.width() * hi_scale))
        out_h = max(1, round(rect.height() * hi_scale))
        cropped = QPixmap(out_w, out_h)
        cropped.fill(Qt.GlobalColor.transparent)
        painter = QPainter(cropped)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        local_tx = QTransform()
        local_tx.scale(hi_scale, hi_scale)
        local_tx.translate(-rect.left(), -rect.top())
        full_tx = self._reference_photo_transform(rect) * local_tx
        painter.setTransform(full_tx)
        painter.drawPixmap(0, 0, self._ref_pixmap)
        painter.end()
        return cropped

    def lock_and_crop_reference_photo(self) -> bool:
        """Commit the photo's position/transform and crop it cleanly to the FPP pattern frame."""
        if not self.has_reference_photo:
            return False
        self._ref_cropped_pixmap = self._render_cropped_reference()
        self._ref_locked = True
        self._ref_drag_mode = None
        self.rebuild()
        self.ref_transform_changed.emit()
        return self._ref_cropped_pixmap is not None

    def unlock_reference_photo(self) -> None:
        """Return to non-destructive free positioning of the original uncropped photo."""
        if not self.has_reference_photo:
            return
        self._ref_locked = False
        self._ref_cropped_pixmap = None
        self.rebuild()
        self.ref_transform_changed.emit()
