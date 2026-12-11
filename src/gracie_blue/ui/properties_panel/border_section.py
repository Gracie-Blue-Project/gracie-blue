from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    BORDER_EDGE_SHAPE_LABELS,
    BORDER_EDGE_SHAPES,
    Block,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    Fabric,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog
from gracie_blue.ui.properties_panel.widgets import (
    CollapsibleSection,
    sync_form_row_enabled,
)


class BorderSectionMixin:
    """Border layer properties page and pieced/shaped border handlers."""

    def _build_border_page(self) -> None:
        self.border_section = CollapsibleSection("Border Properties", expanded=True)
        form = QFormLayout(self.border_section.body)
        form.setContentsMargins(6, 6, 6, 6)
        self._border_form = form

        self.border_fit_canvas_check = QCheckBox("Fit Inside Quilt Canvas (Constrained)")
        self.border_fit_canvas_check.setChecked(True)
        self.border_fit_canvas_check.setToolTip(
            "Keep this border aligned inside the quilt's max dimensions. "
            "Uncheck to adjust inner bounds manually."
        )

        self.border_link_widths_check = QCheckBox("Link edge widths")
        self.border_link_widths_check.setChecked(True)

        self.border_top_spin = self._make_inch_spin(0.0, 24.0, 4.0)
        self.border_right_spin = self._make_inch_spin(0.0, 24.0, 4.0)
        self.border_bottom_spin = self._make_inch_spin(0.0, 24.0, 4.0)
        self.border_left_spin = self._make_inch_spin(0.0, 24.0, 4.0)

        self.border_corner_combo = QComboBox()
        self.border_corner_combo.addItem("Butt (Straight)", "butt")
        self.border_corner_combo.addItem("Mitered (45°)", "mitered")
        self.border_corner_combo.addItem("Cornerstone", "cornerstone")

        self.border_fill_combo = QComboBox()
        self.border_fill_combo.addItem("Solid Strips", "solid")
        self.border_fill_combo.addItem("Pieced Border", "pieced")

        self.border_edge_shape_combo = QComboBox()
        for es in BORDER_EDGE_SHAPES:
            self.border_edge_shape_combo.addItem(BORDER_EDGE_SHAPE_LABELS[es], es)
        self.border_edge_shape_combo.setToolTip(
            "Shape the outer edge of this border (Scalloped, Rounded Corners, Wavy / Swag, "
            "or Sawtooth / Prairie-Point) with automatic symmetrical corner fitting"
        )
        self.border_edge_repeat_spin = self._make_inch_spin(1.0, 24.0, 6.0)
        self.border_edge_repeat_spin.setToolTip(
            "Target width of each scallop, wave, or prairie-point repeat "
            "(auto-fitted evenly between corners)"
        )
        self.border_edge_depth_spin = self._make_inch_spin(0.25, 12.0, 1.5)
        self.border_edge_depth_spin.setToolTip(
            "Scallop/wave/point depth or corner radius (automatically stays inside border width)"
        )

        self.border_pieced_block_combo = QComboBox()
        self.border_pieced_unit_spin = self._make_inch_spin(0.5, 24.0, 4.0)

        self.border_edge_fabric_combo = QComboBox()
        self.border_edge_color_btn = QPushButton("Color…")
        self.border_edge_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for the border edges"
        )
        self.border_edge_color_btn.clicked.connect(lambda: self._pick_border_color("edge"))
        self._border_edge_row = QWidget()
        edge_row = QHBoxLayout(self._border_edge_row)
        edge_row.setContentsMargins(0, 0, 0, 0)
        edge_row.setSpacing(4)
        edge_row.addWidget(self.border_edge_fabric_combo, 1)
        edge_row.addWidget(self.border_edge_color_btn)

        self.border_secondary_fabric_combo = QComboBox()
        self.border_secondary_color_btn = QPushButton("Color…")
        self.border_secondary_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for cornerstones or pieced accents"
        )
        self.border_secondary_color_btn.clicked.connect(
            lambda: self._pick_border_color("secondary")
        )
        self._border_secondary_row = QWidget()
        sec_row = QHBoxLayout(self._border_secondary_row)
        sec_row.setContentsMargins(0, 0, 0, 0)
        sec_row.setSpacing(4)
        sec_row.addWidget(self.border_secondary_fabric_combo, 1)
        sec_row.addWidget(self.border_secondary_color_btn)

        self.border_inner_x_spin = self._make_inch_spin(-100.0, 200.0, 0.0)
        self.border_inner_y_spin = self._make_inch_spin(-100.0, 200.0, 0.0)
        self.border_inner_w_spin = self._make_inch_spin(0.0, 300.0, 48.0)
        self.border_inner_h_spin = self._make_inch_spin(0.0, 300.0, 48.0)

        self.wrap_border_btn = QPushButton("Wrap Layers Below")
        self.wrap_border_btn.setToolTip(
            "Recalculate this border's inner bounds to tightly wrap the layers underneath it"
        )
        self.wrap_border_btn.clicked.connect(self._on_wrap_border_clicked)

        form.addRow("", self.border_fit_canvas_check)
        form.addRow("", self.border_link_widths_check)
        form.addRow("Top Width:", self.border_top_spin)
        form.addRow("Right Width:", self.border_right_spin)
        form.addRow("Bottom Width:", self.border_bottom_spin)
        form.addRow("Left Width:", self.border_left_spin)
        form.addRow("Corners:", self.border_corner_combo)
        form.addRow("Outer Edge:", self.border_edge_shape_combo)
        form.addRow("Edge Repeat:", self.border_edge_repeat_spin)
        form.addRow("Edge Depth / Radius:", self.border_edge_depth_spin)
        form.addRow("Fill Mode:", self.border_fill_combo)
        form.addRow("Pieced Unit:", self.border_pieced_block_combo)
        form.addRow("Unit Length:", self.border_pieced_unit_spin)
        form.addRow("Edge Fabric / Color:", self._border_edge_row)
        form.addRow("Corner / Alt:", self._border_secondary_row)
        form.addRow("Inner X:", self.border_inner_x_spin)
        form.addRow("Inner Y:", self.border_inner_y_spin)
        form.addRow("Inner Width:", self.border_inner_w_spin)
        form.addRow("Inner Height:", self.border_inner_h_spin)
        form.addRow("", self.wrap_border_btn)

        for spin in (
            self.border_top_spin,
            self.border_right_spin,
            self.border_bottom_spin,
            self.border_left_spin,
        ):
            spin.valueChanged.connect(self._on_border_width_changed)

        self.border_fit_canvas_check.toggled.connect(self._on_border_spec_widget_changed)
        self.border_corner_combo.currentIndexChanged.connect(self._on_border_spec_widget_changed)
        self.border_edge_shape_combo.currentIndexChanged.connect(
            self._on_border_spec_widget_changed
        )
        self.border_edge_repeat_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_edge_depth_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        self.border_fill_combo.currentIndexChanged.connect(self._on_border_spec_widget_changed)
        self.border_pieced_unit_spin.valueChanged.connect(self._on_border_spec_widget_changed)
        for spin in (
            self.border_inner_x_spin,
            self.border_inner_y_spin,
            self.border_inner_w_spin,
            self.border_inner_h_spin,
        ):
            spin.valueChanged.connect(self._on_border_spec_widget_changed)

        self.border_pieced_block_combo.currentIndexChanged.connect(
            self._on_border_pieced_block_changed
        )
        self.border_edge_fabric_combo.currentIndexChanged.connect(
            lambda _i: self._on_border_fabric_combo_changed("edge")
        )
        self.border_secondary_fabric_combo.currentIndexChanged.connect(
            lambda _i: self._on_border_fabric_combo_changed("secondary")
        )

        border_page = QWidget()
        border_layout = QVBoxLayout(border_page)
        border_layout.setContentsMargins(0, 0, 0, 0)
        border_layout.addWidget(self.border_section)
        border_layout.addStretch(1)
        self.type_stack.addWidget(border_page)

    def _select_pieced_block_in_combo(
        self,
        bspec: BorderSpec,
        document: QuiltDocument | None,
    ) -> None:
        if bspec.pieced_block_key is None or document is None:
            self.border_pieced_block_combo.setCurrentIndex(0)
            return
        blk = document.blocks.get(bspec.pieced_block_key)
        if blk is None:
            self.border_pieced_block_combo.setCurrentIndex(0)
            return
        for idx in range(1, self.border_pieced_block_combo.count()):
            item_blk = self.border_pieced_block_combo.itemData(idx)
            if isinstance(item_blk, Block) and item_blk.name == blk.name:
                self.border_pieced_block_combo.setCurrentIndex(idx)
                return
        self.border_pieced_block_combo.setCurrentIndex(0)

    def _select_border_fabrics_in_combos(
        self,
        bspec: BorderSpec,
        document: QuiltDocument | None,
    ) -> None:
        if document is None:
            return
        edge_key = next(iter(bspec.edge_fabrics.values()), None)
        if edge_key and edge_key in document.fabrics:
            self._select_or_insert_combo_fabric(
                self.border_edge_fabric_combo,
                document.fabrics[edge_key],
            )

        sec_key = (
            bspec.pieced_slot_fabrics.get(2)
            if bspec.fill_mode == "pieced"
            else next(iter(bspec.cornerstone_fabrics.values()), None)
        )
        if sec_key and sec_key in document.fabrics:
            self._select_or_insert_combo_fabric(
                self.border_secondary_fabric_combo,
                document.fabrics[sec_key],
            )

    def _sync_border_enabled_fields(self) -> None:
        is_pieced = self.border_fill_combo.currentData() == "pieced"
        is_cornerstone = self.border_corner_combo.currentData() == "cornerstone"
        is_constrained = self.border_fit_canvas_check.isChecked()
        edge_shape = str(self.border_edge_shape_combo.currentData() or "straight")
        is_shaped = edge_shape != "straight"
        uses_repeat = edge_shape in ("scalloped", "wavy", "sawtooth")
        bf = self._border_form
        sync_form_row_enabled(
            bf,
            self.border_edge_repeat_spin,
            uses_repeat,
            disabled_reason="Edge Repeat applies to Scalloped, Wavy, and Sawtooth borders",
        )
        sync_form_row_enabled(
            bf,
            self.border_edge_depth_spin,
            is_shaped,
            disabled_reason="Select a non-straight Outer Edge shape to set depth or corner radius",
        )
        pieced_reason = "Switch Fill Mode to 'Pieced Border' to configure pieced border units"
        sync_form_row_enabled(
            bf, self.border_pieced_block_combo, is_pieced, disabled_reason=pieced_reason
        )
        sync_form_row_enabled(
            bf, self.border_pieced_unit_spin, is_pieced, disabled_reason=pieced_reason
        )
        sync_form_row_enabled(
            bf,
            self._border_secondary_row,
            is_pieced or is_cornerstone,
            disabled_reason="Applies to Cornerstone corners or Pieced Borders",
        )
        inner_reason = "Uncheck 'Fit Inside Quilt Canvas' to edit inner bounds manually"
        for spin in (
            self.border_inner_x_spin,
            self.border_inner_y_spin,
            self.border_inner_w_spin,
            self.border_inner_h_spin,
        ):
            sync_form_row_enabled(bf, spin, not is_constrained, disabled_reason=inner_reason)
        sync_form_row_enabled(
            bf, self.wrap_border_btn, not is_constrained, disabled_reason=inner_reason
        )

    def _on_border_width_changed(self, value: float) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        if self.border_link_widths_check.isChecked():
            self._syncing = True
            try:
                for spin in (
                    self.border_top_spin,
                    self.border_right_spin,
                    self.border_bottom_spin,
                    self.border_left_spin,
                ):
                    spin.setValue(value)
            finally:
                self._syncing = False
        self._emit_border_spec()

    def _on_border_spec_widget_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        self._sync_border_enabled_fields()
        self._emit_border_spec()

    def _emit_border_spec(self) -> None:
        if self._current_layer_id is None or not isinstance(self._current_layer, BorderLayer):
            return
        existing = self._current_layer.border_spec
        updated = BorderSpec(
            inner_bounds_in=RectBounds(
                x=self.border_inner_x_spin.inches(),
                y=self.border_inner_y_spin.inches(),
                width=self.border_inner_w_spin.inches(),
                height=self.border_inner_h_spin.inches(),
            ),
            widths_in=BorderWidths(
                top=self.border_top_spin.inches(),
                right=self.border_right_spin.inches(),
                bottom=self.border_bottom_spin.inches(),
                left=self.border_left_spin.inches(),
            ),
            corner_style=self.border_corner_combo.currentData(),
            fill_mode=self.border_fill_combo.currentData(),
            edge_fabrics=dict(existing.edge_fabrics),
            cornerstone_fabrics=dict(existing.cornerstone_fabrics),
            pieced_block_key=existing.pieced_block_key,
            pieced_unit_length_in=self.border_pieced_unit_spin.inches(),
            pieced_slot_fabrics=dict(existing.pieced_slot_fabrics),
            cornerstone_block_key=existing.cornerstone_block_key,
            fit_to_canvas=self.border_fit_canvas_check.isChecked(),
            edge_shape=self.border_edge_shape_combo.currentData(),
            edge_repeat_in=self.border_edge_repeat_spin.inches(),
            edge_depth_in=self.border_edge_depth_spin.inches(),
        )
        self.border_spec_changed.emit(self._current_layer_id, updated)

    def _on_border_pieced_block_changed(self) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        block = self.border_pieced_block_combo.currentData()
        self.border_pieced_block_changed.emit(self._current_layer_id, block)

    def _on_border_fabric_combo_changed(self, target_kind: str) -> None:
        if self._syncing or self._current_layer_id is None:
            return
        combo = (
            self.border_edge_fabric_combo
            if target_kind == "edge"
            else self.border_secondary_fabric_combo
        )
        fabric = combo.currentData()
        if isinstance(fabric, Fabric):
            self.border_fabric_applied.emit(self._current_layer_id, target_kind, fabric)

    def _pick_border_color(self, target_kind: str) -> None:
        if self._current_layer_id is None:
            return
        combo = (
            self.border_edge_fabric_combo
            if target_kind == "edge"
            else self.border_secondary_fabric_combo
        )
        cur = combo.currentData()
        cur_fab = cur if isinstance(cur, Fabric) else None
        title = (
            "Choose Border Edge Fabric or Color"
            if target_kind == "edge"
            else "Choose Cornerstone / Alt Fabric or Color"
        )
        dlg = FabricColorPickerDialog(
            fabrics=self._fabrics,
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            title=title,
            initial_tab="colors",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == FabricColorPickerDialog.DialogCode.Accepted:
            chosen = dlg.selected_fabric()
            if chosen is not None:
                self._syncing = True
                try:
                    self._select_or_insert_combo_fabric(combo, chosen)
                finally:
                    self._syncing = False
                self.border_fabric_applied.emit(self._current_layer_id, target_kind, chosen)

    def _on_wrap_border_clicked(self) -> None:
        if self._current_layer_id is not None:
            self.wrap_border_requested.emit(self._current_layer_id)
