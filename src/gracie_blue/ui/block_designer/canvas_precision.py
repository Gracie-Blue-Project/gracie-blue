"""Precision drafting state, overlays & interactions mixed into BlockEditorCanvas."""

from __future__ import annotations

import math
import uuid
from dataclasses import replace

from PySide6.QtCore import QLineF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPen, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsLineItem,
    QGraphicsPolygonItem,
)

from gracie_blue.geometry.block_builder.precision import (
    block_sewability_warnings,
    collect_block_vertices,
    find_block_seam_near,
    find_block_vertex_near,
    move_block_vertex,
    offset_block_seam,
)
from gracie_blue.geometry.block_builder.primitives import Segment
from gracie_blue.geometry.drafting_grid import (
    ConstructionItem,
    DraftingGridSpec,
    RulerGuide,
    SnapResult,
    SnapSettings,
    apply_numeric_length_angle,
    parallel_offset_segment,
    snap_drafting_point,
)
from gracie_blue.models import Point
from gracie_blue.ui.designer_common.precision_controls import (
    NumericInputState,
    paint_drafting_grid_items,
    paint_guides_and_constructions,
    paint_snap_glyph_and_guides,
)


class BlockCanvasPrecisionMixin:
    """Advanced grid, snap, guides, construction, vertex edit, offset & sew-check support."""

    def _init_precision_state(self) -> None:
        self.grid_spec: DraftingGridSpec = DraftingGridSpec(
            mode="rectangular",
            cols=self._state.grid_cols,  # type: ignore[attr-defined]
            rows=self._state.grid_rows,  # type: ignore[attr-defined]
        )
        self.snap_settings: SnapSettings = SnapSettings()
        self.block_width_in: float = 12.0
        self.block_height_in: float = 12.0
        self.ruler_guides: list[RulerGuide] = []
        self.constructions: list[ConstructionItem] = []
        self.auto_extend: bool = False
        self.show_sewability_overlay: bool = False
        self._numeric = NumericInputState()
        self._last_snap_result: SnapResult = SnapResult(point=(0.0, 0.0), kind="none")

        # Vertex edit state
        self._selected_vertex: Point | None = None
        self._dragging_vertex: bool = False
        self._vertex_pre_snapshot: object | None = None

        # Offset seam drag state
        self._offset_base_seg: Segment | None = None
        self._offset_preview_in: float = 0.0
        self._offset_side: float = 1.0

        # Construction drag state
        self._cons_start: Point | None = None
        self._cons_is_circle: bool = False

        # Stamp span drag state
        self._stamp_start_cell: tuple[int, int] | None = None
        self._stamp_end_cell: tuple[int, int] | None = None

    def set_grid_spec(self, spec: DraftingGridSpec) -> None:
        self.grid_spec = replace(
            spec,
            cols=self._state.grid_cols,  # type: ignore[attr-defined]
            rows=self._state.grid_rows,  # type: ignore[attr-defined]
            half_step=self.half_step_snap,  # type: ignore[attr-defined]
        )
        self.rebuild_scene()  # type: ignore[attr-defined]

    def set_snap_settings(self, settings: SnapSettings) -> None:
        self.snap_settings = settings
        self.rebuild_scene()  # type: ignore[attr-defined]

    def set_block_dimensions_in(self, width_in: float, height_in: float) -> None:
        self.block_width_in = max(1.0, float(width_in))
        self.block_height_in = max(1.0, float(height_in))
        if self.grid_spec.mode in ("inch", "octagonal", "polar", "isometric"):
            self.rebuild_scene()  # type: ignore[attr-defined]

    def set_auto_extend(self, enabled: bool) -> None:
        self.auto_extend = bool(enabled)

    def set_sewability_overlay(self, enabled: bool) -> None:
        self.show_sewability_overlay = bool(enabled)
        self.rebuild_scene()  # type: ignore[attr-defined]

    def add_ruler_guide(self, guide: RulerGuide) -> None:
        self.ruler_guides.append(guide)
        self.rebuild_scene()  # type: ignore[attr-defined]

    def clear_guides_and_constructions(self) -> None:
        self.ruler_guides.clear()
        self.constructions.clear()
        self.rebuild_scene()  # type: ignore[attr-defined]

    def add_construction_item(
        self, kind: str, p1: Point, p2: Point
    ) -> ConstructionItem:
        item = ConstructionItem(
            id=uuid.uuid4().hex[:8],
            kind="circle" if kind == "circle" else "line",
            p1=p1,
            p2=p2,
        )
        self.constructions.append(item)
        self.rebuild_scene()  # type: ignore[attr-defined]
        return item

    def resolve_snap(
        self,
        pt: Point,
        *,
        anchor_pt: Point | None = None,
        shift_held: bool = False,
        alt_held: bool = False,
    ) -> SnapResult:
        """Snap ``pt`` using active DraftingGridSpec, SnapSettings, guides & constructions."""
        spec = replace(
            self.grid_spec,
            cols=self._state.grid_cols,  # type: ignore[attr-defined]
            rows=self._state.grid_rows,  # type: ignore[attr-defined]
            half_step=self.half_step_snap,  # type: ignore[attr-defined]
        )
        effective_settings = (
            replace(self.snap_settings, enabled=False)
            if self.freehand_mode  # type: ignore[attr-defined]
            else self.snap_settings
        )
        res = snap_drafting_point(
            pt,
            settings=effective_settings,
            grid_spec=spec,
            width_in=self.block_width_in,
            height_in=self.block_height_in,
            geometry_family=self._state.geometry_family,  # type: ignore[attr-defined]
            vertices=collect_block_vertices(self._state),  # type: ignore[attr-defined]
            segments=self._state.segments,  # type: ignore[attr-defined]
            guides=self.ruler_guides,
            constructions=self.constructions,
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
                width_in=self.block_width_in,
                height_in=self.block_height_in,
            )
            res = SnapResult(point=num_pt, kind="angle", alignment_lines=res.alignment_lines)
        self._last_snap_result = res
        return res

    def _paint_precision_scene_layers(self) -> None:
        spec = replace(
            self.grid_spec,
            cols=self._state.grid_cols,  # type: ignore[attr-defined]
            rows=self._state.grid_rows,  # type: ignore[attr-defined]
            half_step=self.half_step_snap,  # type: ignore[attr-defined]
        )
        paint_drafting_grid_items(
            self._scene,  # type: ignore[attr-defined]
            spec,
            width_in=self.block_width_in,
            height_in=self.block_height_in,
            norm_to_scene=self._norm_to_scene,  # type: ignore[attr-defined]
            canvas_w=self.canvas_width,  # type: ignore[attr-defined]
            canvas_h=self.canvas_height,  # type: ignore[attr-defined]
            geometry_family=self._state.geometry_family,  # type: ignore[attr-defined]
            z_value=5.2,
            dark_mode=getattr(self, "_dark_mode", False),
        )
        paint_guides_and_constructions(
            self._scene,  # type: ignore[attr-defined]
            self.ruler_guides,
            self.constructions,
            norm_to_scene=self._norm_to_scene,  # type: ignore[attr-defined]
            canvas_w=self.canvas_width,  # type: ignore[attr-defined]
            canvas_h=self.canvas_height,  # type: ignore[attr-defined]
            width_in=self.block_width_in,
            height_in=self.block_height_in,
        )
        if self.show_sewability_overlay:
            warns = block_sewability_warnings(
                self._state,  # type: ignore[attr-defined]
                width_in=self.block_width_in,
                height_in=self.block_height_in,
            )
            warn_ids = {w.patch_index for w in warns}
            for patch in self._state.patches:  # type: ignore[attr-defined]
                if patch.patch_index in warn_ids:
                    poly = QPolygonF(
                        [self._norm_to_scene(pt) for pt in patch.points]  # type: ignore[attr-defined]
                    )
                    ov = QGraphicsPolygonItem(poly)
                    ov.setBrush(QBrush(QColor(239, 68, 68, 95)))
                    ov.setPen(QPen(QColor("#DC2626"), 2.0, Qt.PenStyle.DashLine))
                    ov.setZValue(15.0)
                    self._scene.addItem(ov)  # type: ignore[attr-defined]

    def _paint_precision_tool_preview(self, norm_pt: Point, snap: SnapResult) -> None:
        from gracie_blue.ui.block_designer.tools import BlockEditorTool

        if self.tool == BlockEditorTool.EDIT_VERTICES:  # type: ignore[attr-defined]
            for v in collect_block_vertices(self._state):  # type: ignore[attr-defined]
                sp = self._norm_to_scene(v)  # type: ignore[attr-defined]
                is_sel = (
                    self._selected_vertex is not None
                    and math.hypot(v[0] - self._selected_vertex[0], v[1] - self._selected_vertex[1])
                    < 1e-3
                )
                r = 6.0 if is_sel else 4.5
                dot = QGraphicsEllipseItem(sp.x() - r, sp.y() - r, r * 2.0, r * 2.0)
                dot.setPen(QPen(QColor("#DC2626" if is_sel else "#2563EB"), 1.8))
                dot.setBrush(QBrush(QColor("#FECACA" if is_sel else "#DBEAFE")))
                dot.setZValue(30.0)
                self._scene.addItem(dot)  # type: ignore[attr-defined]
                self._preview_items.append(dot)  # type: ignore[attr-defined]
            return

        if self.tool == BlockEditorTool.OFFSET_SEAM:  # type: ignore[attr-defined]
            if self._offset_base_seg is not None:
                a, b = self._offset_base_seg
                dx_in = (b[0] - a[0]) * self.block_width_in
                dy_in = (b[1] - a[1]) * self.block_height_in
                ln_in = max(1e-5, math.hypot(dx_in, dy_in))
                nx, ny = -dy_in / ln_in, dx_in / ln_in
                off_signed = (
                    (norm_pt[0] - a[0]) * self.block_width_in * nx
                    + (norm_pt[1] - a[1]) * self.block_height_in * ny
                )
                l_val, _ = self._numeric.preview_values()
                dist_in = l_val if l_val is not None else abs(off_signed)
                self._offset_side = 1.0 if off_signed >= 0 else -1.0
                self._offset_preview_in = dist_in
                off_seg = parallel_offset_segment(
                    a,
                    b,
                    dist_in,
                    width_in=self.block_width_in,
                    height_in=self.block_height_in,
                    side=self._offset_side,
                )
                self._add_preview_segments(
                    [self._offset_base_seg], color_hex="#0891B2", width=2.8
                )  # type: ignore[attr-defined]
                if off_seg is not None:
                    self._add_preview_segments(
                        [off_seg], color_hex="#2563EB", width=2.4, dashed=True
                    )  # type: ignore[attr-defined]
            else:
                seg = find_block_seam_near(self._state, norm_pt)  # type: ignore[attr-defined]
                if seg is not None:
                    self._add_preview_segments([seg], color_hex="#0891B2", width=3.0)  # type: ignore[attr-defined]
            return

        if self.tool == BlockEditorTool.CONSTRUCTION and self._cons_start is not None:  # type: ignore[attr-defined]
            pen = QPen(QColor("#06B6D4"), 2.0, Qt.PenStyle.DashDotLine)
            if self._cons_is_circle:
                cp = self._norm_to_scene(self._cons_start)  # type: ignore[attr-defined]
                r_in = math.hypot(
                    (snap.point[0] - self._cons_start[0]) * self.block_width_in,
                    (snap.point[1] - self._cons_start[1]) * self.block_height_in,
                )
                rx = (r_in / max(0.1, self.block_width_in)) * self.canvas_width  # type: ignore[attr-defined]
                ry = (r_in / max(0.1, self.block_height_in)) * self.canvas_height  # type: ignore[attr-defined]
                el = QGraphicsEllipseItem(QRectF(cp.x() - rx, cp.y() - ry, rx * 2.0, ry * 2.0))
                el.setPen(pen)
                el.setBrush(QBrush(Qt.BrushStyle.NoBrush))
                el.setZValue(26.0)
                self._scene.addItem(el)  # type: ignore[attr-defined]
                self._preview_items.append(el)  # type: ignore[attr-defined]
            else:
                ln = QGraphicsLineItem(
                    QLineF(self._norm_to_scene(self._cons_start), self._norm_to_scene(snap.point))  # type: ignore[attr-defined]
                )
                ln.setPen(pen)
                ln.setZValue(26.0)
                self._scene.addItem(ln)  # type: ignore[attr-defined]
                self._preview_items.append(ln)  # type: ignore[attr-defined]

        # Draw distinct snap glyph & smart alignment guides
        for item in paint_snap_glyph_and_guides(
            self._scene,  # type: ignore[attr-defined]
            snap,
            norm_to_scene=self._norm_to_scene,  # type: ignore[attr-defined]
        ):
            self._preview_items.append(item)  # type: ignore[attr-defined]

    def _commit_offset_preview(self) -> bool:
        if self._offset_base_seg is None:
            return False
        l_val, _ = self._numeric.preview_values()
        dist = l_val if l_val is not None else self._offset_preview_in
        a, b = self._offset_base_seg
        side = self._offset_side
        self._offset_base_seg = None
        self._numeric.reset()
        self._clear_preview_items()  # type: ignore[attr-defined]
        if dist > 0.02 and offset_block_seam(
            self._state,  # type: ignore[attr-defined]
            a,
            b,
            dist,
            block_width_in=self.block_width_in,
            block_height_in=self.block_height_in,
            side=side,
        ):
            self.rebuild_scene()  # type: ignore[attr-defined]
            self.state_changed.emit()  # type: ignore[attr-defined]
            return True
        return False

    def _nudge_selected_vertex(self, dx_in: float, dy_in: float) -> bool:
        if self._selected_vertex is None:
            return False
        target = (
            self._selected_vertex[0] + dx_in / max(0.1, self.block_width_in),
            self._selected_vertex[1] + dy_in / max(0.1, self.block_height_in),
        )
        moved = move_block_vertex(self._state, self._selected_vertex, target)  # type: ignore[attr-defined]
        if moved is not None:
            self._selected_vertex = moved
            self.rebuild_scene()  # type: ignore[attr-defined]
            self.state_changed.emit()  # type: ignore[attr-defined]
            return True
        return False

    def _find_vertex_for_edit(self, norm_pt: Point) -> Point | None:
        return find_block_vertex_near(self._state, norm_pt)  # type: ignore[attr-defined]
