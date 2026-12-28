from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from gracie_blue.geometry import (
    AppliqueShapeKind,
    applique_shape_points,
    flip_polygon_points,
    is_modular_grid,
    smooth_closed_polygon,
)
from gracie_blue.models import (
    Block,
    Fabric,
    FloatingBlock,
    FPPLayer,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    Point,
    make_sketch_fabric,
)
from gracie_blue.operations import (
    FloatingBlockPatchTarget,
    FreeformPolygonTarget,
    copy_canvas_items,
    paste_canvas_items,
    recolor,
)
from gracie_blue.storage import (
    import_applique_from_svg,
)
from gracie_blue.ui.applique_dialogs import (
    AddTextAppliqueDialog,
    text_to_applique_shapes,
)
from gracie_blue.ui.block_designer import SVG_FILE_FILTER
from gracie_blue.ui.canvas import CanvasTool


class MainWindowFreeformMixin:
    """MainWindowFreeformMixin for MainWindow."""

    def _ensure_editable_freeform_layer(self) -> FreeformLayer:
        active_id = self.canvas.active_layer_id
        if active_id is not None:
            try:
                active = self._document.get_layer(active_id)
                if isinstance(active, FreeformLayer) and not active.locked and active.visible:
                    return active
            except KeyError:
                pass
        for layer in reversed(self._document.layers):
            if isinstance(layer, FreeformLayer) and not layer.locked and layer.visible:
                self.select_active_layer(layer.id)
                return layer
        return self.add_freeform_layer()

    def _next_freeform_item_id(self, layer: FreeformLayer, prefix: str) -> str:
        taken = {p.id for p in layer.polygons} | {b.id for b in layer.blocks}
        idx = len(taken) + 1
        while f"{prefix}_{idx}" in taken:
            idx += 1
        return f"{prefix}_{idx}"

    def add_freeform_polygon(
        self,
        world_points: list[Point],
        *,
        name: str = "Polygon",
        fabric: Fabric | None = None,
        layer: FreeformLayer | None = None,
    ) -> FreeformPolygon:
        """Add a traced world-coordinate polygon centered around its centroid on a FreeformLayer."""
        target_layer = layer if layer is not None else self._ensure_editable_freeform_layer()
        cx = sum(pt[0] for pt in world_points) / len(world_points)
        cy = sum(pt[1] for pt in world_points) / len(world_points)
        local_pts = [(pt[0] - cx, pt[1] - cy) for pt in world_points]
        chosen_fab = fabric or self.palette.selected_fabric()
        fab_key = self._ensure_document_fabric_key(chosen_fab) if chosen_fab is not None else None
        poly = FreeformPolygon(
            id=self._next_freeform_item_id(target_layer, "poly"),
            name=name,
            points=local_pts,
            x_in=cx,
            y_in=cy,
            scale=1.0,
            rotation_deg=0.0,
            fabric_id=fab_key,
        )
        target_layer.polygons.append(poly)
        self.canvas.set_selected_freeform_item(target_layer.id, "polygon", poly.id)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item("polygon", poly.id)
        return poly

    def stamp_applique_shape(
        self,
        x_in: float,
        y_in: float,
        kind: AppliqueShapeKind,
        *,
        size_in: float = 10.0,
        rotation_deg: float = 0.0,
        fabric: Fabric | None = None,
    ) -> FreeformPolygon:
        """Stamp a classic appliqué shape onto a FreeformLayer."""
        target_layer = self._ensure_editable_freeform_layer()
        chosen_fab = fabric or self.palette.selected_fabric()
        fab_key = self._ensure_document_fabric_key(chosen_fab) if chosen_fab is not None else None
        poly = FreeformPolygon(
            id=self._next_freeform_item_id(target_layer, "poly"),
            name=kind.value.capitalize(),
            points=applique_shape_points(kind, size_in=size_in),
            x_in=x_in,
            y_in=y_in,
            scale=1.0,
            rotation_deg=rotation_deg,
            fabric_id=fab_key,
        )
        target_layer.polygons.append(poly)
        self.canvas.set_selected_freeform_item(target_layer.id, "polygon", poly.id)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item("polygon", poly.id)
        return poly

    def place_floating_block(
        self,
        x_in: float,
        y_in: float,
        *,
        block: Block | None = None,
        size_in: float | None = None,
        rotation_deg: float = 0.0,
    ) -> FloatingBlock | None:
        """Place a freely positioned, rotated reusable block on a FreeformLayer."""
        chosen_block = block or self.palette.active_placeable_block()
        if chosen_block is None:
            return None
        target_layer = self._ensure_editable_freeform_layer()
        block_key = self._ensure_document_block_key(chosen_block)
        eff_sugg = chosen_block.effective_suggested_size_in()
        if chosen_block.is_fpp and eff_sugg is not None and size_in is None:
            w_in, h_in = max(1.0, eff_sugg[0]), max(1.0, eff_sugg[1])
        else:
            base_sz = max(1.0, float(size_in if size_in is not None else 12.0))
            if chosen_block.is_fpp and eff_sugg is not None:
                w_in = base_sz
                h_in = max(1.0, round((w_in / max(1e-6, chosen_block.aspect_ratio)) * 4.0) / 4.0)
            elif chosen_block.is_rectangular or chosen_block.is_polygon_block:
                w_in = base_sz
                h_in = max(1.0, round((w_in / max(1e-6, chosen_block.aspect_ratio)) * 4.0) / 4.0)
            else:
                w_in = base_sz
                h_in = w_in
        fb = FloatingBlock(
            id=self._next_freeform_item_id(target_layer, "fblk"),
            name=chosen_block.name,
            block_key=block_key,
            x_in=x_in,
            y_in=y_in,
            width_in=w_in,
            height_in=h_in,
            scale=1.0,
            rotation_deg=rotation_deg,
            slot_fabrics=self._default_slot_fabrics(chosen_block),
            patch_overrides=self._default_fpp_patch_overrides(chosen_block),
        )
        target_layer.blocks.append(fb)
        self.canvas.set_selected_freeform_item(target_layer.id, "block", fb.id)
        self._mark_modified_and_redraw()
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item("block", fb.id)
        return fb

    def _on_canvas_freeform_selected(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
    ) -> None:
        if not layer_id or not item_kind or not item_id:
            self.tool_options.set_selected_freeform_label(None)
            self._refresh_block_fpp_properties()
            return
        if self.canvas.active_layer_id != layer_id:
            self.select_active_layer(layer_id)
        self.properties_panel.select_freeform_item(item_kind, item_id)
        layer = self._document.get_layer(layer_id)
        if isinstance(layer, FreeformLayer):
            if item_kind == "polygon":
                label = layer.get_polygon(item_id).name
            else:
                fb = layer.get_block(item_id)
                blk = self._document.blocks.get(fb.block_key)
                label = fb.name or (blk.name if blk else "Floating Block")
            self.tool_options.set_selected_freeform_label(
                label,
                item_kind=item_kind,
                is_freeform_layer=True,
            )
        elif isinstance(layer, GridLayer) and item_kind == "block":
            try:
                fb = layer.get_modular_block(item_id)
            except KeyError:
                return
            blk = self._document.blocks.get(fb.block_key)
            w_in = fb.width_in * fb.scale
            h_in = fb.height_in * fb.scale
            name = fb.name or (blk.name if blk else "Block")
            self.tool_options.set_selected_freeform_label(
                f'{name} ({w_in:.1f}" × {h_in:.1f}")',
                item_kind=item_kind,
                is_freeform_layer=False,
                is_modular_layer=True,
                count=1,
            )
        elif isinstance(layer, FPPLayer) and item_kind == "fpp_layer" and layer.sections:
            all_pts = [pt for sec in layer.sections for pt in sec.section_quad_in()]
            if all_pts:
                w_in = max(p[0] for p in all_pts) - min(p[0] for p in all_pts)
                h_in = max(p[1] for p in all_pts) - min(p[1] for p in all_pts)
                self.tool_options.set_selected_freeform_label(
                    f'{layer.name} ({w_in:.1f}" × {h_in:.1f}")',
                    item_kind=item_kind,
                    is_freeform_layer=False,
                )
        self._refresh_block_fpp_properties()

    def _on_canvas_freeform_multi_selected(self, items: list[tuple[str, str, str]]) -> None:
        if len(items) <= 1:
            return
        layer_id = items[0][0]
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        is_ff = isinstance(layer, FreeformLayer)
        is_mod = isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type)
        noun = "blocks" if is_mod else "items"
        self.tool_options.set_selected_freeform_label(
            f"{len(items)} {noun}",
            item_kind="multi",
            is_freeform_layer=is_ff,
            is_modular_layer=is_mod,
            count=len(items),
        )

    def _on_canvas_freeform_group_moved(
        self,
        layer_id: str,
        moved_items: list[tuple[str, str, float, float]],
    ) -> None:
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        if layer.locked:
            return
        changed = False
        for kind, item_id, new_x, new_y in moved_items:
            if kind == "block" and isinstance(layer, GridLayer):
                try:
                    fb = layer.get_modular_block(item_id)
                except KeyError:
                    continue
                fb.x_in = new_x
                fb.y_in = new_y
                changed = True
            elif isinstance(layer, FreeformLayer):
                if kind == "polygon":
                    try:
                        poly = layer.get_polygon(item_id)
                    except KeyError:
                        continue
                    poly.x_in = new_x
                    poly.y_in = new_y
                    changed = True
                elif kind == "block":
                    try:
                        fb = layer.get_block(item_id)
                    except KeyError:
                        continue
                    fb.x_in = new_x
                    fb.y_in = new_y
                    changed = True
        if changed:
            self._mark_modified_and_redraw("Move Selected Items", record_history=False)

    def _on_properties_freeform_selected(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
    ) -> None:
        self.canvas.set_selected_freeform_item(
            layer_id, item_kind, item_id, emit_signal=False
        )

    def _on_canvas_freeform_transformed(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        x_in: float,
        y_in: float,
        scale: float,
        rotation_deg: float,
    ) -> None:
        self.update_freeform_item_transform(
            layer_id,
            item_kind,
            item_id,
            x_in,
            y_in,
            scale,
            rotation_deg,
            record_history=False,
        )
        self.properties_panel.select_freeform_item(item_kind, item_id)
        self._refresh_block_fpp_properties()

    def _on_canvas_freeform_drag_finished(self) -> None:
        self._mark_modified("Transform Freeform Item")

    def _on_delete_selected_freeform(self) -> None:
        multi = self.canvas.selected_freeform_items
        if len(multi) > 1:
            layer_id = multi[0][0]
            pairs = [(k, iid) for _lid, k, iid in multi]
            self.delete_freeform_items(layer_id, pairs)
            return
        sel = self.canvas.selected_freeform_item
        if sel is not None:
            self.delete_freeform_item(*sel)

    def delete_freeform_items(self, layer_id: str, items: list[tuple[str, str]]) -> int:
        """Delete multiple Modular blocks or Freeform items in a single Undo step."""
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return 0
        if layer.locked or not items:
            return 0
        removed = 0
        block_ids = {iid for k, iid in items if k == "block"}
        poly_ids = {iid for k, iid in items if k == "polygon"}
        if isinstance(layer, GridLayer) and block_ids:
            before = len(layer.modular_blocks)
            layer.modular_blocks = [b for b in layer.modular_blocks if b.id not in block_ids]
            removed += before - len(layer.modular_blocks)
        elif isinstance(layer, FreeformLayer):
            if poly_ids:
                before_p = len(layer.polygons)
                layer.polygons = [p for p in layer.polygons if p.id not in poly_ids]
                removed += before_p - len(layer.polygons)
            if block_ids:
                before_b = len(layer.blocks)
                layer.blocks = [b for b in layer.blocks if b.id not in block_ids]
                removed += before_b - len(layer.blocks)
        if removed > 0:
            self.canvas.clear_freeform_selection()
            self._mark_modified_and_redraw(f"Delete {removed} Item(s)")
            self._refresh_properties_panel()
        return removed

    def rename_freeform_item(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        new_name: str,
    ) -> None:
        cleaned = new_name.strip()
        if not cleaned:
            return
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return
        if item_kind == "polygon":
            poly = layer.get_polygon(item_id)
            if poly.name == cleaned:
                return
            poly.name = cleaned
        else:
            fb = layer.get_block(item_id)
            if fb.name == cleaned:
                return
            fb.name = cleaned
        self._mark_modified("Rename Freeform Item")
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item(item_kind, item_id)
        if self.canvas.selected_freeform_item == (layer_id, item_kind, item_id):
            self.tool_options.set_selected_freeform_label(cleaned)

    def update_freeform_item_transform(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        x_in: float,
        y_in: float,
        scale: float,
        rotation_deg: float,
        *,
        record_history: bool = True,
    ) -> None:
        layer = self._document.get_layer(layer_id)
        if layer.locked:
            return
        if isinstance(layer, FPPLayer) and item_kind == "fpp_layer":
            if not layer.sections:
                return
            all_pts = [pt for sec in layer.sections for pt in sec.section_quad_in()]
            if not all_pts:
                return
            cur_cx = (min(p[0] for p in all_pts) + max(p[0] for p in all_pts)) * 0.5
            cur_cy = (min(p[1] for p in all_pts) + max(p[1] for p in all_pts)) * 0.5
            dx = x_in - cur_cx
            dy = y_in - cur_cy
            scale_factor = max(0.1, float(scale))
            new_rot = rotation_deg % 360.0
            for sec in layer.sections:
                if abs(scale_factor - 1.0) > 1e-5:
                    sec_cx = sec.x_in + sec.width_in * 0.5
                    sec_cy = sec.y_in + sec.height_in * 0.5
                    new_w = max(1.0, min(120.0, sec.width_in * scale_factor))
                    new_h = max(1.0, min(120.0, sec.height_in * scale_factor))
                    eff_sx = new_w / max(0.1, sec.width_in)
                    eff_sy = new_h / max(0.1, sec.height_in)
                    new_scx = cur_cx + (sec_cx - cur_cx) * eff_sx + dx
                    new_scy = cur_cy + (sec_cy - cur_cy) * eff_sy + dy
                    sec.width_in = new_w
                    sec.height_in = new_h
                    sec.x_in = new_scx - new_w * 0.5
                    sec.y_in = new_scy - new_h * 0.5
                else:
                    sec.x_in += dx
                    sec.y_in += dy
                sec.rotation_deg = new_rot
            self._mark_modified_and_redraw(
                "Transform FPP Pattern", record_history=record_history
            )
            self._refresh_properties_panel()
            return
        if isinstance(layer, GridLayer) and item_kind == "block":
            try:
                fb = layer.get_modular_block(item_id)
            except KeyError:
                return
            fb.x_in = x_in
            fb.y_in = y_in
            fb.scale = max(0.05, scale)
            fb.rotation_deg = rotation_deg % 360.0
            self._mark_modified_and_redraw(
                "Move Modular Block", record_history=record_history
            )
            return
        if not isinstance(layer, FreeformLayer):
            return
        if item_kind == "polygon":
            poly = layer.get_polygon(item_id)
            poly.x_in = x_in
            poly.y_in = y_in
            poly.scale = max(0.05, scale)
            poly.rotation_deg = rotation_deg % 360.0
        else:
            fb = layer.get_block(item_id)
            fb.x_in = x_in
            fb.y_in = y_in
            fb.scale = max(0.05, scale)
            fb.rotation_deg = rotation_deg % 360.0
        self._mark_modified_and_redraw(
            "Transform Freeform Item", record_history=record_history
        )

    def delete_freeform_item(self, layer_id: str, item_kind: str, item_id: str) -> bool:
        layer = self._document.get_layer(layer_id)
        if layer.locked:
            return False
        if isinstance(layer, FPPLayer) and item_kind == "fpp_layer":
            if not layer.sections:
                return False
            layer.sections.clear()
            if self.canvas.selected_freeform_item == (layer_id, item_kind, item_id):
                self.canvas.clear_freeform_selection()
            self._mark_modified_and_redraw("Clear FPP Layer")
            self._refresh_properties_panel()
            return True
        if isinstance(layer, GridLayer) and item_kind == "block":
            before = len(layer.modular_blocks)
            layer.modular_blocks = [b for b in layer.modular_blocks if b.id != item_id]
            changed = len(layer.modular_blocks) != before
            if changed:
                if self.canvas.selected_freeform_item == (layer_id, item_kind, item_id):
                    self.canvas.clear_freeform_selection()
                self._mark_modified_and_redraw("Delete Modular Block")
                self._refresh_properties_panel()
            return changed
        if not isinstance(layer, FreeformLayer):
            return False
        if item_kind == "polygon":
            before = len(layer.polygons)
            layer.polygons = [p for p in layer.polygons if p.id != item_id]
            changed = len(layer.polygons) != before
        else:
            before = len(layer.blocks)
            layer.blocks = [b for b in layer.blocks if b.id != item_id]
            changed = len(layer.blocks) != before
        if changed:
            if self.canvas.selected_freeform_item == (layer_id, item_kind, item_id):
                self.canvas.clear_freeform_selection()
            label = "Delete Appliqué Shape" if item_kind == "polygon" else "Delete Floating Block"
            self._mark_modified_and_redraw(label)
            self._refresh_properties_panel()
        return changed

    def _ensure_active_freeform_layer(self) -> FreeformLayer:
        active_id = self.canvas.active_layer_id
        if active_id:
            try:
                active = self._document.get_layer(active_id)
                if isinstance(active, FreeformLayer) and not active.locked:
                    return active
            except KeyError:
                pass
        for layer in reversed(self._document.layers):
            if isinstance(layer, FreeformLayer) and not layer.locked:
                self.canvas.set_active_layer(layer.id)
                return layer
        return self.add_freeform_layer("Freeform Appliqué")

    def duplicate_freeform_item(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        *,
        offset_in: tuple[float, float] = (1.0, 1.0),
    ) -> str | None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return None
        new_id: str | None = None
        if item_kind == "polygon":
            try:
                orig = layer.get_polygon(item_id)
            except KeyError:
                return None
            new_id = self._next_freeform_item_id(layer, "poly")
            dup = copy.deepcopy(orig)
            dup.id = new_id
            dup.x_in = orig.x_in + offset_in[0]
            dup.y_in = orig.y_in + offset_in[1]
            layer.polygons.append(dup)
        elif item_kind == "block":
            try:
                orig_b = layer.get_block(item_id)
            except KeyError:
                return None
            new_id = self._next_freeform_item_id(layer, "fblk")
            dup_b = copy.deepcopy(orig_b)
            dup_b.id = new_id
            dup_b.x_in = orig_b.x_in + offset_in[0]
            dup_b.y_in = orig_b.y_in + offset_in[1]
            layer.blocks.append(dup_b)
        else:
            return None

        self._mark_modified_and_redraw("Duplicate Appliqué Shape")
        self.canvas.set_selected_freeform_item(layer_id, item_kind, new_id)
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item(item_kind, new_id)
        return new_id

    def _on_duplicate_selected_freeform(self) -> None:
        multi = self.canvas.selected_freeform_items
        if multi:
            layer_id = multi[0][0]
            try:
                layer = self._document.get_layer(layer_id)
            except KeyError:
                return
            if layer.locked:
                self.statusBar().showMessage("Active layer is locked.", 2000)
                return
            is_mod = isinstance(layer, GridLayer) and is_modular_grid(layer.grid_spec.grid_type)
            if len(multi) == 1 and isinstance(layer, FreeformLayer):
                self.duplicate_freeform_item(*multi[0])
                return
            if is_mod or isinstance(layer, FreeformLayer):
                pairs = [(k, iid) for _lid, k, iid in multi]
                clip = copy_canvas_items(self._document, layer, pairs)
                if clip is None:
                    return
                created = paste_canvas_items(self._document, layer, clip, snap_flush=True)
                if created:
                    self._mark_modified_and_redraw(f"Duplicate {len(created)} Item(s)")
                    self.canvas.set_selected_freeform_items(
                        [(layer.id, k, iid) for k, iid in created]
                    )
                    self._refresh_properties_panel()
                    self.statusBar().showMessage(
                        f"Duplicated {len(created)} item(s)", 2500
                    )
                return
        active_id = self.canvas.active_layer_id
        if active_id and self.properties_panel.freeform_item_combo.count():
            try:
                active = self._document.get_layer(active_id)
            except KeyError:
                active = None
            if isinstance(active, FreeformLayer):
                parsed = self.properties_panel._parse_freeform_item_data(
                    self.properties_panel.freeform_item_combo.currentData()
                )
                if parsed is not None:
                    self.duplicate_freeform_item(active.id, parsed[0], parsed[1])

    def flip_freeform_item(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        axis: str,
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        horiz = axis.lower().startswith("h")
        if item_kind == "polygon":
            try:
                poly = layer.get_polygon(item_id)
            except KeyError:
                return False
            poly.points = flip_polygon_points(poly.points, horizontal=horiz)
        elif item_kind == "block":
            try:
                fb = layer.get_block(item_id)
            except KeyError:
                return False
            if horiz:
                fb.flip_h = not fb.flip_h
            else:
                fb.flip_v = not fb.flip_v
        else:
            return False
        self._mark_modified_and_redraw(
            "Flip Appliqué Horizontally" if horiz else "Flip Appliqué Vertically"
        )
        return True

    def _on_tool_options_edit_nodes_toggled(self, checked: bool) -> None:
        self.canvas.set_freeform_node_edit_mode(checked, emit_signal=False)

    def _on_canvas_freeform_points_changed(
        self,
        layer_id: str,
        poly_id: str,
        new_points: list[Point],
    ) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked or len(new_points) < 3:
            return
        try:
            poly = layer.get_polygon(poly_id)
        except KeyError:
            return
        poly.points = [(float(pt[0]), float(pt[1])) for pt in new_points]
        self._mark_modified_and_redraw("Edit Appliqué Points", record_history=False)

    def _on_flip_selected_freeform(self, axis: str) -> None:
        sel = self.canvas.selected_freeform_item
        if sel is not None:
            self.flip_freeform_item(sel[0], sel[1], sel[2], axis)

    def _on_reorder_selected_freeform(self, direction: str) -> None:
        sel = self.canvas.selected_freeform_item
        if sel is not None:
            self.reorder_freeform_item(sel[0], sel[1], sel[2], direction)

    def center_freeform_item(self, layer_id: str, item_kind: str, item_id: str) -> bool:
        """Center a FreeformPolygon or FloatingBlock on the quilt canvas."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        cx = self._document.width_in * 0.5
        cy = self._document.height_in * 0.5
        try:
            if item_kind == "polygon":
                poly = layer.get_polygon(item_id)
                poly.x_in = cx
                poly.y_in = cy
            elif item_kind == "block":
                fb = layer.get_block(item_id)
                fb.x_in = cx
                fb.y_in = cy
            else:
                return False
        except KeyError:
            return False
        self._mark_modified_and_redraw("Center Appliqué Shape")
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item(item_kind, item_id)
        return True

    def _on_center_selected_freeform(self) -> None:
        sel = self.canvas.selected_freeform_item
        if sel is not None:
            self.center_freeform_item(*sel)

    def reorder_freeform_item(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        direction: str,
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        items: list[object] = layer.polygons if item_kind == "polygon" else layer.blocks
        idx = next((i for i, it in enumerate(items) if getattr(it, "id", None) == item_id), -1)
        if idx < 0 or len(items) < 2:
            return False
        target = idx
        if direction == "back":
            target = 0
        elif direction == "backward":
            target = max(0, idx - 1)
        elif direction == "forward":
            target = min(len(items) - 1, idx + 1)
        elif direction == "front":
            target = len(items) - 1
        if target == idx:
            return False
        moved = items.pop(idx)
        items.insert(target, moved)
        self._mark_modified_and_redraw("Reorder Appliqué Shape")
        self._refresh_properties_panel()
        self.properties_panel.select_freeform_item(item_kind, item_id)
        return True

    def smooth_freeform_polygon(self, layer_id: str, poly_id: str) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        try:
            poly = layer.get_polygon(poly_id)
        except KeyError:
            return False
        if len(poly.points) < 3 or len(poly.points) > 240:
            return False
        poly.points = smooth_closed_polygon(poly.points, subdivisions=5)
        self._mark_modified_and_redraw("Smooth Appliqué Curve")
        return True

    def apply_freeform_fabric(self, layer_id: str, poly_id: str, fabric: Fabric) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer) or layer.locked:
            return False
        try:
            poly = layer.get_polygon(poly_id)
        except KeyError:
            return False
        fab_key = self._ensure_document_fabric_key(fabric)
        if poly.fabric_id == fab_key:
            return False
        poly.fabric_id = fab_key
        self._mark_modified_and_redraw("Recolor Appliqué Shape")
        return True

    def import_svg_applique_file(
        self,
        path: Path | str,
        *,
        target_size_in: float = 10.0,
    ) -> list[FreeformPolygon]:
        shapes = import_applique_from_svg(path, target_size_in=target_size_in)
        layer = self._ensure_active_freeform_layer()
        cx = self._document.width_in * 0.5
        cy = self._document.height_in * 0.5
        default_fab = self.palette.selected_fabric()
        default_key = (
            self._ensure_document_fabric_key(default_fab) if default_fab is not None else None
        )

        created: list[FreeformPolygon] = []
        for shape in shapes:
            if shape.fill_hex:
                sketch = make_sketch_fabric(shape.fill_hex, f"SVG {shape.fill_hex}")
                fab_key: str | None = self._ensure_document_fabric_key(sketch)
            else:
                fab_key = default_key
            poly = FreeformPolygon(
                id=self._next_freeform_item_id(layer, "poly"),
                points=list(shape.local_points),
                x_in=cx + shape.offset_x_in,
                y_in=cy + shape.offset_y_in,
                fabric_id=fab_key,
                name=shape.name,
            )
            layer.polygons.append(poly)
            created.append(poly)

        self._mark_modified_and_redraw("Import SVG Appliqué")
        self._refresh_layers_panel()
        if created:
            self.canvas.set_selected_freeform_item(layer.id, "polygon", created[-1].id)
            self._refresh_properties_panel()
            self.properties_panel.select_freeform_item("polygon", created[-1].id)
        return created

    def _on_import_svg_applique(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Import SVG as Appliqué",
            "",
            SVG_FILE_FILTER,
        )
        if not selected:
            return
        try:
            created = self.import_svg_applique_file(
                selected,
                target_size_in=self.tool_options.freeform_size_in(),
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                "SVG Import Failed",
                f"Could not import SVG appliqué motif:\n{exc}",
            )
            return
        self.set_tool(CanvasTool.SELECT_CELLS)
        active_id = self.canvas.active_layer_id
        lname = "Appliqué"
        if active_id:
            try:
                lname = self._document.get_layer(active_id).name
            except KeyError:
                pass
        self.statusBar().showMessage(
            f"Imported {len(created)} SVG appliqué shape(s) onto {lname}",
            3500,
        )

    def add_text_applique(
        self,
        text: str,
        *,
        font_family: str = "Sans Serif",
        height_in: float = 4.0,
        fabric: Fabric | None = None,
        bold: bool = True,
        italic: bool = False,
    ) -> list[FreeformPolygon]:
        shapes = text_to_applique_shapes(
            text,
            font_family=font_family,
            height_in=height_in,
            bold=bold,
            italic=italic,
        )
        if not shapes:
            return []
        layer = self._ensure_active_freeform_layer()
        chosen_fab = fabric or self.palette.selected_fabric()
        fab_key = (
            self._ensure_document_fabric_key(chosen_fab) if chosen_fab is not None else None
        )
        cx = self._document.width_in * 0.5
        cy = self._document.height_in * 0.5

        created: list[FreeformPolygon] = []
        for shape in shapes:
            poly = FreeformPolygon(
                id=self._next_freeform_item_id(layer, "poly"),
                points=list(shape.local_points),
                x_in=cx + shape.offset_x_in,
                y_in=cy + shape.offset_y_in,
                fabric_id=fab_key,
                name=shape.name,
            )
            layer.polygons.append(poly)
            created.append(poly)

        self._mark_modified_and_redraw(f'Add Text Appliqué "{text.strip()}"')
        self._refresh_layers_panel()
        if created:
            self.canvas.set_selected_freeform_item(layer.id, "polygon", created[-1].id)
            self._refresh_properties_panel()
            self.properties_panel.select_freeform_item("polygon", created[-1].id)
        return created

    def _on_add_text_applique(self) -> None:
        dlg = AddTextAppliqueDialog(
            fabrics=self.palette.all_fabrics(),
            initial_fabric=self.palette.selected_fabric(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != AddTextAppliqueDialog.DialogCode.Accepted:
            return
        cfg = dlg.build_config()
        text = str(cfg["text"])
        if not text:
            return
        created = self.add_text_applique(
            text,
            font_family=str(cfg["font_family"]),
            height_in=float(cfg["height_in"]),  # type: ignore[arg-type]
            fabric=cfg["fabric"],  # type: ignore[arg-type]
            bold=bool(cfg["bold"]),
            italic=bool(cfg["italic"]),
        )
        if created:
            self.set_tool(CanvasTool.SELECT_CELLS)
            self.statusBar().showMessage(
                f'Added text appliqué "{text}" ({len(created)} piece(s))', 3500
            )

    def _on_freeform_polygon_finished(self, points: list[Point]) -> None:
        if len(points) >= 3:
            self.add_freeform_polygon(points, name="Traced Shape")

    def _on_freeform_item_clicked(
        self,
        layer_id: str,
        item_kind: str,
        item_id: str,
        patch_index: object,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        layer = self._document.get_layer(layer_id)
        is_mod = isinstance(layer, GridLayer) and item_kind == "block"
        if not isinstance(layer, FreeformLayer) and not is_mod:
            return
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
            if item_kind == "polygon":
                self.open_fussy_cut_for_freeform_polygon(layer_id, item_id)
            elif isinstance(patch_index, int):
                self.open_fussy_cut_for_floating_patch(layer_id, item_id, patch_index)
            return

        if self._is_recolor_click(tool, button):
            fabric = self.palette.selected_fabric()
            if fabric is None:
                return
            fab_key = self._ensure_document_fabric_key(fabric)
            target: FreeformPolygonTarget | FloatingBlockPatchTarget
            if item_kind == "polygon":
                target = FreeformPolygonTarget(layer_id=layer_id, item_id=item_id)
            else:
                assert isinstance(patch_index, int)
                target = FloatingBlockPatchTarget(
                    layer_id=layer_id, item_id=item_id, patch_index=patch_index
                )
            res = recolor(self._document, target, fab_key, self._recolor_scope)
            if res.changed_count > 0:
                label = (
                    "Recolor Appliqué Shape"
                    if item_kind == "polygon"
                    else "Recolor Floating Block"
                )
                self._mark_modified_and_redraw(label)
            elif res.skipped_locked_layer_ids:
                self.statusBar().showMessage("Target layer is locked.", 2000)
            return

        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return

        if is_mod and tool == CanvasTool.PLACE_BLOCK and button == Qt.MouseButton.RightButton:
            assert isinstance(layer, GridLayer)
            fb = layer.get_modular_block(item_id)
            fb.rotation_deg = (fb.rotation_deg + 90.0) % 360.0
            self._mark_modified_and_redraw("Rotate Modular Block")
            return

        if tool == CanvasTool.ROTATE:
            if item_kind == "polygon" and isinstance(layer, FreeformLayer):
                poly = layer.get_polygon(item_id)
                step = -15.0 if shift_held else 15.0
                poly.rotation_deg = (poly.rotation_deg + step) % 360.0
                self._mark_modified_and_redraw("Rotate Appliqué Shape")
                self._refresh_properties_panel()
            else:
                fb = (
                    layer.get_block(item_id)
                    if isinstance(layer, FreeformLayer)
                    else layer.get_modular_block(item_id)  # type: ignore[union-attr]
                )
                if button == Qt.MouseButton.RightButton:
                    if shift_held:
                        fb.flip_v = not fb.flip_v
                        rot_label = "Flip Block Vertically"
                    else:
                        fb.flip_h = not fb.flip_h
                        rot_label = "Flip Block Horizontally"
                else:
                    inc = 90.0 if is_mod else 15.0
                    step = -inc if shift_held else inc
                    fb.rotation_deg = (fb.rotation_deg + step) % 360.0
                    rot_label = "Rotate Modular Block" if is_mod else "Rotate Floating Block"
                self._mark_modified_and_redraw(rot_label)
                self._refresh_properties_panel()
            return

        if tool == CanvasTool.CLEAR_CELL and button == Qt.MouseButton.LeftButton:
            self.delete_freeform_item(layer_id, item_kind, item_id)
