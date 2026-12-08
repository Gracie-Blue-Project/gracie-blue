from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PIL import Image
from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QColorDialog,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
    is_sketch_fabric,
    make_sketch_fabric,
    normalize_hex_color,
)
from gracie_blue.operations.color_harmony import SKETCH_COLOR_PALETTE
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.icons import (
    render_block_icon,
    render_fabric_icon,
    render_fpp_pattern_icon,
    render_ui_icon,
)
from gracie_blue.ui.theme import ThemeName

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
                img.thumbnail((self._size * 2, self._size * 2), Image.Resampling.LANCZOS)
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

    def set_icon_size(self, size: int) -> None:
        if self._icon_size != size:
            self._icon_size = size
            self._icon_cache.clear()
            self._solid_cache.clear()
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
        self._key_to_rows.clear()
        for row, fab in enumerate(self._fabrics):
            thumb_src = fab.thumb_path or fab.image_path
            if thumb_src:
                key = f"{thumb_src}@{self._icon_size}"
                self._key_to_rows.setdefault(key, []).append(row)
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
        thumb_src = fab.thumb_path or fab.image_path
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


class _VirtualizedFabricView(QListView):
    """QListView exposing count(), fast batched icon/list switching, and responsive wheel scroll."""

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
        if enabled:
            self.setViewMode(QListView.ViewMode.IconMode)
            self.setResizeMode(QListView.ResizeMode.Adjust)
            self.setMovement(QListView.Movement.Static)
            self.setWrapping(True)
            self.setIconSize(QSize(44, 44))
            self.setGridSize(QSize(72, 68))
            self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.verticalScrollBar().setSingleStep(34)
        else:
            self.setViewMode(QListView.ViewMode.ListMode)
            self.setWrapping(False)
            self.setIconSize(QSize(28, 28))
            self.setGridSize(QSize())
            self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.verticalScrollBar().setSingleStep(28)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.viewMode() == QListView.ViewMode.IconMode and _handle_grid_wheel_event(self, event):
            return
        super().wheelEvent(event)


