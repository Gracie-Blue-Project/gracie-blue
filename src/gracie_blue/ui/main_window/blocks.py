from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from gracie_blue.models import (
    Block,
    Fabric,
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

    def _on_design_new_block(self) -> None:
        dialog = BlockDesignerDialog(
            library_blocks=self._library_repo.list_blocks(),
            fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            parent=self,
        )
        if dialog.exec() == BlockDesignerDialog.DialogCode.Accepted:
            self.save_block_to_library(dialog.build_block())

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
        if dialog.exec() == BlockDesignerDialog.DialogCode.Accepted:
            self.save_block_to_library(dialog.build_block())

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
        if dialog.exec() == BlockDesignerDialog.DialogCode.Accepted:
            self.save_block_to_library(dialog.build_block())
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
        if dialog.exec() == BlockDesignerDialog.DialogCode.Accepted:
            self.save_block_to_library(dialog.build_block())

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
