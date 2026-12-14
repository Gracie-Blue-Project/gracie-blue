from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QDropEvent, QIcon, QKeyEvent, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMenu,
    QPushButton,
    QSlider,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    GridLayer,
    Layer,
    resolve_grid_line_color,
    should_show_grid_color_badge,
)
from gracie_blue.ui.icons import render_tool_icon, render_ui_icon
from gracie_blue.ui.theme import ThemeName, get_studio_palette

COL_VISIBLE = 0
COL_LOCKED = 1
COL_NAME = 2
COL_TYPE = 3

LAYER_TYPE_LABELS: dict[str, str] = {
    "background": "Background",
    "grid": "Grid",
    "border": "Border",
    "freeform": "Freeform",
    "reference": "Reference",
    "fpp": "FPP",
}


def format_layer_type(layer_type: str) -> str:
    """Return a clean human-readable display label for a layer type."""
    return LAYER_TYPE_LABELS.get(layer_type, layer_type.replace("_", " ").title())


def _make_grid_color_icon(color_hex: str, *, visible: bool = True) -> QIcon:
    """Render a crisp 12x12 circular color indicator matching a GridLayer's canvas guide lines."""
    px = QPixmap(14, 14)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    fill = QColor(color_hex)
    if not visible:
        fill.setAlpha(110)
    border = QColor(0, 0, 0, 70 if visible else 40)
    painter.setBrush(fill)
    painter.setPen(QPen(border, 1.0))
    painter.drawEllipse(QRectF(2.5, 2.5, 9.0, 9.0))
    painter.end()
    return QIcon(px)


class _LayerTreeWidget(QTreeWidget):
    """Flat top-level tree widget supporting drag-and-drop sibling reordering & shortcuts."""

    rows_reordered = Signal()
    delete_requested = Signal()
    rename_requested = Signal()
    toggle_visibility_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setUniformRowHeights(True)
        self.setIconSize(QSize(14, 14))
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

    def dropEvent(self, event: QDropEvent) -> None:
        super().dropEvent(event)
        self.rows_reordered.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.state() != QAbstractItemView.State.EditingState:
            if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                self.delete_requested.emit()
                event.accept()
                return
            if event.key() == Qt.Key.Key_F2:
                self.rename_requested.emit()
                event.accept()
                return
            if event.key() == Qt.Key.Key_Space and not event.modifiers():
                self.toggle_visibility_requested.emit()
                event.accept()
                return
        super().keyPressEvent(event)


