from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMenu,
    QPushButton,
    QSlider,
    QToolButton,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import GridLayer, Layer, LayerGroup
from gracie_blue.operations.layer_relationships import LayerOverlapWarning
from gracie_blue.ui.icons import render_ui_icon
from gracie_blue.ui.layers_panel_menus import (
    build_group_row_context_menu,
    build_layer_row_context_menu,
    build_overlap_details_menu,
)
from gracie_blue.ui.layers_panel_tree import (
    COL_LOCKED as COL_LOCKED,
)
from gracie_blue.ui.layers_panel_tree import (
    COL_NAME as COL_NAME,
)
from gracie_blue.ui.layers_panel_tree import (
    COL_TYPE as COL_TYPE,
)
from gracie_blue.ui.layers_panel_tree import (
    COL_VISIBLE as COL_VISIBLE,
)
from gracie_blue.ui.layers_panel_tree import (
    LAYER_TYPE_LABELS as LAYER_TYPE_LABELS,
)
from gracie_blue.ui.layers_panel_tree import (
    ROLE_ITEM_KIND,
    _LayerTreeWidget,
    collect_displayed_layer_ids,
    populate_layer_tree,
    style_active_badge,
    style_overlap_banner,
    target_structure_signature,
    tree_structure_signature,
)
from gracie_blue.ui.layers_panel_tree import (
    _make_grid_color_icon as _make_grid_color_icon,
)
from gracie_blue.ui.layers_panel_tree import (
    format_layer_type as format_layer_type,
)
from gracie_blue.ui.theme import ThemeName


