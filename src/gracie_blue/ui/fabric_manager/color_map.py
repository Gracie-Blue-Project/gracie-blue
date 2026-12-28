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
    QPixmap,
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
        self._fabrics_version: int = 0
        self._layout_cache_key: tuple[object, ...] | None = None
        self._cached_tiles: list[tuple[QRectF, Fabric]] = []
        self._cached_value_headers: list[tuple[QRectF, QRectF, str]] = []
        self._scaled_tile_cache: dict[tuple[str, int, bool], QPixmap] = {}
        self._drag_origin: QPointF | None = None
        self._drag_current: QPointF | None = None
        self._rubber_band_active: bool = False
        self._drag_additive: bool = False
        self._drag_hit_fabric: Fabric | None = None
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
        self._fabrics_version += 1
        self._layout_cache_key = None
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
        self._scaled_tile_cache.clear()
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

    def value_distribution(self) -> tuple[int, int, int]:
        """Return ``(dark_count, medium_count, light_count)`` for visible fabrics."""
        dark = med = light = 0
        for fab in self._fabrics:
            v = float(fab.color_value if fab.color_value is not None else 50.0)
            if v < 35.0:
                dark += 1
            elif v >= 70.0:
                light += 1
            else:
                med += 1
        return (dark, med, light)

    def select_in_rect(self, rect: QRectF, *, additive: bool = False) -> list[int]:
        """Select all fabrics whose rendered tiles intersect ``rect``."""
        norm = rect.normalized()
        hit_ids = {
            fab.source_library_id
            for sw_rect, fab in self._swatch_rects
            if fab.source_library_id is not None and sw_rect.intersects(norm)
        }
        if additive:
            self._selected_ids |= hit_ids
        else:
            self._selected_ids = hit_ids
        self.update()
        result = sorted(self._selected_ids)
        self.selection_changed.emit(result)
        return result

    def _fabric_at_pos(self, pos: QPointF) -> Fabric | None:
        for rect, fab in reversed(self._swatch_rects):
            if rect.contains(pos):
                return fab
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_origin is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            if (event.position() - self._drag_origin).manhattanLength() >= 5.0:
                self._rubber_band_active = True
                self._drag_current = event.position()
                QToolTip.hideText()
                self.update()
                event.accept()
                return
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
        self._drag_origin = event.position()
        self._drag_current = event.position()
        self._rubber_band_active = False
        self._drag_additive = bool(
            event.modifiers()
            & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        )
        self._drag_hit_fabric = self._fabric_at_pos(event.position())
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._drag_origin is None:
            super().mouseReleaseEvent(event)
            return
        was_band = self._rubber_band_active
        origin = self._drag_origin
        current = self._drag_current or event.position()
        additive = self._drag_additive
        hit_fab = self._drag_hit_fabric
        self._drag_origin = None
        self._drag_current = None
        self._rubber_band_active = False
        self._drag_additive = False
        self._drag_hit_fabric = None

        if was_band:
            self.select_in_rect(QRectF(origin, current), additive=additive)
            event.accept()
            return

        if hit_fab is not None and hit_fab.source_library_id is not None:
            fid = hit_fab.source_library_id
            if additive:
                if fid in self._selected_ids:
                    self._selected_ids.discard(fid)
                else:
                    self._selected_ids.add(fid)
            else:
                self._selected_ids = {fid}
            self.update()
            self.selection_changed.emit(sorted(self._selected_ids))
        elif not additive and self._selected_ids:
            self._selected_ids.clear()
            self.update()
            self.selection_changed.emit([])
        else:
            self.update()
        event.accept()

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

        val_bar_h = 26.0
        plot_area_h = max(140, h - int(val_bar_h + 10.0))
        if self._layout_mode == "value_columns":
            self._paint_value_columns(painter, pal, w, plot_area_h)
        else:
            self._paint_hue_value_map(painter, pal, w, plot_area_h)

        self._paint_value_distribution_bar(
            painter, pal, QRectF(14.0, h - val_bar_h - 6.0, max(120.0, w - 28.0), val_bar_h)
        )

        if (
            self._rubber_band_active
            and self._drag_origin is not None
            and self._drag_current is not None
        ):
            band_rect = QRectF(self._drag_origin, self._drag_current).normalized()
            fill_col = QColor(pal.accent)
            fill_col.setAlpha(42)
            painter.setBrush(QBrush(fill_col))
            painter.setPen(QPen(QColor(pal.accent), 1.5, Qt.PenStyle.DashLine))
            painter.drawRect(band_rect)

        painter.end()

    def _paint_value_distribution_bar(
        self, painter: QPainter, pal: object, rect: QRectF
    ) -> None:
        dark_n, med_n, light_n = self.value_distribution()
        total = max(1, dark_n + med_n + light_n)
        d_pct = (dark_n / total) * 100.0
        m_pct = (med_n / total) * 100.0
        l_pct = (light_n / total) * 100.0

        painter.setPen(QPen(QColor(pal.border), 1.0))  # type: ignore[attr-defined]
        painter.setBrush(QBrush(QColor(pal.surface_bg)))  # type: ignore[attr-defined]
        painter.drawRoundedRect(rect, 5.0, 5.0)

        hint = "Balanced D/M/L range"
        if d_pct < 15.0:
            hint = "Low darks (<15%)"
        elif l_pct < 15.0:
            hint = "Low lights (<15%)"
        elif m_pct > 70.0:
            hint = "Mid-tone heavy (>70%)"

        info_w = min(210.0, rect.width() * 0.42)
        bar_rect = QRectF(
            rect.left() + 8.0,
            rect.top() + 5.0,
            max(60.0, rect.width() - info_w - 20.0),
            rect.height() - 10.0,
        )
        clip = QPainterPath()
        clip.addRoundedRect(bar_rect, 3.0, 3.0)
        painter.save()
        painter.setClipPath(clip)
        bx = bar_rect.left()
        segments = (
            (d_pct, QColor("#1F2937"), QColor("#F9FAFB"), f"D {dark_n}"),
            (m_pct, QColor("#9CA3AF"), QColor("#111827"), f"M {med_n}"),
            (l_pct, QColor("#F3F4F6"), QColor("#111827"), f"L {light_n}"),
        )
        seg_font = QFont(self.font())
        seg_font.setPointSize(max(7, seg_font.pointSize() - 2))
        seg_font.setBold(True)
        painter.setFont(seg_font)
        for pct, bg, fg, label in segments:
            sw = bar_rect.width() * (pct / 100.0)
            if sw <= 0.5:
                continue
            sr = QRectF(bx, bar_rect.top(), sw, bar_rect.height())
            painter.fillRect(sr, bg)
            if sw >= 34.0:
                painter.setPen(fg)
                painter.drawText(sr, Qt.AlignmentFlag.AlignCenter, label)
            bx += sw
        painter.restore()
        painter.setPen(QPen(QColor(pal.border_strong), 1.0))  # type: ignore[attr-defined]
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(bar_rect, 3.0, 3.0)

        painter.setPen(QColor(pal.text_secondary))  # type: ignore[attr-defined]
        painter.drawText(
            QRectF(bar_rect.right() + 8.0, rect.top(), info_w, rect.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
            f"{hint} · Drag box to multi-select",
        )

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

        cache_key = (self._fabrics_version, "hue_value", self._zoom, w, h)
        if self._layout_cache_key != cache_key:
            self._compute_hue_value_layout(w, h, pad_x, pad_top, neutral_w, hue_x0, hue_w, plot_h)
            self._layout_cache_key = cache_key

        selected_tiles: list[tuple[QRectF, Fabric]] = []
        for rect, fab in self._cached_tiles:
            if fab.source_library_id is not None and fab.source_library_id in self._selected_ids:
                selected_tiles.append((rect, fab))
            else:
                self._draw_swatch_tile(painter, pal, rect, fab)
        for rect, fab in selected_tiles:
            self._draw_swatch_tile(painter, pal, rect, fab)

    def _compute_hue_value_layout(
        self,
        _w: int,
        _h: int,
        pad_x: float,
        pad_top: float,
        neutral_w: float,
        hue_x0: float,
        hue_w: float,
        plot_h: float,
    ) -> None:
        tile = max(18.0, min(42.0, 28.0 * self._zoom))
        half = tile * 0.5
        min_dist = tile * 0.72
        cell_size = max(1.0, min_dist)
        spatial: dict[tuple[int, int], list[tuple[float, float]]] = {}
        tiles: list[tuple[QRectF, Fabric]] = []

        ordered = sorted(self._fabrics, key=lambda f: f.name.lower())
        cy_min = pad_top + half + 4.0
        cy_max = max(cy_min, pad_top + plot_h - half - 4.0)
        neut_cx = (
            (pad_x + half + 4.0) + max(pad_x + half + 4.0, pad_x + neutral_w - half - 4.0)
        ) * 0.5
        hue_cx_min = hue_x0 + half + 4.0
        hue_cx_max = max(hue_cx_min, hue_x0 + hue_w - half - 4.0)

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
                tx = neut_cx
            else:
                cx_min = hue_cx_min
                cx_max = hue_cx_max
                tx = cx_min + (hue_deg / 360.0) * (cx_max - cx_min)

            ty = cy_min + (1.0 - val_pct / 100.0) * (cy_max - cy_min)

            # O(1) spatial-hash spiral nudge if overlapping existing tile centers
            cx, cy = tx, ty
            for step in range(18):
                gx = int(cx // cell_size)
                gy = int(cy // cell_size)
                clear = True
                for ox in (-1, 0, 1):
                    for oy in (-1, 0, 1):
                        bucket = spatial.get((gx + ox, gy + oy))
                        if not bucket:
                            continue
                        for px, py in bucket:
                            if abs(cx - px) < min_dist and abs(cy - py) < min_dist:
                                clear = False
                                break
                        if not clear:
                            break
                    if not clear:
                        break
                if clear:
                    break
                angle_slot = step % 8
                ring = (step // 8) + 1
                dx = (1 if angle_slot in (0, 1, 7) else (-1 if angle_slot in (3, 4, 5) else 0))
                dy = (1 if angle_slot in (1, 2, 3) else (-1 if angle_slot in (5, 6, 7) else 0))
                cx = max(cx_min, min(cx_max, tx + dx * ring * min_dist * 0.65))
                cy = max(cy_min, min(cy_max, ty + dy * ring * min_dist * 0.65))

            spatial.setdefault((int(cx // cell_size), int(cy // cell_size)), []).append((cx, cy))
            tiles.append((QRectF(cx - half, cy - half, tile, tile), fab))

        self._cached_tiles = tiles

    def _paint_value_columns(
        self,
        painter: QPainter,
        pal: object,
        w: int,
        h: int,
    ) -> None:
        cache_key = (self._fabrics_version, "value_columns", self._zoom, w, h)
        if self._layout_cache_key != cache_key:
            self._compute_value_columns_layout(w, h)
            self._layout_cache_key = cache_key

        header_font = QFont(self.font())
        header_font.setBold(True)
        for col_rect, title_rect, title in self._cached_value_headers:
            painter.setPen(QPen(QColor(pal.border), 1.0))  # type: ignore[attr-defined]
            painter.setBrush(QBrush(QColor(pal.surface_bg)))  # type: ignore[attr-defined]
            painter.drawRoundedRect(col_rect, 6.0, 6.0)
            painter.setFont(header_font)
            painter.setPen(QColor(pal.text_primary))  # type: ignore[attr-defined]
            painter.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, title)

        selected_tiles: list[tuple[QRectF, Fabric]] = []
        for rect, fab in self._cached_tiles:
            if fab.source_library_id is not None and fab.source_library_id in self._selected_ids:
                selected_tiles.append((rect, fab))
            else:
                self._draw_swatch_tile(painter, pal, rect, fab)
        for rect, fab in selected_tiles:
            self._draw_swatch_tile(painter, pal, rect, fab)

    def _compute_value_columns_layout(self, w: int, h: int) -> None:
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
        headers: list[tuple[QRectF, QRectF, str]] = []
        tiles: list[tuple[QRectF, Fabric]] = []

        for idx, (title, items) in enumerate(columns):
            x0 = pad + idx * (col_w + gap)
            headers.append(
                (
                    QRectF(x0, pad, col_w, col_h),
                    QRectF(x0 + 8.0, pad + 6.0, col_w - 16.0, 22.0),
                    title,
                )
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
                tiles.append((QRectF(rx, ry, tile, tile), fab))

        self._cached_value_headers = headers
        self._cached_tiles = tiles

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

        img_path = fab.thumb_path or fab.image_path
        target_px = max(1, round(rect.width()))
        pm: QPixmap | None = None
        if img_path:
            sc_key = (img_path, target_px, self._grayscale)
            pm = self._scaled_tile_cache.get(sc_key)
            if pm is None:
                raw_pm = load_swatch_pixmap(img_path, grayscale=self._grayscale)
                if raw_pm is not None and not raw_pm.isNull():
                    if len(self._scaled_tile_cache) > 512:
                        self._scaled_tile_cache.clear()
                    pm = raw_pm.scaled(
                        target_px,
                        target_px,
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    self._scaled_tile_cache[sc_key] = pm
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
