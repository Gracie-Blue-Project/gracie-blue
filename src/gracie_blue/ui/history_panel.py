from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.operations.history import DocumentHistory
from gracie_blue.ui.icons import render_ui_icon
from gracie_blue.ui.theme import ThemeName


class HistoryPanelWidget(QWidget):
    """Dockable History Palette for inspecting and clicking to jump across Undo/Redo states."""

    jump_requested = Signal(int)  # target history index
    undo_requested = Signal()
    redo_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._syncing: bool = False
        self._dark_mode: bool = False

        self.list_widget = QListWidget(self)
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setToolTip("Click any edit state in the timeline to jump directly to it")
        self.list_widget.currentRowChanged.connect(self._on_row_changed)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(6, 2, 6, 6)
        btn_row.setSpacing(6)
        self.undo_button = QPushButton("")
        self.undo_button.setProperty("iconOnly", True)
        self.undo_button.setIconSize(QSize(16, 16))
        self.undo_button.setFixedSize(32, 28)
        self.undo_button.setToolTip("Undo (Ctrl+Z) — step back one edit in history")
        self.undo_button.clicked.connect(self.undo_requested.emit)

        self.redo_button = QPushButton("")
        self.redo_button.setProperty("iconOnly", True)
        self.redo_button.setIconSize(QSize(16, 16))
        self.redo_button.setFixedSize(32, 28)
        self.redo_button.setToolTip("Redo (Ctrl+Shift+Z) — step forward one edit in history")
        self.redo_button.clicked.connect(self.redo_requested.emit)
        self._refresh_icons()

        btn_row.addStretch(1)
        btn_row.addWidget(self.undo_button)
        btn_row.addWidget(self.redo_button)
        btn_row.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.list_widget, 1)
        layout.addLayout(btn_row)

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh Undo/Redo vector icons for Light or Dark Studio theme."""
        self._dark_mode = theme == "dark"
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.undo_button.setIcon(render_ui_icon("undo", size=16, dark_mode=dm))
        self.redo_button.setIcon(render_ui_icon("redo", size=16, dark_mode=dm))

    def sync_history(self, history: DocumentHistory) -> None:
        """Refresh the History list from a DocumentHistory stack."""
        self._syncing = True
        try:
            self.list_widget.clear()
            cur_idx = history.current_index
            for idx, entry in enumerate(history.entries):
                prefix = "▶ " if idx == cur_idx else f"{idx + 1}. "
                item = QListWidgetItem(f"{prefix}{entry.label}")
                item.setData(Qt.ItemDataRole.UserRole, idx)
                if idx == cur_idx:
                    font = QFont(item.font())
                    font.setBold(True)
                    item.setFont(font)
                elif idx > cur_idx:
                    item.setForeground(QColor("#9CA3AF"))
                self.list_widget.addItem(item)

            if 0 <= cur_idx < self.list_widget.count():
                self.list_widget.setCurrentRow(cur_idx)
                self.list_widget.scrollToItem(self.list_widget.item(cur_idx))

            self.undo_button.setEnabled(history.can_undo)
            self.redo_button.setEnabled(history.can_redo)
        finally:
            self._syncing = False

    def _on_row_changed(self, row: int) -> None:
        if self._syncing or row < 0:
            return
        self.jump_requested.emit(row)
