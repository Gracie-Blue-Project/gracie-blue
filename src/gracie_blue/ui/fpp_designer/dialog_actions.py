from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
)

from gracie_blue.geometry.fpp import (
    FPPDesignerState,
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
)
from gracie_blue.ui.icons import (
    DEFAULT_SLOT_COLORS,
)


class FPPDialogActionsMixin:
    """Slot, paint, reference photo, undo/redo, and export/save actions for FPPDesignerDialog."""

    def _select_section_chip(self, sec_label: str) -> None:
        idx = self.section_combo.findData(sec_label)
        if idx >= 0:
            self.section_combo.setCurrentIndex(idx)
        btn = self.section_chip_buttons.get(sec_label)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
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
        chip = self.section_chip_buttons.get(lbl)
        if chip is not None and not chip.isChecked():
            chip.setChecked(True)
        self.canvas.set_active_section(lbl)
        self._sync_step_preview()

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
        self._place_after_save = False
        self.accept()

    def _on_save_and_place(self) -> None:
        self._place_after_save = True
        self.accept()
