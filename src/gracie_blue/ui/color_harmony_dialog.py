from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import ColorPalette, Fabric
from gracie_blue.operations.color_harmony import (
    HeroPaletteResult,
    ValueDistribution,
    extract_hero_print_palette,
)
from gracie_blue.operations.palettes import build_palette_from_fabrics
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import resolve_parent_palette


class ValueDistributionBarWidget(QWidget):
    """Compact live Light / Medium / Dark tonal value distribution bar for the studio status bar."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dist = ValueDistribution(
            light_pct=0.0,
            medium_pct=0.0,
            dark_pct=0.0,
            total_area_sq_in=0.0,
            fabric_count=0,
            contrast_hint="Place blocks or paint fabrics to measure tonal value contrast",
        )
        self.setMinimumWidth(148)
        self.setMaximumWidth(175)
        self.setFixedHeight(20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sync_tooltip()

    @property
    def distribution(self) -> ValueDistribution:
        return self._dist

    def set_distribution(self, dist: ValueDistribution) -> None:
        self._dist = dist
        self._sync_tooltip()
        self.update()

    def _sync_tooltip(self) -> None:
        d = self._dist
        if d.is_empty:
            self.setToolTip(
                "Value Balance (Light / Medium / Dark) — place fabrics to analyze contrast. "
                "Click to toggle Grayscale Value Check (Ctrl+Shift+G)."
            )
        else:
            self.setToolTip(
                f"Value Balance: Light {d.light_pct:.0f}% | Medium {d.medium_pct:.0f}% | "
                f"Dark {d.dark_pct:.0f}%\n{d.contrast_hint}\n"
                "Click to toggle Grayscale Value Check (Ctrl+Shift+G)."
            )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 2.0, self.width() - 2.0, self.height() - 4.0)
        pal = resolve_parent_palette(self.parentWidget())

        if self._dist.is_empty:
            painter.setBrush(QBrush(QColor(pal.surface_bg)))
            painter.setPen(QPen(QColor(pal.border_strong), 1.0))
            painter.drawRoundedRect(rect, 3.0, 3.0)
            painter.setPen(QColor(pal.text_secondary))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "L / M / D")
            painter.end()
            return

        x = rect.left()
        w = rect.width()
        h = rect.height()
        y = rect.top()

        segments = (
            (self._dist.light_pct, QColor("#F3F4F6"), QColor("#111827"), "L"),
            (self._dist.medium_pct, QColor("#9CA3AF"), QColor("#111827"), "M"),
            (self._dist.dark_pct, QColor("#1F2937"), QColor("#F9FAFB"), "D"),
        )
        for pct, bg, fg, prefix in segments:
            seg_w = w * (pct / 100.0)
            if seg_w <= 0.5:
                continue
            seg_rect = QRectF(x, y, seg_w, h)
            painter.fillRect(seg_rect, bg)
            if seg_w >= 26.0:
                painter.setPen(fg)
                painter.drawText(seg_rect, Qt.AlignmentFlag.AlignCenter, f"{prefix}{pct:.0f}")
            x += seg_w

        painter.setPen(QPen(QColor(pal.border_strong), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 3.0, 3.0)
        painter.end()


class HeroPaletteDialog(QDialog):
    """Extract dominant colors from a hero print and suggest matching library/stash solids."""

    fabric_selected_for_palette = Signal(str)  # fabric_name
    palette_saved = Signal(object)  # ColorPalette

    def __init__(
        self,
        hero_fabric: Fabric,
        library_fabrics: list[Fabric],
        *,
        stash_ids: set[int] | None = None,
        library_repo: LibraryRepository | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = resolve_parent_palette(parent)
        self._hero = hero_fabric
        self._library_fabrics = list(library_fabrics)
        self._stash_ids = set(stash_ids or ())
        self._repo = library_repo
        self._result: HeroPaletteResult | None = None

        self.setWindowTitle(f"Hero Print Palette — {hero_fabric.name}")
        self.setMinimumSize(640, 420)

        header = QHBoxLayout()
        swatch_lbl = QLabel()
        swatch_lbl.setPixmap(render_fabric_icon(hero_fabric, 44).pixmap(44, 44))
        self.title_label = QLabel(
            f"<b>{hero_fabric.name}</b><br>"
            "Extracted coordinating palette matched against your fabric library & stash"
        )
        self.color_count_spin = QSpinBox()
        self.color_count_spin.setRange(3, 8)
        self.color_count_spin.setValue(5)
        self.color_count_spin.valueChanged.connect(self.recompute)

        self.solids_only_check = QCheckBox("Solids && Blenders only")
        self.solids_only_check.setChecked(True)
        self.solids_only_check.toggled.connect(self.recompute)

        header.addWidget(swatch_lbl)
        header.addWidget(self.title_label, 1)
        header.addWidget(QLabel("Colors:"))
        header.addWidget(self.color_count_spin)
        header.addWidget(self.solids_only_check)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Extracted Color", "Role / Share", "Matched Fabric", "Value", "Stash"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._sync_select_btn)
        self.table.itemDoubleClicked.connect(lambda _item: self._on_select_clicked())

        footer = QHBoxLayout()
        self.select_fabric_btn = QPushButton("Select Matched Fabric in Palette")
        self.select_fabric_btn.setEnabled(False)
        self.select_fabric_btn.clicked.connect(self._on_select_clicked)
        self.save_palette_btn = QPushButton("Save as Palette…")
        self.save_palette_btn.setEnabled(False)
        self.save_palette_btn.setVisible(self._repo is not None)
        self.save_palette_btn.clicked.connect(lambda: self.save_as_reusable_palette())
        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(self.reject)
        close_box.accepted.connect(self.accept)
        footer.addWidget(self.select_fabric_btn)
        footer.addWidget(self.save_palette_btn)
        footer.addStretch(1)
        footer.addWidget(close_box)

        root = QVBoxLayout(self)
        root.addLayout(header)
        root.addWidget(self.table, 1)
        root.addLayout(footer)

        self.recompute()

    @property
    def result(self) -> HeroPaletteResult | None:
        return self._result

    def recompute(self) -> None:
        self._result = extract_hero_print_palette(
            self._hero,
            self._library_fabrics,
            num_colors=self.color_count_spin.value(),
            stash_ids=self._stash_ids,
            solids_only=self.solids_only_check.isChecked(),
        )
        self.table.setRowCount(len(self._result.matches))
        for row, m in enumerate(self._result.matches):
            ext_item = QTableWidgetItem(m.extracted.color_hex)
            col = QColor(m.extracted.color_hex)
            if col.isValid():
                ext_item.setBackground(col)
                lum = 0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()
                ext_item.setForeground(QColor("#111827" if lum > 140 else "#FFFFFF"))
            role_item = QTableWidgetItem(
                f"{m.extracted.role_label} ({m.extracted.coverage_pct:.0f}%)"
            )
            fab_item = QTableWidgetItem(
                render_fabric_icon(m.matched_fabric, 18), m.matched_fabric.name
            )
            fab_item.setData(Qt.ItemDataRole.UserRole, m.matched_fabric.name)
            val_pct = m.matched_fabric.color_value or m.extracted.value_pct
            val_item = QTableWidgetItem(f"{val_pct:.0f}%")
            val_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            stash_item = QTableWidgetItem("In Stash" if m.in_stash else "Library")
            stash_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if m.in_stash:
                stash_item.setForeground(QColor(self._palette.success))

            self.table.setItem(row, 0, ext_item)
            self.table.setItem(row, 1, role_item)
            self.table.setItem(row, 2, fab_item)
            self.table.setItem(row, 3, val_item)
            self.table.setItem(row, 4, stash_item)
        if self._result.matches:
            self.table.selectRow(0)
        self.save_palette_btn.setEnabled(self._repo is not None and bool(self._result.matches))
        self._sync_select_btn()

    def save_as_reusable_palette(self, name: str | None = None) -> ColorPalette | None:
        if self._repo is None or self._result is None or not self._result.matches:
            return None
        fabrics: list[Fabric] = []
        seen: set[tuple[int | None, str]] = set()
        for fab in [self._hero] + [m.matched_fabric for m in self._result.matches]:
            key = (fab.source_library_id, fab.name)
            if key not in seen:
                seen.add(key)
                fabrics.append(fab)
        pal_name = (name or "").strip() or f"{self._hero.name} Palette"
        saved = self._repo.add_color_palette(
            build_palette_from_fabrics(
                pal_name,
                fabrics,
                source="harmony",
                notes=f"Extracted from hero print '{self._hero.name}'.",
            ),
            unique_name=True,
        )
        self.palette_saved.emit(saved)
        return saved

    def _sync_select_btn(self) -> None:
        self.select_fabric_btn.setEnabled(self.table.currentRow() >= 0)

    def _on_select_clicked(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 2)
        if item is not None:
            name = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(name, str) and name:
                self.fabric_selected_for_palette.emit(name)