class AssetPaletteWidget(QWidget):
    """Sidebar palette for selecting block templates and high-volume fabric swatches."""

    block_selected = Signal(object)  # Block
    fabric_selected = Signal(object)  # Fabric
    add_fabric_requested = Signal()
    batch_import_requested = Signal()
    manage_stash_requested = Signal(object)  # Fabric | None
    quick_stash_add_requested = Signal(
        object, str, float, float, int
    )  # Fabric, cut_kind, width_in, length_in, qty
    extract_palette_requested = Signal(object)  # Fabric
    find_closest_fabric_requested = Signal(object)  # Fabric
    match_quilt_sketch_colors_requested = Signal()
    fabric_favorite_toggled = Signal(object, bool)  # Fabric, is_favorite
    design_block_requested = Signal()
    edit_block_requested = Signal(object)  # Block
    delete_block_requested = Signal(object)  # Block
    use_block_requested = Signal(object)  # Block
    fill_with_block_requested = Signal(object)  # Block
    export_block_requested = Signal(object)  # Block
    fpp_pattern_selected = Signal(object)  # FPPPattern
    design_fpp_requested = Signal()
    edit_fpp_requested = Signal(object)  # FPPPattern
    delete_fpp_requested = Signal(object)  # FPPPattern
    place_fpp_requested = Signal(object)  # FPPPattern
    export_fpp_pdf_requested = Signal(object)  # FPPPattern

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._blocks: list[Block] = []
        self._fpp_patterns: list[FPPPattern] = []
        self._all_fabrics: list[Fabric] = []
        self._library_repo: LibraryRepository | None = None
        self._doc_fabric_lib_ids: set[int] = set()
        self._stash_yards: dict[int, float] = {}
        self._syncing_filters: bool = False
        self._dark_mode: bool = False
        self._block_icon_cache: dict[tuple[int, int], QIcon] = {}
        self._fpp_icon_cache: dict[tuple[int, int], QIcon] = {}
        self._custom_sketch_colors: list[Fabric] = []

        # Blocks section
        blocks_container = QWidget()
        blocks_layout = QVBoxLayout(blocks_container)
        blocks_layout.setContentsMargins(6, 6, 6, 4)
        blocks_layout.setSpacing(4)

        blocks_header_row = QHBoxLayout()
        blocks_header_row.setContentsMargins(0, 0, 0, 0)
        blocks_header_row.setSpacing(3)
        self.blocks_header = QLabel("Blocks")
        self.blocks_header.setStyleSheet("font-weight: 600;")

        self.block_grid_mode_button = self._make_icon_button(
            "Toggle Block View — switch between visual block grid and compact list",
            checkable=True,
        )
        self.block_grid_mode_button.toggled.connect(self._on_block_grid_mode_toggled)

        self.design_block_button = self._make_icon_button(
            "Design New Block (Ctrl+B) — open the Block Designer to create a custom block"
        )
        self.design_block_button.clicked.connect(self.design_block_requested.emit)

        self.edit_block_button = self._make_icon_button(
            "Edit / Duplicate Block — open the selected block in the Block Designer"
        )
        self.edit_block_button.clicked.connect(self._on_edit_block_clicked)

        self.delete_block_button = self._make_icon_button(
            "Delete Custom Block — remove the selected custom block from your library"
        )
        self.delete_block_button.clicked.connect(self._on_delete_block_clicked)

        blocks_header_row.addWidget(self.blocks_header)
        blocks_header_row.addStretch(1)
        blocks_header_row.addWidget(self.block_grid_mode_button)
        blocks_header_row.addWidget(self.design_block_button)
        blocks_header_row.addWidget(self.edit_block_button)
        blocks_header_row.addWidget(self.delete_block_button)

        self.block_search_edit = QLineEdit()
        self.block_search_edit.setPlaceholderText("Search blocks (e.g. star, log cabin)…")
        self.block_search_edit.setToolTip("Filter blocks by name")
        self.block_search_edit.setClearButtonEnabled(True)
        self.block_search_edit.textChanged.connect(self._apply_block_filter)

        block_controls_row = QHBoxLayout()
        block_controls_row.setContentsMargins(0, 0, 0, 0)
        block_controls_row.setSpacing(4)

        self.block_filter_combo = QComboBox()
        self.block_filter_combo.setToolTip(
            "Filter blocks by type (Custom, Curved, Stars, or Simple)"
        )
        self.block_filter_combo.addItem("All Blocks", "all")
        self.block_filter_combo.addItem("Custom Blocks", "custom")
        self.block_filter_combo.addItem("Rectangular Blocks", "rectangular")
        self.block_filter_combo.addItem("Polygon (Hex / 60°)", "polygon")
        self.block_filter_combo.addItem("Curved Blocks", "curved")
        self.block_filter_combo.addItem("Stars", "stars")
        self.block_filter_combo.addItem("Simple (≤ 6 Patches)", "simple")
        self.block_filter_combo.currentIndexChanged.connect(self._apply_block_filter)

        self.block_sort_combo = QComboBox()
        self.block_sort_combo.setToolTip(
            "Sort visible blocks by name, patch count, or custom first"
        )
        self.block_sort_combo.addItem("Sort: Default", "default")
        self.block_sort_combo.addItem("Sort: Name (A–Z)", "name")
        self.block_sort_combo.addItem("Sort: Simple → Detailed", "patches_asc")
        self.block_sort_combo.addItem("Sort: Detailed → Simple", "patches_desc")
        self.block_sort_combo.addItem("Sort: Custom First", "custom_first")
        self.block_sort_combo.currentIndexChanged.connect(self._apply_block_filter)

        block_controls_row.addWidget(self.block_filter_combo, 1)
        block_controls_row.addWidget(self.block_sort_combo, 1)

        self.block_list = _SmoothPaletteListWidget()
        self.block_list.setIconSize(QSize(44, 44))
        self.block_list.setSpacing(2)
        self.block_list.setUniformItemSizes(True)
        self.block_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.block_list.customContextMenuRequested.connect(self._on_block_context_menu)
        blocks_layout.addLayout(blocks_header_row)
        blocks_layout.addWidget(self.block_search_edit)
        blocks_layout.addLayout(block_controls_row)
        blocks_layout.addWidget(self.block_list)

        # FPP Library tab (parallel to Blocks tab)
        fpp_container = QWidget()
        fpp_layout = QVBoxLayout(fpp_container)
        fpp_layout.setContentsMargins(6, 6, 6, 4)
        fpp_layout.setSpacing(4)

        fpp_header_row = QHBoxLayout()
        fpp_header_row.setContentsMargins(0, 0, 0, 0)
        fpp_header_row.setSpacing(3)
        self.fpp_header = QLabel("FPP Patterns")
        self.fpp_header.setStyleSheet("font-weight: 600;")

        self.fpp_grid_mode_button = self._make_icon_button(
            "Toggle FPP View — switch between visual FPP grid and compact list",
            checkable=True,
        )
        self.fpp_grid_mode_button.toggled.connect(self._on_fpp_grid_mode_toggled)

        self.design_fpp_button = self._make_icon_button(
            "New FPP Pattern — open the FPP Designer Workshop to draft a paper-pieced design"
        )
        self.design_fpp_button.clicked.connect(self.design_fpp_requested.emit)

        self.edit_fpp_button = self._make_icon_button(
            "Edit FPP Pattern — open the selected FPP pattern in the FPP Designer Workshop"
        )
        self.edit_fpp_button.clicked.connect(self._on_edit_fpp_clicked)

        self.place_fpp_button = self._make_icon_button(
            "Place on Quilt — add the selected FPP pattern as an FPP layer on the current quilt"
        )
        self.place_fpp_button.clicked.connect(self._on_place_fpp_clicked)

        self.delete_fpp_button = self._make_icon_button(
            "Delete Custom FPP Pattern — remove the selected custom FPP pattern from your library"
        )
        self.delete_fpp_button.clicked.connect(self._on_delete_fpp_clicked)

        fpp_header_row.addWidget(self.fpp_header)
        fpp_header_row.addStretch(1)
        fpp_header_row.addWidget(self.fpp_grid_mode_button)
        fpp_header_row.addWidget(self.design_fpp_button)
        fpp_header_row.addWidget(self.edit_fpp_button)
        fpp_header_row.addWidget(self.place_fpp_button)
        fpp_header_row.addWidget(self.delete_fpp_button)

        self.fpp_search_edit = QLineEdit()
        self.fpp_search_edit.setPlaceholderText("Search FPP patterns (e.g. geese, heart, tree)…")
        self.fpp_search_edit.setToolTip("Filter Foundation Paper Piecing patterns by name")
        self.fpp_search_edit.setClearButtonEnabled(True)
        self.fpp_search_edit.textChanged.connect(self._apply_fpp_filter)

        fpp_controls_row = QHBoxLayout()
        fpp_controls_row.setContentsMargins(0, 0, 0, 0)
        fpp_controls_row.setSpacing(4)

        self.fpp_filter_combo = QComboBox()
        self.fpp_filter_combo.setToolTip(
            "Filter FPP patterns by custom status or section count"
        )
        self.fpp_filter_combo.addItem("All Patterns", "all")
        self.fpp_filter_combo.addItem("Custom Patterns", "custom")
        self.fpp_filter_combo.addItem("Multi-Section", "multi_section")
        self.fpp_filter_combo.addItem("Single-Section", "single_section")
        self.fpp_filter_combo.currentIndexChanged.connect(self._apply_fpp_filter)

        self.fpp_sort_combo = QComboBox()
        self.fpp_sort_combo.setToolTip(
            "Sort visible FPP patterns by name, piece count, or custom first"
        )
        self.fpp_sort_combo.addItem("Sort: Default", "default")
        self.fpp_sort_combo.addItem("Sort: Name (A–Z)", "name")
        self.fpp_sort_combo.addItem("Sort: Few → Many Pieces", "pieces_asc")
        self.fpp_sort_combo.addItem("Sort: Many → Few Pieces", "pieces_desc")
        self.fpp_sort_combo.addItem("Sort: Custom First", "custom_first")
        self.fpp_sort_combo.currentIndexChanged.connect(self._apply_fpp_filter)

        fpp_controls_row.addWidget(self.fpp_filter_combo, 1)
        fpp_controls_row.addWidget(self.fpp_sort_combo, 1)

        self.fpp_list = _SmoothPaletteListWidget()
        self.fpp_list.setIconSize(QSize(44, 44))
        self.fpp_list.setSpacing(2)
        self.fpp_list.setUniformItemSizes(True)
        self.fpp_list.itemDoubleClicked.connect(lambda _it: self._on_place_fpp_clicked())
        self.fpp_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.fpp_list.customContextMenuRequested.connect(self._on_fpp_context_menu)
        fpp_layout.addLayout(fpp_header_row)
        fpp_layout.addWidget(self.fpp_search_edit)
        fpp_layout.addLayout(fpp_controls_row)
        fpp_layout.addWidget(self.fpp_list)

        self.upper_tabs = QTabWidget()
        self.upper_tabs.setDocumentMode(True)
        self.upper_tabs.addTab(blocks_container, "Blocks")
        self.upper_tabs.addTab(fpp_container, "FPP")

        # Fabrics section (virtualized high-volume list/grid + instant FTS5 search & sort)
        fabrics_container = QWidget()
        fabrics_layout = QVBoxLayout(fabrics_container)
        fabrics_layout.setContentsMargins(6, 4, 6, 6)
        fabrics_layout.setSpacing(4)

        fabrics_header_row = QHBoxLayout()
        fabrics_header_row.setContentsMargins(0, 0, 0, 0)
        fabrics_header_row.setSpacing(3)
        self.fabrics_header = QLabel("Fabrics")
        self.fabrics_header.setStyleSheet("font-weight: 600;")

        self.favorite_button = self._make_icon_button(
            "Toggle Favorite — star or unstar the selected fabric for quick filtering",
            checkable=True,
        )
        self.favorite_button.clicked.connect(self._on_favorite_clicked)

        self.grid_mode_button = self._make_icon_button(
            "Toggle Swatch View — switch between visual swatch grid and compact list",
            checkable=True,
        )
        self.grid_mode_button.toggled.connect(self._on_grid_mode_toggled)

        self.add_fabric_button = self._make_icon_button(
            "Add Fabric Swatch — create a solid fabric or import and calibrate a swatch image"
        )
        self.add_fabric_button.clicked.connect(self.add_fabric_requested.emit)

        self.batch_import_button = self._make_icon_button(
            "Batch Import Fabrics — import a folder of swatches or a solids CSV/JSON color card"
        )
        self.batch_import_button.clicked.connect(self.batch_import_requested.emit)

        self.stash_button = self._make_icon_button(
            "Personal Fabric Stash — view and manage owned yardage, pre-cuts, and remnants"
        )
        self.stash_button.clicked.connect(
            lambda: self.manage_stash_requested.emit(self.selected_fabric())
        )
        self._refresh_icons()

        fabrics_header_row.addWidget(self.fabrics_header)
        fabrics_header_row.addStretch(1)
        fabrics_header_row.addWidget(self.favorite_button)
        fabrics_header_row.addWidget(self.grid_mode_button)
        fabrics_header_row.addWidget(self.stash_button)
        fabrics_header_row.addWidget(self.add_fabric_button)
        fabrics_header_row.addWidget(self.batch_import_button)

        # Search input
        self.fabric_search_edit = QLineEdit()
        self.fabric_search_edit.setPlaceholderText("Search fabrics, brands, tags…")
        self.fabric_search_edit.setToolTip(
            "Search fabrics by name, manufacturer, collection, notes, or tags"
        )
        self.fabric_search_edit.setClearButtonEnabled(True)
        self.fabric_search_edit.textChanged.connect(self._apply_fabric_filters)

        # Filter + Sort row
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(4)

        self.fabric_filter_combo = QComboBox()
        self.fabric_filter_combo.setToolTip(
            "Filter fabrics by stash status, favorites, quilt usage, or fabric type"
        )
        self.fabric_filter_combo.addItem("All Fabrics", "all")
        self.fabric_filter_combo.addItem("In My Stash", "in_stash")
        self.fabric_filter_combo.addItem("★ Favorites", "favorites")
        self.fabric_filter_combo.addItem("Used in Quilt", "in_quilt")
        self.fabric_filter_combo.addItem("Solids", "type:solid")
        self.fabric_filter_combo.addItem("Prints", "type:print")
        self.fabric_filter_combo.addItem("Batiks", "type:batik")
        self.fabric_filter_combo.addItem("Blenders", "type:blender")
        self.fabric_filter_combo.addItem("Widebacks", "type:wideback")
        self.fabric_filter_combo.currentIndexChanged.connect(self._apply_fabric_filters)

        self.fabric_sort_combo = QComboBox()
        self.fabric_sort_combo.setToolTip("Sort visible fabrics by name, color hue, or brightness")
        self.fabric_sort_combo.addItem("Sort: Default", "id")
        self.fabric_sort_combo.addItem("Sort: Name", "name")
        self.fabric_sort_combo.addItem("Sort: Hue", "hue")
        self.fabric_sort_combo.addItem("Sort: Light → Dark", "value_desc")
        self.fabric_sort_combo.addItem("Sort: Dark → Light", "value_asc")
        self.fabric_sort_combo.currentIndexChanged.connect(self._apply_fabric_filters)

        filter_row.addWidget(self.fabric_filter_combo, 1)
        filter_row.addWidget(self.fabric_sort_combo, 1)

        # Secondary Tag / Brand filter row
        meta_filter_row = QHBoxLayout()
        meta_filter_row.setContentsMargins(0, 0, 0, 0)
        meta_filter_row.setSpacing(4)

        self.fabric_mfr_combo = QComboBox()
        self.fabric_mfr_combo.setToolTip("Filter fabrics by manufacturer or brand")
        self.fabric_mfr_combo.addItem("All Brands", "")
        self.fabric_mfr_combo.currentIndexChanged.connect(self._apply_fabric_filters)

        self.fabric_tag_combo = QComboBox()
        self.fabric_tag_combo.setToolTip("Filter fabrics by tag")
        self.fabric_tag_combo.addItem("All Tags", "")
        self.fabric_tag_combo.currentIndexChanged.connect(self._apply_fabric_filters)

        meta_filter_row.addWidget(self.fabric_mfr_combo, 1)
        meta_filter_row.addWidget(self.fabric_tag_combo, 1)

        self.fabric_model = FabricListModel(self, icon_size=28)
        self.fabric_list = _VirtualizedFabricView(self)
        self.fabric_list.setModel(self.fabric_model)
        self.fabric_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.fabric_list.customContextMenuRequested.connect(self._on_fabric_context_menu)

        fabrics_layout.addLayout(fabrics_header_row)
        fabrics_layout.addWidget(self.fabric_search_edit)
        fabrics_layout.addLayout(filter_row)
        fabrics_layout.addLayout(meta_filter_row)
        fabrics_layout.addWidget(self.fabric_list)

        # Sketch Colors tab (parallel to Fabrics tab in the lower fills dock)
        colors_container = QWidget()
        colors_layout = QVBoxLayout(colors_container)
        colors_layout.setContentsMargins(6, 6, 6, 6)
        colors_layout.setSpacing(5)

        colors_header_row = QHBoxLayout()
        colors_header_row.setContentsMargins(0, 0, 0, 0)
        colors_header_row.setSpacing(4)
        self.colors_header = QLabel("Sketch Colors")
        self.colors_header.setStyleSheet("font-weight: 600;")
        self.pick_sketch_color_button = QPushButton("+ Pick Color…")
        self.pick_sketch_color_button.setToolTip(
            "Pick any custom ideal color from the color wheel to add to your Sketch Palette"
        )
        self.pick_sketch_color_button.clicked.connect(self._on_pick_custom_sketch_color)
        colors_header_row.addWidget(self.colors_header)
        colors_header_row.addStretch(1)
        colors_header_row.addWidget(self.pick_sketch_color_button)

        self.sketch_color_list = _SmoothPaletteListWidget()
        self.sketch_color_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.sketch_color_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.sketch_color_list.setMovement(QListWidget.Movement.Static)
        self.sketch_color_list.setWrapping(True)
        self.sketch_color_list.setUniformItemSizes(True)
        self.sketch_color_list.setIconSize(QSize(32, 32))
        self.sketch_color_list.setGridSize(QSize(44, 42))
        self.sketch_color_list.setSpacing(2)
        self.sketch_color_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.sketch_color_list.verticalScrollBar().setSingleStep(40)
        self.sketch_color_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.sketch_color_list.customContextMenuRequested.connect(
            self._on_sketch_color_context_menu
        )
        self.sketch_color_list.currentItemChanged.connect(self._on_sketch_color_changed)

        sketch_actions_row = QHBoxLayout()
        sketch_actions_row.setContentsMargins(0, 0, 0, 0)
        sketch_actions_row.setSpacing(4)
        self.find_closest_color_button = QPushButton("Find Closest Fabric…")
        self.find_closest_color_button.setToolTip(
            "Find the closest matching real library or stash fabric for the selected sketch color"
        )
        self.find_closest_color_button.clicked.connect(self._on_find_closest_sketch_clicked)
        self.match_all_sketch_button = QPushButton("Match Quilt…")
        self.match_all_sketch_button.setToolTip(
            "Match every sketch color currently used on the quilt to real library or stash fabrics"
        )
        self.match_all_sketch_button.clicked.connect(
            self.match_quilt_sketch_colors_requested.emit
        )
        sketch_actions_row.addWidget(self.find_closest_color_button, 1)
        sketch_actions_row.addWidget(self.match_all_sketch_button)

        colors_layout.addLayout(colors_header_row)
        colors_layout.addWidget(self.sketch_color_list, 1)
        colors_layout.addLayout(sketch_actions_row)

        self.lower_tabs = QTabWidget()
        self.lower_tabs.setDocumentMode(True)
        self.lower_tabs.addTab(fabrics_container, "Fabrics")
        self.lower_tabs.addTab(colors_container, "Colors")
        self.lower_tabs.currentChanged.connect(self._on_lower_tab_changed)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.upper_tabs)
        splitter.addWidget(self.lower_tabs)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.addWidget(splitter)

        self._rebuild_sketch_color_list()

        self.block_list.currentItemChanged.connect(self._on_block_changed)
        self.fpp_list.currentItemChanged.connect(self._on_fpp_changed)
        self.fabric_list.selectionModel().currentChanged.connect(self._on_fabric_row_changed)

    def set_library_context(
        self,
        repo: LibraryRepository | None,
        *,
        document_fabric_ids: set[int] | None = None,
    ) -> None:
        """Bind SQLite LibraryRepository for instant FTS5 filtering on 5,000+ fabrics."""
        self._library_repo = repo
        self._doc_fabric_lib_ids = set(document_fabric_ids or ())
        self._refresh_filter_dropdowns()

    def set_document_fabric_ids(self, document_fabric_ids: set[int]) -> None:
        self._doc_fabric_lib_ids = set(document_fabric_ids)
        if self.fabric_filter_combo.currentData() == "in_quilt":
            self._apply_fabric_filters()

    def set_stash_summary(self, stash_yards: dict[int, float]) -> None:
        """Update inline stash badges and refresh if Design-From-Stash filter is active."""
        self._stash_yards = dict(stash_yards)
        self.fabric_model.set_stash_summary(self._stash_yards)
        if self.fabric_filter_combo.currentData() == "in_stash":
            self._apply_fabric_filters()

    def set_assets(self, blocks: list[Block], fabrics: list[Fabric]) -> None:
        prev_block_name = self.selected_block().name if self.selected_block() else None
        prev_fabric_name = self.selected_fabric().name if self.selected_fabric() else None

        self._blocks = list(blocks)
        self._all_fabrics = list(fabrics)
        self._block_icon_cache.clear()

        self._apply_block_filter(preserve_block_name=prev_block_name)

        self._refresh_filter_dropdowns()
        self._apply_fabric_filters(preserve_fabric_name=prev_fabric_name)

    def _apply_block_filter(
        self,
        *_args: object,
        preserve_block_name: str | None = None,
    ) -> None:
        if preserve_block_name is None:
            cur = self.selected_block()
            preserve_block_name = cur.name if cur is not None else None
        query = self.block_search_edit.text().strip().lower()
        filt = str(self.block_filter_combo.currentData() or "all")
        sort_mode = str(self.block_sort_combo.currentData() or "default")

        curved_keywords = ("drunkard", "orange peel", "clamshell", "dresden", "curvy", "circle")
        visible: list[Block] = []
        for b in self._blocks:
            low = b.name.lower()
            if query and query not in low:
                continue
            if filt == "custom" and b.is_builtin:
                continue
            if filt == "rectangular" and not b.is_rectangular:
                continue
            if filt == "polygon" and not b.is_polygon_block:
                continue
            if filt == "curved" and not (
                any(k in low for k in curved_keywords)
                or any(len(p.points) > 8 for p in b.patches)
            ):
                continue
            if filt == "stars" and "star" not in low and "compass" not in low:
                continue
            if filt == "simple" and len(b.patches) > 6:
                continue
            visible.append(b)

        if sort_mode == "name":
            visible.sort(key=lambda b: b.name.lower())
        elif sort_mode == "patches_asc":
            visible.sort(key=lambda b: (len(b.patches), b.name.lower()))
        elif sort_mode == "patches_desc":
            visible.sort(key=lambda b: (-len(b.patches), b.name.lower()))
        elif sort_mode == "custom_first":
            visible.sort(key=lambda b: (1 if b.is_builtin else 0, b.name.lower()))

        if len(visible) == len(self._blocks):
            self.blocks_header.setText(f"Blocks ({len(self._blocks)})")
        else:
            self.blocks_header.setText(f"Blocks ({len(visible)}/{len(self._blocks)})")

        icon_px = 52 if self.block_grid_mode_button.isChecked() else 44
        self.block_list.blockSignals(True)
        self.block_list.clear()
        selected_block_row = 0
        for idx, block in enumerate(visible):
            cache_key = (
                id(block),
                icon_px,
                block.grid_cols,
                block.grid_rows,
                block.geometry_family,
            )
            icon = self._block_icon_cache.get(cache_key)
            if icon is None:
                icon = render_block_icon(block, icon_px)
                self._block_icon_cache[cache_key] = icon
            item = QListWidgetItem(icon, block.name)
            item.setData(Qt.ItemDataRole.UserRole, block)
            ratio_note = (
                f", {block.aspect_label()}"
                if (block.is_rectangular or block.is_polygon_block)
                else ""
            )
            tip_parts = [f"{block.name} ({len(block.patches)} patches{ratio_note})"]
            eff_sugg = block.effective_suggested_size_in()
            eff_min = block.effective_min_size_in()

            def _fmt_sz(pair: tuple[float, float]) -> str:
                w, h = pair
                return f'{w:g}"' if abs(w - h) < 1e-4 else f'{w:g}" × {h:g}"'

            if eff_sugg is not None and eff_min is not None:
                tip_parts.append(
                    f"Suggested: {_fmt_sz(eff_sugg)} (Min: {_fmt_sz(eff_min)})"
                )
            elif eff_sugg is not None:
                tip_parts.append(f"Suggested: {_fmt_sz(eff_sugg)}")
            elif eff_min is not None:
                tip_parts.append(f"Min: {_fmt_sz(eff_min)}")
            item.setToolTip("  •  ".join(tip_parts))
            self.block_list.addItem(item)
            if preserve_block_name is not None and block.name == preserve_block_name:
                selected_block_row = idx
        if visible:
            self.block_list.setCurrentRow(selected_block_row)
        self.block_list.blockSignals(False)
        self._update_block_buttons()
        new_cur = self.selected_block()
        if new_cur is not None and new_cur.name != preserve_block_name:
            self.block_selected.emit(new_cur)

    def set_fpp_patterns(self, patterns: list[FPPPattern]) -> None:
        prev_name = self.selected_fpp_pattern().name if self.selected_fpp_pattern() else None
        self._fpp_patterns = list(patterns)
        self._fpp_icon_cache.clear()
        self._apply_fpp_filter(preserve_name=prev_name)

    def _apply_fpp_filter(
        self,
        *_args: object,
        preserve_name: str | None = None,
    ) -> None:
        if preserve_name is None:
            cur = self.selected_fpp_pattern()
            preserve_name = cur.name if cur is not None else None
        query = self.fpp_search_edit.text().strip().lower()
        filt = str(self.fpp_filter_combo.currentData() or "all")
        sort_mode = str(self.fpp_sort_combo.currentData() or "default")

        visible: list[FPPPattern] = []
        for p in self._fpp_patterns:
            if query and query not in p.name.lower() and query not in p.notes.lower():
                continue
            if filt == "custom" and p.is_builtin:
                continue
            if filt == "multi_section" and len(p.sections) < 2:
                continue
            if filt == "single_section" and len(p.sections) != 1:
                continue
            visible.append(p)

        if sort_mode == "name":
            visible.sort(key=lambda p: p.name.lower())
        elif sort_mode == "pieces_asc":
            visible.sort(key=lambda p: (p.total_piece_count, p.name.lower()))
        elif sort_mode == "pieces_desc":
            visible.sort(key=lambda p: (-p.total_piece_count, p.name.lower()))
        elif sort_mode == "custom_first":
            visible.sort(key=lambda p: (1 if p.is_builtin else 0, p.name.lower()))

        if len(visible) == len(self._fpp_patterns):
            self.fpp_header.setText(f"FPP Patterns ({len(self._fpp_patterns)})")
        else:
            self.fpp_header.setText(f"FPP Patterns ({len(visible)}/{len(self._fpp_patterns)})")

        icon_px = 52 if self.fpp_grid_mode_button.isChecked() else 44
        self.fpp_list.blockSignals(True)
        self.fpp_list.clear()
        sel_row = 0
        for idx, pat in enumerate(visible):
            sec_str = ", ".join(pat.section_labels) or "A"
            cache_key = (id(pat), icon_px)
            icon = self._fpp_icon_cache.get(cache_key)
            if icon is None:
                icon = render_fpp_pattern_icon(pat, icon_px)
                self._fpp_icon_cache[cache_key] = icon
            item = QListWidgetItem(icon, pat.name)
            item.setData(Qt.ItemDataRole.UserRole, pat)
            item.setToolTip(
                f'{pat.name} ({pat.width_in:g}" × {pat.height_in:g}", '
                f"{len(pat.sections)} section(s): {sec_str}, {pat.total_piece_count} pieces)\n"
                "Double-click to place on quilt canvas."
            )
            self.fpp_list.addItem(item)
            if preserve_name is not None and pat.name == preserve_name:
                sel_row = idx
        if visible:
            self.fpp_list.setCurrentRow(sel_row)
        self.fpp_list.blockSignals(False)
        self._update_fpp_buttons()

    def selected_fpp_pattern(self) -> FPPPattern | None:
        item = self.fpp_list.currentItem()
        if item is None:
            return None
        pat = item.data(Qt.ItemDataRole.UserRole)
        return pat if isinstance(pat, FPPPattern) else None

    def _update_fpp_buttons(self) -> None:
        pat = self.selected_fpp_pattern()
        self.edit_fpp_button.setEnabled(pat is not None)
        self.place_fpp_button.setEnabled(pat is not None)
        self.delete_fpp_button.setEnabled(
            pat is not None and not pat.is_builtin and pat.source_library_id is not None
        )

    def _refresh_filter_dropdowns(self) -> None:
        self._syncing_filters = True
        try:
            prev_mfr = self.fabric_mfr_combo.currentData() or ""
            prev_tag = self.fabric_tag_combo.currentData() or ""

            if self._library_repo is not None:
                mfrs = self._library_repo.list_manufacturers()
                tags = self._library_repo.list_tags()
            else:
                mfrs = sorted(
                    {f.manufacturer for f in self._all_fabrics if f.manufacturer},
                    key=str.lower,
                )
                tags = sorted(
                    {t for f in self._all_fabrics for t in f.tags},
                    key=str.lower,
                )

            self.fabric_mfr_combo.clear()
            self.fabric_mfr_combo.addItem("All Brands", "")
            for m in mfrs:
                self.fabric_mfr_combo.addItem(m, m)
            m_idx = self.fabric_mfr_combo.findData(prev_mfr)
            self.fabric_mfr_combo.setCurrentIndex(m_idx if m_idx >= 0 else 0)

            self.fabric_tag_combo.clear()
            self.fabric_tag_combo.addItem("All Tags", "")
            for t in tags:
                self.fabric_tag_combo.addItem(f"#{t}", t)
            t_idx = self.fabric_tag_combo.findData(prev_tag)
            self.fabric_tag_combo.setCurrentIndex(t_idx if t_idx >= 0 else 0)
        finally:
            self._syncing_filters = False

    def _apply_fabric_filters(
        self,
        *_args: object,
        preserve_fabric_name: str | None = None,
    ) -> None:
        if self._syncing_filters:
            return
        if preserve_fabric_name is None:
            cur = self.selected_fabric()
            preserve_fabric_name = cur.name if cur is not None else None

        search = self.fabric_search_edit.text().strip()
        flt = str(self.fabric_filter_combo.currentData() or "all")
        sort_by = str(self.fabric_sort_combo.currentData() or "id")
        mfr = str(self.fabric_mfr_combo.currentData() or "") or None
        tag = str(self.fabric_tag_combo.currentData() or "") or None

        favorites_only = flt == "favorites"
        in_stash_only = flt == "in_stash"
        ftype = flt.split(":", 1)[1] if flt.startswith("type:") else None
        lib_ids = self._doc_fabric_lib_ids if flt == "in_quilt" else None

        if self._library_repo is not None:
            filtered = self._library_repo.query_fabrics(
                search=search,
                manufacturer=mfr,
                fabric_type=ftype,
                tag=tag,
                favorites_only=favorites_only,
                in_stash_only=in_stash_only,
                library_ids=lib_ids,
                sort_by=sort_by,
            )
        else:
            filtered = self._filter_in_memory(
                search=search,
                manufacturer=mfr,
                fabric_type=ftype,
                tag=tag,
                favorites_only=favorites_only,
                in_stash_only=in_stash_only,
                library_ids=lib_ids,
                sort_by=sort_by,
            )

        self.fabric_model.set_fabrics(filtered)
        total = (
            self._library_repo.count_fabrics()
            if self._library_repo is not None
            else len(self._all_fabrics)
        )
        if len(filtered) == total:
            self.fabrics_header.setText(f"Fabrics ({total})")
        else:
            self.fabrics_header.setText(f"Fabrics ({len(filtered)}/{total})")

        if filtered:
            target_row = 0
            if preserve_fabric_name is not None:
                found = self.fabric_model.find_row_by_name(preserve_fabric_name)
                if found >= 0:
                    target_row = found
            self.fabric_list.setCurrentIndex(self.fabric_model.index(target_row, 0))
        self._sync_favorite_button()

    def _filter_in_memory(
        self,
        *,
        search: str,
        manufacturer: str | None,
        fabric_type: str | None,
        tag: str | None,
        favorites_only: bool,
        in_stash_only: bool,
        library_ids: set[int] | None,
        sort_by: str,
    ) -> list[Fabric]:
        q = search.lower()
        out: list[Fabric] = []
        for f in self._all_fabrics:
            if manufacturer and f.manufacturer != manufacturer:
                continue
            if fabric_type and f.fabric_type != fabric_type:
                continue
            if favorites_only and not f.is_favorite:
                continue
            if in_stash_only and (
                f.source_library_id is None
                or self._stash_yards.get(f.source_library_id, 0.0) <= 1e-6
            ):
                continue
            if tag and not any(t.lower() == tag.lower() for t in f.tags):
                continue
            if library_ids is not None and f.source_library_id not in library_ids:
                continue
            if q:
                hay = " ".join(
                    [f.name, f.manufacturer or "", f.collection or "", f.notes or "", *f.tags]
                ).lower()
                if q not in hay:
                    continue
            out.append(f)

        if sort_by == "name":
            out.sort(key=lambda f: f.name.lower())
        elif sort_by == "hue":
            out.sort(key=lambda f: (f.color_hue or 0.0, -(f.color_value or 50.0), f.name.lower()))
        elif sort_by == "value_asc":
            out.sort(key=lambda f: (f.color_value or 50.0, f.name.lower()))
        elif sort_by == "value_desc":
            out.sort(key=lambda f: (-(f.color_value or 50.0), f.name.lower()))
        return out

    def selected_block(self) -> Block | None:
        item = self.block_list.currentItem()
        if item is None:
            return None
        block = item.data(Qt.ItemDataRole.UserRole)
        return block if isinstance(block, Block) else None

    def selected_fabric(self) -> Fabric | None:
        if self.lower_tabs.currentIndex() == 1:
            return self.selected_sketch_color()
        idx = self.fabric_list.currentIndex()
        if not idx.isValid():
            return None
        return self.fabric_model.fabric_at(idx.row())

    def selected_sketch_color(self) -> Fabric | None:
        item = self.sketch_color_list.currentItem()
        if item is None:
            return None
        fab = item.data(Qt.ItemDataRole.UserRole)
        return fab if isinstance(fab, Fabric) else None

    def _rebuild_sketch_color_list(self, *, select_hex: str | None = None) -> None:
        prev = self.selected_sketch_color()
        target_hex = (
            normalize_hex_color(select_hex)
            if select_hex
            else (prev.color_hex if prev is not None else None)
        )
        self.sketch_color_list.blockSignals(True)
        self.sketch_color_list.clear()
        seen_hex: set[str] = set()
        combined: list[Fabric] = []
        for custom in self._custom_sketch_colors:
            hx = normalize_hex_color(custom.color_hex)
            if hx not in seen_hex:
                seen_hex.add(hx)
                combined.append(custom)
        for cname, chex in SKETCH_COLOR_PALETTE:
            hx = normalize_hex_color(chex)
            if hx not in seen_hex:
                seen_hex.add(hx)
                combined.append(make_sketch_fabric(hx, f"Sketch: {cname}"))

        sel_row = 0
        for idx, fab in enumerate(combined):
            item = QListWidgetItem(render_fabric_icon(fab, 32), "")
            item.setToolTip(f"{fab.name} ({fab.color_hex}) — Sketch Color")
            item.setData(Qt.ItemDataRole.UserRole, fab)
            self.sketch_color_list.addItem(item)
            if target_hex is not None and fab.color_hex.upper() == target_hex.upper():
                sel_row = idx
        self.sketch_color_list.blockSignals(False)
        if combined:
            self.sketch_color_list.setCurrentRow(sel_row)

    def add_sketch_color(self, color_hex: str, name: str | None = None) -> Fabric:
        """Add (or select) a custom sketch color in the Colors tab."""
        fab = make_sketch_fabric(color_hex, name)
        norm = fab.color_hex.upper()
        self._custom_sketch_colors = [
            f for f in self._custom_sketch_colors if f.color_hex.upper() != norm
        ]
        self._custom_sketch_colors.insert(0, fab)
        self._rebuild_sketch_color_list(select_hex=norm)
        self.lower_tabs.setCurrentIndex(1)
        self.fabric_selected.emit(fab)
        return fab

    def _on_pick_custom_sketch_color(self) -> None:
        cur = self.selected_sketch_color()
        initial = QColor(cur.color_hex) if cur is not None else QColor("#2B4C7E")
        chosen = QColorDialog.getColor(initial, self, "Pick Sketch Color")
        if chosen.isValid():
            self.add_sketch_color(chosen.name())

    def _on_lower_tab_changed(self, _index: int) -> None:
        fab = self.selected_fabric()
        if fab is not None:
            self.fabric_selected.emit(fab)

    def _on_sketch_color_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        if current is None or self.lower_tabs.currentIndex() != 1:
            return
        fab = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(fab, Fabric):
            self.fabric_selected.emit(fab)

    def _on_find_closest_sketch_clicked(self) -> None:
        fab = self.selected_sketch_color()
        if fab is not None:
            self.find_closest_fabric_requested.emit(fab)

    def _on_sketch_color_context_menu(self, pos: QPoint) -> None:
        item = self.sketch_color_list.itemAt(pos)
        if item is not None:
            self.sketch_color_list.setCurrentItem(item)
        fab = self.selected_sketch_color()
        if fab is None:
            return
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        match_act = QAction("Find Closest Real Fabric…", menu)
        match_act.setToolTip("Search your library and stash for the closest color match")
        match_act.triggered.connect(lambda: self.find_closest_fabric_requested.emit(fab))
        menu.addAction(match_act)
        if any(c.color_hex.upper() == fab.color_hex.upper() for c in self._custom_sketch_colors):
            menu.addSeparator()
            rem_act = QAction("Remove Custom Color", menu)
            rem_act.triggered.connect(lambda: self._remove_custom_sketch_color(fab.color_hex))
            menu.addAction(rem_act)
        menu.exec(self.sketch_color_list.viewport().mapToGlobal(pos))

    def _remove_custom_sketch_color(self, color_hex: str) -> None:
        norm = normalize_hex_color(color_hex).upper()
        self._custom_sketch_colors = [
            c for c in self._custom_sketch_colors if c.color_hex.upper() != norm
        ]
        self._rebuild_sketch_color_list()

    def select_block_by_name(self, name: str) -> bool:
        for row in range(self.block_list.count()):
            item = self.block_list.item(row)
            block = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(block, Block) and block.name == name:
                self.block_list.setCurrentRow(row)
                return True
        if self.block_search_edit.text() or self.block_filter_combo.currentIndex() != 0:
            self.block_search_edit.clear()
            self.block_filter_combo.setCurrentIndex(0)
            for row in range(self.block_list.count()):
                item = self.block_list.item(row)
                block = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(block, Block) and block.name == name:
                    self.block_list.setCurrentRow(row)
                    return True
        return False

    def select_fabric_by_name(self, name: str) -> bool:
        row = self.fabric_model.find_row_by_name(name)
        if row >= 0:
            self.lower_tabs.setCurrentIndex(0)
            self.fabric_list.setCurrentIndex(self.fabric_model.index(row, 0))
            return True
        # Check Sketch Colors tab
        for srow in range(self.sketch_color_list.count()):
            item = self.sketch_color_list.item(srow)
            fab = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(fab, Fabric) and fab.name == name:
                self.lower_tabs.setCurrentIndex(1)
                self.sketch_color_list.setCurrentRow(srow)
                return True
        # If hidden by active filter, clear filter and try once more
        if (
            self.fabric_search_edit.text()
            or self.fabric_filter_combo.currentIndex() != 0
            or self.fabric_mfr_combo.currentIndex() != 0
            or self.fabric_tag_combo.currentIndex() != 0
        ):
            self.clear_fabric_filters()
            row = self.fabric_model.find_row_by_name(name)
            if row >= 0:
                self.lower_tabs.setCurrentIndex(0)
                self.fabric_list.setCurrentIndex(self.fabric_model.index(row, 0))
                return True
        return False

    def select_fabric(self, fabric: Fabric) -> bool:
        """Select a real fabric or sketch color (adding the sketch color if custom)."""
        if is_sketch_fabric(fabric):
            self.add_sketch_color(fabric.color_hex, fabric.name)
            return True
        return self.select_fabric_by_name(fabric.name)

    def clear_fabric_filters(self) -> None:
        self._syncing_filters = True
        try:
            self.fabric_search_edit.clear()
            self.fabric_filter_combo.setCurrentIndex(0)
            self.fabric_mfr_combo.setCurrentIndex(0)
            self.fabric_tag_combo.setCurrentIndex(0)
        finally:
            self._syncing_filters = False
        self._apply_fabric_filters()

    def all_fabrics(self) -> list[Fabric]:
        if self._all_fabrics:
            return list(self._all_fabrics)
        return self.fabric_model.fabrics()

    def visible_fabrics(self) -> list[Fabric]:
        return self.fabric_model.fabrics()

    def secondary_fabric(self) -> Fabric | None:
        """Pick a contrasting companion fabric for multi-slot block placement."""
        pool = self._all_fabrics or self.fabric_model.fabrics()
        primary = self.selected_fabric()
        if not pool:
            return None
        if primary is None:
            return pool[0]

        for fabric in pool:
            if fabric.name == "Kona Snow" and fabric.name != primary.name:
                return fabric
        for fabric in pool:
            if fabric.name != primary.name:
                return fabric
        return primary

    def _update_block_buttons(self) -> None:
        block = self.selected_block()
        self.edit_block_button.setEnabled(block is not None)
        self.delete_block_button.setEnabled(
            block is not None and not block.is_builtin and block.source_library_id is not None
        )

    @staticmethod
    def _make_icon_button(tooltip: str, *, checkable: bool = False) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setCheckable(checkable)
        btn.setToolTip(tooltip)
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 26)
        return btn

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh vector icon colors when switching Light or Dark Studio themes."""
        self._dark_mode = theme == "dark"
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.design_block_button.setIcon(render_ui_icon("plus", size=16, dark_mode=dm))
        self.edit_block_button.setIcon(render_ui_icon("edit", size=16, dark_mode=dm))
        self.delete_block_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self.design_fpp_button.setIcon(render_ui_icon("plus", size=16, dark_mode=dm))
        self.edit_fpp_button.setIcon(render_ui_icon("edit", size=16, dark_mode=dm))
        self.place_fpp_button.setIcon(render_ui_icon("add_layer", size=16, dark_mode=dm))
        self.delete_fpp_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self.stash_button.setIcon(render_ui_icon("stash", size=16, dark_mode=dm))
        self.add_fabric_button.setIcon(render_ui_icon("plus", size=16, dark_mode=dm))
        self.batch_import_button.setIcon(render_ui_icon("batch_folder", size=16, dark_mode=dm))
        self._refresh_toggle_icons()

    def _refresh_toggle_icons(self) -> None:
        dm = self._dark_mode
        star_icon = "star_filled" if self.favorite_button.isChecked() else "star_outline"
        self.favorite_button.setIcon(render_ui_icon(star_icon, size=16, dark_mode=dm))
        view_icon = "list_view" if self.grid_mode_button.isChecked() else "grid_view"
        self.grid_mode_button.setIcon(render_ui_icon(view_icon, size=16, dark_mode=dm))
        blk_icon = "list_view" if self.block_grid_mode_button.isChecked() else "grid_view"
        self.block_grid_mode_button.setIcon(render_ui_icon(blk_icon, size=16, dark_mode=dm))
        fpp_icon = "list_view" if self.fpp_grid_mode_button.isChecked() else "grid_view"
        self.fpp_grid_mode_button.setIcon(render_ui_icon(fpp_icon, size=16, dark_mode=dm))

    @staticmethod
    def _configure_list_widget_grid_mode(widget: QListWidget, enabled: bool) -> None:
        if enabled:
            widget.setViewMode(QListWidget.ViewMode.IconMode)
            widget.setResizeMode(QListWidget.ResizeMode.Adjust)
            widget.setMovement(QListWidget.Movement.Static)
            widget.setWrapping(True)
            widget.setWordWrap(True)
            widget.setIconSize(QSize(52, 52))
            widget.setGridSize(QSize(84, 82))
            widget.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            widget.verticalScrollBar().setSingleStep(40)
        else:
            widget.setViewMode(QListWidget.ViewMode.ListMode)
            widget.setWrapping(False)
            widget.setWordWrap(False)
            widget.setIconSize(QSize(44, 44))
            widget.setGridSize(QSize())
            widget.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            widget.verticalScrollBar().setSingleStep(28)

    def set_block_grid_mode(self, enabled: bool) -> None:
        self.block_grid_mode_button.setChecked(bool(enabled))

    def set_fpp_grid_mode(self, enabled: bool) -> None:
        self.fpp_grid_mode_button.setChecked(bool(enabled))

    def _on_block_grid_mode_toggled(self, enabled: bool) -> None:
        self._configure_list_widget_grid_mode(self.block_list, enabled)
        self._apply_block_filter()
        self._refresh_toggle_icons()

    def _on_fpp_grid_mode_toggled(self, enabled: bool) -> None:
        self._configure_list_widget_grid_mode(self.fpp_list, enabled)
        self._apply_fpp_filter()
        self._refresh_toggle_icons()

    def _sync_favorite_button(self) -> None:
        fab = self.selected_fabric()
        self.favorite_button.blockSignals(True)
        self.favorite_button.setEnabled(fab is not None and fab.source_library_id is not None)
        self.favorite_button.setChecked(bool(fab.is_favorite) if fab is not None else False)
        self.favorite_button.blockSignals(False)
        self._refresh_toggle_icons()

    def _on_favorite_clicked(self, checked: bool) -> None:
        self._refresh_toggle_icons()
        fab = self.selected_fabric()
        if fab is not None and fab.source_library_id is not None:
            self.fabric_favorite_toggled.emit(fab, checked)

    def _on_grid_mode_toggled(self, enabled: bool) -> None:
        self.fabric_list.set_grid_mode(enabled)
        self.fabric_model.set_icon_size(44 if enabled else 28)
        self._refresh_toggle_icons()

    def _on_edit_block_clicked(self) -> None:
        block = self.selected_block()
        if block is not None:
            self.edit_block_requested.emit(block)

    def _on_delete_block_clicked(self) -> None:
        block = self.selected_block()
        if block is not None and not block.is_builtin:
            self.delete_block_requested.emit(block)

    def _on_edit_fpp_clicked(self) -> None:
        pat = self.selected_fpp_pattern()
        if pat is not None:
            self.edit_fpp_requested.emit(pat)

    def _on_place_fpp_clicked(self) -> None:
        pat = self.selected_fpp_pattern()
        if pat is not None:
            self.place_fpp_requested.emit(pat)

    def _on_delete_fpp_clicked(self) -> None:
        pat = self.selected_fpp_pattern()
        if pat is not None and not pat.is_builtin:
            self.delete_fpp_requested.emit(pat)

    def build_block_context_menu(self, block: Block) -> QMenu:
        """Build the right-click context menu for a Block item in the Blocks palette."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        use_act = QAction("Place / Select Block", menu)
        use_act.triggered.connect(lambda: self.use_block_requested.emit(block))
        menu.addAction(use_act)

        fill_act = QAction("Fill Quilt / Empty Cells with Block", menu)
        fill_act.triggered.connect(lambda: self.fill_with_block_requested.emit(block))
        menu.addAction(fill_act)

        menu.addSeparator()
        edit_label = (
            "Customize Copy in Block Designer…"
            if block.is_builtin
            else "Edit in Block Designer…"
        )
        edit_act = QAction(edit_label, menu)
        edit_act.triggered.connect(lambda: self.edit_block_requested.emit(block))
        menu.addAction(edit_act)

        export_act = QAction("Export Block (.gracieblock)…", menu)
        export_act.triggered.connect(lambda: self.export_block_requested.emit(block))
        menu.addAction(export_act)

        if not block.is_builtin and block.source_library_id is not None:
            menu.addSeparator()
            del_act = QAction("Delete Custom Block", menu)
            del_act.triggered.connect(lambda: self.delete_block_requested.emit(block))
            menu.addAction(del_act)
        return menu

    def _on_block_context_menu(self, pos: QPoint) -> None:
        item = self.block_list.itemAt(pos)
        if item is not None:
            self.block_list.setCurrentItem(item)
        block = self.selected_block()
        if block is None:
            return
        menu = self.build_block_context_menu(block)
        menu.exec(self.block_list.viewport().mapToGlobal(pos))

    def _on_fpp_context_menu(self, pos: QPoint) -> None:
        item = self.fpp_list.itemAt(pos)
        if item is not None:
            self.fpp_list.setCurrentItem(item)
        pat = self.selected_fpp_pattern()
        if pat is None:
            return
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        place_act = QAction("Place on Quilt Canvas", menu)
        place_act.triggered.connect(lambda: self.place_fpp_requested.emit(pat))
        menu.addAction(place_act)
        edit_act = QAction("Open in FPP Designer…", menu)
        edit_act.triggered.connect(lambda: self.edit_fpp_requested.emit(pat))
        menu.addAction(edit_act)
        pdf_act = QAction("Export FPP PDF (Assembly Key + Tiled Templates)…", menu)
        pdf_act.triggered.connect(lambda: self.export_fpp_pdf_requested.emit(pat))
        menu.addAction(pdf_act)
        if not pat.is_builtin and pat.source_library_id is not None:
            menu.addSeparator()
            del_act = QAction("Delete Custom FPP Pattern", menu)
            del_act.triggered.connect(lambda: self.delete_fpp_requested.emit(pat))
            menu.addAction(del_act)
        menu.exec(self.fpp_list.viewport().mapToGlobal(pos))

    def _on_fpp_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        self._update_fpp_buttons()
        if current is None:
            return
        pat = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(pat, FPPPattern):
            self.fpp_pattern_selected.emit(pat)

    def _on_block_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        self._update_block_buttons()
        if current is None:
            return
        block = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(block, Block):
            self.block_selected.emit(block)

    def _on_fabric_row_changed(
        self,
        current: QModelIndex,
        _previous: QModelIndex,
    ) -> None:
        self._sync_favorite_button()
        if not current.isValid():
            return
        fabric = self.fabric_model.fabric_at(current.row())
        if fabric is not None:
            self.fabric_selected.emit(fabric)

    def _on_fabric_context_menu(self, pos: QPoint) -> None:
        idx = self.fabric_list.indexAt(pos)
        if idx.isValid():
            self.fabric_list.setCurrentIndex(idx)
        fabric = self.selected_fabric()
        if fabric is None or fabric.source_library_id is None:
            return
        wof = max(20.0, fabric.width_in)
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for label, kind, w, length in (
            ('+ Add Fat Quarter (18" × 22")', "fat_quarter", 22.0, 18.0),
            (f'+ Add ½ Yard ({wof:.0f}" WOF)', "half_yard", wof, 18.0),
            (f'+ Add 1 Yard ({wof:.0f}" WOF)', "yardage", wof, 36.0),
            (f'+ Add 2 Yards ({wof:.0f}" WOF)', "yardage", wof, 72.0),
        ):
            act = QAction(label, menu)
            act.triggered.connect(
                lambda _c=False, f=fabric, k=kind, ww=w, ll=length: (
                    self.quick_stash_add_requested.emit(f, k, ww, ll, 1)
                )
            )
            menu.addAction(act)
        menu.addSeparator()
        manage_act = QAction("Open in Stash Manager…", menu)
        manage_act.triggered.connect(lambda: self.manage_stash_requested.emit(fabric))
        menu.addAction(manage_act)
        pal_act = QAction("Extract Matching Palette…", menu)
        pal_act.setToolTip("Extract dominant colors and suggest coordinating library/stash solids")
        pal_act.triggered.connect(lambda: self.extract_palette_requested.emit(fabric))
        menu.addAction(pal_act)
        closest_act = QAction("Find Closest Fabrics…", menu)
        closest_act.setToolTip(
            "Find the closest color-matched fabrics in your library or personal stash"
        )
        closest_act.triggered.connect(lambda: self.find_closest_fabric_requested.emit(fabric))
        menu.addAction(closest_act)
        fav_label = "Remove from Favorites" if fabric.is_favorite else "Add to Favorites"
        fav_act = QAction(fav_label, menu)
        fav_act.triggered.connect(
            lambda: self.fabric_favorite_toggled.emit(fabric, not fabric.is_favorite)
        )
        menu.addAction(fav_act)
        menu.exec(self.fabric_list.viewport().mapToGlobal(pos))
