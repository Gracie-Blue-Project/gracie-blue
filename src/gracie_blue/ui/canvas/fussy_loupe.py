"""On-canvas live Fussy-Cut Loupe ghost overlay & drag/wheel transform helper."""

from __future__ import annotations

import copy
import math

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainterPath, QPen, QPolygonF, QWheelEvent
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPolygonItem,
    QGraphicsScene,
)

from gracie_blue.models import (
    Fabric,
    FPPLayer,
    FreeformLayer,
    FussyCutTransform,
    GridLayer,
    Point,
)
from gracie_blue.operations import resolve_floating_patch_fabric, resolve_patch_fabric
from gracie_blue.ui.canvas.items import (
    SCENE_UNITS_PER_INCH,
    CanvasTool,
    FloatingBlockPatchGraphicsItem,
    FPPPieceGraphicsItem,
    FreeformPolygonGraphicsItem,
    PatchGraphicsItem,
)
from gracie_blue.ui.textures import build_fabric_brush


def compute_fussy_loupe_drag(
    base: FussyCutTransform,
    dx_in: float,
    dy_in: float,
) -> FussyCutTransform:
    """Translate a FussyCutTransform offset by ``(dx_in, dy_in)`` inches."""
    fc = copy.deepcopy(base)
    fc.offset_x_in = round(float(fc.offset_x_in + dx_in), 4)
    fc.offset_y_in = round(float(fc.offset_y_in + dy_in), 4)
    return fc


def compute_fussy_loupe_wheel(
    base: FussyCutTransform,
    delta_y: int,
    *,
    shift_held: bool,
) -> FussyCutTransform:
    """Scale (normal wheel) or rotate (Shift+wheel) a FussyCutTransform smoothly."""
    fc = copy.deepcopy(base)
    step = 1 if delta_y > 0 else -1
    if shift_held:
        fc.rotation_deg = (fc.rotation_deg + step * 5.0) % 360.0
    else:
        factor = 1.06 if step > 0 else (1.0 / 1.06)
        fc.scale = max(0.25, min(6.0, round(fc.scale * factor, 4)))
    return fc


def paint_fussy_loupe_overlay(
    scene: QGraphicsScene,
    *,
    fabric: Fabric | None,
    patch_poly_scene: QPolygonF,
    fussy_cut: FussyCutTransform | None,
    units_per_inch: float,
    grayscale: bool = False,
    z_value: float = 1040.0,
) -> list[QGraphicsItem]:
    """Paint a translucent circular loupe previewing surrounding fabric print repeat."""
    if fabric is None or patch_poly_scene.size() < 3:
        return []
    br = patch_poly_scene.boundingRect()
    cx, cy = br.center().x(), br.center().y()
    radius = max(units_per_inch * 1.4, math.hypot(br.width(), br.height()) * 0.95)
    loupe_rect = QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0)

    # Ring around patch showing surrounding print (outside the patch cutout)
    outer = QPainterPath()
    outer.addEllipse(loupe_rect)
    inner = QPainterPath()
    inner.addPolygon(patch_poly_scene)
    inner.closeSubpath()
    ring_path = outer.subtracted(inner)

    brush = build_fabric_brush(
        fabric,
        units_per_inch=units_per_inch,
        grayscale=grayscale,
        fussy_cut=fussy_cut,
        anchor_in=(cx / max(1e-3, units_per_inch), cy / max(1e-3, units_per_inch)),
    )
    ring_item = QGraphicsPathItem(ring_path)
    ring_item.setBrush(brush)
    ring_item.setPen(QPen(Qt.PenStyle.NoPen))
    ring_item.setOpacity(0.38)
    ring_item.setZValue(z_value)
    scene.addItem(ring_item)

    frame = QGraphicsEllipseItem(loupe_rect)
    f_pen = QPen(QColor("#2563EB"), 1.6, Qt.PenStyle.DashLine)
    f_pen.setCosmetic(True)
    frame.setPen(f_pen)
    frame.setBrush(QBrush(Qt.BrushStyle.NoBrush))
    frame.setZValue(z_value + 0.5)
    scene.addItem(frame)

    patch_hi = QGraphicsPolygonItem(patch_poly_scene)
    p_pen = QPen(QColor("#FFFFFF"), 2.0)
    p_pen.setCosmetic(True)
    patch_hi.setPen(p_pen)
    patch_hi.setBrush(QBrush(Qt.BrushStyle.NoBrush))
    patch_hi.setZValue(z_value + 1.0)
    scene.addItem(patch_hi)

    return [ring_item, frame, patch_hi]


