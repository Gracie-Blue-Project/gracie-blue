from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry import section_label_sort_key
from gracie_blue.models import Block, FPPPattern
from gracie_blue.operations import format_length
from gracie_blue.ui.properties_panel.widgets import CollapsibleSection, sync_form_row_enabled


class BlockFppPropertiesMixin:
    """Properties panel sections for inspecting active/selected Blocks and FPP Patterns."""

    def _build_block_fpp_sections(self, root: QVBoxLayout) -> None:
        self._inspected_block: Block | None = None
        self._inspected_fpp_pattern: FPPPattern | None = None
        self._placed_target: tuple[str, str, str] | None = None  # (layer_id, kind, id)
        self._placed_aspect_ratio: float = 1.0

        # ------------------------------------------------------------------
        # Block Properties Section
        # ------------------------------------------------------------------
        self.block_props_section = CollapsibleSection("Block Properties", expanded=True)
        blk_layout = QVBoxLayout(self.block_props_section.body)
        blk_layout.setContentsMargins(6, 6, 6, 6)
        blk_layout.setSpacing(6)

        blk_info_form = QFormLayout()
        blk_info_form.setContentsMargins(0, 0, 0, 0)
        self.block_prop_name_label = QLabel("—")
        self.block_prop_name_label.setWordWrap(True)
        self.block_prop_name_label.setStyleSheet("font-weight: 600;")
        self.block_prop_geom_label = QLabel("—")
        self.block_prop_geom_label.setWordWrap(True)
        self.block_prop_size_label = QLabel("—")
        self.block_prop_size_label.setWordWrap(True)
        blk_info_form.addRow("Block:", self.block_prop_name_label)
        blk_info_form.addRow("Structure:", self.block_prop_geom_label)
        blk_info_form.addRow("Sizing:", self.block_prop_size_label)
        blk_layout.addLayout(blk_info_form)

        # Placed instance transform editor (for selected cell, modular, or freeform block)
        self.block_placed_group = QWidget()
        bp_layout = QVBoxLayout(self.block_placed_group)
        bp_layout.setContentsMargins(0, 2, 0, 0)
        bp_layout.setSpacing(4)
        self.block_placed_header = QLabel("Selected Placement")
        self.block_placed_header.setStyleSheet("font-weight: 600;")
        bp_layout.addWidget(self.block_placed_header)

        bp_form = QFormLayout()
        bp_form.setContentsMargins(0, 0, 0, 0)
        self.block_placed_x_spin = self._make_inch_spin(-120.0, 360.0, 0.0)
        self.block_placed_y_spin = self._make_inch_spin(-120.0, 360.0, 0.0)
        self.block_placed_w_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.block_placed_h_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.block_placed_lock_aspect_check = QCheckBox("Lock Aspect Ratio")
        self.block_placed_lock_aspect_check.setChecked(True)
        self.block_placed_rot_spin = QDoubleSpinBox()
        self.block_placed_rot_spin.setRange(0.0, 359.5)
        self.block_placed_rot_spin.setDecimals(1)
        self.block_placed_rot_spin.setSingleStep(15.0)
        self.block_placed_rot_spin.setSuffix("°")

        flip_row = QHBoxLayout()
        self.block_placed_flip_h_check = QCheckBox("Flip H")
        self.block_placed_flip_v_check = QCheckBox("Flip V")
        flip_row.addWidget(self.block_placed_flip_h_check)
        flip_row.addWidget(self.block_placed_flip_v_check)
        flip_row.addStretch(1)

        for spin in (
            self.block_placed_x_spin,
            self.block_placed_y_spin,
            self.block_placed_rot_spin,
        ):
            spin.valueChanged.connect(lambda _v: self._on_block_placed_edited(axis=None))
        self.block_placed_w_spin.valueChanged.connect(
            lambda _v: self._on_block_placed_edited(axis="w")
        )
        self.block_placed_h_spin.valueChanged.connect(
            lambda _v: self._on_block_placed_edited(axis="h")
        )
        self.block_placed_flip_h_check.toggled.connect(
            lambda _c: self._on_block_placed_edited(axis=None)
        )
        self.block_placed_flip_v_check.toggled.connect(
            lambda _c: self._on_block_placed_edited(axis=None)
        )

        bp_form.addRow("Center X:", self.block_placed_x_spin)
        bp_form.addRow("Center Y:", self.block_placed_y_spin)
        bp_form.addRow("Width:", self.block_placed_w_spin)
        bp_form.addRow("Height:", self.block_placed_h_spin)
        bp_form.addRow("", self.block_placed_lock_aspect_check)
        bp_form.addRow("Rotation:", self.block_placed_rot_spin)
        bp_form.addRow("Flip:", flip_row)
        bp_layout.addLayout(bp_form)

        self.block_placed_reset_btn = QPushButton("Reset to Cell")
        self.block_placed_reset_btn.clicked.connect(
            lambda: self._emit_placed_reset("fit_cell")
        )
        bp_layout.addWidget(self.block_placed_reset_btn)
        blk_layout.addWidget(self.block_placed_group)

        blk_btns = QHBoxLayout()
        self.block_prop_edit_btn = QPushButton("Edit Block…")
        self.block_prop_edit_btn.setToolTip("Open this block in the Block Designer")
        self.block_prop_edit_btn.clicked.connect(self._on_block_prop_edit_clicked)
        self.block_prop_place_btn = QPushButton("Place Tool")
        self.block_prop_place_btn.setToolTip("Switch to the Place Block tool")
        self.block_prop_place_btn.clicked.connect(self.block_place_tool_requested.emit)
        blk_btns.addWidget(self.block_prop_edit_btn)
        blk_btns.addWidget(self.block_prop_place_btn)
        blk_layout.addLayout(blk_btns)

        self.block_props_section.setVisible(False)
        root.addWidget(self.block_props_section)

        # ------------------------------------------------------------------
        # FPP Pattern Properties Section
        # ------------------------------------------------------------------
        self.fpp_pattern_props_section = CollapsibleSection(
            "FPP Pattern Properties", expanded=True
        )
        fpp_layout = QVBoxLayout(self.fpp_pattern_props_section.body)
        fpp_layout.setContentsMargins(6, 6, 6, 6)
        fpp_layout.setSpacing(6)

        fpp_info_form = QFormLayout()
        fpp_info_form.setContentsMargins(0, 0, 0, 0)
        self._fpp_pattern_info_form = fpp_info_form
        self.fpp_prop_name_label = QLabel("—")
        self.fpp_prop_name_label.setWordWrap(True)
        self.fpp_prop_name_label.setStyleSheet("font-weight: 600;")
        self.fpp_prop_summary_label = QLabel("—")
        self.fpp_prop_summary_label.setWordWrap(True)

        self.fpp_prop_sugg_w_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.fpp_prop_sugg_h_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.fpp_prop_sugg_w_spin.valueChanged.connect(self._on_fpp_pattern_sugg_changed)
        self.fpp_prop_sugg_h_spin.valueChanged.connect(self._on_fpp_pattern_sugg_changed)

        fpp_info_form.addRow("Pattern:", self.fpp_prop_name_label)
        fpp_info_form.addRow("Composition:", self.fpp_prop_summary_label)
        fpp_info_form.addRow("Default Width:", self.fpp_prop_sugg_w_spin)
        fpp_info_form.addRow("Default Height:", self.fpp_prop_sugg_h_spin)
        fpp_layout.addLayout(fpp_info_form)

        # Placed instance transform editor for placed FPP blocks
        self.fpp_placed_group = QWidget()
        fp_layout = QVBoxLayout(self.fpp_placed_group)
        fp_layout.setContentsMargins(0, 2, 0, 0)
        fp_layout.setSpacing(4)
        self.fpp_placed_header = QLabel("Placed FPP Instance")
        self.fpp_placed_header.setStyleSheet("font-weight: 600;")
        fp_layout.addWidget(self.fpp_placed_header)

        fp_form = QFormLayout()
        fp_form.setContentsMargins(0, 0, 0, 0)
        self.fpp_placed_x_spin = self._make_inch_spin(-120.0, 360.0, 0.0)
        self.fpp_placed_y_spin = self._make_inch_spin(-120.0, 360.0, 0.0)
        self.fpp_placed_w_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.fpp_placed_h_spin = self._make_inch_spin(1.0, 120.0, 12.0)
        self.fpp_placed_lock_aspect_check = QCheckBox("Lock Aspect Ratio")
        self.fpp_placed_lock_aspect_check.setChecked(True)
        self.fpp_placed_rot_spin = QDoubleSpinBox()
        self.fpp_placed_rot_spin.setRange(0.0, 359.5)
        self.fpp_placed_rot_spin.setDecimals(1)
        self.fpp_placed_rot_spin.setSingleStep(15.0)
        self.fpp_placed_rot_spin.setSuffix("°")

        fpp_flip_row = QHBoxLayout()
        self.fpp_placed_flip_h_check = QCheckBox("Flip H")
        self.fpp_placed_flip_v_check = QCheckBox("Flip V")
        fpp_flip_row.addWidget(self.fpp_placed_flip_h_check)
        fpp_flip_row.addWidget(self.fpp_placed_flip_v_check)
        fpp_flip_row.addStretch(1)

        for spin in (
            self.fpp_placed_x_spin,
            self.fpp_placed_y_spin,
            self.fpp_placed_rot_spin,
        ):
            spin.valueChanged.connect(lambda _v: self._on_fpp_placed_edited(axis=None))
        self.fpp_placed_w_spin.valueChanged.connect(
            lambda _v: self._on_fpp_placed_edited(axis="w")
        )
        self.fpp_placed_h_spin.valueChanged.connect(
            lambda _v: self._on_fpp_placed_edited(axis="h")
        )
        self.fpp_placed_flip_h_check.toggled.connect(
            lambda _c: self._on_fpp_placed_edited(axis=None)
        )
        self.fpp_placed_flip_v_check.toggled.connect(
            lambda _c: self._on_fpp_placed_edited(axis=None)
        )

        fp_form.addRow("Center X:", self.fpp_placed_x_spin)
        fp_form.addRow("Center Y:", self.fpp_placed_y_spin)
        fp_form.addRow("Width:", self.fpp_placed_w_spin)
        fp_form.addRow("Height:", self.fpp_placed_h_spin)
        fp_form.addRow("", self.fpp_placed_lock_aspect_check)
        fp_form.addRow("Rotation:", self.fpp_placed_rot_spin)
        fp_form.addRow("Flip:", fpp_flip_row)
        fp_layout.addLayout(fp_form)

        fpp_reset_row = QHBoxLayout()
        self.fpp_placed_use_suggested_btn = QPushButton("Reset to Suggested")
        self.fpp_placed_use_suggested_btn.clicked.connect(
            lambda: self._emit_placed_reset("suggested")
        )
        self.fpp_placed_fit_cell_btn = QPushButton("Fit Cell")
        self.fpp_placed_fit_cell_btn.clicked.connect(
            lambda: self._emit_placed_reset("fit_cell")
        )
        fpp_reset_row.addWidget(self.fpp_placed_use_suggested_btn)
        fpp_reset_row.addWidget(self.fpp_placed_fit_cell_btn)
        fp_layout.addLayout(fpp_reset_row)
        fpp_layout.addWidget(self.fpp_placed_group)

        fpp_btns = QHBoxLayout()
        self.fpp_prop_edit_btn = QPushButton("Edit Pattern…")
        self.fpp_prop_edit_btn.setToolTip("Open this pattern in the FPP Designer Workshop")
        self.fpp_prop_edit_btn.clicked.connect(self._on_fpp_prop_edit_clicked)
        self.fpp_prop_export_pdf_btn = QPushButton("1:1 Mirrored PDF…")
        self.fpp_prop_export_pdf_btn.setToolTip(
            "Export 1:1 mirrored Foundation Paper Piecing templates for this pattern"
        )
        self.fpp_prop_export_pdf_btn.clicked.connect(self._on_fpp_prop_export_clicked)
        fpp_btns.addWidget(self.fpp_prop_edit_btn)
        fpp_btns.addWidget(self.fpp_prop_export_pdf_btn)
        fpp_layout.addLayout(fpp_btns)

        self.fpp_pattern_props_section.setVisible(False)
        root.addWidget(self.fpp_pattern_props_section)

    def set_inspected_block_or_fpp(
        self,
        *,
        block: Block | None = None,
        fpp_pattern: FPPPattern | None = None,
        placed_context: tuple[
            str, str, str, float, float, float, float, float, bool, bool, bool
        ]
        | None = None,
    ) -> None:
        """Populate Block Properties or FPP Pattern Properties inspector section."""
        self._syncing = True
        try:
            resolved_pat = fpp_pattern or (
                block.fpp_pattern if block is not None and block.is_fpp else None
            )
            self._inspected_block = block
            self._inspected_fpp_pattern = resolved_pat
            if placed_context is not None:
                self._placed_target = (placed_context[0], placed_context[1], placed_context[2])
            else:
                self._placed_target = None

            if resolved_pat is not None:
                self.block_props_section.setVisible(False)
                self.fpp_pattern_props_section.setVisible(True)
                tag = "Built-in" if resolved_pat.is_builtin else "Custom"
                self.fpp_prop_name_label.setText(f"{resolved_pat.name} ({tag})")
                labels = sorted(
                    {sec.label for sec in resolved_pat.sections if sec.label},
                    key=section_label_sort_key,
                )
                sec_range = (
                    f"{labels[0]}–{labels[-1]}"
                    if len(labels) > 1
                    else (labels[0] if labels else "A")
                )
                total_pieces = sum(len(sec.pieces) for sec in resolved_pat.sections)
                slots = sorted(
                    {p.color_slot for sec in resolved_pat.sections for p in sec.pieces}
                )
                self.fpp_prop_summary_label.setText(
                    f"{len(resolved_pat.sections)} section(s) ({sec_range}) • "
                    f"{total_pieces} pieces • {len(slots)} fabric slot(s)"
                )
                editable_pat = (
                    not resolved_pat.is_builtin
                    and resolved_pat.source_library_id is not None
                    and placed_context is None
                )
                self.fpp_prop_sugg_w_spin.set_inches(resolved_pat.width_in)
                self.fpp_prop_sugg_h_spin.set_inches(resolved_pat.height_in)
                sync_form_row_enabled(
                    self._fpp_pattern_info_form,
                    self.fpp_prop_sugg_w_spin,
                    editable_pat,
                    disabled_reason=(
                        ""
                        if editable_pat
                        else "Default dimensions can be edited on custom library FPP patterns"
                    ),
                )
                sync_form_row_enabled(
                    self._fpp_pattern_info_form,
                    self.fpp_prop_sugg_h_spin,
                    editable_pat,
                    disabled_reason=(
                        ""
                        if editable_pat
                        else "Default dimensions can be edited on custom library FPP patterns"
                    ),
                )
                self._placed_aspect_ratio = max(
                    0.05, resolved_pat.width_in / max(0.05, resolved_pat.height_in)
                )
                if placed_context is not None:
                    (
                        _lid,
                        kind,
                        _tid,
                        x_in,
                        y_in,
                        w_in,
                        h_in,
                        rot_deg,
                        flip_h,
                        flip_v,
                        locked,
                    ) = placed_context
                    self.fpp_placed_group.setVisible(True)
                    self.fpp_placed_group.setEnabled(not locked)
                    kind_lbl = (
                        "Grid Cell"
                        if kind == "cell"
                        else ("Modular Block" if kind == "modular" else "Floating Block")
                    )
                    self.fpp_placed_header.setText(f"Placed FPP Instance ({kind_lbl})")
                    self.fpp_placed_x_spin.set_inches(x_in)
                    self.fpp_placed_y_spin.set_inches(y_in)
                    self.fpp_placed_w_spin.set_inches(w_in)
                    self.fpp_placed_h_spin.set_inches(h_in)
                    self.fpp_placed_rot_spin.setValue(rot_deg % 360.0)
                    self.fpp_placed_flip_h_check.setChecked(flip_h)
                    self.fpp_placed_flip_v_check.setChecked(flip_v)
                    self.fpp_placed_fit_cell_btn.setVisible(kind == "cell")
                    self._placed_aspect_ratio = max(0.05, w_in / max(0.05, h_in))
                else:
                    self.fpp_placed_group.setVisible(False)
                self._sync_transform_empty_state()
                return

            if block is not None:
                self.fpp_pattern_props_section.setVisible(False)
                self.block_props_section.setVisible(True)
                kind_tag = "Built-in" if block.is_builtin else "Custom"
                self.block_prop_name_label.setText(f"{block.name} ({kind_tag})")
                geom_name = block.geometry_family.title()
                slots = block.color_slots()
                self.block_prop_geom_label.setText(
                    f"{geom_name} {block.grid_cols}×{block.grid_rows} • "
                    f"{len(block.patches)} patches • {len(slots)} slot(s)"
                )
                eff_sugg = block.effective_suggested_size_in()
                eff_min = block.effective_min_size_in()
                u = self._display_units
                size_parts = [f"Aspect: {block.aspect_label()}"]
                if eff_sugg is not None:
                    size_parts.append(
                        f"Suggested: {format_length(eff_sugg[0], u, decimals=1)} × "
                        f"{format_length(eff_sugg[1], u, decimals=1)}"
                    )
                if eff_min is not None:
                    size_parts.append(
                        f"Min: {format_length(eff_min[0], u, decimals=1)} × "
                        f"{format_length(eff_min[1], u, decimals=1)}"
                    )
                self.block_prop_size_label.setText(" • ".join(size_parts))
                self._placed_aspect_ratio = max(0.05, block.aspect_ratio)
                if placed_context is not None:
                    (
                        _lid,
                        kind,
                        _tid,
                        x_in,
                        y_in,
                        w_in,
                        h_in,
                        rot_deg,
                        flip_h,
                        flip_v,
                        locked,
                    ) = placed_context
                    self.block_placed_group.setVisible(True)
                    self.block_placed_group.setEnabled(not locked)
                    kind_lbl = (
                        "Grid Cell"
                        if kind == "cell"
                        else ("Modular Block" if kind == "modular" else "Floating Block")
                    )
                    self.block_placed_header.setText(f"Selected Placement ({kind_lbl})")
                    self.block_placed_x_spin.set_inches(x_in)
                    self.block_placed_y_spin.set_inches(y_in)
                    self.block_placed_w_spin.set_inches(w_in)
                    self.block_placed_h_spin.set_inches(h_in)
                    self.block_placed_rot_spin.setValue(rot_deg % 360.0)
                    self.block_placed_flip_h_check.setChecked(flip_h)
                    self.block_placed_flip_v_check.setChecked(flip_v)
                    self.block_placed_reset_btn.setVisible(kind == "cell" or eff_sugg is not None)
                    self.block_placed_reset_btn.setText(
                        "Reset to Cell" if kind == "cell" else "Reset to Suggested"
                    )
                    self._placed_aspect_ratio = max(0.05, w_in / max(0.05, h_in))
                else:
                    self.block_placed_group.setVisible(False)
                self._sync_transform_empty_state()
                return

            self.block_props_section.setVisible(False)
            self.fpp_pattern_props_section.setVisible(False)
            self._sync_transform_empty_state()
        finally:
            self._syncing = False

    def _sync_transform_empty_state(self) -> None:
        empty_lbl = getattr(self, "transform_empty_label", None)
        if empty_lbl is not None:
            has_content = (
                self.block_props_section.isVisible()
                or self.fpp_pattern_props_section.isVisible()
            )
            empty_lbl.setVisible(not has_content)

    def _on_block_placed_edited(self, *, axis: str | None) -> None:
        if self._syncing or self._placed_target is None:
            return
        w_in = max(1.0, self.block_placed_w_spin.inches())
        h_in = max(1.0, self.block_placed_h_spin.inches())
        if self.block_placed_lock_aspect_check.isChecked():
            ratio = max(0.05, self._placed_aspect_ratio)
            self._syncing = True
            try:
                if axis == "w":
                    h_in = max(1.0, min(120.0, w_in / ratio))
                    self.block_placed_h_spin.set_inches(h_in)
                elif axis == "h":
                    w_in = max(1.0, min(120.0, h_in * ratio))
                    self.block_placed_w_spin.set_inches(w_in)
            finally:
                self._syncing = False
        lid, kind, tid = self._placed_target
        self.placed_block_transform_changed.emit(
            lid,
            kind,
            tid,
            self.block_placed_x_spin.inches(),
            self.block_placed_y_spin.inches(),
            w_in,
            h_in,
            self.block_placed_rot_spin.value() % 360.0,
            self.block_placed_flip_h_check.isChecked(),
            self.block_placed_flip_v_check.isChecked(),
        )

    def _on_fpp_placed_edited(self, *, axis: str | None) -> None:
        if self._syncing or self._placed_target is None:
            return
        w_in = max(1.0, self.fpp_placed_w_spin.inches())
        h_in = max(1.0, self.fpp_placed_h_spin.inches())
        if self.fpp_placed_lock_aspect_check.isChecked():
            ratio = max(0.05, self._placed_aspect_ratio)
            self._syncing = True
            try:
                if axis == "w":
                    h_in = max(1.0, min(120.0, w_in / ratio))
                    self.fpp_placed_h_spin.set_inches(h_in)
                elif axis == "h":
                    w_in = max(1.0, min(120.0, h_in * ratio))
                    self.fpp_placed_w_spin.set_inches(w_in)
            finally:
                self._syncing = False
        lid, kind, tid = self._placed_target
        self.placed_block_transform_changed.emit(
            lid,
            kind,
            tid,
            self.fpp_placed_x_spin.inches(),
            self.fpp_placed_y_spin.inches(),
            w_in,
            h_in,
            self.fpp_placed_rot_spin.value() % 360.0,
            self.fpp_placed_flip_h_check.isChecked(),
            self.fpp_placed_flip_v_check.isChecked(),
        )

    def _on_fpp_pattern_sugg_changed(self) -> None:
        if self._syncing or self._inspected_fpp_pattern is None:
            return
        self.fpp_pattern_suggested_size_changed.emit(
            self._inspected_fpp_pattern,
            max(1.0, self.fpp_prop_sugg_w_spin.inches()),
            max(1.0, self.fpp_prop_sugg_h_spin.inches()),
        )

    def _emit_placed_reset(self, mode: str) -> None:
        if self._placed_target is None:
            return
        lid, kind, tid = self._placed_target
        effective_mode = mode
        if kind != "cell" and mode == "fit_cell":
            effective_mode = "suggested"
        self.placed_block_reset_requested.emit(lid, kind, tid, effective_mode)

    def _on_block_prop_edit_clicked(self) -> None:
        if self._inspected_block is not None:
            self.block_edit_requested.emit(self._inspected_block)

    def _on_fpp_prop_edit_clicked(self) -> None:
        if self._inspected_fpp_pattern is not None:
            self.fpp_pattern_edit_requested.emit(self._inspected_fpp_pattern)

    def _on_fpp_prop_export_clicked(self) -> None:
        if self._inspected_fpp_pattern is not None:
            self.fpp_pattern_export_pdf_requested.emit(self._inspected_fpp_pattern)
