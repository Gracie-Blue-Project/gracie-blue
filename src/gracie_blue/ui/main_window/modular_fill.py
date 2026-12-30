from __future__ import annotations

from gracie_blue.geometry import (
    create_grid_geometry,
    is_modular_grid,
)
from gracie_blue.models import (
    FreeformLayer,
    GridLayer,
    RectBounds,
)
from gracie_blue.operations import (
    AlignMode,
    FillRunDirection,
    align_canvas_items,
    convert_square_grid_to_modular,
    copy_canvas_items,
    copy_grid_cells,
    distribute_canvas_items,
    fill_modular_empty_region,
    fill_modular_quilt,
    fill_modular_run,
    paste_canvas_items,
    paste_grid_cells,
)
from gracie_blue.ui.fill_dialogs import ModularFillDialog


class MainWindowModularFillMixin:
    """MainWindowModularFillMixin for MainWindow."""

    def copy_selected_cells(self) -> bool:
        # 1. Check Modular / Freeform item selection first
        multi_ff = self.canvas.selected_freeform_items
        if multi_ff:
            layer_id = multi_ff[0][0]
            try:
                ff_layer = self._document.get_layer(layer_id)
            except KeyError:
                ff_layer = None
            if ff_layer is not None:
                pairs = [(k, iid) for _lid, k, iid in multi_ff]
                clip = copy_canvas_items(self._document, ff_layer, pairs)
                if clip is not None:
                    self._item_clipboard = clip
                    self.action_paste_cells.setEnabled(True)
                    self.tool_options.set_clipboard_available(True)
                    noun = "block" if isinstance(ff_layer, GridLayer) else "item"
                    suffix = "" if clip.item_count == 1 else "s"
                    self.statusBar().showMessage(
                        f"Copied {clip.item_count} {noun}{suffix} to clipboard", 2500
                    )
                    return True

        # 2. Otherwise copy selected grid cells on fixed GridLayer
        layer = self.canvas.active_grid_layer()
        selected = self.canvas.selected_cells
        if layer is None or not selected:
            self.statusBar().showMessage(
                "Select grid cells, blocks, or shapes to copy first.", 2000
            )
            return False
        clipboard = copy_grid_cells(layer, selected)
        if clipboard is None:
            self.statusBar().showMessage("Selected cells have no placed blocks to copy.", 2000)
            return False
        self._cell_clipboard = clipboard
        self.action_paste_cells.setEnabled(True)
        self.tool_options.set_clipboard_available(True)
        self.statusBar().showMessage(
            f"Copied {len(clipboard.relative_cells)} block(s) to clipboard", 2500
        )
        return True

    def paste_cells(self, target_cell_key: str | None = None) -> list[str]:
        active_id = self.canvas.active_layer_id
        active_layer = None
        if active_id is not None:
            try:
                active_layer = self._document.get_layer(active_id)
            except KeyError:
                active_layer = None

        # 1. Paste Modular / Freeform items when active layer is Modular or Freeform
        is_mod_or_ff = isinstance(active_layer, FreeformLayer) or (
            isinstance(active_layer, GridLayer)
            and is_modular_grid(active_layer.grid_spec.grid_type)
        )
        if is_mod_or_ff and active_layer is not None and self._item_clipboard is not None:
            if active_layer.locked:
                self.statusBar().showMessage("Active layer is locked.", 2000)
                return []
            created = paste_canvas_items(
                self._document,
                active_layer,
                self._item_clipboard,
                snap_flush=True,
            )
            if created:
                self._mark_modified_and_redraw(f"Paste {len(created)} Item(s)")
                self.canvas.set_selected_freeform_items(
                    [(active_layer.id, k, iid) for k, iid in created]
                )
                self._refresh_properties_panel()
                self.statusBar().showMessage(f"Pasted {len(created)} item(s)", 2500)
            return [iid for _k, iid in created]

        # 2. Otherwise paste fixed grid cells
        layer = self.canvas.active_grid_layer()
        if layer is None or self._cell_clipboard is None:
            return []
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return []
        anchor = target_cell_key
        if anchor is None:
            selected = self.canvas.selected_cells
            anchor = selected[0] if selected else "0,0"
        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        valid_keys = set(geom.all_cell_keys())
        pasted = paste_grid_cells(
            layer,
            self._cell_clipboard,
            anchor,
            valid_cell_keys=valid_keys,
        )
        if pasted:
            self._mark_modified_and_redraw("Paste Cells")
            self.canvas.set_selected_cells(pasted)
            self.statusBar().showMessage(f"Pasted {len(pasted)} block(s)", 2500)
        return pasted

    def _on_modular_fill_requested(self, mode: str) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage(
                "Select a Modular layer (or use Layer → Convert Square Grid to Modular).", 3500
            )
            return
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return

        if mode == "quilt_uniform":
            self.modular_fill_quilt()
        elif mode == "quilt_brick":
            self.modular_fill_quilt(brick_offset=True)
        elif mode == "quilt_alt_rotate":
            self.modular_fill_quilt(alternating_rotate=True)
        elif mode == "row":
            self.modular_fill_run("horizontal")
        elif mode == "column":
            self.modular_fill_run("vertical")
        elif mode == "options":
            blk = self.palette.active_placeable_block()
            if blk is None:
                return
            bw, bh = self.tool_options.modular_block_size_in()
            dlg = ModularFillDialog(
                block_name=blk.name,
                width_in=bw,
                height_in=bh,
                parent=self,
            )
            if dlg.exec() != ModularFillDialog.DialogCode.Accepted:
                return
            chosen = dlg.fill_mode()
            if chosen == "quilt":
                self.modular_fill_quilt(
                    brick_offset=dlg.brick_offset(),
                    alternating_rotate=dlg.alternating_rotate(),
                    gutter_in=dlg.gutter_in(),
                    skip_occupied=dlg.skip_occupied(),
                )
            elif chosen == "row":
                self.modular_fill_run(
                    "horizontal",
                    alternating_rotate=dlg.alternating_rotate(),
                    gutter_in=dlg.gutter_in(),
                    stop_at_obstacles=dlg.skip_occupied(),
                )
            elif chosen == "column":
                self.modular_fill_run(
                    "vertical",
                    alternating_rotate=dlg.alternating_rotate(),
                    gutter_in=dlg.gutter_in(),
                    stop_at_obstacles=dlg.skip_occupied(),
                )

    def modular_fill_quilt(
        self,
        *,
        brick_offset: bool = False,
        alternating_rotate: bool = False,
        gutter_in: float = 0.0,
        skip_occupied: bool = True,
    ) -> int:
        """Fill the active Modular GridLayer with the selected block using its W x H size."""
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
            return 0
        block = self.palette.active_placeable_block()
        if block is None:
            return 0
        bw, bh = self.tool_options.modular_block_size_in()
        rot = float(self.tool_options.placement_rotation_deg())
        fh = self.tool_options.placement_flip_h()
        fv = self.tool_options.placement_flip_v()
        block_key = self._ensure_document_block_key(block)
        slot_fabrics = self._default_slot_fabrics(block)
        created = fill_modular_quilt(
            self._document,
            layer,
            block_key,
            slot_fabrics,
            width_in=bw,
            height_in=bh,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
            brick_offset=brick_offset,
            alternating_rotate=alternating_rotate,
            gutter_in=gutter_in,
            skip_occupied=skip_occupied,
        )
        if created:
            self._mark_modified_and_redraw(f"Fill Quilt ({len(created)} Blocks)")
            self.statusBar().showMessage(
                f"Filled quilt with {len(created)} × {block.name}", 3000
            )
        else:
            self.statusBar().showMessage("No open space available for this block size.", 2500)
        return len(created)

    def modular_fill_run(
        self,
        direction: FillRunDirection,
        *,
        alternating_rotate: bool = False,
        gutter_in: float = 0.0,
        stop_at_obstacles: bool = True,
    ) -> int:
        """Fill a horizontal row or vertical column on the active Modular GridLayer."""
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
            return 0

        # If a Modular block is selected, extend that exact block's size/fabrics/band!
        sel = self.canvas.selected_freeform_item
        if sel is not None and sel[0] == layer.id and sel[1] == "block":
            try:
                anchor_fb = layer.get_modular_block(sel[2])
            except KeyError:
                anchor_fb = None
        else:
            anchor_fb = None

        if anchor_fb is not None:
            block_key = anchor_fb.block_key
            slot_fabrics = dict(anchor_fb.slot_fabrics)
            bw = anchor_fb.width_in * anchor_fb.scale
            bh = anchor_fb.height_in * anchor_fb.scale
            rot = anchor_fb.rotation_deg
            fh = anchor_fb.flip_h
            fv = anchor_fb.flip_v
            ax, ay = anchor_fb.x_in, anchor_fb.y_in
            blk_name = anchor_fb.name or block_key
        else:
            block = self.palette.active_placeable_block()
            if block is None:
                return 0
            bw, bh = self.tool_options.modular_block_size_in()
            rot = float(self.tool_options.placement_rotation_deg())
            fh = self.tool_options.placement_flip_h()
            fv = self.tool_options.placement_flip_v()
            block_key = self._ensure_document_block_key(block)
            slot_fabrics = self._default_slot_fabrics(block)
            rot_odd = round(rot / 90.0) % 2 == 1
            fw, f_h = (bh, bw) if rot_odd else (bw, bh)
            ax, ay = fw * 0.5, f_h * 0.5
            blk_name = block.name

        created = fill_modular_run(
            self._document,
            layer,
            direction,
            block_key,
            slot_fabrics,
            anchor_x_in=ax,
            anchor_y_in=ay,
            width_in=bw,
            height_in=bh,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
            alternating_rotate=alternating_rotate,
            gutter_in=gutter_in,
            stop_at_obstacles=stop_at_obstacles,
        )
        if created:
            label = "Fill Horizontal Row" if direction == "horizontal" else "Fill Vertical Column"
            self._mark_modified_and_redraw(label)
            self.statusBar().showMessage(
                f"Added {len(created)} × {blk_name} along {direction} run", 3000
            )
        else:
            self.statusBar().showMessage(f"No open room along {direction} run.", 2500)
        return len(created)

    def align_selected_canvas_items(self, mode: str) -> int:
        """Align 1+ selected item(s) (1 = quilt canvas bounds) or distribute 3+ items."""
        multi = self.canvas.selected_freeform_items
        if not multi:
            return 0
        layer_id = multi[0][0]
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return 0
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return 0
        pairs = [(k, iid) for _lid, k, iid in multi]
        if mode == "distribute_h":
            moved = distribute_canvas_items(layer, pairs, "horizontal")
            label = "Distribute Horizontally"
        elif mode == "distribute_v":
            moved = distribute_canvas_items(layer, pairs, "vertical")
            label = "Distribute Vertically"
        else:
            from gracie_blue.models import RectBounds

            align_mode: AlignMode = mode  # type: ignore[assignment]
            cb = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
            moved = align_canvas_items(layer, pairs, align_mode, canvas_bounds=cb)
            label = f"Align ({mode})"
        if moved > 0:
            self._mark_modified_and_redraw(label)
            self._refresh_properties_panel()
        return moved

    def convert_active_grid_to_modular(self) -> int:
        """Convert the active non-modular GridLayer into a Modular multi-size layout."""
        layer = self.canvas.active_grid_layer()
        if layer is None:
            self.statusBar().showMessage("Select a Grid layer to convert.", 2500)
            return 0
        if is_modular_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage("Active layer is already a Modular layout.", 2500)
            return 0
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return 0
        count = convert_square_grid_to_modular(self._document, layer)
        self.canvas.set_selected_cells([])
        self._mark_modified_and_redraw("Convert Grid to Modular")
        self._sync_grid_mode_ui()
        self._refresh_layers_panel()
        self._refresh_properties_panel()
        self.statusBar().showMessage(
            f"Converted '{layer.name}' to Modular layout ({count} block(s) preserved)", 3500
        )
        return count

    def modular_fill_empty_region_at(self, x_in: float, y_in: float) -> int:
        """Fill the open rectangular gap around ``(x_in, y_in)`` on the active Modular layer."""
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type) or layer.locked:
            return 0
        block = self.palette.active_placeable_block()
        if block is None:
            return 0
        bw, bh = self.tool_options.modular_block_size_in()
        rot = float(self.tool_options.placement_rotation_deg())
        fh = self.tool_options.placement_flip_h()
        fv = self.tool_options.placement_flip_v()
        block_key = self._ensure_document_block_key(block)
        slot_fabrics = self._default_slot_fabrics(block)
        created = fill_modular_empty_region(
            self._document,
            layer,
            x_in,
            y_in,
            block_key,
            slot_fabrics,
            width_in=bw,
            height_in=bh,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
        )
        if created:
            self._mark_modified_and_redraw(f"Fill Empty Region ({len(created)} Blocks)")
            self.statusBar().showMessage(
                f"Filled empty region with {len(created)} × {block.name}", 3000
            )
        else:
            self.statusBar().showMessage("No open space fits the selected block here.", 2500)
        return len(created)
