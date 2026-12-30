"""Precision drafting grids, layered snaps, guides, sequencer & overlays for FPPEditorCanvas."""

from __future__ import annotations

import math
import uuid

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsLineItem, QGraphicsPolygonItem

from gracie_blue.geometry.drafting_grid import (
    ConstructionItem,
    DraftingGridSpec,
    RulerGuide,
    SnapResult,
    SnapSettings,
    apply_numeric_length_angle,
    edge_detect_image_to_rgba,
    parallel_offset_segment,
    snap_drafting_point,
)
from gracie_blue.geometry.fpp.precision import (
    apply_manual_sequence_order,
    move_shared_seam_parallel,
    offset_fpp_seam,
    partition_section_by_seam,
    slide_vertex_along_host_edge,
    valid_next_sequence_pieces,
)
from gracie_blue.models import Point
from gracie_blue.ui.designer_common.precision_controls import (
    NumericInputState,
    paint_drafting_grid_items,
    paint_guides_and_constructions,
    paint_snap_glyph_and_guides,
)


class FPPPrecisionMixin:
    """Advanced grid, snap, guides, construction, offset, split-sec & sequencer for FPP canvas."""

    def _init_fpp_precision_state(self) -> None:
        self._grid_spec: DraftingGridSpec = DraftingGridSpec(
            mode="rectangular", cols=self._grid_divisions, rows=self._grid_divisions  # type: ignore[attr-defined]
        )
        self._snap_settings: SnapSettings = SnapSettings(enabled=self._snap_enabled)  # type: ignore[attr-defined]
        self._ruler_guides: list[RulerGuide] = []
        self._constructions: list[ConstructionItem] = []
        self._numeric = NumericInputState()
        self._last_snap_result: SnapResult = SnapResult(point=(0.0, 0.0), kind="none")

        # Offset seam state
        self._offset_base_seg: tuple[Point, Point] | None = None
        self._offset_preview_in: float = 0.0
        self._offset_side: float = 1.0

        # Parallel shared-seam drag state in Edit Vertices mode
        self._seam_drag_seg: tuple[Point, Point] | None = None
        self._seam_drag_snapshot: tuple[list, int] | None = None
        self._seam_drag_changed: bool = False

        # Construction drag state
        self._cons_start: Point | None = None
        self._cons_is_circle: bool = False

        # Manual click-to-order sequencer state
        self._sequence_chosen_ids: list[int] = []

        # Reference photo Sobel edge-detection overlay
        self._ref_edge_detect_enabled: bool = False
        self._ref_edge_pixmap: QPixmap | None = None

    def set_grid_spec(self, spec: DraftingGridSpec) -> None:
        self._grid_spec = spec
        if spec.mode == "rectangular":
            self._grid_divisions = spec.cols  # type: ignore[attr-defined]
        self.rebuild()  # type: ignore[attr-defined]

    def set_snap_settings(self, settings: SnapSettings) -> None:
        self._snap_settings = settings
        self._snap_enabled = settings.enabled  # type: ignore[attr-defined]
        self.rebuild()  # type: ignore[attr-defined]

    def add_ruler_guide(self, guide: RulerGuide) -> None:
        self._ruler_guides.append(guide)
        self.rebuild()  # type: ignore[attr-defined]

    def clear_guides_and_constructions(self) -> None:
        self._ruler_guides.clear()
        self._constructions.clear()
        self.rebuild()  # type: ignore[attr-defined]

    def add_construction_item(self, kind: str, p1: Point, p2: Point) -> ConstructionItem:
        item = ConstructionItem(
            id=uuid.uuid4().hex[:8],
            kind="circle" if kind == "circle" else "line",
            p1=p1,
            p2=p2,
        )
        self._constructions.append(item)
        self.rebuild()  # type: ignore[attr-defined]
        return item

    def reset_sequence_order(self) -> None:
        self._sequence_chosen_ids.clear()
        self._update_interactive_overlay()  # type: ignore[attr-defined]

    def set_reference_edge_detect(self, enabled: bool) -> None:
        self._ref_edge_detect_enabled = bool(enabled)
        self._ref_edge_pixmap = None
        if enabled and self._ref_image_path:  # type: ignore[attr-defined]
            res = edge_detect_image_to_rgba(self._ref_image_path)  # type: ignore[attr-defined]
            if res is not None:
                ew, eh, buf = res
                qimg = QImage(buf, ew, eh, ew * 4, QImage.Format.Format_RGBA8888).copy()
                self._ref_edge_pixmap = QPixmap.fromImage(qimg)
        self.rebuild()  # type: ignore[attr-defined]

    def _fpp_all_vertices_and_segments(
        self,
    ) -> tuple[list[Point], list[tuple[Point, Point]]]:
        verts: list[Point] = []
        segs: list[tuple[Point, Point]] = []
        for p in self._state.pieces:  # type: ignore[attr-defined]
            pts = p.points
            n = len(pts)
            verts.extend(pts)
            for i in range(n):
                segs.append((pts[i], pts[(i + 1) % n]))
        return (verts, segs)

    def resolve_fpp_snap(
        self,
        pt: Point,
        *,
        anchor_pt: Point | None = None,
        shift_held: bool = False,
        alt_held: bool = False,
    ) -> SnapResult:
        verts, segs = self._fpp_all_vertices_and_segments()
        spec = (
            DraftingGridSpec(
                mode="rectangular",
                cols=max(2, self._grid_divisions),  # type: ignore[attr-defined]
                rows=max(2, self._grid_divisions),  # type: ignore[attr-defined]
            )
            if self._grid_spec.mode == "rectangular"
            else self._grid_spec
        )
        res = snap_drafting_point(
            pt,
            settings=self._snap_settings,
            grid_spec=spec,
            width_in=self._state.width_in,  # type: ignore[attr-defined]
            height_in=self._state.height_in,  # type: ignore[attr-defined]
            vertices=verts,
            segments=segs,
            guides=self._ruler_guides,
            constructions=self._constructions,
            anchor_pt=anchor_pt,
            force_angle_lock_deg=15.0 if shift_held else 0.0,
            suspend=alt_held,
        )
        if anchor_pt is not None and (
            self._numeric.length_in is not None
            or self._numeric.angle_deg is not None
            or (self._numeric.active and self._numeric.buffer)
        ):
            l_val, a_val = self._numeric.preview_values()
            num_pt = apply_numeric_length_angle(
                anchor_pt,
                res.point,
                length_in=l_val,
                angle_deg=a_val,
                width_in=self._state.width_in,  # type: ignore[attr-defined]
                height_in=self._state.height_in,  # type: ignore[attr-defined]
            )
            res = SnapResult(point=num_pt, kind="angle", alignment_lines=res.alignment_lines)
        self._last_snap_result = res
        return res

    def _paint_fpp_precision_scene_layers(self) -> None:
        rect = self._canvas_rect()  # type: ignore[attr-defined]
        if self._grid_spec.mode != "rectangular":
            paint_drafting_grid_items(
                self._scene,  # type: ignore[attr-defined]
                self._grid_spec,
                width_in=self._state.width_in,  # type: ignore[attr-defined]
                height_in=self._state.height_in,  # type: ignore[attr-defined]
                norm_to_scene=self._norm_to_scene,  # type: ignore[attr-defined]
                canvas_w=rect.width(),
                canvas_h=rect.height(),
                z_value=52.0,
                dark_mode=getattr(self, "_dark_mode", False),
            )
        paint_guides_and_constructions(
            self._scene,  # type: ignore[attr-defined]
            self._ruler_guides,
            self._constructions,
            norm_to_scene=self._norm_to_scene,  # type: ignore[attr-defined]
            canvas_w=rect.width(),
            canvas_h=rect.height(),
            width_in=self._state.width_in,  # type: ignore[attr-defined]
            height_in=self._state.height_in,  # type: ignore[attr-defined]
            z_value=58.0,
        )

    def _paint_fpp_precision_overlay(self) -> None:
        from gracie_blue.ui.fpp_designer.tools import FPPEditorTool

        # 1. ORDER_PIECES live green/red sewability feedback
        if self._tool == FPPEditorTool.ORDER_PIECES:  # type: ignore[attr-defined]
            valid_ids, blocked_ids = valid_next_sequence_pieces(
                self._state,  # type: ignore[attr-defined]
                self._active_section,  # type: ignore[attr-defined]
                self._sequence_chosen_ids,
            )
            chosen_set = set(self._sequence_chosen_ids)
            for pid, qpoly in self._piece_polys.items():  # type: ignore[attr-defined]
                if pid in chosen_set:
                    col = QColor(37, 99, 235, 95)
                    border = QColor("#1D4ED8")
                elif pid in valid_ids:
                    col = QColor(16, 185, 129, 85)
                    border = QColor("#059669")
                elif pid in blocked_ids:
                    col = QColor(239, 68, 68, 85)
                    border = QColor("#DC2626")
                else:
                    continue
                hi = QGraphicsPolygonItem(qpoly)
                hi.setBrush(QBrush(col))
                hi.setPen(QPen(border, 2.2))
                hi.setZValue(66.0)
                self._scene.addItem(hi)  # type: ignore[attr-defined]
                self._overlay_items.append(hi)  # type: ignore[attr-defined]
            return

        # 2. SPLIT_SECTION emerald seam highlight
        if self._tool == FPPEditorTool.SPLIT_SECTION and self._hover_seam is not None:  # type: ignore[attr-defined]
            _a, _b, (sa, sb) = self._hover_seam  # type: ignore[attr-defined]
            ln = QGraphicsLineItem(
                QLineF(self._norm_to_scene(sa), self._norm_to_scene(sb))  # type: ignore[attr-defined]
            )
            pen = QPen(QColor("#059669"), 4.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            ln.setPen(pen)
            ln.setZValue(72.0)
            self._scene.addItem(ln)  # type: ignore[attr-defined]
            self._overlay_items.append(ln)  # type: ignore[attr-defined]
            return

        # 3. OFFSET_SEAM preview
        if self._tool == FPPEditorTool.OFFSET_SEAM and self._hover_pt is not None:  # type: ignore[attr-defined]
            if self._offset_base_seg is not None:
                a, b = self._offset_base_seg
                dx_in = (b[0] - a[0]) * self._state.width_in  # type: ignore[attr-defined]
                dy_in = (b[1] - a[1]) * self._state.height_in  # type: ignore[attr-defined]
                ln_in = max(1e-5, math.hypot(dx_in, dy_in))
                nx, ny = -dy_in / ln_in, dx_in / ln_in
                off_signed = (
                    (self._hover_pt[0] - a[0]) * self._state.width_in * nx  # type: ignore[attr-defined]
                    + (self._hover_pt[1] - a[1]) * self._state.height_in * ny  # type: ignore[attr-defined]
                )
                l_val, _ = self._numeric.preview_values()
                dist = l_val if l_val is not None else abs(off_signed)
                self._offset_side = 1.0 if off_signed >= 0 else -1.0
                self._offset_preview_in = dist
                off_seg = parallel_offset_segment(
                    a,
                    b,
                    dist,
                    width_in=self._state.width_in,  # type: ignore[attr-defined]
                    height_in=self._state.height_in,  # type: ignore[attr-defined]
                    side=self._offset_side,
                )
                base_ln = QGraphicsLineItem(
                    QLineF(self._norm_to_scene(a), self._norm_to_scene(b))  # type: ignore[attr-defined]
                )
                base_ln.setPen(QPen(QColor("#0891B2"), 3.0))
                base_ln.setZValue(72.0)
                self._scene.addItem(base_ln)  # type: ignore[attr-defined]
                self._overlay_items.append(base_ln)  # type: ignore[attr-defined]
                if off_seg is not None:
                    prev_ln = QGraphicsLineItem(
                        QLineF(self._norm_to_scene(off_seg[0]), self._norm_to_scene(off_seg[1]))  # type: ignore[attr-defined]
                    )
                    prev_ln.setPen(QPen(QColor("#2563EB"), 2.4, Qt.PenStyle.DashLine))
                    prev_ln.setZValue(72.0)
                    self._scene.addItem(prev_ln)  # type: ignore[attr-defined]
                    self._overlay_items.append(prev_ln)  # type: ignore[attr-defined]
            elif self._hover_seam is not None:  # type: ignore[attr-defined]
                _, _, (sa, sb) = self._hover_seam  # type: ignore[attr-defined]
                ln = QGraphicsLineItem(
                    QLineF(self._norm_to_scene(sa), self._norm_to_scene(sb))  # type: ignore[attr-defined]
                )
                ln.setPen(QPen(QColor("#0891B2"), 3.2))
                ln.setZValue(72.0)
                self._scene.addItem(ln)  # type: ignore[attr-defined]
                self._overlay_items.append(ln)  # type: ignore[attr-defined]
            return

        # 4. CONSTRUCTION live preview
        if self._tool == FPPEditorTool.CONSTRUCTION and self._cons_start is not None:  # type: ignore[attr-defined]
            end_pt = self._last_snap_result.point
            pen = QPen(QColor("#06B6D4"), 2.0, Qt.PenStyle.DashDotLine)
            if self._cons_is_circle:
                rect = self._canvas_rect()  # type: ignore[attr-defined]
                cp = self._norm_to_scene(self._cons_start)  # type: ignore[attr-defined]
                r_in = math.hypot(
                    (end_pt[0] - self._cons_start[0]) * self._state.width_in,  # type: ignore[attr-defined]
                    (end_pt[1] - self._cons_start[1]) * self._state.height_in,  # type: ignore[attr-defined]
                )
                rx = (r_in / max(0.1, self._state.width_in)) * rect.width()  # type: ignore[attr-defined]
                ry = (r_in / max(0.1, self._state.height_in)) * rect.height()  # type: ignore[attr-defined]
                el = QGraphicsEllipseItem(QRectF(cp.x() - rx, cp.y() - ry, rx * 2.0, ry * 2.0))
                el.setPen(pen)
                el.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                el.setZValue(72.0)
                self._scene.addItem(el)  # type: ignore[attr-defined]
                self._overlay_items.append(el)  # type: ignore[attr-defined]
            else:
                ln = QGraphicsLineItem(
                    QLineF(self._norm_to_scene(self._cons_start), self._norm_to_scene(end_pt))  # type: ignore[attr-defined]
                )
                ln.setPen(pen)
                ln.setZValue(72.0)
                self._scene.addItem(ln)  # type: ignore[attr-defined]
                self._overlay_items.append(ln)  # type: ignore[attr-defined]

        # 5. Smart alignment guides + distinct snap glyph
        if self._tool in (FPPEditorTool.SPLIT_LINE, FPPEditorTool.CONSTRUCTION):  # type: ignore[attr-defined]
            for item in paint_snap_glyph_and_guides(
                self._scene,  # type: ignore[attr-defined]
                self._last_snap_result,
                norm_to_scene=self._norm_to_scene,  # type: ignore[attr-defined]
            ):
                self._overlay_items.append(item)  # type: ignore[attr-defined]

    def _commit_fpp_offset(self) -> bool:
        if self._offset_base_seg is None:
            return False
        l_val, _ = self._numeric.preview_values()
        dist = l_val if l_val is not None else self._offset_preview_in
        a, b = self._offset_base_seg
        side = self._offset_side
        self._offset_base_seg = None
        self._numeric.reset()
        if dist > 0.02 and offset_fpp_seam(
            self._state,  # type: ignore[attr-defined]
            a,
            b,
            dist,
            side=side,
            auto_extend=self._auto_extend,  # type: ignore[attr-defined]
        ):
            self.rebuild()  # type: ignore[attr-defined]
            self.state_changed.emit()  # type: ignore[attr-defined]
            return True
        self._update_interactive_overlay()  # type: ignore[attr-defined]
        return False

    def _find_fpp_seam_or_border_at(
        self, raw: Point, *, tolerance: float = 0.025
    ) -> tuple[int, int, tuple[Point, Point]] | None:
        hit = self._state.find_shared_seam_at_point(raw, tolerance=tolerance)  # type: ignore[attr-defined]
        if hit is not None:
            return hit
        # Also allow offsetting inward from any outer frame border edge
        borders = (
            ((0.0, 0.0), (1.0, 0.0)),
            ((1.0, 0.0), (1.0, 1.0)),
            ((1.0, 1.0), (0.0, 1.0)),
            ((0.0, 1.0), (0.0, 0.0)),
        )
        best: tuple[Point, Point] | None = None
        best_d = tolerance
        for a, b in borders:
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            t = max(0.0, min(1.0, ((raw[0] - a[0]) * dx + (raw[1] - a[1]) * dy) / l2))
            d = math.hypot(raw[0] - (a[0] + t * dx), raw[1] - (a[1] + t * dy))
            if d < best_d:
                best_d = d
                best = (a, b)
        if best is not None:
            return (-1, -1, best)
        return None

    def _emit_fpp_hud(self, pt: Point | None, *, anchor: Point | None = None) -> None:
        kind = self._last_snap_result.kind if pt is not None else "none"
        self.hud_updated.emit(pt, kind, anchor, self._numeric.format_hud())  # type: ignore[attr-defined]

    def _handle_fpp_precision_key(self, key: int, text: str, mods: Qt.KeyboardModifier) -> bool:
        from gracie_blue.ui.fpp_designer.tools import FPPEditorTool

        # Numeric type-while-dragging for SPLIT_LINE and OFFSET_SEAM
        if (
            self._tool == FPPEditorTool.SPLIT_LINE  # type: ignore[attr-defined]
            and self._drag_start is not None  # type: ignore[attr-defined]
        ) or (
            self._tool == FPPEditorTool.OFFSET_SEAM  # type: ignore[attr-defined]
            and self._offset_base_seg is not None
        ):
            res = self._numeric.handle_key(key, text)
            if res == "updated":
                if self._drag_start is not None and self._drag_current is not None:  # type: ignore[attr-defined]
                    l_val, a_val = self._numeric.preview_values()
                    self._drag_current = apply_numeric_length_angle(  # type: ignore[attr-defined]
                        self._drag_start,  # type: ignore[attr-defined]
                        self._drag_current,  # type: ignore[attr-defined]
                        length_in=l_val,
                        angle_deg=a_val,
                        width_in=self._state.width_in,  # type: ignore[attr-defined]
                        height_in=self._state.height_in,  # type: ignore[attr-defined]
                    )
                self._update_interactive_overlay()  # type: ignore[attr-defined]
                self._emit_fpp_hud(
                    self._drag_current or self._hover_pt,  # type: ignore[attr-defined]
                    anchor=self._drag_start,  # type: ignore[attr-defined]
                )
                return True
            if res == "commit":
                if self._tool == FPPEditorTool.OFFSET_SEAM:  # type: ignore[attr-defined]
                    self._commit_fpp_offset()
                elif self._drag_start is not None and self._drag_current is not None:  # type: ignore[attr-defined]
                    l_val, a_val = self._numeric.preview_values()
                    end_pt = apply_numeric_length_angle(
                        self._drag_start,  # type: ignore[attr-defined]
                        self._drag_current,  # type: ignore[attr-defined]
                        length_in=l_val,
                        angle_deg=a_val,
                        width_in=self._state.width_in,  # type: ignore[attr-defined]
                        height_in=self._state.height_in,  # type: ignore[attr-defined]
                    )
                    start_pt = self._drag_start  # type: ignore[attr-defined]
                    self._drag_start = None  # type: ignore[attr-defined]
                    self._drag_current = None  # type: ignore[attr-defined]
                    self._numeric.reset()
                    splits = self._state.add_split_line(  # type: ignore[attr-defined]
                        start_pt,
                        end_pt,
                        auto_extend=self._auto_extend,  # type: ignore[attr-defined]
                        symmetry=self._symmetry_mode,  # type: ignore[attr-defined]
                    )
                    self.rebuild()  # type: ignore[attr-defined]
                    if splits > 0:
                        self.state_changed.emit()  # type: ignore[attr-defined]
                return True
            if res == "cancel":
                self._drag_start = None  # type: ignore[attr-defined]
                self._drag_current = None  # type: ignore[attr-defined]
                self._offset_base_seg = None
                self._update_interactive_overlay()  # type: ignore[attr-defined]
                return True

        # ORDER_PIECES Enter commits chosen sequence
        if (
            self._tool == FPPEditorTool.ORDER_PIECES  # type: ignore[attr-defined]
            and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and self._sequence_chosen_ids
        ):
            self._commit_fpp_sequence_order()
            return True

        # Arrow-key micro-nudge in EDIT_VERTICES (1/16", Shift=1/4")
        if (
            self._tool == FPPEditorTool.EDIT_VERTICES  # type: ignore[attr-defined]
            and self._hover_vertex is not None  # type: ignore[attr-defined]
            and key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down)
        ):
            step_in = 0.25 if (mods & Qt.KeyboardModifier.ShiftModifier) else (1.0 / 16.0)
            dx = (-step_in if key == Qt.Key.Key_Left else step_in) if key in (
                Qt.Key.Key_Left, Qt.Key.Key_Right
            ) else 0.0
            dy = (-step_in if key == Qt.Key.Key_Up else step_in) if key in (
                Qt.Key.Key_Up, Qt.Key.Key_Down
            ) else 0.0
            cur = self._hover_vertex.point  # type: ignore[attr-defined]
            target = (
                max(0.0, min(1.0, cur[0] + dx / max(0.1, self._state.width_in))),  # type: ignore[attr-defined]
                max(0.0, min(1.0, cur[1] + dy / max(0.1, self._state.height_in))),  # type: ignore[attr-defined]
            )
            moved = self._state.move_shared_vertex(cur, target, record_undo=True)  # type: ignore[attr-defined]
            if moved is not None:
                for v in self._state.editable_vertices():  # type: ignore[attr-defined]
                    if math.hypot(v.point[0] - moved[0], v.point[1] - moved[1]) <= 1e-3:
                        self._hover_vertex = v  # type: ignore[attr-defined]
                        break
                self.rebuild()  # type: ignore[attr-defined]
                self.state_changed.emit()  # type: ignore[attr-defined]
            return True
        return False

    def _commit_fpp_sequence_order(self) -> bool:
        if not self._sequence_chosen_ids:
            return False
        ordered = list(self._sequence_chosen_ids)
        self._sequence_chosen_ids.clear()
        if apply_manual_sequence_order(self._state, self._active_section, ordered):  # type: ignore[attr-defined]
            self.rebuild()  # type: ignore[attr-defined]
            self.state_changed.emit()  # type: ignore[attr-defined]
            return True
        self._update_interactive_overlay()  # type: ignore[attr-defined]
        return False

    def _handle_fpp_precision_press(
        self, raw: Point, mods: Qt.KeyboardModifier
    ) -> bool:
        from gracie_blue.ui.fpp_designer.tools import FPPEditorTool

        if self._tool == FPPEditorTool.OFFSET_SEAM:  # type: ignore[attr-defined]
            tol = 0.028 / max(0.5, self._zoom_factor)  # type: ignore[attr-defined]
            hit = self._find_fpp_seam_or_border_at(raw, tolerance=tol)
            if hit is not None:
                self._offset_base_seg = hit[2]
                self._offset_preview_in = 0.0
                self._hover_pt = raw
                self._numeric.reset()
                self._update_interactive_overlay()  # type: ignore[attr-defined]
            return True

        if self._tool == FPPEditorTool.SPLIT_SECTION:  # type: ignore[attr-defined]
            tol = 0.028 / max(0.5, self._zoom_factor)  # type: ignore[attr-defined]
            hit = self._state.find_shared_seam_at_point(raw, tolerance=tol)  # type: ignore[attr-defined]
            if hit is not None:
                _a, _b, (sa, sb) = hit
                if partition_section_by_seam(self._state, sa, sb) is not None:  # type: ignore[attr-defined]
                    self._hover_seam = None  # type: ignore[attr-defined]
                    self.rebuild()  # type: ignore[attr-defined]
                    self.state_changed.emit()  # type: ignore[attr-defined]
            return True

        if self._tool == FPPEditorTool.ORDER_PIECES:  # type: ignore[attr-defined]
            hit = self._state.piece_at_point(raw)  # type: ignore[attr-defined]
            if hit is None or hit.section_label != self._active_section:  # type: ignore[attr-defined]
                return True
            if hit.piece_id in self._sequence_chosen_ids:
                return True
            valid_ids, _blocked = valid_next_sequence_pieces(
                self._state,  # type: ignore[attr-defined]
                self._active_section,  # type: ignore[attr-defined]
                self._sequence_chosen_ids,
            )
            if hit.piece_id in valid_ids:
                self._sequence_chosen_ids.append(hit.piece_id)
                sec_total = len(self._state.pieces_in_section(self._active_section))  # type: ignore[attr-defined]
                if len(self._sequence_chosen_ids) >= sec_total:
                    self._commit_fpp_sequence_order()
                else:
                    self._update_interactive_overlay()  # type: ignore[attr-defined]
            return True

        if self._tool == FPPEditorTool.CONSTRUCTION:  # type: ignore[attr-defined]
            snap = self.resolve_fpp_snap(
                raw,
                alt_held=bool(mods & Qt.KeyboardModifier.AltModifier),
            )
            self._cons_start = snap.point
            self._cons_is_circle = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            self._hover_pt = snap.point  # type: ignore[attr-defined]
            self._update_interactive_overlay()  # type: ignore[attr-defined]
            return True

        return False

    def _handle_fpp_precision_move(
        self, raw: Point, mods: Qt.KeyboardModifier
    ) -> bool:
        from gracie_blue.ui.fpp_designer.tools import FPPEditorTool

        if self._tool == FPPEditorTool.OFFSET_SEAM:  # type: ignore[attr-defined]
            self._hover_pt = raw  # type: ignore[attr-defined]
            if self._offset_base_seg is None:
                tol = 0.028 / max(0.5, self._zoom_factor)  # type: ignore[attr-defined]
                self._hover_seam = self._find_fpp_seam_or_border_at(raw, tolerance=tol)  # type: ignore[attr-defined]
            self._update_interactive_overlay()  # type: ignore[attr-defined]
            self._emit_fpp_hud(raw)
            return True

        if self._tool == FPPEditorTool.SPLIT_SECTION:  # type: ignore[attr-defined]
            tol = 0.028 / max(0.5, self._zoom_factor)  # type: ignore[attr-defined]
            new_seam = self._state.find_shared_seam_at_point(raw, tolerance=tol)  # type: ignore[attr-defined]
            if new_seam != self._hover_seam:  # type: ignore[attr-defined]
                self._hover_seam = new_seam  # type: ignore[attr-defined]
                self._update_interactive_overlay()  # type: ignore[attr-defined]
            self._emit_fpp_hud(raw)
            return True

        if self._tool == FPPEditorTool.ORDER_PIECES:  # type: ignore[attr-defined]
            self._emit_fpp_hud(raw)
            return True

        if self._tool == FPPEditorTool.CONSTRUCTION:  # type: ignore[attr-defined]
            snap = self.resolve_fpp_snap(
                raw,
                anchor_pt=self._cons_start,
                shift_held=False,
                alt_held=bool(mods & Qt.KeyboardModifier.AltModifier),
            )
            if self._cons_start is not None:
                self._cons_is_circle = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            self._hover_pt = snap.point  # type: ignore[attr-defined]
            self._update_interactive_overlay()  # type: ignore[attr-defined]
            self._emit_fpp_hud(snap.point, anchor=self._cons_start)
            return True

        return False

    def _handle_fpp_precision_release(self) -> bool:
        from gracie_blue.ui.fpp_designer.tools import FPPEditorTool

        if self._tool == FPPEditorTool.OFFSET_SEAM and self._offset_base_seg is not None:  # type: ignore[attr-defined]
            self._commit_fpp_offset()
            return True

        if self._tool == FPPEditorTool.CONSTRUCTION and self._cons_start is not None:  # type: ignore[attr-defined]
            p1 = self._cons_start
            p2 = self._last_snap_result.point
            is_circ = self._cons_is_circle
            self._cons_start = None
            self._cons_is_circle = False
            if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) > 1e-3:
                self.add_construction_item("circle" if is_circ else "line", p1, p2)
            else:
                self._update_interactive_overlay()  # type: ignore[attr-defined]
            return True

        if self._seam_drag_seg is not None:
            changed = self._seam_drag_changed
            snap = self._seam_drag_snapshot
            self._seam_drag_seg = None
            self._seam_drag_snapshot = None
            self._seam_drag_changed = False
            if changed and snap is not None:
                self._state.push_manual_undo_snapshot(snap)  # type: ignore[attr-defined]
                self.rebuild()  # type: ignore[attr-defined]
                self.state_changed.emit()  # type: ignore[attr-defined]
            return True

        return False

    def _try_move_seam_parallel(self, raw: Point) -> bool:
        if self._seam_drag_seg is None:
            return False
        sa, sb = self._seam_drag_seg
        if move_shared_seam_parallel(self._state, sa, sb, raw, record_undo=False):  # type: ignore[attr-defined]
            # Keep dragged seam reference translated to target
            dx, dy = sb[0] - sa[0], sb[1] - sa[1]
            ln = max(1e-8, math.hypot(dx, dy))
            nx, ny = -dy / ln, dx / ln
            shift = (raw[0] - sa[0]) * nx + (raw[1] - sa[1]) * ny
            self._seam_drag_seg = (
                (sa[0] + nx * shift, sa[1] + ny * shift),
                (sb[0] + nx * shift, sb[1] + ny * shift),
            )
            self._seam_drag_changed = True
            self.rebuild()  # type: ignore[attr-defined]
            self.state_changed.emit()  # type: ignore[attr-defined]
        return True

    def _try_slide_vertex_ctrl(self, cur: Point, target: Point) -> Point | None:
        return slide_vertex_along_host_edge(self._state, cur, target, record_undo=False)  # type: ignore[attr-defined]
