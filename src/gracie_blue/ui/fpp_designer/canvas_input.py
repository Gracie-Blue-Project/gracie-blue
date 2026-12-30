from __future__ import annotations

import math

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsSimpleTextItem,
)

from gracie_blue.geometry.block_builder import SymmetryMode
from gracie_blue.geometry.fpp import (
    FPPSnapResult,
    expand_symmetric_segments,
    extend_split_segment_to_bounds,
    line_metrics_in,
    snap_line_angle,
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

        # 0. Single-click seam dissolve highlight in Merge Pieces tool
        if (
            self._tool == FPPEditorTool.MERGE_PIECES
            and self._merge_first_id is None
            and self._hover_seam is not None
        ):
            id_a, id_b, (sa, sb) = self._hover_seam
            for pid in (id_a, id_b):
                qpoly = self._piece_polys.get(pid)
                if qpoly is not None:
                    hi_item = QGraphicsPolygonItem(qpoly)
                    hi_item.setPen(QPen(QColor("#EC4899"), 2.0))
                    hi_item.setBrush(QBrush(QColor(236, 72, 153, 52)))
                    hi_item.setZValue(63.0)
                    self._scene.addItem(hi_item)
                    self._overlay_items.append(hi_item)
            seam_pen = QPen(QColor("#DB2777"), 4.2)
            seam_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            seam_line = QGraphicsLineItem(
                QLineF(self._norm_to_scene(sa), self._norm_to_scene(sb))
            )
            seam_line.setPen(seam_pen)
            seam_line.setZValue(64.0)
            self._scene.addItem(seam_line)
            self._overlay_items.append(seam_line)
        # 1. Hover piece highlight (Assign Section, Paint Fabric, Merge Pieces, Eyedropper)
        elif self._hover_piece_id is not None and self._tool in (
            FPPEditorTool.ASSIGN_SECTION,
            FPPEditorTool.PAINT_FABRIC,
            FPPEditorTool.MERGE_PIECES,
            FPPEditorTool.EYEDROPPER,
        ):
            qpoly = self._piece_polys.get(self._hover_piece_id)
            hover_piece = next(
                (p for p in self._state.pieces if p.piece_id == self._hover_piece_id),
                None,
            )
            if qpoly is not None and hover_piece is not None:
                is_locked = self._state.is_section_locked(hover_piece.section_label)
                if self._tool == FPPEditorTool.EYEDROPPER:
                    hi_border = QColor("#0EA5E9")
                    hi_fill = QColor(14, 165, 233, 60)
                elif is_locked:
                    hi_border = QColor("#94A3B8")
                    hi_fill = QColor(148, 163, 184, 55)
                elif self._tool == FPPEditorTool.ASSIGN_SECTION:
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
                pen = QPen(
                    hi_border,
                    2.4 if (is_locked and self._tool != FPPEditorTool.EYEDROPPER) else 2.6,
                )
                if is_locked and self._tool != FPPEditorTool.EYEDROPPER:
                    pen.setStyle(Qt.PenStyle.DashLine)
                hi_item.setPen(pen)
                hi_item.setBrush(QBrush(hi_fill))
                hi_item.setZValue(63.0)
                self._scene.addItem(hi_item)
                self._overlay_items.append(hi_item)

        # 2. Live split-line drag rubber band, symmetry ghosts, length/angle HUD, and snap glyph
        if self._tool == FPPEditorTool.SPLIT_LINE:
            if self._drag_start is not None and self._drag_current is not None:
                unlocked_polys = (
                    [
                        p.points
                        for p in self._state.pieces
                        if self._state.is_section_visible(p.section_label)
                        and not self._state.is_section_locked(p.section_label)
                    ]
                    if self._auto_extend
                    else None
                )
                raw_segs = expand_symmetric_segments(
                    self._drag_start, self._drag_current, self._symmetry_mode
                )
                draw_segs = (
                    [
                        extend_split_segment_to_bounds(sa, sb, polygons=unlocked_polys)
                        for sa, sb in raw_segs
                    ]
                    if self._auto_extend
                    else raw_segs
                )
                primary_seg = (
                    extend_split_segment_to_bounds(
                        self._drag_start, self._drag_current, polygons=unlocked_polys
                    )
                    if self._auto_extend
                    else (self._drag_start, self._drag_current)
                )

                # Mirror symmetry ghost lines
                if self._symmetry_mode != SymmetryMode.NONE and len(draw_segs) > 1:
                    ghost_pen = QPen(QColor("#7C3AED"), 1.9, Qt.PenStyle.DashDotLine)
                    for g_idx, (ga, gb) in enumerate(draw_segs):
                        if g_idx == 0:
                            continue
                        g_line = QGraphicsLineItem(
                            QLineF(self._norm_to_scene(ga), self._norm_to_scene(gb))
                        )
                        g_line.setPen(ghost_pen)
                        g_line.setZValue(69.0)
                        self._scene.addItem(g_line)
                        self._overlay_items.append(g_line)

                # Primary cut line
                p1 = self._norm_to_scene(primary_seg[0])
                p2 = self._norm_to_scene(primary_seg[1])
                line_item = QGraphicsLineItem(QLineF(p1, p2))
                primary_col = QColor("#059669" if self._angle_snapped else "#2563EB")
                line_item.setPen(QPen(primary_col, 2.5, Qt.PenStyle.DashLine))
                line_item.setZValue(70.0)
                self._scene.addItem(line_item)
                self._overlay_items.append(line_item)

                # Length & angle floating HUD pill
                len_in, ang_deg = line_metrics_in(
                    primary_seg[0],
                    primary_seg[1],
                    width_in=self._state.width_in,
                    height_in=self._state.height_in,
                )
                if len_in > 0.02:
                    tags = []
                    if self._angle_snapped:
                        tags.append("15°")
                    if self._auto_extend:
                        tags.append("Ext")
                    tag_str = f"  [{'·'.join(tags)}]" if tags else ""
                    hud_text = f'{len_in:.2f}"  {ang_deg:.0f}°{tag_str}'
                    txt_item = QGraphicsSimpleTextItem(hud_text)
                    hud_font = QFont("Sans Serif", 8)
                    hud_font.setBold(True)
                    txt_item.setFont(hud_font)
                    txt_item.setBrush(QBrush(QColor("#F8FAFC")))
                    br = txt_item.boundingRect()
                    mx = (p1.x() + p2.x()) * 0.5
                    my = (p1.y() + p2.y()) * 0.5 - 22.0
                    s_rect = self._scene.sceneRect()
                    pill_w = br.width() + 12.0
                    pill_h = br.height() + 6.0
                    px = max(
                        s_rect.left() + 4.0,
                        min(s_rect.right() - pill_w - 4.0, mx - pill_w * 0.5),
                    )
                    py = max(
                        s_rect.top() + 4.0,
                        min(s_rect.bottom() - pill_h - 4.0, my - pill_h * 0.5),
                    )
                    pill = QGraphicsRectItem(QRectF(px, py, pill_w, pill_h))
                    pill.setBrush(QBrush(QColor(15, 23, 42, 220)))
                    pill.setPen(QPen(primary_col, 1.2))
                    pill.setZValue(74.0)
                    txt_item.setPos(px + 6.0, py + 3.0)
                    txt_item.setZValue(75.0)
                    self._scene.addItem(pill)
                    self._scene.addItem(txt_item)
                    self._overlay_items.extend([pill, txt_item])

            if self._hover_pt is not None:
                # Layered snap glyph + guides painted by _paint_fpp_precision_overlay
                pass

        # 3. Hover vertex ring in Edit Vertices tool
        if self._tool == FPPEditorTool.EDIT_VERTICES:
            vpt = self._vertex_drag_current or (
                self._hover_vertex.point if self._hover_vertex is not None else None
            )
            if vpt is not None:
                sp = self._norm_to_scene(vpt)
                ring = QGraphicsEllipseItem(sp.x() - 7.5, sp.y() - 7.5, 15.0, 15.0)
                ring.setPen(QPen(QColor("#F59E0B"), 2.2))
                ring.setBrush(QBrush(QColor(245, 158, 11, 55)))
                ring.setZValue(71.0)
                self._scene.addItem(ring)
                self._overlay_items.append(ring)

        # 4. Precision drafting overlays (sequencer, split-section, offset, construction, snaps)
        self._paint_fpp_precision_overlay()

    @staticmethod
    def _make_snap_glyph(hp: QPointF, kind: str):
        r = 5.2
        if kind == "vertex":
            poly = QPolygonF(
                [
                    QPointF(hp.x(), hp.y() - r),
                    QPointF(hp.x() + r, hp.y()),
                    QPointF(hp.x(), hp.y() + r),
                    QPointF(hp.x() - r, hp.y()),
                ]
            )
            item = QGraphicsPolygonItem(poly)
            item.setPen(QPen(QColor("#D97706"), 1.8))
            item.setBrush(QBrush(QColor(217, 119, 6, 95)))
            return item
        if kind == "midpoint":
            poly = QPolygonF(
                [
                    QPointF(hp.x(), hp.y() - r),
                    QPointF(hp.x() + r, hp.y() + r * 0.8),
                    QPointF(hp.x() - r, hp.y() + r * 0.8),
                ]
            )
            item = QGraphicsPolygonItem(poly)
            item.setPen(QPen(QColor("#0891B2"), 1.8))
            item.setBrush(QBrush(QColor(8, 145, 178, 95)))
            return item
        if kind == "edge":
            item_r = QGraphicsRectItem(hp.x() - 4.5, hp.y() - 4.5, 9.0, 9.0)
            item_r.setPen(QPen(QColor("#0284C7"), 1.8))
            item_r.setBrush(QBrush(QColor(2, 132, 199, 85)))
            return item_r
        if kind == "border":
            item_b = QGraphicsEllipseItem(hp.x() - 4.5, hp.y() - 4.5, 9.0, 9.0)
            item_b.setPen(QPen(QColor("#7C3AED"), 1.8))
            item_b.setBrush(QBrush(QColor(124, 58, 237, 85)))
            return item_b
        if kind == "grid":
            item_g = QGraphicsEllipseItem(hp.x() - 4.5, hp.y() - 4.5, 9.0, 9.0)
            item_g.setPen(QPen(QColor("#2563EB"), 1.8))
            item_g.setBrush(QBrush(QColor(37, 99, 235, 90)))
            return item_g
        item_d = QGraphicsEllipseItem(hp.x() - 2.6, hp.y() - 2.6, 5.2, 5.2)
        item_d.setPen(QPen(QColor("#64748B"), 1.4))
        item_d.setBrush(QBrush(QColor(100, 116, 139, 90)))
        return item_d

    def _resolve_snap(self, event: QMouseEvent) -> FPPSnapResult:
        raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
        mods = event.modifiers()
        res = self.resolve_fpp_snap(
            raw,
            anchor_pt=self._drag_start,
            shift_held=bool(mods & Qt.KeyboardModifier.ShiftModifier),
            alt_held=bool(mods & Qt.KeyboardModifier.AltModifier),
        )
        return FPPSnapResult(point=res.point, kind=res.kind)

    def _resolve_norm_point(self, event: QMouseEvent) -> Point:
        return self._resolve_snap(event).point

    def _resolve_drag_end(self, event: QMouseEvent) -> tuple[Point, bool]:
        snap = self._resolve_snap(event)
        pt = snap.point
        shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        ang_locked = shift_held or snap.kind == "angle"
        if (
            self._drag_start is not None
            and shift_held
            and snap.kind != "angle"
        ):
            pt = snap_line_angle(
                self._drag_start,
                pt,
                width_in=self._state.width_in,
                height_in=self._state.height_in,
                step_deg=15.0,
            )
            return (pt, True)
        return (pt, ang_locked)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if self._handle_fpp_precision_key(event.key(), event.text(), event.modifiers()):
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and (
            self._drag_start is not None
            or self._merge_first_id is not None
            or self._offset_base_seg is not None
            or self._cons_start is not None
            or self._sequence_chosen_ids
        ):
            self._drag_start = None
            self._drag_current = None
            self._merge_first_id = None
            self._offset_base_seg = None
            self._cons_start = None
            self._sequence_chosen_ids.clear()
            self._numeric.reset()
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
            if self._tool == FPPEditorTool.ORDER_PIECES and self._sequence_chosen_ids:
                self._commit_fpp_sequence_order()
                event.accept()
                return
            self._drag_start = None
            self._drag_current = None
            self._merge_first_id = None
            self._offset_base_seg = None
            self._cons_start = None
            self._numeric.reset()
            self.rebuild()
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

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
        if self._tool in (
            FPPEditorTool.OFFSET_SEAM,
            FPPEditorTool.SPLIT_SECTION,
            FPPEditorTool.ORDER_PIECES,
            FPPEditorTool.CONSTRUCTION,
        ):
            raw_p = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            self._handle_fpp_precision_press(raw_p, event.modifiers())
            event.accept()
            return
        if self._tool == FPPEditorTool.SPLIT_LINE:
            snap = self._resolve_snap(event)
            self._hover_snap = snap
            self._hover_pt = snap.point
            self._drag_start = snap.point
            self._drag_current = snap.point
            self._angle_snapped = False
            self._update_interactive_overlay()
        elif self._tool == FPPEditorTool.EYEDROPPER:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if hit is not None:
                sample_sec = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                self.piece_sampled.emit(hit.piece_id, sample_sec)
        elif self._tool == FPPEditorTool.EDIT_VERTICES:
            spos = self.mapToScene(event.position().toPoint())
            hit_v = self._find_vertex_at_scene_pos(spos)
            if hit_v is not None:
                self._hover_vertex = hit_v
                self._vertex_drag_origin = hit_v.point
                self._vertex_drag_current = hit_v.point
                self._vertex_drag_snapshot = self._state.capture_snapshot()
                self._vertex_drag_changed = False
                self._vertex_drag_sections = {
                    p.section_label for p in self._state.pieces if p.piece_id in hit_v.piece_ids
                }
                self._update_interactive_overlay()
            else:
                raw_s = self._scene_to_norm(spos)
                seam_hit = self._state.find_shared_seam_at_point(
                    raw_s, tolerance=0.025 / max(0.5, self._zoom_factor)
                )
                if seam_hit is not None:
                    self._seam_drag_seg = seam_hit[2]
                    self._seam_drag_snapshot = self._state.capture_snapshot()
                    self._seam_drag_changed = False
        elif self._tool == FPPEditorTool.ASSIGN_SECTION:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                if hit is not None:
                    self.piece_sampled.emit(hit.piece_id, True)
                event.accept()
                return
            self._stroke_mode = "section"
            self._stroke_pre_snapshot = self._state.capture_snapshot()
            self._stroke_changed = False
            if hit is not None and self._state.assign_section(
                hit.piece_id, self._active_section, record_undo=False
            ):
                self._stroke_changed = True
                self.rebuild()
                self.state_changed.emit()
        elif self._tool == FPPEditorTool.PAINT_FABRIC:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                if hit is not None:
                    self.piece_sampled.emit(hit.piece_id, False)
                event.accept()
                return
            self._stroke_mode = "paint"
            self._stroke_pre_snapshot = self._state.capture_snapshot()
            self._stroke_changed = False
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
            if self._merge_first_id is None:
                seam_hit = self._state.find_shared_seam_at_point(
                    raw, tolerance=0.022 / max(0.5, self._zoom_factor)
                )
                if seam_hit is not None:
                    id_a, id_b, _seg = seam_hit
                    if self._state.merge_pieces(id_a, id_b):
                        self._hover_seam = None
                        self.rebuild()
                        self.state_changed.emit()
                    event.accept()
                    return
            hit = self._state.piece_at_point(raw)
            if hit is None or self._state.is_section_locked(hit.section_label):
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

        if self._tool in (
            FPPEditorTool.OFFSET_SEAM,
            FPPEditorTool.SPLIT_SECTION,
            FPPEditorTool.ORDER_PIECES,
            FPPEditorTool.CONSTRUCTION,
        ):
            raw_m = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            self._handle_fpp_precision_move(raw_m, event.modifiers())
            event.accept()
            return
        if self._tool == FPPEditorTool.SPLIT_LINE:
            if self._drag_start is not None:
                end_pt, ang_snapped = self._resolve_drag_end(event)
                self._drag_current = end_pt
                self._hover_pt = end_pt
                self._hover_snap = self._resolve_snap(event)
                self._angle_snapped = ang_snapped
            else:
                snap = self._resolve_snap(event)
                self._hover_snap = snap
                self._hover_pt = snap.point
                self._angle_snapped = False
            self._update_interactive_overlay()
            self._emit_fpp_hud(self._hover_pt, anchor=self._drag_start)
        elif self._tool == FPPEditorTool.MERGE_PIECES:
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            new_seam = (
                self._state.find_shared_seam_at_point(
                    raw, tolerance=0.022 / max(0.5, self._zoom_factor)
                )
                if self._merge_first_id is None
                else None
            )
            hit = self._state.piece_at_point(raw) if new_seam is None else None
            new_hover = hit.piece_id if hit is not None else None
            if new_seam != self._hover_seam or new_hover != self._hover_piece_id:
                self._hover_seam = new_seam
                self._hover_piece_id = new_hover
                self._update_interactive_overlay()
        elif self._tool in (
            FPPEditorTool.ASSIGN_SECTION,
            FPPEditorTool.PAINT_FABRIC,
            FPPEditorTool.EYEDROPPER,
        ):
            raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
            hit = self._state.piece_at_point(raw)
            new_hover = hit.piece_id if hit is not None else None
            if new_hover != self._hover_piece_id:
                self._hover_piece_id = new_hover
                self._update_interactive_overlay()
        elif self._tool == FPPEditorTool.EDIT_VERTICES:
            if self._seam_drag_seg is not None:
                raw_s = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
                self._try_move_seam_parallel(raw_s)
                self._emit_fpp_hud(raw_s)
                event.accept()
                return
            if self._vertex_drag_current is not None:
                raw = self._scene_to_norm(self.mapToScene(event.position().toPoint()))
                mods = event.modifiers()
                if mods & Qt.KeyboardModifier.ControlModifier:
                    moved = self._try_slide_vertex_ctrl(self._vertex_drag_current, raw)
                else:
                    snap_r = self.resolve_fpp_snap(
                        raw,
                        alt_held=bool(mods & Qt.KeyboardModifier.AltModifier),
                    )
                    moved = self._state.move_shared_vertex(
                        self._vertex_drag_current, snap_r.point, record_undo=False
                    )
                if moved is not None:
                    self._vertex_drag_current = moved
                    self._vertex_drag_changed = True
                    self.rebuild()
                    self.state_changed.emit()
                self._emit_fpp_hud(self._vertex_drag_current)
                event.accept()
                return
            spos = self.mapToScene(event.position().toPoint())
            hit_v = self._find_vertex_at_scene_pos(spos)
            if hit_v != self._hover_vertex:
                self._hover_vertex = hit_v
                self._update_interactive_overlay()
            self._emit_fpp_hud(self._scene_to_norm(spos))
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
            and self._handle_fpp_precision_release()
        ):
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
            and self._tool == FPPEditorTool.EDIT_VERTICES
            and self._vertex_drag_current is not None
        ):
            changed = self._vertex_drag_changed
            snap = self._vertex_drag_snapshot
            secs = set(self._vertex_drag_sections)
            self._vertex_drag_origin = None
            self._vertex_drag_current = None
            self._vertex_drag_snapshot = None
            self._vertex_drag_changed = False
            self._vertex_drag_sections = set()
            if changed and snap is not None:
                self._state.push_manual_undo_snapshot(snap)
                for lbl in secs:
                    if not self._state.is_section_locked(lbl):
                        self._state._renumber_section(lbl)
                self.rebuild()
                self.state_changed.emit()
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._tool == FPPEditorTool.SPLIT_LINE
            and self._drag_start is not None
        ):
            end_pt, _ang = self._resolve_drag_end(event)
            start_pt = self._drag_start
            self._drag_start = None
            self._drag_current = None
            self._angle_snapped = False
            splits = self._state.add_split_line(
                start_pt,
                end_pt,
                auto_extend=self._auto_extend,
                symmetry=self._symmetry_mode,
            )
            self.rebuild()
            if splits > 0:
                self.state_changed.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _find_vertex_at_scene_pos(self, spos: QPointF):
        best_v = None
        best_d = 10.0 / max(0.4, self._zoom_factor)
        for vert in self._state.editable_vertices():
            vp = self._norm_to_scene(vert.point)
            d = math.hypot(spos.x() - vp.x(), spos.y() - vp.y())
            if d <= best_d:
                best_d = d
                best_v = vert
        return best_v

    def leaveEvent(self, event: object) -> None:
        if (
            self._hover_piece_id is not None
            or self._hover_seam is not None
            or self._hover_vertex is not None
            or (self._hover_pt is not None and self._drag_start is None)
        ):
            self._hover_piece_id = None
            self._hover_seam = None
            self._hover_vertex = None
            if self._drag_start is None:
                self._hover_pt = None
                self._hover_snap = None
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
