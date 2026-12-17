"""Custom workspace layout persistence and management dialog."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True)
class SavedWorkspaceLayout:
    """Serialized dock geometry/state and canvas overlay toggles for a named workspace."""

    name: str
    window_state_b64: str
    canvas_state_b64: str
    geometry_b64: str = ""
    grayscale: bool = False
    show_grid: bool = True
    show_rulers: bool = True

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "window_state_b64": self.window_state_b64,
            "canvas_state_b64": self.canvas_state_b64,
            "geometry_b64": self.geometry_b64,
            "grayscale": self.grayscale,
            "show_grid": self.show_grid,
            "show_rulers": self.show_rulers,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> SavedWorkspaceLayout | None:
        name = str(data.get("name", "")).strip()
        win_state = str(data.get("window_state_b64", ""))
        canvas_state = str(data.get("canvas_state_b64", ""))
        if not name or not win_state:
            return None
        return cls(
            name=name,
            window_state_b64=win_state,
            canvas_state_b64=canvas_state,
            geometry_b64=str(data.get("geometry_b64", "")),
            grayscale=bool(data.get("grayscale", False)),
            show_grid=bool(data.get("show_grid", True)),
            show_rulers=bool(data.get("show_rulers", True)),
        )


class WorkspaceLayoutStore:
    """Store user-saved custom dock layouts inside QSettings as JSON."""

    SETTINGS_KEY = "workspaces/custom_layouts_json"

    def __init__(self, settings: QSettings) -> None:
        self._settings = settings

    def _read_raw(self) -> list[SavedWorkspaceLayout]:
        raw_val = self._settings.value(self.SETTINGS_KEY, "")
        if not isinstance(raw_val, str) or not raw_val.strip():
            return []
        try:
            parsed = json.loads(raw_val)
        except json.JSONDecodeError:
            return []
        if not isinstance(parsed, list):
            return []
        items: list[SavedWorkspaceLayout] = []
        for entry in parsed:
            if isinstance(entry, dict):
                layout = SavedWorkspaceLayout.from_dict(entry)
                if layout is not None:
                    items.append(layout)
        return items

    def _write_raw(self, layouts: list[SavedWorkspaceLayout]) -> None:
        payload = json.dumps([ly.to_dict() for ly in layouts], indent=2)
        self._settings.setValue(self.SETTINGS_KEY, payload)
        self._settings.sync()

    def list_layouts(self) -> list[SavedWorkspaceLayout]:
        return sorted(self._read_raw(), key=lambda x: x.name.lower())

    def list_names(self) -> list[str]:
        return [ly.name for ly in self.list_layouts()]

    def get(self, name: str) -> SavedWorkspaceLayout | None:
        key = name.strip().lower()
        for ly in self._read_raw():
            if ly.name.strip().lower() == key:
                return ly
        return None

    def save(self, layout: SavedWorkspaceLayout) -> None:
        clean_name = layout.name.strip()
        if not clean_name:
            raise ValueError("Workspace layout name must not be empty.")
        normalized = SavedWorkspaceLayout(
            name=clean_name,
            window_state_b64=layout.window_state_b64,
            canvas_state_b64=layout.canvas_state_b64,
            geometry_b64=layout.geometry_b64,
            grayscale=layout.grayscale,
            show_grid=layout.show_grid,
            show_rulers=layout.show_rulers,
        )
        items = [
            ly
            for ly in self._read_raw()
            if ly.name.strip().lower() != clean_name.lower()
        ]
        items.append(normalized)
        self._write_raw(items)

    def delete(self, name: str) -> bool:
        key = name.strip().lower()
        existing = self._read_raw()
        kept = [ly for ly in existing if ly.name.strip().lower() != key]
        if len(kept) == len(existing):
            return False
        self._write_raw(kept)
        return True

    def rename(self, old_name: str, new_name: str) -> bool:
        old_key = old_name.strip().lower()
        clean_new = new_name.strip()
        if not clean_new:
            return False
        items = self._read_raw()
        target = next((ly for ly in items if ly.name.strip().lower() == old_key), None)
        if target is None:
            return False
        new_key = clean_new.lower()
        updated = [
            ly
            for ly in items
            if ly.name.strip().lower() not in (old_key, new_key)
        ]
        updated.append(
            SavedWorkspaceLayout(
                name=clean_new,
                window_state_b64=target.window_state_b64,
                canvas_state_b64=target.canvas_state_b64,
                geometry_b64=target.geometry_b64,
                grayscale=target.grayscale,
                show_grid=target.show_grid,
                show_rulers=target.show_rulers,
            )
        )
        self._write_raw(updated)
        return True


class WorkspaceManagerDialog(QDialog):
    """Manage user-saved custom studio panel layouts (load, overwrite, rename, delete, reset)."""

    def __init__(
        self,
        store: WorkspaceLayoutStore,
        *,
        on_load: Callable[[str], bool],
        on_overwrite: Callable[[str], None],
        on_rename: Callable[[str, str], bool],
        on_delete: Callable[[str], bool],
        on_reset_default: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Manage Saved Workspaces")
        self.setMinimumSize(420, 320)
        self._store = store
        self._on_load = on_load
        self._on_overwrite = on_overwrite
        self._on_rename = on_rename
        self._on_delete = on_delete
        self._on_reset_default = on_reset_default

        hint = QLabel(
            "Arrange any panels or tab groups around the canvas, then save custom workspaces "
            "or restore defaults."
        )
        hint.setWordWrap(True)

        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(lambda _it: self._load_selected())

        self.load_btn = QPushButton("Load")
        self.load_btn.setProperty("primary", True)
        self.overwrite_btn = QPushButton("Overwrite with Current")
        self.rename_btn = QPushButton("Rename…")
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setProperty("danger", True)
        self.reset_btn = QPushButton("Reset Studio Default")

        self.load_btn.clicked.connect(self._load_selected)
        self.overwrite_btn.clicked.connect(self._overwrite_selected)
        self.rename_btn.clicked.connect(self._rename_selected)
        self.delete_btn.clicked.connect(self._delete_selected)
        self.reset_btn.clicked.connect(self._reset_default)
        self.list_widget.currentRowChanged.connect(lambda _r: self._sync_buttons())

        side = QVBoxLayout()
        side.setSpacing(6)
        side.addWidget(self.load_btn)
        side.addWidget(self.overwrite_btn)
        side.addWidget(self.rename_btn)
        side.addWidget(self.delete_btn)
        side.addStretch(1)
        side.addWidget(self.reset_btn)

        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(self.list_widget, 1)
        body.addLayout(side)

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(self.accept)

        root = QVBoxLayout(self)
        root.setSpacing(8)
        root.addWidget(hint)
        root.addLayout(body, 1)
        root.addWidget(close_box)

        self._refresh()

    def _selected_name(self) -> str | None:
        item = self.list_widget.currentItem()
        return item.text() if item is not None else None

    def _refresh(self, select_name: str | None = None) -> None:
        self.list_widget.clear()
        for name in self._store.list_names():
            self.list_widget.addItem(name)
        if select_name:
            for i in range(self.list_widget.count()):
                if self.list_widget.item(i).text() == select_name:
                    self.list_widget.setCurrentRow(i)
                    break
        elif self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        has_sel = self._selected_name() is not None
        for btn in (self.load_btn, self.overwrite_btn, self.rename_btn, self.delete_btn):
            btn.setEnabled(has_sel)

    def _load_selected(self) -> None:
        name = self._selected_name()
        if name is not None:
            self._on_load(name)

    def _overwrite_selected(self) -> None:
        name = self._selected_name()
        if name is not None:
            self._on_overwrite(name)
            self._refresh(select_name=name)

    def _rename_selected(self) -> None:
        name = self._selected_name()
        if name is None:
            return
        new_name, ok = QInputDialog.getText(
            self, "Rename Workspace", "Workspace name:", text=name
        )
        clean = new_name.strip()
        if ok and clean and self._on_rename(name, clean):
            self._refresh(select_name=clean)

    def _delete_selected(self) -> None:
        name = self._selected_name()
        if name is None:
            return
        ans = QMessageBox.question(
            self,
            "Delete Workspace",
            f"Delete saved workspace layout '{name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes and self._on_delete(name):
            self._refresh()

    def _reset_default(self) -> None:
        self._on_reset_default()
