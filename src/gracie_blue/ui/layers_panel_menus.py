"""Context menus and overlap-details menu builders for LayersPanelWidget."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu

from gracie_blue.models import GridLayer, Layer, LayerGroup
from gracie_blue.operations.layer_relationships import LayerOverlapWarning

if TYPE_CHECKING:
    from gracie_blue.ui.layers_panel import LayersPanelWidget


def build_layer_row_context_menu(
    panel: LayersPanelWidget,
    layer: Layer,
    *,
    row_idx: int,
    row_count: int,
    groups: list[LayerGroup],
    selected_layer_ids: list[str],
) -> QMenu:
    """Build the right-click context menu for an individual layer row."""
    menu = QMenu(panel)
    menu.setToolTipsVisible(True)

    dup_act = QAction("Duplicate Layer", menu)
    dup_act.triggered.connect(lambda _c=False, lid=layer.id: panel.layer_duplicated.emit(lid))
    menu.addAction(dup_act)

    rename_act = QAction("Rename Layer…", menu)
    rename_act.triggered.connect(panel._on_rename_clicked)
    menu.addAction(rename_act)

    vis_act = QAction("Hide Layer" if layer.visible else "Show Layer", menu)
    vis_act.triggered.connect(
        lambda _c=False, lid=layer.id, nv=(not layer.visible): (
            panel.layer_visibility_changed.emit(lid, nv)
        )
    )
    menu.addAction(vis_act)

    solo_act = QAction("Solo Layer (Toggle Others)", menu)
    solo_act.setToolTip("Hide all other layers or restore them if already soloed")
    solo_act.triggered.connect(lambda _c=False, lid=layer.id: panel.layer_solo_requested.emit(lid))
    menu.addAction(solo_act)

    lock_act = QAction("Unlock Layer" if layer.locked else "Lock Layer", menu)
    lock_act.triggered.connect(
        lambda _c=False, lid=layer.id, nl=(not layer.locked): panel.layer_lock_changed.emit(
            lid, nl
        )
    )
    menu.addAction(lock_act)

    if any(not ly.visible for ly in panel._layers_by_id.values()):
        show_all_act = QAction("Show All Layers", menu)
        show_all_act.triggered.connect(panel.show_all_layers_requested.emit)
        menu.addAction(show_all_act)

    if any(ly.locked for ly in panel._layers_by_id.values()):
        unlock_all_act = QAction("Unlock All Layers", menu)
        unlock_all_act.triggered.connect(panel.unlock_all_layers_requested.emit)
        menu.addAction(unlock_all_act)

    menu.addSeparator()
    group_targets = selected_layer_ids if len(selected_layer_ids) > 1 else [layer.id]
    grp_act = QAction(
        f"Group Selected ({len(group_targets)})"
        if len(group_targets) > 1
        else "Group Layer",
        menu,
    )
    grp_act.triggered.connect(
        lambda _c=False, ids=list(group_targets): panel.group_created.emit(ids)
    )
    menu.addAction(grp_act)

    other_groups = [g for g in groups if g.id != layer.group_id]
    if other_groups:
        add_sub = menu.addMenu("Add to Group")
        for grp in other_groups:
            act = QAction(grp.name, add_sub)
            act.triggered.connect(
                lambda _c=False, lid=layer.id, gid=grp.id: panel.layer_added_to_group.emit(lid, gid)
            )
            add_sub.addAction(act)

    if layer.group_id is not None:
        rem_act = QAction("Remove from Group", menu)
        rem_act.triggered.connect(
            lambda _c=False, lid=layer.id: panel.layer_removed_from_group.emit(lid)
        )
        menu.addAction(rem_act)

    menu.addSeparator()
    up_act = QAction("Move Layer Up", menu)
    up_act.setEnabled(row_idx > 0)
    up_act.triggered.connect(panel.move_selected_up)
    menu.addAction(up_act)

    down_act = QAction("Move Layer Down", menu)
    down_act.setEnabled(0 <= row_idx < row_count - 1)
    down_act.triggered.connect(panel.move_selected_down)
    menu.addAction(down_act)

    if isinstance(layer, GridLayer):
        menu.addSeparator()
        color_act = QAction("Change Grid Line Color…", menu)
        color_act.setEnabled(not layer.locked)
        color_act.triggered.connect(
            lambda _c=False, lid=layer.id: panel.layer_grid_color_requested.emit(lid)
        )
        menu.addAction(color_act)
        if layer.grid_spec.grid_type != "modular":
            conv_act = QAction("Convert Square Grid to Modular Layout", menu)
            conv_act.setEnabled(not layer.locked)
            conv_act.triggered.connect(
                lambda _c=False, lid=layer.id: panel.layer_convert_to_modular_requested.emit(lid)
            )
            menu.addAction(conv_act)

    menu.addSeparator()
    del_act = QAction("Delete Layer", menu)
    del_act.setEnabled(len(panel._layers_by_id) > 1)
    del_act.triggered.connect(lambda _c=False, lid=layer.id: panel.layer_deleted.emit(lid))
    menu.addAction(del_act)
    return menu


def build_group_row_context_menu(
    panel: LayersPanelWidget,
    group: LayerGroup,
    members: list[Layer],
    *,
    top_row_idx: int,
    top_row_count: int,
) -> QMenu:
    """Build the right-click context menu for a LayerGroup folder row."""
    menu = QMenu(panel)
    menu.setToolTipsVisible(True)

    all_visible = all(m.visible for m in members) if members else True
    all_locked = all(m.locked for m in members) if members else False

    vis_act = QAction("Hide Group" if all_visible else "Show Group", menu)
    vis_act.triggered.connect(
        lambda _c=False, gid=group.id, nv=(not all_visible): (
            panel.group_visibility_changed.emit(gid, nv)
        )
    )
    menu.addAction(vis_act)

    lock_act = QAction("Unlock Group" if all_locked else "Lock Group", menu)
    lock_act.triggered.connect(
        lambda _c=False, gid=group.id, nl=(not all_locked): (
            panel.group_lock_changed.emit(gid, nl)
        )
    )
    menu.addAction(lock_act)

    dup_act = QAction("Duplicate Group", menu)
    dup_act.triggered.connect(lambda _c=False, gid=group.id: panel.group_duplicated.emit(gid))
    menu.addAction(dup_act)

    move_xy_act = QAction("Move Group Position…", menu)
    move_xy_act.setToolTip("Shift all layers in this group together by X / Y inches")
    move_xy_act.triggered.connect(
        lambda _c=False, gid=group.id: panel.group_translate_requested.emit(gid)
    )
    menu.addAction(move_xy_act)

    rename_act = QAction("Rename Group…", menu)
    rename_act.triggered.connect(panel._on_rename_clicked)
    menu.addAction(rename_act)

    menu.addSeparator()
    up_act = QAction("Move Group Up", menu)
    up_act.setEnabled(top_row_idx > 0)
    up_act.triggered.connect(
        lambda _c=False, gid=group.id: panel.group_moved_in_stack.emit(gid, 1)
    )
    menu.addAction(up_act)

    down_act = QAction("Move Group Down", menu)
    down_act.setEnabled(0 <= top_row_idx < top_row_count - 1)
    down_act.triggered.connect(
        lambda _c=False, gid=group.id: panel.group_moved_in_stack.emit(gid, -1)
    )
    menu.addAction(down_act)

    menu.addSeparator()
    ungroup_act = QAction("Ungroup", menu)
    ungroup_act.triggered.connect(lambda _c=False, gid=group.id: panel.group_ungrouped.emit(gid))
    menu.addAction(ungroup_act)
    return menu


def build_overlap_details_menu(
    panel: LayersPanelWidget,
    warnings: list[LayerOverlapWarning],
) -> QMenu:
    """Build quick-action dropdown listing overlapping layer pairs and Select/Hide actions."""
    menu = QMenu(panel)
    menu.setToolTipsVisible(True)
    for warn in warnings:
        sub = menu.addMenu(warn.message)
        sel_a = QAction(f'Select "{warn.layer_a_name}"', sub)
        sel_a.triggered.connect(
            lambda _c=False, lid=warn.layer_a_id: panel.overlap_select_layer_requested.emit(lid)
        )
        sel_b = QAction(f'Select "{warn.layer_b_name}"', sub)
        sel_b.triggered.connect(
            lambda _c=False, lid=warn.layer_b_id: panel.overlap_select_layer_requested.emit(lid)
        )
        hide_a = QAction(f'Hide "{warn.layer_a_name}"', sub)
        hide_a.triggered.connect(
            lambda _c=False, lid=warn.layer_a_id: panel.layer_visibility_changed.emit(lid, False)
        )
        hide_b = QAction(f'Hide "{warn.layer_b_name}"', sub)
        hide_b.triggered.connect(
            lambda _c=False, lid=warn.layer_b_id: panel.layer_visibility_changed.emit(lid, False)
        )
        sub.addAction(sel_a)
        sub.addAction(sel_b)
        sub.addSeparator()
        sub.addAction(hide_a)
        sub.addAction(hide_b)
    return menu
