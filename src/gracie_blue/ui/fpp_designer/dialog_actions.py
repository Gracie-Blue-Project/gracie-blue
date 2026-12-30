from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMessageBox,
    QPushButton,
)

from gracie_blue.geometry.block_builder import SymmetryMode
from gracie_blue.geometry.fpp import (
    FPPDesignerState,
    next_section_label,
    section_label_sort_key,
)
from gracie_blue.models import (
    Block,
    Fabric,
    is_sketch_fabric,
    make_sketch_fabric,
)
from gracie_blue.operations.slot_roles import (
    merge_slots_remap,
    plan_slot_reduction,
    resolve_or_create_slot_for_fabric,
)
from gracie_blue.storage.pdf_import import render_pdf_page_to_png
from gracie_blue.ui.designer_common import (
    MAX_QUICK_SLOT_CHIPS,
    slot_default_color_hex,
    slot_default_name,
)
from gracie_blue.ui.dialogs import REFERENCE_FILE_FILTER, prompt_pdf_reference
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog, MatchClosestFabricsDialog
from gracie_blue.ui.fpp_designer.tools import (
    FPPEditorTool,
    section_accent_hex,
)
from gracie_blue.ui.theme import get_studio_palette

_MAX_QUICK_SECTION_CHIPS = MAX_QUICK_SLOT_CHIPS
_MAX_QUICK_SLOT_CHIPS = MAX_QUICK_SLOT_CHIPS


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
            f"QPushButton:hover {{ background-color: {hex_col}; color: #FFFFFF; "
            f"border: 1.5px solid {palette.text_primary}; }} "
            f"QPushButton:pressed, QPushButton:checked, QPushButton:checked:hover {{ "
            f"background-color: {hex_col}; color: #FFFFFF; "
            f"border: 2.5px solid {palette.text_primary}; }}"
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
        self._sync_ui_from_state()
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
        if slot > self._slot_count:
            self.add_color_slot(slot, switch_tool=False)
        for combo in (self.slot_combo, self.quick_slot_combo):
            idx = combo.findData(slot)
            if idx >= 0:
                combo.blockSignals(True)
                combo.setCurrentIndex(idx)
                combo.blockSignals(False)
        slot_fab = self._slot_fabrics.get(slot)
        if slot_fab is not None and not is_sketch_fabric(slot_fab):
            self._active_fabric_override = slot_fab
        else:
            self._active_fabric_override = None
        if 1 <= slot <= len(self.slot_chip_buttons):
            self.slot_chip_buttons[slot - 1].setChecked(True)
        self._sync_paint_ui()
        self.set_tool(FPPEditorTool.PAINT_FABRIC)

    def _rebuild_slot_controls(self, *, active_slot: int | None = None) -> None:
        from PySide6.QtCore import Qt

        cur = max(1, int(active_slot or self.slot_combo.currentData() or 1))
        if cur > self._slot_count:
            self._slot_count = cur
        for s_num in range(1, self._slot_count + 1):
            if s_num not in self._slot_fabrics:
                self._slot_fabrics[s_num] = make_sketch_fabric(
                    slot_default_color_hex(s_num),
                    slot_default_name(s_num),
                )

        for combo in (self.slot_combo, self.quick_slot_combo):
            combo.blockSignals(True)
            combo.clear()
            for s_num in range(1, self._slot_count + 1):
                combo.addItem(f"Color Slot {s_num}", s_num)
            idx = combo.findData(cur)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.blockSignals(False)

        for btn in list(self.slot_chip_buttons):
            self._slot_chip_group.removeButton(btn)
            self._slot_chips_layout.removeWidget(btn)
            btn.deleteLater()
        self.slot_chip_buttons.clear()

        chip_count = min(self._slot_count, _MAX_QUICK_SLOT_CHIPS)
        for s_num in range(1, chip_count + 1):
            sbtn = QPushButton(str(s_num))
            sbtn.setCheckable(True)
            sbtn.setFixedSize(26, 24)
            sbtn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            sbtn.customContextMenuRequested.connect(
                lambda _pos, s=s_num: self.pick_slot_fabric(s)
            )
            sbtn.clicked.connect(lambda _c=False, s=s_num: self._select_slot_chip(s))
            self._slot_chip_group.addButton(sbtn, s_num)
            self._slot_chips_layout.addWidget(sbtn)
            self.slot_chip_buttons.append(sbtn)
            if s_num == cur:
                sbtn.setChecked(True)

        show_paint = self.canvas._tool == FPPEditorTool.PAINT_FABRIC
        self.quick_slot_combo.setVisible(show_paint and self._slot_count > _MAX_QUICK_SLOT_CHIPS)
        self._sync_paint_ui()

    def add_color_slot(self, slot_num: int | None = None, *, switch_tool: bool = False) -> int:
        """Add another color/fabric slot (`7, 8, 9...`) and select it."""
        target = int(slot_num) if slot_num is not None else self._slot_count + 1
        if target > self._slot_count:
            self._slot_count = target
        self._rebuild_slot_controls(active_slot=target)
        if switch_tool:
            self.set_tool(FPPEditorTool.PAINT_FABRIC)
        return target

    def _on_add_slot(self) -> None:
        self.add_color_slot(switch_tool=False)

    def _on_add_slot_from_bar(self) -> None:
        self.add_color_slot(switch_tool=True)

    def paint_with_any_fabric(self) -> int | None:
        """Open picker and auto-reuse or create a color role for the chosen fabric/color."""
        slot = int(self.slot_combo.currentData() or 1)
        cur = self._active_fabric_override or self._slot_fabrics.get(slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._fabrics,
            current_fabric=cur,
            current_color_hex=cur.color_hex if cur is not None else slot_default_color_hex(slot),
            stash_ids=self._stash_ids,
            title="Paint Any Fabric or Color (Auto-Role)",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        chosen = dlg.selected_fabric()
        if chosen is None:
            return None
        slot_num, created = resolve_or_create_slot_for_fabric(self._slot_fabrics, chosen)
        if not is_sketch_fabric(chosen):
            self._fabrics_by_name[chosen.name] = chosen
        if slot_num > self._slot_count:
            self._slot_count = slot_num
            self._rebuild_slot_controls(active_slot=slot_num)
        self._select_slot_chip(slot_num)
        self.canvas.rebuild()
        verb = "Created" if created else "Reused"
        self.hint_label.setText(f"{verb} Slot {slot_num}: {chosen.name}")
        return slot_num

    def rename_color_slot(self, slot: int, label: str) -> None:
        s = max(1, int(slot))
        cleaned = label.strip()
        if cleaned:
            self._slot_labels[s] = cleaned
        else:
            self._slot_labels.pop(s, None)
        self._sync_paint_ui()

    def merge_color_slot(self, source_slot: int, target_slot: int) -> bool:
        remap = merge_slots_remap([source_slot], target_slot)
        if not remap:
            return False
        changed = self._state.remap_color_slots(remap, clear_fabric_override=True)
        self._select_slot_chip(max(1, int(target_slot)))
        self.canvas.rebuild()
        self._sync_ui_from_state()
        self.hint_label.setText(f"Merged Slot {source_slot} into Slot {target_slot}.")
        return changed

    def reduce_color_slots(self, target_count: int) -> dict[int, int]:
        used = sorted({p.color_slot for p in self._state.pieces})
        slot_hexes = {
            s: (
                self._slot_fabrics[s].color_hex
                if s in self._slot_fabrics
                else slot_default_color_hex(s)
            )
            for s in used
        }
        remap = plan_slot_reduction(used, slot_hexes, target_count)
        if not remap:
            return {}
        self._state.remap_color_slots(remap, clear_fabric_override=True)
        cur = int(self.slot_combo.currentData() or 1)
        if cur in remap:
            self._select_slot_chip(remap[cur])
        self.canvas.rebuild()
        self._sync_ui_from_state()
        remaining_count = len({p.color_slot for p in self._state.pieces})
        self.hint_label.setText(
            f"Reduced {len(used)} color roles down to {remaining_count}."
        )
        return remap

    def _on_match_slot_fabric(self, slot: int) -> None:
        cur = self._slot_fabrics.get(slot)
        if cur is None or not self._fabrics:
            return
        dlg = MatchClosestFabricsDialog(
            target_color_hex=cur.color_hex,
            target_label=f"Slot {slot}: {cur.name}",
            library_fabrics=self._fabrics,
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

    def _on_reset_slots(self) -> None:
        self._slot_labels.clear()
        self._active_fabric_override = None
        for s_num in range(1, self._slot_count + 1):
            self._slot_fabrics[s_num] = make_sketch_fabric(
                slot_default_color_hex(s_num),
                slot_default_name(s_num),
            )
        self.canvas.rebuild()
        self._sync_paint_ui()

    def _on_quick_slot_combo_changed(self) -> None:
        slot = int(self.quick_slot_combo.currentData() or 1)
        self._select_slot_chip(slot)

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
                cur.color_hex if cur is not None else slot_default_color_hex(slot)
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

    def _on_snap_settings_changed(self, settings: object) -> None:
        from gracie_blue.geometry.drafting_grid import SnapSettings

        if isinstance(settings, SnapSettings):
            self.canvas.set_snap_settings(settings)

    def _on_grid_spec_changed(self, spec: object) -> None:
        from gracie_blue.geometry.drafting_grid import DraftingGridSpec

        if isinstance(spec, DraftingGridSpec):
            if spec.mode == "rectangular":
                divs = self.grid_combo.currentData()
                d_val = int(divs) if divs is not None else 8
                spec = DraftingGridSpec(mode="rectangular", cols=d_val, rows=d_val)
            self.canvas.set_grid_spec(spec)
            self._update_contextual_options(self.canvas._tool)

    def _on_grid_changed(self) -> None:
        from gracie_blue.geometry.drafting_grid import DraftingGridSpec

        divs = self.grid_combo.currentData()
        d_val = int(divs) if divs is not None else 0
        self.canvas.set_grid_divisions(d_val)
        if self.canvas._grid_spec.mode == "rectangular":
            self.canvas.set_grid_spec(
                DraftingGridSpec(mode="rectangular", cols=max(2, d_val), rows=max(2, d_val))
            )

    def _on_add_ruler_guide(self, orientation: str) -> None:
        from gracie_blue.ui.designer_common.precision_controls import prompt_add_ruler_guide

        guide = prompt_add_ruler_guide(
            self,
            orientation,
            width_in=self._state.width_in,
            height_in=self._state.height_in,
        )
        if guide is not None:
            self.canvas.add_ruler_guide(guide)

    def _on_hud_updated(
        self,
        pt_norm: object,
        snap_kind: str,
        anchor_norm: object,
        numeric_hint: str,
    ) -> None:
        self.hud_label.update_readout(
            pt_norm,  # type: ignore[arg-type]
            width_in=self._state.width_in,
            height_in=self._state.height_in,
            snap_kind=snap_kind,
            anchor_norm=anchor_norm,  # type: ignore[arg-type]
            numeric_hint=numeric_hint,
        )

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
        self.sections_panel.sync_from_state(
            self._state,
            active_section=lbl,
            available_sections=self._available_sections,
        )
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
            self, "Select Reference Tracing Photo or PDF", "", REFERENCE_FILE_FILTER
        )
        if not selected:
            return
        if Path(selected).suffix.lower() == ".pdf":
            res = prompt_pdf_reference(selected, show_true_scale_option=False, parent=self)
            if res is None:
                return
            selected = str(res[0])
        self.load_reference_photo(selected)

    def load_reference_photo(
        self, path: str, *, page_index: int = 0, dpi: int = 250
    ) -> bool:
        """Load a reference photo (or rasterized PDF page) and enter Adjust Photo mode."""
        target_path = path
        if Path(path).suffix.lower() == ".pdf":
            png_path, _, _ = render_pdf_page_to_png(path, page_index=page_index, dpi=dpi)
            target_path = str(png_path)
        ok = self.canvas.load_reference_image(
            target_path, opacity=self.ref_opacity_slider.value() / 100.0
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

    def _on_ref_visible_toggled(self, checked: bool) -> None:
        if self._syncing_ref_ui or not self.canvas.has_reference_photo:
            return
        self.canvas.set_reference_photo_visible(checked)

    def _on_toggle_ref_photo_hidden(self) -> None:
        if self._is_typing_in_input() or not self.canvas.has_reference_photo:
            return
        self.canvas.toggle_reference_photo_visible()
        self._sync_ref_controls()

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

    # ------------------------------------------------------------------
    # Sections Panel handlers (Layers-style Section Inspector)
    # ------------------------------------------------------------------

    def _on_panel_active_section_changed(self, sec_label: str) -> None:
        cleaned = sec_label.strip().upper()
        if not cleaned:
            return
        if cleaned not in self._available_sections:
            self.add_section(cleaned, switch_tool=False)
            return
        self._rebuild_section_controls(active_label=cleaned)
        self._sync_step_preview()

    def _on_panel_visibility_toggled(self, sec_label: str, visible: bool) -> None:
        cleaned = sec_label.strip().upper()
        currently_hidden = self._state.is_section_hidden(cleaned)
        if visible == currently_hidden:
            self._state.toggle_section_hidden(cleaned)
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_panel_lock_toggled(self, sec_label: str, locked: bool) -> None:
        cleaned = sec_label.strip().upper()
        currently_locked = self._state.is_section_locked(cleaned)
        if locked != currently_locked:
            self._state.toggle_section_locked(cleaned)
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_panel_solo_toggled(self, sec_label: str) -> None:
        cleaned = sec_label.strip().upper()
        self._state.set_section_solo(cleaned)
        self.canvas.rebuild()
        self._sync_ui_from_state()

    def _on_panel_section_renamed(self, sec_label: str, friendly_name: str) -> None:
        if self._state.set_section_name(sec_label, friendly_name):
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_panel_sections_reordered(self, new_order: list[str]) -> None:
        cur = str(self.section_combo.currentData() or "A")
        mapping = self._state.reorder_sections(new_order)
        if not mapping:
            self._sync_ui_from_state()
            return
        new_active = mapping.get(cur, cur)
        self._available_sections = list(self._state.section_labels()) or ["A"]
        self._rebuild_section_controls(active_label=new_active)
        self.canvas.rebuild()
        self._sync_ui_from_state()

    def _on_panel_section_merged(self, src_label: str, target_label: str) -> None:
        if self._state.merge_section_into(src_label, target_label):
            dst = target_label.strip().upper()
            self._available_sections = sorted(
                (set(self._available_sections) - {src_label.strip().upper()})
                | set(self._state.section_labels()),
                key=section_label_sort_key,
            ) or ["A"]
            self._rebuild_section_controls(active_label=dst)
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_panel_split_islands(self, sec_label: str) -> None:
        created = self._state.split_disconnected_islands(sec_label)
        if created:
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_panel_delete_section(self, sec_label: str, target_label: str) -> None:
        src = sec_label.strip().upper()
        tgt = target_label.strip().upper() or None
        if self._state.delete_or_reassign_section(src, tgt):
            self._available_sections = sorted(
                (set(self._available_sections) - {src}) | set(self._state.section_labels()),
                key=section_label_sort_key,
            ) or ["A"]
            next_active = tgt or (self._available_sections[0] if self._available_sections else "A")
            self._rebuild_section_controls(active_label=next_active)
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_panel_set_anchor(self, sec_label: str, piece_id: int) -> None:
        if self._state.set_anchor_piece(sec_label, piece_id):
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_panel_swap_piece_order(self, sec_label: str, id_a: int, id_b: int) -> None:
        if self._state.swap_piece_order(sec_label, id_a, id_b):
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_panel_move_piece_to_section(self, piece_id: int, target_label: str) -> None:
        if self._state.assign_section(piece_id, target_label):
            self.canvas.rebuild()
            self._sync_ui_from_state()

    def _on_symmetry_changed(self) -> None:
        mode = self.symmetry_combo.currentData()
        sym = mode if isinstance(mode, SymmetryMode) else SymmetryMode(str(mode or "none"))
        self.canvas.set_symmetry_mode(sym)

    def _on_piece_sampled(self, piece_id: int, sample_section: bool) -> None:
        piece = next((p for p in self._state.pieces if p.piece_id == piece_id), None)
        if piece is None:
            return
        slot = max(1, int(piece.color_slot))
        if slot > self._slot_count:
            self.add_color_slot(slot, switch_tool=False)
        for combo in (self.slot_combo, self.quick_slot_combo):
            idx = combo.findData(slot)
            if idx >= 0:
                combo.blockSignals(True)
                combo.setCurrentIndex(idx)
                combo.blockSignals(False)
        if 1 <= slot <= len(self.slot_chip_buttons):
            self.slot_chip_buttons[slot - 1].setChecked(True)

        if piece.fabric_name and piece.fabric_name in self._fabrics_by_name:
            self._active_fabric_override = self._fabrics_by_name[piece.fabric_name]
        else:
            sfab = self._slot_fabrics.get(slot)
            self._active_fabric_override = (
                sfab if (sfab is not None and not is_sketch_fabric(sfab)) else None
            )
        self._sync_paint_ui()

        if sample_section:
            sec = piece.section_label.strip().upper() or "A"
            if sec not in self._available_sections:
                self._available_sections = sorted(
                    set(self._available_sections) | {sec},
                    key=section_label_sort_key,
                )
            self._rebuild_section_controls(active_label=sec)
            self._sync_ui_from_state()

        if self.canvas._tool == FPPEditorTool.EYEDROPPER:
            self.set_tool(
                FPPEditorTool.ASSIGN_SECTION if sample_section else FPPEditorTool.PAINT_FABRIC
            )
