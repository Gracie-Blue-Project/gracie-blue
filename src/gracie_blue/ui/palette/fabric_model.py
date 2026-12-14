from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PIL import Image
from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QImage,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListView,
    QListWidget,
    QWidget,
)

from gracie_blue.models import (
    Fabric,
)

LRU_ICON_CACHE_MAX = 512


def _make_solid_swatch_icon(color_hex: str, size: int) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    margin = 2.0
    side = float(size) - 2.0 * margin
    col = QColor(color_hex)
    if not col.isValid():
        col = QColor("#CCCCCC")
    painter.setBrush(QBrush(col))
    painter.setPen(QPen(QColor("#3A3D40"), 1.2))
    painter.drawRoundedRect(margin, margin, side, side, 4.0, 4.0)
    painter.end()
    return QIcon(pixmap)


def _qimage_to_swatch_icon(qimg: QImage, size: int) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    margin = 2.0
    side = float(size) - 2.0 * margin
    rect_f_w = int(side)
    clip = QPainterPath()
    clip.addRoundedRect(margin, margin, side, side, 4.0, 4.0)
    painter.save()
    painter.setClipPath(clip)
    src_pix = QPixmap.fromImage(qimg).scaled(
        rect_f_w,
        rect_f_w,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    sx = max(0, (src_pix.width() - rect_f_w) // 2)
    sy = max(0, (src_pix.height() - rect_f_w) // 2)
    painter.drawPixmap(
        int(margin),
        int(margin),
        rect_f_w,
        rect_f_w,
        src_pix,
        sx,
        sy,
        rect_f_w,
        rect_f_w,
    )
    painter.restore()
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#3A3D40"), 1.2))
    painter.drawRoundedRect(margin, margin, side, side, 4.0, 4.0)
    painter.end()
    return QIcon(pixmap)


class _ThumbSignals(QObject):
    loaded = Signal(str, QImage)  # cache_key, qimage


class _ThumbLoaderRunnable(QRunnable):
    def __init__(self, cache_key: str, path: str, size: int, signals: _ThumbSignals) -> None:
        super().__init__()
        self._cache_key = cache_key
        self._path = path
        self._size = size
        self._signals = signals

    def run(self) -> None:
        p = Path(self._path)
        if not p.is_file():
            return
        try:
            with Image.open(p) as img:
                target_px = max(128, self._size * 2)
                img.thumbnail((target_px, target_px), Image.Resampling.LANCZOS)
                rgba = img.convert("RGBA")
                w, h = rgba.size
                raw = rgba.tobytes("raw", "RGBA")
                qimg = QImage(raw, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
            self._signals.loaded.emit(self._cache_key, qimg)
        except Exception:
            return


class FabricListModel(QAbstractListModel):
    """Virtualized Qt list model with bounded LRU icon cache & async thumbnail decoding."""

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        icon_size: int = 28,
        max_cache_entries: int = LRU_ICON_CACHE_MAX,
    ) -> None:
        super().__init__(parent)
        self._fabrics: list[Fabric] = []
        self._stash_yards: dict[int, float] = {}
        self._icon_size = icon_size
        self._max_cache = max(32, max_cache_entries)
        self._icon_cache: OrderedDict[str, QIcon] = OrderedDict()
        self._solid_cache: OrderedDict[str, QIcon] = OrderedDict()
        self._pending_keys: set[str] = set()
        self._key_to_rows: dict[str, list[int]] = {}
        self._pool = QThreadPool.globalInstance()
        self._signals = _ThumbSignals(self)
        self._signals.loaded.connect(self._on_thumb_loaded)

    def _source_path_for(self, fab: Fabric) -> str:
        if self._icon_size > 64 and fab.image_path and Path(fab.image_path).is_file():
            return fab.image_path
        return fab.thumb_path or fab.image_path

    def _rebuild_key_map(self) -> None:
        self._key_to_rows.clear()
        for row, fab in enumerate(self._fabrics):
            thumb_src = self._source_path_for(fab)
            if thumb_src:
                key = f"{thumb_src}@{self._icon_size}"
                self._key_to_rows.setdefault(key, []).append(row)

    def set_icon_size(self, size: int) -> None:
        if self._icon_size != size:
            self._icon_size = size
            self._icon_cache.clear()
            self._solid_cache.clear()
            self._rebuild_key_map()
            if self._fabrics:
                self.dataChanged.emit(
                    self.index(0, 0),
                    self.index(len(self._fabrics) - 1, 0),
                    [Qt.ItemDataRole.DecorationRole],
                )

    def set_stash_summary(self, stash_yards: dict[int, float]) -> None:
        """Update inline stash yardage badges for fabrics owned in personal stash."""
        self._stash_yards = dict(stash_yards)
        if self._fabrics:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._fabrics) - 1, 0),
                [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole],
            )

    def set_fabrics(self, fabrics: list[Fabric]) -> None:
        self.beginResetModel()
        self._fabrics = list(fabrics)
        self._rebuild_key_map()
        self.endResetModel()

    def fabrics(self) -> list[Fabric]:
        return list(self._fabrics)

    def fabric_at(self, row: int) -> Fabric | None:
        if 0 <= row < len(self._fabrics):
            return self._fabrics[row]
        return None

    def find_row_by_name(self, name: str) -> int:
        for row, fab in enumerate(self._fabrics):
            if fab.name == name:
                return row
        return -1

    def cache_size(self) -> int:
        return len(self._icon_cache) + len(self._solid_cache)

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = QModelIndex(),  # noqa: B008
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._fabrics)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = int(Qt.ItemDataRole.DisplayRole),
    ) -> object:
        if not index.isValid():
            return None
        row = index.row()
        if not (0 <= row < len(self._fabrics)):
            return None
        fab = self._fabrics[row]

        if role == Qt.ItemDataRole.DisplayRole:
            star = "★ " if fab.is_favorite else ""
            yds = (
                self._stash_yards.get(fab.source_library_id, 0.0)
                if fab.source_library_id is not None
                else 0.0
            )
            badge = f"  [{yds:.2f} yd]" if yds > 1e-6 else ""
            return f"{star}{fab.name}{badge}"

        if role == Qt.ItemDataRole.UserRole:
            return fab

        if role == Qt.ItemDataRole.ToolTipRole:
            parts = [fab.name, fab.color_hex]
            if fab.manufacturer:
                parts.append(fab.manufacturer)
            if fab.collection:
                parts.append(fab.collection)
            if fab.tags:
                parts.append("Tags: " + ", ".join(fab.tags))
            yds = (
                self._stash_yards.get(fab.source_library_id, 0.0)
                if fab.source_library_id is not None
                else 0.0
            )
            if yds > 1e-6:
                parts.append(f"In Stash: {yds:.2f} yd")
            return " — ".join(parts)

        if role == Qt.ItemDataRole.DecorationRole:
            return self._icon_for_fabric(fab)

        return None

    def _get_solid_icon(self, color_hex: str) -> QIcon:
        key = f"{color_hex.upper()}@{self._icon_size}"
        cached = self._solid_cache.get(key)
        if cached is not None:
            self._solid_cache.move_to_end(key)
            return cached
        icon = _make_solid_swatch_icon(color_hex, self._icon_size)
        self._solid_cache[key] = icon
        while len(self._solid_cache) > self._max_cache:
            self._solid_cache.popitem(last=False)
        return icon

    def _icon_for_fabric(self, fab: Fabric) -> QIcon:
        thumb_src = self._source_path_for(fab)
        if not thumb_src:
            return self._get_solid_icon(fab.color_hex)

        key = f"{thumb_src}@{self._icon_size}"
        cached = self._icon_cache.get(key)
        if cached is not None:
            self._icon_cache.move_to_end(key)
            return cached

        if key not in self._pending_keys:
            self._pending_keys.add(key)
            worker = _ThumbLoaderRunnable(key, thumb_src, self._icon_size, self._signals)
            self._pool.start(worker)

        return self._get_solid_icon(fab.color_hex)

    def _on_thumb_loaded(self, cache_key: str, qimg: QImage) -> None:
        self._pending_keys.discard(cache_key)
        if qimg.isNull():
            return
        icon = _qimage_to_swatch_icon(qimg, self._icon_size)
        self._icon_cache[cache_key] = icon
        while len(self._icon_cache) > self._max_cache:
            self._icon_cache.popitem(last=False)
        rows = self._key_to_rows.get(cache_key, [])
        for row in rows:
            if 0 <= row < len(self._fabrics):
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])


