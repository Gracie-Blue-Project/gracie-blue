from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import QToolTip, QWidget

from gracie_blue.models import Fabric
from gracie_blue.ui.textures import color_to_grayscale, load_swatch_pixmap
from gracie_blue.ui.theme import get_studio_palette


class FabricColorMapCanvas(QWidget):
    """Interactive Hue × Value & Dark/Medium/Light Band Map for library fabrics."""

    selection_changed = Signal(list)  # list[int] fabric library IDs
    fabric_activated = Signal(int)  # fabric library ID
    zoom_changed = Signal(int)  # zoom percentage

    def __init__(self, *, dark_mode: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fabrics: list[Fabric] = []
        self._stash_yards: dict[int, float] = {}
        self._selected_ids: set[int] = set()
        self._layout_mode: str = "hue_value"  # "hue_value" | "value_columns"
        self._grayscale: bool = False
        self._zoom: float = 1.0
        self._dark_mode: bool = bool(dark_mode)
        self._swatch_rects: list[tuple[QRectF, Fabric]] = []
        self.setMouseTracking(True)
        self.setMinimumSize(360, 260)

    def set_dark_mode(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        self.update()

    def set_fabrics(
        self,
        fabrics: Sequence[Fabric],
        *,
        stash_yards: dict[int, float] | None = None,
        selected_ids: set[int] | None = None,
    ) -> None:
        self._fabrics = list(fabrics)
        if stash_yards is not None:
            self._stash_yards = dict(stash_yards)
        if selected_ids is not None:
            self._selected_ids = set(selected_ids)
        self.update()

    def set_selected_ids(self, selected_ids: set[int]) -> None:
        self._selected_ids = set(selected_ids)
        self.update()

    def set_layout_mode(self, mode: str) -> None:
        self._layout_mode = mode if mode in ("hue_value", "value_columns") else "hue_value"
        self.update()

    def layout_mode(self) -> str:
        return self._layout_mode

    def set_grayscale(self, enabled: bool) -> None:
        self._grayscale = bool(enabled)
        self.update()

    def zoom_percent(self) -> int:
        return round(self._zoom * 100.0)

    def zoom_in(self) -> None:
        self._zoom = min(2.4, round(self._zoom + 0.15, 2))
        self.zoom_changed.emit(self.zoom_percent())
        self.update()

    def zoom_out(self) -> None:
        self._zoom = max(0.6, round(self._zoom - 0.15, 2))
        self.zoom_changed.emit(self.zoom_percent())
        self.update()

    def fit_view(self) -> None:
        self._zoom = 1.0
        self.zoom_changed.emit(100)
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            elif event.angleDelta().y() < 0:
                self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)

    def _fabric_at_pos(self, pos: QPointF) -> Fabric | None:
        for rect, fab in reversed(self._swatch_rects):
            if rect.contains(pos):
                return fab
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        fab = self._fabric_at_pos(event.position())
        if fab is None:
            QToolTip.hideText()
            return
        val = fab.color_value if fab.color_value is not None else 50.0
        band = "Dark" if val < 35.0 else ("Light" if val >= 70.0 else "Medium")
        yds = (
            self._stash_yards.get(fab.source_library_id, 0.0)
            if fab.source_library_id is not None
            else 0.0
        )
        stash_txt = f" · Stash: {yds:.2f} yd" if yds > 1e-6 else ""
        QToolTip.showText(
            event.globalPosition().toPoint(),
            f"{fab.name} ({fab.color_hex})\n"
            f"Hue {fab.color_hue or 0:.0f}° · Value {val:.0f}% ({band}){stash_txt}",
            self,
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        fab = self._fabric_at_pos(event.position())
        if fab is None or fab.source_library_id is None:
            return
        fid = fab.source_library_id
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if ctrl:
            if fid in self._selected_ids:
                self._selected_ids.discard(fid)
            else:
                self._selected_ids.add(fid)
        else:
            self._selected_ids = {fid}
        self.update()
        self.selection_changed.emit(sorted(self._selected_ids))

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            fab = self._fabric_at_pos(event.position())
            if fab is not None and fab.source_library_id is not None:
                self.fabric_activated.emit(fab.source_library_id)

    def paintEvent(self, _event: QPaintEvent) -> None:
        pal = get_studio_palette("dark" if self._dark_mode else "light")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(pal.canvas_surround))

        self._swatch_rects.clear()
        w = max(200, self.width())
        h = max(160, self.height())

        if not self._fabrics:
            painter.setPen(QColor(pal.text_secondary))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No fabrics match the current filter.",
            )
            painter.end()
            return

        if self._layout_mode == "value_columns":
            self._paint_value_columns(painter, pal, w, h)
        else:
            self._paint_hue_value_map(painter, pal, w, h)

        painter.end()

    def _paint_hue_value_map(
        self,
        painter: QPainter,
        pal: object,
        w: int,
        h: int,
    ) -> None:
        pad_x = 18.0
        pad_top = 34.0
        pad_bot = 26.0
        neutral_w = max(56.0, min(92.0, (w - 2 * pad_x) * 0.14))
        gap = 12.0
        hue_x0 = pad_x + neutral_w + gap
        hue_w = max(80.0, w - hue_x0 - pad_x)
        plot_h = max(80.0, h - pad_top - pad_bot)

        # Background panels
        painter.setPen(QPen(QColor(pal.border), 1.0))  # type: ignore[attr-defined]
        painter.setBrush(QBrush(QColor(pal.surface_bg)))  # type: ignore[attr-defined]
        painter.drawRoundedRect(QRectF(pad_x, pad_top, neutral_w, plot_h), 6.0, 6.0)
        painter.drawRoundedRect(QRectF(hue_x0, pad_top, hue_w, plot_h), 6.0, 6.0)

        # Value band guide lines (35% Dark / 70% Light)
        painter.setPen(QPen(QColor(pal.border), 1.0, Qt.PenStyle.DashLine))  # type: ignore[attr-defined]
        for val_thresh in (35.0, 70.0):
            gy = pad_top + (1.0 - val_thresh / 100.0) * plot_h
            painter.drawLine(QPointF(pad_x, gy), QPointF(hue_x0 + hue_w, gy))

        header_font = QFont(self.font())
        header_font.setPointSize(max(8, header_font.pointSize() - 1))
        header_font.setBold(True)
        painter.setFont(header_font)
        painter.setPen(QColor(pal.text_secondary))  # type: ignore[attr-defined]
        painter.drawText(
            QRectF(pad_x, 6.0, neutral_w, 22.0),
            Qt.AlignmentFlag.AlignCenter,
            "Neutrals",
        )
        painter.drawText(
            QRectF(hue_x0, 6.0, hue_w, 22.0),
            Qt.AlignmentFlag.AlignCenter,
            "Hue Spectrum (Red → Yellow → Green → Blue → Violet)   ·   Top = Light, Bottom = Dark",
        )

        # Compute base tile size and de-overlap on a coarse virtual grid
        tile = max(18.0, min(42.0, 28.0 * self._zoom))
        half = tile * 0.5
        placed_centers: list[tuple[float, float]] = []

        ordered = sorted(
            self._fabrics,
            key=lambda f: (f.source_library_id not in self._selected_ids, f.name.lower()),
        )
        for fab in ordered:
            col = QColor(fab.color_hex)
            if not col.isValid():
                col = QColor("#CCCCCC")
            _, sat_f, _, _ = col.getHsvF()
            val_pct = max(0.0, min(100.0, float(fab.color_value or 50.0)))
            hue_deg = float(fab.color_hue or 0.0) % 360.0

            if sat_f < 0.12:
                cx_min = pad_x + half + 4.0
                cx_max = max(cx_min, pad_x + neutral_w - half - 4.0)
                tx = (cx_min + cx_max) * 0.5
            else:
                cx_min = hue_x0 + half + 4.0
                cx_max = max(cx_min, hue_x0 + hue_w - half - 4.0)
                tx = cx_min + (hue_deg / 360.0) * (cx_max - cx_min)

            cy_min = pad_top + half + 4.0
            cy_max = max(cy_min, pad_top + plot_h - half - 4.0)
            ty = cy_min + (1.0 - val_pct / 100.0) * (cy_max - cy_min)

            # Gentle spiral nudge if overlapping existing tile centers
            min_dist = tile * 0.72
            cx, cy = tx, ty
            for step in range(18):
                if all(
                    abs(cx - px) >= min_dist or abs(cy - py) >= min_dist
                    for px, py in placed_centers
                ):
                    break
                angle_slot = step % 8
                ring = (step // 8) + 1
                dx = (1 if angle_slot in (0, 1, 7) else (-1 if angle_slot in (3, 4, 5) else 0))
                dy = (1 if angle_slot in (1, 2, 3) else (-1 if angle_slot in (5, 6, 7) else 0))
                cx = max(cx_min, min(cx_max, tx + dx * ring * min_dist * 0.65))
                cy = max(cy_min, min(cy_max, ty + dy * ring * min_dist * 0.65))

            placed_centers.append((cx, cy))
            rect = QRectF(cx - half, cy - half, tile, tile)
            self._draw_swatch_tile(painter, pal, rect, fab)

    def _paint_value_columns(
        self,
        painter: QPainter,
        pal: object,
        w: int,
        h: int,
    ) -> None:
        pad = 14.0
        gap = 12.0
        col_w = max(80.0, (w - 2 * pad - 2 * gap) / 3.0)
        col_h = max(80.0, h - 2 * pad)

        darks: list[Fabric] = []
        mediums: list[Fabric] = []
        lights: list[Fabric] = []
        for fab in self._fabrics:
            v = float(fab.color_value if fab.color_value is not None else 50.0)
            if v < 35.0:
                darks.append(fab)
            elif v >= 70.0:
                lights.append(fab)
            else:
                mediums.append(fab)

        for bucket in (darks, mediums, lights):
            bucket.sort(key=lambda f: (float(f.color_hue or 0.0), -float(f.color_value or 50.0)))

        columns = (
            (f"Dark (0–35%)  [{len(darks)}]", darks),
            (f"Medium (35–70%)  [{len(mediums)}]", mediums),
            (f"Light (70–100%)  [{len(lights)}]", lights),
        )
        tile = max(24.0, min(58.0, 38.0 * self._zoom))
        tile_gap = 6.0

        header_font = QFont(self.font())
        header_font.setBold(True)

        for idx, (title, items) in enumerate(columns):
            x0 = pad + idx * (col_w + gap)
            col_rect = QRectF(x0, pad, col_w, col_h)
            painter.setPen(QPen(QColor(pal.border), 1.0))  # type: ignore[attr-defined]
            painter.setBrush(QBrush(QColor(pal.surface_bg)))  # type: ignore[attr-defined]
            painter.drawRoundedRect(col_rect, 6.0, 6.0)

            painter.setFont(header_font)
            painter.setPen(QColor(pal.text_primary))  # type: ignore[attr-defined]
            painter.drawText(
                QRectF(x0 + 8.0, pad + 6.0, col_w - 16.0, 22.0),
                Qt.AlignmentFlag.AlignCenter,
                title,
            )

            inner_x = x0 + 10.0
            inner_y = pad + 34.0
            inner_w = max(tile, col_w - 20.0)
            per_row = max(1, int((inner_w + tile_gap) // (tile + tile_gap)))
            for i, fab in enumerate(items):
                r = i // per_row
                c = i % per_row
                rx = inner_x + c * (tile + tile_gap)
                ry = inner_y + r * (tile + tile_gap)
                if ry + tile > pad + col_h - 6.0:
                    break
                self._draw_swatch_tile(painter, pal, QRectF(rx, ry, tile, tile), fab)

    def _draw_swatch_tile(
        self,
        painter: QPainter,
        pal: object,
        rect: QRectF,
        fab: Fabric,
    ) -> None:
        selected = fab.source_library_id is not None and fab.source_library_id in self._selected_ids
        clip = QPainterPath()
        clip.addRoundedRect(rect, 4.0, 4.0)
        painter.save()
        painter.setClipPath(clip)

        pm = load_swatch_pixmap(fab.thumb_path or fab.image_path, grayscale=self._grayscale)
        if pm is not None and not pm.isNull():
            painter.drawPixmap(rect.toRect(), pm)
        else:
            col = QColor(fab.color_hex)
            if not col.isValid():
                col = QColor("#CCCCCC")
            if self._grayscale:
                col = color_to_grayscale(col)
            painter.fillRect(rect, col)
        painter.restore()

        if selected:
            painter.setPen(QPen(QColor(pal.accent), 2.5))  # type: ignore[attr-defined]
        else:
            painter.setPen(QPen(QColor(pal.border_strong), 1.0))  # type: ignore[attr-defined]
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 4.0, 4.0)

        # Subtle stash indicator dot (top-right)
        yds = (
            self._stash_yards.get(fab.source_library_id, 0.0)
            if fab.source_library_id is not None
            else 0.0
        )
        if yds > 1e-6:
            painter.setPen(QPen(QColor("#FFFFFF"), 1.0))
            painter.setBrush(QBrush(QColor("#16A34A")))
            painter.drawEllipse(QPointF(rect.right() - 5.0, rect.top() + 5.0), 3.2, 3.2)

        # Subtle favorite star marker (top-left)
        if fab.is_favorite:
            cx, cy = rect.left() + 6.0, rect.top() + 6.0
            star = QPolygonF(
                [
                    QPointF(cx, cy - 3.5),
                    QPointF(cx + 1.1, cy - 1.0),
                    QPointF(cx + 3.6, cy - 1.0),
                    QPointF(cx + 1.6, cy + 0.8),
                    QPointF(cx + 2.3, cy + 3.4),
                    QPointF(cx, cy + 1.9),
                    QPointF(cx - 2.3, cy + 3.4),
                    QPointF(cx - 1.6, cy + 0.8),
                    QPointF(cx - 3.6, cy - 1.0),
                    QPointF(cx - 1.1, cy - 1.0),
                ]
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor("#F59E0B")))
            painter.drawPolygon(star)

        self._swatch_rects.append((rect, fab))
