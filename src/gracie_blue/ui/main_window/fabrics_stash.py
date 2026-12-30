from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
    StashCutKind,
    StashItem,
)
from gracie_blue.operations import (
    PrecutQuiltPlan,
    StashColorwayProposal,
    apply_stash_proposal_as_colorway,
    compare_yardage_with_stash,
    compute_quilt_value_distribution,
    estimate_yardage,
    swap_fabric_in_document,
)
from gracie_blue.ui.color_harmony_dialog import HeroPaletteDialog
from gracie_blue.ui.dialogs import (
    SketchMatcherDialog,
    create_new_quilt_document,
)
from gracie_blue.ui.fabric_color_picker import (
    MatchClosestFabricsDialog,
)
from gracie_blue.ui.stash_dialog import StashManagerDialog
from gracie_blue.ui.stash_planner_dialog import SmartStashPlannerDialog
from gracie_blue.ui.swatch_importer import BatchImportFabricsDialog, SwatchImportDialog


class MainWindowFabricsStashMixin:
    """MainWindowFabricsStashMixin for MainWindow."""

    def _should_auto_switch_tool(self) -> bool:
        if not self._ui_ready or self._refreshing_palette or self._sampling_eyedropper:
            return False
        active = self.canvas.active_tool
        if active.value in ("eyedropper", "draw_freeform"):
            return False
        return True

    def _on_palette_block_selected(self, block: Block) -> None:
        self.tool_options.set_selected_block_name(block.name)
        self.tool_options.set_active_fpp_suggested_size(None)
        self._sync_grid_mode_ui()
        if self.tool_options.modular_grid_mode:
            eff_sugg = block.effective_suggested_size_in()
            if eff_sugg is not None:
                self.tool_options.modular_width_spin.setValue(eff_sugg[0])
                self.tool_options.modular_height_spin.setValue(eff_sugg[1])
            elif block.is_rectangular or block.is_polygon_block:
                cur_w = self.tool_options.modular_width_spin.value()
                new_h = max(1.0, min(60.0, round((cur_w / block.aspect_ratio) * 4.0) / 4.0))
                self.tool_options.modular_height_spin.setValue(new_h)
        if self._should_auto_switch_tool() and self.canvas.active_tool.value != "place_block":
            from gracie_blue.ui.canvas import CanvasTool

            self.set_tool(CanvasTool.PLACE_BLOCK)
        self._refresh_place_block_coloring_bar()
        if hasattr(self, "_refresh_block_fpp_properties"):
            self._refresh_block_fpp_properties()

    def _on_palette_fpp_selected(self, pattern: FPPPattern) -> None:
        self.tool_options.set_selected_fpp_name(pattern.name)
        self.tool_options.set_active_fpp_suggested_size(
            (pattern.width_in, pattern.height_in),
            reset_to_suggested=True,
        )
        self.tool_options.freeform_size_spin.setValue(max(1.0, pattern.width_in))
        self._sync_grid_mode_ui()
        if self._should_auto_switch_tool() and self.canvas.active_tool.value != "place_block":
            from gracie_blue.ui.canvas import CanvasTool

            self.set_tool(CanvasTool.PLACE_BLOCK)
        self._refresh_place_block_coloring_bar()
        if hasattr(self, "_refresh_block_fpp_properties"):
            self._refresh_block_fpp_properties()

    def _on_palette_tab_changed(self) -> None:
        if self.palette.upper_tabs.currentIndex() == 1:
            pat = self.palette.selected_fpp_pattern()
            if pat is not None:
                self._on_palette_fpp_selected(pat)
                return
        blk = self.palette.selected_block()
        if blk is not None:
            self._on_palette_block_selected(blk)
        else:
            self._refresh_place_block_coloring_bar()

    def _on_tool_options_fpp_selected(self, name: str) -> None:
        self.palette.upper_tabs.setCurrentIndex(1)
        self.palette.select_fpp_pattern_by_name(name)
        pat = self.palette.selected_fpp_pattern()
        if pat is not None:
            self._on_palette_fpp_selected(pat)

    def _on_palette_fabric_selected(self, fabric: Fabric) -> None:
        self.tool_options.set_selected_fabric_name(fabric.name)
        # Keep Slot 1 live with the active fabric selection while preserving custom Slots 2..N
        active_block = self.palette.active_placeable_block()
        if active_block is not None and active_block.name in self._place_slot_overrides:
            slots = active_block.color_slots()
            if slots:
                self._place_slot_overrides[active_block.name][slots[0]] = fabric
        self._refresh_place_block_coloring_bar()
        if self._should_auto_switch_tool() and self.canvas.active_tool.value != "recolor":
            from gracie_blue.ui.canvas import CanvasTool

            self.set_tool(CanvasTool.RECOLOR)

    def _refresh_palette(self) -> None:
        self._refreshing_palette = True
        try:
            self._refresh_palette_impl()
        finally:
            self._refreshing_palette = False

    def _refresh_palette_impl(self) -> None:
        blocks = list(self._library_repo.list_blocks())
        known_block_ids = {
            b.source_library_id for b in blocks if b.source_library_id is not None
        }
        known_block_names = {b.name for b in blocks}
        for doc_block in self._document.blocks.values():
            if doc_block.is_fpp:
                continue
            if (
                doc_block.source_library_id not in known_block_ids
                and doc_block.name not in known_block_names
            ):
                blocks.append(doc_block)
                known_block_names.add(doc_block.name)

        fabrics = list(self._library_repo.list_fabrics())
        known_fabric_ids = {
            f.source_library_id for f in fabrics if f.source_library_id is not None
        }
        known_fabric_names = {f.name for f in fabrics}
        extra_doc_fabrics: list[Fabric] = []
        for doc_fabric in self._document.fabrics.values():
            if (
                doc_fabric.source_library_id not in known_fabric_ids
                and doc_fabric.name not in known_fabric_names
            ):
                fabrics.append(doc_fabric)
                extra_doc_fabrics.append(doc_fabric)
                known_fabric_names.add(doc_fabric.name)

        doc_lib_ids = {
            f.source_library_id
            for f in self._document.fabrics.values()
            if f.source_library_id is not None
        }
        # Use direct SQLite FTS5 queries when no detached doc-only fabrics are present
        self.palette.set_library_context(
            self._library_repo if not extra_doc_fabrics else None,
            document_fabric_ids=doc_lib_ids,
        )
        fpp_patterns = self._library_repo.list_fpp_patterns()
        self.palette.set_assets(blocks, fabrics)
        self.palette.set_fpp_patterns(fpp_patterns)
        self.refresh_stash_indicators()
        if hasattr(self, "refresh_saved_palettes"):
            self.refresh_saved_palettes()
        if hasattr(self, "refresh_applique_motifs"):
            self.refresh_applique_motifs()
        sel_block = self.palette.selected_block()
        sel_fpp = (
            self.palette.selected_fpp_pattern()
            if self.palette.upper_tabs.currentIndex() == 1
            else None
        )
        sel_fabric = self.palette.selected_fabric()
        self.tool_options.set_assets(
            blocks,
            fabrics,
            fpp_patterns=fpp_patterns,
            selected_block_name=sel_block.name if sel_block else None,
            selected_fabric_name=sel_fabric.name if sel_fabric else None,
            selected_fpp_name=sel_fpp.name if sel_fpp else None,
        )
        self.properties_panel.set_assets(blocks, fabrics, fpp_patterns=fpp_patterns)
        self._refresh_properties_panel()

    def add_fabric_to_library(self, fabric: Fabric) -> Fabric:
        """Save a new fabric swatch into library.db and select it in the palette."""
        saved = self._library_repo.add_fabric(fabric)
        self._refresh_palette()
        self.palette.select_fabric_by_name(saved.name)
        self.statusBar().showMessage(f"Added fabric '{saved.name}'", 2500)
        return saved

    def batch_add_fabrics_to_library(self, fabrics: list[Fabric]) -> int:
        """Bulk-insert fabrics into library.db in a single transaction and refresh palette."""
        count = self._library_repo.add_fabrics_bulk(fabrics)
        if count > 0:
            self._refresh_palette()
            self.statusBar().showMessage(f"Imported {count} fabric(s) into library", 3500)
        return count

    def refresh_stash_indicators(self) -> None:
        """Refresh inline stash yardage badges, In-My-Stash filter, and live Stash Usage Meter."""
        self.palette.set_stash_summary(self._library_repo.stash_summary_by_fabric())
        self.update_live_stash_meter()

    def update_live_stash_meter(self) -> None:
        """Update the live status-bar Value Distribution Bar and Stash Usage Meter."""
        report = estimate_yardage(
            self._document,
            waste_factor=1.0 + self.preferences.default_waste_buffer_pct / 100.0,
        )
        self.value_distribution_bar.set_distribution(
            compute_quilt_value_distribution(self._document, report=report)
        )
        is_dark = getattr(self, "_theme", "light") == "dark"
        if not report.entries:
            self.stash_meter_button.setText("Stash: —")
            border_col = "#505666" if is_dark else "#D6D3CD"
            self.stash_meter_button.setStyleSheet(
                f"QPushButton {{ padding: 1px 8px; border-radius: 4px; font-weight: 600; "
                f"border: 1px solid {border_col}; }}"
            )
            return

        comp = compare_yardage_with_stash(self._document, report, self._library_repo)
        total = len(comp.items)
        covered = sum(1 for item in comp.items if item.status == "sufficient")
        short = sum(1 for item in comp.items if item.status == "short")

        if covered == total:
            bg, fg, bdr = (
                ("#14532D", "#BBF7D0", "#22C55E")
                if is_dark
                else ("#DCFCE7", "#166534", "#86EFAC")
            )
            label = f"Stash: {covered}/{total} covered"
        elif covered > 0 or short > 0:
            bg, fg, bdr = (
                ("#78350F", "#FDE68A", "#F59E0B")
                if is_dark
                else ("#FEF3C7", "#92400E", "#FCD34D")
            )
            label = f"Stash: {covered}/{total} covered"
        else:
            bg, fg, bdr = (
                ("#7F1D1D", "#FECACA", "#EF4444")
                if is_dark
                else ("#FEE2E2", "#991B1B", "#FCA5A5")
            )
            label = f"Stash: 0/{total} covered"

        self.stash_meter_button.setText(label)
        self.stash_meter_button.setStyleSheet(
            f"QPushButton {{ background-color: {bg}; color: {fg}; "
            f"border: 1px solid {bdr}; padding: 1px 8px; border-radius: 4px; font-weight: 600; }}"
        )

    def _on_quick_stash_add(
        self,
        fabric: object,
        cut_kind: str,
        width_in: float,
        length_in: float,
        quantity: int,
    ) -> None:
        if not isinstance(fabric, Fabric) or fabric.source_library_id is None:
            return
        resolved_kind: StashCutKind = cut_kind  # type: ignore[assignment]
        saved = self._library_repo.add_stash_item(
            StashItem(
                fabric_id=fabric.source_library_id,
                cut_kind=resolved_kind,
                width_in=width_in,
                length_in=length_in,
                quantity=max(1, quantity),
            )
        )
        self.refresh_stash_indicators()
        self.statusBar().showMessage(
            f"Added to stash: {fabric.name} ({saved.display_summary()})", 3000
        )

    def _on_extract_hero_palette(self, fabric: object) -> None:
        if not isinstance(fabric, Fabric):
            self.statusBar().showMessage("Select a fabric swatch first.", 2500)
            return
        dialog = HeroPaletteDialog(
            fabric,
            self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            library_repo=self._library_repo,
            parent=self,
        )
        dialog.fabric_selected_for_palette.connect(self.palette.select_fabric_by_name)
        dialog.palette_saved.connect(lambda _p: self.refresh_saved_palettes())
        dialog.exec()

    def _on_find_closest_fabric(self, fabric: object) -> None:
        if not isinstance(fabric, Fabric):
            self.statusBar().showMessage("Select a color or fabric swatch first.", 2500)
            return
        dialog = MatchClosestFabricsDialog(
            target_color_hex=fabric.color_hex,
            target_label=fabric.name,
            library_fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            exclude_name=None if fabric.fabric_type == "sketch" else fabric.name,
            accept_button_text="Select Matched Fabric",
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dialog.exec() != MatchClosestFabricsDialog.DialogCode.Accepted:
            return
        matched = dialog.selected_fabric()
        if matched is None:
            return
        self.palette.select_fabric_by_name(matched.name)
        # If the source color/fabric is currently used in the quilt, offer to swap it everywhere
        matching_doc_ids = [
            fid
            for fid, existing in self._document.fabrics.items()
            if existing.name == fabric.name
            and existing.color_hex.upper() == fabric.color_hex.upper()
        ]
        if matching_doc_ids:
            reply = QMessageBox.question(
                self,
                "Replace On Quilt?",
                f"Selected '{matched.name}' in the Fabrics tab.\n\n"
                f"Also replace all uses of '{fabric.name}' across this quilt with "
                f"'{matched.name}'?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if reply == QMessageBox.StandardButton.Yes:
                new_key = self._ensure_document_fabric_key(matched)
                changed = 0
                for old_fid in matching_doc_ids:
                    if old_fid != new_key:
                        changed += swap_fabric_in_document(
                            self._document, old_fid, new_key
                        ).changed_count
                if changed:
                    self.canvas.rebuild()
                    self._mark_modified(f"Match Fabric ({matched.name})")
                    self.statusBar().showMessage(
                        f"Swapped {changed} patch(es) from '{fabric.name}' to '{matched.name}'",
                        3500,
                    )
                    return
        self.statusBar().showMessage(f"Selected closest fabric: {matched.name}", 3000)

    def _on_match_quilt_sketch_colors(self) -> None:
        dialog = SketchMatcherDialog(
            self._document,
            library_fabrics=self._library_repo.list_fabrics(),
            stash_yards_by_lib_id=self._library_repo.stash_summary_by_fabric(),
            parent=self,
        )
        if dialog.exec() != SketchMatcherDialog.DialogCode.Accepted:
            return
        if dialog.matched_solids_to_save:
            existing_sigs = {
                (f.name.lower(), (f.manufacturer or "").lower(), f.color_hex.upper())
                for f in self._library_repo.list_fabrics()
            }
            for fab in dialog.matched_solids_to_save:
                sig = (fab.name.lower(), (fab.manufacturer or "").lower(), fab.color_hex.upper())
                if sig not in existing_sigs:
                    self.add_fabric_to_library(fab)
                    existing_sigs.add(sig)
        if dialog.replacements_applied > 0:
            self._mark_modified_and_redraw("Match Sketch Colors to Fabrics")
            self.statusBar().showMessage(
                f"Matched {dialog.replacements_applied} sketch color(s) to real fabrics.",
                4000,
            )

    def _on_manage_stash(self, fabric: Fabric | None = None) -> None:
        selected = fabric if isinstance(fabric, Fabric) else self.palette.selected_fabric()
        init_id = selected.source_library_id if selected is not None else None
        dialog = StashManagerDialog(
            self._library_repo,
            initial_fabric_id=init_id,
            parent=self,
        )
        dialog.stash_changed.connect(self.refresh_stash_indicators)
        dialog.exec()
        self.refresh_stash_indicators()

    def _on_add_fabric(self) -> None:
        dialog = SwatchImportDialog(self)
        if dialog.exec() == SwatchImportDialog.DialogCode.Accepted:
            saved = self.add_fabric_to_library(dialog.build_fabric(self._swatch_store))
            if saved.source_library_id is not None:
                stash_item = dialog.build_stash_item(saved.source_library_id)
                if stash_item is not None:
                    self._library_repo.add_stash_item(stash_item)
                    self.refresh_stash_indicators()

    def _on_batch_import_fabrics(self, *, initial_folder: str = "") -> None:
        dialog = BatchImportFabricsDialog(self, initial_folder=initial_folder)
        if dialog.exec() != BatchImportFabricsDialog.DialogCode.Accepted:
            return
        try:
            imported = dialog.run_import(self._swatch_store)
        except Exception as exc:
            QMessageBox.critical(self, "Batch Import Failed", str(exc))
            return
        if imported:
            self.batch_add_fabrics_to_library(imported)
            if dialog.also_add_stash_check.isChecked():
                by_name = {
                    f.name.lower(): f
                    for f in self._library_repo.list_fabrics()
                    if f.source_library_id is not None
                }
                for fab in imported:
                    match = by_name.get(fab.name.lower())
                    if match is not None and match.source_library_id is not None:
                        si = dialog.build_batch_stash_item(match.source_library_id)
                        if si is not None:
                            self._library_repo.add_stash_item(si)
                self.refresh_stash_indicators()

    def _on_check_fabric_inbox(self) -> None:
        inbox = self.preferences.swatch_inbox_dir.strip()
        if not inbox or not Path(inbox).is_dir():
            chosen = QFileDialog.getExistingDirectory(
                self, "Choose Watched Fabric Inbox Folder", ""
            )
            if not chosen:
                return
            self.preferences.swatch_inbox_dir = chosen
            self._settings.setValue("swatches/inbox_dir", chosen)
            inbox = chosen
        self._on_batch_import_fabrics(initial_folder=inbox)

    def _on_open_stash_planner(self, initial_tab: int = 0) -> None:
        dialog = SmartStashPlannerDialog(
            self._document,
            self._library_repo,
            initial_tab=initial_tab,
            waste_factor=1.0 + self.preferences.default_waste_buffer_pct / 100.0,
            parent=self,
        )
        dialog.swap_fabric_requested.connect(self._on_stash_swap_fabric)
        dialog.apply_stash_colorway_requested.connect(self._on_apply_stash_colorway)
        dialog.save_all_stash_colorways_requested.connect(self._on_save_all_stash_colorways)
        dialog.create_precut_quilt_requested.connect(self._on_create_precut_quilt)
        dialog.exec()

    def _on_stash_swap_fabric(self, old_doc_fabric_id: str, new_fabric: object) -> None:
        if not isinstance(new_fabric, Fabric):
            return
        new_key = self._ensure_document_fabric_key(new_fabric)
        if old_doc_fabric_id == new_key:
            return
        res = swap_fabric_in_document(self._document, old_doc_fabric_id, new_key)
        if res.changed_count > 0:
            self._mark_modified_and_redraw(f"Swap Stash Fabric ({new_fabric.name})")
            self.statusBar().showMessage(
                f"Swapped fabric to '{new_fabric.name}' ({res.changed_count} piece(s))", 3000
            )

    def _on_apply_stash_colorway(self, proposal: object) -> None:
        if not isinstance(proposal, StashColorwayProposal):
            return
        cw = apply_stash_proposal_as_colorway(self._document, proposal)
        self._mark_modified_and_redraw(f"Apply {cw.name}")
        self.statusBar().showMessage(f"Applied stash colorway '{cw.name}'", 3000)

    def _on_save_all_stash_colorways(self, proposals: list[object]) -> None:
        saved_count = 0
        for prop in proposals:
            if isinstance(prop, StashColorwayProposal):
                apply_stash_proposal_as_colorway(self._document, prop)
                saved_count += 1
        if saved_count > 0:
            self._mark_modified_and_redraw(f"Save {saved_count} Stash Colorways")
            self.statusBar().showMessage(
                f"Saved {saved_count} stash colorway(s) — press Ctrl+Shift+C to flip A/B",
                3500,
            )

    def _on_create_precut_quilt(self, plan: object) -> None:
        if not isinstance(plan, PrecutQuiltPlan):
            return
        if not self._confirm_discard_changes():
            return
        doc = create_new_quilt_document(
            name=plan.title,
            width_in=plan.quilt_width_in,
            height_in=plan.quilt_height_in,
            cols=plan.cols,
            rows=plan.rows,
            grid_type="square",
            seam_allowance_in=self.preferences.default_seam_allowance_in,
            display_units=self.preferences.default_display_units,
        )
        self.load_document(doc, file_path=None)
        self.statusBar().showMessage(f"Created precut starter quilt: {plan.title}", 3500)

    def _on_toggle_fabric_favorite(self, fabric: Fabric, is_favorite: bool) -> None:
        if fabric.source_library_id is None:
            return
        self._library_repo.set_fabric_favorite(fabric.source_library_id, is_favorite)
        self._refresh_palette()
        self.palette.select_fabric_by_name(fabric.name)

    def _document_used_fabric_keys(self) -> set[str]:
        report = estimate_yardage(self._document, waste_factor=1.0, include_hidden=True)
        used = {entry.fabric_id for entry in report.entries if entry.piece_count > 0}
        cb = self._document.canvas_background
        if cb.mode == "fabric" and cb.fabric_id:
            used.add(cb.fabric_id)
        return used

    def _detach_or_prune_deleted_document_fabrics(self, deleted_ids: Sequence[int]) -> None:
        deleted_set = {int(fid) for fid in deleted_ids}
        if not deleted_set:
            return
        used_keys = self._document_used_fabric_keys()
        for key, doc_fab in list(self._document.fabrics.items()):
            if doc_fab.source_library_id in deleted_set:
                if key in used_keys:
                    doc_fab.source_library_id = None
                else:
                    self._document.fabrics.pop(key, None)
        for cw in getattr(self._document, "colorways", []):
            for cw_fab in cw.fabrics.values():
                if cw_fab.source_library_id in deleted_set:
                    cw_fab.source_library_id = None
        for overrides in self._place_slot_overrides.values():
            for slot_num in [
                s for s, f in overrides.items() if f.source_library_id in deleted_set
            ]:
                overrides.pop(slot_num, None)

    def _on_library_fabric_updated(self, updated: Fabric) -> None:
        if updated.source_library_id is None:
            return
        changed_doc = False
        for key, doc_fab in self._document.fabrics.items():
            if doc_fab.source_library_id == updated.source_library_id:
                self._document.fabrics[key] = Fabric(
                    source_library_id=updated.source_library_id,
                    name=updated.name,
                    manufacturer=updated.manufacturer,
                    color_hex=updated.color_hex,
                    image_path=updated.image_path,
                    swatch_scale_in=updated.swatch_scale_in,
                    width_in=updated.width_in,
                    notes=updated.notes,
                    created_at=updated.created_at,
                    collection=updated.collection,
                    fabric_type=updated.fabric_type,
                    swatch_hash=updated.swatch_hash,
                    thumb_path=updated.thumb_path,
                    color_hue=updated.color_hue,
                    color_value=updated.color_value,
                    is_favorite=updated.is_favorite,
                    tags=list(updated.tags),
                )
                changed_doc = True
        if changed_doc:
            self.canvas.rebuild()
            self.update_live_stash_meter()

    def delete_fabric_from_library(self, fabric: Fabric) -> bool:
        """Delete a fabric from library.db, detach/prune document copies, and refresh UI."""
        if fabric.source_library_id is None:
            return False
        fid = fabric.source_library_id
        deleted = self._library_repo.delete_fabric(fid)
        if not deleted:
            return False
        self._detach_or_prune_deleted_document_fabrics([fid])
        self._refresh_palette()
        self.statusBar().showMessage(f"Deleted fabric '{fabric.name}'", 2500)
        return True

    def _on_delete_fabric(self, fabric: object) -> None:
        if not isinstance(fabric, Fabric) or fabric.source_library_id is None:
            return
        fid = fabric.source_library_id
        stash_yds = self._library_repo.stash_summary_by_fabric().get(fid, 0.0)
        in_quilt = any(
            doc_fab.source_library_id == fid for doc_fab in self._document.fabrics.values()
        )
        lines = [f"Delete fabric '{fabric.name}' from your library?"]
        if stash_yds > 1e-6:
            lines.append(
                f"Warning: {stash_yds:.2f} eq. yd in your Personal Stash will also be deleted."
            )
        if in_quilt:
            lines.append("Quilts that already use this fabric will keep their own snapshot.")
        reply = QMessageBox.question(
            self,
            "Delete Fabric",
            "\n\n".join(lines),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.delete_fabric_from_library(fabric)

    def _on_duplicate_fabric(self, fabric: object) -> None:
        if not isinstance(fabric, Fabric) or fabric.source_library_id is None:
            return
        copy_fab = self._library_repo.duplicate_fabric(fabric.source_library_id)
        self._refresh_palette()
        self.palette.select_fabric_by_name(copy_fab.name)
        self.statusBar().showMessage(f"Duplicated fabric '{copy_fab.name}'", 2500)

    def open_fabric_manager(self, initial_fabric: object = None) -> None:
        """Open the studio-consistent Fabric Library Studio dialog."""
        from gracie_blue.ui.canvas import CanvasTool
        from gracie_blue.ui.fabric_manager import FabricManagerDialog

        sel = (
            initial_fabric
            if isinstance(initial_fabric, Fabric)
            else self.palette.selected_fabric()
        )
        init_id = sel.source_library_id if sel is not None else None
        dialog = FabricManagerDialog(
            self._library_repo,
            swatch_store=self._swatch_store,
            document=self._document,
            blocks=self._library_repo.list_blocks(),
            initial_fabric_id=init_id,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        dialog.library_changed.connect(self._refresh_palette)
        dialog.stash_changed.connect(self.refresh_stash_indicators)
        dialog.palettes_changed.connect(self.refresh_saved_palettes)
        dialog.fabric_updated.connect(self._on_library_fabric_updated)
        dialog.fabrics_deleted.connect(
            lambda ids: (
                self._detach_or_prune_deleted_document_fabrics(ids),
                self._refresh_palette(),
            )
        )

        def _on_use(fab: object) -> None:
            if isinstance(fab, Fabric):
                self._refresh_palette()
                self.palette.select_fabric_by_name(fab.name)
                self.set_tool(CanvasTool.RECOLOR)
                self.statusBar().showMessage(f"Selected fabric '{fab.name}'", 2500)

        dialog.fabric_use_requested.connect(_on_use)
        dialog.exec()
        self._refresh_palette()
