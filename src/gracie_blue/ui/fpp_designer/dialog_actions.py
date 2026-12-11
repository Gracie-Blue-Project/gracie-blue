from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
    QPushButton,
)

from gracie_blue.geometry.fpp import (
    FPPDesignerState,
    next_section_label,
    section_label_sort_key,
)
from gracie_blue.models import (
    Block,
    Fabric,
    is_sketch_fabric,
)
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog, MatchClosestFabricsDialog
from gracie_blue.ui.fpp_designer.tools import (
    FPPEditorTool,
    section_accent_hex,
)
from gracie_blue.ui.icons import (
    DEFAULT_SLOT_COLORS,
)
from gracie_blue.ui.theme import get_studio_palette

_MAX_QUICK_SECTION_CHIPS = 10


class FPPDialogActionsMixin:
    """Slot, paint, reference photo, undo/redo, and export/save actions for FPPDesignerDialog."""

    def _make_section_chip_button(self, sec: str, *, shortcut_index: int | None) -> QPushButton:
        palette = get_studio_palette("dark" if self._dark_mode else "light")
        hex_col = section_accent_hex(sec)
        cbtn = QPushButton(sec)
        cbtn.setCheckable(True)
        cbtn.setFixedSize(30 if len(sec) > 1 else 26, 24)
        key_hint = f" (Key {shortcut_index})" if shortcut_index is not None else ""
        cbtn.setToolTip(
            f"Section {sec}{key_hint} — click or drag pieces to assign to Section {sec}"
        )
        cbtn.setStyleSheet(
            f"QPushButton {{ background-color: {hex_col}; color: #FFFFFF; "
            f"padding: 0px 2px; border: 1px solid {palette.border_strong}; "
            "border-radius: 3px; font-weight: 700; } "
            f"QPushButton:checked {{ border: 2.5px solid {palette.text_primary}; }}"
        )
        cbtn.clicked.connect(lambda _c=False, s=sec: self._select_section_chip(s))
        return cbtn

    def _rebuild_section_controls(self, *, active_label: str | None = None) -> None:
        current = (
            active_label
            or str(self.section_combo.currentData() or "A")
        ).strip().upper()
        if current not in self._available_sections and self._available_sections:
            current = self._available_sections[0]

        # Rebuild inspector & quick section combos cleanly
        for combo in (self.section_combo, self.quick_section_combo):
            combo.blockSignals(True)
            combo.clear()
            for lbl in self._available_sections:
                combo.addItem(f"Section {lbl}", lbl)
            idx = combo.findData(current)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.blockSignals(False)

        # Rebuild quick section chips (first up to 10; ensure active section is represented)
        for btn in list(self.section_chip_buttons.values()):
            self._section_chip_group.removeButton(btn)
            self._section_chips_layout.removeWidget(btn)
            btn.deleteLater()
        self.section_chip_buttons.clear()

        chip_labels = list(self._available_sections[:_MAX_QUICK_SECTION_CHIPS])
        if current in self._available_sections and current not in chip_labels:
            chip_labels[-1] = current
        for idx, lbl in enumerate(chip_labels, start=1):
            shortcut_idx = idx if idx <= 9 else None
            cbtn = self._make_section_chip_button(lbl, shortcut_index=shortcut_idx)
            self._section_chip_group.addButton(cbtn)
            self._section_chips_layout.addWidget(cbtn)
            self.section_chip_buttons[lbl] = cbtn
            if lbl == current:
                cbtn.setChecked(True)

        show_sec = self.canvas._tool == FPPEditorTool.ASSIGN_SECTION
        self.quick_section_combo.setVisible(
            show_sec and len(self._available_sections) > _MAX_QUICK_SECTION_CHIPS
        )
        self.canvas.set_active_section(current)

    def _sync_available_sections(self) -> None:
        needed = set(self._available_sections) | set(self._state.section_labels())
        ordered = sorted(needed, key=section_label_sort_key)
        if ordered != self._available_sections:
            self._available_sections = ordered
            self._rebuild_section_controls()

    def add_section(self, label: str | None = None, *, switch_tool: bool = False) -> str:
        """Add a new FPP section (unlimited A..Z, AA..AB..) and select it."""
        new_lbl = (
            label.strip().upper()
            if label and label.strip()
            else next_section_label(self._available_sections)
        )
        if new_lbl not in self._available_sections:
            self._available_sections = sorted(
                set(self._available_sections) | {new_lbl},
                key=section_label_sort_key,
            )
        self._rebuild_section_controls(active_label=new_lbl)
        self._sync_step_preview()
        if switch_tool:
            self.set_tool(FPPEditorTool.ASSIGN_SECTION)
        return new_lbl

    def _on_add_section(self) -> None:
        self.add_section(switch_tool=False)

    def _on_add_section_from_bar(self) -> None:
        self.add_section(switch_tool=True)

    def _select_section_chip(self, sec_label: str) -> None:
        cleaned = sec_label.strip().upper()
        if cleaned not in self._available_sections:
            self.add_section(cleaned, switch_tool=True)
            return
        if cleaned not in self.section_chip_buttons:
            self._rebuild_section_controls(active_label=cleaned)
        for combo in (self.section_combo, self.quick_section_combo):
            combo.blockSignals(True)
            idx = combo.findData(cleaned)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.blockSignals(False)
        btn = self.section_chip_buttons.get(cleaned)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        self.canvas.set_active_section(cleaned)
        self._sync_step_preview()
        self.set_tool(FPPEditorTool.ASSIGN_SECTION)

    def _select_slot_chip(self, slot: int) -> None:
        idx = self.slot_combo.findData(slot)
        if idx >= 0:
            self.slot_combo.setCurrentIndex(idx)
        slot_fab = self._slot_fabrics.get(slot)
        if slot_fab is not None and not is_sketch_fabric(slot_fab):
            self._active_fabric_override = slot_fab
        else:
            self._active_fabric_override = None
        if 1 <= slot <= len(self.slot_chip_buttons):
            self.slot_chip_buttons[slot - 1].setChecked(True)
        self._sync_paint_ui()
        self.set_tool(FPPEditorTool.PAINT_FABRIC)

    def set_slot_fabric(self, slot: int, fabric: Fabric) -> None:
        """Assign a Library Fabric or Sketch Color to an FPP color slot."""
        self._slot_fabrics[slot] = fabric
        self._fabrics_by_name[fabric.name] = fabric
        if not is_sketch_fabric(fabric):
            self._active_fabric_override = fabric
        else:
            self._active_fabric_override = fabric
        idx = self.slot_combo.findData(slot)
        if idx >= 0:
            self.slot_combo.blockSignals(True)
            self.slot_combo.setCurrentIndex(idx)
            self.slot_combo.blockSignals(False)
        if 1 <= slot <= len(self.slot_chip_buttons):
            self.slot_chip_buttons[slot - 1].setChecked(True)
        self._sync_paint_ui()
        self.canvas.rebuild()

    def pick_slot_fabric(self, slot: int) -> bool:
        """Open the shared Fabrics | Colors picker for an FPP slot."""
        cur = self._slot_fabrics.get(slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._fabrics,
            current_fabric=cur,
            current_color_hex=(
                cur.color_hex
                if cur is not None
                else DEFAULT_SLOT_COLORS[(slot - 1) % len(DEFAULT_SLOT_COLORS)]
            ),
            stash_ids=self._stash_ids,
            title=f"FPP Slot {slot} — Choose Fabric or Sketch Color",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        chosen = dlg.selected_fabric()
        if chosen is None:
            return False
        self.set_slot_fabric(slot, chosen)
        self.set_tool(FPPEditorTool.PAINT_FABRIC)
        return True

    def pick_active_fabric_or_color(self) -> bool:
        slot = int(self.slot_combo.currentData() or 1)
        return self.pick_slot_fabric(slot)

    def _on_clear_fabric_override(self) -> None:
        self._active_fabric_override = None
        self._sync_paint_ui()

    def _on_match_closest_fpp_fabric(self) -> None:
        slot = int(self.slot_combo.currentData() or 1)
        cur = self._active_fabric_override or self._slot_fabrics.get(slot)
        if cur is None or not self._fabrics:
            return
        old_name = cur.name
        dlg = MatchClosestFabricsDialog(
            target_color_hex=cur.color_hex,
            target_label=cur.name,
            library_fabrics=self._fabrics,
            stash_ids=self._stash_ids,
            exclude_name=None if is_sketch_fabric(cur) else cur.name,
            accept_button_text="Assign Matched Fabric",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        matched = dlg.selected_fabric()
        if matched is None:
            return
        # Update pieces painted with the old sketch name as well as the active slot
        if is_sketch_fabric(cur):
            for piece in self._state.pieces:
                if piece.fabric_name == old_name or (
                    not piece.fabric_name and piece.color_slot == slot
                ):
                    piece.fabric_name = matched.name
        self.set_slot_fabric(slot, matched)

    def _on_meta_changed(self) -> None:
        self._state.name = self.name_edit.text().strip() or "Custom FPP Pattern"
        self._state.width_in = self.width_spin.value()
        self._state.height_in = self.height_spin.value()
        self._state.notes = self.notes_edit.text().strip()
        self.canvas.rebuild()

    def _on_snap_toggled(self, checked: bool) -> None:
        self.canvas.set_snap_enabled(checked)

    def _on_grid_changed(self) -> None:
        divs = self.grid_combo.currentData()
        self.canvas.set_grid_divisions(int(divs) if divs is not None else 0)

    def _on_section_combo_changed(self) -> None:
        lbl = str(self.section_combo.currentData() or "A")
        if lbl not in self.section_chip_buttons:
            self._rebuild_section_controls(active_label=lbl)
        else:
            self.quick_section_combo.blockSignals(True)
            q_idx = self.quick_section_combo.findData(lbl)
            if q_idx >= 0:
                self.quick_section_combo.setCurrentIndex(q_idx)
            self.quick_section_combo.blockSignals(False)
            chip = self.section_chip_buttons.get(lbl)
            if chip is not None and not chip.isChecked():
                chip.setChecked(True)
        self.canvas.set_active_section(lbl)
        self._sync_step_preview()

    def _on_quick_section_combo_changed(self) -> None:
        lbl = str(self.quick_section_combo.currentData() or "A")
        self._select_section_chip(lbl)

    def _on_paint_choice_changed(self) -> None:
        slot = int(self.slot_combo.currentData() or 1)
        if 1 <= slot <= len(self.slot_chip_buttons):
            self.slot_chip_buttons[slot - 1].setChecked(True)
        sfab = self._slot_fabrics.get(slot)
        self._active_fabric_override = (
            sfab if (sfab is not None and not is_sketch_fabric(sfab)) else None
        )
        self._sync_paint_ui()

    def _on_undo(self) -> None:
        if self._state.undo():
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_redo(self) -> None:
        if self._state.redo():
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_clear_canvas(self) -> None:
        if self._state.clear_to_blank():
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_auto_number(self) -> None:
        self._state.auto_number_all_sections()
        self.canvas.rebuild()
        self._sync_ui_from_state()

    def _on_start_from_block(self) -> None:
        blk = self.import_block_combo.currentData()
        if not isinstance(blk, Block):
            return
        self._state = FPPDesignerState.from_block(
            blk, width_in=self.width_spin.value(), height_in=self.height_spin.value()
        )
        self.name_edit.setText(self._state.name)
        self.canvas.set_state(self._state)
        self._sync_ui_from_state()
        self.import_block_combo.setCurrentIndex(0)

    def _on_load_ref_photo(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Reference Tracing Photo", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.load_reference_photo(selected)

    def load_reference_photo(self, path: str) -> bool:
        """Load an unmodified reference photo and enter free Adjust Photo mode before cropping."""
        ok = self.canvas.load_reference_image(
            path, opacity=self.ref_opacity_slider.value() / 100.0
        )
        if ok:
            self.ref_section.set_expanded(True)
            self._sync_ref_controls()
            self.set_tool(FPPEditorTool.POSITION_PHOTO)
        return ok

    def _on_toggle_set_crop_ref(self) -> None:
        if not self.canvas.has_reference_photo:
            return
        if not self.canvas.reference_photo_locked:
            self.canvas.lock_and_crop_reference_photo()
            self.set_tool(FPPEditorTool.SPLIT_LINE)
        else:
            self.canvas.unlock_reference_photo()
            self.set_tool(FPPEditorTool.POSITION_PHOTO)
        self._sync_ref_controls()

    def _on_clear_ref_photo(self) -> None:
        self.canvas.clear_reference_image()
        if self.canvas._tool == FPPEditorTool.POSITION_PHOTO:
            self.set_tool(FPPEditorTool.SPLIT_LINE)
        self._sync_ref_controls()

    def _on_ref_spin_changed(self) -> None:
        if self._syncing_ref_ui or not self.canvas.has_reference_photo:
            return
        self.canvas.set_reference_transform(
            scale=self.ref_scale_spin.value() / 100.0,
            rotation_deg=self.ref_rot_spin.value(),
        )

    def _on_ref_flip_toggled(self, checked: bool) -> None:
        if self._syncing_ref_ui or not self.canvas.has_reference_photo:
            return
        self.canvas.set_reference_transform(flip_h=checked)

    def _on_ref_opacity_changed(self, value: int) -> None:
        if self.canvas.has_reference_photo:
            self.canvas.set_reference_image(
                self.canvas._ref_image_path, opacity=value / 100.0, visible=True
            )

    def _on_export_fpp_pdf(self) -> None:
        from gracie_blue.storage.export import export_fpp_pattern_pdf

        pat = self.build_pattern()
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Mirrored FPP Pattern & Assembly Key PDF",
            f"{pat.name}_fpp.pdf",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        pages = export_fpp_pattern_pdf(
            pat,
            selected,
            fabrics_by_name=self._fabrics_by_name,
        )
        if self.isVisible():
            QMessageBox.information(
                self,
                "FPP Pattern Exported",
                f"Exported {pages}-page FPP Assembly Key & 1:1 Mirrored PDF to "
                f"{Path(selected).name}.",
            )

    def _on_save_only(self) -> None:
        self._save_as_new = False
        self._place_after_save = False
        self.accept()

    def _on_save_as_new(self) -> None:
        self._save_as_new = True
        self._place_after_save = False
        self.accept()

    def _on_save_and_place(self) -> None:
        self._save_as_new = False
        self._place_after_save = True
        self.accept()