def build_kaleidoscope_wedge_points(
    center: QPointF,
    radius: float,
    sides: int,
    wedge_index: int,
) -> QPolygonF:
    """Return triangular wedge polygon for 4× / 6× / 8× radial kaleidoscope preview."""
    step = (2.0 * math.pi) / max(3, sides)
    a0 = wedge_index * step - math.pi * 0.5
    a1 = a0 + step
    return QPolygonF(
        [
            center,
            QPointF(center.x() + radius * math.cos(a0), center.y() + radius * math.sin(a0)),
            QPointF(center.x() + radius * math.cos(a1), center.y() + radius * math.sin(a1)),
        ]
    )


def patch_bounds_center_in(pts_in: list[Point]) -> Point:
    xs = [p[0] for p in pts_in]
    ys = [p[1] for p in pts_in]
    return ((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5)


class CanvasFussyLoupeMixin:
    """Interactive on-canvas Fussy-Cut Loupe hover, drag-pan & wheel scale/rotate mixin."""

    def _init_fussy_loupe(self) -> None:
        self._fussy_loupe_enabled: bool = False
        self._fussy_loupe_overlay_items: list[QGraphicsItem] = []
        self._fussy_loupe_dragging: bool = False
        self._fussy_loupe_start_in: Point = (0.0, 0.0)
        self._fussy_loupe_start_px: QPoint = QPoint()
        self._fussy_loupe_orig_fc: FussyCutTransform | None = None
        self._fussy_loupe_target: dict[str, object] | None = None
        self._fussy_loupe_moved: bool = False

    def set_fussy_cut_loupe_mode(self, enabled: bool) -> None:
        self._fussy_loupe_enabled = bool(enabled)
        if not self._fussy_loupe_enabled:
            self._fussy_loupe_dragging = False
            self._fussy_loupe_target = None
            self._fussy_loupe_orig_fc = None
            self._fussy_loupe_moved = False
            self._clear_fussy_loupe_overlay()

    def _clear_fussy_loupe_overlay(self) -> None:
        for item in self._fussy_loupe_overlay_items:
            if item.scene() is self._scene:
                self._scene.removeItem(item)
        self._fussy_loupe_overlay_items.clear()

    def _is_fussy_loupe_active(self) -> bool:
        return bool(self._fussy_loupe_enabled and self._active_tool == CanvasTool.RECOLOR)

    def _resolve_fussy_loupe_target(self, scene_pos: QPointF) -> dict[str, object] | None:
        doc = self._document
        if doc is None:
            return None
        item = self._recolor_item_at_scene_pos(scene_pos)
        if isinstance(item, PatchGraphicsItem):
            layer = doc.get_layer(item.layer_id)
            if not isinstance(layer, GridLayer) or layer.locked or item.cell_key not in layer.cells:
                return None
            fab_id = resolve_patch_fabric(doc, layer, item.cell_key, item.patch_index)
            fab = doc.fabrics.get(fab_id) if fab_id is not None else None
            if fab is None:
                return None
            fc = layer.cells[item.cell_key].fussy_cuts.get(item.patch_index)
            return {
                "kind": "grid",
                "layer_id": item.layer_id,
                "cell_key": item.cell_key,
                "patch_index": item.patch_index,
                "fabric": fab,
                "fussy_cut": fc,
                "poly_scene": item.polygon(),
                "item": item,
            }
        if isinstance(item, FloatingBlockPatchGraphicsItem):
            layer = doc.get_layer(item.layer_id)
            if not isinstance(layer, (FreeformLayer, GridLayer)) or layer.locked:
                return None
            try:
                fb = (
                    layer.get_block(item.item_id)
                    if isinstance(layer, FreeformLayer)
                    else layer.get_modular_block(item.item_id)
                )
            except KeyError:
                return None
            fab_id = resolve_floating_patch_fabric(doc, layer, item.item_id, item.patch_index)
            fab = doc.fabrics.get(fab_id) if fab_id is not None else None
            if fab is None:
                return None
            return {
                "kind": "floating_block",
                "layer_id": item.layer_id,
                "item_id": item.item_id,
                "patch_index": item.patch_index,
                "fabric": fab,
                "fussy_cut": fb.fussy_cuts.get(item.patch_index),
                "poly_scene": item.polygon(),
                "item": item,
            }
        if isinstance(item, FreeformPolygonGraphicsItem):
            layer = doc.get_layer(item.layer_id)
            if not isinstance(layer, FreeformLayer) or layer.locked:
                return None
            try:
                poly = layer.get_polygon(item.item_id)
            except KeyError:
                return None
            fab = doc.fabrics.get(poly.fabric_id) if poly.fabric_id is not None else None
            if fab is None:
                return None
            return {
                "kind": "freeform_polygon",
                "layer_id": item.layer_id,
                "item_id": item.item_id,
                "fabric": fab,
                "fussy_cut": poly.fussy_cut,
                "poly_scene": item.polygon(),
                "item": item,
            }
        if isinstance(item, FPPPieceGraphicsItem):
            layer = doc.get_layer(item.layer_id)
            if not isinstance(layer, FPPLayer) or layer.locked:
                return None
            try:
                sec = layer.get_section(item.section_id)
                piece = sec.get_piece(item.piece_number)
            except KeyError:
                return None
            fab = doc.fabrics.get(piece.fabric_id) if piece.fabric_id is not None else None
            if fab is None:
                return None
            return {
                "kind": "fpp_piece",
                "layer_id": item.layer_id,
                "section_id": item.section_id,
                "piece_number": item.piece_number,
                "fabric": fab,
                "fussy_cut": piece.fussy_cut,
                "poly_scene": item.polygon(),
                "item": item,
            }
        return None

    def _paint_loupe_for_target(
        self,
        target: dict[str, object] | None,
        fc_override: FussyCutTransform | None = None,
    ) -> None:
        self._clear_fussy_loupe_overlay()
        if target is None:
            return
        fab = target.get("fabric")
        poly_scene = target.get("poly_scene")
        if not isinstance(fab, Fabric) or not isinstance(poly_scene, QPolygonF):
            return
        fc = fc_override if fc_override is not None else target.get("fussy_cut")
        fc_val = fc if isinstance(fc, FussyCutTransform) else None
        self._fussy_loupe_overlay_items = paint_fussy_loupe_overlay(
            self._scene,
            fabric=fab,
            patch_poly_scene=poly_scene,
            fussy_cut=fc_val,
            units_per_inch=SCENE_UNITS_PER_INCH,
            grayscale=getattr(self, "_grayscale_mode", False),
        )

    def _update_fussy_loupe_hover(self, scene_pos: QPointF) -> None:
        if not self._is_fussy_loupe_active():
            if self._fussy_loupe_overlay_items:
                self._clear_fussy_loupe_overlay()
            return
        target = self._resolve_fussy_loupe_target(scene_pos)
        self._paint_loupe_for_target(target)

    def _try_fussy_loupe_press(self, event: QMouseEvent) -> bool:
        if not self._is_fussy_loupe_active():
            return False
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        if self._space_pressed or bool(event.modifiers() & Qt.KeyboardModifier.AltModifier):
            return False
        scene_pos = self.mapToScene(event.position().toPoint())
        target = self._resolve_fussy_loupe_target(scene_pos)
        if target is None:
            return False
        self._fussy_loupe_dragging = True
        self._fussy_loupe_start_in = self.scene_to_inches(scene_pos)
        self._fussy_loupe_start_px = event.position().toPoint()
        cur_fc = target.get("fussy_cut")
        self._fussy_loupe_orig_fc = (
            copy.deepcopy(cur_fc) if isinstance(cur_fc, FussyCutTransform) else FussyCutTransform()
        )
        self._fussy_loupe_target = target
        self._fussy_loupe_moved = False
        self._paint_loupe_for_target(target, self._fussy_loupe_orig_fc)
        event.accept()
        return True

    def _try_fussy_loupe_move(self, event: QMouseEvent) -> bool:
        if not self._fussy_loupe_dragging or self._fussy_loupe_target is None:
            return False
        cur_px = event.position().toPoint()
        scene_pos = self.mapToScene(cur_px)
        cur_in = self.scene_to_inches(scene_pos)
        dx_in = cur_in[0] - self._fussy_loupe_start_in[0]
        dy_in = cur_in[1] - self._fussy_loupe_start_in[1]
        if (cur_px - self._fussy_loupe_start_px).manhattanLength() > 2 or math.hypot(
            dx_in, dy_in
        ) > 0.02:
            self._fussy_loupe_moved = True
        if self._fussy_loupe_moved and self._fussy_loupe_orig_fc is not None:
            new_fc = compute_fussy_loupe_drag(self._fussy_loupe_orig_fc, dx_in, dy_in)
            target = self._fussy_loupe_target
            self.fussy_loupe_updated.emit(target, new_fc, False)
            self._paint_loupe_for_target(target, new_fc)
        event.accept()
        return True

    def _try_fussy_loupe_release(self, event: QMouseEvent) -> bool:
        if not self._fussy_loupe_dragging or event.button() != Qt.MouseButton.LeftButton:
            return False
        target = self._fussy_loupe_target
        orig_fc = self._fussy_loupe_orig_fc
        moved = self._fussy_loupe_moved
        start_in = self._fussy_loupe_start_in
        self._fussy_loupe_dragging = False
        self._fussy_loupe_target = None
        self._fussy_loupe_orig_fc = None
        self._fussy_loupe_moved = False
        if target is None:
            event.accept()
            return True
        if moved and orig_fc is not None:
            scene_pos = self.mapToScene(event.position().toPoint())
            cur_in = self.scene_to_inches(scene_pos)
            final_fc = compute_fussy_loupe_drag(
                orig_fc, cur_in[0] - start_in[0], cur_in[1] - start_in[1]
            )
            self.fussy_loupe_updated.emit(target, final_fc, True)
            self._paint_loupe_for_target(target, final_fc)
        else:
            self.fussy_loupe_dialog_requested.emit(target)
        event.accept()
        return True

    def _try_fussy_loupe_double_click(self, event: QMouseEvent) -> bool:
        if not self._is_fussy_loupe_active() or event.button() != Qt.MouseButton.LeftButton:
            return False
        scene_pos = self.mapToScene(event.position().toPoint())
        target = self._resolve_fussy_loupe_target(scene_pos)
        if target is None:
            return False
        self.fussy_loupe_dialog_requested.emit(target)
        event.accept()
        return True

    def _try_fussy_loupe_wheel(self, event: QWheelEvent) -> bool:
        if not self._is_fussy_loupe_active():
            return False
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return False
        delta_y = event.angleDelta().y()
        if delta_y == 0:
            return False
        scene_pos = self.mapToScene(event.position().toPoint())
        target = self._resolve_fussy_loupe_target(scene_pos)
        if target is None:
            return False
        fab = target.get("fabric")
        if not isinstance(fab, Fabric) or not fab.image_path:
            return False
        cur_fc = target.get("fussy_cut")
        base_fc = (
            copy.deepcopy(cur_fc) if isinstance(cur_fc, FussyCutTransform) else FussyCutTransform()
        )
        new_fc = compute_fussy_loupe_wheel(
            base_fc,
            delta_y,
            shift_held=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
        )
        self.fussy_loupe_updated.emit(target, new_fc, True)
        self._paint_loupe_for_target(target, new_fc)
        event.accept()
        return True

    def fussy_loupe_drag_inch_points(self, start_in: Point, end_in: Point) -> bool:
        """Programmatic live fussy-cut loupe drag helper for deterministic testing."""
        if not self._is_fussy_loupe_active():
            return False
        target = self._resolve_fussy_loupe_target(self.inches_to_scene(*start_in))
        if target is None:
            return False
        cur_fc = target.get("fussy_cut")
        base_fc = (
            copy.deepcopy(cur_fc) if isinstance(cur_fc, FussyCutTransform) else FussyCutTransform()
        )
        final_fc = compute_fussy_loupe_drag(
            base_fc, end_in[0] - start_in[0], end_in[1] - start_in[1]
        )
        self.fussy_loupe_updated.emit(target, final_fc, True)
        self._paint_loupe_for_target(target, final_fc)
        return True

    def fussy_loupe_wheel_at_inch_point(
        self,
        pt_in: Point,
        angle_delta_y: int,
        *,
        rotate: bool = False,
    ) -> bool:
        """Programmatic fussy-cut loupe wheel scale/rotate helper for deterministic testing."""
        if not self._is_fussy_loupe_active() or angle_delta_y == 0:
            return False
        target = self._resolve_fussy_loupe_target(self.inches_to_scene(*pt_in))
        if target is None:
            return False
        fab = target.get("fabric")
        if not isinstance(fab, Fabric) or not fab.image_path:
            return False
        cur_fc = target.get("fussy_cut")
        base_fc = (
            copy.deepcopy(cur_fc) if isinstance(cur_fc, FussyCutTransform) else FussyCutTransform()
        )
        new_fc = compute_fussy_loupe_wheel(base_fc, angle_delta_y, shift_held=rotate)
        self.fussy_loupe_updated.emit(target, new_fc, True)
        self._paint_loupe_for_target(target, new_fc)
        return True