class LayersPanelWidget(QWidget):
    """Illustrator-style Layers panel (add, rename, reorder, hide/show, lock, opacity)."""

    active_layer_changed = Signal(str)  # layer_id
    layer_visibility_changed = Signal(str, bool)  # layer_id, visible
    layer_lock_changed = Signal(str, bool)  # layer_id, locked
    layer_opacity_changed = Signal(str, float)  # layer_id, opacity (0.0..1.0)
    layer_renamed = Signal(str, str)  # layer_id, new_name
    layer_added = Signal()
    layer_duplicated = Signal(str)  # layer_id
    border_layer_added = Signal()
    freeform_layer_added = Signal()
    background_layer_added = Signal()
    reference_layer_added = Signal()
    fpp_layer_added = Signal()
    layer_deleted = Signal(str)  # layer_id
    layer_reordered = Signal(list)  # list[str] in bottom-to-top document order
    layer_grid_color_requested = Signal(str)  # layer_id
    layer_convert_to_modular_requested = Signal(str)  # layer_id
    layer_solo_requested = Signal(str)  # layer_id
    show_all_layers_requested = Signal()
    unlock_all_layers_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layers_by_id: dict[str, Layer] = {}
        self._syncing: bool = False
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
            "Drag layers to reorder, double-click to rename, or right-click for actions"
        )
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COL_VISIBLE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_LOCKED, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_TYPE, QHeaderView.ResizeMode.ResizeToContents)

        # Icon-first compact action bar (Add Layer ▾ menu + crisp arrow/rename/trash icons)
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(6, 2, 6, 6)
        btn_row.setSpacing(4)

        self.add_layer_menu = QMenu(self)
        self.add_layer_menu.setToolTipsVisible(True)
        self.action_add_grid = QAction("Grid Layer", self)
        self.action_add_grid.setToolTip("Add a new quilt block or tessellation grid layer")
        self.action_add_border = QAction("Border Layer…", self)
        self.action_add_border.setToolTip("Add a solid or pieced border around your quilt")
        self.action_add_freeform = QAction("Freeform / Appliqué Layer", self)
        self.action_add_freeform.setToolTip("Add a layer for free-positioned shapes and blocks")
        self.action_add_background = QAction("Background Layer (Solid / Fabric)", self)
        self.action_add_background.setToolTip(
            "Add a solid color or fabric background layer that sits beneath other layers"
        )
        self.action_add_reference = QAction("Reference Tracing Image…", self)
        self.action_add_reference.setToolTip("Import a translucent image to trace over")
        self.action_add_fpp = QAction("FPP Template Layer…", self)
        self.action_add_fpp.setToolTip("Add a numbered Foundation Paper Piecing template layer")

        self.action_add_grid.triggered.connect(self.layer_added.emit)
        self.action_add_border.triggered.connect(self.border_layer_added.emit)
        self.action_add_freeform.triggered.connect(self.freeform_layer_added.emit)
        self.action_add_background.triggered.connect(self.background_layer_added.emit)
        self.action_add_reference.triggered.connect(self.reference_layer_added.emit)
        self.action_add_fpp.triggered.connect(self.fpp_layer_added.emit)

        self.add_layer_menu.addAction(self.action_add_grid)
        self.add_layer_menu.addAction(self.action_add_border)
        self.add_layer_menu.addAction(self.action_add_freeform)
        self.add_layer_menu.addAction(self.action_add_background)
        self.add_layer_menu.addSeparator()
        self.add_layer_menu.addAction(self.action_add_reference)
        self.add_layer_menu.addAction(self.action_add_fpp)

        self.add_layer_button = QToolButton(self)
        self.add_layer_button.setToolTip(
            "Add Layer (Ctrl+Shift+N) — click to add a Grid layer, or open the dropdown "
            "for Background, Border, Freeform, Reference, or FPP layers"
        )
        self.add_layer_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.add_layer_button.setMenu(self.add_layer_menu)
        self.add_layer_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.add_layer_button.setIconSize(QSize(18, 18))
        self.add_layer_button.setFixedHeight(28)
        # Preserve backwards-compatible alias for quick grid-layer addition
        self.add_button = self.add_layer_button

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
        layout.addLayout(btn_row)

        # Wire internal signals
        self.tree.currentItemChanged.connect(self._on_current_item_changed)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.rows_reordered.connect(self._on_rows_reordered)
        self.tree.delete_requested.connect(self._on_delete_clicked)
        self.tree.rename_requested.connect(self._on_rename_clicked)
        self.tree.toggle_visibility_requested.connect(self._on_toggle_selected_visibility)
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

    @staticmethod
    def _make_icon_button(tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setToolTip(tooltip)
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 28)
        return btn

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh vector icon colors for Light or Dark Studio theme."""
        self._dark_mode = theme == "dark"
        self._style_active_badge()
        self._refresh_icons()

    def _style_active_badge(self) -> None:
        pal = get_studio_palette("dark" if self._dark_mode else "light")
        self.active_layer_badge.setStyleSheet(
            f"font-weight: 600; padding: 4px 8px; margin: 2px 4px 0px 4px; "
            f"border-radius: 4px; background-color: {pal.window_bg}; "
            f"border: 1px solid {pal.border}; color: {pal.text_primary};"
        )

    def _layer_type_icon(self, layer_type: str) -> QIcon:
        dm = self._dark_mode
        if layer_type == "border":
            return render_tool_icon("add_border", size=14, dark_mode=dm)
        if layer_type == "freeform":
            return render_tool_icon("draw_freeform", size=14, dark_mode=dm)
        if layer_type == "fpp":
            return render_tool_icon("fpp_designer", size=14, dark_mode=dm)
        if layer_type == "background":
            return render_ui_icon("color_map", size=14, dark_mode=dm)
        if layer_type == "reference":
            return render_ui_icon("folder", size=14, dark_mode=dm)
        return QIcon()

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

    def set_layers(self, layers: list[Layer], *, active_layer_id: str | None = None) -> None:
        """Sync the panel with the document's bottom-to-top layer list."""
        self._syncing = True
        try:
            self._layers_by_id = {layer.id: layer for layer in layers}
            ordered = list(reversed(layers))
            target_ids = [layer.id for layer in ordered]
            same_structure = self.displayed_layer_ids() == target_ids

            selected_item: QTreeWidgetItem | None = None
            if not same_structure:
                self.tree.clear()

            # Display topmost rendered layer (layers[-1]) at row 0
            for idx, layer in enumerate(ordered):
                if same_structure:
                    item = self.tree.topLevelItem(idx)
                    assert item is not None
                else:
                    item = QTreeWidgetItem(self.tree)
                    item.setData(COL_NAME, Qt.ItemDataRole.UserRole, layer.id)
                    # Allow drag & inline rename, disallow nesting
                    flags = (
                        Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable
                        | Qt.ItemFlag.ItemIsUserCheckable
                        | Qt.ItemFlag.ItemIsDragEnabled
                        | Qt.ItemFlag.ItemIsEditable
                    )
                    item.setFlags(flags)
                    item.setToolTip(COL_VISIBLE, "Toggle layer visibility")
                    item.setToolTip(COL_LOCKED, "Toggle layer lock")

                vis_state = Qt.CheckState.Checked if layer.visible else Qt.CheckState.Unchecked
                if item.checkState(COL_VISIBLE) != vis_state:
                    item.setCheckState(COL_VISIBLE, vis_state)
                lock_state = Qt.CheckState.Checked if layer.locked else Qt.CheckState.Unchecked
                if item.checkState(COL_LOCKED) != lock_state:
                    item.setCheckState(COL_LOCKED, lock_state)
                if item.text(COL_NAME) != layer.name:
                    item.setText(COL_NAME, layer.name)
                item.setSizeHint(COL_NAME, QSize(0, 26))
                if isinstance(layer, GridLayer) and should_show_grid_color_badge(layers, layer):
                    g_hex = resolve_grid_line_color(layers, layer)
                    item.setIcon(COL_NAME, _make_grid_color_icon(g_hex, visible=layer.visible))
                    mode = "Custom" if layer.grid_spec.grid_line_color is not None else "Auto"
                    item.setToolTip(COL_NAME, f"{layer.name} — Grid line color: {g_hex} ({mode})")
                elif isinstance(layer, GridLayer):
                    item.setIcon(COL_NAME, QIcon())
                    item.setToolTip(COL_NAME, layer.name)
                else:
                    item.setIcon(COL_NAME, self._layer_type_icon(layer.type))
                    item.setToolTip(COL_NAME, f"{layer.name} ({format_layer_type(layer.type)})")
                type_label = format_layer_type(layer.type)
                if item.text(COL_TYPE) != type_label:
                    item.setText(COL_TYPE, type_label)

                font = item.font(COL_NAME)
                font.setItalic(not layer.visible)
                item.setFont(COL_NAME, font)
                if not layer.visible:
                    item.setForeground(COL_NAME, QColor("#9CA3AF"))
                    item.setForeground(COL_TYPE, QColor("#9CA3AF"))
                else:
                    item.setData(COL_NAME, Qt.ItemDataRole.ForegroundRole, None)
                    item.setData(COL_TYPE, Qt.ItemDataRole.ForegroundRole, None)

                if active_layer_id is not None and layer.id == active_layer_id:
                    selected_item = item

            if selected_item is None and self.tree.topLevelItemCount() > 0:
                selected_item = self.tree.topLevelItem(0)
            if selected_item is not None and self.tree.currentItem() is not selected_item:
                self.tree.setCurrentItem(selected_item)
        finally:
            self._syncing = False

        self._sync_controls_for_selection()

    def selected_layer_id(self) -> str | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        layer_id = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
        return str(layer_id) if layer_id is not None else None

    def select_layer(self, layer_id: str) -> bool:
        for idx in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(idx)
            if item is not None and item.data(COL_NAME, Qt.ItemDataRole.UserRole) == layer_id:
                self.tree.setCurrentItem(item)
                return True
        return False

    def displayed_layer_ids(self) -> list[str]:
        """Return layer IDs in top-to-bottom UI display order."""
        ids: list[str] = []
        for idx in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(idx)
            if item is not None:
                ids.append(str(item.data(COL_NAME, Qt.ItemDataRole.UserRole)))
        return ids

    def move_selected_up(self) -> None:
        """Raise the selected layer one slot higher in z-order (up one row in UI)."""
        item = self.tree.currentItem()
        if item is None:
            return
        row = self.tree.indexOfTopLevelItem(item)
        if row <= 0:
            return
        self._move_row(row, row - 1)

    def move_selected_down(self) -> None:
        """Lower the selected layer one slot in z-order (down one row in UI)."""
        item = self.tree.currentItem()
        if item is None:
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
        self._syncing = True
        try:
            taken = self.tree.takeTopLevelItem(from_row)
            if taken is None:
                return
            self.tree.insertTopLevelItem(to_row, taken)
            self.tree.setCurrentItem(taken)
        finally:
            self._syncing = False
        self._sync_controls_for_selection()
        self._emit_reordered()

    def _emit_reordered(self) -> None:
        # Convert top-to-bottom UI order back to bottom-to-top document order
        bottom_to_top = list(reversed(self.displayed_layer_ids()))
        self.layer_reordered.emit(bottom_to_top)

    def build_layer_context_menu(self, layer_id: str) -> QMenu | None:
        """Build the right-click context menu for a layer row in the Layers panel."""
        layer = self._layers_by_id.get(layer_id)
        if layer is None:
            return None
        menu = QMenu(self)
        menu.setToolTipsVisible(True)

        dup_act = QAction("Duplicate Layer", menu)
        dup_act.triggered.connect(
            lambda _c=False, lid=layer.id: self.layer_duplicated.emit(lid)
        )
        menu.addAction(dup_act)

        rename_act = QAction("Rename Layer…", menu)
        rename_act.triggered.connect(self._on_rename_clicked)
        menu.addAction(rename_act)

        vis_act = QAction("Hide Layer" if layer.visible else "Show Layer", menu)
        vis_act.triggered.connect(
            lambda _c=False, lid=layer.id, nv=(not layer.visible): (
                self.layer_visibility_changed.emit(lid, nv)
            )
        )
        menu.addAction(vis_act)

        solo_act = QAction("Solo Layer (Toggle Others)", menu)
        solo_act.setToolTip("Hide all other layers or restore them if already soloed")
        solo_act.triggered.connect(
            lambda _c=False, lid=layer.id: self.layer_solo_requested.emit(lid)
        )
        menu.addAction(solo_act)

        lock_act = QAction("Unlock Layer" if layer.locked else "Lock Layer", menu)
        lock_act.triggered.connect(
            lambda _c=False, lid=layer.id, nl=(not layer.locked): self.layer_lock_changed.emit(
                lid, nl
            )
        )
        menu.addAction(lock_act)

        if any(not ly.visible for ly in self._layers_by_id.values()):
            show_all_act = QAction("Show All Layers", menu)
            show_all_act.triggered.connect(self.show_all_layers_requested.emit)
            menu.addAction(show_all_act)

        if any(ly.locked for ly in self._layers_by_id.values()):
            unlock_all_act = QAction("Unlock All Layers", menu)
            unlock_all_act.triggered.connect(self.unlock_all_layers_requested.emit)
            menu.addAction(unlock_all_act)

        menu.addSeparator()
        row_idx = -1
        for idx in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(idx)
            if it is not None and it.data(COL_NAME, Qt.ItemDataRole.UserRole) == layer_id:
                row_idx = idx
                break
        up_act = QAction("Move Layer Up", menu)
        up_act.setEnabled(row_idx > 0)
        up_act.triggered.connect(lambda: self._move_selected(-1))
        menu.addAction(up_act)

        down_act = QAction("Move Layer Down", menu)
        down_act.setEnabled(0 <= row_idx < self.tree.topLevelItemCount() - 1)
        down_act.triggered.connect(lambda: self._move_selected(1))
        menu.addAction(down_act)

        if isinstance(layer, GridLayer):
            menu.addSeparator()
            color_act = QAction("Change Grid Line Color…", menu)
            color_act.setEnabled(not layer.locked)
            color_act.triggered.connect(
                lambda _c=False, lid=layer.id: self.layer_grid_color_requested.emit(lid)
            )
            menu.addAction(color_act)
            if layer.grid_spec.grid_type != "modular":
                conv_act = QAction("Convert Square Grid to Modular Layout", menu)
                conv_act.setEnabled(not layer.locked)
                conv_act.triggered.connect(
                    lambda _c=False, lid=layer.id: self.layer_convert_to_modular_requested.emit(lid)
                )
                menu.addAction(conv_act)

        menu.addSeparator()
        del_act = QAction("Delete Layer", menu)
        del_act.setEnabled(self.tree.topLevelItemCount() > 1)
        del_act.triggered.connect(
            lambda _c=False, lid=layer.id: self.layer_deleted.emit(lid)
        )
        menu.addAction(del_act)
        return menu

    def _on_tree_context_menu(self, pos: QPoint) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        layer_id = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
        if not layer_id:
            return
        menu = self.build_layer_context_menu(str(layer_id))
        if menu is not None:
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _sync_controls_for_selection(self) -> None:
        layer_id = self.selected_layer_id()
        layer = self._layers_by_id.get(layer_id) if layer_id is not None else None
        count = self.tree.topLevelItemCount()
        item = self.tree.currentItem()
        row = self.tree.indexOfTopLevelItem(item) if item is not None else -1

        self._syncing = True
        try:
            # Bold active layer row for clear visual cue
            for idx in range(count):
                row_item = self.tree.topLevelItem(idx)
                if row_item is not None:
                    fnt = row_item.font(COL_NAME)
                    fnt.setBold(row_item is item)
                    row_item.setFont(COL_NAME, fnt)

            if layer is not None:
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
            self._syncing = False

        self.duplicate_button.setEnabled(layer is not None)
        self.delete_button.setEnabled(layer is not None and count > 1)
        self.move_up_button.setEnabled(layer is not None and row > 0)
        self.move_down_button.setEnabled(layer is not None and 0 <= row < count - 1)
        self.rename_button.setEnabled(layer is not None)

    def _on_current_item_changed(
        self,
        current: QTreeWidgetItem | None,
        _previous: QTreeWidgetItem | None,
    ) -> None:
        if self._syncing:
            return
        self._sync_controls_for_selection()
        if current is not None:
            layer_id = current.data(COL_NAME, Qt.ItemDataRole.UserRole)
            if layer_id is not None:
                self.active_layer_changed.emit(str(layer_id))

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._syncing:
            return
        layer_id = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
        if layer_id is None:
            return
        layer_id_str = str(layer_id)
        layer = self._layers_by_id.get(layer_id_str)
        if layer is None:
            return

        if column == COL_VISIBLE:
            visible = item.checkState(COL_VISIBLE) == Qt.CheckState.Checked
            if visible != layer.visible:
                self.layer_visibility_changed.emit(layer_id_str, visible)
        elif column == COL_LOCKED:
            locked = item.checkState(COL_LOCKED) == Qt.CheckState.Checked
            if locked != layer.locked:
                self.layer_lock_changed.emit(layer_id_str, locked)
        elif column == COL_NAME:
            new_name = item.text(COL_NAME).strip()
            if not new_name:
                self._syncing = True
                item.setText(COL_NAME, layer.name)
                self._syncing = False
                return
            if new_name != layer.name:
                self.layer_renamed.emit(layer_id_str, new_name)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        if column == COL_NAME:
            self.tree.editItem(item, COL_NAME)

    def _on_rows_reordered(self) -> None:
        if self._syncing:
            return
        self._sync_controls_for_selection()
        self._emit_reordered()

    def _on_toggle_selected_visibility(self) -> None:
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
        layer_id = self.selected_layer_id()
        if layer_id is not None:
            self.layer_duplicated.emit(layer_id)

    def _on_delete_clicked(self) -> None:
        layer_id = self.selected_layer_id()
        if layer_id is not None and self.tree.topLevelItemCount() > 1:
            self.layer_deleted.emit(layer_id)

    def _on_rename_clicked(self) -> None:
        layer_id = self.selected_layer_id()
        if layer_id is None:
            return
        layer = self._layers_by_id.get(layer_id)
        if layer is None:
            return
        new_name, accepted = QInputDialog.getText(
            self,
            "Rename Layer",
            "Layer name:",
            text=layer.name,
        )
        if accepted and new_name.strip() and new_name.strip() != layer.name:
            self.layer_renamed.emit(layer_id, new_name.strip())
