from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    Fabric,
    FreeformLayer,
)
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog
from gracie_blue.ui.properties_panel.widgets import (
    CollapsibleSection,
    sync_form_row_enabled,
)


class FreeformSectionMixin:
    """Freeform/appliqué layer properties page and item transform handlers."""

    def _build_freeform_page(self) -> None:
        self.freeform_section = CollapsibleSection("Freeform Items", expanded=True)
        form = QFormLayout(self.freeform_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._freeform_form = form

        self.freeform_item_combo = QComboBox()
        self.freeform_name_edit = QLineEdit()
        self.freeform_name_edit.setPlaceholderText("Shape name")
        self.freeform_name_edit.editingFinished.connect(self._on_freeform_name_edited)

        self.freeform_fabric_combo = QComboBox()
        self.freeform_fabric_combo.currentIndexChanged.connect(
            self._on_freeform_fabric_combo_changed
        )
        self.freeform_color_btn = QPushButton("Color…")
        self.freeform_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for this appliqué shape"
        )
        self.freeform_color_btn.clicked.connect(self._pick_freeform_color)
        self._freeform_fabric_row = QWidget()
        ff_fab_lay = QHBoxLayout(self._freeform_fabric_row)
        ff_fab_lay.setContentsMargins(0, 0, 0, 0)
        ff_fab_lay.setSpacing(4)
        ff_fab_lay.addWidget(self.freeform_fabric_combo, 1)
        ff_fab_lay.addWidget(self.freeform_color_btn)

        self.freeform_x_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.freeform_y_spin = self._make_inch_spin(-100.0, 300.0, 0.0)
        self.freeform_scale_spin = QDoubleSpinBox()
        self.freeform_scale_spin.setRange(0.1, 10.0)
        self.freeform_scale_spin.setDecimals(2)
        self.freeform_scale_spin.setSingleStep(0.1)
        self.freeform_scale_spin.setSuffix("×")
        self.freeform_scale_spin.setValue(1.0)
        self.freeform_rot_spin = QDoubleSpinBox()
        self.freeform_rot_spin.setRange(0.0, 359.0)
        self.freeform_rot_spin.setDecimals(1)
        self.freeform_rot_spin.setSingleStep(15.0)
        self.freeform_rot_spin.setSuffix("°")

        # Stack Order (Z-Order) controls
        self.freeform_back_btn = QPushButton("Back")
        self.freeform_back_btn.setToolTip("Send shape to the bottom of this appliqué layer")
        self.freeform_back_btn.clicked.connect(lambda: self._on_reorder_freeform_item("back"))
        self.freeform_backward_btn = QPushButton("Down")
        self.freeform_backward_btn.setToolTip("Send shape one step backward in stacking order")
        self.freeform_backward_btn.clicked.connect(
            lambda: self._on_reorder_freeform_item("backward")
        )
        self.freeform_forward_btn = QPushButton("Up")
        self.freeform_forward_btn.setToolTip("Bring shape one step forward in stacking order")
        self.freeform_forward_btn.clicked.connect(
            lambda: self._on_reorder_freeform_item("forward")
        )
        self.freeform_front_btn = QPushButton("Front")
        self.freeform_front_btn.setToolTip("Bring shape to the top of this appliqué layer")
        self.freeform_front_btn.clicked.connect(lambda: self._on_reorder_freeform_item("front"))
        self._freeform_order_row = QWidget()
        ord_lay = QHBoxLayout(self._freeform_order_row)
        ord_lay.setContentsMargins(0, 0, 0, 0)
        ord_lay.setSpacing(3)
        for btn in (
            self.freeform_back_btn,
            self.freeform_backward_btn,
            self.freeform_forward_btn,
            self.freeform_front_btn,
        ):
            ord_lay.addWidget(btn)

        # Quick transform actions (Duplicate, Flip H, Flip V, Smooth)
        self.freeform_duplicate_btn = QPushButton("Duplicate")
        self.freeform_duplicate_btn.setToolTip("Duplicate selected shape (Ctrl+D)")
        self.freeform_duplicate_btn.clicked.connect(self._on_duplicate_freeform_item)
        self.freeform_flip_h_btn = QPushButton("Flip H")
        self.freeform_flip_h_btn.setToolTip("Mirror shape horizontally")
        self.freeform_flip_h_btn.clicked.connect(lambda: self._on_flip_freeform_item("h"))
        self.freeform_flip_v_btn = QPushButton("Flip V")
        self.freeform_flip_v_btn.setToolTip("Mirror shape vertically")
        self.freeform_flip_v_btn.clicked.connect(lambda: self._on_flip_freeform_item("v"))
        self._freeform_edit_row = QWidget()
        ed_lay = QHBoxLayout(self._freeform_edit_row)
        ed_lay.setContentsMargins(0, 0, 0, 0)
        ed_lay.setSpacing(4)
        ed_lay.addWidget(self.freeform_duplicate_btn)
        ed_lay.addWidget(self.freeform_flip_h_btn)
        ed_lay.addWidget(self.freeform_flip_v_btn)

        self.freeform_smooth_btn = QPushButton("Smooth Curve")
        self.freeform_smooth_btn.setToolTip(
            "Convert sharp corners of this appliqué polygon into smooth organic curves"
        )
        self.freeform_smooth_btn.clicked.connect(self._on_smooth_freeform_polygon)

        self.freeform_delete_item_btn = QPushButton("Delete Selected Item")
        self.freeform_delete_item_btn.clicked.connect(self._on_delete_freeform_item)

        form.addRow("Item:", self.freeform_item_combo)
        form.addRow("Shape Name:", self.freeform_name_edit)
        form.addRow("Fabric / Color:", self._freeform_fabric_row)
        form.addRow("Position X:", self.freeform_x_spin)
        form.addRow("Position Y:", self.freeform_y_spin)
        form.addRow("Scale:", self.freeform_scale_spin)
        form.addRow("Rotation:", self.freeform_rot_spin)
        form.addRow("Stack Order:", self._freeform_order_row)
        form.addRow("Actions:", self._freeform_edit_row)
        form.addRow("", self.freeform_smooth_btn)
        form.addRow("", self.freeform_delete_item_btn)

        self.freeform_item_combo.currentIndexChanged.connect(self._on_freeform_item_selected)
        for spin in (
            self.freeform_x_spin,
            self.freeform_y_spin,
            self.freeform_scale_spin,
            self.freeform_rot_spin,
        ):
            spin.valueChanged.connect(self._on_freeform_transform_changed)

        freeform_page = QWidget()
        freeform_layout = QVBoxLayout(freeform_page)
        freeform_layout.setContentsMargins(0, 0, 0, 0)
        freeform_layout.addWidget(self.freeform_section)
        freeform_layout.addStretch(1)
        self.type_stack.addWidget(freeform_page)

    def _populate_freeform_items(self, layer: FreeformLayer) -> None:
        prev_data = self.freeform_item_combo.currentData()
        self.freeform_item_combo.clear()
        poly_name_counts: dict[str, int] = {}
        for poly in layer.polygons:
            poly_name_counts[poly.name] = poly_name_counts.get(poly.name, 0) + 1
        poly_seen: dict[str, int] = {}
        for poly in layer.polygons:
            if poly_name_counts[poly.name] > 1:
                poly_seen[poly.name] = poly_seen.get(poly.name, 0) + 1
                label = f"{poly.name} #{poly_seen[poly.name]}"
            else:
                label = poly.name
            self.freeform_item_combo.addItem(label, f"polygon:{poly.id}")

        block_labels: list[str] = []
        for idx, fb in enumerate(layer.blocks, start=1):
            block_labels.append(fb.name if fb.name else f"Floating Block #{idx}")
        block_counts: dict[str, int] = {}
        for lbl in block_labels:
            block_counts[lbl] = block_counts.get(lbl, 0) + 1
        block_seen: dict[str, int] = {}
        for fb, base_lbl in zip(layer.blocks, block_labels, strict=True):
            if block_counts[base_lbl] > 1:
                block_seen[base_lbl] = block_seen.get(base_lbl, 0) + 1
                label = f"{base_lbl} #{block_seen[base_lbl]}"
            else:
                label = base_lbl
            self.freeform_item_combo.addItem(label, f"block:{fb.id}")

        has_items = self.freeform_item_combo.count() > 0
        sync_form_row_enabled(
            self._freeform_form,
            self.freeform_item_combo,
            has_items,
            disabled_reason="Add an appliqué shape or floating block to this layer first",
        )
        for widget in (
            self.freeform_name_edit,
            self._freeform_fabric_row,
            self.freeform_x_spin,
            self.freeform_y_spin,
            self.freeform_scale_spin,
            self.freeform_rot_spin,
            self._freeform_order_row,
            self._freeform_edit_row,
            self.freeform_smooth_btn,
            self.freeform_delete_item_btn,
        ):
            sync_form_row_enabled(
                self._freeform_form,
                widget,
                has_items,
                disabled_reason="Add an appliqué shape or floating block to this layer first",
            )

        if has_items:
            idx = self.freeform_item_combo.findData(prev_data)
            self.freeform_item_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self._load_selected_freeform_item_values(layer)
        else:
            self.freeform_name_edit.clear()

    @staticmethod
    def _parse_freeform_item_data(data: object) -> tuple[str, str] | None:
        if not isinstance(data, str) or ":" not in data:
            return None
        kind, item_id = data.split(":", 1)
        return (kind, item_id) if kind in ("polygon", "block") and item_id else None

    def _load_selected_freeform_item_values(self, layer: FreeformLayer) -> None:
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None:
            return
        kind, item_id = parsed
        try:
            if kind == "polygon":
                poly = layer.get_polygon(item_id)
                self.freeform_name_edit.setText(poly.name)
                self.freeform_x_spin.set_inches(poly.x_in)
                self.freeform_y_spin.set_inches(poly.y_in)
                self.freeform_scale_spin.setValue(poly.scale)
                self.freeform_rot_spin.setValue(poly.rotation_deg)
                sync_form_row_enabled(self._freeform_form, self._freeform_fabric_row, True)
                sync_form_row_enabled(self._freeform_form, self.freeform_smooth_btn, True)
                if (
                    self._current_document is not None
                    and poly.fabric_id
                    and poly.fabric_id in self._current_document.fabrics
                ):
                    self._select_or_insert_combo_fabric(
                        self.freeform_fabric_combo,
                        self._current_document.fabrics[poly.fabric_id],
                    )
            else:
                fb = layer.get_block(item_id)
                self.freeform_name_edit.setText(fb.name or fb.block_key)
                self.freeform_x_spin.set_inches(fb.x_in)
                self.freeform_y_spin.set_inches(fb.y_in)
                self.freeform_scale_spin.setValue(fb.scale)
                self.freeform_rot_spin.setValue(fb.rotation_deg)
                sync_form_row_enabled(
                    self._freeform_form,
                    self._freeform_fabric_row,
                    False,
                    disabled_reason=(
                        "Floating blocks have multiple patches — use Recolor (G) to color slots"
                    ),
                )
                sync_form_row_enabled(
                    self._freeform_form,
                    self.freeform_smooth_btn,
                    False,
                    disabled_reason="Smooth Curve applies to appliqué shapes",
                )
        except KeyError:
            pass

    def select_freeform_item(self, item_kind: str, item_id: str) -> None:
        if not isinstance(self._current_layer, FreeformLayer):
            return
        idx = self.freeform_item_combo.findData(f"{item_kind}:{item_id}")
        if idx < 0:
            return
        self._syncing = True
        try:
            self.freeform_item_combo.setCurrentIndex(idx)
            self._load_selected_freeform_item_values(self._current_layer)
        finally:
            self._syncing = False

    def _on_freeform_item_selected(self) -> None:
        if self._syncing or not isinstance(self._current_layer, FreeformLayer):
            return
        self._syncing = True
        try:
            self._load_selected_freeform_item_values(self._current_layer)
        finally:
            self._syncing = False
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if self._current_layer_id is not None and parsed is not None:
            self.freeform_item_selected.emit(self._current_layer_id, parsed[0], parsed[1])

    def _on_freeform_name_edited(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        new_name = self.freeform_name_edit.text().strip()
        if parsed is not None and new_name:
            self.freeform_item_renamed.emit(
                self._current_layer_id, parsed[0], parsed[1], new_name
            )

    def _on_freeform_transform_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None:
            return
        kind, item_id = parsed
        self.freeform_item_transform_changed.emit(
            self._current_layer_id,
            kind,
            item_id,
            self.freeform_x_spin.inches(),
            self.freeform_y_spin.inches(),
            self.freeform_scale_spin.value(),
            self.freeform_rot_spin.value(),
        )

    def _on_delete_freeform_item(self) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None:
            return
        self.freeform_item_deleted.emit(self._current_layer_id, parsed[0], parsed[1])

    def _on_duplicate_freeform_item(self) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is not None:
            self.freeform_item_duplicated.emit(self._current_layer_id, parsed[0], parsed[1])

    def _on_flip_freeform_item(self, axis: str) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is not None:
            self.freeform_item_flipped.emit(self._current_layer_id, parsed[0], parsed[1], axis)

    def _on_reorder_freeform_item(self, direction: str) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is not None:
            self.freeform_item_reordered.emit(
                self._current_layer_id, parsed[0], parsed[1], direction
            )

    def _on_smooth_freeform_polygon(self) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is not None and parsed[0] == "polygon":
            self.freeform_polygon_smoothed.emit(self._current_layer_id, parsed[1])

    def _on_freeform_fabric_combo_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None or parsed[0] != "polygon":
            return
        fab = self.freeform_fabric_combo.currentData()
        if isinstance(fab, Fabric):
            self.freeform_fabric_applied.emit(self._current_layer_id, parsed[1], fab)

    def _pick_freeform_color(self) -> None:
        if self._current_layer_id is None:
            return
        parsed = self._parse_freeform_item_data(self.freeform_item_combo.currentData())
        if parsed is None or parsed[0] != "polygon":
            return
        cur = self.freeform_fabric_combo.currentData()
        cur_fab = cur if isinstance(cur, Fabric) else None
        dlg = FabricColorPickerDialog(
            fabrics=self._fabrics,
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            title="Choose Appliqué Shape Fabric or Color",
            initial_tab="colors",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == FabricColorPickerDialog.DialogCode.Accepted:
            chosen = dlg.selected_fabric()
            if chosen is not None:
                self._syncing = True
                try:
                    self._select_or_insert_combo_fabric(self.freeform_fabric_combo, chosen)
                finally:
                    self._syncing = False
                self.freeform_fabric_applied.emit(self._current_layer_id, parsed[1], chosen)
