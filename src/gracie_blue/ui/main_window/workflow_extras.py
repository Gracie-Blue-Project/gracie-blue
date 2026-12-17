from __future__ import annotations

import copy

from gracie_blue.geometry import (
    block_from_fpp_pattern,
    create_grid_geometry,
    is_fabric_only_grid,
)
from gracie_blue.models import (
    Block,
    BorderLayer,
    ColorwayVariation,
    Fabric,
    QuiltingOverlaySpec,
    RectBounds,
)
from gracie_blue.operations import (
    ScrappyCycleMode,
    apply_colorway,
    cycle_next_colorway,
    fill_alternating_checkerboard,
    fill_strip_grid_from_palette,
    save_colorway,
    scrappy_randomize_cells,
)
from gracie_blue.ui.fill_dialogs import ScrappyRandomizeDialog
from gracie_blue.ui.photo_quilt_dialog import PhotoToQuiltDialog
from gracie_blue.ui.workflow_dialogs import (
    AlternatingLayoutDialog,
    ColorwaysDialog,
    QuiltingOverlayDialog,
)


class MainWindowWorkflowMixin:
    """MainWindowWorkflowMixin for MainWindow."""

    def _scrappy_fabric_pools(self) -> dict[str, tuple[str, list[Fabric]]]:
        visible = self.palette.visible_fabrics()
        in_stash = self._library_repo.query_fabrics(in_stash_only=True)
        favorites = self._library_repo.query_fabrics(favorites_only=True)
        in_quilt = list(self._document.fabrics.values())
        all_lib = self._library_repo.list_fabrics()
        pools: dict[str, tuple[str, list[Fabric]]] = {
            "visible_palette": ("Current Palette Filter", visible),
            "in_stash": ("In My Stash Only", in_stash),
            "favorites": ("★ Favorites Only", favorites),
            "in_quilt": ("Used in This Quilt", in_quilt),
            "all_library": ("All Library Fabrics", all_lib),
        }
        for pal in self._library_repo.list_color_palettes():
            if pal.source_library_id is None:
                continue
            resolved = self._library_repo.resolve_palette_fabrics(pal)
            if resolved:
                pools[f"palette:{pal.source_library_id}"] = (
                    f"Saved Palette: {pal.name}",
                    resolved,
                )
        return pools

    def _on_scrappy_randomize(self) -> None:
        if self.canvas.active_layer_id is not None:
            active_layer = self._document.get_layer(self.canvas.active_layer_id)
            if (
                isinstance(active_layer, BorderLayer)
                and active_layer.border_spec.fill_mode == "pieced"
            ):
                self.open_scrappy_border_dialog(active_layer.id)
                return
        layer = self.canvas.active_grid_layer()
        if layer is None:
            self.statusBar().showMessage("Select a Grid layer to randomize.", 2000)
            return
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return
        if not layer.cells:
            self.statusBar().showMessage("Place blocks or fill cells before randomizing.", 2500)
            return

        selected = [k for k in self.canvas.selected_cells if k in layer.cells]
        target_summary = (
            f"Target: {len(selected)} selected cell(s) on '{layer.name}'"
            if selected
            else f"Target: All {len(layer.cells)} filled cell(s) on '{layer.name}'"
        )
        pools = self._scrappy_fabric_pools()
        all_fabs = self.palette.all_fabrics()
        dialog = ScrappyRandomizeDialog(
            source_pools=pools,
            all_fabrics=all_fabs,
            target_summary=target_summary,
            is_wedding_ring=layer.grid_spec.grid_type == "wedding_ring",
            parent=self,
        )
        if dialog.exec() != ScrappyRandomizeDialog.DialogCode.Accepted:
            return

        self.scrappy_randomize_active_layer(
            fabrics=dialog.selected_fabrics(),
            keep_background_slot=dialog.keep_background_slot(),
            background_fabric=dialog.background_fabric(),
            seed=dialog.seed(),
            cycle_mode=dialog.cycle_mode(),
        )

    def scrappy_randomize_active_layer(
        self,
        *,
        fabrics: list[Fabric] | None = None,
        keep_background_slot: int | None = None,
        background_fabric: Fabric | None = None,
        seed: int | None = None,
        cycle_mode: ScrappyCycleMode = "random",
    ) -> int:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            self.statusBar().showMessage("Select a Grid layer to randomize.", 2000)
            return 0
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return 0

        if fabrics is not None:
            chosen_pool = list(fabrics)
        else:
            # Default to currently visible palette filter, falling back to full library
            chosen_pool = self.palette.visible_fabrics() or self._library_repo.list_fabrics()

        fabric_keys = [self._ensure_document_fabric_key(fab) for fab in chosen_pool]
        if not fabric_keys:
            fabric_keys = list(self._document.fabrics.keys())

        bg_key = (
            self._ensure_document_fabric_key(background_fabric)
            if background_fabric is not None
            else None
        )
        target_cells = self.canvas.selected_cells or None
        if layer.grid_spec.grid_type == "strip":
            count = fill_strip_grid_from_palette(
                self._document,
                layer,
                fabric_keys,
                mode="brick_scrappy" if cycle_mode != "random" else "random",
                seed=seed,
                cell_keys=target_cells,
            )
        else:
            count = scrappy_randomize_cells(
                self._document,
                layer,
                fabric_keys,
                cell_keys=target_cells,
                keep_background_slot=keep_background_slot,
                background_fabric_key=bg_key,
                seed=seed,
                cycle_mode=cycle_mode,
            )
        if count > 0:
            self._mark_modified_and_redraw("Scrappy Randomize")
            self.statusBar().showMessage(f"Randomized fabrics in {count} block(s)", 2500)
        return count

    # ------------------------------------------------------------------
    # Colorways, Alternating A/B Layout, Quilting Overlay & Pattern PDF (Milestone 12)
    # ------------------------------------------------------------------

    def save_current_colorway(self, name: str) -> ColorwayVariation:
        cw = save_colorway(self._document, name)
        self._mark_modified(f"Save Colorway '{cw.name}'")
        self.statusBar().showMessage(f"Saved colorway '{cw.name}'", 2500)
        return cw

    def switch_colorway(self, colorway_id: str) -> ColorwayVariation:
        cw = apply_colorway(self._document, colorway_id)
        self._mark_modified_and_redraw(f"Colorway: {cw.name}")
        self._refresh_properties_panel()
        self.statusBar().showMessage(f"Switched to colorway '{cw.name}'", 2500)
        return cw

    def toggle_next_colorway(self) -> ColorwayVariation | None:
        cw = cycle_next_colorway(self._document)
        if cw is None:
            self.statusBar().showMessage(
                "Save at least one colorway first (Pattern → Colorways).", 2500
            )
            return None
        self._mark_modified_and_redraw(f"Colorway: {cw.name}")
        self._refresh_properties_panel()
        self.statusBar().showMessage(f"Colorway: {cw.name}", 2500)
        return cw

    def _on_manage_colorways(self) -> None:
        dialog = ColorwaysDialog(
            self._document,
            library_repo=self._library_repo,
            parent=self,
        )
        dialog.colorways_changed.connect(self._on_colorways_updated)
        dialog.palettes_changed.connect(self.refresh_saved_palettes)
        dialog.exec()

    def _on_colorways_updated(self) -> None:
        self._mark_modified_and_redraw("Colorway Update")
        self._refresh_properties_panel()

    def apply_alternating_layout(
        self,
        block_a: Block,
        block_b: Block,
        *,
        rot_a: int = 0,
        rot_b: int = 0,
        flip_h_a: bool = False,
        flip_v_a: bool = False,
        flip_h_b: bool = False,
        flip_v_b: bool = False,
        only_empty: bool = False,
    ) -> int:
        layer = self.canvas.active_grid_layer()
        if layer is None or layer.locked or not layer.visible:
            return 0
        if is_fabric_only_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage(
                "Alternating A/B block layouts apply to Square and On-Point grids.", 2500
            )
            return 0
        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        key_a = self._ensure_document_block_key(block_a)
        key_b = self._ensure_document_block_key(block_b)
        slots_a = self._default_slot_fabrics(block_a)
        slots_b = self._default_slot_fabrics(block_b)
        placed = fill_alternating_checkerboard(
            layer,
            block_a_key=key_a,
            slots_a=slots_a,
            block_b_key=key_b,
            slots_b=slots_b,
            rotation_a_deg=rot_a,
            rotation_b_deg=rot_b,
            flip_h_a=flip_h_a,
            flip_v_a=flip_v_a,
            flip_h_b=flip_h_b,
            flip_v_b=flip_v_b,
            cell_keys=geom.all_cell_keys(),
            only_empty=only_empty,
        )
        if placed > 0:
            self._mark_modified_and_redraw("Alternating A/B Layout")
            self.statusBar().showMessage(f"Placed {placed} alternating A/B block(s)", 2500)
        return placed

    def _on_alternating_layout(self) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or is_fabric_only_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage(
                "Select a Square or On-Point grid layer for Alternating A/B Layout.", 2500
            )
            return
        sel = self.palette.active_placeable_block()
        all_blocks = self._library_repo.list_blocks() + [
            block_from_fpp_pattern(pat) for pat in self._library_repo.list_fpp_patterns()
        ]
        dialog = AlternatingLayoutDialog(
            all_blocks,
            default_block_a_name=sel.name if sel is not None else None,
            parent=self,
        )
        if dialog.exec() != AlternatingLayoutDialog.DialogCode.Accepted:
            return
        cfg = dialog.build_config()
        blk_a = cfg["block_a"]
        blk_b = cfg["block_b"]
        if isinstance(blk_a, Block) and isinstance(blk_b, Block):
            self.apply_alternating_layout(
                blk_a,
                blk_b,
                rot_a=int(cfg["rot_a"]),  # type: ignore[arg-type]
                rot_b=int(cfg["rot_b"]),  # type: ignore[arg-type]
                flip_h_a=bool(cfg["flip_h_a"]),
                flip_v_a=bool(cfg["flip_v_a"]),
                flip_h_b=bool(cfg["flip_h_b"]),
                flip_v_b=bool(cfg["flip_v_b"]),
                only_empty=bool(cfg["only_empty"]),
            )

    def set_quilting_overlay(
        self,
        spec: QuiltingOverlaySpec,
        *,
        record_history: bool = True,
    ) -> None:
        self._document.quilting_overlay = copy.deepcopy(spec)
        self._mark_modified_and_redraw("Quilting Preview", record_history=record_history)

    def _on_quilting_overlay(self) -> None:
        before = copy.deepcopy(self._document.quilting_overlay)
        dialog = QuiltingOverlayDialog(self._document.quilting_overlay, parent=self)
        dialog.overlay_changed.connect(
            lambda sp: self.set_quilting_overlay(sp, record_history=False)
        )
        dialog.exec()
        if self._document.quilting_overlay != before:
            self._mark_modified("Quilting Preview", record_history=True)

    def open_photo_to_quilt_studio(self) -> None:
        """Launch the Photo-to-Quilt Studio (Stage 1 Mosaic/HST & Stage 2 Geometric FPP)."""
        dialog = PhotoToQuiltDialog(
            library_fabrics=self._library_repo.list_fabrics(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            library_repo=self._library_repo,
            parent=self,
        )
        dialog.palette_saved.connect(lambda _p: self.refresh_saved_palettes())
        if dialog.exec() != PhotoToQuiltDialog.DialogCode.Accepted:
            return

        choice = dialog.action_choice
        if choice == "create_quilt" and dialog.mosaic_result is not None:
            if not self._confirm_discard_changes():
                return
            doc = dialog.mosaic_result.document
            self.load_document(doc, file_path=None)
            self._is_modified = True
            self._update_window_title()
            self.statusBar().showMessage(
                f"Created mosaic quilt '{doc.name}' "
                f"({dialog.mosaic_result.cols}×{dialog.mosaic_result.rows} cells).",
                3500,
            )
        elif dialog.fpp_result is not None:
            pat = dialog.fpp_result.pattern
            if choice == "open_fpp_designer":
                self.open_fpp_designer(pat, reference_photo_path=dialog.photo_path)
            elif choice == "save_fpp":
                self._save_fpp_pattern_to_library(pat)
                self._refresh_palette()
                self.palette.upper_tabs.setCurrentIndex(1)
            elif choice == "place_fpp":
                saved = self._save_fpp_pattern_to_library(pat)
                self._refresh_palette()
                self.palette.upper_tabs.setCurrentIndex(1)
                self.place_fpp_pattern_on_quilt(saved)
