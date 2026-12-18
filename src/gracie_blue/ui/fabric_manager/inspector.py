from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import FABRIC_TYPES, Fabric
from gracie_blue.operations.color_harmony import find_closest_fabrics
from gracie_blue.ui.designer_common import configure_compact_combo, configure_wrapping_label
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.swatch_importer.widgets import (
    SwatchLightboxDialog,
    SwatchTilePreviewWidget,
)
from gracie_blue.ui.textures import color_to_grayscale
from gracie_blue.ui.theme import StudioPalette


class FabricInspectorMixin:
    """Right-hand studio inspector for single-fabric editing and multi-select batch ops."""

    def _build_inspector_panel(self, palette: StudioPalette) -> QWidget:
        panel = QWidget()
        panel.setObjectName("FabricInspectorPanel")
        panel.setMinimumWidth(360)
        panel.setStyleSheet(
            f"#FabricInspectorPanel {{ background-color: {palette.surface_bg}; "
            f"border-left: 1px solid {palette.border}; }}"
        )
        right_layout = QVBoxLayout(panel)
        right_layout.setContentsMargins(10, 8, 10, 10)
        right_layout.setSpacing(8)

        self._palette = palette
        self._inspector_host = panel
        self._current_preview_color_img: Image.Image | None = None

        self.inspector_stack = QStackedWidget()
        self.inspector_stack.addWidget(self._build_empty_inspector_page(palette))
        self.inspector_stack.addWidget(self._build_single_inspector_page(palette))
        self.inspector_stack.addWidget(self._build_batch_inspector_page(palette))
        right_layout.addWidget(self.inspector_stack, 1)
        return panel

    def _build_empty_inspector_page(self, palette: StudioPalette) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addStretch(1)
        lbl = QLabel(
            "Select a fabric to inspect, calibrate, edit tags, or manage stash.\n\n"
            "Hold Ctrl or Shift to multi-select fabrics for batch editing, "
            "comparison, merging, or deletion."
        )
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(f"color: {palette.text_secondary}; padding: 16px;")
        layout.addWidget(lbl)
        layout.addStretch(1)
        return page

    def _build_single_inspector_page(self, palette: StudioPalette) -> QWidget:
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)

        self.preview_splitter = QSplitter(Qt.Orientation.Vertical)
        self.preview_splitter.setChildrenCollapsible(False)

        # ---- Top Resizable Full-Width Swatch Preview Card ----
        preview_card = QWidget()
        prev_layout = QVBoxLayout(preview_card)
        prev_layout.setContentsMargins(0, 0, 0, 4)
        prev_layout.setSpacing(5)

        self.preview_widget = SwatchTilePreviewWidget(preview_card)
        self.preview_widget.setMinimumHeight(140)
        self.preview_widget.double_clicked.connect(self._on_open_preview_lightbox)
        prev_layout.addWidget(self.preview_widget, 1)

        # Row 1: Compact view / zoom / lightbox media strip
        media_row = QHBoxLayout()
        media_row.setSpacing(4)
        self.repeat_toggle_btn = QPushButton("3×3")
        self.repeat_toggle_btn.setProperty("compact", True)
        self.repeat_toggle_btn.setCheckable(True)
        self.repeat_toggle_btn.setChecked(True)
        self.repeat_toggle_btn.setToolTip("Toggle between 3×3 tiled repeat and 1× single swatch")
        self.repeat_toggle_btn.toggled.connect(self._on_preview_repeat_toggled)

        self.preview_seams_btn = QPushButton("Seams")
        self.preview_seams_btn.setProperty("compact", True)
        self.preview_seams_btn.setCheckable(True)
        self.preview_seams_btn.setChecked(True)
        self.preview_seams_btn.setToolTip("Show or hide dotted tile repeat seam guides")
        self.preview_seams_btn.toggled.connect(self.preview_widget.set_show_seams)

        self.preview_gray_btn = QPushButton("Gray")
        self.preview_gray_btn.setProperty("compact", True)
        self.preview_gray_btn.setCheckable(True)
        self.preview_gray_btn.setToolTip("Preview tonal value in grayscale")
        self.preview_gray_btn.toggled.connect(lambda _c: self._refresh_swatch_preview_only())

        self.btn_preview_zoom_out = QPushButton("−")
        self.btn_preview_zoom_out.setProperty("compact", True)
        self.btn_preview_zoom_out.setFixedWidth(26)
        self.btn_preview_zoom_out.setToolTip(
            "Zoom out swatch preview (or scroll down over preview)"
        )
        self.btn_preview_zoom_out.clicked.connect(self.preview_widget.zoom_out)
        self.btn_preview_zoom_reset = QPushButton("100%")
        self.btn_preview_zoom_reset.setProperty("compact", True)
        self.btn_preview_zoom_reset.setMinimumWidth(54)
        self.btn_preview_zoom_reset.setToolTip("Reset swatch preview zoom and pan to 100%")
        self.btn_preview_zoom_reset.clicked.connect(self.preview_widget.reset_zoom)
        self.btn_preview_zoom_in = QPushButton("+")
        self.btn_preview_zoom_in.setProperty("compact", True)
        self.btn_preview_zoom_in.setFixedWidth(26)
        self.btn_preview_zoom_in.setToolTip("Zoom in swatch preview (or scroll up over preview)")
        self.btn_preview_zoom_in.clicked.connect(self.preview_widget.zoom_in)
        self.preview_widget.zoom_changed.connect(
            lambda pct: self.btn_preview_zoom_reset.setText(f"{pct}%")
        )

        self.btn_preview_lightbox = QPushButton("⤢")
        self.btn_preview_lightbox.setProperty("compact", True)
        self.btn_preview_lightbox.setFixedWidth(26)
        self.btn_preview_lightbox.setToolTip(
            "Open large Lightbox swatch audition (or double-click preview)"
        )
        self.btn_preview_lightbox.clicked.connect(self._on_open_preview_lightbox)

        media_row.addWidget(self.repeat_toggle_btn)
        media_row.addWidget(self.preview_seams_btn)
        media_row.addWidget(self.preview_gray_btn)
        media_row.addStretch(1)
        media_row.addWidget(self.btn_preview_zoom_out)
        media_row.addWidget(self.btn_preview_zoom_reset)
        media_row.addWidget(self.btn_preview_zoom_in)
        media_row.addWidget(self.btn_preview_lightbox)
        prev_layout.addLayout(media_row)

        # Row 2: Swatch edit actions
        action_row = QHBoxLayout()
        action_row.setSpacing(4)
        self.btn_calibrate_image = QPushButton("Crop && Scale…")
        self.btn_calibrate_image.setProperty("compact", True)
        self.btn_calibrate_image.setToolTip(
            "Crop fabric swatch image, auto-detect a ruler to scale & crop it out, "
            "or manually set swatch scale"
        )
        self.btn_calibrate_image.clicked.connect(self._on_calibrate_current_image)

        self.btn_pick_color = QPushButton("Pick Color…")
        self.btn_pick_color.setProperty("compact", True)
        self.btn_pick_color.clicked.connect(self._on_pick_solid_color)

        action_row.addWidget(self.btn_calibrate_image)
        action_row.addWidget(self.btn_pick_color)
        action_row.addStretch(1)
        prev_layout.addLayout(action_row)

        self.telemetry_label = QLabel("")
        configure_wrapping_label(self.telemetry_label)
        self.telemetry_label.setProperty("role", "muted")
        self.telemetry_label.setStyleSheet(f"color: {palette.text_secondary}; font-size: 11px;")
        prev_layout.addWidget(self.telemetry_label)

        # ---- Bottom Scrollable Details, Stash & Color Intelligence ----
        self.details_scroll = QScrollArea()
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        details_host = QWidget()
        layout = QVBoxLayout(details_host)
        layout.setContentsMargins(0, 4, 2, 0)
        layout.setSpacing(8)

        # ---- Details Form ----
        details_group = QGroupBox("Fabric Details")
        form = QFormLayout(details_group)
        form.setSpacing(5)

        self.edit_name = QLineEdit()
        self.edit_name.textEdited.connect(self._mark_inspector_dirty)

        self.edit_manufacturer = QComboBox()
        configure_compact_combo(self.edit_manufacturer, min_chars=8)
        self.edit_manufacturer.setEditable(True)
        self.edit_manufacturer.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.edit_manufacturer.editTextChanged.connect(self._mark_inspector_dirty)

        self.edit_collection = QComboBox()
        configure_compact_combo(self.edit_collection, min_chars=8)
        self.edit_collection.setEditable(True)
        self.edit_collection.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.edit_collection.editTextChanged.connect(self._mark_inspector_dirty)

        self.edit_type = QComboBox()
        configure_compact_combo(self.edit_type, min_chars=8)
        for ftype in FABRIC_TYPES:
            self.edit_type.addItem(ftype.capitalize(), ftype)
        self.edit_type.currentIndexChanged.connect(self._mark_inspector_dirty)

        self.edit_hex = QLineEdit()
        self.edit_hex.setMaxLength(7)
        self.edit_hex.textEdited.connect(self._on_hex_edited)

        wof_host = QWidget()
        wof_col = QVBoxLayout(wof_host)
        wof_col.setContentsMargins(0, 0, 0, 0)
        wof_col.setSpacing(4)
        self.edit_width_spin = QDoubleSpinBox()
        self.edit_width_spin.setRange(12.0, 120.0)
        self.edit_width_spin.setDecimals(1)
        self.edit_width_spin.setSuffix('" WOF')
        self.edit_width_spin.setMinimumWidth(0)
        self.edit_width_spin.valueChanged.connect(self._mark_inspector_dirty)
        wof_col.addWidget(self.edit_width_spin)
        wof_presets = QHBoxLayout()
        wof_presets.setSpacing(4)
        for preset in (42, 44, 108):
            pbtn = QPushButton(f'{preset}"')
            pbtn.setProperty("compact", True)
            pbtn.setMinimumWidth(34)
            pbtn.setToolTip(f'Set WOF to {preset}"')
            pbtn.clicked.connect(
                lambda _c=False, v=float(preset): self.edit_width_spin.setValue(v)
            )
            wof_presets.addWidget(pbtn, 1)
        wof_col.addLayout(wof_presets)

        self.edit_scale_spin = QDoubleSpinBox()
        self.edit_scale_spin.setRange(0.25, 48.0)
        self.edit_scale_spin.setDecimals(2)
        self.edit_scale_spin.setSingleStep(0.5)
        self.edit_scale_spin.setSuffix('"')
        self.edit_scale_spin.setMinimumWidth(0)
        self.edit_scale_spin.valueChanged.connect(self._on_scale_spin_preview_changed)

        self.edit_favorite_check = QCheckBox("Favorite fabric (★)")
        self.edit_favorite_check.toggled.connect(self._mark_inspector_dirty)

        self.edit_tags = QLineEdit()
        self.edit_tags.setPlaceholderText("blue, neutral, floral")
        self.edit_tags.textEdited.connect(self._mark_inspector_dirty)

        self.quick_tag_combo = QComboBox()
        configure_compact_combo(self.quick_tag_combo, min_chars=8)
        self.quick_tag_combo.setToolTip("Append an existing library tag")
        self.btn_append_tag = QPushButton("+ Tag")
        self.btn_append_tag.setProperty("compact", True)
        self.btn_append_tag.clicked.connect(self._on_append_quick_tag)
        tag_host = QWidget()
        tag_col = QVBoxLayout(tag_host)
        tag_col.setContentsMargins(0, 0, 0, 0)
        tag_col.setSpacing(4)
        tag_col.addWidget(self.edit_tags)
        tag_row = QHBoxLayout()
        tag_row.setSpacing(4)
        tag_row.addWidget(self.quick_tag_combo, 1)
        tag_row.addWidget(self.btn_append_tag)
        tag_col.addLayout(tag_row)

        self.edit_notes = QPlainTextEdit()
        self.edit_notes.setFixedHeight(54)
        self.edit_notes.setPlaceholderText("SKU, dye lot, designer, project notes…")
        self.edit_notes.textChanged.connect(self._mark_inspector_dirty)

        form.addRow("Name:", self.edit_name)
        form.addRow("Brand:", self.edit_manufacturer)
        form.addRow("Collection:", self.edit_collection)
        form.addRow("Type:", self.edit_type)
        form.addRow("Color Hex:", self.edit_hex)
        form.addRow("Width:", wof_host)
        form.addRow("Tile Scale:", self.edit_scale_spin)
        form.addRow("", self.edit_favorite_check)
        form.addRow("Tags:", tag_host)
        form.addRow("Notes:", self.edit_notes)
        layout.addWidget(details_group)

        # ---- Quick Stash Card ----
        stash_group = QGroupBox("Personal Stash")
        stash_layout = QVBoxLayout(stash_group)
        stash_layout.setSpacing(5)
        self.single_stash_summary = QLabel("No cuts in stash")
        configure_wrapping_label(self.single_stash_summary)
        self.single_stash_list = QListWidget()
        self.single_stash_list.setMaximumHeight(74)
        stash_add_row = QHBoxLayout()
        stash_add_row.setSpacing(4)
        stash_manage_row = QHBoxLayout()
        stash_manage_row.setSpacing(4)
        self.btn_quick_fq = QPushButton("+ FQ")
        self.btn_quick_fq.clicked.connect(
            lambda: self._on_quick_stash_add_current("fat_quarter", 22.0, 18.0)
        )
        self.btn_quick_half = QPushButton("+ ½ yd")
        self.btn_quick_half.clicked.connect(
            lambda: self._on_quick_stash_add_current(
                "half_yard", self.edit_width_spin.value(), 18.0
            )
        )
        self.btn_quick_1yd = QPushButton("+ 1 yd")
        self.btn_quick_1yd.clicked.connect(
            lambda: self._on_quick_stash_add_current("yardage", self.edit_width_spin.value(), 36.0)
        )
        self.btn_remove_stash_cut = QPushButton("Remove Cut")
        self.btn_remove_stash_cut.clicked.connect(self._on_remove_selected_stash_item)
        self.btn_open_stash_mgr = QPushButton("Stash…")
        self.btn_open_stash_mgr.clicked.connect(self._on_open_full_stash)
        for b in (
            self.btn_quick_fq,
            self.btn_quick_half,
            self.btn_quick_1yd,
            self.btn_remove_stash_cut,
            self.btn_open_stash_mgr,
        ):
            b.setProperty("compact", True)
        stash_add_row.addWidget(self.btn_quick_fq, 1)
        stash_add_row.addWidget(self.btn_quick_half, 1)
        stash_add_row.addWidget(self.btn_quick_1yd, 1)
        stash_manage_row.addWidget(self.btn_remove_stash_cut, 1)
        stash_manage_row.addWidget(self.btn_open_stash_mgr, 1)
        stash_layout.addWidget(self.single_stash_summary)
        stash_layout.addWidget(self.single_stash_list)
        stash_layout.addLayout(stash_add_row)
        stash_layout.addLayout(stash_manage_row)
        layout.addWidget(stash_group)

        # ---- Color Intelligence & Actions ----
        intel_group = QGroupBox("Color Intelligence && Actions")
        intel_layout = QVBoxLayout(intel_group)
        intel_layout.setSpacing(5)

        pin_grid = QGridLayout()
        pin_grid.setSpacing(4)
        self.btn_pin_compare = QPushButton("Pin to Compare")
        self.btn_pin_compare.setProperty("compact", True)
        self.btn_pin_compare.setCheckable(True)
        self.btn_pin_compare.clicked.connect(self._on_toggle_pin_compare)
        self.btn_extract_palette = QPushButton("Extract Palette…")
        self.btn_extract_palette.setProperty("compact", True)
        self.btn_extract_palette.clicked.connect(self._on_extract_hero_palette)
        self.btn_duplicate_one = QPushButton("Duplicate")
        self.btn_duplicate_one.setProperty("compact", True)
        self.btn_duplicate_one.clicked.connect(self._on_duplicate_selected)
        self.btn_delete_one = QPushButton("Delete…")
        self.btn_delete_one.setProperty("compact", True)
        self.btn_delete_one.setProperty("danger", True)
        self.btn_delete_one.clicked.connect(self._on_delete_selected)
        pin_grid.addWidget(self.btn_pin_compare, 0, 0)
        pin_grid.addWidget(self.btn_extract_palette, 0, 1)
        pin_grid.addWidget(self.btn_duplicate_one, 1, 0)
        pin_grid.addWidget(self.btn_delete_one, 1, 1)
        intel_layout.addLayout(pin_grid)

        closest_hdr = QLabel("Closest Library Fabrics (click to inspect, double-click to pin):")
        configure_wrapping_label(closest_hdr)
        intel_layout.addWidget(closest_hdr)
        self.closest_list = QListWidget()
        self.closest_list.setMaximumHeight(112)
        self.closest_list.itemClicked.connect(self._on_closest_item_clicked)
        self.closest_list.itemDoubleClicked.connect(self._on_closest_item_double_clicked)
        intel_layout.addWidget(self.closest_list)
        layout.addWidget(intel_group)
        layout.addStretch(1)
        self.details_scroll.setWidget(details_host)

        self.preview_splitter.addWidget(preview_card)
        self.preview_splitter.addWidget(self.details_scroll)
        self.preview_splitter.setStretchFactor(0, 1)
        self.preview_splitter.setStretchFactor(1, 1)
        self.preview_splitter.setSizes([250, 420])
        page_layout.addWidget(self.preview_splitter, 1)
        return page

    def _build_batch_inspector_page(self, palette: StudioPalette) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(8)

        self.batch_header_label = QLabel("0 Fabrics Selected")
        self.batch_header_label.setStyleSheet("font-weight: 600; font-size: 13px;")
        layout.addWidget(self.batch_header_label)

        strip_host = QWidget()
        self.batch_strip_layout = QHBoxLayout(strip_host)
        self.batch_strip_layout.setContentsMargins(2, 2, 2, 2)
        self.batch_strip_layout.setSpacing(4)
        layout.addWidget(strip_host)

        batch_group = QGroupBox("Batch Edit Metadata && Tags")
        bform = QFormLayout(batch_group)
        bform.setSpacing(5)

        self.chk_batch_mfr = QCheckBox("Brand:")
        self.batch_mfr_edit = QLineEdit()
        self.batch_mfr_edit.setPlaceholderText("Set manufacturer (blank clears)")
        bform.addRow(self.chk_batch_mfr, self.batch_mfr_edit)

        self.chk_batch_coll = QCheckBox("Collection:")
        self.batch_coll_edit = QLineEdit()
        self.batch_coll_edit.setPlaceholderText("Set collection (blank clears)")
        bform.addRow(self.chk_batch_coll, self.batch_coll_edit)

        self.chk_batch_type = QCheckBox("Type:")
        self.batch_type_combo = QComboBox()
        for ftype in FABRIC_TYPES:
            self.batch_type_combo.addItem(ftype.capitalize(), ftype)
        bform.addRow(self.chk_batch_type, self.batch_type_combo)

        self.chk_batch_wof = QCheckBox("WOF:")
        self.batch_wof_spin = QDoubleSpinBox()
        self.batch_wof_spin.setRange(12.0, 120.0)
        self.batch_wof_spin.setValue(42.0)
        self.batch_wof_spin.setSuffix('"')
        bform.addRow(self.chk_batch_wof, self.batch_wof_spin)

        self.chk_batch_scale = QCheckBox("Repeat:")
        self.batch_scale_spin = QDoubleSpinBox()
        self.batch_scale_spin.setRange(0.25, 48.0)
        self.batch_scale_spin.setValue(4.0)
        self.batch_scale_spin.setSuffix('"')
        bform.addRow(self.chk_batch_scale, self.batch_scale_spin)

        self.chk_batch_fav = QCheckBox("Favorite:")
        self.batch_fav_combo = QComboBox()
        self.batch_fav_combo.addItem("Mark as ★ Favorite", True)
        self.batch_fav_combo.addItem("Unmark Favorite", False)
        bform.addRow(self.chk_batch_fav, self.batch_fav_combo)

        self.chk_batch_add_tags = QCheckBox("Add Tags:")
        self.batch_add_tags_edit = QLineEdit()
        self.batch_add_tags_edit.setPlaceholderText("tag1, tag2")
        bform.addRow(self.chk_batch_add_tags, self.batch_add_tags_edit)

        self.chk_batch_rem_tags = QCheckBox("Remove Tags:")
        self.batch_rem_tags_edit = QLineEdit()
        self.batch_rem_tags_edit.setPlaceholderText("old-tag")
        bform.addRow(self.chk_batch_rem_tags, self.batch_rem_tags_edit)

        self.btn_apply_batch = QPushButton("Apply Batch Edits")
        self.btn_apply_batch.clicked.connect(self._on_apply_batch_edits)
        bform.addRow("", self.btn_apply_batch)
        layout.addWidget(batch_group)

        actions_group = QGroupBox("Batch Actions")
        act_layout = QVBoxLayout(actions_group)
        act_layout.setSpacing(6)
        self.btn_batch_compare = QPushButton("Compare && Audition Selected")
        self.btn_batch_compare.clicked.connect(self._on_compare_selected)
        self.btn_batch_merge = QPushButton("Merge Selected into One…")
        self.btn_batch_merge.clicked.connect(self._on_merge_selected)
        self.btn_batch_export = QPushButton("Export Selected (CSV / JSON)…")
        self.btn_batch_export.clicked.connect(self._on_export_selected)
        self.btn_batch_delete = QPushButton("Delete Selected Fabrics…")
        self.btn_batch_delete.setProperty("danger", True)
        self.btn_batch_delete.clicked.connect(self._on_delete_selected)
        for btn in (
            self.btn_batch_compare,
            self.btn_batch_merge,
            self.btn_batch_export,
            self.btn_batch_delete,
        ):
            act_layout.addWidget(btn)
        layout.addWidget(actions_group)
        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    # ------------------------------------------------------------------
    # Inspector population helpers
    # ------------------------------------------------------------------

    def _populate_inspector(self, selected: list[Fabric]) -> None:
        self._loading_inspector = True
        try:
            if not selected:
                self._current_fabric = None
                self._inspector_dirty = False
                self.inspector_stack.setCurrentIndex(0)
                self._sync_footer_action_buttons()
                return

            if len(selected) > 1:
                self._current_fabric = None
                self._inspector_dirty = False
                self.inspector_stack.setCurrentIndex(2)
                self._populate_batch_inspector(selected)
                self._sync_footer_action_buttons()
                return

            fab = selected[0]
            self._current_fabric = fab
            self._inspector_dirty = False
            self.inspector_stack.setCurrentIndex(1)

            self.edit_name.setText(fab.name)
            self._refresh_inspector_autocomplete_combos(fab)
            t_idx = self.edit_type.findData(fab.fabric_type)
            self.edit_type.setCurrentIndex(t_idx if t_idx >= 0 else 0)
            self.edit_hex.setText(fab.color_hex.upper())
            self.edit_width_spin.setValue(
                max(
                    self.edit_width_spin.minimum(),
                    min(self.edit_width_spin.maximum(), fab.width_in),
                )
            )
            self.edit_scale_spin.setValue(
                max(
                    self.edit_scale_spin.minimum(),
                    min(self.edit_scale_spin.maximum(), fab.swatch_scale_in),
                )
            )
            self.edit_favorite_check.setChecked(bool(fab.is_favorite))
            self.edit_tags.setText(", ".join(fab.tags))
            self.edit_notes.setPlainText(fab.notes or "")

            self._refresh_swatch_preview_only()
            self._refresh_single_stash_card(fab)
            self._refresh_closest_list(fab)

            fid = fab.source_library_id
            pinned = fid is not None and fid in self._pinned_ids
            self.btn_pin_compare.setChecked(pinned)
            self.btn_pin_compare.setText("Pinned in Compare ✓" if pinned else "Pin to Compare")
            self._sync_footer_action_buttons()
        finally:
            self._loading_inspector = False

    def _refresh_inspector_autocomplete_combos(self, fab: Fabric) -> None:
        mfrs = self._repo.list_manufacturers()
        colls = self._repo.list_collections()
        tags = self._repo.list_tags()

        self.edit_manufacturer.clear()
        self.edit_manufacturer.addItems(mfrs)
        self.edit_manufacturer.setCurrentText(fab.manufacturer or "")

        self.edit_collection.clear()
        self.edit_collection.addItems(colls)
        self.edit_collection.setCurrentText(fab.collection or "")

        self.quick_tag_combo.clear()
        self.quick_tag_combo.addItem("Pick tag…", "")
        for t in tags:
            self.quick_tag_combo.addItem(f"#{t}", t)

    def _refresh_swatch_preview_only(self) -> None:
        fab = self._current_fabric
        if fab is None:
            return
        hex_str = self.edit_hex.text().strip().upper() or fab.color_hex
        grayscale = self.preview_gray_btn.isChecked()
        color_img: Image.Image | None = None
        if fab.image_path and Path(fab.image_path).is_file():
            try:
                with Image.open(fab.image_path) as im:
                    color_img = im.convert("RGB")
            except Exception:
                color_img = None
        self._current_preview_color_img = color_img
        pil_img = (
            ImageOps.grayscale(color_img).convert("RGB")
            if (color_img is not None and grayscale)
            else color_img
        )

        disp_hex = hex_str
        if pil_img is None and grayscale:
            qc = QColor(hex_str)
            if qc.isValid():
                disp_hex = color_to_grayscale(qc).name().upper()
        self.preview_widget.set_swatch_scale_in(self._effective_swatch_scale_in(fab))
        self.preview_widget.set_tile_image(pil_img, solid_hex=disp_hex)

        val = float(fab.color_value if fab.color_value is not None else 50.0)
        band = "Dark" if val < 35.0 else ("Light" if val >= 70.0 else "Medium")
        hue = float(fab.color_hue if fab.color_hue is not None else 0.0)
        in_quilt = (
            fab.source_library_id is not None and fab.source_library_id in self._doc_fabric_lib_ids
        )
        quilt_txt = " · Used in open quilt" if in_quilt else ""
        src_txt = "Image Swatch" if fab.image_path else "Solid Color"
        self.telemetry_label.setText(
            f"{hex_str} · Hue {hue:.0f}° · Value {val:.0f}% ({band}) · {src_txt}{quilt_txt}"
        )

    def _refresh_single_stash_card(self, fab: Fabric) -> None:
        self.single_stash_list.clear()
        if fab.source_library_id is None:
            self.single_stash_summary.setText("Unsaved fabric")
            return
        items = self._repo.list_stash_items(fabric_id=fab.source_library_id)
        total_yds = self._stash_yards.get(fab.source_library_id, 0.0)
        if not items:
            self.single_stash_summary.setText("Not currently in personal stash")
        else:
            self.single_stash_summary.setText(
                f"Owned: {total_yds:.2f} eq. yd across {len(items)} entry(s)"
            )
            for si in items:
                li = QListWidgetItem(si.display_summary())
                li.setData(Qt.ItemDataRole.UserRole, si.id)
                self.single_stash_list.addItem(li)

    def _refresh_closest_list(self, fab: Fabric) -> None:
        self.closest_list.clear()
        matches = find_closest_fabrics(
            fab.color_hex,
            self._all_fabrics,
            limit=6,
            stash_ids=set(self._stash_yards.keys()),
            exclude_name=fab.name,
        )
        for m in matches[:5]:
            stash_s = " [Stash]" if m.in_stash else ""
            item = QListWidgetItem(
                render_fabric_icon(m.fabric, size=20),
                f"{m.fabric.name}  (ΔE {m.delta_e:.1f} · {m.match_label}){stash_s}",
            )
            item.setData(Qt.ItemDataRole.UserRole, m.fabric.source_library_id)
            self.closest_list.addItem(item)

    def _populate_batch_inspector(self, selected: list[Fabric]) -> None:
        self.batch_header_label.setText(f"{len(selected)} Fabrics Selected")
        self.btn_apply_batch.setText(f"Apply Batch Edits to {len(selected)} Fabrics")
        self.btn_batch_delete.setText(f"Delete {len(selected)} Selected Fabrics…")
        while self.batch_strip_layout.count():
            child = self.batch_strip_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.deleteLater()
        for fab in selected[:10]:
            lbl = QLabel()
            lbl.setPixmap(render_fabric_icon(fab, size=24).pixmap(24, 24))
            lbl.setToolTip(fab.name)
            self.batch_strip_layout.addWidget(lbl)
        if len(selected) > 10:
            more = QLabel(f"+{len(selected) - 10}")
            self.batch_strip_layout.addWidget(more)
        self.batch_strip_layout.addStretch(1)

    def _on_preview_repeat_toggled(self, checked: bool) -> None:
        self.preview_widget.set_repeat_count(3 if checked else 1)
        self.repeat_toggle_btn.setText("3×3" if checked else "1×")
        self.preview_seams_btn.setEnabled(checked)

    def _effective_swatch_scale_in(self, fab: Fabric) -> float:
        val = self.edit_scale_spin.value()
        return val if val > 0 else fab.swatch_scale_in

    def _on_scale_spin_preview_changed(self, value: float) -> None:
        self.preview_widget.set_swatch_scale_in(value)
        self._mark_inspector_dirty()

    def _on_open_preview_lightbox(self) -> None:
        fab = self._current_fabric
        if fab is None:
            return
        hex_str = self.edit_hex.text().strip().upper() or fab.color_hex
        dlg = SwatchLightboxDialog(
            fabric_name=self.edit_name.text().strip() or fab.name,
            tile_image=self._current_preview_color_img,
            solid_hex=hex_str,
            swatch_scale_in=self._effective_swatch_scale_in(fab),
            grayscale=self.preview_gray_btn.isChecked(),
            repeat_count=3 if self.repeat_toggle_btn.isChecked() else 1,
            show_seams=self.preview_seams_btn.isChecked(),
            parent=self,
        )
        dlg.exec()

    def _on_hex_edited(self, text: str) -> None:
        self._mark_inspector_dirty()
        if len(text.strip()) in (4, 7):
            self._refresh_swatch_preview_only()

    def _on_append_quick_tag(self) -> None:
        tag = str(self.quick_tag_combo.currentData() or "").strip()
        if not tag:
            return
        existing = [t.strip() for t in self.edit_tags.text().split(",") if t.strip()]
        if tag.lower() not in {t.lower() for t in existing}:
            existing.append(tag)
            self.edit_tags.setText(", ".join(existing))
            self._mark_inspector_dirty()
