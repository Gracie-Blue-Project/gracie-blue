from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.operations.history import DocumentHistory, HistoryEntry, HistorySnapshot
from gracie_blue.ui.icons import render_ui_icon
from gracie_blue.ui.theme import ThemeName, get_studio_palette


class HistoryPanelWidget(QWidget):
    """Dockable History Palette for timeline navigation, step management & pinned snapshots."""

    jump_requested = Signal(int)  # target true history index
    undo_requested = Signal()
    redo_requested = Signal()
    save_snapshot_requested = Signal(int)  # entry index (-1 = current)
    restore_snapshot_requested = Signal(str)  # snapshot_id
    rename_snapshot_requested = Signal(str, str)  # snapshot_id, new_name
    delete_snapshot_requested = Signal(str)  # snapshot_id
    rename_step_requested = Signal(int, str)  # entry index, new_label
    trim_after_requested = Signal(int)  # entry index
    clear_history_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._syncing: bool = False
        self._dark_mode: bool = False
        self._entries: tuple[HistoryEntry, ...] = ()
        self._snapshots: tuple[HistorySnapshot, ...] = ()
        self._current_index: int = -1

        self.summary_label = QLabel("Step 0 / 0")
        self.summary_label.setToolTip("Current timeline position and pinned snapshot count")

        self.filter_edit = QLineEdit(self)
        self.filter_edit.setPlaceholderText("Filter history steps…")
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.setToolTip("Filter timeline entries by label without changing history")
        self.filter_edit.textChanged.connect(self._on_filter_text_changed)

        self.snapshots_header_btn = QPushButton("▾  Pinned Snapshots (0)", self)
        self.snapshots_header_btn.setCheckable(True)
        self.snapshots_header_btn.setChecked(True)
        self.snapshots_header_btn.setFlat(True)
        self.snapshots_header_btn.toggled.connect(self._on_snapshots_toggled)

        self.snapshot_list = QListWidget(self)
        self.snapshot_list.setMaximumHeight(112)
        self.snapshot_list.setAlternatingRowColors(True)
        self.snapshot_list.setToolTip(
            "Double-click a snapshot to restore it as an undoable edit, or right-click for actions"
        )
        self.snapshot_list.itemDoubleClicked.connect(self._on_snapshot_double_clicked)
        self.snapshot_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.snapshot_list.customContextMenuRequested.connect(self._on_snapshot_context_menu)
        self.snapshots_header_btn.setVisible(False)
        self.snapshot_list.setVisible(False)

        self.list_widget = QListWidget(self)
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setToolTip(
            "Click any edit state in the timeline to jump, or right-click to snapshot/rename/trim"
        )
        self.list_widget.currentRowChanged.connect(self._on_row_changed)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._on_list_context_menu)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(6, 2, 6, 6)
        btn_row.setSpacing(4)

        self.jump_start_button = self._make_icon_button(
            "Jump to Initial State — return to step 1 without discarding redo history",
            width=28,
        )
        self.jump_start_button.clicked.connect(lambda: self.jump_requested.emit(0))

        self.undo_button = self._make_icon_button(
            "Undo (Ctrl+Z) — step back one edit in history",
            width=32,
        )
        self.undo_button.clicked.connect(self.undo_requested.emit)

        self.redo_button = self._make_icon_button(
            "Redo (Ctrl+Shift+Z) — step forward one edit in history",
            width=32,
        )
        self.redo_button.clicked.connect(self.redo_requested.emit)

        self.snapshot_button = self._make_icon_button(
            "Save Snapshot (Ctrl+Alt+S) — pin a named checkpoint of the current quilt",
            width=28,
        )
        self.snapshot_button.clicked.connect(lambda: self.save_snapshot_requested.emit(-1))

        self.clear_history_button = self._make_icon_button(
            "Clear History — keep the current state & snapshots and drop older undo steps",
            width=28,
        )
        self.clear_history_button.clicked.connect(self.clear_history_requested.emit)

        self._style_widgets()
        self._refresh_icons()

        btn_row.addWidget(self.jump_start_button)
        btn_row.addWidget(self.undo_button)
        btn_row.addWidget(self.redo_button)
        btn_row.addStretch(1)
        btn_row.addWidget(self.snapshot_button)
        btn_row.addWidget(self.clear_history_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.summary_label)
        layout.addWidget(self.filter_edit)
        layout.addWidget(self.snapshots_header_btn)
        layout.addWidget(self.snapshot_list)
        layout.addWidget(self.list_widget, 1)
        layout.addLayout(btn_row)

    @staticmethod
    def _make_icon_button(tooltip: str, *, width: int = 28) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(width, 28)
        btn.setToolTip(tooltip)
        return btn

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh vector icon colors and header styling for Light or Dark Studio theme."""
        self._dark_mode = theme == "dark"
        self._style_widgets()
        self._refresh_icons()

    def _style_widgets(self) -> None:
        pal = get_studio_palette("dark" if self._dark_mode else "light")
        self.summary_label.setStyleSheet(
            f"font-size: 11px; padding: 3px 8px; margin: 2px 4px 0px 4px; "
            f"border-radius: 4px; background-color: {pal.window_bg}; "
            f"border: 1px solid {pal.border}; color: {pal.text_secondary};"
        )
        self.snapshots_header_btn.setStyleSheet(
            "QPushButton, QPushButton:checked, QPushButton:pressed { "
            "text-align: left; font-weight: 600; padding: 4px 8px; "
            f"background-color: {pal.window_bg}; color: {pal.text_primary}; "
            f"border: 1px solid {pal.border}; border-radius: 4px; }} "
            "QPushButton:hover, QPushButton:checked:hover { "
            f"background-color: {pal.accent_soft}; color: {pal.text_primary}; "
            f"border: 1px solid {pal.accent}; }}"
        )

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.jump_start_button.setIcon(render_ui_icon("revert", size=16, dark_mode=dm))
        self.undo_button.setIcon(render_ui_icon("undo", size=16, dark_mode=dm))
        self.redo_button.setIcon(render_ui_icon("redo", size=16, dark_mode=dm))
        self.snapshot_button.setIcon(render_ui_icon("snapshot", size=16, dark_mode=dm))
        self.clear_history_button.setIcon(render_ui_icon("clear", size=16, dark_mode=dm))

    def sync_history(self, history: DocumentHistory) -> None:
        """Refresh timeline rows, snapshots, summary, and button states from DocumentHistory."""
        self._entries = history.entries
        self._snapshots = history.snapshots
        self._current_index = history.current_index
        self._rebuild_step_rows()
        self._rebuild_snapshot_rows()
        self._refresh_summary()

        self.jump_start_button.setEnabled(history.current_index > 0)
        self.undo_button.setEnabled(history.can_undo)
        self.redo_button.setEnabled(history.can_redo)
        self.snapshot_button.setEnabled(len(history.entries) > 0)
        self.clear_history_button.setEnabled(len(history.entries) > 1)

    def _rebuild_step_rows(self) -> None:
        needle = self.filter_edit.text().strip().lower()
        self._syncing = True
        try:
            self.list_widget.clear()
            cur_idx = self._current_index
            target_row = -1
            for idx, entry in enumerate(self._entries):
                if needle and needle not in entry.label.lower():
                    continue
                prefix = "▶ " if idx == cur_idx else f"{idx + 1}. "
                item = QListWidgetItem(f"{prefix}{entry.label}")
                item.setData(Qt.ItemDataRole.UserRole, idx)
                tip = f"{entry.label} — {entry.created_at}" if entry.created_at else entry.label
                item.setToolTip(tip)
                if idx == cur_idx:
                    font = QFont(item.font())
                    font.setBold(True)
                    item.setFont(font)
                    target_row = self.list_widget.count()
                elif idx > cur_idx:
                    item.setForeground(QColor("#9CA3AF"))
                self.list_widget.addItem(item)

            if 0 <= target_row < self.list_widget.count():
                self.list_widget.setCurrentRow(target_row)
                self.list_widget.scrollToItem(self.list_widget.item(target_row))
        finally:
            self._syncing = False

    def _rebuild_snapshot_rows(self) -> None:
        self._syncing = True
        try:
            self.snapshot_list.clear()
            snap_count = len(self._snapshots)
            arrow = "▾" if self.snapshots_header_btn.isChecked() else "▸"
            self.snapshots_header_btn.setText(f"{arrow}  Pinned Snapshots ({snap_count})")
            has_snaps = snap_count > 0
            self.snapshots_header_btn.setVisible(has_snaps)
            self.snapshot_list.setVisible(has_snaps and self.snapshots_header_btn.isChecked())
            for snap in self._snapshots:
                ts = f" ({snap.created_at})" if snap.created_at else ""
                item = QListWidgetItem(f"★ {snap.name}{ts}")
                item.setData(Qt.ItemDataRole.UserRole, snap.id)
                item.setToolTip(f"Double-click to restore snapshot '{snap.name}'")
                self.snapshot_list.addItem(item)
        finally:
            self._syncing = False

    def _refresh_summary(self) -> None:
        total = len(self._entries)
        cur = self._current_index + 1 if 0 <= self._current_index < total else 0
        snap_count = len(self._snapshots)
        snap_part = (
            f"  ·  {snap_count} Snapshot{'s' if snap_count != 1 else ''}" if snap_count else ""
        )
        self.summary_label.setText(f"Step {cur} / {total}{snap_part}")

    def _on_filter_text_changed(self, _text: str) -> None:
        self._rebuild_step_rows()

    def _on_snapshots_toggled(self, expanded: bool) -> None:
        snap_count = len(self._snapshots)
        arrow = "▾" if expanded else "▸"
        self.snapshots_header_btn.setText(f"{arrow}  Pinned Snapshots ({snap_count})")
        self.snapshot_list.setVisible(snap_count > 0 and expanded)

    def _on_row_changed(self, row: int) -> None:
        if self._syncing or row < 0:
            return
        item = self.list_widget.item(row)
        true_idx = item.data(Qt.ItemDataRole.UserRole) if item is not None else row
        if true_idx is not None:
            self.jump_requested.emit(int(true_idx))

    def _on_snapshot_double_clicked(self, item: QListWidgetItem) -> None:
        snap_id = item.data(Qt.ItemDataRole.UserRole)
        if snap_id:
            self.restore_snapshot_requested.emit(str(snap_id))

    def build_step_context_menu(self, entry_index: int) -> QMenu | None:
        """Build context menu for a history step row at true timeline index."""
        if not (0 <= entry_index < len(self._entries)):
            return None
        entry = self._entries[entry_index]
        menu = QMenu(self)
        menu.setToolTipsVisible(True)

        jump_act = QAction("Jump to This State", menu)
        jump_act.setEnabled(entry_index != self._current_index)
        jump_act.triggered.connect(lambda: self.jump_requested.emit(entry_index))
        menu.addAction(jump_act)

        snap_act = QAction("Save Snapshot Here…", menu)
        snap_act.triggered.connect(lambda: self.save_snapshot_requested.emit(entry_index))
        menu.addAction(snap_act)

        rename_act = QAction("Rename Step…", menu)
        rename_act.triggered.connect(lambda: self._prompt_rename_step(entry_index, entry.label))
        menu.addAction(rename_act)

        menu.addSeparator()
        trim_act = QAction("Delete States After This", menu)
        trim_act.setEnabled(entry_index < len(self._entries) - 1)
        trim_act.triggered.connect(lambda: self.trim_after_requested.emit(entry_index))
        menu.addAction(trim_act)
        return menu

    def build_snapshot_context_menu(self, snapshot_id: str) -> QMenu | None:
        """Build context menu for a pinned snapshot row."""
        snap = next((s for s in self._snapshots if s.id == snapshot_id), None)
        if snap is None:
            return None
        menu = QMenu(self)

        restore_act = QAction("Restore Snapshot", menu)
        restore_act.triggered.connect(lambda: self.restore_snapshot_requested.emit(snapshot_id))
        menu.addAction(restore_act)

        rename_act = QAction("Rename Snapshot…", menu)
        rename_act.triggered.connect(
            lambda: self._prompt_rename_snapshot(snapshot_id, snap.name)
        )
        menu.addAction(rename_act)

        menu.addSeparator()
        del_act = QAction("Delete Snapshot", menu)
        del_act.triggered.connect(lambda: self.delete_snapshot_requested.emit(snapshot_id))
        menu.addAction(del_act)
        return menu

    def _on_list_context_menu(self, pos: QPoint) -> None:
        item = self.list_widget.itemAt(pos)
        if item is None:
            return
        idx = item.data(Qt.ItemDataRole.UserRole)
        if idx is None:
            return
        menu = self.build_step_context_menu(int(idx))
        if menu is not None:
            menu.exec(self.list_widget.viewport().mapToGlobal(pos))

    def _on_snapshot_context_menu(self, pos: QPoint) -> None:
        item = self.snapshot_list.itemAt(pos)
        if item is None:
            return
        snap_id = item.data(Qt.ItemDataRole.UserRole)
        if not snap_id:
            return
        menu = self.build_snapshot_context_menu(str(snap_id))
        if menu is not None:
            menu.exec(self.snapshot_list.viewport().mapToGlobal(pos))

    def _prompt_rename_step(self, entry_index: int, current_label: str) -> None:
        text, ok = QInputDialog.getText(
            self,
            "Rename History Step",
            "Step label:",
            text=current_label,
        )
        if ok and text.strip() and text.strip() != current_label:
            self.rename_step_requested.emit(entry_index, text.strip())

    def _prompt_rename_snapshot(self, snapshot_id: str, current_name: str) -> None:
        text, ok = QInputDialog.getText(
            self,
            "Rename Snapshot",
            "Snapshot name:",
            text=current_name,
        )
        if ok and text.strip() and text.strip() != current_name:
            self.rename_snapshot_requested.emit(snapshot_id, text.strip())
