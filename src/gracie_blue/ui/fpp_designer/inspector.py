from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
)

from gracie_blue.ui.designer_common import (
    DesignerPaletteWidget,
    build_inspector_scroll,
    configure_compact_combo,
    configure_wrapping_label,
)
from gracie_blue.ui.fpp_designer.sections_panel import FPPSectionsPanelWidget
from gracie_blue.ui.properties_panel import CollapsibleSection
from gracie_blue.ui.theme import StudioPalette


class FPPInspectorMixin:
    """Right-hand studio inspector builder for FPPDesignerDialog."""

    def _build_inspector_panel(self, palette: StudioPalette) -> QScrollArea:
        self.inspector_scroll, self.inspector_host, right_layout = build_inspector_scroll(
            palette, min_width=360
        )

        # 1. Pattern Details
        self.details_section = CollapsibleSection("Pattern Details", expanded=True)
        self.details_section.set_dark_mode(self._dark_mode)
        info_form = QFormLayout(self.details_section.body)
        info_form.setContentsMargins(2, 6, 2, 4)
        info_form.setSpacing(6)

        self.name_edit = QLineEdit(self._state.name)
        self.name_edit.setCursorPosition(0)
        self.name_edit.textChanged.connect(self._on_meta_changed)
        dims_row = QHBoxLayout()
        dims_row.setSpacing(6)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 96.0)
        self.width_spin.setDecimals(2)
        self.width_spin.setSuffix('"')
        self.width_spin.setMinimumWidth(0)
        self.width_spin.setMaximumWidth(94)
        self.width_spin.setValue(self._state.width_in)
        self.width_spin.valueChanged.connect(self._on_meta_changed)
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(1.0, 96.0)
        self.height_spin.setDecimals(2)
        self.height_spin.setSuffix('"')
        self.height_spin.setMinimumWidth(0)
        self.height_spin.setMaximumWidth(94)
        self.height_spin.setValue(self._state.height_in)
        self.height_spin.valueChanged.connect(self._on_meta_changed)
        dims_row.addWidget(self.width_spin)
        dims_row.addWidget(QLabel("×"))
        dims_row.addWidget(self.height_spin)
        dims_row.addStretch(1)
        self.notes_edit = QLineEdit(self._state.notes)
        self.notes_edit.setCursorPosition(0)
        self.notes_edit.setPlaceholderText("Optional assembly or seam notes")
        self.notes_edit.textChanged.connect(self._on_meta_changed)
        info_form.addRow("Name:", self.name_edit)
        info_form.addRow("Size:", dims_row)
        info_form.addRow("Notes:", self.notes_edit)
        right_layout.addWidget(self.details_section)

        # 2. Sections & Y-Seam Validator
        self.sections_section = CollapsibleSection("Sections & Y-Seam Validator", expanded=True)
        self.sections_section.set_dark_mode(self._dark_mode)
        sec_layout = QVBoxLayout(self.sections_section.body)
        sec_layout.setContentsMargins(2, 6, 2, 4)
        sec_layout.setSpacing(6)

        sec_row = QHBoxLayout()
        sec_row.setSpacing(6)
        sec_row.addWidget(QLabel("Active:"))
        self.section_combo = QComboBox()
        configure_compact_combo(self.section_combo, min_chars=6)
        self.section_combo.currentIndexChanged.connect(self._on_section_combo_changed)
        sec_row.addWidget(self.section_combo, 1)
        sec_layout.addLayout(sec_row)

        sec_btn_row = QHBoxLayout()
        sec_btn_row.setSpacing(4)
        self.add_section_btn = QPushButton("+ Section")
        self.add_section_btn.setProperty("compact", True)
        self.add_section_btn.setToolTip(
            "Add a new FPP section (unlimited: A–Z, AA, AB…)"
        )
        self.add_section_btn.clicked.connect(self._on_add_section)
        self.auto_number_btn = QPushButton("Auto-Number")
        self.auto_number_btn.setProperty("compact", True)
        self.auto_number_btn.setToolTip(
            "Recompute guaranteed straight-line FPP sewing order (1..N) for every valid section"
        )
        self.auto_number_btn.clicked.connect(self._on_auto_number)
        sec_btn_row.addWidget(self.add_section_btn)
        sec_btn_row.addWidget(self.auto_number_btn)
        sec_btn_row.addStretch(1)
        sec_layout.addLayout(sec_btn_row)

        self.sections_panel = FPPSectionsPanelWidget(self, dark_mode=self._dark_mode)
        self.sections_panel.active_section_changed.connect(
            self._on_panel_active_section_changed
        )
        self.sections_panel.section_visibility_toggled.connect(
            self._on_panel_visibility_toggled
        )
        self.sections_panel.section_lock_toggled.connect(self._on_panel_lock_toggled)
        self.sections_panel.section_solo_toggled.connect(self._on_panel_solo_toggled)
        self.sections_panel.section_renamed.connect(self._on_panel_section_renamed)
        self.sections_panel.sections_reordered.connect(self._on_panel_sections_reordered)
        self.sections_panel.section_added.connect(self._on_add_section)
        self.sections_panel.section_merged.connect(self._on_panel_section_merged)
        self.sections_panel.section_split_islands.connect(self._on_panel_split_islands)
        self.sections_panel.section_deleted.connect(self._on_panel_delete_section)
        self.sections_panel.piece_selected.connect(self.canvas.set_highlighted_piece)
        self.sections_panel.piece_anchor_requested.connect(self._on_panel_set_anchor)
        self.sections_panel.piece_order_swapped.connect(self._on_panel_swap_piece_order)
        self.sections_panel.piece_moved_to_section.connect(
            self._on_panel_move_piece_to_section
        )
        self.sections_panel.auto_number_requested.connect(self._on_auto_number)
        sec_layout.addWidget(self.sections_panel)

        self.validation_label = QLabel()
        configure_wrapping_label(self.validation_label)
        self.validation_label.setStyleSheet("padding: 6px; border-radius: 4px;")
        sec_layout.addWidget(self.validation_label)

        step_row = QHBoxLayout()
        self.step_preview_check = QCheckBox("Step-Through:")
        self.step_preview_check.setToolTip(
            "Walk piece-by-piece inside the active section or step through section assembly"
        )
        self.step_preview_check.toggled.connect(self._sync_step_preview)
        self.step_mode_combo = QComboBox()
        configure_compact_combo(self.step_mode_combo, min_chars=8)
        self.step_mode_combo.addItem("Active Section", "section")
        self.step_mode_combo.addItem("Section Assembly", "assembly")
        self.step_mode_combo.setToolTip(
            "Choose between piece-by-piece order inside a section or straight-seam section joins"
        )
        self.step_mode_combo.currentIndexChanged.connect(self._sync_step_preview)
        self.step_label = QLabel("All")
        configure_wrapping_label(self.step_label)
        self.step_label.setStyleSheet(f"color: {palette.text_secondary};")
        step_row.addWidget(self.step_preview_check)
        step_row.addWidget(self.step_mode_combo, 1)
        sec_layout.addLayout(step_row)
        sec_layout.addWidget(self.step_label)

        self.step_slider = QSlider(Qt.Orientation.Horizontal)
        self.step_slider.setRange(1, 1)
        self.step_slider.setEnabled(False)
        self.step_slider.valueChanged.connect(self._sync_step_preview)
        sec_layout.addWidget(self.step_slider)
        right_layout.addWidget(self.sections_section)

        # 3. Piece Color / Fabric
        self.paint_section = CollapsibleSection("Piece Color / Fabric", expanded=True)
        self.paint_section.set_dark_mode(self._dark_mode)
        paint_layout = QVBoxLayout(self.paint_section.body)
        paint_layout.setContentsMargins(2, 6, 2, 4)
        paint_layout.setSpacing(6)

        paint_form = QFormLayout()
        paint_form.setContentsMargins(0, 0, 0, 0)
        paint_form.setSpacing(6)

        slot_row = QHBoxLayout()
        slot_row.setSpacing(4)
        self.slot_combo = QComboBox()
        configure_compact_combo(self.slot_combo, min_chars=6)
        self.slot_combo.currentIndexChanged.connect(self._on_paint_choice_changed)
        self.add_slot_btn = QPushButton("+ Slot")
        self.add_slot_btn.setProperty("compact", True)
        self.add_slot_btn.setToolTip("Add another FPP color/fabric slot (7, 8, 9…)")
        self.add_slot_btn.clicked.connect(self._on_add_slot)
        slot_row.addWidget(self.slot_combo, 1)
        slot_row.addWidget(self.add_slot_btn)

        self.active_fabric_btn = QPushButton("Choose Fabric / Color…")
        self.active_fabric_btn.setMinimumWidth(0)
        self.active_fabric_btn.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.active_fabric_btn.setIconSize(QSize(18, 18))
        self.active_fabric_btn.setStyleSheet("text-align: left; padding: 3px 6px;")
        self.active_fabric_btn.setToolTip(
            "Browse all Library Fabrics (with search & swatch grid) or pick an ideal Sketch Color"
        )
        self.active_fabric_btn.clicked.connect(self.pick_active_fabric_or_color)

        paint_form.addRow("Color Slot:", slot_row)
        paint_form.addRow("Fill:", self.active_fabric_btn)
        paint_layout.addLayout(paint_form)

        fpp_paint_btns = QHBoxLayout()
        fpp_paint_btns.setSpacing(4)
        self.match_closest_fpp_btn = QPushButton("Find Closest Fabric…")
        self.match_closest_fpp_btn.setProperty("compact", True)
        self.match_closest_fpp_btn.setToolTip(
            "Find the closest real library or stash fabric for the active slot or sketch color"
        )
        self.match_closest_fpp_btn.setEnabled(bool(self._fabrics))
        self.match_closest_fpp_btn.clicked.connect(self._on_match_closest_fpp_fabric)
        self.clear_fabric_override_btn = QPushButton("Use Slot")
        self.clear_fabric_override_btn.setProperty("compact", True)
        self.clear_fabric_override_btn.setToolTip(
            "Paint pieces using only the slot number without a fixed fabric name override"
        )
        self.clear_fabric_override_btn.clicked.connect(self._on_clear_fabric_override)
        fpp_paint_btns.addWidget(self.match_closest_fpp_btn, 1)
        fpp_paint_btns.addWidget(self.clear_fabric_override_btn)
        paint_layout.addLayout(fpp_paint_btns)

        self.palette_widget = DesignerPaletteWidget(dark_mode=self._dark_mode, parent=self)
        self.palette_widget.slot_selected.connect(self._select_slot_chip)
        self.palette_widget.pick_slot_fabric_requested.connect(self.pick_slot_fabric)
        self.palette_widget.paint_any_fabric_requested.connect(self.paint_with_any_fabric)
        self.palette_widget.add_role_requested.connect(lambda: self.add_color_slot())
        self.palette_widget.rename_role_requested.connect(self.rename_color_slot)
        self.palette_widget.match_closest_requested.connect(self._on_match_slot_fabric)
        self.palette_widget.merge_slot_requested.connect(self.merge_color_slot)
        self.palette_widget.reduce_slots_requested.connect(self.reduce_color_slots)
        self.palette_widget.reset_slots_requested.connect(self._on_reset_slots)
        paint_layout.addWidget(self.palette_widget)
        right_layout.addWidget(self.paint_section)

        # 4. Reference Tracing Photo (collapsed until used; auto-expands when loaded!)
        self.ref_section = CollapsibleSection("Reference Tracing Photo", expanded=False)
        self.ref_section.set_dark_mode(self._dark_mode)
        ref_layout = QVBoxLayout(self.ref_section.body)
        ref_layout.setContentsMargins(2, 6, 2, 4)
        ref_layout.setSpacing(6)

        ref_btns = QHBoxLayout()
        ref_btns.setSpacing(4)
        self.load_ref_btn = QPushButton("Load Photo…")
        self.load_ref_btn.setToolTip(
            "Load an unmodified photo to move, scale, and rotate before cropping to the FPP frame"
        )
        self.load_ref_btn.clicked.connect(self._on_load_ref_photo)
        self.set_crop_ref_btn = QPushButton("Set && Crop Photo")
        self.set_crop_ref_btn.setEnabled(False)
        self.set_crop_ref_btn.setToolTip(
            "Lock the photo position and crop it cleanly to the FPP pattern boundary"
        )
        self.set_crop_ref_btn.clicked.connect(self._on_toggle_set_crop_ref)
        self.clear_ref_btn = QPushButton("Clear")
        self.clear_ref_btn.setProperty("compact", True)
        self.clear_ref_btn.setEnabled(False)
        self.clear_ref_btn.clicked.connect(self._on_clear_ref_photo)
        ref_btns.addWidget(self.load_ref_btn, 1)
        ref_btns.addWidget(self.clear_ref_btn)
        ref_layout.addLayout(ref_btns)

        ref_crop_row = QHBoxLayout()
        ref_crop_row.setSpacing(4)
        ref_crop_row.addWidget(self.set_crop_ref_btn, 1)
        ref_layout.addLayout(ref_crop_row)

        self._syncing_ref_ui = False
        self.ref_scale_spin = QDoubleSpinBox()
        self.ref_scale_spin.setRange(5.0, 600.0)
        self.ref_scale_spin.setDecimals(0)
        self.ref_scale_spin.setSingleStep(10.0)
        self.ref_scale_spin.setSuffix("%")
        self.ref_scale_spin.setMinimumWidth(0)
        self.ref_scale_spin.setValue(100.0)
        self.ref_scale_spin.setToolTip("Reference photo scale (100% = unmodified native size)")
        self.ref_scale_spin.valueChanged.connect(self._on_ref_spin_changed)

        self.ref_rot_spin = QDoubleSpinBox()
        self.ref_rot_spin.setRange(-180.0, 180.0)
        self.ref_rot_spin.setDecimals(1)
        self.ref_rot_spin.setSingleStep(5.0)
        self.ref_rot_spin.setSuffix("°")
        self.ref_rot_spin.setMinimumWidth(0)
        self.ref_rot_spin.setValue(0.0)
        self.ref_rot_spin.setToolTip("Rotate reference photo to straighten before cropping")
        self.ref_rot_spin.valueChanged.connect(self._on_ref_spin_changed)

        self.ref_fit_btn = QPushButton("Fit")
        self.ref_fit_btn.setProperty("compact", True)
        self.ref_fit_btn.setToolTip("Proportionally fit photo inside FPP frame (no distortion)")
        self.ref_fit_btn.clicked.connect(self.canvas.fit_reference_photo_to_canvas)
        self.ref_reset_btn = QPushButton("100%")
        self.ref_reset_btn.setProperty("compact", True)
        self.ref_reset_btn.setToolTip("Reset to unmodified 100% scale, centered, 0° rotation")
        self.ref_reset_btn.clicked.connect(self.canvas.reset_reference_photo_transform)

        ref_scale_row = QHBoxLayout()
        ref_scale_row.setSpacing(4)
        ref_scale_row.addWidget(QLabel("Scale:"))
        ref_scale_row.addWidget(self.ref_scale_spin, 1)
        ref_scale_row.addWidget(self.ref_fit_btn)
        ref_scale_row.addWidget(self.ref_reset_btn)
        ref_layout.addLayout(ref_scale_row)

        ref_rot_row = QHBoxLayout()
        ref_rot_row.setSpacing(4)
        ref_rot_row.addWidget(QLabel("Rot:"))
        ref_rot_row.addWidget(self.ref_rot_spin, 1)
        ref_layout.addLayout(ref_rot_row)

        ref_toggle_row = QHBoxLayout()
        ref_toggle_row.setSpacing(8)
        self.ref_visible_check = QCheckBox("Show Photo (H)")
        self.ref_visible_check.setChecked(True)
        self.ref_visible_check.setEnabled(False)
        self.ref_visible_check.setToolTip("Temporarily hide or show reference photo (Shortcut H)")
        self.ref_visible_check.toggled.connect(self._on_ref_visible_toggled)
        self.ref_flip_h_check = QCheckBox("Flip H")
        self.ref_flip_h_check.toggled.connect(self._on_ref_flip_toggled)
        ref_toggle_row.addWidget(self.ref_flip_h_check)
        ref_toggle_row.addWidget(self.ref_visible_check)
        ref_toggle_row.addStretch(1)
        ref_layout.addLayout(ref_toggle_row)

        ref_opt_row = QHBoxLayout()
        self.ref_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.ref_opacity_slider.setRange(10, 95)
        self.ref_opacity_slider.setValue(50)
        self.ref_opacity_slider.setToolTip("Reference photo opacity")
        self.ref_opacity_slider.valueChanged.connect(self._on_ref_opacity_changed)
        ref_opt_row.addWidget(QLabel("Opacity:"))
        ref_opt_row.addWidget(self.ref_opacity_slider, 1)
        ref_layout.addLayout(ref_opt_row)
        right_layout.addWidget(self.ref_section)

        # 5. Start From Existing Block (collapsed by default; hidden if no library blocks)
        self.template_section = CollapsibleSection("Start From Block", expanded=False)
        self.template_section.set_dark_mode(self._dark_mode)
        tmpl_layout = QVBoxLayout(self.template_section.body)
        tmpl_layout.setContentsMargins(2, 6, 2, 4)
        tmpl_layout.setSpacing(6)
        self.import_block_combo = QComboBox()
        configure_compact_combo(self.import_block_combo, min_chars=10)
        self.import_block_combo.addItem("Choose a quilt block…", None)
        for blk in self._blocks:
            self.import_block_combo.addItem(blk.name, blk)
        self.import_block_combo.currentIndexChanged.connect(self._on_start_from_block)
        tmpl_layout.addWidget(self.import_block_combo)
        if not self._blocks:
            self.template_section.setVisible(False)
        right_layout.addWidget(self.template_section)
        right_layout.addStretch(1)

        self.inspector_scroll.setWidget(self.inspector_host)
        return self.inspector_scroll
