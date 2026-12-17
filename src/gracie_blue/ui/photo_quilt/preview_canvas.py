"""Textured studio preview canvas with seams, grayscale check, split wipe, and hit-testing."""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QWidget

from gracie_blue.geometry.block_builder import point_in_polygon
from gracie_blue.geometry.fpp import convex_hull_polygon
from gracie_blue.geometry.grid import create_grid_geometry, map_patch_to_cell
from gracie_blue.models import Fabric, GridLayer, Point, RectBounds
from gracie_blue.operations.photo_quilt import PhotoFPPResult, PhotoMosaicResult
from gracie_blue.ui.photo_quilt.crop_canvas import _pil_to_qpixmap
from gracie_blue.ui.textures import build_fabric_brush
from gracie_blue.ui.theme import StudioPalette, resolve_parent_palette


@dataclass(frozen=True)
class _PreviewPolygon:
    region_key: str
    norm_points: list[Point]
    fabric: Fabric | None
    label: str


class PhotoResultPreviewCanvas(QWidget):
    """Textured QPainter preview for Photo-to-Quilt and Photo-to-FPP results."""

    region_clicked = Signal(str, str, str)  # region_key, fabric_name, label
    region_hovered = Signal(str)  # status summary

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(240, 260)
        self.setMouseTracking(True)
        self._palette: StudioPalette = resolve_parent_palette(parent)
        self._polygons: list[_PreviewPolygon] = []
        self._section_hulls: list[list[Point]] = []
        self._doc_width_in: float = 24.0
        self._doc_height_in: float = 24.0

        self._prepared_photo: Image.Image | None = None
        self._photo_pix_color: QPixmap | None = None
        self._photo_pix_gray: QPixmap | None = None

        self._show_seams: bool = True
        self._grayscale: bool = False
        self._split_wipe: bool = False
        self._wipe_pos: float = 0.5
        self._photo_overlay_opacity: float = 0.0
        self._highlighted_fabric: str | None = None
        self._hovered_region_key: str | None = None

        self._draw_rect = QRectF()
        self._dragging_wipe: bool = False

    def set_studio_palette(self, pal: StudioPalette) -> None:
        self._palette = pal
        self.update()

    def clear_result(self) -> None:
        self._polygons.clear()
        self._section_hulls.clear()
        self._prepared_photo = None
        self._photo_pix_color = None
        self._photo_pix_gray = None
        self.update()

    def _set_prepared_photo(self, photo: Image.Image | None) -> None:
        self._prepared_photo = photo
        if photo is None:
            self._photo_pix_color = None
            self._photo_pix_gray = None
            return
        thumb = photo.copy()
        thumb.thumbnail((720, 720), Image.Resampling.BILINEAR)
        self._photo_pix_color = _pil_to_qpixmap(thumb)
        self._photo_pix_gray = _pil_to_qpixmap(thumb.convert("L").convert("RGB"))

    def set_mosaic_result(self, result: PhotoMosaicResult) -> None:
        self._polygons.clear()
        self._section_hulls.clear()
        doc = result.document
        self._doc_width_in = max(0.1, float(doc.width_in))
        self._doc_height_in = max(0.1, float(doc.height_in))
        self._set_prepared_photo(result.prepared_photo)

        if doc.layers and isinstance(doc.layers[0], GridLayer):
            layer = doc.layers[0]
            if layer.grid_spec.grid_type == "modular":
                for fb in layer.modular_blocks:
                    pts_norm = [
                        (pt[0] / self._doc_width_in, pt[1] / self._doc_height_in)
                        for pt in fb.cell_polygon()
                    ]
                    fab = doc.fabrics.get(fb.slot_fabrics.get(1) or "")
                    self._polygons.append(
                        _PreviewPolygon(
                            region_key=fb.id,
                            norm_points=pts_norm,
                            fabric=fab,
                            label=f'Brick ({fb.width_in:g}"×{fb.height_in:g}")',
                        )
                    )
            else:
                bounds = RectBounds(0.0, 0.0, self._doc_width_in, self._doc_height_in)
                geom = create_grid_geometry(layer.grid_spec, canvas_bounds=bounds)
                clip_poly = geom.clip_polygon() if hasattr(geom, "clip_polygon") else None
                for cell_key, placement in layer.cells.items():
                    blk = doc.blocks.get(placement.block_key)
                    if blk is None:
                        continue
                    cell_poly = geom.cell_polygon(cell_key)
                    if layer.grid_spec.grid_type == "hex":
                        fab_key = placement.slot_fabrics.get(1)
                        fab = doc.fabrics.get(fab_key or "")
                        pts_norm = [
                            (pt[0] / self._doc_width_in, pt[1] / self._doc_height_in)
                            for pt in cell_poly
                        ]
                        self._polygons.append(
                            _PreviewPolygon(
                                region_key=cell_key,
                                norm_points=pts_norm,
                                fabric=fab,
                                label=f"Hex {cell_key}",
                            )
                        )
                        continue
                    multi = len(blk.patches) > 1
                    for patch in blk.patches:
                        mapped = map_patch_to_cell(
                            patch.points,
                            cell_poly,
                            rotation_deg=placement.rotation_deg,
                            flip_h=placement.flip_h,
                            flip_v=placement.flip_v,
                            clip_polygon=clip_poly,
                        )
                        if len(mapped) < 3:
                            continue
                        fab_key = placement.patch_overrides.get(
                            patch.patch_index, placement.slot_fabrics.get(patch.color_slot)
                        )
                        fab = doc.fabrics.get(fab_key or "")
                        rkey = f"{cell_key}:{patch.color_slot}" if multi else cell_key
                        lbl = (
                            f"Cell {cell_key} · Patch {patch.color_slot}"
                            if multi
                            else f"Cell {cell_key}"
                        )
                        pts_norm = [
                            (pt[0] / self._doc_width_in, pt[1] / self._doc_height_in)
                            for pt in mapped
                        ]
                        self._polygons.append(
                            _PreviewPolygon(
                                region_key=rkey,
                                norm_points=pts_norm,
                                fabric=fab,
                                label=lbl,
                            )
                        )
        self.update()

    def set_fpp_result(self, result: PhotoFPPResult) -> None:
        self._polygons.clear()
        self._section_hulls.clear()
        pat = result.pattern
        self._doc_width_in = max(0.1, float(pat.width_in))
        self._doc_height_in = max(0.1, float(pat.height_in))
        self._set_prepared_photo(result.prepared_photo)

        fab_map = {f.name: f for f in result.selected_fabrics}
        for sec in pat.sections:
            sec_pts: list[Point] = []
            for piece in sec.pieces:
                sec_pts.extend(piece.points)
                fab = fab_map.get(piece.fabric_id or "")
                self._polygons.append(
                    _PreviewPolygon(
                        region_key=f"{sec.label}:{piece.piece_number}",
                        norm_points=list(piece.points),
                        fabric=fab,
                        label=f"Section {sec.label} · Piece {piece.piece_number}",
                    )
                )
            hull = convex_hull_polygon(sec_pts)
            if len(hull) >= 3:
                self._section_hulls.append(hull)
        self.update()

    def show_seams(self) -> bool:
        return self._show_seams

    def set_show_seams(self, enabled: bool) -> None:
        self._show_seams = bool(enabled)
        self.update()

    def is_grayscale(self) -> bool:
        return self._grayscale

    def set_grayscale(self, enabled: bool) -> None:
        self._grayscale = bool(enabled)
        self.update()

    def split_wipe_enabled(self) -> bool:
        return self._split_wipe

    def set_split_wipe(self, enabled: bool) -> None:
        self._split_wipe = bool(enabled)
        self.update()

    def wipe_position(self) -> float:
        return self._wipe_pos

    def set_wipe_position(self, pos: float) -> None:
        self._wipe_pos = max(0.05, min(0.95, float(pos)))
        self.update()

    def photo_overlay_opacity(self) -> float:
        return self._photo_overlay_opacity

    def set_photo_overlay_opacity(self, opacity: float) -> None:
        self._photo_overlay_opacity = max(0.0, min(1.0, float(opacity)))
        self.update()

    def highlighted_fabric(self) -> str | None:
        return self._highlighted_fabric

    def set_highlighted_fabric(self, fabric_name: str | None) -> None:
        self._highlighted_fabric = fabric_name
        self.update()

    def polygon_count(self) -> int:
        return len(self._polygons)

    def _compute_draw_rect(self) -> QRectF:
        margin = 10.0
        avail_w = max(10.0, self.width() - 2 * margin)
        avail_h = max(10.0, self.height() - 2 * margin)
        aspect = self._doc_width_in / max(0.1, self._doc_height_in)
        if avail_w / max(1.0, avail_h) >= aspect:
            dh = avail_h
            dw = dh * aspect
        else:
            dw = avail_w
            dh = dw / max(0.05, aspect)
        dx = (self.width() - dw) * 0.5
        dy = (self.height() - dh) * 0.5
        return QRectF(dx, dy, dw, dh)

    def hit_test_region_norm(self, u: float, v: float) -> tuple[str, str, str] | None:
        for poly in reversed(self._polygons):
            if point_in_polygon((u, v), poly.norm_points):
                fname = poly.fabric.name if poly.fabric is not None else ""
                return (poly.region_key, fname, poly.label)
        return None

    def _widget_to_norm(self, pos: QPointF) -> tuple[float, float] | None:
        if self._draw_rect.width() <= 1e-6 or self._draw_rect.height() <= 1e-6:
            return None
        if not self._draw_rect.contains(pos):
            return None
        u = (pos.x() - self._draw_rect.left()) / self._draw_rect.width()
        v = (pos.y() - self._draw_rect.top()) / self._draw_rect.height()
        return (u, v)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(self._palette.canvas_surround))

        if not self._polygons:
            painter.setPen(QColor(self._palette.text_secondary))
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter, "Preview will appear here"
            )
            return

        dr = self._compute_draw_rect()
        self._draw_rect = dr
        upi = dr.width() / max(0.1, self._doc_width_in)
        ox = dr.left()
        oy = dr.top()

        # Subtle quilt backing shadow
        painter.fillRect(dr.adjusted(3, 4, 3, 4), QColor(0, 0, 0, 35))
        painter.fillRect(dr, QColor("#FFFFFF"))

        seam_pen = (
            QPen(QColor(45, 52, 64, 145), 0.9)
            if self._show_seams
            else QPen(Qt.PenStyle.NoPen)
        )
        gold_pen = QPen(QColor(self._palette.gold_highlight), 2.0)

        brush_cache: dict[tuple[str, bool], QBrush] = {}

        def _brush_for(fab: Fabric | None) -> QBrush:
            key = (fab.name if fab is not None else "", self._grayscale)
            cached = brush_cache.get(key)
            if cached is not None:
                return cached
            b = build_fabric_brush(
                fab,
                units_per_inch=upi,
                offset_x=ox,
                offset_y=oy,
                grayscale=self._grayscale,
            )
            brush_cache[key] = b
            return b

        for poly in self._polygons:
            qpoly = QPolygonF(
                [
                    QPointF(ox + pt[0] * dr.width(), oy + pt[1] * dr.height())
                    for pt in poly.norm_points
                ]
            )
            painter.setBrush(_brush_for(poly.fabric))
            fname = poly.fabric.name if poly.fabric is not None else ""
            is_hi = self._highlighted_fabric is not None and fname == self._highlighted_fabric
            is_hov = self._hovered_region_key == poly.region_key
            if is_hi or is_hov:
                painter.setPen(gold_pen)
            else:
                painter.setPen(seam_pen)
            painter.drawPolygon(qpoly)

            if self._highlighted_fabric is not None and not is_hi:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(15, 23, 42, 68))
                painter.drawPolygon(qpoly)

        # FPP section hulls
        if self._section_hulls:
            sec_colors = (
                QColor(37, 99, 235),
                QColor(5, 150, 105),
                QColor(217, 119, 6),
                QColor(124, 58, 237),
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for s_idx, hull in enumerate(self._section_hulls):
                qhull = QPolygonF(
                    [QPointF(ox + pt[0] * dr.width(), oy + pt[1] * dr.height()) for pt in hull]
                )
                painter.setPen(QPen(sec_colors[s_idx % len(sec_colors)], 2.0))
                painter.drawPolygon(qhull)

        photo_pix = self._photo_pix_gray if self._grayscale else self._photo_pix_color
        # Photo opacity overlay
        if photo_pix is not None and self._photo_overlay_opacity > 1e-3:
            painter.save()
            painter.setOpacity(self._photo_overlay_opacity)
            painter.drawPixmap(dr.toRect(), photo_pix)
            painter.restore()

        # Before/After Split Wipe (left = prepared photo, right = quilt)
        if self._split_wipe and photo_pix is not None:
            split_x = ox + self._wipe_pos * dr.width()
            painter.save()
            painter.setClipRect(QRectF(ox, oy, split_x - ox, dr.height()))
            painter.drawPixmap(dr.toRect(), photo_pix)
            painter.restore()

            # Divider line + drag grip
            painter.setPen(QPen(QColor("#FFFFFF"), 2.5))
            painter.drawLine(QPointF(split_x, oy), QPointF(split_x, dr.bottom()))
            painter.setPen(QPen(QColor(self._palette.accent), 1.5))
            painter.drawLine(QPointF(split_x, oy), QPointF(split_x, dr.bottom()))
            cy = dr.center().y()
            painter.setBrush(QBrush(QColor(self._palette.accent)))
            painter.setPen(QPen(QColor("#FFFFFF"), 1.5))
            painter.drawEllipse(QPointF(split_x, cy), 8.0, 8.0)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._polygons:
            return
        pos = event.position()
        if self._split_wipe and self._draw_rect.width() > 1e-6:
            split_x = self._draw_rect.left() + self._wipe_pos * self._draw_rect.width()
            if abs(pos.x() - split_x) <= 10.0 and self._draw_rect.contains(pos):
                self._dragging_wipe = True
                return
        uv = self._widget_to_norm(pos)
        if uv is None:
            return
        hit = self.hit_test_region_norm(uv[0], uv[1])
        if hit is not None:
            self.region_clicked.emit(hit[0], hit[1], hit[2])

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._polygons:
            return
        pos = event.position()
        if self._dragging_wipe and self._draw_rect.width() > 1e-6:
            u = (pos.x() - self._draw_rect.left()) / self._draw_rect.width()
            self.set_wipe_position(u)
            return
        if self._split_wipe and self._draw_rect.width() > 1e-6:
            split_x = self._draw_rect.left() + self._wipe_pos * self._draw_rect.width()
            if abs(pos.x() - split_x) <= 10.0 and self._draw_rect.contains(pos):
                self.setCursor(Qt.CursorShape.SplitHCursor)
                return
        uv = self._widget_to_norm(pos)
        if uv is None:
            if self._hovered_region_key is not None:
                self._hovered_region_key = None
                self.update()
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        hit = self.hit_test_region_norm(uv[0], uv[1])
        if hit is not None:
            rkey, fname, lbl = hit
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            if rkey != self._hovered_region_key:
                self._hovered_region_key = rkey
                self.update()
            msg = f"{lbl} — {fname or 'Unassigned'} (click to reassign)"
            self.setToolTip(msg)
            self.region_hovered.emit(msg)
        else:
            if self._hovered_region_key is not None:
                self._hovered_region_key = None
                self.update()
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging_wipe = False