GRID_WHEEL_SCROLL_PX_PER_NOTCH = 84


def _handle_grid_wheel_event(view: QAbstractItemView, event: QWheelEvent) -> bool:
    """Provide responsive ~1-row-per-notch vertical scrolling in IconMode grid views."""
    vbar = view.verticalScrollBar()
    if vbar is None or vbar.maximum() <= vbar.minimum():
        return False
    pixel_dy = event.pixelDelta().y()
    if pixel_dy != 0:
        vbar.setValue(vbar.value() - pixel_dy)
        event.accept()
        return True
    angle_dy = event.angleDelta().y()
    if angle_dy != 0:
        delta_px = round((angle_dy / 120.0) * GRID_WHEEL_SCROLL_PX_PER_NOTCH)
        if delta_px == 0:
            delta_px = 1 if angle_dy > 0 else -1
        vbar.setValue(vbar.value() - delta_px)
        event.accept()
        return True
    return False


class _SmoothPaletteListWidget(QListWidget):
    """QListWidget with responsive mousewheel scrolling in both ListMode and IconMode."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(28)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.viewMode() == QListView.ViewMode.IconMode and _handle_grid_wheel_event(self, event):
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class _VirtualizedFabricView(QListView):
    """QListView exposing count(), fast batched icon/list switching, and responsive wheel scroll."""

    delete_pressed = Signal()
    zoom_step_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setUniformItemSizes(True)
        self.setLayoutMode(QListView.LayoutMode.Batched)
        self.setBatchSize(64)
        self.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(28)
        self.setIconSize(QSize(28, 28))
        self.setSpacing(2)

    def count(self) -> int:
        model = self.model()
        return model.rowCount() if model is not None else 0

    def set_grid_mode(self, enabled: bool) -> None:
        self.set_icon_scale(44 if enabled else 28, grid_mode=enabled)

    def set_icon_scale(self, icon_px: int, *, grid_mode: bool | None = None) -> None:
        """Apply scaled swatch icon size and matching grid cell geometry."""
        px = max(20, min(180, int(icon_px)))
        is_grid = (
            self.viewMode() == QListView.ViewMode.IconMode
            if grid_mode is None
            else bool(grid_mode)
        )
        if is_grid:
            self.setViewMode(QListView.ViewMode.IconMode)
            self.setResizeMode(QListView.ResizeMode.Adjust)
            self.setMovement(QListView.Movement.Static)
            self.setWrapping(True)
            self.setIconSize(QSize(px, px))
            self.setGridSize(QSize(px + 28, px + 24))
            self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.verticalScrollBar().setSingleStep(max(24, px // 2 + 12))
        else:
            self.setViewMode(QListView.ViewMode.ListMode)
            self.setWrapping(False)
            self.setIconSize(QSize(px, px))
            self.setGridSize(QSize())
            self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.verticalScrollBar().setSingleStep(max(24, px // 2 + 14))

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            angle_dy = event.angleDelta().y()
            if angle_dy != 0:
                self.zoom_step_requested.emit(1 if angle_dy > 0 else -1)
                event.accept()
                return
        if self.viewMode() == QListView.ViewMode.IconMode and _handle_grid_wheel_event(self, event):
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)
