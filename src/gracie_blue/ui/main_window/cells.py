from __future__ import annotations

from PySide6.QtCore import Qt

from gracie_blue.geometry import (
    StripGrid,
    create_grid_geometry,
    is_fabric_only_grid,
    is_modular_grid,
    snap_modular_block_position,
)
from gracie_blue.models import (
    BackgroundLayer,
    Block,
    BorderLayer,
    CellPlacement,
    Fabric,
    FloatingBlock,
    GridLayer,
    Patch,
    RectBounds,
)
from gracie_blue.operations import (
    BackgroundTarget,
    BorderCornerstoneTarget,
    BorderEdgeTarget,
    BorderPiecedPatchTarget,
    GridPatchTarget,
    GridSashingTarget,
    RecolorScope,
    recolor,
    swap_fabric_in_document,
    swap_fabric_in_layer,
    symmetric_cell_transforms,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.tool_options import FreeformDrawMode, RotateClickAction


class MainWindowCellsMixin:
    """MainWindowCellsMixin for MainWindow."""

    def _solid_square_block(self) -> Block:
        solid = self._library_repo.get_block_by_name("Solid Square")
        if solid is not None:
            return solid
        return Block(
            name="Solid Square",
            patches=[
                Patch(
                    patch_index=0,
                    points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                    color_slot=1,
                )
            ],
            is_builtin=True,
        )

    def _strip_symmetric_targets(self, layer: GridLayer, cell_key: str) -> list[str]:
        if (
            layer.grid_spec.grid_type == "strip"
            and layer.grid_spec.strip_symmetry_mode != "none"
        ):
            bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
            geom = create_grid_geometry(layer.grid_spec, canvas_bounds=bounds)
            if isinstance(geom, StripGrid):
                return geom.symmetric_cell_keys(
                    cell_key, layer.grid_spec.strip_symmetry_mode
                )
        return [cell_key]

    def _paint_fabric_cell(
        self,
        layer: GridLayer,
        cell_key: str,
        *,
        record_history: bool = True,
    ) -> bool:
        fabric = self.palette.selected_fabric()
        if fabric is None:
            return False
        fabric_key = self._ensure_document_fabric_key(fabric)
        solid_key = self._ensure_document_block_key(self._solid_square_block())
        targets = self._strip_symmetric_targets(layer, cell_key)
        changed = False
        for tkey in targets:
            existing = layer.cells.get(tkey)
            if (
                existing is not None
                and existing.block_key == solid_key
                and existing.slot_fabrics == {1: fabric_key}
                and not existing.patch_overrides
            ):
                continue
            layer.cells[tkey] = CellPlacement(
                block_key=solid_key,
                rotation_deg=0,
                flip_h=False,
                flip_v=False,
                slot_fabrics={1: fabric_key},
                patch_overrides={},
            )
            changed = True
        if not changed:
            return False
        if not record_history and all(
            self.canvas.update_painted_cell_fast(layer.id, tkey, fabric_key) for tkey in targets
        ):
            self._mark_modified("Paint Fabric", record_history=False)
            return True
        self._mark_modified_and_redraw("Paint Fabric", record_history=record_history)
        return True

    def fill_empty_cells_on_active_layer(self) -> int:
        """Fill empty cells with the selected block (block grids) or fabric (tessellation grids)."""
        layer = self.canvas.active_grid_layer()
        if layer is None or layer.locked or not layer.visible:
            return 0
        grid_type = layer.grid_spec.grid_type
        poly_match = self._active_block_matches_polygon_grid(layer)
        fabric_only = is_fabric_only_grid(grid_type) and poly_match is None
        is_wedding_ring = grid_type == "wedding_ring"
        is_alt_specialty = grid_type in ("clamshell", "apple_core", "tumbler")

        if fabric_only:
            block = self._solid_square_block()
            rot, fh, fv = 0, False, False
        else:
            sel_block = self.palette.active_placeable_block()
            if sel_block is None:
                return 0
            block = sel_block
            rot = self.tool_options.placement_rotation_deg()
            fh = self.tool_options.placement_flip_h()
            fv = self.tool_options.placement_flip_v()

        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        block_key = self._ensure_document_block_key(block)

        wr_bg_key: str | None = None
        wr_corner_key: str | None = None
        wr_arc_keys: list[str] = []
        alt_fab_keys: list[str] = []
        primary_fab_key: str | None = None
        if fabric_only:
            prim = self.palette.selected_fabric()
            if prim is not None:
                primary_fab_key = self._ensure_document_fabric_key(prim)
        if is_alt_specialty:
            prim = self.palette.selected_fabric()
            sec = self.palette.secondary_fabric()
            all_fabs = self.palette.all_fabrics()
            chosen: list[Fabric] = []
            for f in (prim, sec, *all_fabs[:4]):
                if f is not None and all(c.name != f.name for c in chosen):
                    chosen.append(f)
                if len(chosen) >= (3 if grid_type == "clamshell" else 2):
                    break
            alt_fab_keys = [self._ensure_document_fabric_key(f) for f in chosen]
        if is_wedding_ring:
            prim = self.palette.selected_fabric()
            sec = self.palette.secondary_fabric() or prim
            all_fabs = self.palette.all_fabrics()
            wr_bg_key = self._ensure_document_fabric_key(sec) if sec is not None else None
            wr_corner_key = (
                self._ensure_document_fabric_key(prim) if prim is not None else wr_bg_key
            )
            ring_candidates = [
                f for f in all_fabs[:6] if sec is None or f.name != sec.name
            ]
            if not ring_candidates and prim is not None:
                ring_candidates = [prim]
            wr_arc_keys = [self._ensure_document_fabric_key(f) for f in ring_candidates]

        target_fpp_size: tuple[float, float] | None = None
        if not fabric_only and block.is_fpp:
            target_fpp_size = self.tool_options.fpp_placement_override_size_in()
            if target_fpp_size is None and not self.tool_options.fpp_fit_cell_mode():
                target_fpp_size = block.effective_suggested_size_in()

        filled = 0
        for cell_key in geom.all_cell_keys():
            if cell_key not in layer.cells:
                if is_wedding_ring and wr_bg_key is not None and wr_arc_keys:
                    if cell_key.startswith(("c:", "mh:", "mv:")):
                        slots = {1: wr_bg_key}
                    elif cell_key.startswith("x:"):
                        slots = {1: wr_corner_key or wr_arc_keys[0]}
                    else:
                        wedge_idx = int(cell_key.rsplit(":", 1)[-1]) if ":" in cell_key else 0
                        slots = {1: wr_arc_keys[wedge_idx % len(wr_arc_keys)]}
                elif is_alt_specialty and alt_fab_keys:
                    parts = cell_key.split(",")
                    col_i = (
                        int(parts[0])
                        if len(parts) == 2 and parts[0].lstrip("-").isdigit()
                        else 0
                    )
                    row_i = (
                        int(parts[1])
                        if len(parts) == 2 and parts[1].lstrip("-").isdigit()
                        else 0
                    )
                    if grid_type == "clamshell":
                        slots = {1: alt_fab_keys[row_i % len(alt_fab_keys)]}
                    else:
                        slots = {1: alt_fab_keys[(col_i + row_i) % len(alt_fab_keys)]}
                elif fabric_only and primary_fab_key is not None:
                    slots = {1: primary_fab_key}
                    p_overrides = {}
                else:
                    slots = self._default_slot_fabrics(block)
                    p_overrides = self._default_fpp_patch_overrides(block)
                layer.cells[cell_key] = CellPlacement(
                    block_key=block_key,
                    rotation_deg=rot,
                    flip_h=fh,
                    flip_v=fv,
                    slot_fabrics=slots,
                    patch_overrides=p_overrides if not fabric_only else {},
                    custom_width_in=target_fpp_size[0] if target_fpp_size is not None else None,
                    custom_height_in=target_fpp_size[1] if target_fpp_size is not None else None,
                )
                filled += 1
        if filled > 0:
            self._mark_modified_and_redraw("Fill Empty Cells")
        return filled

    def _resolve_grid_layer(self, layer_id: str | None) -> GridLayer | None:
        if layer_id:
            try:
                layer = self._document.get_layer(layer_id)
            except KeyError:
                return None
            return layer if isinstance(layer, GridLayer) else None
        return self.canvas.active_grid_layer()

    def _clear_cells(
        self,
        layer_id: str,
        cell_keys: list[str],
        *,
        action_label: str | None = None,
    ) -> int:
        """Clear one or more grid cells (including FPP blocks) as a single Undo step."""
        layer = self._resolve_grid_layer(layer_id)
        if layer is None or layer.locked or not layer.visible:
            return 0
        cleared: set[str] = set()
        for ck in cell_keys:
            if ck in layer.cells:
                del layer.cells[ck]
                cleared.add(ck)
        if not cleared:
            return 0
        if layer.id == self.canvas.active_layer_id and self.canvas.selected_cells:
            remaining = [k for k in self.canvas.selected_cells if k not in cleared]
            self.canvas.set_selected_cells(remaining)
        label = action_label or (
            "Clear Cell" if len(cleared) == 1 else f"Clear {len(cleared)} Cells"
        )
        self._mark_modified_and_redraw(label)
        self._refresh_properties_panel()
        return len(cleared)

    def _clear_cell(self, cell_key: str, *, layer_id: str | None = None) -> bool:
        """Clear a single grid cell (expanding via symmetry when enabled)."""
        layer = self._resolve_grid_layer(layer_id)
        if layer is None or layer.locked or not layer.visible:
            return False
        targets = self._strip_symmetric_targets(layer, cell_key)
        if (
            self.tool_options.symmetry_paint_enabled()
            and layer.grid_spec.grid_type == "square"
        ):
            targets = [
                k
                for k, *_ in symmetric_cell_transforms(
                    layer.grid_spec.cols, layer.grid_spec.rows, cell_key
                )
            ]
        return self._clear_cells(layer.id, targets, action_label="Clear Cell") > 0

    def clear_all_cells_on_active_layer(self) -> int:
        """Remove all placed blocks from the active GridLayer."""
        layer = self.canvas.active_grid_layer()
        if layer is None or layer.locked or not layer.visible or not layer.cells:
            return 0
        count = len(layer.cells)
        layer.cells.clear()
        self._mark_modified_and_redraw(f"Clear All Cells: {layer.name}")
        return count

    # ------------------------------------------------------------------
    # Canvas interactions
    # ------------------------------------------------------------------

    def _on_cell_drag_painted(self, cell_key: str) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None or not layer.visible or layer.locked:
            return
        if not is_fabric_only_grid(layer.grid_spec.grid_type):
            return
        if self._paint_fabric_cell(layer, cell_key, record_history=False):
            self._paint_stroke_dirty = True

    def _on_paint_stroke_finished(self) -> None:
        if self._paint_stroke_dirty:
            self._paint_stroke_dirty = False
            self._mark_modified("Paint Fabric", record_history=True)

    def _on_cell_clicked(
        self,
        cell_key: str,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            return
        if not layer.visible:
            self.statusBar().showMessage("Active layer is hidden.", 2000)
            return
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return

        tool = self.canvas.active_tool
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        poly_match = self._active_block_matches_polygon_grid(layer)
        fabric_only = is_fabric_only_grid(layer.grid_spec.grid_type) and poly_match is None

        if tool == CanvasTool.PLACE_BLOCK:
            if fabric_only:
                if button == Qt.MouseButton.LeftButton:
                    self._paint_fabric_cell(layer, cell_key, record_history=True)
                return
            if button == Qt.MouseButton.RightButton:
                self._rotate_cell(cell_key, ccw=shift_held)
                return
            if button == Qt.MouseButton.LeftButton:
                self._place_or_rotate_cell(cell_key, ccw=shift_held)
                return

        if self._is_recolor_click(tool, button) and fabric_only:
            if cell_key not in layer.cells:
                self._paint_fabric_cell(layer, cell_key, record_history=True)
            return

        if tool == CanvasTool.ROTATE:
            existing_cell = layer.cells.get(cell_key)
            existing_blk = (
                self._document.blocks.get(existing_cell.block_key)
                if existing_cell is not None
                else None
            )
            has_pieced_poly = existing_blk is not None and existing_blk.is_polygon_block
            if fabric_only and not has_pieced_poly:
                self.statusBar().showMessage(
                    "Select a matching polygon block to piece and rotate tessellation cells.",
                    2500,
                )
                return
            if button == Qt.MouseButton.LeftButton:
                click_action = self.tool_options.rotate_click_action()
                if click_action == RotateClickAction.ROTATE_CW:
                    self._rotate_cell(cell_key, ccw=shift_held)
                elif click_action == RotateClickAction.ROTATE_CCW:
                    self._rotate_cell(cell_key, ccw=not shift_held)
                elif click_action == RotateClickAction.FLIP_H:
                    self._flip_cell(cell_key, vertical=shift_held)
                elif click_action == RotateClickAction.FLIP_V:
                    self._flip_cell(cell_key, vertical=not shift_held)
            elif button == Qt.MouseButton.RightButton:
                self._flip_cell(cell_key, vertical=shift_held)
            return

        if tool == CanvasTool.CLEAR_CELL and button == Qt.MouseButton.LeftButton:
            self._clear_cell(cell_key, layer_id=layer.id)

    def _place_or_rotate_cell(self, cell_key: str, *, ccw: bool = False) -> None:
        layer = self.canvas.active_grid_layer()
        if layer is None:
            return
        poly_match = self._active_block_matches_polygon_grid(layer)
        if is_fabric_only_grid(layer.grid_spec.grid_type) and poly_match is None:
            self._paint_fabric_cell(layer, cell_key, record_history=True)
            return
        block = poly_match if poly_match is not None else self.palette.active_placeable_block()
        if block is None:
            return

        block_key = self._ensure_document_block_key(block)
        existing = layer.cells.get(cell_key)
        if existing is not None and existing.block_key == block_key:
            cell_w = layer.grid_spec.cell_width_in
            cell_h = layer.grid_spec.cell_height_in
            rect_cell_matches_block = (
                block.is_rectangular
                and abs(cell_w - cell_h) > 1e-3
                and abs((cell_w / max(1e-6, cell_h)) - block.aspect_ratio) < 0.15
            )
            if block.geometry_family == "hex":
                step = -60 if ccw else 60
            elif block.geometry_family == "triangle":
                step = -120 if ccw else 120
            elif block.geometry_family == "diamond":
                step = 180
            else:
                step = 180 if (rect_cell_matches_block and not ccw) else (-90 if ccw else 90)
            new_rot = (existing.rotation_deg + step) % 360
            new_fh = existing.flip_h
            new_fv = existing.flip_v
            slot_fabrics = dict(existing.slot_fabrics)
            overrides = dict(existing.patch_overrides)
            custom_w = existing.custom_width_in
            custom_h = existing.custom_height_in
            off_x = existing.offset_x_in
            off_y = existing.offset_y_in
            free_rot = existing.free_rotation_deg
            action_label = "Rotate Block"
        else:
            existing_slots = existing.slot_fabrics if existing is not None else None
            slot_fabrics = self._default_slot_fabrics(block, existing_slots)
            new_rot = self.tool_options.placement_rotation_deg()
            new_fh = self.tool_options.placement_flip_h()
            new_fv = self.tool_options.placement_flip_v()
            overrides = self._default_fpp_patch_overrides(block)
            custom_w = None
            custom_h = None
            off_x = 0.0
            off_y = 0.0
            free_rot = None
            if block.is_fpp:
                target_fpp = self.tool_options.fpp_placement_override_size_in()
                if target_fpp is None and not self.tool_options.fpp_fit_cell_mode():
                    target_fpp = block.effective_suggested_size_in()
                if target_fpp is not None:
                    custom_w, custom_h = target_fpp
            action_label = f"Place {block.name}"

        if (
            self.tool_options.symmetry_paint_enabled()
            and layer.grid_spec.grid_type == "square"
        ):
            sym_targets = symmetric_cell_transforms(
                layer.grid_spec.cols,
                layer.grid_spec.rows,
                cell_key,
                rotation_deg=new_rot,
                flip_h=new_fh,
                flip_v=new_fv,
            )
            for tk, r_deg, fh, fv in sym_targets:
                layer.cells[tk] = CellPlacement(
                    block_key=block_key,
                    rotation_deg=r_deg,
                    flip_h=fh,
                    flip_v=fv,
                    slot_fabrics=dict(slot_fabrics),
                    patch_overrides=dict(overrides),
                    custom_width_in=custom_w,
                    custom_height_in=custom_h,
                    offset_x_in=off_x,
                    offset_y_in=off_y,
                    free_rotation_deg=free_rot,
                )
        else:
            layer.cells[cell_key] = CellPlacement(
                block_key=block_key,
                rotation_deg=new_rot,
                flip_h=new_fh,
                flip_v=new_fv,
                slot_fabrics=slot_fabrics,
                patch_overrides=overrides,
                custom_width_in=custom_w,
                custom_height_in=custom_h,
                offset_x_in=off_x,
                offset_y_in=off_y,
                free_rotation_deg=free_rot,
            )
        self._mark_modified_and_redraw(action_label)
        eff_warn_w = custom_w if custom_w is not None else layer.grid_spec.cell_width_in
        eff_warn_h = custom_h if custom_h is not None else layer.grid_spec.cell_height_in
        self._warn_if_below_block_min_size(
            block,
            eff_warn_w,
            eff_warn_h,
            rotation_deg=new_rot,
            check_aspect=(layer.grid_spec.grid_type == "square" and custom_w is None),
        )

    def _warn_if_below_block_min_size(
        self,
        block: Block,
        width_in: float,
        height_in: float,
        *,
        rotation_deg: float = 0.0,
        check_aspect: bool = False,
    ) -> None:
        eff_min = block.effective_min_size_in()
        rot_swapped = round(rotation_deg / 90.0) % 2 == 1
        eff_w, eff_h = (height_in, width_in) if rot_swapped else (width_in, height_in)
        if eff_min is not None:
            min_w, min_h = eff_min
            if eff_w + 1e-4 < min_w or eff_h + 1e-4 < min_h:
                smallest = block.smallest_piece_at_rect_in(eff_w, eff_h)
                min_lbl = f'{min_w:g}"' if abs(min_w - min_h) < 1e-4 else f'{min_w:g}" × {min_h:g}"'
                self.statusBar().showMessage(
                    f'Note: {block.name} at {width_in:.1f}" × {height_in:.1f}" is below its '
                    f'{min_lbl} recommended min (smallest piece ≈ {smallest:.2f}")',
                    5000,
                )
                return
        if check_aspect and block.is_rectangular and width_in > 0 and height_in > 0:
            cell_ratio = eff_w / eff_h
            blk_ratio = block.aspect_ratio
            distortion = max(cell_ratio / blk_ratio, blk_ratio / cell_ratio)
            if distortion > 1.25:
                eff_sugg = block.effective_suggested_size_in()
                sugg_hint = (
                    f' (e.g. {eff_sugg[0]:g}" × {eff_sugg[1]:g}")'
                    if eff_sugg is not None
                    else ""
                )
                ratio_lbl = block.aspect_label()
                self.statusBar().showMessage(
                    f"Tip: {block.name} ({ratio_lbl}) fits best in {ratio_lbl} "
                    f"cells{sugg_hint} or on a Modular grid",
                    5000,
                )

    def _rotate_cell(
        self, cell_key: str, *, ccw: bool = False, layer_id: str | None = None
    ) -> None:
        layer = self._resolve_grid_layer(layer_id)
        if layer is None or layer.locked or cell_key not in layer.cells:
            return
        base = layer.cells[cell_key]
        blk = self._document.blocks.get(base.block_key)
        cell_w = layer.grid_spec.cell_width_in
        cell_h = layer.grid_spec.cell_height_in
        rect_cell_matches_block = (
            blk is not None
            and blk.is_rectangular
            and abs(cell_w - cell_h) > 1e-3
            and abs((cell_w / max(1e-6, cell_h)) - blk.aspect_ratio) < 0.15
        )
        if blk is not None and blk.geometry_family == "hex":
            step = -60 if ccw else 60
        elif blk is not None and blk.geometry_family == "triangle":
            step = -120 if ccw else 120
        elif blk is not None and blk.geometry_family == "diamond":
            step = 180
        else:
            step = 180 if (rect_cell_matches_block and not ccw) else (-90 if ccw else 90)
        base.rotation_deg = (base.rotation_deg + step) % 360
        if (
            self.tool_options.symmetry_paint_enabled()
            and layer.grid_spec.grid_type == "square"
        ):
            for tk, r_deg, fh, fv in symmetric_cell_transforms(
                layer.grid_spec.cols,
                layer.grid_spec.rows,
                cell_key,
                rotation_deg=base.rotation_deg,
                flip_h=base.flip_h,
                flip_v=base.flip_v,
            ):
                if tk != cell_key and tk in layer.cells:
                    layer.cells[tk].rotation_deg = r_deg
                    layer.cells[tk].flip_h = fh
                    layer.cells[tk].flip_v = fv
        self._mark_modified_and_redraw("Rotate Block")

    def _flip_cell(
        self, cell_key: str, *, vertical: bool = False, layer_id: str | None = None
    ) -> None:
        layer = self._resolve_grid_layer(layer_id)
        if layer is None or layer.locked or cell_key not in layer.cells:
            return
        cell = layer.cells[cell_key]
        if vertical:
            cell.flip_v = not cell.flip_v
        else:
            cell.flip_h = not cell.flip_h
        self._mark_modified_and_redraw("Flip Block")

    @staticmethod
    def _is_recolor_click(tool: CanvasTool, button: Qt.MouseButton) -> bool:
        return (tool == CanvasTool.RECOLOR and button == Qt.MouseButton.LeftButton) or (
            tool == CanvasTool.EYEDROPPER and button == Qt.MouseButton.RightButton
        )

    def _on_patch_clicked(
        self,
        layer_id: str,
        cell_key: str,
        patch_index: int,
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
            self.open_fussy_cut_for_grid_patch(layer_id, cell_key, patch_index)
            return

        if not self._is_recolor_click(tool, button):
            return

        fabric = self.palette.selected_fabric()
        if fabric is None:
            return

        fabric_key = self._ensure_document_fabric_key(fabric)
        result = recolor(
            self._document,
            GridPatchTarget(layer_id=layer_id, cell_key=cell_key, patch_index=patch_index),
            fabric_key,
            self._recolor_scope,
        )
        if result.changed_count > 0:
            self._mark_modified_and_redraw()
        elif result.skipped_locked_layer_ids:
            self.statusBar().showMessage("Target layer is locked.", 2000)

    def _on_sashing_clicked(
        self,
        layer_id: str,
        part: str,
        button: Qt.MouseButton,
        _modifiers: Qt.KeyboardModifiers,
    ) -> None:
        if not self._is_recolor_click(self.canvas.active_tool, button):
            return
        fabric = self.palette.selected_fabric()
        if fabric is None:
            return
        fabric_key = self._ensure_document_fabric_key(fabric)
        target = GridSashingTarget(layer_id=layer_id, part=part)  # type: ignore[arg-type]
        result = recolor(self._document, target, fabric_key, self._recolor_scope)
        if result.changed_count > 0:
            self._mark_modified_and_redraw("Recolor Sashing")
            self._refresh_properties_panel()
        elif result.skipped_locked_layer_ids:
            self.statusBar().showMessage("Target layer is locked.", 2000)

    def _on_border_patch_clicked(
        self,
        layer_id: str,
        region_kind: str,
        region_name: str,
        color_slot: object,
        unit_index: object,
        patch_index: object,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        self._on_border_clicked(
            layer_id,
            region_kind,
            region_name,
            color_slot,
            unit_index,
            button,
            modifiers,
            patch_index=patch_index,
        )

    def _on_border_clicked(
        self,
        layer_id: str,
        region_kind: str,
        region_name: str,
        color_slot: object,
        unit_index: object,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
        *,
        patch_index: object = None,
    ) -> None:
        if self.canvas.active_tool == CanvasTool.ROTATE:
            if (
                region_kind == "edge"
                and isinstance(unit_index, int)
                and button in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton)
            ):
                reset = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
                step = 90 if button == Qt.MouseButton.LeftButton else 270
                self.rotate_pieced_border_unit(
                    layer_id, region_name, unit_index, step_deg=step, reset=reset
                )
            return

        if not self._is_recolor_click(self.canvas.active_tool, button):
            return

        fabric = self.palette.selected_fabric()
        if fabric is None:
            return
        fabric_key = self._ensure_document_fabric_key(fabric)

        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return
        if layer.locked and self._recolor_scope != RecolorScope.ALL_LAYERS:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return

        # Individual pieced border or pieced corner patch recoloring across all 4 scopes
        if isinstance(patch_index, int) and region_kind in ("edge", "cornerstone"):
            patch_target = BorderPiecedPatchTarget(
                layer_id=layer_id,
                region_kind=region_kind,  # type: ignore[arg-type]
                region_name=region_name,
                patch_index=patch_index,
                unit_index=unit_index if isinstance(unit_index, int) else None,
                color_slot=color_slot if isinstance(color_slot, int) else None,
            )
            result = recolor(
                self._document, patch_target, fabric_key, self._recolor_scope
            )
            if result.changed_count > 0:
                self._mark_modified_and_redraw("Recolor Border Patch")
                self._refresh_properties_panel()
            elif result.skipped_locked_layer_ids:
                self.statusBar().showMessage("Target layer is locked.", 2000)
            return

        # Legacy slot-level recoloring fallback (when patch_index is omitted)
        if layer.border_spec.fill_mode == "pieced" and isinstance(color_slot, int):
            old_fab = layer.border_spec.pieced_slot_fabrics.get(
                color_slot,
                layer.border_spec.edge_fabrics.get(region_name),
            )
            if self._recolor_scope in (RecolorScope.PATCH, RecolorScope.BLOCK):
                if layer.border_spec.pieced_slot_fabrics.get(color_slot) != fabric_key:
                    layer.border_spec.pieced_slot_fabrics[color_slot] = fabric_key
                    self._mark_modified_and_redraw()
                return
            if old_fab is not None:
                if self._recolor_scope == RecolorScope.LAYER:
                    res = swap_fabric_in_layer(layer, old_fab, fabric_key)
                else:
                    res = swap_fabric_in_document(self._document, old_fab, fabric_key)
                if res.changed_count > 0:
                    self._mark_modified_and_redraw()
            return

        target: BorderEdgeTarget | BorderCornerstoneTarget
        if region_kind == "cornerstone":
            target = BorderCornerstoneTarget(layer_id=layer_id, corner=region_name)  # type: ignore[arg-type]
        else:
            target = BorderEdgeTarget(layer_id=layer_id, edge=region_name)  # type: ignore[arg-type]

        result = recolor(self._document, target, fabric_key, self._recolor_scope)
        if result.changed_count > 0:
            self._mark_modified_and_redraw()
        elif result.skipped_locked_layer_ids:
            self.statusBar().showMessage("Target layer is locked.", 2000)

    def _on_background_clicked(
        self,
        layer_id: str,
        button: Qt.MouseButton,
        _modifiers: Qt.KeyboardModifiers,
    ) -> None:
        if not self._is_recolor_click(self.canvas.active_tool, button):
            return
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        if not isinstance(layer, BackgroundLayer):
            return
        fabric = self.palette.selected_fabric()
        if fabric is None:
            return
        fabric_key = self._ensure_document_fabric_key(fabric)
        result = recolor(
            self._document,
            BackgroundTarget(layer_id=layer_id),
            fabric_key,
            self._recolor_scope,
        )
        if result.changed_count > 0:
            self._mark_modified_and_redraw("Recolor Background")
            self._refresh_properties_panel()
        elif result.skipped_locked_layer_ids:
            self.statusBar().showMessage("Target layer is locked.", 2000)

    def place_modular_block(
        self,
        x_in: float,
        y_in: float,
        *,
        width_in: float | None = None,
        height_in: float | None = None,
        rotation_deg: float | None = None,
        flip_h: bool | None = None,
        flip_v: bool | None = None,
    ) -> FloatingBlock | None:
        """Place a block of arbitrary size onto an active Modular GridLayer with optional snap."""
        layer = self.canvas.active_grid_layer()
        if layer is None or not is_modular_grid(layer.grid_spec.grid_type):
            return None
        if not layer.visible:
            self.statusBar().showMessage("Active layer is hidden.", 2000)
            return None
        if layer.locked:
            self.statusBar().showMessage("Active layer is locked.", 2000)
            return None
        block = self.palette.active_placeable_block()
        if block is None:
            return None

        default_w, default_h = self.tool_options.modular_block_size_in()
        if width_in is None and height_in is None and block.is_fpp:
            eff_sugg = block.effective_suggested_size_in()
            if self.tool_options.fpp_use_suggested_size() and eff_sugg is not None:
                default_w, default_h = eff_sugg
            elif eff_sugg is not None:
                fpp_ovr = self.tool_options.fpp_placement_override_size_in()
                if fpp_ovr is not None:
                    default_w, default_h = fpp_ovr
        bw = max(1.0, float(width_in if width_in is not None else default_w))
        bh = max(1.0, float(height_in if height_in is not None else default_h))
        rot = float(
            rotation_deg
            if rotation_deg is not None
            else self.tool_options.placement_rotation_deg()
        )
        fh = self.tool_options.placement_flip_h() if flip_h is None else flip_h
        fv = self.tool_options.placement_flip_v() if flip_v is None else flip_v

        bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        rot_swapped = round(rot / 90.0) % 2 == 1
        snap_w, snap_h = (bh, bw) if rot_swapped else (bw, bh)
        cx, cy, _guides = snap_modular_block_position(
            x_in,
            y_in,
            snap_w,
            snap_h,
            layer.modular_blocks,
            bounds=bounds,
            snap_enabled=layer.grid_spec.snap_blocks_together,
            snap_increment_in=layer.grid_spec.snap_increment_in,
        )

        block_key = self._ensure_document_block_key(block)
        slot_fabrics = self._default_slot_fabrics(block)
        patch_overrides = self._default_fpp_patch_overrides(block)
        taken = {b.id for b in layer.modular_blocks}
        idx = len(layer.modular_blocks) + 1
        while f"mblk_{idx}" in taken:
            idx += 1

        fb = FloatingBlock(
            id=f"mblk_{idx}",
            block_key=block_key,
            name=block.name,
            x_in=cx,
            y_in=cy,
            width_in=bw,
            height_in=bh,
            rotation_deg=rot,
            flip_h=fh,
            flip_v=fv,
            slot_fabrics=slot_fabrics,
            patch_overrides=patch_overrides,
        )
        layer.modular_blocks.append(fb)
        self._mark_modified_and_redraw(f"Place {block.name}")
        self._warn_if_below_block_min_size(block, bw, bh)
        return fb

    def _on_canvas_point_clicked(
        self,
        x_in: float,
        y_in: float,
        button: Qt.MouseButton,
        _modifiers: Qt.KeyboardModifiers,
    ) -> None:
        if (
            self.canvas.active_tool == CanvasTool.PLACE_BLOCK
            and button == Qt.MouseButton.LeftButton
        ):
            active_grid = self.canvas.active_grid_layer()
            if active_grid is not None and is_modular_grid(active_grid.grid_spec.grid_type):
                self.place_modular_block(x_in, y_in)
            return
        if self.canvas.active_tool != CanvasTool.DRAW_FREEFORM:
            return
        if button != Qt.MouseButton.LeftButton:
            return
        mode = self.tool_options.freeform_draw_mode()
        if mode == FreeformDrawMode.STAMP_APPLIQUE:
            self.stamp_applique_shape(
                x_in,
                y_in,
                self.tool_options.freeform_applique_shape(),
                size_in=self.tool_options.freeform_size_in(),
                rotation_deg=self.tool_options.freeform_rotation_deg(),
            )
        elif mode == FreeformDrawMode.FLOATING_BLOCK:
            active_blk = self.palette.active_placeable_block()
            floating_size = (
                None
                if (
                    active_blk is not None
                    and active_blk.is_fpp
                    and self.tool_options.fpp_use_suggested_size()
                )
                else self.tool_options.freeform_size_in()
            )
            self.place_floating_block(
                x_in,
                y_in,
                size_in=floating_size,
                rotation_deg=self.tool_options.freeform_rotation_deg(),
            )

    def _on_eyedropper_sampled(self, fabric_key: str, block_key: str) -> None:
        sampled_parts: list[str] = []
        self._sampling_eyedropper = True
        try:
            if fabric_key and fabric_key in self._document.fabrics:
                fab = self._document.fabrics[fabric_key]
                if self.palette.select_fabric(fab):
                    sampled_parts.append(f"Fabric: {fab.name}")
            if (
                block_key
                and block_key in self._document.blocks
                and self.tool_options.eyedropper_samples_block()
            ):
                blk = self._document.blocks[block_key]
                if blk.is_fpp:
                    self.palette.upper_tabs.setCurrentIndex(1)
                    if self.palette.select_fpp_pattern_by_name(blk.name):
                        sampled_parts.append(f"FPP: {blk.name}")
                elif self.palette.select_block_by_name(blk.name):
                    sampled_parts.append(f"Block: {blk.name}")
        finally:
            self._sampling_eyedropper = False
        if sampled_parts:
            self.statusBar().showMessage("Sampled " + " | ".join(sampled_parts), 2500)

    def _on_eyedropper_block_coloring_sampled(
        self, block_key: str, slot_fid_map: object
    ) -> None:
        if (
            not block_key
            or block_key not in self._document.blocks
            or not isinstance(slot_fid_map, dict)
            or not self.tool_options.eyedropper_samples_block()
        ):
            return
        blk = self._document.blocks[block_key]
        recipe: dict[int, Fabric] = {}
        for slot_raw, fid in slot_fid_map.items():
            if isinstance(fid, str) and fid in self._document.fabrics:
                recipe[int(slot_raw)] = self._document.fabrics[fid]
        if not recipe:
            return
        self._place_slot_overrides[blk.name] = recipe
        self._refresh_place_block_coloring_bar()
        summary = " / ".join(recipe[s].name for s in sorted(recipe))
        self.statusBar().showMessage(
            f"Sampled {blk.name} coloring: {summary}", 3000
        )

    def _on_canvas_cell_transform_changed(
        self,
        layer_id: str,
        cell_key: str,
        custom_w_in: float,
        custom_h_in: float,
        offset_x_in: float,
        offset_y_in: float,
        total_rot_deg: float,
    ) -> None:
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        if not isinstance(layer, GridLayer) or layer.locked or cell_key not in layer.cells:
            return
        cell = layer.cells[cell_key]
        cell.custom_width_in = max(1.0, float(custom_w_in))
        cell.custom_height_in = max(1.0, float(custom_h_in))
        cell.offset_x_in = float(offset_x_in)
        cell.offset_y_in = float(offset_y_in)
        cell.rotation_deg = 0
        cell.free_rotation_deg = float(total_rot_deg) % 360.0
        self._mark_modified_and_redraw("Transform Block", record_history=False)
        self._refresh_block_fpp_properties()

    def _on_canvas_cell_transform_finished(self) -> None:
        self._mark_modified("Transform Block")