class LayersPanelWidget(QWidget):
    """Illustrator-style Layers panel with grouping, grid-bound cues, and overlap warnings."""

    active_layer_changed = Signal(str)  # layer_id
    layer_visibility_changed = Signal(str, bool)  # layer_id, visible
    layer_lock_changed = Signal(str, bool)  # layer_id, locked
    layer_opacity_changed = Signal(str, float)  # layer_id, opacity (0.0..1.0)
    layer_renamed = Signal(str, str)  # layer_id, new_name
    layer_added = Signal()
    layer_duplicated = Signal(str)  # layer_id
    border_layer_added = Signal()
    freeform_layer_added = Signal()
    reference_layer_added = Signal()
    fpp_layer_added = Signal()
    layer_deleted = Signal(str)  # layer_id
    layer_reordered = Signal(list)  # list[str] in bottom-to-top document order
    layer_grid_color_requested = Signal(str)  # layer_id
    layer_convert_to_modular_requested = Signal(str)  # layer_id
    layer_solo_requested = Signal(str)  # layer_id
    show_all_layers_requested = Signal()
    unlock_all_layers_requested = Signal()

    # Milestone 30 Group & Overlap Signals
    group_created = Signal(list)  # list[str] layer_ids
    group_ungrouped = Signal(str)  # group_id
    group_visibility_changed = Signal(str, bool)  # group_id, visible
    group_lock_changed = Signal(str, bool)  # group_id, locked
    group_renamed = Signal(str, str)  # group_id, new_name
    group_duplicated = Signal(str)  # group_id
    group_moved_in_stack = Signal(str, int)  # group_id, delta (+1 up / -1 down)
    group_translate_requested = Signal(str)  # group_id
    group_collapsed_changed = Signal(str, bool)  # group_id, collapsed
    layer_added_to_group = Signal(str, str)  # layer_id, group_id
    layer_removed_from_group = Signal(str)  # layer_id
    overlap_select_layer_requested = Signal(str)  # layer_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layers_by_id: dict[str, Layer] = {}
        self._groups_by_id: dict[str, LayerGroup] = {}
        self._groups_order: list[LayerGroup] = []
        self._overlap_warnings: list[LayerOverlapWarning] = []
        self._overlapping_layer_ids: set[str] = set()
        self._syncing: bool = False
        self._in_item_changed: bool = False
        self._deferred_set_layers_args: (
            tuple[
                list[Layer],
                str | None,
                list[LayerGroup] | None,
                list[LayerOverlapWarning] | None,
            ]
            | None
        ) = None
        self._dark_mode: bool = False

        # Active-layer status strip + Opacity row
        self.active_layer_badge = QLabel("Active: —")
        self._style_active_badge()
        self.active_layer_badge.setToolTip("Currently active layer receiving canvas edits")

        opacity_row = QHBoxLayout()
        opacity_row.setContentsMargins(6, 2, 6, 2)
        opacity_row.setSpacing(6)
        opacity_label = QLabel("Opacity:")
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(100)
        self.opacity_slider.setToolTip("Adjust the opacity of the selected layer (0% – 100%)")
        self.opacity_value_label = QLabel("100%")
        self.opacity_value_label.setMinimumWidth(36)
        self.opacity_value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        opacity_row.addWidget(opacity_label)
        opacity_row.addWidget(self.opacity_slider, 1)
        opacity_row.addWidget(self.opacity_value_label)

        # Layer list (top row = topmost rendered layer)
        self.tree = _LayerTreeWidget(self)
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Vis", "Lock", "Layer", "Type"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setToolTip(
            "Drag layers to reorder, Ctrl/Shift-select to group, double-click to rename, "
            "or right-click for actions"
        )
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COL_VISIBLE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_LOCKED, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_TYPE, QHeaderView.ResizeMode.ResizeToContents)

        # Non-blocking overlap warning banner
        self.overlap_warning_banner = QFrame(self)
        self.overlap_warning_banner.setVisible(False)
        warn_row = QHBoxLayout(self.overlap_warning_banner)
        warn_row.setContentsMargins(6, 4, 6, 4)
        warn_row.setSpacing(6)
        self.overlap_warning_label = QLabel("")
        self.overlap_warning_label.setWordWrap(True)
        self.overlap_details_btn = QPushButton("Details ▾")
        self.overlap_details_btn.setProperty("compact", True)
        self.overlap_details_btn.clicked.connect(self._on_overlap_details_clicked)
        warn_row.addWidget(self.overlap_warning_label, 1)
        warn_row.addWidget(self.overlap_details_btn)
        self._style_overlap_banner()

        # Icon-first compact action bar
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(6, 2, 6, 6)
        btn_row.setSpacing(4)

        self.add_layer_menu = QMenu(self)
        self.add_layer_menu.setToolTipsVisible(True)
        self.action_add_grid = QAction("Grid Layer", self)
        self.action_add_grid.setToolTip("Add a new quilt block or tessellation grid layer")
        self.action_add_border = QAction("Border Layer…", self)
        self.action_add_border.setToolTip(
            "Add a solid or pieced border around your quilt or a grid"
        )
        self.action_add_freeform = QAction("Freeform / Appliqué Layer", self)
        self.action_add_freeform.setToolTip("Add a layer for free-positioned shapes and blocks")
        self.action_add_reference = QAction("Reference Tracing Image…", self)
        self.action_add_reference.setToolTip("Import a translucent image to trace over")
        self.action_add_fpp = QAction("FPP Template Layer…", self)
        self.action_add_fpp.setToolTip("Add a numbered Foundation Paper Piecing template layer")

        self.action_add_grid.triggered.connect(self.layer_added.emit)
        self.action_add_border.triggered.connect(self.border_layer_added.emit)
        self.action_add_freeform.triggered.connect(self.freeform_layer_added.emit)
        self.action_add_reference.triggered.connect(self.reference_layer_added.emit)
        self.action_add_fpp.triggered.connect(self.fpp_layer_added.emit)

        self.add_layer_menu.addAction(self.action_add_grid)
        self.add_layer_menu.addAction(self.action_add_border)
        self.add_layer_menu.addAction(self.action_add_freeform)
        self.add_layer_menu.addSeparator()
        self.add_layer_menu.addAction(self.action_add_reference)
        self.add_layer_menu.addAction(self.action_add_fpp)

        self.add_layer_button = QToolButton(self)
        self.add_layer_button.setToolTip(
            "Add Layer (Ctrl+Shift+N) — click to add a Grid layer, or open the dropdown "
            "for Border, Freeform, Reference, or FPP layers"
        )
        self.add_layer_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.add_layer_button.setMenu(self.add_layer_menu)
        self.add_layer_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.add_layer_button.setIconSize(QSize(18, 18))
        self.add_layer_button.setProperty("compactBar", True)
        self.add_layer_button.setFixedSize(36, 28)
        self.add_button = self.add_layer_button

        self.group_button = QPushButton("Group")
        self.group_button.setProperty("compact", True)
        self.group_button.setProperty("compactBar", True)
        self.group_button.setFixedHeight(28)
        self.group_button.setMaximumWidth(48)
        self.group_button.setToolTip("Group selected layers, or Ungroup the selected group")
        self.group_button.clicked.connect(self._on_group_button_clicked)

        self.move_up_button = self._make_icon_button(
            "Move Layer Up — bring the selected layer one level higher in stacking order"
        )
        self.duplicate_button = self._make_icon_button(
            "Duplicate Layer (Ctrl+J) — create an editable copy of the selected layer"
        )
        self.move_down_button = self._make_icon_button(
            "Move Layer Down — send the selected layer one level lower in stacking order"
        )
        self.rename_button = self._make_icon_button(
            "Rename Layer — change the selected layer's name"
        )
        self.delete_button = self._make_icon_button(
            "Delete Layer — permanently remove the selected layer"
        )
        self._refresh_icons()

        btn_row.addWidget(self.add_layer_button)
        btn_row.addWidget(self.duplicate_button)
        btn_row.addWidget(self.group_button)
        btn_row.addStretch(1)
        btn_row.addWidget(self.move_up_button)
        btn_row.addWidget(self.move_down_button)
        btn_row.addWidget(self.rename_button)
        btn_row.addWidget(self.delete_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.active_layer_badge)
        layout.addLayout(opacity_row)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.overlap_warning_banner)
        layout.addLayout(btn_row)

        # Wire internal signals
        self.tree.currentItemChanged.connect(self._on_current_item_changed)
        self.tree.itemSelectionChanged.connect(self._on_item_selection_changed)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.itemExpanded.connect(lambda item: self._on_group_expand_toggled(item, False))
        self.tree.itemCollapsed.connect(lambda item: self._on_group_expand_toggled(item, True))
        self.tree.rows_reordered.connect(self._on_rows_reordered)
        self.tree.delete_requested.connect(self._on_delete_clicked)
        self.tree.rename_requested.connect(self._on_rename_clicked)
        self.tree.toggle_visibility_requested.connect(self._on_toggle_selected_visibility)
        self.tree.grid_color_icon_clicked.connect(self._on_grid_color_icon_clicked)
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider_changed)

        self.add_layer_button.clicked.connect(self.layer_added.emit)
        self.duplicate_button.clicked.connect(self._on_duplicate_clicked)
        self.delete_button.clicked.connect(self._on_delete_clicked)
        self.move_up_button.clicked.connect(self.move_selected_up)
        self.move_down_button.clicked.connect(self.move_selected_down)
        self.rename_button.clicked.connect(self._on_rename_clicked)

    # ------------------------------------------------------------------
    # Theme & Icon helpers
    # ------------------------------------------------------------------

    def _on_grid_color_icon_clicked(self, layer_id: str) -> None:
        layer = self._layers_by_id.get(layer_id)
        if isinstance(layer, GridLayer):
            self.layer_grid_color_requested.emit(layer_id)

    @staticmethod
    def _make_icon_button(tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setProperty("compactBar", True)
        btn.setToolTip(tooltip)
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 28)
        return btn

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh vector icon colors and banners for Light or Dark Studio theme."""
        self._dark_mode = theme == "dark"
        self._style_active_badge()
        self._style_overlap_banner()
        self._refresh_icons()

    def _style_active_badge(self) -> None:
        style_active_badge(self.active_layer_badge, dark_mode=self._dark_mode)

    def _style_overlap_banner(self) -> None:
        style_overlap_banner(
            self.overlap_warning_banner,
            self.overlap_warning_label,
            self.overlap_details_btn,
            dark_mode=self._dark_mode,
        )

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.add_layer_button.setIcon(render_ui_icon("add_layer", size=18, dark_mode=dm))
        self.duplicate_button.setIcon(render_ui_icon("copy", size=16, dark_mode=dm))
        self.move_up_button.setIcon(render_ui_icon("arrow_up", size=16, dark_mode=dm))
        self.move_down_button.setIcon(render_ui_icon("arrow_down", size=16, dark_mode=dm))
        self.rename_button.setIcon(render_ui_icon("rename", size=16, dark_mode=dm))
        self.delete_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_layers(
        self,
        layers: list[Layer],
        *,
        active_layer_id: str | None = None,
        layer_groups: list[LayerGroup] | None = None,
        overlap_warnings: list[LayerOverlapWarning] | None = None,
    ) -> None:
        """Sync the panel with the document's bottom-to-top layers, groups, and overlaps."""
        ordered = list(reversed(layers))
        groups_list = list(layer_groups or ())
        groups_by_id = {grp.id: grp for grp in groups_list}
        has_active_groups = any(ly.group_id in groups_by_id for ly in ordered)
        same_structure = tree_structure_signature(self.tree) == target_structure_signature(
            ordered, groups_by_id
        )
        # Never call tree.clear() synchronously inside QTreeWidget.itemChanged (C++ UAF crash)
        if self._in_item_changed and not same_structure:
            already_queued = self._deferred_set_layers_args is not None
            self._deferred_set_layers_args = (
                list(layers),
                active_layer_id,
                list(groups_list),
                list(overlap_warnings or ()),
            )
            if not already_queued:
                QTimer.singleShot(0, self._flush_deferred_set_layers)
            return

        prev_sync = self._syncing
        self._syncing = True
        try:
            self._layers_by_id = {layer.id: layer for layer in layers}
            self._groups_order = groups_list
            self._groups_by_id = groups_by_id
            self._overlap_warnings = list(overlap_warnings or ())
            self._overlapping_layer_ids = {
                lid
                for w in self._overlap_warnings
                for lid in (w.layer_a_id, w.layer_b_id)
            }
            self._update_overlap_banner()

            selected_item = populate_layer_tree(
                self.tree,
                layers,
                ordered=ordered,
                same_structure=same_structure,
                has_active_groups=has_active_groups,
                active_layer_id=active_layer_id,
                layers_by_id=self._layers_by_id,
                groups_by_id=self._groups_by_id,
                overlapping_layer_ids=self._overlapping_layer_ids,
                dark_mode=self._dark_mode,
            )
            if selected_item is not None and self.tree.currentItem() is not selected_item:
                self.tree.setCurrentItem(selected_item)
        finally:
            self._syncing = prev_sync

        self._sync_controls_for_selection()

    def _flush_deferred_set_layers(self) -> None:
        args = self._deferred_set_layers_args
        self._deferred_set_layers_args = None
        if args is None:
            return
        layers, active_layer_id, layer_groups, overlap_warnings = args
        self.set_layers(
            layers,
            active_layer_id=active_layer_id,
            layer_groups=layer_groups,
            overlap_warnings=overlap_warnings,
        )

    def _update_overlap_banner(self) -> None:
        count = len(self._overlap_warnings)
        if count <= 0:
            self.overlap_warning_banner.setVisible(False)
            self.overlap_warning_label.setText("")
            return
        noun = "overlap" if count == 1 else "overlaps"
        self.overlap_warning_label.setText(f"⚠ {count} layer {noun}")
        self.overlap_warning_banner.setToolTip(
            "\n".join(w.message for w in self._overlap_warnings)
        )
        self.overlap_warning_banner.setVisible(True)

    def _on_overlap_details_clicked(self) -> None:
        if not self._overlap_warnings:
            return
        menu = build_overlap_details_menu(self, self._overlap_warnings)
        pos = self.overlap_details_btn.mapToGlobal(QPoint(0, self.overlap_details_btn.height()))
        menu.exec(pos)

    def selected_layer_id(self) -> str | None:
        item = self.tree.currentItem()
        if item is None or item.data(COL_NAME, ROLE_ITEM_KIND) == "group":
            return None
        layer_id = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
        return str(layer_id) if layer_id is not None else None

    def selected_layer_ids(self) -> list[str]:
        """Return all currently selected layer IDs in top-to-bottom UI order."""
        ids: list[str] = []
        for item in self.tree.selectedItems():
            if item.data(COL_NAME, ROLE_ITEM_KIND) == "group":
                for c in range(item.childCount()):
                    ch = item.child(c)
                    if ch is not None:
                        lid = str(ch.data(COL_NAME, Qt.ItemDataRole.UserRole))
                        if lid not in ids:
                            ids.append(lid)
            else:
                lid = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
                if lid is not None and str(lid) not in ids:
                    ids.append(str(lid))
        return ids

    def selected_group_id(self) -> str | None:
        item = self.tree.currentItem()
        if item is not None and item.data(COL_NAME, ROLE_ITEM_KIND) == "group":
            gid = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
            return str(gid) if gid is not None else None
        return None

    def select_layer(self, layer_id: str) -> bool:
        for idx in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(idx)
            if top is None:
                continue
            if (
                top.data(COL_NAME, ROLE_ITEM_KIND) != "group"
                and top.data(COL_NAME, Qt.ItemDataRole.UserRole) == layer_id
            ):
                self.tree.setCurrentItem(top)
                return True
            for c in range(top.childCount()):
                ch = top.child(c)
                if ch is not None and ch.data(COL_NAME, Qt.ItemDataRole.UserRole) == layer_id:
                    top.setExpanded(True)
                    self.tree.setCurrentItem(ch)
                    return True
        return False

    def displayed_layer_ids(self) -> list[str]:
        """Return layer IDs in top-to-bottom UI display order."""
        return collect_displayed_layer_ids(self.tree)

    def move_selected_up(self) -> None:
        """Raise the selected layer or group one slot higher in z-order."""
        gid = self.selected_group_id()
        if gid is not None:
            self.group_moved_in_stack.emit(gid, 1)
            return
        item = self.tree.currentItem()
        if item is None:
            return
        parent = item.parent()
        if parent is not None:
            row = parent.indexOfChild(item)
            if row <= 0:
                return
            self._move_child_row(parent, row, row - 1)
            return
        row = self.tree.indexOfTopLevelItem(item)
        if row <= 0:
            return
        self._move_row(row, row - 1)

    def move_selected_down(self) -> None:
        """Lower the selected layer or group one slot in z-order."""
        gid = self.selected_group_id()
        if gid is not None:
            self.group_moved_in_stack.emit(gid, -1)
            return
        item = self.tree.currentItem()
        if item is None:
            return
        parent = item.parent()
        if parent is not None:
            row = parent.indexOfChild(item)
            if row < 0 or row >= parent.childCount() - 1:
                return
            self._move_child_row(parent, row, row + 1)
            return
        row = self.tree.indexOfTopLevelItem(item)
        if row < 0 or row >= self.tree.topLevelItemCount() - 1:
            return
        self._move_row(row, row + 1)

    def set_selected_opacity(self, opacity: float) -> None:
        pct = max(0, min(100, round(opacity * 100)))
        self.opacity_slider.setValue(pct)

    # ------------------------------------------------------------------
    # Internal handlers
    # ------------------------------------------------------------------

    def _move_row(self, from_row: int, to_row: int) -> None:
        prev_sync = self._syncing
        self._syncing = True
        try:
            taken = self.tree.takeTopLevelItem(from_row)
            if taken is None:
                return
            self.tree.insertTopLevelItem(to_row, taken)
            self.tree.setCurrentItem(taken)
        finally:
            self._syncing = prev_sync
        self._sync_controls_for_selection()
        self._emit_reordered()

    def _move_child_row(self, parent: QTreeWidgetItem, from_row: int, to_row: int) -> None:
        prev_sync = self._syncing
        self._syncing = True
        try:
            taken = parent.takeChild(from_row)
            if taken is None:
                return
            parent.insertChild(to_row, taken)
            self.tree.setCurrentItem(taken)
        finally:
            self._syncing = prev_sync
        self._sync_controls_for_selection()
        self._emit_reordered()

    def _emit_reordered(self) -> None:
        bottom_to_top = list(reversed(self.displayed_layer_ids()))
        self.layer_reordered.emit(bottom_to_top)

    def build_layer_context_menu(self, layer_id: str) -> QMenu | None:
        """Build the right-click context menu for a layer row in the Layers panel."""
        layer = self._layers_by_id.get(layer_id)
        if layer is None:
            return None
        row_idx, row_count = -1, self.tree.topLevelItemCount()
        for idx in range(row_count):
            it = self.tree.topLevelItem(idx)
            if it is not None and it.data(COL_NAME, Qt.ItemDataRole.UserRole) == layer_id:
                row_idx = idx
                break
            if it is not None:
                for c in range(it.childCount()):
                    ch = it.child(c)
                    if ch is not None and ch.data(COL_NAME, Qt.ItemDataRole.UserRole) == layer_id:
                        row_idx = c
                        row_count = it.childCount()
                        break
        return build_layer_row_context_menu(
            self,
            layer,
            row_idx=row_idx,
            row_count=row_count,
            groups=self._groups_order,
            selected_layer_ids=self.selected_layer_ids(),
        )

    def build_group_context_menu(self, group_id: str) -> QMenu | None:
        """Build the right-click context menu for a LayerGroup folder row."""
        grp = self._groups_by_id.get(group_id)
        if grp is None:
            return None
        members = [ly for ly in self._layers_by_id.values() if ly.group_id == group_id]
        top_idx = -1
        top_count = self.tree.topLevelItemCount()
        for idx in range(top_count):
            it = self.tree.topLevelItem(idx)
            if (
                it is not None
                and it.data(COL_NAME, ROLE_ITEM_KIND) == "group"
                and it.data(COL_NAME, Qt.ItemDataRole.UserRole) == group_id
            ):
                top_idx = idx
                break
        return build_group_row_context_menu(
            self,
            grp,
            members,
            top_row_idx=top_idx,
            top_row_count=top_count,
        )

    def _on_tree_context_menu(self, pos: QPoint) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        item_id = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
        if not item_id:
            return
        if item.data(COL_NAME, ROLE_ITEM_KIND) == "group":
            menu = self.build_group_context_menu(str(item_id))
        else:
            menu = self.build_layer_context_menu(str(item_id))
        if menu is not None:
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _sync_controls_for_selection(self) -> None:
        gid = self.selected_group_id()
        layer_id = self.selected_layer_id()
        layer = self._layers_by_id.get(layer_id) if layer_id is not None else None
        count = len(self._layers_by_id)
        item = self.tree.currentItem()

        prev_sync = self._syncing
        self._syncing = True
        try:
            for idx in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(idx)
                if top is None:
                    continue
                fnt = top.font(COL_NAME)
                fnt.setBold(top is item)
                top.setFont(COL_NAME, fnt)
                for c in range(top.childCount()):
                    ch = top.child(c)
                    if ch is not None:
                        cfnt = ch.font(COL_NAME)
                        cfnt.setBold(ch is item)
                        ch.setFont(COL_NAME, cfnt)

            if gid is not None and gid in self._groups_by_id:
                grp = self._groups_by_id[gid]
                members = [ly for ly in self._layers_by_id.values() if ly.group_id == gid]
                self.active_layer_badge.setText(f"Group: {grp.name} ({len(members)} layers)")
                self.opacity_slider.setEnabled(False)
                self.opacity_slider.setValue(100)
                self.opacity_value_label.setText("—")
            elif layer is not None:
                pct = round(layer.opacity * 100)
                lock_tag = " [Locked]" if layer.locked else ""
                vis_tag = " [Hidden]" if not layer.visible else ""
                self.active_layer_badge.setText(
                    f"Active: {layer.name} ({format_layer_type(layer.type)}){lock_tag}{vis_tag}"
                )
                self.opacity_slider.setEnabled(True)
                self.opacity_slider.setValue(pct)
                self.opacity_value_label.setText(f"{pct}%")
            else:
                self.active_layer_badge.setText("Active: —")
                self.opacity_slider.setEnabled(False)
                self.opacity_slider.setValue(100)
                self.opacity_value_label.setText("—")
        finally:
            self._syncing = prev_sync

        if gid is not None:
            top_row = self.tree.indexOfTopLevelItem(item) if item is not None else -1
            top_cnt = self.tree.topLevelItemCount()
            self.group_button.setText("Ungroup")
            self.group_button.setEnabled(True)
            self.duplicate_button.setEnabled(True)
            self.delete_button.setEnabled(False)
            self.move_up_button.setEnabled(top_row > 0)
            self.move_down_button.setEnabled(0 <= top_row < top_cnt - 1)
            self.rename_button.setEnabled(True)
            return

        self.group_button.setText("Group")
        self.group_button.setEnabled(len(self.selected_layer_ids()) >= 1)
        parent = item.parent() if item is not None else None
        if parent is not None:
            row = parent.indexOfChild(item)
            sib_count = parent.childCount()
        else:
            row = self.tree.indexOfTopLevelItem(item) if item is not None else -1
            sib_count = self.tree.topLevelItemCount()
        self.duplicate_button.setEnabled(layer is not None)
        self.delete_button.setEnabled(layer is not None and count > 1)
        self.move_up_button.setEnabled(layer is not None and row > 0)
        self.move_down_button.setEnabled(layer is not None and 0 <= row < sib_count - 1)
        self.rename_button.setEnabled(layer is not None)

    def _on_group_button_clicked(self) -> None:
        gid = self.selected_group_id()
        if gid is not None:
            self.group_ungrouped.emit(gid)
            return
        ids = self.selected_layer_ids()
        if ids:
            self.group_created.emit(ids)

    def _on_group_expand_toggled(self, item: QTreeWidgetItem, collapsed: bool) -> None:
        if self._syncing:
            return
        if item.data(COL_NAME, ROLE_ITEM_KIND) == "group":
            gid = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
            if gid is not None:
                self.group_collapsed_changed.emit(str(gid), collapsed)

    def _on_item_selection_changed(self) -> None:
        if self._syncing:
            return
        self._sync_controls_for_selection()

    def _on_current_item_changed(
        self,
        current: QTreeWidgetItem | None,
        _previous: QTreeWidgetItem | None,
    ) -> None:
        if self._syncing:
            return
        self._sync_controls_for_selection()
        if current is not None and current.data(COL_NAME, ROLE_ITEM_KIND) != "group":
            layer_id = current.data(COL_NAME, Qt.ItemDataRole.UserRole)
            if layer_id is not None:
                self.active_layer_changed.emit(str(layer_id))

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._syncing:
            return
        item_id = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
        if item_id is None:
            return
        item_id_str = str(item_id)

        prev_in = self._in_item_changed
        self._in_item_changed = True
        try:
            if item.data(COL_NAME, ROLE_ITEM_KIND) == "group":
                grp = self._groups_by_id.get(item_id_str)
                if grp is None:
                    return
                if column == COL_VISIBLE:
                    self.group_visibility_changed.emit(
                        item_id_str, item.checkState(COL_VISIBLE) == Qt.CheckState.Checked
                    )
                elif column == COL_LOCKED:
                    self.group_lock_changed.emit(
                        item_id_str, item.checkState(COL_LOCKED) == Qt.CheckState.Checked
                    )
                elif column == COL_NAME:
                    new_name = item.text(COL_NAME).strip()
                    if not new_name:
                        prev = self._syncing
                        self._syncing = True
                        try:
                            item.setText(COL_NAME, grp.name)
                        finally:
                            self._syncing = prev
                        return
                    if new_name != grp.name:
                        self.group_renamed.emit(item_id_str, new_name)
                return

            layer = self._layers_by_id.get(item_id_str)
            if layer is None:
                return
            if column == COL_VISIBLE:
                visible = item.checkState(COL_VISIBLE) == Qt.CheckState.Checked
                if visible != layer.visible:
                    self.layer_visibility_changed.emit(item_id_str, visible)
            elif column == COL_LOCKED:
                locked = item.checkState(COL_LOCKED) == Qt.CheckState.Checked
                if locked != layer.locked:
                    self.layer_lock_changed.emit(item_id_str, locked)
            elif column == COL_NAME:
                new_name = item.text(COL_NAME).strip()
                if not new_name:
                    prev = self._syncing
                    self._syncing = True
                    try:
                        item.setText(COL_NAME, layer.name)
                    finally:
                        self._syncing = prev
                    return
                if new_name != layer.name:
                    self.layer_renamed.emit(item_id_str, new_name)
        finally:
            self._in_item_changed = prev_in

    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        if column == COL_NAME:
            self.tree.editItem(item, COL_NAME)

    def _on_rows_reordered(self) -> None:
        if self._syncing:
            return
        self._sync_controls_for_selection()
        self._emit_reordered()

    def _on_toggle_selected_visibility(self) -> None:
        gid = self.selected_group_id()
        if gid is not None:
            members = [ly for ly in self._layers_by_id.values() if ly.group_id == gid]
            all_vis = all(m.visible for m in members) if members else True
            self.group_visibility_changed.emit(gid, not all_vis)
            return
        layer_id = self.selected_layer_id()
        if layer_id is None:
            return
        layer = self._layers_by_id.get(layer_id)
        if layer is not None:
            self.layer_visibility_changed.emit(layer_id, not layer.visible)

    def _on_opacity_slider_changed(self, value: int) -> None:
        self.opacity_value_label.setText(f"{value}%")
        if self._syncing:
            return
        layer_id = self.selected_layer_id()
        if layer_id is not None:
            self.layer_opacity_changed.emit(layer_id, value / 100.0)

    def _on_duplicate_clicked(self) -> None:
        gid = self.selected_group_id()
        if gid is not None:
            self.group_duplicated.emit(gid)
            return
        layer_id = self.selected_layer_id()
        if layer_id is not None:
            self.layer_duplicated.emit(layer_id)

    def _on_delete_clicked(self) -> None:
        layer_id = self.selected_layer_id()
        if layer_id is not None and len(self._layers_by_id) > 1:
            self.layer_deleted.emit(layer_id)

    def _on_rename_clicked(self) -> None:
        gid = self.selected_group_id()
        if gid is not None and gid in self._groups_by_id:
            grp = self._groups_by_id[gid]
            new_name, accepted = QInputDialog.getText(
                self, "Rename Group", "Group name:", text=grp.name
            )
            if accepted and new_name.strip() and new_name.strip() != grp.name:
                self.group_renamed.emit(gid, new_name.strip())
            return
        layer_id = self.selected_layer_id()
        if layer_id is None:
            return
        layer = self._layers_by_id.get(layer_id)
        if layer is None:
            return
        new_name, accepted = QInputDialog.getText(
            self, "Rename Layer", "Layer name:", text=layer.name
        )
        if accepted and new_name.strip() and new_name.strip() != layer.name:
            self.layer_renamed.emit(layer_id, new_name.strip())
