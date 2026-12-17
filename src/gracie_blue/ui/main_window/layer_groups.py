"""MainWindow mixin for LayerGroup management and layer overlap diagnostics."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QVBoxLayout

from gracie_blue.models import LayerGroup
from gracie_blue.operations.layer_relationships import (
    LayerOverlapWarning,
    add_layer_to_group,
    create_layer_group,
    detect_layer_overlaps,
    duplicate_layer_group,
    move_layer_group_in_stack,
    remove_layer_from_group,
    rename_layer_group,
    set_group_locked,
    set_group_visible,
    translate_layer_group,
    ungroup_layers,
)


class MainWindowLayerGroupsMixin:
    """Undoable LayerGroup actions and overlap warning helpers for MainWindow."""

    def detect_layer_overlaps(self) -> list[LayerOverlapWarning]:
        return detect_layer_overlaps(self._document)

    def group_layers(
        self,
        layer_ids: Sequence[str],
        *,
        name: str | None = None,
    ) -> LayerGroup:
        group = create_layer_group(self._document, layer_ids, name=name)
        self._mark_modified_and_redraw(f"Group Layers: {group.name}")
        self._refresh_layers_panel()
        return group

    def ungroup_layer_group(self, group_id: str) -> bool:
        try:
            grp_name = self._document.get_group(group_id).name
        except KeyError:
            grp_name = group_id
        if not ungroup_layers(self._document, group_id):
            return False
        self._mark_modified_and_redraw(f"Ungroup {grp_name}")
        self._refresh_layers_panel()
        return True

    def add_layer_to_group(self, layer_id: str, group_id: str) -> bool:
        if not add_layer_to_group(self._document, layer_id, group_id):
            return False
        self._mark_modified_and_redraw("Add Layer to Group")
        self._refresh_layers_panel()
        return True

    def remove_layer_from_group(self, layer_id: str) -> bool:
        if not remove_layer_from_group(self._document, layer_id):
            return False
        self._mark_modified_and_redraw("Remove Layer from Group")
        self._refresh_layers_panel()
        return True

    def rename_layer_group(self, group_id: str, new_name: str) -> bool:
        if not rename_layer_group(self._document, group_id, new_name):
            return False
        self._mark_modified_and_redraw(f"Rename Group: {new_name.strip()}")
        self._refresh_layers_panel()
        return True

    def set_group_visible(self, group_id: str, visible: bool) -> bool:
        if not set_group_visible(self._document, group_id, visible):
            return False
        verb = "Show" if visible else "Hide"
        self._mark_modified_and_redraw(f"{verb} Group")
        self._refresh_layers_panel()
        return True

    def set_group_locked(self, group_id: str, locked: bool) -> bool:
        if not set_group_locked(self._document, group_id, locked):
            return False
        verb = "Lock" if locked else "Unlock"
        self._mark_modified_and_redraw(f"{verb} Group")
        self._refresh_layers_panel()
        return True

    def set_group_collapsed(self, group_id: str, collapsed: bool) -> None:
        try:
            grp = self._document.get_group(group_id)
        except KeyError:
            return
        if grp.collapsed != bool(collapsed):
            grp.collapsed = bool(collapsed)
            self._is_modified = True
            self._update_window_title()

    def move_layer_group_in_stack(self, group_id: str, delta: int) -> bool:
        if not move_layer_group_in_stack(self._document, group_id, delta):
            return False
        self._mark_modified_and_redraw("Reorder Group")
        self._refresh_layers_panel()
        return True

    def translate_layer_group(self, group_id: str, dx_in: float, dy_in: float) -> bool:
        if not translate_layer_group(self._document, group_id, dx_in, dy_in):
            return False
        self._mark_modified_and_redraw("Move Group Position")
        self._refresh_layers_panel()
        return True

    def prompt_translate_layer_group(self, group_id: str) -> bool:
        try:
            grp = self._document.get_group(group_id)
        except KeyError:
            return False
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Move Group — {grp.name}")
        form = QFormLayout()
        dx_spin = QDoubleSpinBox()
        dx_spin.setRange(-120.0, 120.0)
        dx_spin.setDecimals(2)
        dx_spin.setSingleStep(1.0)
        dx_spin.setSuffix('"')
        dy_spin = QDoubleSpinBox()
        dy_spin.setRange(-120.0, 120.0)
        dy_spin.setDecimals(2)
        dy_spin.setSingleStep(1.0)
        dy_spin.setSuffix('"')
        form.addRow("Shift X:", dx_spin)
        form.addRow("Shift Y:", dy_spin)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        root = QVBoxLayout(dlg)
        root.addLayout(form)
        root.addWidget(btns)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        return self.translate_layer_group(group_id, dx_spin.value(), dy_spin.value())

    def duplicate_layer_group(self, group_id: str) -> LayerGroup | None:
        res = duplicate_layer_group(self._document, group_id)
        if res is None:
            return None
        new_grp, cloned_layers = res
        if cloned_layers:
            self.canvas.set_active_layer(cloned_layers[-1].id)
        self._mark_modified_and_redraw(f"Duplicate Group: {new_grp.name}")
        self._refresh_layers_panel()
        return new_grp
