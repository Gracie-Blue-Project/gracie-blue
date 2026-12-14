from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (
    QFileDialog,
    QMenu,
)

from gracie_blue.geometry import (
    is_modular_grid,
)
from gracie_blue.models import (
    BackgroundLayer,
    Block,
    BorderLayer,
    FreeformLayer,
    GridLayer,
)
from gracie_blue.storage import (
    export_blocks_pack,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.main_window.constants import (
    BLOCK_PACK_FILE_FILTER,
)


class MainWindowContextMenuMixin:
    """MainWindowContextMenuMixin for MainWindow."""

    # ------------------------------------------------------------------
    # Right-Click Context Menus (Blocks Palette, Layers Panel, Canvas Select/Move)
    # ------------------------------------------------------------------

    def _on_use_block_from_context_menu(self, block: Block) -> None:
        self.palette.select_block_by_name(block.name)
        self.set_tool(CanvasTool.PLACE_BLOCK)

    def _on_fill_with_block_from_context_menu(self, block: Block) -> None:
        self.palette.select_block_by_name(block.name)
        layer = self.canvas.active_grid_layer()
        if layer is not None and is_modular_grid(layer.grid_spec.grid_type):
            self.modular_fill_quilt()
        else:
            self.fill_empty_cells_on_active_layer()

    def _on_export_single_block(self, block: Block) -> None:
        safe = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in block.name).strip(
            "_"
        )
        default_name = f"{safe or 'block'}.gracieblock"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            f"Export '{block.name}' Block Pack",
            default_name,
            BLOCK_PACK_FILE_FILTER,
        )
        if not selected:
            return
        target = Path(selected)
        if not target.suffix:
            target = target.with_suffix(".gracieblock")
        export_blocks_pack([block], target)
        self.statusBar().showMessage(f"Exported '{block.name}' to {target.name}", 3000)

    def _on_layer_grid_color_from_context_menu(self, layer_id: str) -> None:
        if self.canvas.active_layer_id != layer_id:
            self.select_active_layer(layer_id)
        self.properties_panel._on_pick_grid_line_color()

    def _on_layer_convert_to_modular_from_context_menu(self, layer_id: str) -> None:
        if self.canvas.active_layer_id != layer_id:
            self.select_active_layer(layer_id)
        self.convert_active_grid_to_modular()

    def _rotate_selected_modular_blocks(self, delta_deg: float) -> None:
        multi = self.canvas.selected_freeform_items
        if not multi:
            return
        layer_id = multi[0][0]
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        if not isinstance(layer, GridLayer) or layer.locked:
            return
        changed = False
        for _lid, kind, iid in multi:
            if kind != "block":
                continue
            try:
                fb = layer.get_modular_block(iid)
            except KeyError:
                continue
            fb.rotation_deg = (fb.rotation_deg + delta_deg) % 360.0
            changed = True
        if changed:
            self._mark_modified_and_redraw("Rotate Block")
            self._refresh_properties_panel()

    def _flip_selected_modular_blocks(self, axis: str) -> None:
        multi = self.canvas.selected_freeform_items
        if not multi:
            return
        layer_id = multi[0][0]
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        if not isinstance(layer, GridLayer) or layer.locked:
            return
        changed = False
        for _lid, kind, iid in multi:
            if kind != "block":
                continue
            try:
                fb = layer.get_modular_block(iid)
            except KeyError:
                continue
            if axis == "h":
                fb.flip_h = not fb.flip_h
            else:
                fb.flip_v = not fb.flip_v
            changed = True
        if changed:
            self._mark_modified_and_redraw("Flip Block")
            self._refresh_properties_panel()

    def _add_align_submenu(self, parent_menu: QMenu) -> QMenu:
        align_menu = parent_menu.addMenu("Align && Distribute")
        align_menu.addAction(
            "Align Left Edges", lambda: self.align_selected_canvas_items("left")
        )
        align_menu.addAction(
            "Align Centers Horizontally", lambda: self.align_selected_canvas_items("center_x")
        )
        align_menu.addAction(
            "Align Right Edges", lambda: self.align_selected_canvas_items("right")
        )
        align_menu.addSeparator()
        align_menu.addAction(
            "Align Top Edges", lambda: self.align_selected_canvas_items("top")
        )
        align_menu.addAction(
            "Align Centers Vertically", lambda: self.align_selected_canvas_items("center_y")
        )
        align_menu.addAction(
            "Align Bottom Edges", lambda: self.align_selected_canvas_items("bottom")
        )
        align_menu.addSeparator()
        align_menu.addAction(
            "Distribute Horizontally", lambda: self.align_selected_canvas_items("distribute_h")
        )
        align_menu.addAction(
            "Distribute Vertically", lambda: self.align_selected_canvas_items("distribute_v")
        )
        return align_menu

    def build_canvas_context_menu(self, hit_info: dict[str, object]) -> QMenu:
        """Build a context-aware right-click menu for Select / Move mode on the canvas."""
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        kind = str(hit_info.get("kind", "empty"))
        layer_id = str(hit_info.get("layer_id", "") or self.canvas.active_layer_id or "")
        item_id = str(hit_info.get("item_id", ""))
        cell_key = str(hit_info.get("cell_key", ""))
        patch_idx = hit_info.get("patch_index")
        x_in = float(hit_info.get("x_in", 0.0))  # type: ignore[arg-type]
        y_in = float(hit_info.get("y_in", 0.0))  # type: ignore[arg-type]

        target_layer = None
        if layer_id:
            try:
                target_layer = self._document.get_layer(layer_id)
            except KeyError:
                target_layer = None

        multi_sel = self.canvas.selected_freeform_items
        sel_count = len(multi_sel)
        locked = target_layer.locked if target_layer is not None else False

        # 1. Modular Block(s)
        if kind == "block" and isinstance(target_layer, GridLayer):
            copy_act = menu.addAction("Copy (Ctrl+C)", self.copy_selected_cells)
            copy_act.setEnabled(sel_count > 0)
            paste_act = menu.addAction("Paste (Ctrl+V)", self.paste_cells)
            paste_act.setEnabled(self._item_clipboard is not None and not locked)
            dup_act = menu.addAction(
                "Duplicate (Ctrl+D)", self._on_duplicate_selected_freeform
            )
            dup_act.setEnabled(not locked)

            menu.addSeparator()
            rot_act = menu.addAction(
                "Rotate 90° CW", lambda: self._rotate_selected_modular_blocks(90.0)
            )
            rot_act.setEnabled(not locked)
            fh_act = menu.addAction(
                "Flip Horizontal", lambda: self._flip_selected_modular_blocks("h")
            )
            fh_act.setEnabled(not locked)
            fv_act = menu.addAction(
                "Flip Vertical", lambda: self._flip_selected_modular_blocks("v")
            )
            fv_act.setEnabled(not locked)

            menu.addSeparator()
            if sel_count == 1:
                row_act = menu.addAction(
                    "Fill Horizontally (Row Run)", lambda: self.modular_fill_run("horizontal")
                )
                row_act.setEnabled(not locked)
                col_act = menu.addAction(
                    "Fill Vertically (Column Run)", lambda: self.modular_fill_run("vertical")
                )
                col_act.setEnabled(not locked)
                if item_id:
                    try:
                        mod_fb = target_layer.get_modular_block(item_id)
                        mod_blk = self._document.blocks.get(mod_fb.block_key)
                    except KeyError:
                        mod_fb, mod_blk = None, None
                    if mod_fb is not None and mod_blk is not None and mod_blk.is_fpp:
                        menu.addSeparator()
                        efpp_act = menu.addAction(
                            "Edit FPP Pattern in FPP Designer…",
                            lambda bk=mod_fb.block_key: self.edit_placed_fpp_block(bk),
                        )
                        efpp_act.setEnabled(not locked)
                        menu.addAction(
                            "Export 1:1 Mirrored FPP PDF…",
                            lambda bk=mod_fb.block_key, w=mod_fb.width_in * mod_fb.scale,
                            h=mod_fb.height_in * mod_fb.scale, sf=mod_fb.slot_fabrics,
                            po=mod_fb.patch_overrides: self.export_placed_fpp_block_pdf(
                                bk,
                                width_in=w,
                                height_in=h,
                                slot_fabrics=sf,
                                patch_overrides=po,
                            ),
                        )
                if isinstance(patch_idx, int) and item_id:
                    fc_act = menu.addAction(
                        "Fussy Cut This Patch…",
                        lambda lid=layer_id, iid=item_id, pi=patch_idx: (
                            self.open_fussy_cut_for_floating_patch(lid, iid, pi)
                        ),
                    )
                    fc_act.setEnabled(not locked)
            else:
                align_m = self._add_align_submenu(menu)
                align_m.setEnabled(not locked)

            menu.addSeparator()
            del_act = menu.addAction(
                f"Delete ({sel_count} Blocks)" if sel_count > 1 else "Delete Block",
                self._on_delete_selected_freeform,
            )
            del_act.setEnabled(not locked)
            return menu

        # 2. Freeform / Appliqué shape(s) or floating block(s)
        if kind in ("polygon", "block") and isinstance(target_layer, FreeformLayer):
            if kind == "polygon" and sel_count == 1:
                edit_pts = menu.addAction(
                    "Exit Edit Points"
                    if self.canvas.freeform_node_edit_mode
                    else "Edit Points",
                    lambda: self.canvas.set_freeform_node_edit_mode(
                        not self.canvas.freeform_node_edit_mode
                    ),
                )
                edit_pts.setEnabled(not locked)
                menu.addSeparator()

            menu.addAction("Copy (Ctrl+C)", self.copy_selected_cells)
            paste_act = menu.addAction("Paste (Ctrl+V)", self.paste_cells)
            paste_act.setEnabled(self._item_clipboard is not None and not locked)
            dup_act = menu.addAction(
                "Duplicate (Ctrl+D)", self._on_duplicate_selected_freeform
            )
            dup_act.setEnabled(not locked)

            menu.addSeparator()
            if sel_count == 1:
                fh_act = menu.addAction(
                    "Flip Horizontal", lambda: self._on_flip_selected_freeform("h")
                )
                fh_act.setEnabled(not locked)
                fv_act = menu.addAction(
                    "Flip Vertical", lambda: self._on_flip_selected_freeform("v")
                )
                fv_act.setEnabled(not locked)
                fwd_act = menu.addAction(
                    "Bring Forward", lambda: self._on_reorder_selected_freeform("forward")
                )
                fwd_act.setEnabled(not locked)
                bwd_act = menu.addAction(
                    "Send Backward", lambda: self._on_reorder_selected_freeform("backward")
                )
                bwd_act.setEnabled(not locked)
                ctr_act = menu.addAction("Center on Quilt", self._on_center_selected_freeform)
                ctr_act.setEnabled(not locked)
                if kind == "polygon" and item_id:
                    fc_act = menu.addAction(
                        "Fussy Cut Fabric…",
                        lambda lid=layer_id, pid=item_id: (
                            self.open_fussy_cut_for_freeform_polygon(lid, pid)
                        ),
                    )
                    fc_act.setEnabled(not locked)
                elif kind == "block" and item_id:
                    try:
                        ff_fb = target_layer.get_block(item_id)
                        ff_blk = self._document.blocks.get(ff_fb.block_key)
                    except KeyError:
                        ff_fb, ff_blk = None, None
                    if ff_fb is not None and ff_blk is not None and ff_blk.is_fpp:
                        efpp_act = menu.addAction(
                            "Edit FPP Pattern in FPP Designer…",
                            lambda bk=ff_fb.block_key: self.edit_placed_fpp_block(bk),
                        )
                        efpp_act.setEnabled(not locked)
                        menu.addAction(
                            "Export 1:1 Mirrored FPP PDF…",
                            lambda bk=ff_fb.block_key, w=ff_fb.width_in * ff_fb.scale,
                            h=ff_fb.height_in * ff_fb.scale, sf=ff_fb.slot_fabrics,
                            po=ff_fb.patch_overrides: self.export_placed_fpp_block_pdf(
                                bk,
                                width_in=w,
                                height_in=h,
                                slot_fabrics=sf,
                                patch_overrides=po,
                            ),
                        )
                    if isinstance(patch_idx, int):
                        fc_act = menu.addAction(
                            "Fussy Cut This Patch…",
                            lambda lid=layer_id, iid=item_id, pi=patch_idx: (
                                self.open_fussy_cut_for_floating_patch(lid, iid, pi)
                            ),
                        )
                        fc_act.setEnabled(not locked)
            else:
                align_m = self._add_align_submenu(menu)
                align_m.setEnabled(not locked)

            menu.addSeparator()
            del_act = menu.addAction(
                f"Delete ({sel_count} Items)" if sel_count > 1 else "Delete",
                self._on_delete_selected_freeform,
            )
            del_act.setEnabled(not locked)
            return menu

        # 3. Fixed Grid Cell
        if kind == "grid_cell" and isinstance(target_layer, GridLayer) and cell_key:
            has_block = cell_key in target_layer.cells
            if has_block:
                rot_act = menu.addAction(
                    "Rotate 90° CW",
                    lambda lid=layer_id, ck=cell_key: self._rotate_cell(
                        ck, ccw=False, layer_id=lid
                    ),
                )
                rot_act.setEnabled(not locked)
                fh_act = menu.addAction(
                    "Flip Horizontal",
                    lambda lid=layer_id, ck=cell_key: self._flip_cell(
                        ck, vertical=False, layer_id=lid
                    ),
                )
                fh_act.setEnabled(not locked)
                fv_act = menu.addAction(
                    "Flip Vertical",
                    lambda lid=layer_id, ck=cell_key: self._flip_cell(
                        ck, vertical=True, layer_id=lid
                    ),
                )
                fv_act.setEnabled(not locked)
                menu.addSeparator()
                menu.addAction("Copy Selected Cells (Ctrl+C)", self.copy_selected_cells)
            paste_act = menu.addAction("Paste Cells (Ctrl+V)", self.paste_cells)
            paste_act.setEnabled(self._cell_clipboard is not None and not locked)
            if has_block:
                cell_pl = target_layer.cells.get(cell_key)
                cell_blk = (
                    self._document.blocks.get(cell_pl.block_key)
                    if cell_pl is not None
                    else None
                )
                if cell_pl is not None and cell_blk is not None:
                    if cell_pl.has_custom_transform():
                        r_fit = menu.addAction(
                            "Reset Transform / Fit Cell",
                            lambda lid=layer_id, ck=cell_key: (
                                self._on_placed_block_reset_requested(lid, "cell", ck, "fit_cell")
                            ),
                        )
                        r_fit.setEnabled(not locked)
                    if cell_blk.effective_suggested_size_in() is not None:
                        r_sugg = menu.addAction(
                            "Reset to Suggested Size",
                            lambda lid=layer_id, ck=cell_key: (
                                self._on_placed_block_reset_requested(lid, "cell", ck, "suggested")
                            ),
                        )
                        r_sugg.setEnabled(not locked)
                if cell_pl is not None and cell_blk is not None and cell_blk.is_fpp:
                    eff_cw, eff_ch = cell_pl.effective_size_in(
                        target_layer.grid_spec.cell_width_in,
                        target_layer.grid_spec.cell_height_in,
                    )
                    efpp_act = menu.addAction(
                        "Edit FPP Pattern in FPP Designer…",
                        lambda bk=cell_pl.block_key: self.edit_placed_fpp_block(bk),
                    )
                    efpp_act.setEnabled(not locked)
                    menu.addAction(
                        "Export 1:1 Mirrored FPP PDF…",
                        lambda bk=cell_pl.block_key, w=eff_cw,
                        h=eff_ch, sf=cell_pl.slot_fabrics,
                        po=cell_pl.patch_overrides: self.export_placed_fpp_block_pdf(
                            bk,
                            width_in=w,
                            height_in=h,
                            slot_fabrics=sf,
                            patch_overrides=po,
                        ),
                    )
                    menu.addSeparator()
                save_blk = menu.addAction(
                    "Save Selection as Block…", self._on_save_selection_as_block
                )
                save_blk.setEnabled(bool(self.canvas.selected_cells))
                if isinstance(patch_idx, int):
                    fc_act = menu.addAction(
                        "Fussy Cut This Patch…",
                        lambda lid=layer_id, ck=cell_key, pi=patch_idx: (
                            self.open_fussy_cut_for_grid_patch(lid, ck, pi)
                        ),
                    )
                    fc_act.setEnabled(not locked)
                menu.addSeparator()
                sel_occupied = (
                    [ck for ck in self.canvas.selected_cells if ck in target_layer.cells]
                    if (
                        layer_id == self.canvas.active_layer_id
                        and cell_key in self.canvas.selected_cells
                    )
                    else []
                )
                if len(sel_occupied) > 1:
                    clr_act = menu.addAction(
                        f"Clear {len(sel_occupied)} Selected Cells",
                        lambda lid=layer_id, cks=list(sel_occupied): self._clear_cells(lid, cks),
                    )
                else:
                    clr_act = menu.addAction(
                        "Clear Cell",
                        lambda lid=layer_id, ck=cell_key: self._clear_cell(ck, layer_id=lid),
                    )
                clr_act.setEnabled(not locked)
            else:
                fill_act = menu.addAction(
                    "Fill Empty Cells", self.fill_empty_cells_on_active_layer
                )
                fill_act.setEnabled(not locked)
            return menu

        # 4. Border Layer Piece
        if kind == "border" and isinstance(target_layer, BorderLayer):
            menu.addAction(
                f"Select Border Layer ({target_layer.name})",
                lambda lid=layer_id: self.select_active_layer(lid),
            )
            bspec = target_layer.border_spec
            if bspec.fill_mode == "pieced" and bspec.pieced_block_key:
                bblk = self._document.blocks.get(bspec.pieced_block_key)
                if bblk is not None and bblk.is_fpp:
                    active_w = [
                        w
                        for w in (
                            bspec.widths_in.top,
                            bspec.widths_in.right,
                            bspec.widths_in.bottom,
                            bspec.widths_in.left,
                        )
                        if w > 0
                    ]
                    bh = active_w[0] if active_w else bspec.pieced_unit_length_in
                    menu.addSeparator()
                    efpp_act = menu.addAction(
                        "Edit Border FPP Pattern in FPP Designer…",
                        lambda bk=bspec.pieced_block_key: self.edit_placed_fpp_block(bk),
                    )
                    efpp_act.setEnabled(not locked)
                    menu.addAction(
                        "Export Border Unit 1:1 Mirrored FPP PDF…",
                        lambda bk=bspec.pieced_block_key, w=bspec.pieced_unit_length_in,
                        h=bh, sf=bspec.pieced_slot_fabrics: self.export_placed_fpp_block_pdf(
                            bk,
                            width_in=w,
                            height_in=h,
                            slot_fabrics=sf,
                        ),
                    )
            menu.addSeparator()
            menu.addAction("Fit Quilt in View", self.canvas.fit_quilt_in_view)
            return menu

        # 4b. Background Layer
        if kind == "background" and isinstance(target_layer, BackgroundLayer):
            menu.addAction(
                f"Select Background Layer ({target_layer.name})",
                lambda lid=layer_id: self.select_active_layer(lid),
            )
            pick_act = menu.addAction(
                "Change Background Fabric / Color…",
                lambda lid=layer_id: self._on_pick_background_fabric(lid),
            )
            pick_act.setEnabled(not locked)
            menu.addSeparator()
            menu.addAction("Fit Quilt in View", self.canvas.fit_quilt_in_view)
            return menu

        # 5. Empty Canvas Space
        is_mod_active = isinstance(target_layer, GridLayer) and is_modular_grid(
            target_layer.grid_spec.grid_type
        )
        is_ff_active = isinstance(target_layer, FreeformLayer)
        if (is_mod_active or is_ff_active) and self._item_clipboard is not None:
            p_act = menu.addAction("Paste (Ctrl+V)", self.paste_cells)
            p_act.setEnabled(not locked)
            menu.addSeparator()
        elif isinstance(target_layer, GridLayer) and self._cell_clipboard is not None:
            p_act = menu.addAction("Paste Cells (Ctrl+V)", self.paste_cells)
            p_act.setEnabled(not locked)
            menu.addSeparator()

        if is_mod_active:
            reg_act = menu.addAction(
                "Fill Empty Region Here",
                lambda x=x_in, y=y_in: self.modular_fill_empty_region_at(x, y),
            )
            reg_act.setEnabled(not locked)
            fq_act = menu.addAction(
                "Fill Quilt with Block…", lambda: self._on_modular_fill_requested("options")
            )
            fq_act.setEnabled(not locked)
            row_act = menu.addAction(
                "Fill Horizontally (Row Run)", lambda: self.modular_fill_run("horizontal")
            )
            row_act.setEnabled(not locked)
            col_act = menu.addAction(
                "Fill Vertically (Column Run)", lambda: self.modular_fill_run("vertical")
            )
            col_act.setEnabled(not locked)
            menu.addSeparator()

        menu.addAction("Fit Quilt in View", self.canvas.fit_quilt_in_view)
        menu.addAction(self.action_toggle_grid)
        menu.addAction(self.action_toggle_seams)
        return menu

    def _on_canvas_context_menu_requested(
        self,
        global_pos: QPoint,
        hit_info: dict[str, object],
    ) -> None:
        menu = self.build_canvas_context_menu(hit_info)
        menu.exec(global_pos)
