"""Tree widget and item builders for LayersPanelWidget."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDropEvent,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from gracie_blue.models import (
    BorderLayer,
    GridLayer,
    Layer,
    LayerGroup,
    resolve_grid_line_color,
)
from gracie_blue.ui.icons import render_tool_icon, render_ui_icon
from gracie_blue.ui.theme import get_studio_palette

COL_VISIBLE = 0
COL_LOCKED = 1
COL_NAME = 2
COL_TYPE = 3
ROLE_ITEM_KIND = Qt.ItemDataRole.UserRole + 1

LAYER_TYPE_LABELS: dict[str, str] = {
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


def layer_type_icon(layer_type: str, *, dark_mode: bool = False) -> QIcon:
    if layer_type == "border":
        return render_tool_icon("add_border", size=14, dark_mode=dark_mode)
    if layer_type == "freeform":
        return render_tool_icon("draw_freeform", size=14, dark_mode=dark_mode)
    if layer_type == "fpp":
        return render_tool_icon("fpp_designer", size=14, dark_mode=dark_mode)
    if layer_type == "reference":
        return render_ui_icon("folder", size=14, dark_mode=dark_mode)
    return QIcon()


def make_layer_tree_item(
    parent_widget: QTreeWidget | QTreeWidgetItem,
    layer: Layer,
) -> QTreeWidgetItem:
    item = QTreeWidgetItem(parent_widget)
    item.setData(COL_NAME, Qt.ItemDataRole.UserRole, layer.id)
    item.setData(COL_NAME, ROLE_ITEM_KIND, "layer")
    item.setFlags(
        Qt.ItemFlag.ItemIsEnabled
        | Qt.ItemFlag.ItemIsSelectable
        | Qt.ItemFlag.ItemIsUserCheckable
        | Qt.ItemFlag.ItemIsDragEnabled
        | Qt.ItemFlag.ItemIsEditable
    )
    item.setToolTip(COL_VISIBLE, "Toggle layer visibility")
    item.setToolTip(COL_LOCKED, "Toggle layer lock")
    return item


def configure_group_tree_item(
    g_item: QTreeWidgetItem,
    group: LayerGroup,
    members: list[Layer],
    *,
    dark_mode: bool = False,
) -> None:
    """Update a group folder row in-place so Qt never tears down active editors."""
    all_vis = all(m.visible for m in members) if members else True
    all_lock = all(m.locked for m in members) if members else False
    vis_state = Qt.CheckState.Checked if all_vis else Qt.CheckState.Unchecked
    if (
        g_item.data(COL_VISIBLE, Qt.ItemDataRole.CheckStateRole) is None
        or g_item.checkState(COL_VISIBLE) != vis_state
    ):
        g_item.setCheckState(COL_VISIBLE, vis_state)
    lock_state = Qt.CheckState.Checked if all_lock else Qt.CheckState.Unchecked
    if (
        g_item.data(COL_LOCKED, Qt.ItemDataRole.CheckStateRole) is None
        or g_item.checkState(COL_LOCKED) != lock_state
    ):
        g_item.setCheckState(COL_LOCKED, lock_state)
    if g_item.text(COL_NAME) != group.name:
        g_item.setText(COL_NAME, group.name)
    if g_item.text(COL_TYPE) != "Group":
        g_item.setText(COL_TYPE, "Group")
    g_item.setIcon(COL_NAME, render_ui_icon("folder", size=14, dark_mode=dark_mode))
    g_item.setSizeHint(COL_NAME, QSize(0, 26))
    g_item.setToolTip(COL_NAME, f"{group.name} ({len(members)} layers)")
    should_expand = not group.collapsed
    if g_item.isExpanded() != should_expand:
        g_item.setExpanded(should_expand)


def make_group_tree_item(
    parent_tree: QTreeWidget,
    group: LayerGroup,
    members: list[Layer],
    *,
    dark_mode: bool = False,
) -> QTreeWidgetItem:
    g_item = QTreeWidgetItem(parent_tree)
    g_item.setData(COL_NAME, Qt.ItemDataRole.UserRole, group.id)
    g_item.setData(COL_NAME, ROLE_ITEM_KIND, "group")
    g_item.setFlags(
        Qt.ItemFlag.ItemIsEnabled
        | Qt.ItemFlag.ItemIsSelectable
        | Qt.ItemFlag.ItemIsUserCheckable
        | Qt.ItemFlag.ItemIsDragEnabled
        | Qt.ItemFlag.ItemIsDropEnabled
        | Qt.ItemFlag.ItemIsEditable
    )
    configure_group_tree_item(g_item, group, members, dark_mode=dark_mode)
    return g_item


def configure_layer_tree_item(
    item: QTreeWidgetItem,
    layer: Layer,
    layers: list[Layer],
    *,
    layers_by_id: dict[str, Layer],
    overlapping_layer_ids: set[str],
    dark_mode: bool = False,
) -> None:
    vis_state = Qt.CheckState.Checked if layer.visible else Qt.CheckState.Unchecked
    if (
        item.data(COL_VISIBLE, Qt.ItemDataRole.CheckStateRole) is None
        or item.checkState(COL_VISIBLE) != vis_state
    ):
        item.setCheckState(COL_VISIBLE, vis_state)
    lock_state = Qt.CheckState.Checked if layer.locked else Qt.CheckState.Unchecked
    if (
        item.data(COL_LOCKED, Qt.ItemDataRole.CheckStateRole) is None
        or item.checkState(COL_LOCKED) != lock_state
    ):
        item.setCheckState(COL_LOCKED, lock_state)
    if item.text(COL_NAME) != layer.name:
        item.setText(COL_NAME, layer.name)
    item.setSizeHint(COL_NAME, QSize(0, 26))

    warn_suffix = " (⚠ Overlap)" if layer.id in overlapping_layer_ids else ""
    if isinstance(layer, GridLayer):
        g_hex = resolve_grid_line_color(layers, layer)
        item.setIcon(COL_NAME, _make_grid_color_icon(g_hex, visible=layer.visible))
        mode = "Custom" if layer.grid_spec.grid_line_color is not None else "Auto"
        item.setToolTip(
            COL_NAME,
            f"{layer.name} — Grid line color: {g_hex} ({mode}) (click dot to change){warn_suffix}",
        )
    else:
        item.setIcon(COL_NAME, layer_type_icon(layer.type, dark_mode=dark_mode))
        target_tip = ""
        if isinstance(layer, BorderLayer) and layer.border_spec.target_layer_id:
            tgt = layers_by_id.get(layer.border_spec.target_layer_id)
            if tgt is not None:
                target_tip = f" → {tgt.name}"
        item.setToolTip(
            COL_NAME,
            f"{layer.name} ({format_layer_type(layer.type)}{target_tip}){warn_suffix}",
        )

    type_label = format_layer_type(layer.type)
    if isinstance(layer, BorderLayer) and layer.border_spec.target_layer_id:
        if layer.border_spec.target_layer_id in layers_by_id:
            type_label = "Border →"
    if layer.id in overlapping_layer_ids:
        type_label = f"{type_label} ⚠"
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


class _LayerTreeWidget(QTreeWidget):
    """Layer tree supporting drag-and-drop reordering, multi-select grouping, and shortcuts."""

    rows_reordered = Signal()
    delete_requested = Signal()
    rename_requested = Signal()
    toggle_visibility_requested = Signal()
    grid_color_icon_clicked = Signal(str)  # layer_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setUniformRowHeights(True)
        self.setIconSize(QSize(14, 14))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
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

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            idx = self.indexAt(pos)
            item = self.itemAt(pos)
            if (
                idx.isValid()
                and idx.column() == COL_NAME
                and item is not None
                and item.data(COL_NAME, ROLE_ITEM_KIND) == "layer"
                and not item.icon(COL_NAME).isNull()
            ):
                rect = self.visualRect(idx)
                if rect.x() <= pos.x() <= rect.x() + 22:
                    lid = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
                    if lid is not None:
                        self.setCurrentItem(item)
                        self.grid_color_icon_clicked.emit(str(lid))
                        event.accept()
                        return
        super().mousePressEvent(event)


def style_active_badge(badge: QLabel, *, dark_mode: bool) -> None:
    """Apply Light/Dark Studio styling to the active-layer badge."""
    pal = get_studio_palette("dark" if dark_mode else "light")
    badge.setStyleSheet(
        f"font-weight: 600; padding: 4px 8px; margin: 2px 4px 0px 4px; "
        f"border-radius: 4px; background-color: {pal.window_bg}; "
        f"border: 1px solid {pal.border}; color: {pal.text_primary};"
    )


def style_overlap_banner(
    banner: QFrame,
    label: QLabel,
    details_btn: QPushButton,
    *,
    dark_mode: bool,
) -> None:
    """Apply Light/Dark Studio styling to the non-blocking overlap warning banner."""
    pal = get_studio_palette("dark" if dark_mode else "light")
    bg = "#3B2F1B" if dark_mode else "#FEF3C7"
    border = "#92400E" if dark_mode else "#F59E0B"
    fg = "#FDE68A" if dark_mode else "#92400E"
    banner.setStyleSheet(
        f"QFrame {{ background-color: {bg}; border: 1px solid {border}; "
        f"border-radius: 4px; margin: 0px 4px; }}"
    )
    label.setStyleSheet(f"color: {fg}; border: none; font-size: 11px; font-weight: 600;")
    details_btn.setStyleSheet(
        f"QPushButton {{ padding: 2px 6px; border: 1px solid {border}; border-radius: 3px; "
        f"background-color: {pal.surface_bg}; color: {pal.text_primary}; font-size: 11px; }}"
    )


def collect_displayed_layer_ids(tree: QTreeWidget) -> list[str]:
    """Return layer IDs in top-to-bottom visual tree order, expanding group children."""
    ids: list[str] = []
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        if item is None:
            continue
        kind = item.data(COL_NAME, ROLE_ITEM_KIND)
        if kind == "group":
            for c in range(item.childCount()):
                ch = item.child(c)
                if ch is not None:
                    cid = ch.data(COL_NAME, Qt.ItemDataRole.UserRole)
                    if cid is not None:
                        ids.append(str(cid))
        else:
            lid = item.data(COL_NAME, Qt.ItemDataRole.UserRole)
            if lid is not None:
                ids.append(str(lid))
    return ids


def tree_structure_signature(
    tree: QTreeWidget,
) -> list[tuple[str, str, tuple[str, ...]]]:
    """Return the current tree hierarchy signature for safe in-place updates."""
    sig: list[tuple[str, str, tuple[str, ...]]] = []
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        if item is None:
            continue
        kind = str(item.data(COL_NAME, ROLE_ITEM_KIND) or "layer")
        item_id = str(item.data(COL_NAME, Qt.ItemDataRole.UserRole) or "")
        if kind == "group":
            children: list[str] = []
            for c in range(item.childCount()):
                ch = item.child(c)
                if ch is not None:
                    children.append(str(ch.data(COL_NAME, Qt.ItemDataRole.UserRole) or ""))
            sig.append(("group", item_id, tuple(children)))
        else:
            sig.append(("layer", item_id, ()))
    return sig


def target_structure_signature(
    ordered: list[Layer],
    groups_by_id: dict[str, LayerGroup],
) -> list[tuple[str, str, tuple[str, ...]]]:
    """Return the expected tree hierarchy signature for ``ordered`` layers and groups."""
    sig: list[tuple[str, str, tuple[str, ...]]] = []
    group_pos: dict[str, int] = {}
    group_children: dict[str, list[str]] = {}
    for layer in ordered:
        gid = layer.group_id if layer.group_id in groups_by_id else None
        if gid is None:
            sig.append(("layer", layer.id, ()))
        else:
            if gid not in group_pos:
                group_pos[gid] = len(sig)
                group_children[gid] = []
                sig.append(("group", gid, ()))
            group_children[gid].append(layer.id)
    for gid, pos in group_pos.items():
        sig[pos] = ("group", gid, tuple(group_children[gid]))
    return sig


def populate_layer_tree(
    tree: QTreeWidget,
    layers: list[Layer],
    *,
    ordered: list[Layer],
    same_flat_structure: bool = False,
    same_structure: bool | None = None,
    has_active_groups: bool,
    active_layer_id: str | None,
    layers_by_id: dict[str, Layer],
    groups_by_id: dict[str, LayerGroup],
    overlapping_layer_ids: set[str],
    dark_mode: bool,
) -> QTreeWidgetItem | None:
    """Populate flat or grouped tree items in-place when structure matches."""
    tree.setRootIsDecorated(has_active_groups)
    tree.setIndentation(14 if has_active_groups else 0)

    reuse_existing = same_structure if same_structure is not None else same_flat_structure
    selected_item: QTreeWidgetItem | None = None

    if reuse_existing:
        for i in range(tree.topLevelItemCount()):
            top = tree.topLevelItem(i)
            if top is None:
                continue
            kind = top.data(COL_NAME, ROLE_ITEM_KIND)
            item_id = str(top.data(COL_NAME, Qt.ItemDataRole.UserRole) or "")
            if kind == "group":
                grp = groups_by_id.get(item_id)
                if grp is not None:
                    members = [ly for ly in layers if ly.group_id == item_id]
                    configure_group_tree_item(top, grp, members, dark_mode=dark_mode)
                for c in range(top.childCount()):
                    ch = top.child(c)
                    if ch is None:
                        continue
                    cid = str(ch.data(COL_NAME, Qt.ItemDataRole.UserRole) or "")
                    layer = layers_by_id.get(cid)
                    if layer is None:
                        continue
                    configure_layer_tree_item(
                        ch,
                        layer,
                        layers,
                        layers_by_id=layers_by_id,
                        overlapping_layer_ids=overlapping_layer_ids,
                        dark_mode=dark_mode,
                    )
                    if active_layer_id is not None and layer.id == active_layer_id:
                        selected_item = ch
            else:
                layer = layers_by_id.get(item_id)
                if layer is None:
                    continue
                configure_layer_tree_item(
                    top,
                    layer,
                    layers,
                    layers_by_id=layers_by_id,
                    overlapping_layer_ids=overlapping_layer_ids,
                    dark_mode=dark_mode,
                )
                if active_layer_id is not None and layer.id == active_layer_id:
                    selected_item = top
    else:
        tree.clear()
        if not has_active_groups:
            for layer in ordered:
                item = make_layer_tree_item(tree, layer)
                configure_layer_tree_item(
                    item,
                    layer,
                    layers,
                    layers_by_id=layers_by_id,
                    overlapping_layer_ids=overlapping_layer_ids,
                    dark_mode=dark_mode,
                )
                if active_layer_id is not None and layer.id == active_layer_id:
                    selected_item = item
        else:
            group_items: dict[str, QTreeWidgetItem] = {}
            for layer in ordered:
                gid = layer.group_id if layer.group_id in groups_by_id else None
                if gid is None:
                    item = make_layer_tree_item(tree, layer)
                else:
                    if gid not in group_items:
                        grp = groups_by_id[gid]
                        members = [ly for ly in layers if ly.group_id == gid]
                        group_items[gid] = make_group_tree_item(
                            tree, grp, members, dark_mode=dark_mode
                        )
                    item = make_layer_tree_item(group_items[gid], layer)
                configure_layer_tree_item(
                    item,
                    layer,
                    layers,
                    layers_by_id=layers_by_id,
                    overlapping_layer_ids=overlapping_layer_ids,
                    dark_mode=dark_mode,
                )
                if active_layer_id is not None and layer.id == active_layer_id:
                    selected_item = item

    if selected_item is None and tree.topLevelItemCount() > 0:
        first_top = tree.topLevelItem(0)
        if first_top is not None and first_top.childCount() > 0:
            selected_item = first_top.child(0)
        else:
            selected_item = first_top
    return selected_item
