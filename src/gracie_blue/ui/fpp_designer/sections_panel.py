"""Illustrator Layers-style Sections panel for the FPP Designer Workshop."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QDropEvent, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry.fpp import (
    FPPAssemblyValidation,
    FPPDesignerState,
    FPPSectionValidation,
)
from gracie_blue.ui.fpp_designer.tools import section_accent_hex
from gracie_blue.ui.icons import render_ui_icon
from gracie_blue.ui.theme import get_studio_palette

COL_VISIBLE = 0
COL_LOCKED = 1
COL_NAME = 2
COL_STATUS = 3

_ROLE_KIND = Qt.ItemDataRole.UserRole
_ROLE_SECTION = Qt.ItemDataRole.UserRole + 1
_ROLE_PIECE_ID = Qt.ItemDataRole.UserRole + 2


def _make_swatch_icon(color_hex: str, *, visible: bool = True) -> QIcon:
    px = QPixmap(14, 14)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    fill = QColor(color_hex)
    if not visible:
        fill.setAlpha(105)
    border = QColor(0, 0, 0, 80 if visible else 40)
    painter.setBrush(fill)
    painter.setPen(QPen(border, 1.0))
    painter.drawRoundedRect(QRectF(2.0, 2.0, 10.0, 10.0), 2.5, 2.5)
    painter.end()
    return QIcon(px)


class _SectionTreeWidget(QTreeWidget):
    """Expandable section tree supporting top-level section drag reordering."""

    sections_dropped = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setRootIsDecorated(True)
        self.setIndentation(14)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

    def dropEvent(self, event: QDropEvent) -> None:
        cur = self.currentItem()
        if cur is None or cur.data(COL_NAME, _ROLE_KIND) != "section":
            event.ignore()
            return
        super().dropEvent(event)
        order: list[str] = []
        for idx in range(self.topLevelItemCount()):
            top = self.topLevelItem(idx)
            if top is not None and top.data(COL_NAME, _ROLE_KIND) == "section":
                sec = str(top.data(COL_NAME, _ROLE_SECTION) or "")
                if sec:
                    order.append(sec)
        if order:
            self.sections_dropped.emit(order)


class FPPSectionsPanelWidget(QWidget):
    """Layers-style panel listing FPP sections, status, visibility/locks, and piece order."""

    active_section_changed = Signal(str)
    section_visibility_toggled = Signal(str, bool)
    section_lock_toggled = Signal(str, bool)
    section_solo_toggled = Signal(str)
    section_renamed = Signal(str, str)
    sections_reordered = Signal(list)
    section_added = Signal()
    section_merged = Signal(str, str)
    section_split_islands = Signal(str)
    section_deleted = Signal(str, str)
    piece_selected = Signal(object)
    piece_anchor_requested = Signal(str, int)
    piece_order_swapped = Signal(str, int, int)
    piece_moved_to_section = Signal(int, str)
    auto_number_requested = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        dark_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        self._dark_mode = bool(dark_mode)
        self._syncing = False
        self._active_section = "A"
        self._section_labels: list[str] = ["A"]
        self._state_ref: FPPDesignerState | None = None

        # Top header strip: Active / Solo badge + Solo toggle + Auto-Number
        top_row = QHBoxLayout()
        top_row.setContentsMargins(2, 2, 2, 2)
        top_row.setSpacing(4)
        self.active_badge = QLabel("Active: Section A")
        self.active_badge.setMinimumWidth(0)
        self.active_badge.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.active_badge.setStyleSheet(
            "font-weight: 600; padding: 2px 6px; border-radius: 3px;"
        )
        self.solo_btn = QToolButton(self)
        self.solo_btn.setText("Solo")
        self.solo_btn.setCheckable(True)
        self.solo_btn.setToolTip(
            "Solo active section — dim all other sections on the canvas so seams stay focused"
        )
        self.solo_btn.clicked.connect(self._on_solo_clicked)

        self.auto_num_panel_btn = QPushButton("Auto #")
        self.auto_num_panel_btn.setProperty("compact", True)
        self.auto_num_panel_btn.setToolTip(
            "Auto-number pieces 1..N in valid straight-line order across unlocked sections"
        )
        self.auto_num_panel_btn.clicked.connect(self.auto_number_requested.emit)

        top_row.addWidget(self.active_badge, 1)
        top_row.addWidget(self.solo_btn)
        top_row.addWidget(self.auto_num_panel_btn)

        # Tree widget: Vis | Lock | Section | Status
        self.tree = _SectionTreeWidget(self)
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Vis", "Lock", "Section", "Status"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumWidth(0)
        self.tree.setMinimumHeight(180)
        self.tree.setMaximumHeight(280)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        header = self.tree.header()
        header.setMinimumSectionSize(28)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COL_VISIBLE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_LOCKED, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_STATUS, QHeaderView.ResizeMode.ResizeToContents)

        # Bottom compact action rows (split into 2 rows so narrow Windows inspectors never clip)
        order_row = QHBoxLayout()
        order_row.setContentsMargins(2, 2, 2, 0)
        order_row.setSpacing(2)

        self.add_sec_btn = self._make_icon_button("Add new empty section label (+ Section)")
        self.move_up_btn = self._make_icon_button(
            "Move selected section earlier (re-letter A, B, C) or move piece earlier"
        )
        self.move_down_btn = self._make_icon_button(
            "Move selected section later (re-letter A, B, C) or move piece later"
        )
        self.anchor_btn = QToolButton(self)
        self.anchor_btn.setText("#1")
        self.anchor_btn.setFixedHeight(26)
        self.anchor_btn.setStyleSheet("padding: 2px 5px;")
        self.anchor_btn.setToolTip("Set selected piece as Piece #1 (foundation anchor)")

        self.split_islands_btn = QToolButton(self)
        self.split_islands_btn.setText("Split")
        self.split_islands_btn.setFixedHeight(26)
        self.split_islands_btn.setStyleSheet("padding: 2px 5px;")
        self.split_islands_btn.setToolTip(
            "Split disconnected islands in the selected section into separate sections"
        )

        self.merge_btn = QToolButton(self)
        self.merge_btn.setText("Merge ▾")
        self.merge_btn.setFixedHeight(26)
        self.merge_btn.setStyleSheet("padding: 2px 5px;")
        self.merge_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.merge_menu = QMenu(self)
        self.merge_btn.setMenu(self.merge_menu)
        self.merge_btn.setToolTip("Merge selected section into another section")

        self.rename_btn = self._make_icon_button("Rename section friendly note (e.g. A — Nose)")
        self.delete_btn = self._make_icon_button(
            "Reassign / remove selected section by merging into neighbor"
        )

        order_row.addWidget(self.add_sec_btn)
        order_row.addWidget(self.move_up_btn)
        order_row.addWidget(self.move_down_btn)
        order_row.addStretch(1)
        order_row.addWidget(self.rename_btn)
        order_row.addWidget(self.delete_btn)

        ops_row = QHBoxLayout()
        ops_row.setContentsMargins(2, 0, 2, 2)
        ops_row.setSpacing(4)
        ops_row.addWidget(self.anchor_btn)
        ops_row.addWidget(self.split_islands_btn)
        ops_row.addWidget(self.merge_btn)
        ops_row.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(top_row)
        layout.addWidget(self.tree, 1)
        layout.addLayout(order_row)
        layout.addLayout(ops_row)

        # Connections
        self.tree.currentItemChanged.connect(self._on_current_item_changed)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.sections_dropped.connect(self.sections_reordered.emit)

        self.add_sec_btn.clicked.connect(self.section_added.emit)
        self.move_up_btn.clicked.connect(self.move_selected_up)
        self.move_down_btn.clicked.connect(self.move_selected_down)
        self.anchor_btn.clicked.connect(self.anchor_selected_piece)
        self.split_islands_btn.clicked.connect(self.trigger_split_islands)
        self.rename_btn.clicked.connect(self._on_rename_clicked)
        self.delete_btn.clicked.connect(lambda: self.trigger_delete_section(None))

        self.set_dark_mode(self._dark_mode)

    @staticmethod
    def _make_icon_button(tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setToolTip(tooltip)
        btn.setIconSize(QSize(15, 15))
        btn.setFixedSize(26, 26)
        return btn

    def set_dark_mode(self, dark_mode: bool) -> None:
        self._dark_mode = bool(dark_mode)
        dm = self._dark_mode
        pal = get_studio_palette("dark" if dm else "light")
        self.add_sec_btn.setIcon(render_ui_icon("add_layer", size=16, dark_mode=dm))
        self.move_up_btn.setIcon(render_ui_icon("arrow_up", size=15, dark_mode=dm))
        self.move_down_btn.setIcon(render_ui_icon("arrow_down", size=15, dark_mode=dm))
        self.rename_btn.setIcon(render_ui_icon("rename", size=15, dark_mode=dm))
        self.delete_btn.setIcon(render_ui_icon("trash", size=15, dark_mode=dm))
        self.active_badge.setStyleSheet(
            "font-weight: 600; padding: 2px 6px; border-radius: 3px; "
            f"background: {pal.accent_soft}; color: {pal.text_primary}; "
            f"border: 1px solid {pal.border};"
        )

    def sync_from_state(
        self,
        state: FPPDesignerState,
        *,
        active_section: str,
        validations: dict[str, FPPSectionValidation] | None = None,
        assembly: FPPAssemblyValidation | None = None,
        available_sections: list[str] | None = None,
    ) -> None:
        self._state_ref = state
        self._active_section = active_section.strip().upper() or "A"
        vals = validations if validations is not None else state.validate_all_sections()
        asm = assembly if assembly is not None else state.validate_assembly()
        labels = list(available_sections) if available_sections else state.section_labels()
        for lbl in state.section_labels():
            if lbl not in labels:
                labels.append(lbl)
        self._section_labels = labels

        conflict_secs: set[str] = set()
        for c in asm.conflicts:
            conflict_secs.update(c.sections)

        cur_sig: list[tuple[str, list[int]]] = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            if top is None:
                continue
            sec = str(top.data(COL_NAME, _ROLE_SECTION) or "")
            child_ids = [
                int(top.child(j).data(COL_NAME, _ROLE_PIECE_ID))
                for j in range(top.childCount())
                if top.child(j).data(COL_NAME, _ROLE_PIECE_ID) is not None
            ]
            cur_sig.append((sec, child_ids))

        target_sig = [
            (lbl, [p.piece_id for p in state.pieces_in_section(lbl)]) for lbl in labels
        ]
        same_structure = cur_sig == target_sig

        # Remember expansion & selection
        expanded_secs: set[str] = set()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            if top is not None and top.isExpanded():
                sec = str(top.data(COL_NAME, _ROLE_SECTION) or "")
                if sec:
                    expanded_secs.add(sec)
        prev_piece_id = self.selected_piece_id()

        self._syncing = True
        try:
            if not same_structure:
                self.tree.clear()
            select_item: QTreeWidgetItem | None = None

            for s_idx, lbl in enumerate(labels):
                pieces = state.pieces_in_section(lbl)
                is_hidden = state.is_section_hidden(lbl)
                is_locked = state.is_section_locked(lbl)
                is_vis_eff = state.is_section_visible(lbl)
                friendly = state.section_name(lbl)
                islands = state.section_connected_components(lbl) if pieces else []
                sec_val = vals.get(lbl)

                if same_structure:
                    sec_item = self.tree.topLevelItem(s_idx)
                    assert sec_item is not None
                else:
                    sec_item = QTreeWidgetItem(self.tree)
                    sec_item.setData(COL_NAME, _ROLE_KIND, "section")
                    sec_item.setData(COL_NAME, _ROLE_SECTION, lbl)
                    sec_item.setData(COL_NAME, _ROLE_PIECE_ID, None)
                    sec_item.setFlags(
                        Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable
                        | Qt.ItemFlag.ItemIsUserCheckable
                        | Qt.ItemFlag.ItemIsDragEnabled
                    )

                vis_cs = Qt.CheckState.Unchecked if is_hidden else Qt.CheckState.Checked
                if sec_item.checkState(COL_VISIBLE) != vis_cs:
                    sec_item.setCheckState(COL_VISIBLE, vis_cs)
                lock_cs = Qt.CheckState.Checked if is_locked else Qt.CheckState.Unchecked
                if sec_item.checkState(COL_LOCKED) != lock_cs:
                    sec_item.setCheckState(COL_LOCKED, lock_cs)

                title = f"Section {lbl}" if not friendly else f"{lbl} — {friendly}"
                if state.solo_section == lbl:
                    title += " [Solo]"
                name_txt = f"{title} ({len(pieces)})"
                if sec_item.text(COL_NAME) != name_txt:
                    sec_item.setText(COL_NAME, name_txt)
                sec_item.setIcon(
                    COL_NAME,
                    _make_swatch_icon(section_accent_hex(lbl), visible=is_vis_eff),
                )

                if not pieces:
                    status_txt = "Empty"
                    status_col = QColor("#64748B")
                elif len(islands) > 1:
                    status_txt = f"⚠ {len(islands)} islands"
                    status_col = QColor("#D97706")
                elif sec_val is not None and not sec_val.is_valid:
                    status_txt = "✕ Y-seam"
                    status_col = QColor("#DC2626")
                elif lbl in conflict_secs:
                    status_txt = "⚠ Join"
                    status_col = QColor("#D97706")
                else:
                    status_txt = f"✓ {len(pieces)} pc"
                    status_col = QColor("#16A34A" if not self._dark_mode else "#4ADE80")

                if sec_item.text(COL_STATUS) != status_txt:
                    sec_item.setText(COL_STATUS, status_txt)
                sec_item.setForeground(COL_STATUS, status_col)
                sec_item.setToolTip(
                    COL_NAME,
                    f"Section {lbl}: {len(pieces)} piece(s). Double-click to set friendly note.",
                )

                font = sec_item.font(COL_NAME)
                font.setBold(lbl == self._active_section)
                font.setItalic(not is_vis_eff)
                sec_item.setFont(COL_NAME, font)

                for p_idx, p in enumerate(pieces):
                    if same_structure:
                        child = sec_item.child(p_idx)
                        assert child is not None
                    else:
                        child = QTreeWidgetItem(sec_item)
                        child.setData(COL_NAME, _ROLE_KIND, "piece")
                        child.setData(COL_NAME, _ROLE_SECTION, lbl)
                        child.setData(COL_NAME, _ROLE_PIECE_ID, p.piece_id)
                        child.setFlags(
                            Qt.ItemFlag.ItemIsEnabled
                            | Qt.ItemFlag.ItemIsSelectable
                        )
                    is_anchor = p.piece_number == 1
                    p_txt = f"{lbl}{p.piece_number}"
                    if is_anchor:
                        p_txt += " (Anchor #1)"
                    if child.text(COL_NAME) != p_txt:
                        child.setText(COL_NAME, p_txt)
                    child_status = "★ #1" if is_anchor else f"#{p.piece_number}"
                    if child.text(COL_STATUS) != child_status:
                        child.setText(COL_STATUS, child_status)
                    if prev_piece_id is not None and p.piece_id == prev_piece_id:
                        select_item = child

                if not same_structure and lbl in expanded_secs:
                    sec_item.setExpanded(True)
                if select_item is None and lbl == self._active_section:
                    select_item = sec_item

            if not same_structure and select_item is not None:
                self.tree.setCurrentItem(select_item)

            # Update top strip & footer button enablement
            if state.solo_section is not None:
                self.active_badge.setText(f"Solo: Section {state.solo_section}")
            else:
                self.active_badge.setText(f"Active: Section {self._active_section}")
            self.solo_btn.setChecked(state.solo_section == self._active_section)
            self._rebuild_merge_menu()
            self._update_button_states()
        finally:
            self._syncing = False

    def _rebuild_merge_menu(self) -> None:
        self.merge_menu.clear()
        sel_sec = self.selected_section_label() or self._active_section
        others = [s for s in self._section_labels if s != sel_sec]
        if not others:
            empty_act = self.merge_menu.addAction("No other sections")
            empty_act.setEnabled(False)
            return
        for target in others:
            act = self.merge_menu.addAction(f"Merge {sel_sec} into {target}")
            act.triggered.connect(
                lambda _checked=False, s=sel_sec, t=target: self.section_merged.emit(s, t)
            )

    def _update_button_states(self) -> None:
        sec = self.selected_section_label() or self._active_section
        pid = self.selected_piece_id()
        st = self._state_ref
        locked = st.is_section_locked(sec) if st is not None else False
        islands = st.section_connected_components(sec) if (st is not None and sec) else []

        self.anchor_btn.setEnabled(pid is not None and not locked)
        self.split_islands_btn.setEnabled(len(islands) > 1 and not locked)
        self.merge_btn.setEnabled(len(self._section_labels) > 1 and not locked)
        self.delete_btn.setEnabled(len(self._section_labels) > 1 and not locked)

    def selected_section_label(self) -> str | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        val = item.data(COL_NAME, _ROLE_SECTION)
        return str(val) if val else None

    def selected_piece_id(self) -> int | None:
        item = self.tree.currentItem()
        if item is None or item.data(COL_NAME, _ROLE_KIND) != "piece":
            return None
        val = item.data(COL_NAME, _ROLE_PIECE_ID)
        return int(val) if val is not None else None

    # ------------------------------------------------------------------
    # Handlers & Action triggers
    # ------------------------------------------------------------------

    def _on_solo_clicked(self) -> None:
        self.section_solo_toggled.emit(self._active_section)

    def _on_current_item_changed(
        self, current: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None
    ) -> None:
        if self._syncing or current is None:
            return
        kind = current.data(COL_NAME, _ROLE_KIND)
        sec = str(current.data(COL_NAME, _ROLE_SECTION) or "")
        if sec and sec != self._active_section:
            self._active_section = sec
            self.active_section_changed.emit(sec)
        if kind == "piece":
            pid = current.data(COL_NAME, _ROLE_PIECE_ID)
            self.piece_selected.emit(int(pid) if pid is not None else None)
        else:
            self.piece_selected.emit(None)
        self._rebuild_merge_menu()
        self._update_button_states()

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._syncing or item.data(COL_NAME, _ROLE_KIND) != "section":
            return
        sec = str(item.data(COL_NAME, _ROLE_SECTION) or "")
        if not sec:
            return
        if column == COL_VISIBLE:
            visible = item.checkState(COL_VISIBLE) == Qt.CheckState.Checked
            self.section_visibility_toggled.emit(sec, visible)
        elif column == COL_LOCKED:
            locked = item.checkState(COL_LOCKED) == Qt.CheckState.Checked
            self.section_lock_toggled.emit(sec, locked)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        if item.data(COL_NAME, _ROLE_KIND) == "section":
            sec = str(item.data(COL_NAME, _ROLE_SECTION) or "")
            if sec:
                self._prompt_rename_section(sec)

    def _on_rename_clicked(self) -> None:
        sec = self.selected_section_label() or self._active_section
        if sec:
            self._prompt_rename_section(sec)

    def _prompt_rename_section(self, sec: str) -> None:
        cur = self._state_ref.section_name(sec) if self._state_ref is not None else ""
        text, ok = QInputDialog.getText(
            self,
            f"Rename Section {sec}",
            f"Optional note/label for Section {sec} (blank clears):",
            text=cur,
        )
        if ok:
            self.section_renamed.emit(sec, text.strip())

    def move_selected_up(self) -> None:
        pid = self.selected_piece_id()
        sec = self.selected_section_label() or self._active_section
        if pid is not None and self._state_ref is not None:
            pcs = self._state_ref.pieces_in_section(sec)
            idx = next((i for i, p in enumerate(pcs) if p.piece_id == pid), -1)
            if idx > 0:
                self.piece_order_swapped.emit(sec, pcs[idx - 1].piece_id, pid)
            return
        if sec in self._section_labels:
            pos = self._section_labels.index(sec)
            if pos > 0:
                new_order = list(self._section_labels)
                new_order[pos - 1], new_order[pos] = new_order[pos], new_order[pos - 1]
                self.sections_reordered.emit(new_order)

    def move_selected_down(self) -> None:
        pid = self.selected_piece_id()
        sec = self.selected_section_label() or self._active_section
        if pid is not None and self._state_ref is not None:
            pcs = self._state_ref.pieces_in_section(sec)
            idx = next((i for i, p in enumerate(pcs) if p.piece_id == pid), -1)
            if 0 <= idx < len(pcs) - 1:
                self.piece_order_swapped.emit(sec, pid, pcs[idx + 1].piece_id)
            return
        if sec in self._section_labels:
            pos = self._section_labels.index(sec)
            if pos < len(self._section_labels) - 1:
                new_order = list(self._section_labels)
                new_order[pos], new_order[pos + 1] = new_order[pos + 1], new_order[pos]
                self.sections_reordered.emit(new_order)

    def anchor_selected_piece(self) -> None:
        pid = self.selected_piece_id()
        sec = self.selected_section_label()
        if pid is not None and sec:
            self.piece_anchor_requested.emit(sec, pid)

    def trigger_split_islands(self) -> None:
        sec = self.selected_section_label() or self._active_section
        if sec:
            self.section_split_islands.emit(sec)

    def trigger_merge_into(self, target_label: str) -> None:
        sec = self.selected_section_label() or self._active_section
        if sec and target_label and sec != target_label:
            self.section_merged.emit(sec, target_label)

    def trigger_delete_section(self, target_label: str | None = None) -> None:
        sec = self.selected_section_label() or self._active_section
        if sec:
            self.section_deleted.emit(sec, target_label or "")

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        kind = item.data(COL_NAME, _ROLE_KIND)
        sec = str(item.data(COL_NAME, _ROLE_SECTION) or "")
        st = self._state_ref
        locked = st.is_section_locked(sec) if st is not None else False
        menu = QMenu(self)

        if kind == "piece":
            pid = int(item.data(COL_NAME, _ROLE_PIECE_ID))
            act_anchor = QAction("Set as #1 Anchor Piece", menu)
            act_anchor.setEnabled(not locked)
            act_anchor.triggered.connect(lambda: self.piece_anchor_requested.emit(sec, pid))
            menu.addAction(act_anchor)

            act_earlier = QAction("Move Earlier in Sewing Order", menu)
            act_earlier.setEnabled(not locked)
            act_earlier.triggered.connect(self.move_selected_up)
            menu.addAction(act_earlier)

            act_later = QAction("Move Later in Sewing Order", menu)
            act_later.setEnabled(not locked)
            act_later.triggered.connect(self.move_selected_down)
            menu.addAction(act_later)

            move_menu = menu.addMenu("Move Piece to Section")
            move_menu.setEnabled(not locked)
            for tgt in self._section_labels:
                if tgt == sec:
                    continue
                act_m = move_menu.addAction(f"Section {tgt}")
                act_m.triggered.connect(
                    lambda _c=False, p_id=pid, t=tgt: self.piece_moved_to_section.emit(p_id, t)
                )
        else:
            act_active = QAction(f"Set Section {sec} Active", menu)
            act_active.triggered.connect(lambda: self.active_section_changed.emit(sec))
            menu.addAction(act_active)

            is_solo = st is not None and st.solo_section == sec
            act_solo = QAction(
                "Exit Solo Mode" if is_solo else f"Solo Section {sec}",
                menu,
            )
            act_solo.triggered.connect(lambda: self.section_solo_toggled.emit(sec))
            menu.addAction(act_solo)

            menu.addSeparator()
            act_ren = QAction(f"Rename Section {sec} Note…", menu)
            act_ren.triggered.connect(lambda: self._prompt_rename_section(sec))
            menu.addAction(act_ren)

            islands = st.section_connected_components(sec) if st is not None else []
            if len(islands) > 1:
                act_split = QAction(
                    f"Split {len(islands)} Disconnected Islands",
                    menu,
                )
                act_split.setEnabled(not locked)
                act_split.triggered.connect(lambda: self.section_split_islands.emit(sec))
                menu.addAction(act_split)

            others = [s for s in self._section_labels if s != sec]
            if others:
                merge_sub = menu.addMenu("Merge Section Into")
                merge_sub.setEnabled(not locked)
                for tgt in others:
                    act_mg = merge_sub.addAction(f"Section {tgt}")
                    act_mg.triggered.connect(
                        lambda _c=False, s=sec, t=tgt: self.section_merged.emit(s, t)
                    )
                act_del = QAction(f"Reassign / Remove Section {sec}", menu)
                act_del.setEnabled(not locked)
                act_del.triggered.connect(lambda: self.section_deleted.emit(sec, ""))
                menu.addAction(act_del)

        menu.exec(self.tree.viewport().mapToGlobal(pos))
