from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt

from gracie_blue.geometry import (
    is_modular_grid,
    snap_modular_block_position,
    snap_modular_block_size,
)
from gracie_blue.models import (
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Point,
    RectBounds,
)
from gracie_blue.operations import (
    item_bounds_in,
)
from gracie_blue.ui.canvas.items import (
    SCENE_UNITS_PER_INCH,
    FPPPieceGraphicsItem,
    FreeformPolygonGraphicsItem,
)


class CanvasFreeformEditMixin:
    """Freeform drag, resize, rotate, and vertex editing."""

    def _begin_select_press(
        self,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        x_in, y_in = self.scene_to_inches(scene_pos)
        shift_held = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)

        # 1. Check active freeform/modular/FPP selection handles first (node / scale / rotate)
        handle = self._hit_freeform_handle(x_in, y_in)
        if handle is not None:
            info = self._get_selected_freeform_model()
            if info is not None and not info[0].locked:
                if handle.startswith("node:"):
                    self._ff_drag_mode = "node"
                    self._ff_drag_node_index = int(handle.split(":", 1)[1])
                    self._ff_drag_start_in = (x_in, y_in)
                    self._ff_drag_orig = (info[3], info[4], info[5], info[6])
                    self._rebuild_freeform_selection_overlay()
                    return
                self._ff_drag_mode = "rotate" if handle == "rotate" else "scale"
                self._ff_drag_start_in = (x_in, y_in)
                self._ff_drag_orig = (info[3], info[4], info[5], info[6])
                self._fpp_last_scale = 1.0
                return

        if (
            self._ff_node_edit_mode
            and shift_held
            and self.insert_selected_polygon_vertex_at(x_in, y_in)
        ):
            return

        # 1b. Clicking anywhere inside an active multi-select marquee box drags the whole group
        # as a single connected unit (unless Shift is held to add/remove individual items).
        if not shift_held and len(self._selected_freeform_items) > 1:
            group_info = self._current_group_selection_bounds()
            if group_info is not None:
                g_layer_id, gb = group_info
                if (
                    gb.x <= x_in <= gb.x + gb.width
                    and gb.y <= y_in <= gb.y + gb.height
                ):
                    self._begin_group_drag(g_layer_id, x_in, y_in)
                    return

        # 2. Check clicking directly on any freeform polygon, modular block, or FPP section
        ff_item = self._freeform_item_at_scene_pos(scene_pos)
        if ff_item is not None:
            if isinstance(ff_item, FPPPieceGraphicsItem):
                kind = "fpp_layer"
                target_id = "__all__"
            elif isinstance(ff_item, FreeformPolygonGraphicsItem):
                kind = "polygon"
                target_id = ff_item.item_id
            else:
                kind = "block"
                target_id = ff_item.item_id
            entry = (ff_item.layer_id, kind, target_id)
            self.set_selected_cells([])
            if shift_held and kind != "fpp_layer":
                current = list(self._selected_freeform_items)
                if entry in current:
                    current.remove(entry)
                else:
                    current = [e for e in current if e[0] == ff_item.layer_id]
                    current.append(entry)
                self.set_selected_freeform_items(current)
                return

            if len(self._selected_freeform_items) > 1 and entry in self._selected_freeform_items:
                self._begin_group_drag(ff_item.layer_id, x_in, y_in)
                return

            self.set_selected_freeform_item(ff_item.layer_id, kind, target_id)
            info = self._get_selected_freeform_model()
            if info is not None and not info[0].locked:
                self._ff_drag_mode = "move"
                self._ff_drag_start_in = (x_in, y_in)
                self._ff_drag_orig = (info[3], info[4], info[5], info[6])
                self._fpp_last_scale = 1.0
            return

        # 3. Empty canvas click: start marquee selection on Modular / Freeform layers
        active_layer = None
        if self._document is not None and self._active_layer_id is not None:
            try:
                active_layer = self._document.get_layer(self._active_layer_id)
            except KeyError:
                active_layer = None
        is_marquee_layer = isinstance(active_layer, FreeformLayer) or (
            isinstance(active_layer, GridLayer)
            and is_modular_grid(active_layer.grid_spec.grid_type)
        )
        if is_marquee_layer:
            self.set_selected_cells([])
            if not shift_held:
                self.clear_freeform_selection()
            self._is_marquee_selecting = True
            self._marquee_start_in = (x_in, y_in)
            self._marquee_end_in = (x_in, y_in)
            self._update_marquee_overlay()
            return

        # Otherwise clear freeform selection and select grid cells
        self.clear_freeform_selection()
        cell_key = (
            self._active_geometry.cell_at_point(x_in, y_in)
            if self._active_geometry is not None
            else None
        )
        if cell_key is None:
            self.set_selected_cells([])
            self._select_anchor_cell = None
        elif (
            modifiers & Qt.KeyboardModifier.ShiftModifier
            and self._select_anchor_cell is not None
        ):
            self.set_selected_cells(
                self._rect_cells_between(self._select_anchor_cell, cell_key)
            )
        else:
            self._select_anchor_cell = cell_key
            self._is_selecting_cells = True
            self.set_selected_cells([cell_key])

    def _update_freeform_drag(
        self,
        x_in: float,
        y_in: float,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        if self._selected_freeform is None or self._ff_drag_mode is None:
            return
        layer_id, kind, item_id = self._selected_freeform
        orig_x, orig_y, orig_scale, orig_rot = self._ff_drag_orig
        start_x, start_y = self._ff_drag_start_in

        if self._ff_drag_mode == "node" and self._ff_drag_node_index is not None:
            self.move_selected_polygon_vertex(self._ff_drag_node_index, x_in, y_in)
            return

        if self._ff_drag_mode == "group_move" and self._ff_group_drag_origins:
            dx = x_in - start_x
            dy = y_in - start_y
            bypass_snap = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            saved_guides: list[tuple[str, float]] = []
            if (
                self._document is not None
                and self._ff_group_drag_bounds is not None
            ):
                try:
                    layer_obj = self._document.get_layer(layer_id)
                except KeyError:
                    layer_obj = None
                gb = self._ff_group_drag_bounds
                orig_cx = gb.x + gb.width * 0.5
                orig_cy = gb.y + gb.height * 0.5
                selected_ids = {iid for _k, iid, _ox, _oy in self._ff_group_drag_origins}
                if isinstance(layer_obj, GridLayer) and is_modular_grid(
                    layer_obj.grid_spec.grid_type
                ):
                    others = [
                        b for b in layer_obj.modular_blocks if b.id not in selected_ids
                    ]
                    spec = layer_obj.grid_spec
                    canvas_b = RectBounds(
                        spec.origin_x_in,
                        spec.origin_y_in,
                        spec.clip_width_in or self._document.width_in,
                        spec.clip_height_in or self._document.height_in,
                    )
                    snapped_cx, snapped_cy, mod_guides = snap_modular_block_position(
                        orig_cx + dx,
                        orig_cy + dy,
                        gb.width,
                        gb.height,
                        others,
                        bounds=canvas_b,
                        snap_enabled=(
                            spec.snap_blocks_together and not bypass_snap
                        ),
                        snap_increment_in=spec.snap_increment_in,
                    )
                    dx = snapped_cx - orig_cx
                    dy = snapped_cy - orig_cy
                    saved_guides = [(g.orientation, g.pos_in) for g in mod_guides]
                elif isinstance(layer_obj, FreeformLayer) and (
                    self._snap_guides_enabled and not bypass_snap
                ):
                    # Snap the unified group bounding box edges/center against canvas & unselected
                    x_targets: list[float] = [
                        0.0,
                        self._document.width_in * 0.5,
                        self._document.width_in,
                    ]
                    y_targets: list[float] = [
                        0.0,
                        self._document.height_in * 0.5,
                        self._document.height_in,
                    ]
                    for lyr in self._document.layers:
                        if not lyr.visible or not isinstance(lyr, FreeformLayer):
                            continue
                        for p in lyr.polygons:
                            if lyr.id == layer_id and p.id in selected_ids:
                                continue
                            pb = item_bounds_in(lyr, "polygon", p.id)
                            if pb is not None:
                                x_targets.extend([pb.x, pb.x + pb.width * 0.5, pb.x + pb.width])
                                y_targets.extend([pb.y, pb.y + pb.height * 0.5, pb.y + pb.height])
                        for fb_other in lyr.blocks:
                            if lyr.id == layer_id and fb_other.id in selected_ids:
                                continue
                            fb_b = item_bounds_in(lyr, "block", fb_other.id)
                            if fb_b is not None:
                                x_targets.extend(
                                    [fb_b.x, fb_b.x + fb_b.width * 0.5, fb_b.x + fb_b.width]
                                )
                                y_targets.extend(
                                    [fb_b.y, fb_b.y + fb_b.height * 0.5, fb_b.y + fb_b.height]
                                )
                    tol = 0.6
                    best_x_adj: float | None = None
                    best_x_guide: float | None = None
                    cand_cx = orig_cx + dx
                    cand_cy = orig_cy + dy
                    hw = gb.width * 0.5
                    hh = gb.height * 0.5
                    for edge in (cand_cx - hw, cand_cx, cand_cx + hw):
                        for tgt in x_targets:
                            adj = tgt - edge
                            if abs(adj) <= tol and (
                                best_x_adj is None or abs(adj) < abs(best_x_adj)
                            ):
                                best_x_adj = adj
                                best_x_guide = tgt
                    best_y_adj: float | None = None
                    best_y_guide: float | None = None
                    for edge in (cand_cy - hh, cand_cy, cand_cy + hh):
                        for tgt in y_targets:
                            adj = tgt - edge
                            if abs(adj) <= tol and (
                                best_y_adj is None or abs(adj) < abs(best_y_adj)
                            ):
                                best_y_adj = adj
                                best_y_guide = tgt
                    if best_x_adj is not None and best_x_guide is not None:
                        dx += best_x_adj
                        saved_guides.append(("v", best_x_guide))
                    if best_y_adj is not None and best_y_guide is not None:
                        dy += best_y_adj
                        saved_guides.append(("h", best_y_guide))
            moved = [
                (k, iid, round(ox + dx, 4), round(oy + dy, 4))
                for k, iid, ox, oy in self._ff_group_drag_origins
            ]
            self.freeform_group_moved.emit(layer_id, moved)
            if saved_guides:
                self._render_snap_guides(saved_guides)
            else:
                self._clear_snap_guides()
            return

        if self._ff_drag_mode == "move":
            new_x = orig_x + (x_in - start_x)
            new_y = orig_y + (y_in - start_y)
            bypass_snap = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            layer_obj = (
                self._document.get_layer(layer_id) if self._document is not None else None
            )
            if isinstance(layer_obj, GridLayer) and is_modular_grid(layer_obj.grid_spec.grid_type):
                try:
                    fb = layer_obj.get_modular_block(item_id)
                except KeyError:
                    fb = None
                if fb is not None:
                    spec = layer_obj.grid_spec
                    canvas_b = (
                        RectBounds(
                            spec.origin_x_in,
                            spec.origin_y_in,
                            spec.clip_width_in or self._document.width_in,
                            spec.clip_height_in or self._document.height_in,
                        )
                        if self._document is not None
                        else None
                    )
                    fw, fh = fb.footprint_size_in()
                    snapped_x, snapped_y, mod_guides = snap_modular_block_position(
                        new_x,
                        new_y,
                        fw,
                        fh,
                        layer_obj.modular_blocks,
                        bounds=canvas_b,
                        snap_enabled=(layer_obj.grid_spec.snap_blocks_together and not bypass_snap),
                        snap_increment_in=layer_obj.grid_spec.snap_increment_in,
                        ignore_block_id=item_id,
                    )
                    new_x, new_y = snapped_x, snapped_y
                    saved_guides = [(g.orientation, g.pos_in) for g in mod_guides]
                else:
                    saved_guides = []
            elif not bypass_snap:
                new_x, new_y = self._apply_alignment_snap(
                    new_x, new_y, exclude_item_id=item_id
                )
                saved_guides = list(self._active_snap_guides)
            else:
                self._clear_snap_guides()
                saved_guides = []
            self.freeform_item_transformed.emit(
                layer_id, kind, item_id, new_x, new_y, orig_scale, orig_rot
            )
            if saved_guides:
                self._render_snap_guides(saved_guides)
        elif self._ff_drag_mode == "scale":
            start_dist = max(0.25, math.hypot(start_x - orig_x, start_y - orig_y))
            cur_dist = max(0.1, math.hypot(x_in - orig_x, y_in - orig_y))
            new_scale = max(0.1, min(10.0, orig_scale * (cur_dist / start_dist)))
            emit_scale = new_scale
            layer_obj = (
                self._document.get_layer(layer_id) if self._document is not None else None
            )
            if isinstance(layer_obj, FPPLayer) and kind == "fpp_layer":
                emit_scale = new_scale / max(0.05, self._fpp_last_scale)
                self._fpp_last_scale = new_scale
            elif (
                isinstance(layer_obj, GridLayer)
                and is_modular_grid(layer_obj.grid_spec.grid_type)
                and layer_obj.grid_spec.snap_blocks_together
                and not bool(modifiers & Qt.KeyboardModifier.ControlModifier)
            ):
                try:
                    fb = layer_obj.get_modular_block(item_id)
                    sw, _sh = snap_modular_block_size(
                        fb.width_in * new_scale,
                        fb.height_in * new_scale,
                        snap_enabled=True,
                        snap_increment_in=layer_obj.grid_spec.snap_increment_in,
                    )
                    emit_scale = max(0.1, sw / max(0.5, fb.width_in))
                except KeyError:
                    pass
            self.freeform_item_transformed.emit(
                layer_id, kind, item_id, orig_x, orig_y, emit_scale, orig_rot
            )
        elif self._ff_drag_mode == "rotate":
            start_ang = math.degrees(math.atan2(start_y - orig_y, start_x - orig_x))
            cur_ang = math.degrees(math.atan2(y_in - orig_y, x_in - orig_x))
            new_rot = (orig_rot + (cur_ang - start_ang)) % 360.0
            if modifiers & Qt.KeyboardModifier.ShiftModifier:
                new_rot = (round(new_rot / 15.0) * 15.0) % 360.0
            self.freeform_item_transformed.emit(
                layer_id, kind, item_id, orig_x, orig_y, orig_scale, new_rot
            )

    @staticmethod
    def _world_to_polygon_local(
        wx: float,
        wy: float,
        *,
        cx: float,
        cy: float,
        scale: float,
        rotation_deg: float,
    ) -> Point:
        dx = wx - cx
        dy = wy - cy
        rad = math.radians(rotation_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        inv_scale = 1.0 / max(1e-6, scale)
        lx = (dx * cos_a + dy * sin_a) * inv_scale
        ly = (-dx * sin_a + dy * cos_a) * inv_scale
        return (lx, ly)

    def move_selected_polygon_vertex(self, vertex_index: int, wx_in: float, wy_in: float) -> bool:
        """Move one vertex of the currently selected FreeformPolygon to world ``(wx_in, wy_in)``."""
        if self._document is None or self._selected_freeform is None:
            return False
        layer_id, kind, item_id = self._selected_freeform
        if kind != "polygon":
            return False
        try:
            layer = self._document.get_layer(layer_id)
            if not isinstance(layer, FreeformLayer) or layer.locked:
                return False
            poly = layer.get_polygon(item_id)
        except KeyError:
            return False
        if not (0 <= vertex_index < len(poly.points)):
            return False
        new_pts = list(poly.points)
        new_pts[vertex_index] = self._world_to_polygon_local(
            wx_in,
            wy_in,
            cx=poly.x_in,
            cy=poly.y_in,
            scale=poly.scale,
            rotation_deg=poly.rotation_deg,
        )
        self.freeform_polygon_points_changed.emit(layer_id, item_id, new_pts)
        return True

    def delete_selected_polygon_vertex(self, vertex_index: int) -> bool:
        """Delete a vertex from the selected FreeformPolygon (keeping at least 3 vertices)."""
        if self._document is None or self._selected_freeform is None:
            return False
        layer_id, kind, item_id = self._selected_freeform
        if kind != "polygon":
            return False
        try:
            layer = self._document.get_layer(layer_id)
            if not isinstance(layer, FreeformLayer) or layer.locked:
                return False
            poly = layer.get_polygon(item_id)
        except KeyError:
            return False
        if len(poly.points) <= 3 or not (0 <= vertex_index < len(poly.points)):
            return False
        new_pts = [pt for i, pt in enumerate(poly.points) if i != vertex_index]
        self.freeform_polygon_points_changed.emit(layer_id, item_id, new_pts)
        self.freeform_drag_finished.emit()
        return True

    def insert_selected_polygon_vertex_at(
        self,
        wx_in: float,
        wy_in: float,
        *,
        max_dist_in: float | None = None,
    ) -> bool:
        """Insert a new vertex onto the closest edge of the selected FreeformPolygon."""
        if self._document is None or self._selected_freeform is None:
            return False
        layer_id, kind, item_id = self._selected_freeform
        if kind != "polygon":
            return False
        try:
            layer = self._document.get_layer(layer_id)
            if not isinstance(layer, FreeformLayer) or layer.locked:
                return False
            poly = layer.get_polygon(item_id)
        except KeyError:
            return False

        world_pts = poly.world_points()
        n = len(world_pts)
        if n < 3:
            return False
        zoom = max(0.15, self.current_zoom())
        tol = (
            max_dist_in
            if max_dist_in is not None
            else max(0.35, 10.0 / (SCENE_UNITS_PER_INCH * zoom))
        )

        best_idx = -1
        best_dist = tol
        best_proj: Point = (wx_in, wy_in)
        for i in range(n):
            ax, ay = world_pts[i]
            bx, by = world_pts[(i + 1) % n]
            abx, aby = bx - ax, by - ay
            ab_len2 = abx * abx + aby * aby
            if ab_len2 <= 1e-9:
                continue
            t = max(0.05, min(0.95, ((wx_in - ax) * abx + (wy_in - ay) * aby) / ab_len2))
            px, py = ax + t * abx, ay + t * aby
            d = math.hypot(wx_in - px, wy_in - py)
            if d < best_dist:
                best_dist = d
                best_idx = i + 1
                best_proj = (px, py)

        if best_idx < 0:
            return False
        local_pt = self._world_to_polygon_local(
            best_proj[0],
            best_proj[1],
            cx=poly.x_in,
            cy=poly.y_in,
            scale=poly.scale,
            rotation_deg=poly.rotation_deg,
        )
        new_pts = list(poly.points)
        new_pts.insert(best_idx, local_pt)
        self.freeform_polygon_points_changed.emit(layer_id, item_id, new_pts)
        self.freeform_drag_finished.emit()
        return True
