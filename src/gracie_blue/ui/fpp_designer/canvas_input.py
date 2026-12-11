from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPointF, Qt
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

from gracie_blue.models import (
    Point,
)
from gracie_blue.ui.fpp_designer.tools import (
    FPPEditorTool,
    section_accent_qcolor,
)


class FPPInputMixin:
    """Interactive mouse/keyboard input and overlays for FPP canvas."""

    def _clear_interactive_overlay(self) -> None:
        for item in self._overlay_items:
            if hasattr(item, "scene") and item.scene() is self._scene:  # type: ignore[union-attr]
                self._scene.removeItem(item)  # type: ignore[arg-type]
        self._overlay_items.clear()

    def _update_interactive_overlay(self) -> None:
        """Update only lightweight hover/rubber-band items without rebuilding the scene."""
        self._clear_interactive_overlay()

        # 1. Hover piece highlight (Assign Section, Paint Fabric, Merge Pieces)
        if self._hover_piece_id is not None and self._tool in (
            FPPEditorTool.ASSIGN_SECTION,
            FPPEditorTool.PAINT_FABRIC,
            FPPEditorTool.MERGE_PIECES,
        ):
            qpoly = self._piece_polys.get(self._hover_piece_id)
            if qpoly is not None:
                if self._tool == FPPEditorTool.ASSIGN_SECTION:
                    hi_border = section_accent_qcolor(self._active_section)
                    hi_fill = QColor(hi_border)
                    hi_fill.setAlpha(65)
                elif self._tool == FPPEditorTool.PAINT_FABRIC:
                    hi_border = QColor("#2563EB")
                    hi_fill = QColor(self._active_paint_qcolor())
                    hi_fill.setAlpha(85)
                else:
                    hi_border = QColor("#EC4899")
                    hi_fill = QColor(236, 72, 153, 55)
                hi_item = QGraphicsPolygonItem(qpoly)
                hi_item.setPen(QPen(hi_border, 2.6))
                hi_item.setBrush(QBrush(hi_fill))
                hi_item.setZValue(63.0)
                self._scene.addItem(hi_item)
                self._overlay_items.append(hi_item)

        # 2. Live split-line drag rubber band & snap indicator
        if self._tool == FPPEditorTool.SPLIT_LINE:
            if self._drag_start is not None and self._drag_current is not None:
                p1 = self._norm_to_scene(self._drag_start)
                p2 = self._norm_to_scene(self._drag_current)
                line_item = QGraphicsLineItem(QLineF(p1, p2))
                line_item.setPen(QPen(QColor("#2563EB"), 2.4, Qt.PenStyle.DashLine))
                line_item.setZValue(70.0)
                self._scene.addItem(line_item)
                self._overlay_items.append(line_item)
            if self._hover_pt is not None:
                hp = self._norm_to_scene(self._hover_pt)
                ring = QGraphicsEllipseItem(hp.x() - 4.5, hp.y() - 4.5, 9.0, 9.0)
                ring.setPen(QPen(QColor("#2563EB"), 1.8))
                ring.setBrush(QBrush(QColor(37, 99, 235, 90)))
                ring.setZValue(72.0)
                self._scene.addItem(ring)
                self._overlay_items.append(ring)

    def _resolve_norm_point(self, event: QMouseEvent) -> Point:
        raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
        if self._snap_enabled:
            return self._state.snap_point(raw, grid_divisions=self._grid_divisions)
        return (round(raw[0], 5), round(raw[1], 5))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and (
            self._drag_start is not None or self._merge_first_id is not None
        ):
            self._drag_start = None
            self._drag_current = None
            self._merge_first_id = None
            self.rebuild()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = False
            if not self._is_panning:
                self.viewport().unsetCursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Middle-button or Space+Left pan
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_pressed
        ):
            self._is_panning = True
            self._pan_start_pos = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if event.button() == Qt.MouseButton.RightButton:
            self._drag_start = None
            self._drag_current = None
            self._merge_first_id = None
            self.rebuild()
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        pt = self._resolve_norm_point(event)
        if self._tool == FPPEditorTool.POSITION_PHOTO:
            if self.has_reference_photo and not self._ref_locked:
                spos = self.mapToScene(event.position().toPoint())
                hit_handle: str | None = None
                best_d = 12.0 / max(0.4, self._zoom_factor)
                for hname, hpt in self._ref_handles.items():
                    d = math.hypot(spos.x() - hpt.x(), spos.y() - hpt.y())
                    if d <= best_d:
                        best_d = d
                        hit_handle = hname
                self._ref_drag_start = spos
                self._ref_drag_orig = (
                    self._ref_offset_x,
                    self._ref_offset_y,
                    self._ref_scale,
                    self._ref_rotation_deg,
                )
                if hit_handle == "rotate":
                    self._ref_drag_mode = "rotate"
                elif hit_handle is not None:
                    self._ref_drag_mode = "scale"
                else:
                    self._ref_drag_mode = "move"
            event.accept()
            return
        if self._tool == FPPEditorTool.SPLIT_LINE:
            self._drag_start = pt
            self._drag_current = pt
            self._update_interactive_overlay()
        elif self._tool == FPPEditorTool.ASSIGN_SECTION:
            self._stroke_mode = "section"
            self._stroke_pre_snapshot = self._state.capture_snapshot()
            self._stroke_changed = False
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if hit is not None and self._state.assign_section(
                hit.piece_id, self._active_section, record_undo=False
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
        elif self._tool == FPPEditorTool.PAINT_FABRIC:
            self._stroke_mode = "paint"
            self._stroke_pre_snapshot = self._state.capture_snapshot()
            self._stroke_changed = False
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if hit is not None and self._state.paint_piece(
                hit.piece_id,
                color_slot=self._active_slot,
                fabric_name=self._active_fabric_name,
                record_undo=False,
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
        elif self._tool == FPPEditorTool.MERGE_PIECES:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if hit is None:
                self._merge_first_id = None
                self.rebuild()
            elif self._merge_first_id is None:
                self._merge_first_id = hit.piece_id
                self.rebuild()
            elif self._merge_first_id == hit.piece_id:
                self._merge_first_id = None
                self.rebuild()
            else:
                first_id = self._merge_first_id
                self._merge_first_id = None
                if self._state.merge_pieces(first_id, hit.piece_id):
                    self.rebuild()
                    self.state_changed.emit()
                else:
                    self.rebuild()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_panning and self._pan_start_pos is not None:
            cur = event.position().toPoint()
            delta = cur - self._pan_start_pos
            self._pan_start_pos = cur
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            event.accept()
            return

        if self._tool == FPPEditorTool.POSITION_PHOTO and self._ref_drag_mode is not None:
            spos = self.mapToScene(event.position().toPoint())
            ox, oy, oscale, orot = self._ref_drag_orig
            rect = self._canvas_rect()
            center = QPointF(rect.center().x() + ox, rect.center().y() + oy)
            if self._ref_drag_mode == "move":
                dx = spos.x() - self._ref_drag_start.x()
                dy = spos.y() - self._ref_drag_start.y()
                self.set_reference_transform(offset_x=ox + dx, offset_y=oy + dy)
            elif self._ref_drag_mode == "scale":
                start_d = max(
                    8.0,
                    math.hypot(
                        self._ref_drag_start.x() - center.x(),
                        self._ref_drag_start.y() - center.y(),
                    ),
                )
                cur_d = max(4.0, math.hypot(spos.x() - center.x(), spos.y() - center.y()))
                self.set_reference_transform(scale=oscale * (cur_d / start_d))
            elif self._ref_drag_mode == "rotate":
                a0 = math.degrees(
                    math.atan2(
                        self._ref_drag_start.y() - center.y(),
                        self._ref_drag_start.x() - center.x(),
                    )
                )
                a1 = math.degrees(math.atan2(spos.y() - center.y(), spos.x() - center.x()))
                new_rot = orot + (a1 - a0)
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    new_rot = round(new_rot / 15.0) * 15.0
                self.set_reference_transform(rotation_deg=new_rot)
            event.accept()
            return

        # Click-and-drag multi-piece Assign Section or Paint Fabric
        if self._stroke_mode == "section" and self._tool == FPPEditorTool.ASSIGN_SECTION:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            self._hover_piece_id = hit.piece_id if hit is not None else None
            if hit is not None and self._state.assign_section(
                hit.piece_id, self._active_section, record_undo=False
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
            event.accept()
            return

        if self._stroke_mode == "paint" and self._tool == FPPEditorTool.PAINT_FABRIC:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            self._hover_piece_id = hit.piece_id if hit is not None else None
            if hit is not None and self._state.paint_piece(
                hit.piece_id,
                color_slot=self._active_slot,
                fabric_name=self._active_fabric_name,
                record_undo=False,
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
            event.accept()
            return

        if self._tool == FPPEditorTool.SPLIT_LINE:
            pt = self._resolve_norm_point(event)
            self._hover_pt = pt
            if self._drag_start is not None:
                self._drag_current = pt
            self._update_interactive_overlay()
        elif self._tool in (
            FPPEditorTool.ASSIGN_SECTION,
            FPPEditorTool.PAINT_FABRIC,
            FPPEditorTool.MERGE_PIECES,
        ):
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            new_hover = hit.piece_id if hit is not None else None
            if new_hover != self._hover_piece_id:
                self._hover_piece_id = new_hover
                self._update_interactive_overlay()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._is_panning and event.button() in (
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.LeftButton,
        ):
            self._is_panning = False
            self._pan_start_pos = None
            if self._space_pressed:
                self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.viewport().unsetCursor()
            event.accept()
            return

        if self._stroke_mode is not None and event.button() == Qt.MouseButton.LeftButton:
            self._stroke_mode = None
            if self._stroke_changed and self._stroke_pre_snapshot is not None:
                self._state.push_manual_undo_snapshot(self._stroke_pre_snapshot)
                self.state_changed.emit()
            self._stroke_pre_snapshot = None
            self._stroke_changed = False
            event.accept()
            return

        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._tool == FPPEditorTool.POSITION_PHOTO
            and self._ref_drag_mode is not None
        ):
            self._ref_drag_mode = None
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._tool == FPPEditorTool.SPLIT_LINE
            and self._drag_start is not None
        ):
            end_pt = self._resolve_norm_point(event)
            start_pt = self._drag_start
            self._drag_start = None
            self._drag_current = None
            splits = self._state.add_split_line(start_pt, end_pt)
            self.rebuild()
            if splits > 0:
                self.state_changed.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: object) -> None:
        if self._hover_piece_id is not None or (
            self._hover_pt is not None and self._drag_start is None
        ):
            self._hover_piece_id = None
            if self._drag_start is None:
                self._hover_pt = None
            self._update_interactive_overlay()
        super().leaveEvent(event)  # type: ignore[arg-type]

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        # In Adjust Photo mode (without Ctrl), wheel scales the reference photo directly
        if (
            self._tool == FPPEditorTool.POSITION_PHOTO
            and self.has_reference_photo
            and not self._ref_locked
            and not (event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        ):
            factor = 1.08 if delta > 0 else (1.0 / 1.08)
            self.set_reference_transform(scale=self._ref_scale * factor)
            event.accept()
            return
        # Otherwise wheel zooms the drafting canvas smoothly
        factor = 1.15 if delta > 0 else (1.0 / 1.15)
        self.set_zoom(self._zoom_factor * factor)
        event.accept()
