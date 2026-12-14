from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from gracie_blue.geometry import create_grid_geometry, is_modular_grid
from gracie_blue.models import (
    Block,
    Fabric,
    FPPPattern,
    FreeformLayer,
    GridLayer,
    RectBounds,
)
from gracie_blue.operations import (
    compose_block_from_cells,
    cycle_slot_fabrics,
    extract_quilt_block_variants,
)
from gracie_blue.storage import (
    export_blocks_pack,
    extract_blocks_from_project,
    import_block_from_svg,
    import_blocks_pack,
)
from gracie_blue.ui.block_designer import SVG_FILE_FILTER, BlockDesignerDialog
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.fabric_color_picker import (
    FabricColorPickerDialog,
)
from gracie_blue.ui.main_window.constants import (
    BLOCK_PACK_FILE_FILTER,
    GRACIE_FILE_FILTER,
)


class MainWindowBlocksMixin:
    """MainWindowBlocksMixin for MainWindow."""

    # ------------------------------------------------------------------
    # Block Designer, selection composition & block import/export
    # ------------------------------------------------------------------

    def _unique_block_name(self, base_name: str, *, exclude_id: int | None = None) -> str:
        existing = self._library_repo.list_blocks()
        taken = {
            b.name
            for b in existing
            if exclude_id is None or b.source_library_id != exclude_id
        }
        cleaned = base_name.strip() or "Custom Block"
        if cleaned not in taken:
            return cleaned
        suffix = 2
        while f"{cleaned} ({suffix})" in taken:
            suffix += 1
        return f"{cleaned} ({suffix})"

    def save_block_to_library(self, block: Block) -> Block:
        """Insert a new custom block or update an existing non-builtin block in library.db."""
        if block.source_library_id is not None and not block.is_builtin:
            existing = self._library_repo.get_block(block.source_library_id)
            if existing is not None and not existing.is_builtin:
                block.name = self._unique_block_name(
                    block.name, exclude_id=block.source_library_id
                )
                saved = self._library_repo.update_block(block)
                self._refresh_palette()
                self.palette.select_block_by_name(saved.name)
                self.statusBar().showMessage(f"Updated block '{saved.name}'", 2500)
                return saved

        block.source_library_id = None
        block.is_builtin = False
        block.name = self._unique_block_name(block.name)
        saved = self._library_repo.add_block(block)
        self._refresh_palette()
        self.palette.select_block_by_name(saved.name)
        self.statusBar().showMessage(f"Saved block '{saved.name}' to library", 2500)
        return saved

    def delete_block_from_library(self, block: Block) -> bool:
        if block.is_builtin or block.source_library_id is None:
            return False
        deleted = self._library_repo.delete_block(block.source_library_id)
        if deleted:
            self._refresh_palette()
            self.statusBar().showMessage(f"Deleted block '{block.name}'", 2500)
        return deleted

    def compose_selection_as_block(self, name: str) -> Block:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            raise ValueError("Active layer is not a grid layer.")
        return compose_block_from_cells(
            self._document,
            layer,
            self.canvas.selected_cells,
            name=name,
        )

    def import_svg_block_file(self, path: Path | str, *, name: str | None = None) -> Block:
        imported = import_block_from_svg(path, name=name)
        return self.save_block_to_library(imported)

    def import_block_pack_file(self, path: Path | str) -> list[Block]:
        blocks = import_blocks_pack(path)
        return [self.save_block_to_library(block) for block in blocks]

    def import_blocks_from_quilt_file(self, path: Path | str) -> list[Block]:
        blocks = extract_blocks_from_project(path)
        return [self.save_block_to_library(block) for block in blocks]

    def export_custom_blocks_file(self, path: Path | str) -> int:
        custom = [b for b in self._library_repo.list_blocks() if not b.is_builtin]
        to_export = custom if custom else self._library_repo.list_blocks()
        target = Path(path)
        if target.suffix.lower() not in (".gracieblock", ".json"):
            target = target.with_suffix(".gracieblock")
        export_blocks_pack(to_export, target)
        return len(to_export)

    def _on_selection_changed(self, selected: list[str]) -> None:
        self.action_save_selection_block.setEnabled(bool(selected))
        self.tool_options.set_selection_count(len(selected))
        self._refresh_block_fpp_properties()

    def _accept_block_designer(self, dialog: BlockDesignerDialog) -> Block | None:
        if dialog.exec() != BlockDesignerDialog.DialogCode.Accepted:
            return None
        saved = self.save_block_to_library(dialog.build_block())
        if dialog.use_after_save:
            self.palette.select_block_by_name(saved.name)
            self.set_tool(CanvasTool.PLACE_BLOCK)
        return saved

    def _on_design_new_block(self) -> None:
        dialog = BlockDesignerDialog(
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        self._accept_block_designer(dialog)

    def _on_edit_selected_block(self) -> None:
        block = self.palette.selected_block()
        if block is not None:
            self._on_edit_block(block)

    def _on_edit_block(self, block: Block) -> None:
        edit_in_place = not block.is_builtin and block.source_library_id is not None
        dialog = BlockDesignerDialog(
            initial_block=block,
            edit_in_place=edit_in_place,
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        self._accept_block_designer(dialog)

    def _on_delete_block(self, block: Block) -> None:
        if block.is_builtin:
            return
        reply = QMessageBox.question(
            self,
            "Delete Custom Block",
            f"Delete block '{block.name}' from your library?\n"
            "(Quilts that already use it keep their own snapshot.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.delete_block_from_library(block)

    def _on_save_selection_as_block(self) -> None:
        if not self.canvas.selected_cells:
            return
        try:
            composed = self.compose_selection_as_block("Composed Block")
        except Exception as exc:
            QMessageBox.warning(self, "Cannot Compose Block", str(exc))
            return
        dialog = BlockDesignerDialog(
            initial_block=composed,
            edit_in_place=False,
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        dialog.name_edit.setText("Composed Block")
        if self._accept_block_designer(dialog) is not None:
            self.canvas.clear_selection()

    def _on_import_svg_block(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import Block from SVG", "", SVG_FILE_FILTER
        )
        if not selected:
            return
        try:
            imported = import_block_from_svg(selected)
        except Exception as exc:
            QMessageBox.critical(self, "SVG Import Failed", f"Could not import SVG:\n{exc}")
            return
        dialog = BlockDesignerDialog(
            initial_block=imported,
            edit_in_place=False,
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        dialog.name_edit.setText(imported.name)
        self._accept_block_designer(dialog)

    def _on_import_block_pack(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import Block Pack", "", BLOCK_PACK_FILE_FILTER
        )
        if not selected:
            return
        try:
            saved = self.import_block_pack_file(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", f"Could not import block pack:\n{exc}")
            return
        self.statusBar().showMessage(f"Imported {len(saved)} block(s) from pack", 3000)

    def _on_import_quilt_blocks(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import Blocks from Quilt", "", GRACIE_FILE_FILTER
        )
        if not selected:
            return
        try:
            saved = self.import_blocks_from_quilt_file(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", f"Could not extract blocks:\n{exc}")
            return
        if not saved:
            self.statusBar().showMessage("No blocks found in selected quilt.", 3000)
        else:
            self.statusBar().showMessage(f"Imported {len(saved)} block(s) from quilt", 3000)

    def _on_export_block_pack(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Block Pack",
            "custom_blocks.gracieblock",
            BLOCK_PACK_FILE_FILTER,
        )
        if not selected:
            return
        try:
            count = self.export_custom_blocks_file(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", f"Could not export block pack:\n{exc}")
            return
        self.statusBar().showMessage(f"Exported {count} block(s)", 3000)

    def _ensure_document_fabric_key(self, fabric: Fabric) -> str:
        if fabric.source_library_id is not None:
            return self._document.ensure_library_fabric(fabric)
        for key, existing in self._document.fabrics.items():
            if existing.name == fabric.name and existing.color_hex == fabric.color_hex:
                return key
        return self._document.add_fabric(fabric)

    def _ensure_document_block_key(self, block: Block) -> str:
        if block.is_fpp or block.source_library_id is not None:
            return self._document.ensure_library_block(block)
        for key, existing in self._document.blocks.items():
            if (
                not existing.is_fpp
                and existing.name == block.name
                and existing.patches == block.patches
            ):
                return key
        return self._document.add_block(block)

    def _default_fpp_patch_overrides(self, block: Block) -> dict[int, str]:
        """Resolve per-piece fabrics painted in FPP Designer into ``patch_overrides``."""
        if not block.is_fpp or block.fpp_pattern is None:
            return {}
        lib_by_name = {f.name: f for f in self._library_repo.list_fabrics()}
        patch_by_key: dict[tuple[str, int], int] = {
            (p.fpp_section_label, p.fpp_piece_number): p.patch_index
            for p in block.patches
            if p.fpp_section_label and p.fpp_piece_number is not None
        }
        overrides: dict[int, str] = {}
        for sec in block.fpp_pattern.sections:
            for piece in sec.pieces:
                if not piece.fabric_id:
                    continue
                pidx = patch_by_key.get((sec.label, piece.piece_number))
                if pidx is None:
                    continue
                if piece.fabric_id in self._document.fabrics:
                    overrides[pidx] = piece.fabric_id
                elif piece.fabric_id in lib_by_name:
                    overrides[pidx] = self._ensure_document_fabric_key(lib_by_name[piece.fabric_id])
        return overrides

    def _active_place_slot_fabrics(self, block: Block) -> dict[int, Fabric]:
        """Resolve the live ``slot -> Fabric`` recipe used when placing ``block``."""
        overrides = self._place_slot_overrides.get(block.name, {})
        resolved: dict[int, Fabric] = {}

        primary = self.palette.selected_fabric()
        secondary = self.palette.secondary_fabric()
        palette_fabrics = self.palette.all_fabrics()

        ordered_candidates: list[Fabric] = []
        if primary is not None:
            ordered_candidates.append(primary)
        if secondary is not None and secondary not in ordered_candidates:
            ordered_candidates.append(secondary)
        for fab in palette_fabrics:
            if fab not in ordered_candidates:
                ordered_candidates.append(fab)

        for idx, slot in enumerate(block.color_slots()):
            if slot in overrides:
                resolved[slot] = overrides[slot]
            elif ordered_candidates:
                resolved[slot] = ordered_candidates[idx % len(ordered_candidates)]
        return resolved

    def _refresh_place_block_coloring_bar(self) -> None:
        block = self.palette.active_placeable_block()
        if block is None:
            self.tool_options.set_place_block_coloring(None, {}, [])
            return
        slot_fabrics = self._active_place_slot_fabrics(block)
        variants = extract_quilt_block_variants(self._document, block.name)
        self.tool_options.set_place_block_coloring(block, slot_fabrics, variants)

    def _on_pick_place_block_slot_fabric(self, slot: int) -> None:
        block = self.palette.active_placeable_block()
        if block is None:
            return
        current_map = self._active_place_slot_fabrics(block)
        cur_fab = current_map.get(slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._library_repo.list_fabrics(),
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            stash_ids=self._library_repo.stash_fabric_ids(),
            title=f"{block.name} — Slot {slot} Fabric / Color",
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FabricColorPickerDialog.DialogCode.Accepted:
            return
        chosen = dlg.selected_fabric()
        if chosen is None:
            return
        recipe = dict(current_map)
        recipe[slot] = chosen
        self._place_slot_overrides[block.name] = recipe
        self._refresh_place_block_coloring_bar()
        self.statusBar().showMessage(
            f"{block.name} Slot {slot} set to {chosen.name}", 2500
        )

    def _on_cycle_place_block_slots(self) -> None:
        block = self.palette.active_placeable_block()
        if block is None:
            return
        slots = block.color_slots()
        if len(slots) < 2:
            return
        current_map = self._active_place_slot_fabrics(block)
        cycled = cycle_slot_fabrics(current_map, slots)
        self._place_slot_overrides[block.name] = cycled
        self._refresh_place_block_coloring_bar()
        summary = " / ".join(cycled[s].name for s in slots if s in cycled)
        self.statusBar().showMessage(f"Cycled {block.name} slots: {summary}", 2500)

    def _on_select_place_block_variant(self, slot_fabrics: object) -> None:
        block = self.palette.active_placeable_block()
        if block is None or not isinstance(slot_fabrics, dict):
            return
        recipe: dict[int, Fabric] = {
            int(k): v for k, v in slot_fabrics.items() if isinstance(v, Fabric)
        }
        if not recipe:
            return
        self._place_slot_overrides[block.name] = recipe
        self._refresh_place_block_coloring_bar()
        summary = " / ".join(recipe[s].name for s in sorted(recipe))
        self.statusBar().showMessage(
            f"Loaded {block.name} quilt variant: {summary}", 2500
        )

    def _default_slot_fabrics(
        self,
        block: Block,
        existing_slots: dict[int, str] | None = None,
    ) -> dict[int, str]:
        slot_fabrics: dict[int, str] = dict(existing_slots) if existing_slots else {}
        active_map = self._active_place_slot_fabrics(block)
        for slot in block.color_slots():
            if slot not in slot_fabrics and slot in active_map:
                slot_fabrics[slot] = self._ensure_document_fabric_key(active_map[slot])
        return slot_fabrics

    def _cell_center_in(self, layer: GridLayer, cell_key: str) -> tuple[float, float, float, float]:
        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        poly = (
            geom.unclipped_cell_polygon(cell_key)
            if hasattr(geom, "unclipped_cell_polygon")
            else geom.cell_polygon(cell_key)
        )
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        return (
            (min(xs) + max(xs)) * 0.5,
            (min(ys) + max(ys)) * 0.5,
            max(1e-6, max(xs) - min(xs)),
            max(1e-6, max(ys) - min(ys)),
        )

    def _refresh_block_fpp_properties(self) -> None:
        """Sync Block Properties / FPP Pattern Properties with placed selection or palette."""
        from gracie_blue.ui.canvas import CanvasTool

        inspect_canvas = self.canvas.active_tool == CanvasTool.SELECT_CELLS
        sel_cells = self.canvas.selected_cells if inspect_canvas else []
        if len(sel_cells) == 1:
            grid = self.canvas.active_grid_layer()
            cell_key = sel_cells[0]
            if grid is not None and cell_key in grid.cells:
                cell = grid.cells[cell_key]
                blk = self._document.blocks.get(cell.block_key)
                if blk is not None:
                    cx, cy, cw, ch = self._cell_center_in(grid, cell_key)
                    eff_w, eff_h = cell.effective_size_in(cw, ch)
                    placed_ctx = (
                        grid.id,
                        "cell",
                        cell_key,
                        cx + cell.offset_x_in,
                        cy + cell.offset_y_in,
                        eff_w,
                        eff_h,
                        cell.effective_rotation_deg(),
                        cell.flip_h,
                        cell.flip_v,
                        grid.locked,
                    )
                    self.properties_panel.set_inspected_block_or_fpp(
                        block=blk,
                        fpp_pattern=blk.fpp_pattern if blk.is_fpp else None,
                        placed_context=placed_ctx,
                    )
                    return

        sel_ff = self.canvas.selected_freeform_item if inspect_canvas else None
        if sel_ff is not None and len(self.canvas.selected_freeform_items) <= 1:
            lid, kind, iid = sel_ff
            if kind == "block":
                try:
                    layer_obj = self._document.get_layer(lid)
                except KeyError:
                    layer_obj = None
                fb = None
                place_kind = "freeform"
                if isinstance(layer_obj, GridLayer) and is_modular_grid(
                    layer_obj.grid_spec.grid_type
                ):
                    try:
                        fb = layer_obj.get_modular_block(iid)
                        place_kind = "modular"
                    except KeyError:
                        fb = None
                elif isinstance(layer_obj, FreeformLayer):
                    try:
                        fb = layer_obj.get_block(iid)
                        place_kind = "freeform"
                    except KeyError:
                        fb = None
                if fb is not None and layer_obj is not None:
                    blk = self._document.blocks.get(fb.block_key)
                    if blk is not None:
                        placed_ctx = (
                            layer_obj.id,
                            place_kind,
                            fb.id,
                            fb.x_in,
                            fb.y_in,
                            fb.width_in * fb.scale,
                            fb.height_in * fb.scale,
                            fb.rotation_deg,
                            fb.flip_h,
                            fb.flip_v,
                            layer_obj.locked,
                        )
                        self.properties_panel.set_inspected_block_or_fpp(
                            block=blk,
                            fpp_pattern=blk.fpp_pattern if blk.is_fpp else None,
                            placed_context=placed_ctx,
                        )
                        return

        if self.palette.upper_tabs.currentIndex() == 1:
            pat = self.palette.selected_fpp_pattern()
            if pat is not None:
                self.properties_panel.set_inspected_block_or_fpp(fpp_pattern=pat)
                return
        blk = self.palette.selected_block()
        self.properties_panel.set_inspected_block_or_fpp(block=blk)

    def _on_fpp_pattern_suggested_size_changed(
        self,
        pattern: object,
        w_in: float,
        h_in: float,
    ) -> None:
        if (
            not isinstance(pattern, FPPPattern)
            or pattern.is_builtin
            or pattern.source_library_id is None
        ):
            return
        updated = FPPPattern(
            name=pattern.name,
            sections=pattern.sections,
            width_in=max(1.0, float(w_in)),
            height_in=max(1.0, float(h_in)),
            is_builtin=False,
            source_library_id=pattern.source_library_id,
        )
        saved = self._library_repo.update_fpp_pattern(pattern.source_library_id, updated)
        for doc_blk in self._document.blocks.values():
            if (
                doc_blk.is_fpp
                and doc_blk.fpp_pattern is not None
                and doc_blk.fpp_pattern.source_library_id == saved.source_library_id
            ):
                doc_blk.fpp_pattern.width_in = saved.width_in
                doc_blk.fpp_pattern.height_in = saved.height_in
                doc_blk.suggested_size_in = saved.width_in
                doc_blk.suggested_height_in = saved.height_in
        self.tool_options.set_active_fpp_suggested_size(
            (saved.width_in, saved.height_in),
            reset_to_suggested=True,
        )
        self._refresh_palette()
        self.palette.select_fpp_pattern_by_name(saved.name)

    def _on_placed_block_transform_changed(
        self,
        layer_id: str,
        kind: str,
        target_id: str,
        x_in: float,
        y_in: float,
        w_in: float,
        h_in: float,
        rot_deg: float,
        flip_h: bool,
        flip_v: bool,
    ) -> None:
        try:
            layer_obj = self._document.get_layer(layer_id)
        except KeyError:
            return
        if layer_obj.locked:
            return
        if kind == "cell" and isinstance(layer_obj, GridLayer) and target_id in layer_obj.cells:
            cell = layer_obj.cells[target_id]
            cx, cy, _cw, _ch = self._cell_center_in(layer_obj, target_id)
            cell.offset_x_in = x_in - cx
            cell.offset_y_in = y_in - cy
            cell.custom_width_in = max(1.0, w_in)
            cell.custom_height_in = max(1.0, h_in)
            cell.rotation_deg = 0
            cell.free_rotation_deg = rot_deg % 360.0
            cell.flip_h = flip_h
            cell.flip_v = flip_v
            self._mark_modified_and_redraw("Edit Placed Block Transform")
            self._refresh_block_fpp_properties()
            return
        fb = None
        if kind == "modular" and isinstance(layer_obj, GridLayer):
            try:
                fb = layer_obj.get_modular_block(target_id)
            except KeyError:
                return
        elif kind == "freeform" and isinstance(layer_obj, FreeformLayer):
            try:
                fb = layer_obj.get_block(target_id)
            except KeyError:
                return
        if fb is not None:
            fb.x_in = x_in
            fb.y_in = y_in
            fb.width_in = max(1.0, w_in)
            fb.height_in = max(1.0, h_in)
            fb.scale = 1.0
            fb.rotation_deg = rot_deg % 360.0
            fb.flip_h = flip_h
            fb.flip_v = flip_v
            self._mark_modified_and_redraw("Edit Placed Block Transform")
            self._refresh_block_fpp_properties()

    def _on_placed_block_reset_requested(
        self,
        layer_id: str,
        kind: str,
        target_id: str,
        mode: str,
    ) -> None:
        try:
            layer_obj = self._document.get_layer(layer_id)
        except KeyError:
            return
        if layer_obj.locked:
            return
        if kind == "cell" and isinstance(layer_obj, GridLayer) and target_id in layer_obj.cells:
            cell = layer_obj.cells[target_id]
            blk = self._document.blocks.get(cell.block_key)
            if mode == "suggested" and blk is not None:
                eff_sugg = blk.effective_suggested_size_in()
                if eff_sugg is not None:
                    cell.custom_width_in, cell.custom_height_in = eff_sugg
                else:
                    cell.custom_width_in = None
                    cell.custom_height_in = None
                cell.offset_x_in = 0.0
                cell.offset_y_in = 0.0
                cell.free_rotation_deg = None
            else:
                cell.reset_custom_transform()
            self._mark_modified_and_redraw("Reset Block Size")
            self._refresh_block_fpp_properties()
            return
        fb = None
        if kind == "modular" and isinstance(layer_obj, GridLayer):
            try:
                fb = layer_obj.get_modular_block(target_id)
            except KeyError:
                return
        elif kind == "freeform" and isinstance(layer_obj, FreeformLayer):
            try:
                fb = layer_obj.get_block(target_id)
            except KeyError:
                return
        if fb is not None:
            blk = self._document.blocks.get(fb.block_key)
            eff_sugg = blk.effective_suggested_size_in() if blk is not None else None
            if eff_sugg is not None:
                fb.width_in, fb.height_in = eff_sugg
            fb.scale = 1.0
            fb.rotation_deg = 0.0
            self._mark_modified_and_redraw("Reset Block to Suggested Size")
            self._refresh_block_fpp_properties()

    def _on_canvas_freeform_block_resized(
        self,
        layer_id: str,
        item_id: str,
        x_in: float,
        y_in: float,
        width_in: float,
        height_in: float,
        rotation_deg: float,
    ) -> None:
        try:
            layer_obj = self._document.get_layer(layer_id)
        except KeyError:
            return
        if layer_obj.locked:
            return
        fb = None
        if isinstance(layer_obj, GridLayer) and is_modular_grid(layer_obj.grid_spec.grid_type):
            try:
                fb = layer_obj.get_modular_block(item_id)
            except KeyError:
                return
        elif isinstance(layer_obj, FreeformLayer):
            try:
                fb = layer_obj.get_block(item_id)
            except KeyError:
                return
        if fb is None:
            return
        fb.x_in = float(x_in)
        fb.y_in = float(y_in)
        fb.width_in = max(1.0, float(width_in))
        fb.height_in = max(1.0, float(height_in))
        fb.scale = 1.0
        fb.rotation_deg = float(rotation_deg) % 360.0
        self._mark_modified_and_redraw("Resize Block", record_history=False)
        self.properties_panel.select_freeform_item("block", item_id)
        self._refresh_block_fpp_properties()
