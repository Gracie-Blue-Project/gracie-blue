from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from gracie_blue.geometry import (
    fpp_section_from_block,
    swap_fpp_piece_order,
)
from gracie_blue.models import (
    Block,
    Fabric,
    FPPLayer,
    FPPPattern,
    FPPPiece,
    FPPSection,
)
from gracie_blue.operations import (
    FPPPieceTarget,
    recolor,
)
from gracie_blue.storage import (
    export_fpp_pack,
    import_fpp_pack,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.dialogs import (
    AddFPPSectionDialog,
)
from gracie_blue.ui.fpp_designer import FPPDesignerDialog
from gracie_blue.ui.main_window.constants import (
    FPP_PACK_FILE_FILTER,
    RECOLOR_SCOPE_LABELS,
)


class MainWindowFPPMixin:
    """MainWindowFPPMixin for MainWindow."""

    # ------------------------------------------------------------------
    # FPP (Foundation Paper Piecing), Yardage & Export (Milestone 7)
    # ------------------------------------------------------------------

    def _on_add_fpp_layer(self) -> None:
        blocks = self._library_repo.list_blocks()
        if not blocks:
            self.statusBar().showMessage("No blocks available to convert to FPP.", 3000)
            return
        existing_fpp = sum(1 for layer in self._document.layers if isinstance(layer, FPPLayer))
        default_label = chr(ord("A") + (existing_fpp % 26))
        dialog = AddFPPSectionDialog(
            blocks=blocks,
            default_name=f"FPP Section {default_label}",
            default_label=default_label,
            parent=self,
        )
        if dialog.exec() != AddFPPSectionDialog.DialogCode.Accepted:
            return
        cfg = dialog.build_config()
        block = cfg.get("block")
        if not isinstance(block, Block):
            return
        self.add_fpp_layer_from_block(
            block,
            name=str(cfg["name"]),
            label=str(cfg["label"]),
            width_in=float(cfg["width_in"]),  # type: ignore[arg-type]
            height_in=float(cfg["height_in"]),  # type: ignore[arg-type]
        )

    def add_fpp_layer_from_block(
        self,
        block: Block,
        *,
        name: str | None = None,
        label: str = "A",
        width_in: float = 12.0,
        height_in: float = 12.0,
        x_in: float | None = None,
        y_in: float | None = None,
    ) -> FPPLayer:
        """Create a numbered FPPLayer from any Block and select it as active."""
        existing_ids = {layer.id for layer in self._document.layers}
        idx = 1
        while f"fpp_{idx}" in existing_ids:
            idx += 1
        layer_id = f"fpp_{idx}"
        layer_name = name or f"FPP {block.name}"

        slot_fabrics = self._default_slot_fabrics(block)
        px = (
            x_in
            if x_in is not None
            else max(0.0, (self._document.width_in - width_in) / 2.0)
        )
        py = (
            y_in
            if y_in is not None
            else max(0.0, (self._document.height_in - height_in) / 2.0)
        )
        section = fpp_section_from_block(
            block,
            section_id=f"sec_{idx}",
            label=label,
            x_in=px,
            y_in=py,
            width_in=width_in,
            height_in=height_in,
            slot_fabrics=slot_fabrics,
        )
        layer = FPPLayer(id=layer_id, name=layer_name, sections=[section], show_numbers=True)
        self._document.layers.append(layer)
        self.canvas.set_active_layer(layer.id)
        self._refresh_layers_panel()
        self._mark_modified()
        self.statusBar().showMessage(
            f"Added FPP layer '{layer.name}' ({len(section.pieces)} numbered pieces)", 3500
        )
        return layer

    def open_fpp_designer(
        self,
        initial_pattern: FPPPattern | None = None,
        *,
        reference_photo_path: str = "",
    ) -> FPPPattern | None:
        """Open the dedicated FPP Designer Workshop to create or edit an FPPPattern."""
        pat_arg = initial_pattern if isinstance(initial_pattern, FPPPattern) else None
        dialog = FPPDesignerDialog(
            initial_pattern=pat_arg,
            fabrics=self._library_repo.list_fabrics(),
            blocks=self._library_repo.list_blocks(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            dark_mode=(self.current_theme == "dark"),
            parent=self,
        )
        if reference_photo_path:
            if dialog.canvas.load_reference_image(reference_photo_path, opacity=0.35):
                dialog.canvas.fit_reference_photo_to_canvas()
                dialog._sync_ref_controls()
        if dialog.exec() != FPPDesignerDialog.DialogCode.Accepted:
            return None
        built = dialog.build_pattern()
        saved = self._save_fpp_pattern_to_library(
            built, existing_id=dialog.editing_library_id
        )
        self._refresh_palette()
        self.palette.upper_tabs.setCurrentIndex(1)
        if dialog.place_after_save:
            self.place_fpp_pattern_on_quilt(saved)
        return saved

    def _save_fpp_pattern_to_library(
        self, pattern: FPPPattern, *, existing_id: int | None = None
    ) -> FPPPattern:
        if existing_id is not None:
            saved = self._library_repo.update_fpp_pattern(existing_id, pattern)
            self.statusBar().showMessage(f"Updated FPP pattern '{saved.name}'.", 3000)
            return saved
        # Deduplicate name cleanly if a pattern with that name already exists
        base_name = pattern.name.strip() or "Custom FPP Pattern"
        candidate = base_name
        suffix = 2
        while self._library_repo.get_fpp_pattern_by_name(candidate) is not None:
            candidate = f"{base_name} ({suffix})"
            suffix += 1
        pattern.name = candidate
        saved = self._library_repo.add_fpp_pattern(pattern)
        self.statusBar().showMessage(f"Saved FPP pattern '{saved.name}' to FPP Library.", 3000)
        return saved

    def _on_edit_fpp_pattern(self, pattern: object) -> None:
        if isinstance(pattern, FPPPattern):
            self.open_fpp_designer(pattern)

    def _on_delete_fpp_pattern(self, pattern: object) -> None:
        if (
            not isinstance(pattern, FPPPattern)
            or pattern.is_builtin
            or pattern.source_library_id is None
        ):
            return
        if self._library_repo.delete_fpp_pattern(pattern.source_library_id):
            self._refresh_palette()
            self.statusBar().showMessage(f"Deleted FPP pattern '{pattern.name}'.", 2500)

    def _on_export_fpp_pattern_pdf(self, pattern: object) -> None:
        from gracie_blue.storage.export import export_fpp_pattern_pdf

        if not isinstance(pattern, FPPPattern):
            return
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export FPP Assembly Key, Instructions & Tiled Templates PDF",
            f"{pattern.name}_fpp.pdf",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        fab_map = {f.name: f for f in self._library_repo.list_fabrics()}
        pages = export_fpp_pattern_pdf(
            pattern,
            selected,
            seam_allowance_in=self._document.seam_allowance_in,
            fabrics_by_name=fab_map,
        )
        self.statusBar().showMessage(
            f"Exported {pages}-page FPP PDF (Key + Instructions + 1:1 Tiles) to "
            f"{Path(selected).name}.",
            4000,
        )

    def place_fpp_pattern_on_quilt(
        self,
        pattern: object,
        *,
        x_in: float | None = None,
        y_in: float | None = None,
    ) -> FPPLayer | None:
        """Place a saved multi-section FPPPattern onto the quilt canvas as an FPPLayer."""
        if not isinstance(pattern, FPPPattern) or not pattern.sections:
            return None
        existing_ids = {layer.id for layer in self._document.layers}
        idx = 1
        while f"fpp_{idx}" in existing_ids:
            idx += 1
        layer_id = f"fpp_{idx}"

        px = (
            x_in
            if x_in is not None
            else max(0.0, (self._document.width_in - pattern.width_in) / 2.0)
        )
        py = (
            y_in
            if y_in is not None
            else max(0.0, (self._document.height_in - pattern.height_in) / 2.0)
        )

        # Build lookup from fabric name -> document fabric key, with palette slot fallbacks
        lib_by_name = {f.name: f for f in self._library_repo.list_fabrics()}
        palette_fabs = self.palette.all_fabrics()
        primary = self.palette.selected_fabric()
        secondary = self.palette.secondary_fabric()
        slot_pool: list[Fabric] = []
        if primary is not None:
            slot_pool.append(primary)
        if secondary is not None and secondary not in slot_pool:
            slot_pool.append(secondary)
        for fab in palette_fabs:
            if fab not in slot_pool:
                slot_pool.append(fab)

        def _resolve_piece_fabric(piece: FPPPiece) -> str | None:
            if piece.fabric_id and piece.fabric_id in self._document.fabrics:
                return piece.fabric_id
            if piece.fabric_id and piece.fabric_id in lib_by_name:
                return self._ensure_document_fabric_key(lib_by_name[piece.fabric_id])
            if slot_pool:
                chosen = slot_pool[(max(1, piece.color_slot) - 1) % len(slot_pool)]
                return self._ensure_document_fabric_key(chosen)
            return None

        placed_sections: list[FPPSection] = []
        for s_idx, src in enumerate(pattern.sections, start=1):
            pieces = [
                FPPPiece(
                    piece_number=p.piece_number,
                    points=list(p.points),
                    color_slot=p.color_slot,
                    fabric_id=_resolve_piece_fabric(p),
                    label=p.label,
                )
                for p in sorted(src.pieces, key=lambda x: x.piece_number)
            ]
            placed_sections.append(
                FPPSection(
                    id=f"{layer_id}_sec_{s_idx}",
                    label=src.label,
                    x_in=px + src.x_in,
                    y_in=py + src.y_in,
                    width_in=src.width_in,
                    height_in=src.height_in,
                    rotation_deg=src.rotation_deg,
                    pieces=pieces,
                )
            )

        layer = FPPLayer(
            id=layer_id,
            name=pattern.name,
            sections=placed_sections,
            show_numbers=True,
        )
        self._document.layers.append(layer)
        self.canvas.set_active_layer(layer.id)
        self._refresh_layers_panel()
        self._mark_modified_and_redraw(f"Place FPP Pattern '{pattern.name}'")
        self.statusBar().showMessage(
            f"Placed FPP pattern '{pattern.name}' ({len(placed_sections)} section(s), "
            f"{pattern.total_piece_count} pieces).",
            3500,
        )
        return layer

    def _on_import_fpp_pack(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import FPP Pattern Pack", "", FPP_PACK_FILE_FILTER
        )
        if not selected:
            return
        try:
            patterns = import_fpp_pack(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Import FPP Pack Failed", str(exc))
            return
        count = 0
        for pat in patterns:
            self._save_fpp_pattern_to_library(pat)
            count += 1
        if count > 0:
            self._refresh_palette()
            self.palette.upper_tabs.setCurrentIndex(1)
            self.statusBar().showMessage(f"Imported {count} FPP pattern(s).", 3500)

    def _on_export_fpp_pack(self) -> None:
        custom = [p for p in self._library_repo.list_fpp_patterns() if not p.is_builtin]
        pool = custom or self._library_repo.list_fpp_patterns()
        if not pool:
            self.statusBar().showMessage("No FPP patterns available to export.", 2500)
            return
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export FPP Pattern Pack",
            "gracie_fpp_pack.graciefpp",
            FPP_PACK_FILE_FILTER,
        )
        if not selected:
            return
        if not selected.lower().endswith((".graciefpp", ".json")):
            selected += ".graciefpp"
        export_fpp_pack(pool, selected)
        self.statusBar().showMessage(
            f"Exported {len(pool)} FPP pattern(s) to {Path(selected).name}.", 3500
        )

    def set_fpp_show_numbers(self, layer_id: str, show_numbers: bool) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FPPLayer):
            return
        if layer.show_numbers == show_numbers:
            return
        layer.show_numbers = show_numbers
        self.canvas.rebuild_scene()
        self._mark_modified()

    def update_fpp_section(
        self,
        layer_id: str,
        section_id: str,
        label: str,
        x_in: float,
        y_in: float,
        width_in: float,
        height_in: float,
        rotation_deg: float,
    ) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FPPLayer) or layer.locked:
            return
        sec = layer.get_section(section_id)
        sec.label = label.strip() or sec.label
        sec.x_in = x_in
        sec.y_in = y_in
        sec.width_in = max(1.0, width_in)
        sec.height_in = max(1.0, height_in)
        sec.rotation_deg = rotation_deg % 360.0
        self.canvas.rebuild_scene()
        self._refresh_properties_panel()
        self._mark_modified()

    def swap_fpp_sewing_order(
        self,
        layer_id: str,
        section_id: str,
        piece_num_a: int,
        piece_num_b: int,
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FPPLayer) or layer.locked:
            return False
        sec = layer.get_section(section_id)
        swapped = swap_fpp_piece_order(sec, piece_num_a, piece_num_b)
        if swapped:
            self.canvas.rebuild_scene()
            self._refresh_properties_panel()
            self._mark_modified()
            self.statusBar().showMessage(
                f"Swapped FPP sewing order: #{piece_num_a} ↔ #{piece_num_b}", 2500
            )
        return swapped

    def _on_fpp_piece_clicked(
        self,
        layer_id: str,
        section_id: str,
        piece_number: int,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        tool = self.canvas.active_tool
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if (
            (
                tool == CanvasTool.SELECT_CELLS
                and button == Qt.MouseButton.RightButton
            )
            or (
                tool == CanvasTool.RECOLOR
                and button == Qt.MouseButton.RightButton
                and shift_held
            )
            or (
                tool == CanvasTool.RECOLOR
                and button == Qt.MouseButton.LeftButton
                and self.tool_options.fussy_cut_mode_enabled()
            )
        ):
            self.open_fussy_cut_for_fpp_piece(layer_id, section_id, piece_number)
            return

        if not self._is_recolor_click(tool, button):
            return
        selected_fabric = self.palette.selected_fabric()
        if selected_fabric is None:
            return
        fabric_key = self._ensure_document_fabric_key(selected_fabric)
        target = FPPPieceTarget(
            layer_id=layer_id,
            section_id=section_id,
            piece_number=piece_number,
        )
        result = recolor(self._document, target, fabric_key, self._recolor_scope)
        if result.changed_count > 0:
            self.canvas.rebuild_scene()
            self._mark_modified()
            scope_label = RECOLOR_SCOPE_LABELS.get(self._recolor_scope, "Patch")
            self.statusBar().showMessage(
                f"Recolored FPP piece ({scope_label}) with {selected_fabric.name}",
                2500,
            )
