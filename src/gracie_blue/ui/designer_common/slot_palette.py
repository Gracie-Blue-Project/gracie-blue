"""Shared paint-first color-role palette widget for Block, FPP & Appliqué Motif designers."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric, is_sketch_fabric
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import get_studio_palette


class DesignerPaletteWidget(QWidget):
    """Unified dynamic color-role list with paint-first auto-slots, rename, merge & reduce."""

    slot_selected = Signal(int)
    pick_slot_fabric_requested = Signal(int)
    paint_any_fabric_requested = Signal()
    add_role_requested = Signal()
    rename_role_requested = Signal(int, str)
    match_closest_requested = Signal(int)
    merge_slot_requested = Signal(int, int)
    reduce_slots_requested = Signal(int)
    reset_slots_requested = Signal()

    def __init__(self, *, dark_mode: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dark_mode = dark_mode
        self._slot_count: int = 6
        self._active_slot: int = 1
        self._slot_fabrics: dict[int, Fabric] = {}
        self._slot_labels: dict[int, str] = {}
        self._slot_usage: dict[int, int] = {}
        self._has_library: bool = True
        self.row_buttons: dict[int, QPushButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(4)

        self.btn_paint_any = QPushButton("Paint Fabric…")
        self.btn_paint_any.setProperty("compact", True)
        self.btn_paint_any.setToolTip(
            "Pick any library fabric or sketch color; reuses its slot or creates a new role"
        )
        self.btn_paint_any.clicked.connect(lambda: self.paint_any_fabric_requested.emit())

        self.btn_add_role = QPushButton("+ Role")
        self.btn_add_role.setProperty("compact", True)
        self.btn_add_role.setToolTip("Add a new independent color/fabric role slot")
        self.btn_add_role.clicked.connect(lambda: self.add_role_requested.emit())

        self.btn_reduce = QPushButton("Reduce…")
        self.btn_reduce.setProperty("compact", True)
        self.btn_reduce.setToolTip(
            "Cluster similar color roles down to fewer fabrics using perceptual OKLab distance"
        )
        self.btn_reduce.setEnabled(False)
        self.btn_reduce.clicked.connect(self._on_reduce_clicked)

        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setProperty("compact", True)
        self.btn_reset.setToolTip("Reset all color slots to default preview colors")
        self.btn_reset.clicked.connect(lambda: self.reset_slots_requested.emit())

        top_row.addWidget(self.btn_paint_any, 1)
        top_row.addWidget(self.btn_add_role)
        top_row.addWidget(self.btn_reduce)
        top_row.addWidget(self.btn_reset)
        root.addLayout(top_row)

        self._rows_host = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_host)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(3)
        root.addWidget(self._rows_host)

    def _on_reduce_clicked(self) -> None:
        used_count = sum(1 for c in self._slot_usage.values() if c > 0)
        if used_count < 2:
            return
        default_target = max(1, min(used_count - 1, max(2, used_count // 2)))
        target, ok = QInputDialog.getInt(
            self,
            "Reduce Color Roles",
            f"Merge the closest color roles (currently {used_count} in use) down to:",
            default_target,
            1,
            used_count - 1,
            1,
        )
        if ok:
            self.reduce_slots_requested.emit(int(target))

    def _prompt_rename_role(self, slot_num: int) -> None:
        current = self._slot_labels.get(slot_num, "")
        text, ok = QInputDialog.getText(
            self,
            f"Rename Role — Slot {slot_num}",
            "Role label (e.g. Background, Stem, Petal):",
            text=current,
        )
        if ok:
            self.rename_role_requested.emit(slot_num, text.strip())

    def _show_row_menu(self, slot_num: int, btn: QPushButton, pos) -> None:
        menu = QMenu(btn)
        act_pick = menu.addAction("Change Fabric / Color…")
        act_rename = menu.addAction("Rename Role…")
        act_match = menu.addAction("Match Closest Fabric…")
        act_match.setEnabled(self._has_library)
        merge_menu = menu.addMenu("Merge Into Role")
        merge_targets: dict[object, int] = {}
        for other in range(1, self._slot_count + 1):
            if other == slot_num:
                continue
            other_lbl = self._slot_labels.get(other, "")
            other_fab = self._slot_fabrics.get(other)
            desc = other_lbl or (other_fab.name if other_fab is not None else f"Slot {other}")
            m_act = merge_menu.addAction(f"Slot {other}: {desc}")
            merge_targets[m_act] = other
        merge_menu.setEnabled(bool(merge_targets))

        chosen = menu.exec(btn.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen is act_pick:
            self.pick_slot_fabric_requested.emit(slot_num)
        elif chosen is act_rename:
            self._prompt_rename_role(slot_num)
        elif chosen is act_match:
            self.match_closest_requested.emit(slot_num)
        elif chosen in merge_targets:
            self.merge_slot_requested.emit(slot_num, merge_targets[chosen])

    def _row_text(self, slot_num: int) -> str:
        fab = self._slot_fabrics.get(slot_num)
        role_lbl = self._slot_labels.get(slot_num, "").strip()
        fab_name = fab.name if fab is not None else f"Slot {slot_num}"
        short_fab = fab_name if len(fab_name) <= 18 else f"{fab_name[:17]}…"
        sketch_suffix = " (sketch)" if (fab is not None and is_sketch_fabric(fab)) else ""
        count = self._slot_usage.get(slot_num, 0)
        count_text = f" · {count}" if count > 0 else ""
        if role_lbl:
            short_role = role_lbl if len(role_lbl) <= 14 else f"{role_lbl[:13]}…"
            return f"S{slot_num} · {short_role} ({short_fab}){sketch_suffix}{count_text}"
        return f"Slot {slot_num}: {short_fab}{sketch_suffix}{count_text}"

    def _rebuild_rows(self, slot_count: int) -> None:
        for old_btn in self.row_buttons.values():
            self._rows_layout.removeWidget(old_btn)
            old_btn.deleteLater()
        self.row_buttons.clear()

        for s_num in range(1, max(1, slot_count) + 1):
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setIconSize(QSize(18, 18))
            btn.setMinimumWidth(0)
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.setToolTip(
                f"Slot {s_num}: Click to select · Right-click to change fabric, rename, "
                "match closest, or merge"
            )
            btn.clicked.connect(lambda _c=False, s=s_num: self.slot_selected.emit(s))
            btn.customContextMenuRequested.connect(
                lambda pos, s=s_num, b=btn: self._show_row_menu(s, b, pos)
            )
            self._rows_layout.addWidget(btn)
            self.row_buttons[s_num] = btn

    def refresh(
        self,
        slot_count: int,
        active_slot: int,
        slot_fabrics: dict[int, Fabric],
        slot_labels: dict[int, str],
        slot_usage: dict[int, int],
        *,
        has_library: bool = True,
    ) -> None:
        """Synchronize row widgets, icons, labels, counts, and active highlight."""
        count = max(1, int(slot_count))
        needs_rebuild = len(self.row_buttons) != count
        self._slot_count = count
        self._active_slot = max(1, min(count, int(active_slot)))
        self._slot_fabrics = dict(slot_fabrics)
        self._slot_labels = dict(slot_labels)
        self._slot_usage = dict(slot_usage)
        self._has_library = bool(has_library)

        if needs_rebuild:
            self._rebuild_rows(count)

        palette = get_studio_palette("dark" if self._dark_mode else "light")
        row_qss = (
            f"QPushButton {{ text-align: left; padding: 3px 6px; "
            f"background-color: {palette.input_bg}; color: {palette.text_primary}; "
            f"border: 1px solid {palette.border}; border-radius: 4px; }} "
            f"QPushButton:hover {{ background-color: {palette.accent_soft}; "
            f"color: {palette.text_primary}; border: 1px solid {palette.accent}; }} "
            f"QPushButton:checked, QPushButton:checked:hover, QPushButton:pressed {{ "
            f"background-color: {palette.accent_soft}; color: {palette.text_primary}; "
            f"border: 1.5px solid {palette.accent}; font-weight: 600; }}"
        )
        for s_num, btn in self.row_buttons.items():
            fab = self._slot_fabrics.get(s_num)
            if fab is not None:
                btn.setIcon(render_fabric_icon(fab, 18))
            btn.setText(self._row_text(s_num).replace("&", "&&"))
            is_active = s_num == self._active_slot
            btn.blockSignals(True)
            btn.setChecked(is_active)
            btn.blockSignals(False)
            btn.setStyleSheet(row_qss)

        used_count = sum(1 for c in self._slot_usage.values() if c > 0)
        self.btn_reduce.setEnabled(used_count >= 2)
