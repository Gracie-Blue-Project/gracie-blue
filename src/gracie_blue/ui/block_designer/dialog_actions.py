from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import (
    QColor,
)
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
)

from gracie_blue.geometry import (
    SubUnitKind,
    SymmetryMode,
)
from gracie_blue.models import (
    BLOCK_GEOMETRY_ASPECT_RATIOS,
    Block,
    Fabric,
    is_sketch_fabric,
    make_sketch_fabric,
)
from gracie_blue.storage import import_block_from_svg
from gracie_blue.ui.block_designer.tools import (
    SVG_FILE_FILTER,
    BlockEditorTool,
)
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog, MatchClosestFabricsDialog
from gracie_blue.ui.icons import (
    DEFAULT_SLOT_COLORS,
    render_block_icon,
    render_fabric_icon,
)
from gracie_blue.ui.theme import get_studio_palette


class BlockDialogActionsMixin:
    """Slot, template, grid, symmetry, transform, reference, and sizing handlers."""

    def _set_active_slot(self, slot: int) -> None:
        self.canvas.active_color_slot = slot
        self._refresh_slot_palette_ui()
        self.set_tool(BlockEditorTool.PAINT_SLOT)

    def slot_fabric(self, slot: int) -> Fabric | None:
        return self._slot_fabrics.get(slot)

    def set_slot_fabric(self, slot: int, fabric: Fabric) -> None:
        """Assign a Library Fabric or Sketch Color to a block slot and update previews."""
        self._slot_fabrics[slot] = fabric
        self._refresh_slot_palette_ui()
        self.canvas.rebuild_scene()
        self.repeat_preview.update()

    def pick_slot_fabric(self, slot: int) -> bool:
        """Open the shared Fabrics | Colors picker for the given slot."""
        current = self._slot_fabrics.get(slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._library_fabrics,
            current_fabric=current,
            current_color_hex=(
                current.color_hex
                if current is not None
                else DEFAULT_SLOT_COLORS[(slot - 1) % len(DEFAULT_SLOT_COLORS)]
            ),
            stash_ids=self._stash_ids,
            title=f"Slot {slot} — Choose Fabric or Sketch Color",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        chosen = dlg.selected_fabric()
        if chosen is None:
            return False
        self.set_slot_fabric(slot, chosen)
        if 1 <= slot <= len(self.slot_buttons):
            self.slot_buttons[slot - 1].setChecked(True)
            self.canvas.active_color_slot = slot
            self._refresh_slot_palette_ui()
        return True

    def _on_match_active_slot_fabric(self) -> None:
        slot = self.canvas.active_color_slot
        cur = self._slot_fabrics.get(slot)
        if cur is None or not self._library_fabrics:
            return
        dlg = MatchClosestFabricsDialog(
            target_color_hex=cur.color_hex,
            target_label=f"Slot {slot}: {cur.name}",
            library_fabrics=self._library_fabrics,
            stash_ids=self._stash_ids,
            exclude_name=None if is_sketch_fabric(cur) else cur.name,
            accept_button_text=f"Assign to Slot {slot}",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            matched = dlg.selected_fabric()
            if matched is not None:
                self.set_slot_fabric(slot, matched)

    def _on_reset_slot_fabrics(self) -> None:
        default_slot_names = ("Indigo", "Snow", "Ochre", "Sage", "Terracotta", "Slate")
        for slot_num, hex_col in enumerate(DEFAULT_SLOT_COLORS, start=1):
            self._slot_fabrics[slot_num] = make_sketch_fabric(
                hex_col,
                default_slot_names[(slot_num - 1) % len(default_slot_names)],
            )
        self._refresh_slot_palette_ui()
        self.canvas.rebuild_scene()
        self.repeat_preview.update()

    def _refresh_slot_palette_ui(self) -> None:
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        for slot_num, sbtn in enumerate(self.slot_buttons, start=1):
            fab = self._slot_fabrics.get(slot_num)
            hex_col = (
                fab.color_hex
                if fab is not None
                else DEFAULT_SLOT_COLORS[(slot_num - 1) % len(DEFAULT_SLOT_COLORS)]
            )
            label = fab.name if fab is not None else f"Slot {slot_num}"
            text_color = "#111827" if QColor(hex_col).lightness() > 150 else "#FFFFFF"
            sbtn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; color: {text_color}; "
                f"padding: 0px; border: 1px solid {palette.border_strong}; "
                "border-radius: 3px; font-weight: 600; } "
                f"QPushButton:checked {{ border: 2.5px solid {palette.accent}; }}"
            )
            sbtn.setToolTip(
                f"Slot {slot_num}: {label} (Key {slot_num}) — right-click to change fabric/color"
            )
            row_btn = self._slot_row_buttons.get(slot_num)
            if row_btn is not None and fab is not None:
                row_btn.setIcon(render_fabric_icon(fab, 18))
                short = label if len(label) <= 22 else f"{label[:21]}…"
                suffix = " (sketch)" if is_sketch_fabric(fab) else ""
                row_btn.setText(f"Slot {slot_num}: {short}{suffix}")

        active_fab = self._slot_fabrics.get(self.canvas.active_color_slot)
        if active_fab is not None:
            self.btn_pick_slot_fabric.setIcon(render_fabric_icon(active_fab, 16))
            short = (
                active_fab.name
                if len(active_fab.name) <= 18
                else f"{active_fab.name[:17]}…"
            )
            self.btn_pick_slot_fabric.setText(f"{short} ▾")

    def _populate_template_combo(self) -> None:
        query = self.template_search_edit.text().strip().lower()
        self.template_combo.clear()
        self.template_combo.addItem("— Blank Canvas —", None)
        for blk in self._library_blocks:
            if query and query not in blk.name.lower():
                continue
            self.template_combo.addItem(render_block_icon(blk, 20), blk.name, blk)

    def load_template_block(self, block: Block | None) -> bool:
        """Load an existing library block as an Undoable starting point (or reset to blank)."""
        self.canvas.cancel_active_interaction()
        if block is None:
            self.state.clear()
            self.canvas.rebuild_scene()
            self._sync_ui()
            return True

        self.state.load_from_block(block, push_undo=True)
        # Never accidentally overwrite a built-in block when starting from a template
        if self._edit_source_id is None and not self.name_edit.text().strip():
            self.name_edit.setText(f"{block.name} Variant")
        eff_sugg = block.effective_suggested_size_in()
        eff_min = block.effective_min_size_in()
        self.suggested_size_spin.blockSignals(True)
        self.suggested_height_spin.blockSignals(True)
        self.min_size_spin.blockSignals(True)
        self.min_height_spin.blockSignals(True)
        try:
            self.suggested_size_spin.setValue(eff_sugg[0] if eff_sugg is not None else 0.0)
            self.suggested_height_spin.setValue(eff_sugg[1] if eff_sugg is not None else 0.0)
            self.min_size_spin.setValue(eff_min[0] if eff_min is not None else 0.0)
            self.min_height_spin.setValue(eff_min[1] if eff_min is not None else 0.0)
        finally:
            self.suggested_size_spin.blockSignals(False)
            self.suggested_height_spin.blockSignals(False)
            self.min_size_spin.blockSignals(False)
            self.min_height_spin.blockSignals(False)
        self._sync_grid_controls()
        self.canvas.rebuild_scene()
        self._sync_ui()
        return True

    def _on_load_template_clicked(self) -> None:
        data = self.template_combo.currentData()
        self.load_template_block(data if isinstance(data, Block) else None)

    def _on_preview_options_changed(self) -> None:
        count = int(self.preview_grid_combo.currentData() or 2)
        self.repeat_preview.set_repeat_count(count)
        self.repeat_preview.set_alternating_rotate(self.preview_alt_rotate_check.isChecked())
        self.repeat_preview.set_brick_offset(self.preview_brick_check.isChecked())

    def _find_grid_preset_index(self, cols: int, rows: int) -> int:
        target = (int(cols), int(rows))
        for idx in range(self.grid_combo.count()):
            if self.grid_combo.itemData(idx) == target:
                return idx
        return -1

    def _on_shape_changed(self) -> None:
        fam = str(self.shape_combo.currentData() or "square")
        if fam == self.state.geometry_family:
            return
        self.state.set_geometry_family(fam)
        self._sync_grid_controls()
        # Update size guide height to reflect the new polygon's natural aspect ratio
        if self.suggested_size_spin.value() > 0.0:
            blk = self._preview_block_for_sizing()
            new_h = round((self.suggested_size_spin.value() / blk.aspect_ratio) * 4.0) / 4.0
            self.suggested_height_spin.blockSignals(True)
            self.suggested_height_spin.setValue(max(0.5, min(48.0, new_h)))
            self.suggested_height_spin.blockSignals(False)
        if self.min_size_spin.value() > 0.0:
            blk = self._preview_block_for_sizing()
            new_mh = round((self.min_size_spin.value() / blk.aspect_ratio) * 4.0) / 4.0
            self.min_height_spin.blockSignals(True)
            self.min_height_spin.setValue(max(0.5, min(48.0, new_mh)))
            self.min_height_spin.blockSignals(False)
        self.canvas.rebuild_scene()
        self.canvas.fit_view()
        self._sync_ui()

    def _sync_grid_controls(self) -> None:
        """Keep top-bar Grid preset combo, Shape, C×R spinboxes, and symmetry in sync."""
        fam = self.state.geometry_family
        is_poly = fam in BLOCK_GEOMETRY_ASPECT_RATIOS
        cols, rows = self.state.grid_cols, self.state.grid_rows
        self.shape_combo.blockSignals(True)
        self.grid_cols_spin.blockSignals(True)
        self.grid_rows_spin.blockSignals(True)
        self.grid_combo.blockSignals(True)
        try:
            s_idx = self.shape_combo.findData(fam)
            if s_idx >= 0:
                self.shape_combo.setCurrentIndex(s_idx)
            self.grid_cols_spin.setRange(1, 6 if is_poly else 12)
            self.grid_cols_spin.setValue(min(cols, 6 if is_poly else 12))
            self.grid_rows_spin.setValue(rows)
            self.grid_rows_spin.setEnabled(not is_poly)
            self.grid_combo.setEnabled(not is_poly)
            idx = self._find_grid_preset_index(cols, rows)
            self.grid_combo.setCurrentIndex(
                idx if idx >= 0 else self.grid_combo.count() - 1
            )
        finally:
            self.shape_combo.blockSignals(False)
            self.grid_cols_spin.blockSignals(False)
            self.grid_rows_spin.blockSignals(False)
            self.grid_combo.blockSignals(False)
        if hasattr(self, "btn_tool_stamp"):
            self.btn_tool_stamp.setEnabled(not is_poly)
            if is_poly and self.canvas.tool == BlockEditorTool.STAMP_UNIT:
                self.set_tool(BlockEditorTool.DRAW_SEAM)
        self._sync_symmetry_for_aspect()

    def _sync_symmetry_for_aspect(self) -> None:
        """Enable only symmetry modes valid for the active block shape and aspect ratio."""
        fam = self.state.geometry_family
        is_square = fam == "square" and self.state.grid_cols == self.state.grid_rows
        if fam == "hex":
            allowed = {
                SymmetryMode.NONE,
                SymmetryMode.MIRROR_H,
                SymmetryMode.MIRROR_V,
                SymmetryMode.MIRROR_4,
                SymmetryMode.ROTATE_3,
                SymmetryMode.ROTATE_6,
                SymmetryMode.HEX_12,
            }
        elif fam == "triangle":
            allowed = {
                SymmetryMode.NONE,
                SymmetryMode.MIRROR_H,
                SymmetryMode.ROTATE_3,
                SymmetryMode.TRI_6,
            }
        elif fam == "diamond":
            allowed = {
                SymmetryMode.NONE,
                SymmetryMode.MIRROR_H,
                SymmetryMode.MIRROR_V,
                SymmetryMode.MIRROR_4,
            }
        elif is_square:
            allowed = {
                SymmetryMode.NONE,
                SymmetryMode.MIRROR_H,
                SymmetryMode.MIRROR_V,
                SymmetryMode.MIRROR_4,
                SymmetryMode.ROTATE_4,
                SymmetryMode.OCTAGONAL_8,
            }
        else:
            allowed = {
                SymmetryMode.NONE,
                SymmetryMode.MIRROR_H,
                SymmetryMode.MIRROR_V,
                SymmetryMode.MIRROR_4,
            }

        model = self.symmetry_combo.model()
        for idx in range(self.symmetry_combo.count()):
            mode = self.symmetry_combo.itemData(idx)
            item = model.item(idx) if hasattr(model, "item") else None
            if item is not None:
                item.setEnabled(mode in allowed)
        if self.state.symmetry not in allowed:
            self.state.symmetry = (
                SymmetryMode.MIRROR_4 if SymmetryMode.MIRROR_4 in allowed else SymmetryMode.NONE
            )
        cur_idx = self.symmetry_combo.findData(self.state.symmetry)
        if cur_idx >= 0:
            self.symmetry_combo.blockSignals(True)
            self.symmetry_combo.setCurrentIndex(cur_idx)
            self.symmetry_combo.blockSignals(False)

    def _apply_grid_dimensions(self, cols: int, rows: int) -> None:
        old_cols, old_rows = self.state.grid_cols, self.state.grid_rows
        if self.state.geometry_family in BLOCK_GEOMETRY_ASPECT_RATIOS:
            rows = cols
        self.state.set_grid_dimensions(cols, rows)
        self._sync_grid_controls()
        # Keep explicit suggested/min heights proportional when changing aspect ratio
        if (
            self.state.geometry_family == "square"
            and (old_cols, old_rows) != (self.state.grid_cols, self.state.grid_rows)
        ):
            ratio = self.state.grid_rows / float(self.state.grid_cols)
            if self.suggested_size_spin.value() > 0.0:
                new_h = round(self.suggested_size_spin.value() * ratio * 4.0) / 4.0
                self.suggested_height_spin.blockSignals(True)
                self.suggested_height_spin.setValue(max(0.5, min(48.0, new_h)))
                self.suggested_height_spin.blockSignals(False)
            if self.min_size_spin.value() > 0.0:
                new_mh = round(self.min_size_spin.value() * ratio * 4.0) / 4.0
                self.min_height_spin.blockSignals(True)
                self.min_height_spin.setValue(max(0.5, min(48.0, new_mh)))
                self.min_height_spin.blockSignals(False)
        self.canvas.rebuild_scene()
        self.canvas.fit_view()
        self._sync_ui()

    def _on_grid_changed(self) -> None:
        dims = self.grid_combo.currentData()
        if isinstance(dims, tuple) and len(dims) == 2:
            self._apply_grid_dimensions(int(dims[0]), int(dims[1]))
        elif isinstance(dims, int):
            self._apply_grid_dimensions(dims, dims)

    def _on_grid_spins_changed(self) -> None:
        self._apply_grid_dimensions(
            self.grid_cols_spin.value(),
            self.grid_rows_spin.value(),
        )

    def _on_half_step_toggled(self, checked: bool) -> None:
        self.canvas.half_step_snap = checked
        self.canvas.rebuild_scene()

    def _on_freehand_toggled(self, checked: bool) -> None:
        self.canvas.freehand_mode = checked
        self.canvas.rebuild_scene()

    def _on_rotate_block(self) -> None:
        self.state.rotate_block_90(ccw=False)
        # Swap explicit W x H size guides to match the rotated orientation
        sw, sh = self.suggested_size_spin.value(), self.suggested_height_spin.value()
        mw, mh = self.min_size_spin.value(), self.min_height_spin.value()
        if sw > 0.0 and sh > 0.0 and abs(sw - sh) > 1e-6:
            self.suggested_size_spin.blockSignals(True)
            self.suggested_height_spin.blockSignals(True)
            self.suggested_size_spin.setValue(sh)
            self.suggested_height_spin.setValue(sw)
            self.suggested_size_spin.blockSignals(False)
            self.suggested_height_spin.blockSignals(False)
        if mw > 0.0 and mh > 0.0 and abs(mw - mh) > 1e-6:
            self.min_size_spin.blockSignals(True)
            self.min_height_spin.blockSignals(True)
            self.min_size_spin.setValue(mh)
            self.min_height_spin.setValue(mw)
            self.min_size_spin.blockSignals(False)
            self.min_height_spin.blockSignals(False)
        self._sync_grid_controls()
        self.canvas.rebuild_scene()
        self.canvas.fit_view()
        self._sync_ui()

    def _on_flip_block(self, *, vertical: bool) -> None:
        self.state.flip_block(vertical=vertical)
        self.canvas.rebuild_scene()
        self._sync_ui()

    def load_reference_image(self, path: Path | str) -> bool:
        file_path = Path(path)
        if not file_path.is_file():
            return False
        self.canvas.set_reference_image(
            str(file_path), opacity=self.ref_opacity_slider.value() / 100.0
        )
        self.clear_ref_btn.setEnabled(True)
        self.ref_opacity_slider.setEnabled(True)
        self.import_section.set_expanded(True)
        return True

    def _on_load_reference_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Tracing Reference Image", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.load_reference_image(selected)

    def _on_clear_reference_image(self) -> None:
        self.canvas.set_reference_image(None)
        self.clear_ref_btn.setEnabled(False)
        self.ref_opacity_slider.setEnabled(False)

    def _on_ref_opacity_changed(self, value: int) -> None:
        self.canvas.set_reference_opacity(value / 100.0)

    def _on_symmetry_changed(self) -> None:
        mode = self.symmetry_combo.currentData()
        if isinstance(mode, SymmetryMode):
            self.state.symmetry = mode
        elif isinstance(mode, str):
            self.state.symmetry = SymmetryMode(mode)
        self.canvas.rebuild_scene()

    def _on_subunit_changed(self) -> None:
        kind = self.subunit_combo.currentData()
        if isinstance(kind, SubUnitKind):
            self.canvas.active_subunit = kind
            self.set_tool(BlockEditorTool.STAMP_UNIT)
        elif isinstance(kind, str):
            self.canvas.active_subunit = SubUnitKind(kind)
            self.set_tool(BlockEditorTool.STAMP_UNIT)

    def _on_stamp_rot_changed(self) -> None:
        self.canvas.stamp_rotation_deg = int(self.stamp_rot_combo.currentData())

    def _sync_stamp_rot_combo(self, deg: int) -> None:
        idx = self.stamp_rot_combo.findData(deg % 360)
        if idx >= 0:
            self.stamp_rot_combo.blockSignals(True)
            self.stamp_rot_combo.setCurrentIndex(idx)
            self.stamp_rot_combo.blockSignals(False)

    def _on_cycle_stamp_rotation(self) -> None:
        if self._is_typing_in_input():
            return
        new_rot = (self.canvas.stamp_rotation_deg + 90) % 360
        self.canvas.stamp_rotation_deg = new_rot
        self._sync_stamp_rot_combo(new_rot)
        if self.canvas._last_hover_norm is not None:
            self.canvas._update_hover_preview(self.canvas._last_hover_norm)

    def _on_undo(self) -> None:
        self.canvas.cancel_active_interaction()
        if self.state.undo():
            self._sync_grid_controls()
            self.canvas.rebuild_scene()
            self._sync_ui()

    def _on_redo(self) -> None:
        self.canvas.cancel_active_interaction()
        if self.state.redo():
            self._sync_grid_controls()
            self.canvas.rebuild_scene()
            self._sync_ui()

    def _on_clear(self) -> None:
        self.canvas.cancel_active_interaction()
        self.state.clear()
        self.canvas.rebuild_scene()
        self._sync_ui()

    def load_svg_file(self, path: Path | str) -> bool:
        try:
            imported = import_block_from_svg(path)
        except Exception as exc:
            QMessageBox.critical(self, "SVG Import Failed", f"Could not import SVG:\n{exc}")
            return False
        self.state.load_from_block(imported, push_undo=True)
        if not self.name_edit.text().strip():
            self.name_edit.setText(imported.name)
        self.canvas.rebuild_scene()
        self._sync_ui()
        return True

    def _on_import_svg(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Import Block from SVG",
            "",
            SVG_FILE_FILTER,
        )
        if selected:
            self.load_svg_file(selected)

    def _preview_block_for_sizing(self) -> Block:
        return self.state.to_block(name=self.name_edit.text().strip() or "Preview")

    def _on_auto_fill_sizes(self) -> None:
        blk = self._preview_block_for_sizing()
        (min_w, min_h), (sugg_w, sugg_h) = blk.recommended_rect_sizes_in()
        for spin in (
            self.suggested_size_spin,
            self.suggested_height_spin,
            self.min_size_spin,
            self.min_height_spin,
        ):
            spin.blockSignals(True)
        try:
            self.suggested_size_spin.setValue(sugg_w)
            self.suggested_height_spin.setValue(sugg_h)
            self.min_size_spin.setValue(min_w)
            self.min_height_spin.setValue(min_h)
        finally:
            for spin in (
                self.suggested_size_spin,
                self.suggested_height_spin,
                self.min_size_spin,
                self.min_height_spin,
            ):
                spin.blockSignals(False)
        self._update_sewability_readout()

    def _on_suggested_width_changed(self, value: float) -> None:
        self.suggested_height_spin.blockSignals(True)
        try:
            if value <= 0.0:
                self.suggested_height_spin.setValue(0.0)
            else:
                ratio = self.state.grid_rows / float(self.state.grid_cols)
                h = round(value * ratio * 4.0) / 4.0
                self.suggested_height_spin.setValue(max(0.5, min(48.0, h)))
        finally:
            self.suggested_height_spin.blockSignals(False)
        self._on_size_guide_changed()

    def _on_min_width_changed(self, value: float) -> None:
        self.min_height_spin.blockSignals(True)
        try:
            if value <= 0.0:
                self.min_height_spin.setValue(0.0)
            else:
                ratio = self.state.grid_rows / float(self.state.grid_cols)
                h = round(value * ratio * 4.0) / 4.0
                self.min_height_spin.setValue(max(0.5, min(48.0, h)))
        finally:
            self.min_height_spin.blockSignals(False)
        self._on_size_guide_changed()

    def _on_size_guide_changed(self) -> None:
        sugg_w = self.suggested_size_spin.value()
        sugg_h = self.suggested_height_spin.value()
        min_w = self.min_size_spin.value()
        min_h = self.min_height_spin.value()
        if sugg_w > 0.0 and min_w > sugg_w:
            self.min_size_spin.blockSignals(True)
            try:
                self.min_size_spin.setValue(sugg_w)
            finally:
                self.min_size_spin.blockSignals(False)
        if sugg_h > 0.0 and min_h > sugg_h:
            self.min_height_spin.blockSignals(True)
            try:
                self.min_height_spin.setValue(sugg_h)
            finally:
                self.min_height_spin.blockSignals(False)
        self._update_sewability_readout()

    def _update_sewability_readout(self) -> None:
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        blk = self._preview_block_for_sizing()
        (auto_min_w, auto_min_h), (auto_sugg_w, auto_sugg_h) = blk.recommended_rect_sizes_in()
        sugg_w = self.suggested_size_spin.value()
        sugg_h = self.suggested_height_spin.value()
        min_w = self.min_size_spin.value()
        min_h = self.min_height_spin.value()
        ratio = self.state.grid_rows / float(self.state.grid_cols)

        if sugg_w > 0.0:
            ref_w = sugg_w
            ref_h = sugg_h if sugg_h > 0.0 else round(sugg_w * ratio * 4.0) / 4.0
        else:
            ref_w, ref_h = auto_sugg_w, auto_sugg_h

        smallest_in = blk.smallest_piece_at_rect_in(ref_w, ref_h)
        is_tight = smallest_in < 0.75
        if is_tight:
            color = "#F59E0B" if self._dark_mode else "#B45309"
            note = "very small — consider a larger block size"
        else:
            color = palette.text_secondary
            note = "comfortable to piece"

        def _fmt_dim(w: float, h: float) -> str:
            return f'{w:g}"' if abs(w - h) < 1e-4 else f'{w:g}"×{h:g}"'

        auto_sugg_lbl = _fmt_dim(auto_sugg_w, auto_sugg_h)
        auto_min_lbl = _fmt_dim(auto_min_w, auto_min_h)
        prefix = (
            f"At {_fmt_dim(ref_w, ref_h)}"
            if sugg_w > 0.0
            else f"Auto guide ~{auto_sugg_lbl} (min {auto_min_lbl})"
        )
        if min_w > 0.0 and sugg_w > 0.0:
            eff_mh = min_h if min_h > 0.0 else round(min_w * ratio * 4.0) / 4.0
            min_piece = blk.smallest_piece_at_rect_in(min_w, eff_mh)
            self.sewability_label.setText(
                f'{prefix}: smallest piece ≈ {smallest_in:.2f}" ({note}); '
                f'at min {_fmt_dim(min_w, eff_mh)}: {min_piece:.2f}"'
            )
        else:
            self.sewability_label.setText(
                f'{prefix}: smallest piece ≈ {smallest_in:.2f}" ({note})'
            )
        self.sewability_label.setStyleSheet(f"color: {color}; font-size: 11px;")
