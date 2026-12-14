from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPolygonItem,
)

from gracie_blue.geometry import (
    is_fabric_only_grid,
    is_modular_grid,
    smooth_closed_polygon,
)
from gracie_blue.models import (
    BackgroundLayer,
    BorderLayer,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Point,
    RectBounds,
    border_patch_override_key,
)
from gracie_blue.operations import (
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
)
from gracie_blue.ui.canvas.items import (
    BackgroundGraphicsItem,
    BorderGraphicsItem,
    CanvasTool,
    FloatingBlockPatchGraphicsItem,
    FPPPieceGraphicsItem,
    FreeformPolygonGraphicsItem,
    PatchGraphicsItem,
    SashingGraphicsItem,
)


class CanvasInputMixin:
    """Mouse/keyboard events, paint/draft polygon strokes, and sampling."""

    def set_paint_drag_on_recolor(self, enabled: bool) -> None:
        """Enable click-and-drag fabric painting with RECOLOR tool (typically Patch scope)."""
        self._paint_drag_on_recolor = enabled

    def set_polygon_block_placement_active(self, enabled: bool) -> None:
        """Disable solid-fabric drag paint when placing matching pieced polygon blocks."""
        self._polygon_block_placement_active = bool(enabled)

    def _is_active_fabric_grid(self) -> bool:
        layer = self.active_grid_layer()
        return layer is not None and is_fabric_only_grid(layer.grid_spec.grid_type)

    def _should_start_paint_stroke(
        self,
        scene_pos: QPointF,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> bool:
        if (
            button != Qt.MouseButton.LeftButton
            or self._space_pressed
            or bool(modifiers & Qt.KeyboardModifier.AltModifier)
            or self._active_geometry is None
        ):
            return False
        layer = self.active_grid_layer()
        if layer is None or layer.locked or not is_fabric_only_grid(layer.grid_spec.grid_type):
            return False
        if self._active_tool == CanvasTool.PLACE_BLOCK:
            return not self._polygon_block_placement_active
        if self._active_tool == CanvasTool.RECOLOR:
            target = self._recolor_item_at_scene_pos(scene_pos)
            if self._paint_drag_on_recolor:
                return (
                    target is None
                    or isinstance(target, BackgroundGraphicsItem)
                    or (isinstance(target, PatchGraphicsItem) and target.layer_id == layer.id)
                )
            return target is None or isinstance(target, BackgroundGraphicsItem)
        return False

    def _paint_cell_at(self, x_in: float, y_in: float) -> None:
        if self._active_geometry is None:
            return
        cell_key = self._active_geometry.cell_at_point(x_in, y_in)
        if cell_key is not None and cell_key != self._last_painted_cell:
            self._last_painted_cell = cell_key
            self._paint_stroke_any = True
            self.cell_painted.emit(cell_key)

    def set_polygon_draw_mode(self, enabled: bool) -> None:
        self._polygon_draw_mode = enabled
        if not enabled:
            self.cancel_draft_polygon()

    def set_polygon_smooth_mode(self, enabled: bool) -> None:
        self._draft_polygon_smooth = bool(enabled)
        self._rebuild_draft_polygon_preview()

    def cancel_draft_polygon(self) -> None:
        self._draft_polygon_pts.clear()
        self._rebuild_draft_polygon_preview()

    def finish_draft_polygon(self) -> bool:
        if len(self._draft_polygon_pts) < 3:
            self.cancel_draft_polygon()
            return False
        pts = list(self._draft_polygon_pts)
        if self._draft_polygon_smooth:
            pts = smooth_closed_polygon(pts, subdivisions=6)
        self._draft_polygon_pts.clear()
        self._rebuild_draft_polygon_preview()
        self.freeform_polygon_finished.emit(pts)
        return True

    def _rebuild_draft_polygon_preview(self) -> None:
        for item in self._draft_preview_items:
            if hasattr(item, "scene") and item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._draft_preview_items.clear()
        if not self._draft_polygon_pts:
            return
        if self._draft_polygon_smooth and len(self._draft_polygon_pts) >= 3:
            smoothed = smooth_closed_polygon(self._draft_polygon_pts, subdivisions=6)
            curve_pen = QPen(QColor("#2563EB"), 2.0)
            curve_pen.setCosmetic(True)
            curve_item = QGraphicsPolygonItem(self._polygon_from_inches(smoothed))
            curve_item.setPen(curve_pen)
            curve_item.setBrush(QBrush(QColor(37, 99, 235, 34)))
            curve_item.setZValue(979.0)
            self._scene.addItem(curve_item)
            self._draft_preview_items.append(curve_item)
        line_pen = QPen(
            QColor("#93C5FD" if self._draft_polygon_smooth else "#2563EB"),
            1.4 if self._draft_polygon_smooth else 2.0,
            Qt.PenStyle.DashLine,
        )
        line_pen.setCosmetic(True)
        for i in range(len(self._draft_polygon_pts) - 1):
            p0 = self.inches_to_scene(*self._draft_polygon_pts[i])
            p1 = self.inches_to_scene(*self._draft_polygon_pts[i + 1])
            seg = QGraphicsLineItem(p0.x(), p0.y(), p1.x(), p1.y())
            seg.setPen(line_pen)
            seg.setZValue(980.0)
            self._scene.addItem(seg)
            self._draft_preview_items.append(seg)
        dot_pen = QPen(QColor("#1D4ED8"), 1.5)
        dot_pen.setCosmetic(True)
        dot_brush = QBrush(QColor("#FFFFFF"))
        for idx, pt in enumerate(self._draft_polygon_pts):
            sp = self.inches_to_scene(*pt)
            r = 5.0 if idx == 0 else 3.5
            dot = QGraphicsEllipseItem(sp.x() - r, sp.y() - r, r * 2, r * 2)
            dot.setPen(dot_pen)
            dot.setBrush(dot_brush)
            dot.setZValue(985.0)
            self._scene.addItem(dot)
            self._draft_preview_items.append(dot)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        factor = 1.15 ** (delta / 120.0)
        self.set_zoom(self.current_zoom() * factor)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self._update_cursor()
            event.accept()
            return
        if self._ff_node_edit_mode and event.key() == Qt.Key.Key_Escape:
            self.set_freeform_node_edit_mode(False)
            event.accept()
            return
        if self._active_tool == CanvasTool.MEASURE and event.key() == Qt.Key.Key_Escape:
            if self._measure_start_in is not None:
                self.clear_measurement()
                event.accept()
                return
        if self._active_tool == CanvasTool.DRAW_FREEFORM and self._polygon_draw_mode:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.finish_draft_polygon()
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape:
                self.cancel_draft_polygon()
                event.accept()
                return
        if self._selected_freeform is not None and self._active_tool == CanvasTool.SELECT_CELLS:
            info = self._get_selected_freeform_model()
            if info is not None:
                layer, kind, item_id, cx, cy, scale, rot, _pts = info
                if not layer.locked:
                    if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                        if len(self._selected_freeform_items) > 1:
                            pairs = [(k, iid) for _lid, k, iid in self._selected_freeform_items]
                            self.freeform_multi_delete_requested.emit(layer.id, pairs)
                        else:
                            self.freeform_item_delete_requested.emit(layer.id, kind, item_id)
                        event.accept()
                        return
                    step = 1.0 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 0.25
                    dx, dy = 0.0, 0.0
                    if event.key() == Qt.Key.Key_Left:
                        dx = -step
                    elif event.key() == Qt.Key.Key_Right:
                        dx = step
                    elif event.key() == Qt.Key.Key_Up:
                        dy = -step
                    elif event.key() == Qt.Key.Key_Down:
                        dy = step
                    if dx != 0.0 or dy != 0.0:
                        if len(self._selected_freeform_items) > 1:
                            moved_updates: list[tuple[str, str, float, float]] = []
                            for _lid, k, iid in self._selected_freeform_items:
                                pos = self._get_item_xy(layer, k, iid)
                                if pos is not None:
                                    moved_updates.append((k, iid, pos[0] + dx, pos[1] + dy))
                            if moved_updates:
                                self.freeform_group_moved.emit(layer.id, moved_updates)
                                self.freeform_drag_finished.emit()
                        else:
                            self.freeform_item_transformed.emit(
                                layer.id, kind, item_id, cx + dx, cy + dy, scale, rot
                            )
                        event.accept()
                        return
        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and self._selected_cells
            and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
        ):
            active_grid = self.active_grid_layer()
            if active_grid is not None and not active_grid.locked and active_grid.visible:
                self.grid_cells_delete_requested.emit(active_grid.id, list(self._selected_cells))
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = False
            if not self._is_panning:
                self._update_cursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    # ------------------------------------------------------------------
    # Mouse interaction & hit-testing
    # ------------------------------------------------------------------

    def _update_cursor(self) -> None:
        if self._is_panning:
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self._space_pressed or self._active_tool == CanvasTool.PAN:
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        elif self._active_tool in (
            CanvasTool.PLACE_BLOCK,
            CanvasTool.RECOLOR,
            CanvasTool.DRAW_FREEFORM,
            CanvasTool.EYEDROPPER,
            CanvasTool.MEASURE,
        ):
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)

    def _clear_hover(self) -> None:
        if self._hover_item is not None:
            self._hover_item.setVisible(False)

    def _recolor_item_at_scene_pos(
        self,
        scene_pos: QPointF,
    ) -> (
        PatchGraphicsItem
        | BorderGraphicsItem
        | FreeformPolygonGraphicsItem
        | FloatingBlockPatchGraphicsItem
        | FPPPieceGraphicsItem
        | SashingGraphicsItem
        | BackgroundGraphicsItem
        | None
    ):
        items = self._scene.items(scene_pos)
        fallback: (
            PatchGraphicsItem
            | BorderGraphicsItem
            | FreeformPolygonGraphicsItem
            | FloatingBlockPatchGraphicsItem
            | FPPPieceGraphicsItem
            | SashingGraphicsItem
            | BackgroundGraphicsItem
            | None
        ) = None
        for item in items:
            if isinstance(
                item,
                (
                    PatchGraphicsItem,
                    BorderGraphicsItem,
                    FreeformPolygonGraphicsItem,
                    FloatingBlockPatchGraphicsItem,
                    FPPPieceGraphicsItem,
                    SashingGraphicsItem,
                    BackgroundGraphicsItem,
                ),
            ):
                if item.layer_id == self._active_layer_id:
                    return item
                if fallback is None:
                    fallback = item
        return fallback

    def _update_hover(self, scene_pos: QPointF) -> str:
        x_in, y_in = self.scene_to_inches(scene_pos)
        cell_key = (
            self._active_geometry.cell_at_point(x_in, y_in)
            if self._active_geometry is not None
            else None
        )

        if self._hover_item is None:
            return cell_key or ""

        if self._active_tool in (CanvasTool.PAN, CanvasTool.MEASURE):
            self._hover_item.setVisible(False)
            return cell_key or ""

        if self._active_tool in (CanvasTool.RECOLOR, CanvasTool.EYEDROPPER):
            target_item = self._recolor_item_at_scene_pos(scene_pos)
            if target_item is not None:
                self._hover_item.setPolygon(target_item.polygon())
                self._hover_item.setVisible(True)
            elif (
                self._active_tool in (CanvasTool.RECOLOR, CanvasTool.EYEDROPPER)
                and self._is_active_fabric_grid()
                and cell_key is not None
                and self._active_geometry is not None
            ):
                poly_in = self._active_geometry.cell_polygon(cell_key)
                self._hover_item.setPolygon(self._polygon_from_inches(poly_in))
                self._hover_item.setVisible(True)
            else:
                self._hover_item.setVisible(False)
        elif cell_key is not None and self._active_geometry is not None:
            poly_in = self._active_geometry.cell_polygon(cell_key)
            self._hover_item.setPolygon(self._polygon_from_inches(poly_in))
            self._hover_item.setVisible(True)
        else:
            self._hover_item.setVisible(False)

        return cell_key or ""

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton
            and (self._space_pressed or self._active_tool == CanvasTool.PAN)
        ):
            self._is_panning = True
            self._pan_start_pos = event.position().toPoint()
            self._update_cursor()
            event.accept()
            return

        if self._active_tool == CanvasTool.MEASURE:
            if event.button() == Qt.MouseButton.RightButton:
                self.clear_measurement()
                event.accept()
                return
            if event.button() == Qt.MouseButton.LeftButton:
                scene_pos = self.mapToScene(event.position().toPoint())
                pt_in = self.scene_to_inches(scene_pos)
                self._is_measuring = True
                self.measure_between(pt_in, pt_in)
                event.accept()
                return

        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and self._ff_node_edit_mode
            and event.button() == Qt.MouseButton.RightButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            x_in, y_in = self.scene_to_inches(scene_pos)
            handle = self._hit_freeform_handle(x_in, y_in)
            if handle is not None and handle.startswith("node:"):
                idx = int(handle.split(":", 1)[1])
                if self.delete_selected_polygon_vertex(idx):
                    event.accept()
                    return

        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and event.button() == Qt.MouseButton.RightButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            self._emit_select_context_menu(scene_pos, event.globalPosition().toPoint())
            event.accept()
            return

        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and event.button() == Qt.MouseButton.LeftButton
            and not bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            self._begin_select_press(scene_pos, event.modifiers())
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            scene_pos = self.mapToScene(event.position().toPoint())
            if self._should_start_paint_stroke(scene_pos, event.button(), event.modifiers()):
                self._is_painting_cells = True
                self._last_painted_cell = None
                self._paint_stroke_any = False
                x_in, y_in = self.scene_to_inches(scene_pos)
                self._paint_cell_at(x_in, y_in)
                event.accept()
                return

        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            scene_pos = self.mapToScene(event.position().toPoint())
            self._handle_canvas_click(scene_pos, event.button(), event.modifiers())
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_panning:
            current_pos = event.position().toPoint()
            delta = current_pos - self._pan_start_pos
            self._pan_start_pos = current_pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return

        scene_pos = self.mapToScene(event.position().toPoint())
        x_in, y_in = self.scene_to_inches(scene_pos)
        if self._is_measuring and self._measure_start_in is not None:
            end_in = self._constrain_measure_point(
                self._measure_start_in, (x_in, y_in), event.modifiers()
            )
            self.measure_between(self._measure_start_in, end_in)
            self.cursor_moved_in.emit(end_in[0], end_in[1], "")
            event.accept()
            return
        if self._cell_drag_mode is not None:
            self._update_cell_transform_drag(x_in, y_in, event.modifiers())
            event.accept()
            return
        if self._ff_drag_mode is not None:
            self._update_freeform_drag(x_in, y_in, event.modifiers())
            event.accept()
            return
        if self._is_marquee_selecting:
            self._marquee_end_in = (x_in, y_in)
            self._update_marquee_overlay()
            self.cursor_moved_in.emit(x_in, y_in, "")
            event.accept()
            return
        if self._is_painting_cells:
            self._paint_cell_at(x_in, y_in)
            cell_key = self._update_hover(scene_pos)
            self.cursor_moved_in.emit(x_in, y_in, cell_key)
            event.accept()
            return
        if self._is_selecting_cells and self._select_anchor_cell is not None:
            if self._active_geometry is not None:
                cell_key = self._active_geometry.cell_at_point(x_in, y_in)
                if cell_key is not None:
                    self.set_selected_cells(
                        self._rect_cells_between(self._select_anchor_cell, cell_key)
                    )
        cell_key = self._update_hover(scene_pos)
        self.cursor_moved_in.emit(x_in, y_in, cell_key)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._is_measuring and event.button() == Qt.MouseButton.LeftButton:
            self._is_measuring = False
            event.accept()
            return
        if self._cell_drag_mode is not None and event.button() == Qt.MouseButton.LeftButton:
            self._cell_drag_mode = None
            self._cell_drag_handle = None
            self._cell_drag_key = None
            self._cell_drag_layer_id = None
            self._clear_snap_guides()
            self._clear_transform_hud()
            self._update_cursor()
            self.cell_transform_finished.emit()
            event.accept()
            return
        if self._ff_drag_mode is not None and event.button() == Qt.MouseButton.LeftButton:
            self._ff_drag_mode = None
            self._ff_drag_handle = None
            self._ff_drag_node_index = None
            self._ff_group_drag_origins.clear()
            self._ff_group_drag_bounds = None
            self._clear_snap_guides()
            self._clear_transform_hud()
            self._update_cursor()
            self.freeform_drag_finished.emit()
            event.accept()
            return
        if self._is_marquee_selecting and event.button() == Qt.MouseButton.LeftButton:
            self._is_marquee_selecting = False
            self._clear_marquee_overlay()
            x0, y0 = self._marquee_start_in
            x1, y1 = self._marquee_end_in
            if abs(x1 - x0) > 0.15 or abs(y1 - y0) > 0.15:
                marquee_rect = RectBounds(
                    min(x0, x1),
                    min(y0, y1),
                    abs(x1 - x0),
                    abs(y1 - y0),
                )
                self.select_items_in_rect(
                    marquee_rect,
                    additive=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
                )
            event.accept()
            return
        if self._is_painting_cells and event.button() == Qt.MouseButton.LeftButton:
            self._is_painting_cells = False
            self._last_painted_cell = None
            if self._paint_stroke_any:
                self._paint_stroke_any = False
                self.paint_stroke_finished.emit()
            event.accept()
            return
        if self._is_selecting_cells and event.button() == Qt.MouseButton.LeftButton:
            self._is_selecting_cells = False
            event.accept()
            return
        if self._is_panning and event.button() in (
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.LeftButton,
        ):
            self._is_panning = False
            self._update_cursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: object) -> None:
        self._clear_hover()
        super().leaveEvent(event)  # type: ignore[arg-type]

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if (
            self._active_tool == CanvasTool.DRAW_FREEFORM
            and self._polygon_draw_mode
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self.finish_draft_polygon()
            event.accept()
            return
        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and event.button() == Qt.MouseButton.LeftButton
        ):
            scene_pos = self.mapToScene(event.position().toPoint())
            x_in, y_in = self.scene_to_inches(scene_pos)
            if self._ff_node_edit_mode and self.insert_selected_polygon_vertex_at(x_in, y_in):
                event.accept()
                return
            ff_item = self._freeform_item_at_scene_pos(scene_pos)
            if isinstance(ff_item, FreeformPolygonGraphicsItem):
                self.set_selected_freeform_item(ff_item.layer_id, "polygon", ff_item.item_id)
                self.set_freeform_node_edit_mode(not self._ff_node_edit_mode)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def _sample_at_scene_pos(self, scene_pos: QPointF) -> tuple[str, str]:
        """Resolve (fabric_key, block_key) underneath scene_pos for Eyedropper / Alt+Click."""
        doc = self._document
        if doc is None:
            return ("", "")
        target = self._recolor_item_at_scene_pos(scene_pos)
        if isinstance(target, PatchGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, GridLayer) and target.cell_key in layer.cells:
                fab = resolve_patch_fabric(doc, layer, target.cell_key, target.patch_index) or ""
                blk = layer.cells[target.cell_key].block_key
                return (fab, blk)
        elif isinstance(target, BorderGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, BorderLayer):
                spec = layer.border_spec
                if target.patch_index is not None:
                    ov_key = border_patch_override_key(
                        target.region_kind,
                        target.region_name,
                        target.unit_index,
                        target.patch_index,
                    )
                    if ov_key in spec.pieced_patch_overrides:
                        blk_key = (
                            spec.cornerstone_block_key
                            if target.region_kind == "cornerstone"
                            and spec.pieced_corner_mode != "continuous"
                            else spec.pieced_block_key
                        )
                        return (spec.pieced_patch_overrides[ov_key], blk_key or "")
                if target.color_slot is not None and (
                    spec.fill_mode == "pieced" or target.region_kind == "cornerstone"
                ):
                    fab = spec.pieced_slot_fabrics.get(target.color_slot, "")
                    if not fab and target.region_kind == "cornerstone":
                        fab = spec.cornerstone_fabrics.get(target.region_name, "")
                    blk_key = (
                        spec.cornerstone_block_key
                        if target.region_kind == "cornerstone"
                        and spec.pieced_corner_mode != "continuous"
                        else spec.pieced_block_key
                    )
                    return (fab, blk_key or "")
                if target.region_kind == "edge":
                    return (spec.edge_fabrics.get(target.region_name, ""), "")
                return (spec.cornerstone_fabrics.get(target.region_name, ""), "")
        elif isinstance(target, FreeformPolygonGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, FreeformLayer):
                poly = layer.get_polygon(target.item_id)
                return (poly.fabric_id or "", "")
        elif isinstance(target, FloatingBlockPatchGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, (FreeformLayer, GridLayer)):
                fab = (
                    resolve_floating_patch_fabric(
                        doc, layer, target.item_id, target.patch_index
                    )
                    or ""
                )
                fb = (
                    layer.get_block(target.item_id)
                    if isinstance(layer, FreeformLayer)
                    else layer.get_modular_block(target.item_id)
                )
                return (fab, fb.block_key)
        elif isinstance(target, FPPPieceGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, FPPLayer):
                sec = layer.get_section(target.section_id)
                piece = sec.get_piece(target.piece_number)
                return (piece.fabric_id or "", "")
        elif isinstance(target, SashingGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, GridLayer):
                spec = layer.grid_spec
                if target.part == "cornerstone":
                    return (spec.sashing_cornerstone_fabric_id or spec.sashing_fabric_id or "", "")
                return (spec.sashing_fabric_id or "", "")
        elif isinstance(target, BackgroundGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, BackgroundLayer):
                return (layer.fabric_id or "", "")
        return ("", "")

    def _sample_block_coloring_at_scene_pos(
        self, scene_pos: QPointF
    ) -> tuple[str, dict[int, str]]:
        """Resolve ``(block_key, {slot: fabric_key})`` for full-block Eyedropper cloning."""
        doc = self._document
        if doc is None:
            return ("", {})
        target = self._recolor_item_at_scene_pos(scene_pos)
        block_key = ""
        slot_map: dict[int, str] = {}
        overrides: dict[int, str] = {}
        if isinstance(target, PatchGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, GridLayer) and target.cell_key in layer.cells:
                cell = layer.cells[target.cell_key]
                block_key = cell.block_key
                slot_map = dict(cell.slot_fabrics)
                overrides = dict(cell.patch_overrides)
        elif isinstance(target, FloatingBlockPatchGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, (FreeformLayer, GridLayer)):
                fb = (
                    layer.get_block(target.item_id)
                    if isinstance(layer, FreeformLayer)
                    else layer.get_modular_block(target.item_id)
                )
                block_key = fb.block_key
                slot_map = dict(fb.slot_fabrics)
                overrides = dict(fb.patch_overrides)
        elif isinstance(target, BorderGraphicsItem):
            layer = doc.get_layer(target.layer_id)
            if isinstance(layer, BorderLayer) and layer.border_spec.fill_mode == "pieced":
                block_key = layer.border_spec.pieced_block_key or ""
                slot_map = dict(layer.border_spec.pieced_slot_fabrics)

        if not block_key or block_key not in doc.blocks:
            return ("", {})
        blk = doc.blocks[block_key]
        resolved: dict[int, str] = {}
        for slot in blk.color_slots():
            fid = slot_map.get(slot, "")
            slot_patches = [p.patch_index for p in blk.patches if p.color_slot == slot]
            ov_fids = {overrides[idx] for idx in slot_patches if idx in overrides}
            if len(ov_fids) == 1 and all(idx in overrides for idx in slot_patches):
                fid = next(iter(ov_fids))
            if fid:
                resolved[slot] = fid
        return (block_key, resolved)

    def _handle_canvas_click(
        self,
        scene_pos: QPointF,
        button: Qt.MouseButton,
        modifiers: Qt.KeyboardModifiers,
    ) -> None:
        # Eyedropper tool (LeftClick), Recolor quick-sample (RightClick), or Alt+LeftClick
        is_quick_sample = (
            button == Qt.MouseButton.LeftButton
            and (
                self._active_tool == CanvasTool.EYEDROPPER
                or bool(modifiers & Qt.KeyboardModifier.AltModifier)
            )
        ) or (
            button == Qt.MouseButton.RightButton
            and self._active_tool == CanvasTool.RECOLOR
            and not bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        )
        if is_quick_sample:
            fab_key, blk_key = self._sample_at_scene_pos(scene_pos)
            sampled_blk, sampled_slots = self._sample_block_coloring_at_scene_pos(scene_pos)
            if fab_key or blk_key:
                self.eyedropper_sampled.emit(fab_key, blk_key)
            if sampled_blk and sampled_slots:
                self.eyedropper_block_coloring_sampled.emit(sampled_blk, sampled_slots)
            return

        x_in, y_in = self.scene_to_inches(scene_pos)

        if self._active_tool == CanvasTool.DRAW_FREEFORM:
            if self._polygon_draw_mode:
                if button == Qt.MouseButton.LeftButton:
                    if len(self._draft_polygon_pts) >= 3:
                        first_x, first_y = self._draft_polygon_pts[0]
                        if ((x_in - first_x) ** 2 + (y_in - first_y) ** 2) ** 0.5 <= 0.75:
                            self.finish_draft_polygon()
                            return
                    self._draft_polygon_pts.append((x_in, y_in))
                    self._rebuild_draft_polygon_preview()
                elif button == Qt.MouseButton.RightButton:
                    self.finish_draft_polygon()
                return
            self.canvas_point_clicked.emit(x_in, y_in, button, modifiers)
            return

        target_item = self._recolor_item_at_scene_pos(scene_pos)
        if isinstance(target_item, PatchGraphicsItem):
            self.patch_clicked.emit(
                target_item.layer_id,
                target_item.cell_key,
                target_item.patch_index,
                button,
                modifiers,
            )
        elif isinstance(target_item, BorderGraphicsItem):
            if target_item.patch_index is not None:
                self.border_patch_clicked.emit(
                    target_item.layer_id,
                    target_item.region_kind,
                    target_item.region_name,
                    target_item.color_slot,
                    target_item.unit_index,
                    target_item.patch_index,
                    button,
                    modifiers,
                )
            else:
                self.border_clicked.emit(
                    target_item.layer_id,
                    target_item.region_kind,
                    target_item.region_name,
                    target_item.color_slot,
                    target_item.unit_index,
                    button,
                    modifiers,
                )
        elif isinstance(target_item, FreeformPolygonGraphicsItem):
            self.freeform_item_clicked.emit(
                target_item.layer_id,
                "polygon",
                target_item.item_id,
                None,
                button,
                modifiers,
            )
        elif isinstance(target_item, FloatingBlockPatchGraphicsItem):
            self.freeform_item_clicked.emit(
                target_item.layer_id,
                "block",
                target_item.item_id,
                target_item.patch_index,
                button,
                modifiers,
            )
        elif isinstance(target_item, FPPPieceGraphicsItem):
            self.fpp_piece_clicked.emit(
                target_item.layer_id,
                target_item.section_id,
                target_item.piece_number,
                button,
                modifiers,
            )
        elif isinstance(target_item, SashingGraphicsItem):
            self.sashing_clicked.emit(
                target_item.layer_id,
                target_item.part,
                button,
                modifiers,
            )
        elif isinstance(target_item, BackgroundGraphicsItem):
            self.background_clicked.emit(
                target_item.layer_id,
                button,
                modifiers,
            )

        if (
            self._active_tool == CanvasTool.CLEAR_CELL
            and isinstance(target_item, PatchGraphicsItem)
            and target_item.layer_id == self._active_layer_id
        ):
            self.cell_clicked.emit(target_item.cell_key, button, modifiers)
        elif self._active_geometry is not None:
            cell_key = self._active_geometry.cell_at_point(x_in, y_in)
            if cell_key is not None:
                self.cell_clicked.emit(cell_key, button, modifiers)
        active_grid = self.active_grid_layer()
        if (
            self._active_tool == CanvasTool.PLACE_BLOCK
            and active_grid is not None
            and is_modular_grid(active_grid.grid_spec.grid_type)
            and not isinstance(target_item, FloatingBlockPatchGraphicsItem)
        ):
            self.canvas_point_clicked.emit(x_in, y_in, button, modifiers)

    def _emit_select_context_menu(self, scene_pos: QPointF, global_pos: QPoint) -> None:
        """Inspect the item under right-click in Select / Move mode and emit context menu info."""
        x_in, y_in = self.scene_to_inches(scene_pos)
        hit: dict[str, object] = {
            "x_in": x_in,
            "y_in": y_in,
            "kind": "empty",
            "layer_id": self._active_layer_id or "",
            "item_id": "",
            "cell_key": "",
            "patch_index": None,
        }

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
                hit["patch_index"] = ff_item.patch_index
            entry = (ff_item.layer_id, kind, target_id)
            if entry not in self._selected_freeform_items:
                self.set_selected_cells([])
                self.set_selected_freeform_item(ff_item.layer_id, kind, target_id)
            hit["kind"] = kind
            hit["layer_id"] = ff_item.layer_id
            hit["item_id"] = target_id
            self.canvas_context_menu_requested.emit(global_pos, hit)
            return

        # Check top-most grid patch or border item under cursor
        for item in self._scene.items(scene_pos):
            if isinstance(item, PatchGraphicsItem):
                if item.cell_key not in self._selected_cells:
                    self.clear_freeform_selection()
                    self.set_selected_cells([item.cell_key])
                hit["kind"] = "grid_cell"
                hit["layer_id"] = item.layer_id
                hit["cell_key"] = item.cell_key
                hit["patch_index"] = item.patch_index
                self.canvas_context_menu_requested.emit(global_pos, hit)
                return
            if isinstance(item, BorderGraphicsItem):
                hit["kind"] = "border"
                hit["layer_id"] = item.layer_id
                self.canvas_context_menu_requested.emit(global_pos, hit)
                return

        if self._active_geometry is not None:
            cell_key = self._active_geometry.cell_at_point(x_in, y_in)
            if cell_key is not None:
                if cell_key not in self._selected_cells:
                    self.clear_freeform_selection()
                    self.set_selected_cells([cell_key])
                hit["kind"] = "grid_cell"
                hit["cell_key"] = cell_key
                self.canvas_context_menu_requested.emit(global_pos, hit)
                return

        for item in self._scene.items(scene_pos):
            if isinstance(item, BackgroundGraphicsItem):
                hit["kind"] = "background"
                hit["layer_id"] = item.layer_id
                self.canvas_context_menu_requested.emit(global_pos, hit)
                return

        self.canvas_context_menu_requested.emit(global_pos, hit)

    def paint_drag_inch_points(self, points: list[Point]) -> None:
        """Programmatic press-drag-release helper for fabric paint strokes in tests."""
        if not points or not self._is_active_fabric_grid():
            return
        first_scene = self.inches_to_scene(*points[0])
        if not self._should_start_paint_stroke(
            first_scene, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        ):
            return
        self._is_painting_cells = True
        self._last_painted_cell = None
        self._paint_stroke_any = False
        for x_in, y_in in points:
            self._paint_cell_at(x_in, y_in)
        self._is_painting_cells = False
        self._last_painted_cell = None
        if self._paint_stroke_any:
            self._paint_stroke_any = False
            self.paint_stroke_finished.emit()

    def drag_inch_points(
        self,
        start_in: Point,
        end_in: Point,
        *,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        """Programmatic press-drag-release helper in quilt inches for deterministic testing."""
        self._begin_select_press(self.inches_to_scene(*start_in), modifiers)
        if self._cell_drag_mode is not None:
            self._update_cell_transform_drag(end_in[0], end_in[1], modifiers)
            self._cell_drag_mode = None
            self._cell_drag_handle = None
            self._cell_drag_key = None
            self._cell_drag_layer_id = None
            self._clear_transform_hud()
            self.cell_transform_finished.emit()
        elif self._ff_drag_mode is not None:
            self._update_freeform_drag(end_in[0], end_in[1], modifiers)
            self._ff_drag_mode = None
            self._ff_drag_handle = None
            self._clear_transform_hud()
            self.freeform_drag_finished.emit()

    def click_inch_point(
        self,
        x_in: float,
        y_in: float,
        *,
        button: Qt.MouseButton = Qt.MouseButton.LeftButton,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        """Programmatic click helper in quilt inches for clean deterministic testing."""
        scene_pos = self.inches_to_scene(x_in, y_in)
        if (
            self._active_tool == CanvasTool.SELECT_CELLS
            and button == Qt.MouseButton.LeftButton
            and not bool(modifiers & Qt.KeyboardModifier.AltModifier)
        ):
            self._begin_select_press(scene_pos, modifiers)
            self._ff_drag_mode = None
            self._ff_drag_handle = None
            self._cell_drag_mode = None
            self._cell_drag_handle = None
            self._is_selecting_cells = False
            return
        self._handle_canvas_click(scene_pos, button, modifiers)
