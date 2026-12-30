from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import ColorPalette
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.designer_common import configure_compact_combo
from gracie_blue.ui.palette_builder_dialog import render_palette_strip_icon


class SavedPalettesTabWidget(QWidget):
    """Sidebar tab for browsing, creating, and 1-click applying saved ColorPalettes."""

    apply_quilt_requested = Signal(int, str)  # palette_id, mapping_mode
    apply_selection_requested = Signal(int, str)  # palette_id, mapping_mode
    create_colorway_requested = Signal(int, str)  # palette_id, mapping_mode
    new_palette_requested = Signal()
    save_from_quilt_requested = Signal()
    edit_palette_requested = Signal(int)  # palette_id
    duplicate_palette_requested = Signal(int)  # palette_id
    delete_palette_requested = Signal(int)  # palette_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._all_palettes: list[ColorPalette] = []
        self._repo: LibraryRepository | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(4)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(4)
        self.header_label = QLabel("Color Palettes")
        self.header_label.setStyleSheet("font-weight: 600;")

        self.new_btn = QPushButton("+ New…")
        self.new_btn.setProperty("compact", True)
        self.new_btn.setToolTip("Create a new reusable color palette")
        self.new_btn.clicked.connect(self.new_palette_requested.emit)

        self.from_quilt_btn = QPushButton("From Quilt")
        self.from_quilt_btn.setProperty("compact", True)
        self.from_quilt_btn.setToolTip("Capture active quilt fabrics as a reusable palette")
        self.from_quilt_btn.clicked.connect(self.save_from_quilt_requested.emit)

        header_row.addWidget(self.header_label)
        header_row.addStretch(1)
        header_row.addWidget(self.from_quilt_btn)
        header_row.addWidget(self.new_btn)

        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(4)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search palettes…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._refresh_list)

        self.source_filter_combo = QComboBox()
        configure_compact_combo(self.source_filter_combo, min_chars=7)
        self.source_filter_combo.addItem("All Sources", "all")
        self.source_filter_combo.addItem("Built-in", "builtin")
        self.source_filter_combo.addItem("Custom", "custom")
        self.source_filter_combo.addItem("From Quilt", "quilt")
        self.source_filter_combo.addItem("From Stash", "stash")
        self.source_filter_combo.addItem("From Photo", "photo")
        self.source_filter_combo.addItem("Harmony", "harmony")
        self.source_filter_combo.addItem("Compare Board", "compare_board")
        self.source_filter_combo.currentIndexChanged.connect(self._refresh_list)

        filter_row.addWidget(self.search_edit, 1)
        filter_row.addWidget(self.source_filter_combo)

        map_row = QHBoxLayout()
        map_row.setContentsMargins(0, 0, 0, 0)
        map_row.setSpacing(4)
        map_row.addWidget(QLabel("Mapping:"))
        self.mapping_mode_combo = QComboBox()
        configure_compact_combo(self.mapping_mode_combo, min_chars=10)
        self.mapping_mode_combo.setToolTip("How palette swatches replace existing quilt fabrics")
        self.mapping_mode_combo.addItem("Value-Matched (Preserve Contrast)", "value_matched")
        self.mapping_mode_combo.addItem("Slot / Appearance Order", "slot_order")
        self.mapping_mode_combo.addItem("Frequency (Dominant First)", "frequency")
        map_row.addWidget(self.mapping_mode_combo, 1)

        self.palette_list = QListWidget()
        self.palette_list.setIconSize(QSize(68, 20))
        self.palette_list.setSpacing(2)
        self.palette_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.palette_list.customContextMenuRequested.connect(self._on_context_menu)
        self.palette_list.itemSelectionChanged.connect(self._sync_buttons)
        self.palette_list.itemDoubleClicked.connect(lambda _it: self._on_apply_quilt_clicked())

        apply_row = QHBoxLayout()
        apply_row.setContentsMargins(0, 0, 0, 0)
        apply_row.setSpacing(4)
        self.apply_quilt_btn = QPushButton("Apply to Quilt")
        self.apply_quilt_btn.setProperty("role", "primary")
        self.apply_quilt_btn.clicked.connect(self._on_apply_quilt_clicked)
        self.apply_selection_btn = QPushButton("Apply to Selection")
        self.apply_selection_btn.clicked.connect(self._on_apply_selection_clicked)
        apply_row.addWidget(self.apply_quilt_btn, 1)
        apply_row.addWidget(self.apply_selection_btn, 1)

        manage_row = QHBoxLayout()
        manage_row.setContentsMargins(0, 0, 0, 0)
        manage_row.setSpacing(4)
        self.colorway_btn = QPushButton("+ Colorway")
        self.colorway_btn.setProperty("compact", True)
        self.colorway_btn.setToolTip("Generate a saved Colorway Variation from this palette")
        self.colorway_btn.clicked.connect(self._on_create_colorway_clicked)
        self.edit_btn = QPushButton("Edit…")
        self.edit_btn.setProperty("compact", True)
        self.edit_btn.clicked.connect(self._on_edit_clicked)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setProperty("compact", True)
        self.delete_btn.clicked.connect(self._on_delete_clicked)
        manage_row.addWidget(self.colorway_btn)
        manage_row.addStretch(1)
        manage_row.addWidget(self.edit_btn)
        manage_row.addWidget(self.delete_btn)

        root.addLayout(header_row)
        root.addLayout(filter_row)
        root.addLayout(map_row)
        root.addWidget(self.palette_list, 1)
        root.addLayout(apply_row)
        root.addLayout(manage_row)
        self._sync_buttons()

    def mapping_mode(self) -> str:
        return str(self.mapping_mode_combo.currentData() or "value_matched")

    def set_palettes(
        self,
        palettes: list[ColorPalette],
        repo: LibraryRepository | None = None,
    ) -> None:
        prev_id = self.selected_palette().source_library_id if self.selected_palette() else None
        self._all_palettes = list(palettes)
        if repo is not None:
            self._repo = repo
        self._refresh_list(preserve_id=prev_id)

    def _refresh_list(self, *_args: object, preserve_id: int | None = None) -> None:
        q = self.search_edit.text().strip().lower()
        src_filter = str(self.source_filter_combo.currentData() or "all")
        self.palette_list.clear()
        selected_row: int | None = None
        for pal in self._all_palettes:
            if src_filter != "all" and pal.source != src_filter:
                continue
            if (
                q
                and q not in pal.name.lower()
                and q not in pal.notes.lower()
                and not any(q in t.lower() for t in pal.tags)
            ):
                continue
            icon = render_palette_strip_icon(pal.entries, width=68, height=20)
            src_tag = "Built-in" if pal.is_builtin else pal.source.replace("_", " ").title()
            item = QListWidgetItem(icon, f"{pal.name} ({len(pal.entries)} · {src_tag})")
            item.setData(Qt.ItemDataRole.UserRole, pal)
            if pal.notes:
                item.setToolTip(f"{pal.name}\n{pal.notes}")
            self.palette_list.addItem(item)
            if preserve_id is not None and pal.source_library_id == preserve_id:
                selected_row = self.palette_list.count() - 1
        if self.palette_list.count() > 0:
            self.palette_list.setCurrentRow(selected_row if selected_row is not None else 0)
        self._sync_buttons()

    def selected_palette(self) -> ColorPalette | None:
        item = self.palette_list.currentItem()
        if item is None:
            return None
        val = item.data(Qt.ItemDataRole.UserRole)
        return val if isinstance(val, ColorPalette) else None

    def _sync_buttons(self) -> None:
        pal = self.selected_palette()
        has = pal is not None and pal.source_library_id is not None
        self.apply_quilt_btn.setEnabled(has)
        self.apply_selection_btn.setEnabled(has)
        self.colorway_btn.setEnabled(has)
        self.edit_btn.setEnabled(has)
        self.delete_btn.setEnabled(has and not pal.is_builtin)

    def _on_apply_quilt_clicked(self) -> None:
        pal = self.selected_palette()
        if pal is not None and pal.source_library_id is not None:
            self.apply_quilt_requested.emit(pal.source_library_id, self.mapping_mode())

    def _on_apply_selection_clicked(self) -> None:
        pal = self.selected_palette()
        if pal is not None and pal.source_library_id is not None:
            self.apply_selection_requested.emit(pal.source_library_id, self.mapping_mode())

    def _on_create_colorway_clicked(self) -> None:
        pal = self.selected_palette()
        if pal is not None and pal.source_library_id is not None:
            self.create_colorway_requested.emit(pal.source_library_id, self.mapping_mode())

    def _on_edit_clicked(self) -> None:
        pal = self.selected_palette()
        if pal is not None and pal.source_library_id is not None:
            self.edit_palette_requested.emit(pal.source_library_id)

    def _on_delete_clicked(self) -> None:
        pal = self.selected_palette()
        if pal is not None and pal.source_library_id is not None and not pal.is_builtin:
            self.delete_palette_requested.emit(pal.source_library_id)

    def build_context_menu(self, palette_id: int) -> QMenu | None:
        pal = next((p for p in self._all_palettes if p.source_library_id == palette_id), None)
        if pal is None:
            return None
        mode = self.mapping_mode()
        menu = QMenu(self)
        act_quilt = QAction("Apply Palette to Quilt", menu)
        act_quilt.triggered.connect(lambda: self.apply_quilt_requested.emit(palette_id, mode))
        act_sel = QAction("Apply Palette to Selection", menu)
        act_sel.triggered.connect(lambda: self.apply_selection_requested.emit(palette_id, mode))
        act_cw = QAction("Create Colorway from Palette", menu)
        act_cw.triggered.connect(lambda: self.create_colorway_requested.emit(palette_id, mode))
        act_edit = QAction("Edit Palette…", menu)
        act_edit.triggered.connect(lambda: self.edit_palette_requested.emit(palette_id))
        act_dup = QAction("Duplicate Palette", menu)
        act_dup.triggered.connect(lambda: self.duplicate_palette_requested.emit(palette_id))
        act_del = QAction("Delete Palette", menu)
        act_del.setEnabled(not pal.is_builtin)
        act_del.triggered.connect(lambda: self.delete_palette_requested.emit(palette_id))

        menu.addAction(act_quilt)
        menu.addAction(act_sel)
        menu.addAction(act_cw)
        menu.addSeparator()
        menu.addAction(act_edit)
        menu.addAction(act_dup)
        menu.addAction(act_del)
        return menu

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self.palette_list.itemAt(pos)
        if item is None:
            return
        self.palette_list.setCurrentItem(item)
        pal = self.selected_palette()
        if pal is None or pal.source_library_id is None:
            return
        menu = self.build_context_menu(pal.source_library_id)
        if menu is not None:
            menu.exec(self.palette_list.viewport().mapToGlobal(pos))
