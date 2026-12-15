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
from PySide6.QtWidgets import QWidget

from gracie_blue.models import Block, Fabric, Patch
from gracie_blue.operations.color_harmony import cielab_distance
from gracie_blue.ui.designer_common import slot_default_color_hex
from gracie_blue.ui.textures import build_fabric_brush
from gracie_blue.ui.theme import get_studio_palette

_FALLBACK_AUDITION_BLOCK = Block(
    name="Four-Patch",
    grid_cols=2,
    grid_rows=2,
    patches=[
        Patch(0, [(0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5)], color_slot=1),
        Patch(1, [(0.5, 0.0), (1.0, 0.0), (1.0, 0.5), (0.5, 0.5)], color_slot=2),
        Patch(2, [(0.0, 0.5), (0.5, 0.5), (0.5, 1.0), (0.0, 1.0)], color_slot=2),
        Patch(3, [(0.5, 0.5), (1.0, 0.5), (1.0, 1.0), (0.5, 1.0)], color_slot=1),
    ],
)


class FabricCompareCanvas(QWidget):
    """Side-by-side scale-accurate swatch cards, 2x2 block audition, and ΔE contrast check."""

    remove_fabric_requested = Signal(int)
    fabric_clicked = Signal(int)
    order_changed = Signal(list)  # list[int] ordered fabric library IDs
    zoom_changed = Signal(int)

    def __init__(self, *, dark_mode: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pinned: list[Fabric] = []
        self._stash_yards: dict[int, float] = {}
        self._audition_block: Block | None = None
        self._slot_offset: int = 0
        self._grayscale: bool = False
        self._zoom: float = 1.0
        self._dark_mode: bool = bool(dark_mode)
        self._card_rects: list[tuple[QRectF, int]] = []
        self._card_slot_rects: list[tuple[QRectF, int, int]] = []
        self._remove_rects: list[tuple[QRectF, int]] = []
        self._drag_source_idx: int | None = None
        self._drag_target_idx: int | None = None
        self._drag_start_pos: QPointF | None = None
        self._dragging: bool = False
        self.setMouseTracking(True)
        self.setMinimumSize(380, 260)

    def set_dark_mode(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        self.update()

    def set_pinned_fabrics(
        self,
        fabrics: Sequence[Fabric],
        *,
        stash_yards: dict[int, float] | None = None,
    ) -> None:
        self._pinned = list(fabrics)
        if stash_yards is not None:
            self._stash_yards = dict(stash_yards)
        self.update()

    def pinned_fabrics(self) -> list[Fabric]:
        return list(self._pinned)

    def set_audition_block(self, block: Block | None) -> None:
        self._audition_block = block
        self.update()

    def cycle_slots(self, step: int = 1) -> None:
        if self._pinned:
            self._slot_offset = (self._slot_offset + step) % len(self._pinned)
            self.update()

    def reorder_pinned(self, from_idx: int, to_idx: int) -> bool:
        """Move pinned fabric from ``from_idx`` to ``to_idx`` and emit ``order_changed``."""
        if (
            not (0 <= from_idx < len(self._pinned))
            or not (0 <= to_idx < len(self._pinned))
            or from_idx == to_idx
        ):
            return False
        fab = self._pinned.pop(from_idx)
        self._pinned.insert(to_idx, fab)
        self._slot_offset = 0
        self.update()
        ordered_ids = [f.source_library_id for f in self._pinned if f.source_library_id is not None]
        self.order_changed.emit(ordered_ids)
        return True

    def set_grayscale(self, enabled: bool) -> None:
        self._grayscale = bool(enabled)
        self.update()

    def zoom_percent(self) -> int:
        return round(self._zoom * 100.0)

    def zoom_in(self) -> None:
        self._zoom = min(2.2, round(self._zoom + 0.15, 2))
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

    def contrast_summary(
        self,
    ) -> tuple[float | None, tuple[str, str] | None, tuple[float, float] | None]:
        """Return ``(min_delta_e, (name_a, name_b), (min_value, max_value))`` for pinned."""
        if not self._pinned:
            return (None, None, None)
        vals = [float(f.color_value if f.color_value is not None else 50.0) for f in self._pinned]
        val_range = (min(vals), max(vals))
        if len(self._pinned) < 2:
            return (None, None, val_range)
        best_de = float("inf")
        best_pair = (self._pinned[0].name, self._pinned[1].name)
        for i in range(len(self._pinned)):
            for j in range(i + 1, len(self._pinned)):
                de = cielab_distance(self._pinned[i].color_hex, self._pinned[j].color_hex)
                if de < best_de:
                    best_de = de
                    best_pair = (self._pinned[i].name, self._pinned[j].name)
        return (best_de, best_pair, val_range)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            elif event.angleDelta().y() < 0:
                self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        pos = event.position()
        for rect, fid in reversed(self._remove_rects):
            if rect.contains(pos):
                self.remove_fabric_requested.emit(fid)
                return
        for rect, _fid, idx in reversed(self._card_slot_rects):
            if rect.contains(pos):
                self._drag_source_idx = idx
                self._drag_target_idx = idx
                self._drag_start_pos = pos
                self._dragging = False
                event.accept()
                return

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if (
            self._drag_source_idx is not None
            and self._drag_start_pos is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            if not self._dragging and (pos - self._drag_start_pos).manhattanLength() >= 6.0:
                self._dragging = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._dragging:
                for rect, _fid, idx in reversed(self._card_slot_rects):
                    if rect.contains(pos):
                        self._drag_target_idx = idx
                        break
                self.update()
                event.accept()
                return
        over_card = any(rect.contains(pos) for rect, _, _ in self._card_slot_rects)
        if over_card:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._drag_source_idx is None:
            super().mouseReleaseEvent(event)
            return
        src_idx = self._drag_source_idx
        dst_idx = self._drag_target_idx
        was_dragging = self._dragging
        self._drag_source_idx = None
        self._drag_target_idx = None
        self._drag_start_pos = None
        self._dragging = False
        self.unsetCursor()

        if was_dragging:
            if dst_idx is not None and dst_idx != src_idx:
                self.reorder_pinned(src_idx, dst_idx)
            else:
                self.update()
        elif 0 <= src_idx < len(self._pinned):
            fid = self._pinned[src_idx].source_library_id
            if fid is not None:
                self.fabric_clicked.emit(fid)
            self.update()
        event.accept()

    def paintEvent(self, _event: QPaintEvent) -> None:
        pal = get_studio_palette("dark" if self._dark_mode else "light")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(pal.canvas_surround))

        self._card_rects.clear()
        self._card_slot_rects.clear()
        self._remove_rects.clear()

        w = max(280, self.width())
        h = max(200, self.height())
        if not self._pinned:
            painter.setPen(QColor(pal.text_secondary))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Pin 2–6 fabrics to compare scale, check CIELAB ΔE contrast,\n"
                "and audition them live in a 2×2 quilt block repeat.\n\n"
                "Select fabrics in Gallery or Color Map and click 'Pin to Compare'.",
            )
            painter.end()
            return

        pad = 14.0
        summary_h = 34.0
        body_h = max(120.0, h - 2 * pad - summary_h - 8.0)

        # Reserve right side for 2x2 Live Block Audition
        audition_w = max(180.0, min(320.0, w * 0.34))
        cards_w = max(140.0, w - 2 * pad - audition_w - 14.0)

        self._paint_swatch_cards(painter, pal, QRectF(pad, pad, cards_w, body_h))
        self._paint_block_audition(
            painter, pal, QRectF(pad + cards_w + 14.0, pad, audition_w, body_h)
        )
        self._paint_contrast_bar(
            painter, pal, QRectF(pad, pad + body_h + 8.0, w - 2 * pad, summary_h)
        )
        painter.end()

    def _paint_swatch_cards(self, painter: QPainter, pal: object, area: QRectF) -> None:
        count = len(self._pinned)
        cols = 2 if count <= 4 else 3
        if area.width() < 260:
            cols = 1
        rows = max(1, (count + cols - 1) // cols)
        gap = 10.0
        card_w = max(80.0, (area.width() - (cols - 1) * gap) / cols)
        card_h = max(90.0, (area.height() - (rows - 1) * gap) / rows)

        title_font = QFont(self.font())
        title_font.setBold(True)
        meta_font = QFont(self.font())
        meta_font.setPointSize(max(8, meta_font.pointSize() - 1))

        for idx, fab in enumerate(self._pinned):
            r = idx // cols
            c = idx % cols
            rect = QRectF(
                area.left() + c * (card_w + gap),
                area.top() + r * (card_h + gap),
                card_w,
                card_h,
            )
            painter.save()
            if self._dragging and idx == self._drag_source_idx:
                painter.setOpacity(0.55)
            is_drop_target = (
                self._dragging
                and idx == self._drag_target_idx
                and idx != self._drag_source_idx
            )
            if is_drop_target:
                painter.setPen(QPen(QColor(pal.accent), 2.5))  # type: ignore[attr-defined]
            else:
                painter.setPen(QPen(QColor(pal.border_strong), 1.0))  # type: ignore[attr-defined]
            painter.setBrush(QBrush(QColor(pal.surface_bg)))  # type: ignore[attr-defined]
            painter.drawRoundedRect(rect, 6.0, 6.0)

            footer_h = 40.0
            swatch_rect = QRectF(
                rect.left() + 6.0,
                rect.top() + 6.0,
                max(20.0, rect.width() - 12.0),
                max(24.0, rect.height() - footer_h - 10.0),
            )
            clip = QPainterPath()
            clip.addRoundedRect(swatch_rect, 4.0, 4.0)
            painter.save()
            painter.setClipPath(clip)
            brush = build_fabric_brush(
                fab,
                units_per_inch=18.0 * self._zoom,
                offset_x=swatch_rect.left(),
                offset_y=swatch_rect.top(),
                grayscale=self._grayscale,
            )
            painter.fillRect(swatch_rect, brush)
            painter.restore()
            painter.setPen(QPen(QColor(pal.border), 1.0))  # type: ignore[attr-defined]
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(swatch_rect, 4.0, 4.0)

            # Slot order badge (top-left of swatch) for drag-to-reorder audition clarity
            badge_rect = QRectF(swatch_rect.left() + 4.0, swatch_rect.top() + 4.0, 18.0, 16.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(17, 24, 39, 175)))
            painter.drawRoundedRect(badge_rect, 4.0, 4.0)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(meta_font)
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, str(idx + 1))

            # Remove button (top-right of swatch)
            if fab.source_library_id is not None:
                rem_rect = QRectF(swatch_rect.right() - 20.0, swatch_rect.top() + 4.0, 16.0, 16.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(17, 24, 39, 175)))
                painter.drawEllipse(rem_rect)
                painter.setPen(QPen(QColor("#FFFFFF"), 1.5))
                painter.drawLine(
                    QPointF(rem_rect.left() + 4.5, rem_rect.top() + 4.5),
                    QPointF(rem_rect.right() - 4.5, rem_rect.bottom() - 4.5),
                )
                painter.drawLine(
                    QPointF(rem_rect.right() - 4.5, rem_rect.top() + 4.5),
                    QPointF(rem_rect.left() + 4.5, rem_rect.bottom() - 4.5),
                )
                self._remove_rects.append((rem_rect, fab.source_library_id))
                self._card_rects.append((rect, fab.source_library_id))
                self._card_slot_rects.append((rect, fab.source_library_id, idx))
            painter.restore()

            # Text metadata footer
            val = float(fab.color_value if fab.color_value is not None else 50.0)
            band = "Dark" if val < 35.0 else ("Light" if val >= 70.0 else "Med")
            yds = (
                self._stash_yards.get(fab.source_library_id, 0.0)
                if fab.source_library_id is not None
                else 0.0
            )
            stash_s = f" · {yds:.1f}yd" if yds > 1e-6 else ""

            painter.setFont(title_font)
            painter.setPen(QColor(pal.text_primary))  # type: ignore[attr-defined]
            painter.drawText(
                QRectF(rect.left() + 8.0, swatch_rect.bottom() + 4.0, rect.width() - 16.0, 16.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                fab.name,
            )
            painter.setFont(meta_font)
            painter.setPen(QColor(pal.text_secondary))  # type: ignore[attr-defined]
            painter.drawText(
                QRectF(rect.left() + 8.0, swatch_rect.bottom() + 20.0, rect.width() - 16.0, 16.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f'{fab.color_hex} · V:{val:.0f}% ({band}) · {fab.swatch_scale_in:g}"{stash_s}',
            )

    def _paint_block_audition(self, painter: QPainter, pal: object, area: QRectF) -> None:
        painter.setPen(QPen(QColor(pal.border_strong), 1.0))  # type: ignore[attr-defined]
        painter.setBrush(QBrush(QColor(pal.surface_bg)))  # type: ignore[attr-defined]
        painter.drawRoundedRect(area, 6.0, 6.0)

        blk = self._audition_block if self._audition_block is not None else _FALLBACK_AUDITION_BLOCK
        hdr_font = QFont(self.font())
        hdr_font.setBold(True)
        painter.setFont(hdr_font)
        painter.setPen(QColor(pal.text_primary))  # type: ignore[attr-defined]
        painter.drawText(
            QRectF(area.left() + 8.0, area.top() + 6.0, area.width() - 16.0, 22.0),
            Qt.AlignmentFlag.AlignCenter,
            f"2×2 Block Audition: {blk.name}",
        )

        side = min(area.width() - 24.0, area.height() - 48.0)
        if side < 40.0:
            return
        ox = area.left() + (area.width() - side) * 0.5
        oy = area.top() + 34.0 + max(0.0, (area.height() - 44.0 - side) * 0.5)
        cell_side = side * 0.5
        block_size_in = blk.suggested_size_in or 8.0
        units_per_inch = (cell_side / max(1.0, block_size_in)) * self._zoom

        seam_pen = QPen(QColor("#1F2937" if not self._dark_mode else "#CBD5E1"), 0.9)
        for row in range(2):
            for col in range(2):
                bx = ox + col * cell_side
                by = oy + row * cell_side
                for patch in blk.patches:
                    slot_idx = max(1, patch.color_slot) - 1
                    if len(self._pinned) >= 2:
                        fab: Fabric | None = self._pinned[
                            (slot_idx + self._slot_offset) % len(self._pinned)
                        ]
                        brush = build_fabric_brush(
                            fab,
                            units_per_inch=units_per_inch,
                            offset_x=bx,
                            offset_y=by,
                            grayscale=self._grayscale,
                        )
                    else:
                        if slot_idx == 0:
                            brush = build_fabric_brush(
                                self._pinned[0],
                                units_per_inch=units_per_inch,
                                offset_x=bx,
                                offset_y=by,
                                grayscale=self._grayscale,
                            )
                        else:
                            brush = QBrush(QColor(slot_default_color_hex(patch.color_slot)))
                    poly = QPolygonF(
                        [
                            QPointF(bx + px * cell_side, by + py * cell_side)
                            for px, py in patch.points
                        ]
                    )
                    painter.setBrush(brush)
                    painter.setPen(seam_pen)
                    painter.drawPolygon(poly)

    def _paint_contrast_bar(self, painter: QPainter, pal: object, rect: QRectF) -> None:
        min_de, pair, val_range = self.contrast_summary()
        if min_de is not None and min_de < 12.0:
            bg, fg = "#FEF3C7", "#92400E"
            de_msg = (
                f"Low contrast warning: {pair[0]} vs {pair[1]} (ΔE {min_de:.1f} — may blend)"
                if pair
                else f"Low contrast (ΔE {min_de:.1f})"
            )
        elif min_de is not None:
            bg, fg = "#DCFCE7", "#166534"
            de_msg = (
                f"Contrast OK · Closest pair: {pair[0]} vs {pair[1]} (ΔE {min_de:.1f})"
                if pair
                else f"Contrast OK (ΔE {min_de:.1f})"
            )
        else:
            bg, fg = pal.surface_bg, pal.text_secondary  # type: ignore[attr-defined]
            de_msg = "Pin 2 or more fabrics to check pairwise CIELAB ΔE contrast"

        val_msg = ""
        if val_range is not None:
            spread = val_range[1] - val_range[0]
            val_msg = (
                f"   |   Value range: {val_range[0]:.0f}%–{val_range[1]:.0f}% "
                f"(spread {spread:.0f}%)"
            )

        painter.setPen(QPen(QColor(pal.border), 1.0))  # type: ignore[attr-defined]
        painter.setBrush(QBrush(QColor(bg)))
        painter.drawRoundedRect(rect, 5.0, 5.0)
        painter.setPen(QColor(fg))
        painter.drawText(
            rect.adjusted(10.0, 0.0, -10.0, 0.0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            f"{de_msg}{val_msg}",
        )
