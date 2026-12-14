from __future__ import annotations

from dataclasses import replace as dc_replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog,
    QFileDialog,
    QInputDialog,
    QListWidgetItem,
    QMessageBox,
)

from gracie_blue.models import Fabric, StashCutKind, StashItem, normalize_hex_color
from gracie_blue.operations.stash_planner import parse_stash_shorthand
from gracie_blue.storage.library.fabrics import _UNSET
from gracie_blue.storage.swatches import (
    SwatchStore,
    analyze_hex_color,
    export_fabrics_csv,
    export_fabrics_json,
)
from gracie_blue.ui.color_harmony_dialog import HeroPaletteDialog
from gracie_blue.ui.fabric_manager.modes import FabricManagerMode
from gracie_blue.ui.stash_dialog import StashManagerDialog
from gracie_blue.ui.swatch_importer import BatchImportFabricsDialog, SwatchImportDialog
from gracie_blue.ui.textures import clear_texture_cache


class FabricManagerActionsMixin:
    """Editing, undo/redo, batch actions, deletion, stash quick-add, and import/export."""

    # ------------------------------------------------------------------
    # Dirty tracking & Save / Undo / Redo
    # ------------------------------------------------------------------

    def _mark_inspector_dirty(self, *_args: object) -> None:
        if self._loading_inspector or self._current_fabric is None:
            return
        self._inspector_dirty = True
        self._sync_footer_action_buttons()

    def _sync_footer_action_buttons(self) -> None:
        fab = self._current_fabric
        has_single = fab is not None and fab.source_library_id is not None
        self.save_btn.setEnabled(has_single and self._inspector_dirty)
        self.save_as_new_btn.setVisible(has_single)
        self.save_as_new_btn.setEnabled(has_single)
        self.use_btn.setEnabled(has_single)
        self.btn_undo.setEnabled(bool(self._undo_stack))
        self.btn_redo.setEnabled(bool(self._redo_stack))

        sel_count = len(self.selected_fabrics())
        self.btn_duplicate.setEnabled(sel_count >= 1)
        self.btn_delete.setEnabled(sel_count >= 1)

    def _build_edited_fabric(self, base: Fabric) -> Fabric:
        name = self.edit_name.text().strip() or base.name
        mfr = self.edit_manufacturer.currentText().strip() or None
        coll = self.edit_collection.currentText().strip() or None
        ftype = str(self.edit_type.currentData() or base.fabric_type)
        raw_hex = self.edit_hex.text().strip()
        hex_str = normalize_hex_color(raw_hex) if raw_hex else base.color_hex
        if hex_str.upper() != base.color_hex.upper():
            hue, val = analyze_hex_color(hex_str)
        else:
            hue, val = base.color_hue, base.color_value
        tags = [t.strip() for t in self.edit_tags.text().split(",") if t.strip()]
        notes = self.edit_notes.toPlainText().strip() or None
        return dc_replace(
            base,
            name=name,
            manufacturer=mfr,
            collection=coll,
            fabric_type=ftype,
            color_hex=hex_str,
            color_hue=hue,
            color_value=val,
            width_in=float(self.edit_width_spin.value()),
            swatch_scale_in=float(self.edit_scale_spin.value()),
            is_favorite=self.edit_favorite_check.isChecked(),
            tags=tags,
            notes=notes,
        )

    def _push_undo_entry(
        self,
        label: str,
        before: list[Fabric],
        after: list[Fabric],
    ) -> None:
        self._undo_stack.append((label, before, after))
        if len(self._undo_stack) > 40:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._sync_footer_action_buttons()

    def _on_undo(self) -> None:
        if not self._undo_stack:
            return
        label, before, after = self._undo_stack.pop()
        for fab in before:
            if fab.source_library_id is not None and self._repo.get_fabric(fab.source_library_id):
                self._repo.update_fabric(fab)
        self._redo_stack.append((label, before, after))
        self._reload_library(
            select_ids=[f.source_library_id for f in before if f.source_library_id]
        )
        self.library_changed.emit()
        self.hint_label.setText(f"Undid: {label}")

    def _on_redo(self) -> None:
        if not self._redo_stack:
            return
        label, before, after = self._redo_stack.pop()
        for fab in after:
            if fab.source_library_id is not None and self._repo.get_fabric(fab.source_library_id):
                self._repo.update_fabric(fab)
        self._undo_stack.append((label, before, after))
        self._reload_library(select_ids=[f.source_library_id for f in after if f.source_library_id])
        self.library_changed.emit()
        self.hint_label.setText(f"Redid: {label}")

    def _save_current_fabric_edits(self) -> Fabric | None:
        base = self._current_fabric
        if base is None or base.source_library_id is None:
            return None
        try:
            candidate = self._build_edited_fabric(base)
            saved = self._repo.update_fabric(candidate)
        except Exception as exc:
            QMessageBox.warning(self, "Cannot Save Fabric", str(exc))
            return None

        self._push_undo_entry(f"Edit {saved.name}", [base], [saved])
        self._inspector_dirty = False
        self._reload_library(
            select_ids=[saved.source_library_id] if saved.source_library_id else None
        )
        self.fabric_updated.emit(saved)
        self.library_changed.emit()
        self.hint_label.setText(f"Saved changes to '{saved.name}'")
        return saved

    def _save_current_as_new(self) -> Fabric | None:
        base = self._current_fabric
        if base is None:
            return None
        edited = self._build_edited_fabric(base)
        existing_lower = {f.name.lower() for f in self._repo.list_fabrics()}
        new_name = edited.name
        if new_name.lower() in existing_lower:
            stem = f"{edited.name} Copy"
            new_name = stem
            idx = 2
            while new_name.lower() in existing_lower:
                new_name = f"{stem} {idx}"
                idx += 1
        created = self._repo.add_fabric(
            dc_replace(edited, source_library_id=None, created_at=None, name=new_name)
        )
        self._inspector_dirty = False
        self._reload_library(
            select_ids=[created.source_library_id] if created.source_library_id else None
        )
        self.library_changed.emit()
        self.hint_label.setText(f"Saved new fabric '{created.name}'")
        return created

    def _on_use_on_quilt(self) -> None:
        fab = self._current_fabric
        if fab is None:
            return
        if self._inspector_dirty:
            saved = self._save_current_fabric_edits()
            if saved is None:
                return
            fab = saved
        self.fabric_use_requested.emit(fab)
        self.accept()

    # ------------------------------------------------------------------
    # Duplicate, Batch Edit, Merge, Delete
    # ------------------------------------------------------------------

    def _on_duplicate_selected(self) -> None:
        selected = [f for f in self.selected_fabrics() if f.source_library_id is not None]
        if not selected:
            return
        created_ids: list[int] = []
        for fab in selected:
            assert fab.source_library_id is not None
            copy_fab = self._repo.duplicate_fabric(fab.source_library_id)
            if copy_fab.source_library_id is not None:
                created_ids.append(copy_fab.source_library_id)
        self._reload_library(select_ids=created_ids)
        self.library_changed.emit()
        self.hint_label.setText(f"Duplicated {len(created_ids)} fabric(s)")

    def _on_apply_batch_edits(self) -> None:
        selected = [f for f in self.selected_fabrics() if f.source_library_id is not None]
        if len(selected) < 2:
            return
        ids = [f.source_library_id for f in selected if f.source_library_id is not None]
        before = [dc_replace(f, tags=list(f.tags)) for f in selected]

        mfr: object = (
            self.batch_mfr_edit.text().strip() or None
            if self.chk_batch_mfr.isChecked()
            else _UNSET
        )
        coll: object = (
            self.batch_coll_edit.text().strip() or None
            if self.chk_batch_coll.isChecked()
            else _UNSET
        )
        ftype: object = (
            str(self.batch_type_combo.currentData()) if self.chk_batch_type.isChecked() else _UNSET
        )
        wof: object = (
            float(self.batch_wof_spin.value()) if self.chk_batch_wof.isChecked() else _UNSET
        )
        scale: object = (
            float(self.batch_scale_spin.value()) if self.chk_batch_scale.isChecked() else _UNSET
        )
        fav: object = (
            bool(self.batch_fav_combo.currentData()) if self.chk_batch_fav.isChecked() else _UNSET
        )
        add_tags = (
            [t.strip() for t in self.batch_add_tags_edit.text().split(",") if t.strip()]
            if self.chk_batch_add_tags.isChecked()
            else None
        )
        rem_tags = (
            [t.strip() for t in self.batch_rem_tags_edit.text().split(",") if t.strip()]
            if self.chk_batch_rem_tags.isChecked()
            else None
        )

        count = self._repo.bulk_update_fabrics(
            ids,
            manufacturer=mfr,
            collection=coll,
            fabric_type=ftype,
            width_in=wof,
            swatch_scale_in=scale,
            is_favorite=fav,
            add_tags=add_tags,
            remove_tags=rem_tags,
        )
        if count > 0:
            after = [f for fid in ids if (f := self._repo.get_fabric(fid)) is not None]
            self._push_undo_entry(f"Batch Edit ({count} fabrics)", before, after)
            self._reload_library(select_ids=ids)
            for fab in after:
                self.fabric_updated.emit(fab)
            self.library_changed.emit()
            self.hint_label.setText(f"Updated {count} fabric(s)")

    def _on_merge_selected(self) -> None:
        selected = [f for f in self.selected_fabrics() if f.source_library_id is not None]
        if len(selected) < 2:
            return
        names = [f"{f.name} ({f.color_hex})" for f in selected]
        chosen, ok = QInputDialog.getItem(
            self,
            "Merge Fabrics",
            "Choose which fabric record to KEEP (stash, tags, and favorites will be combined):",
            names,
            0,
            False,
        )
        if not ok:
            return
        idx = names.index(chosen)
        keep_fab = selected[idx]
        assert keep_fab.source_library_id is not None
        merge_ids = [
            f.source_library_id
            for f in selected
            if f.source_library_id is not None and f.source_library_id != keep_fab.source_library_id
        ]
        merged = self._repo.merge_fabrics(keep_fab.source_library_id, merge_ids)
        if merged > 0:
            for mid in merge_ids:
                self._pinned_ids.discard(mid)
            self._reload_library(select_ids=[keep_fab.source_library_id])
            self.fabrics_deleted.emit(merge_ids)
            self.library_changed.emit()
            self.stash_changed.emit()
            self.hint_label.setText(f"Merged {merged} fabric(s) into '{keep_fab.name}'")

    def _on_delete_selected(self) -> None:
        self.delete_selected_fabrics(confirm=True)

    def delete_selected_fabrics(self, *, confirm: bool = True) -> int:
        selected = [f for f in self.selected_fabrics() if f.source_library_id is not None]
        if not selected:
            return 0
        ids = [f.source_library_id for f in selected if f.source_library_id is not None]
        had_stash = any(self._stash_yards.get(fid, 0.0) > 1e-6 for fid in ids)

        if confirm:
            total_stash = sum(self._stash_yards.get(fid, 0.0) for fid in ids)
            in_quilt_count = sum(1 for fid in ids if fid in self._doc_fabric_lib_ids)
            lines = [
                f"Delete '{selected[0].name}' from your fabric library?"
                if len(selected) == 1
                else f"Delete {len(selected)} selected fabrics from your fabric library?"
            ]
            if total_stash > 1e-6:
                lines.append(
                    f"Warning: {total_stash:.2f} eq. yd of Personal Stash entries "
                    "will also be removed."
                )
            if in_quilt_count > 0:
                lines.append(
                    "Quilts currently using these fabrics will keep their own local snapshot."
                )
            reply = QMessageBox.question(
                self,
                "Delete Fabric(s)",
                "\n\n".join(lines),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return 0

        deleted = self._repo.delete_fabrics_bulk(ids)
        if deleted > 0:
            for fid in ids:
                self._pinned_ids.discard(fid)
            self._inspector_dirty = False
            self._reload_library()
            self.fabrics_deleted.emit(ids)
            self.library_changed.emit()
            if had_stash:
                self.stash_changed.emit()
            self.hint_label.setText(f"Deleted {deleted} fabric(s) from library")
        return deleted

    # ------------------------------------------------------------------
    # Swatch calibration, color picker, import & export
    # ------------------------------------------------------------------

    def _on_pick_solid_color(self) -> None:
        fab = self._current_fabric
        if fab is None:
            return
        cur = QColor(self.edit_hex.text().strip() or fab.color_hex)
        chosen = QColorDialog.getColor(cur, self, "Choose Fabric Color")
        if chosen.isValid():
            self.edit_hex.setText(chosen.name().upper())
            self._mark_inspector_dirty()
            self._refresh_swatch_preview_only()

    def _on_calibrate_current_image(self) -> None:
        fab = self._current_fabric
        if fab is None or fab.source_library_id is None:
            return
        store = self._swatch_store if self._swatch_store is not None else SwatchStore()
        dlg = SwatchImportDialog(self, initial_fabric=fab)
        if dlg.exec() != SwatchImportDialog.DialogCode.Accepted:
            return
        rebuilt = dlg.build_fabric(store)
        updated = self._repo.update_fabric(rebuilt)
        clear_texture_cache()
        self._push_undo_entry(f"Calibrate {updated.name}", [fab], [updated])
        self._reload_library(
            select_ids=[updated.source_library_id] if updated.source_library_id else None
        )
        self.fabric_updated.emit(updated)
        self.library_changed.emit()

    def _on_import_single_fabric(self) -> None:
        store = self._swatch_store if self._swatch_store is not None else SwatchStore()
        dlg = SwatchImportDialog(self)
        if dlg.exec() != SwatchImportDialog.DialogCode.Accepted:
            return
        saved = self._repo.add_fabric(dlg.build_fabric(store))
        if saved.source_library_id is not None:
            si = dlg.build_stash_item(saved.source_library_id)
            if si is not None:
                self._repo.add_stash_item(si)
                self.stash_changed.emit()
            self._reload_library(select_ids=[saved.source_library_id])
        else:
            self._reload_library()
        self.library_changed.emit()
        self.hint_label.setText(f"Imported '{saved.name}'")

    def _on_batch_import_fabrics(self) -> None:
        store = self._swatch_store if self._swatch_store is not None else SwatchStore()
        dlg = BatchImportFabricsDialog(self)
        if dlg.exec() != BatchImportFabricsDialog.DialogCode.Accepted:
            return
        try:
            imported = dlg.run_import(store)
        except Exception as exc:
            QMessageBox.critical(self, "Batch Import Failed", str(exc))
            return
        if not imported:
            return
        count = self._repo.add_fabrics_bulk(imported)
        if dlg.also_add_stash_check.isChecked():
            by_name = {
                f.name.lower(): f
                for f in self._repo.list_fabrics()
                if f.source_library_id is not None
            }
            for fab in imported:
                match = by_name.get(fab.name.lower())
                if match is not None and match.source_library_id is not None:
                    si = dlg.build_batch_stash_item(match.source_library_id)
                    if si is not None:
                        self._repo.add_stash_item(si)
            self.stash_changed.emit()
        self._reload_library()
        self.library_changed.emit()
        self.hint_label.setText(f"Batch imported {count} fabric(s)")

    def _on_export_selected(self) -> None:
        selected = self.selected_fabrics()
        target = selected if selected else self._filtered_fabrics
        self._export_fabric_list(target)

    def _on_export_visible(self) -> None:
        selected = self.selected_fabrics()
        target = selected if len(selected) > 1 else self._filtered_fabrics
        self._export_fabric_list(target)

    def _export_fabric_list(self, fabrics: list[Fabric]) -> None:
        if not fabrics:
            return
        path_str, chosen_filter = QFileDialog.getSaveFileName(
            self,
            "Export Fabrics Catalog",
            "fabrics_catalog.csv",
            "CSV Color Card (*.csv);;JSON Catalog (*.json)",
        )
        if not path_str:
            return
        out_path = Path(path_str)
        use_json = out_path.suffix.lower() == ".json" or "JSON" in chosen_filter
        if use_json and out_path.suffix.lower() != ".json":
            out_path = out_path.with_suffix(".json")
        elif not use_json and out_path.suffix.lower() != ".csv":
            out_path = out_path.with_suffix(".csv")
        text = export_fabrics_json(fabrics) if use_json else export_fabrics_csv(fabrics)
        out_path.write_text(text, encoding="utf-8")
        self.hint_label.setText(f"Exported {len(fabrics)} fabric(s) to {out_path.name}")

    # ------------------------------------------------------------------
    # Stash & Color Intelligence actions
    # ------------------------------------------------------------------

    def _on_quick_stash_add_current(
        self,
        cut_kind: StashCutKind,
        width_in: float,
        length_in: float,
    ) -> None:
        fab = self._current_fabric
        if fab is None or fab.source_library_id is None:
            return
        saved = self._repo.add_stash_item(
            StashItem(
                fabric_id=fab.source_library_id,
                cut_kind=cut_kind,
                width_in=max(1.0, float(width_in)),
                length_in=max(0.5, float(length_in)),
                quantity=1,
            )
        )
        self._reload_library(select_ids=[fab.source_library_id])
        self.stash_changed.emit()
        self.hint_label.setText(f"Added to stash: {fab.name} ({saved.display_summary()})")

    def _on_remove_selected_stash_item(self) -> None:
        item = self.single_stash_list.currentItem()
        if item is None:
            return
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid is None:
            return
        if self._repo.delete_stash_item(int(sid)):
            fab = self._current_fabric
            self._reload_library(
                select_ids=[fab.source_library_id] if (fab and fab.source_library_id) else None
            )
            self.stash_changed.emit()

    def _on_shorthand_stash_add(self) -> None:
        line = self.stash_shorthand_edit.text().strip()
        if not line:
            return
        try:
            parsed = parse_stash_shorthand(line, self._all_fabrics)
            saved = self._repo.add_stash_item(parsed.to_stash_item())
        except Exception as exc:
            self.stash_shorthand_feedback.setText(str(exc))
            return
        self.stash_shorthand_edit.clear()
        self.stash_shorthand_feedback.setText(
            f"Added: {parsed.fabric.name} ({saved.display_summary()})"
        )
        self._reload_library(
            select_ids=[parsed.fabric.source_library_id]
            if parsed.fabric.source_library_id
            else None
        )
        self.stash_changed.emit()

    def _on_open_full_stash(self) -> None:
        fab = self._current_fabric
        init_id = fab.source_library_id if fab is not None else None
        dlg = StashManagerDialog(self._repo, initial_fabric_id=init_id, parent=self)
        dlg.stash_changed.connect(self._on_external_stash_mutated)
        dlg.exec()
        self._on_external_stash_mutated()

    def _on_external_stash_mutated(self) -> None:
        fab = self._current_fabric
        self._reload_library(
            select_ids=[fab.source_library_id] if (fab and fab.source_library_id) else None
        )
        self.stash_changed.emit()

    def _on_extract_hero_palette(self) -> None:
        fab = self._current_fabric
        if fab is None:
            return
        dlg = HeroPaletteDialog(
            fab,
            self._all_fabrics,
            stash_ids=set(self._stash_yards.keys()),
            parent=self,
        )
        dlg.fabric_selected_for_palette.connect(self.select_fabric_by_name)
        dlg.exec()

    def _on_closest_item_clicked(self, item: QListWidgetItem) -> None:
        fid = item.data(Qt.ItemDataRole.UserRole)
        if fid is not None:
            self.select_fabric_by_id(int(fid))

    def _on_closest_item_double_clicked(self, item: QListWidgetItem) -> None:
        fid = item.data(Qt.ItemDataRole.UserRole)
        if fid is not None:
            self._pin_fabric_ids([int(fid)])
            self.set_mode(FabricManagerMode.COMPARE)

    def _on_toggle_pin_compare(self, checked: bool) -> None:
        fab = self._current_fabric
        if fab is None or fab.source_library_id is None:
            return
        fid = fab.source_library_id
        if checked:
            self._pin_fabric_ids([fid])
        else:
            self._pinned_ids.discard(fid)
        self.btn_pin_compare.setText("Pinned in Compare ✓" if checked else "Pin to Compare")
        self._refresh_compare_board()

    def _on_compare_selected(self) -> None:
        ids = [
            f.source_library_id
            for f in self.selected_fabrics()
            if f.source_library_id is not None
        ]
        if ids:
            self._pin_fabric_ids(ids)
        self.set_mode(FabricManagerMode.COMPARE)

    def _pin_fabric_ids(self, ids: list[int]) -> None:
        for fid in ids:
            self._pinned_ids.add(fid)
        self._refresh_compare_board()
