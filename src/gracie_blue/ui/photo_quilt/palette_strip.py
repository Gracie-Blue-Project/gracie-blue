"""Interactive selected-fabric palette strip (Lock / Swap / Exclude) & OKLab swap picker."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric
from gracie_blue.operations.photo_quilt import oklab_dist_sq, rgb_tuple_to_oklab
from gracie_blue.operations.photo_quilt.common import _hex_to_rgb
from gracie_blue.ui.textures import load_swatch_pixmap
from gracie_blue.ui.theme import StudioPalette, resolve_parent_palette


def _fabric_swatch_pixmap(fabric: Fabric, size: int = 34) -> QPixmap:
    src = load_swatch_pixmap(fabric.image_path)
    if src is not None and not src.isNull():
        return src.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
    pix = QPixmap(size, size)
    pix.fill(QColor(fabric.color_hex))
    return pix


def _fabric_icon(fabric: Fabric, size: int = 26) -> QIcon:
    pix = _fabric_swatch_pixmap(fabric, size=size)
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, pix, 0, 0, size, size)
    p.end()
    return QIcon(out)


class FabricSwapPickerDialog(QDialog):
    """Pick a replacement fabric from the pool, sorted by OKLab similarity."""

    def __init__(
        self,
        *,
        target_label: str,
        current_fabric: Fabric | None,
        fabric_pool: Sequence[Fabric],
        preferred_names: Sequence[str] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = resolve_parent_palette(parent)
        self._chosen: Fabric | None = None
        self.setWindowTitle(f"Assign Fabric — {target_label}")
        self.resize(390, 440)

        root = QVBoxLayout(self)
        header = QLabel(
            f"Current: <b>{current_fabric.name}</b>"
            if current_fabric is not None
            else "Choose replacement fabric:"
        )
        root.addWidget(header)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter fabrics by name or manufacturer…")
        self.search_edit.textChanged.connect(self._populate)
        root.addWidget(self.search_edit)

        self.list_widget = QListWidget()
        self.list_widget.setIconSize(QSize(26, 26))
        self.list_widget.itemDoubleClicked.connect(lambda _item: self._accept_selected())
        root.addWidget(self.list_widget, 1)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._accept_selected)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        preferred_set = set(preferred_names)
        if current_fabric is not None:
            c_rgb = _hex_to_rgb(current_fabric.color_hex)
            c_lab = rgb_tuple_to_oklab((float(c_rgb[0]), float(c_rgb[1]), float(c_rgb[2])))

            def _sort_key(fab: Fabric) -> tuple[int, float, str]:
                rgb = _hex_to_rgb(fab.color_hex)
                lab = rgb_tuple_to_oklab((float(rgb[0]), float(rgb[1]), float(rgb[2])))
                in_pal = 0 if fab.name in preferred_set else 1
                return (in_pal, oklab_dist_sq(c_lab, lab), fab.name.lower())

            self._sorted_pool = sorted(fabric_pool, key=_sort_key)
        else:
            self._sorted_pool = sorted(
                fabric_pool,
                key=lambda f: (0 if f.name in preferred_set else 1, f.name.lower()),
            )
        self._preferred_set = preferred_set
        self._populate("")

    def _populate(self, text: str) -> None:
        q = text.strip().lower()
        self.list_widget.clear()
        for fab in self._sorted_pool:
            hay = f"{fab.name} {fab.manufacturer or ''} {fab.collection or ''}".lower()
            if q and q not in hay:
                continue
            tag = " [In Palette]" if fab.name in self._preferred_set else ""
            item = QListWidgetItem(_fabric_icon(fab), f"{fab.name}{tag}")
            item.setData(Qt.ItemDataRole.UserRole, fab)
            self.list_widget.addItem(item)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

    def _accept_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item is not None:
            self._chosen = item.data(Qt.ItemDataRole.UserRole)
            self.accept()

    def chosen_fabric(self) -> Fabric | None:
        return self._chosen


class _PaletteChip(QFrame):
    """Compact fabric card in the horizontal palette strip."""

    clicked = Signal(str)

    def __init__(
        self,
        fabric: Fabric,
        *,
        count: int,
        is_locked: bool,
        is_highlighted: bool,
        palette: StudioPalette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.fabric_name = fabric.name
        self.setFrameShape(QFrame.Shape.StyledPanel)
        border_col = palette.gold_highlight if is_highlighted else palette.border
        border_w = 2 if is_highlighted else 1
        bg = palette.accent_soft if is_highlighted else palette.surface_bg
        self.setStyleSheet(
            f"_PaletteChip {{ background: {bg}; border: {border_w}px solid {border_col}; "
            f"border-radius: 6px; }}"
        )

        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(6)

        swatch = QLabel()
        swatch.setFixedSize(30, 30)
        swatch.setPixmap(_fabric_swatch_pixmap(fabric, 30))
        swatch.setStyleSheet(f"border: 1px solid {palette.border_strong}; border-radius: 3px;")
        swatch.setCursor(Qt.CursorShape.PointingHandCursor)
        self._swatch_lbl = swatch
        row.addWidget(swatch)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(1)
        name_lbl = QLabel(fabric.name)
        name_lbl.setMaximumWidth(104)
        name_lbl.setToolTip(f"{fabric.name} ({fabric.color_hex}) — click to highlight")
        name_lbl.setStyleSheet(f"color: {palette.text_primary}; font-weight: 600; font-size: 11px;")
        name_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        self._name_lbl = name_lbl
        swatch.installEventFilter(self)
        name_lbl.installEventFilter(self)

        count_lbl = QLabel(f"{count} pc")
        count_lbl.setProperty("role", "muted")
        count_lbl.setStyleSheet(f"color: {palette.text_secondary}; font-size: 10px;")
        info_col.addWidget(name_lbl)
        info_col.addWidget(count_lbl)
        row.addLayout(info_col)

        self.lock_btn = QPushButton("🔒" if is_locked else "🔓")
        self.lock_btn.setProperty("compact", True)
        self.lock_btn.setCheckable(True)
        self.lock_btn.setChecked(is_locked)
        self.lock_btn.setFixedSize(24, 24)
        self.lock_btn.setToolTip("Lock fabric so it stays in the selected palette")

        self.swap_btn = QPushButton("⇄")
        self.swap_btn.setProperty("compact", True)
        self.swap_btn.setFixedSize(24, 24)
        self.swap_btn.setToolTip("Swap this fabric for another from your library/stash")

        self.exclude_btn = QPushButton("×")
        self.exclude_btn.setProperty("compact", True)
        self.exclude_btn.setFixedSize(24, 24)
        self.exclude_btn.setToolTip("Exclude this fabric and regenerate")

        row.addWidget(self.lock_btn)
        row.addWidget(self.swap_btn)
        row.addWidget(self.exclude_btn)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            watched in (self._swatch_lbl, self._name_lbl)
            and event.type() == QEvent.Type.MouseButtonRelease
        ):
            self.clicked.emit(self.fabric_name)
            return True
        return super().eventFilter(watched, event)


class PaletteStripWidget(QWidget):
    """Scrollable horizontal strip of selected fabrics with Lock / Swap / Exclude controls."""

    fabric_selected = Signal(str)  # fabric_name
    lock_toggled = Signal(str, bool)  # fabric_name, locked
    swap_requested = Signal(str)  # fabric_name
    exclude_requested = Signal(str)  # fabric_name
    reset_excluded_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette: StudioPalette = resolve_parent_palette(parent)
        self._chips: dict[str, _PaletteChip] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(2)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setProperty("framedTray", True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFixedHeight(62)

        self._container = QWidget()
        self._layout = QHBoxLayout(self._container)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(6)
        self._layout.addStretch(1)
        self._scroll.setWidget(self._container)
        outer.addWidget(self._scroll)

        self.reset_excluded_btn: QPushButton | None = None
        self._empty_label: QLabel | None = None
        self.set_palette([], {})

    def set_studio_palette(self, pal: StudioPalette) -> None:
        self._palette = pal
        self.update()

    def chip_for(self, fabric_name: str) -> _PaletteChip | None:
        return self._chips.get(fabric_name)

    def set_palette(
        self,
        fabrics: Sequence[Fabric],
        counts: dict[str, int],
        *,
        locked: set[str] | None = None,
        excluded: set[str] | None = None,
        highlighted: str | None = None,
    ) -> None:
        locked_set = locked or set()
        excluded_set = excluded or set()

        self._chips.clear()
        self.reset_excluded_btn = None
        self._empty_label = None
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item is not None and item.widget() is not None:
                item.widget().deleteLater()

        if not fabrics and not excluded_set:
            lbl = QLabel("Selected fabric palette will appear here after generation.")
            lbl.setProperty("role", "muted")
            lbl.setStyleSheet(f"color: {self._palette.text_secondary};")
            self._empty_label = lbl
            self._layout.addWidget(lbl)
            self._layout.addStretch(1)
            return

        sorted_fabs = sorted(
            fabrics,
            key=lambda f: (-counts.get(f.name, 0), f.name.lower()),
        )
        for fab in sorted_fabs:
            chip = _PaletteChip(
                fab,
                count=counts.get(fab.name, 0),
                is_locked=fab.name in locked_set,
                is_highlighted=(highlighted == fab.name),
                palette=self._palette,
            )
            fname = fab.name
            chip.clicked.connect(self.fabric_selected.emit)
            chip.lock_btn.toggled.connect(
                lambda checked, n=fname: self.lock_toggled.emit(n, checked)
            )
            chip.swap_btn.clicked.connect(lambda _chk=False, n=fname: self.swap_requested.emit(n))
            chip.exclude_btn.clicked.connect(
                lambda _chk=False, n=fname: self.exclude_requested.emit(n)
            )
            self._chips[fname] = chip
            self._layout.addWidget(chip)

        if excluded_set:
            rst = QPushButton(f"Excluded ({len(excluded_set)}) · Reset")
            rst.setProperty("compact", True)
            rst.setToolTip("Clear excluded fabrics and re-include them")
            rst.clicked.connect(self.reset_excluded_requested.emit)
            self.reset_excluded_btn = rst
            self._layout.addWidget(rst)

        self._layout.addStretch(1)
