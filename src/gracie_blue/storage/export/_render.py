from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

from gracie_blue.geometry.block_builder import polygon_interior_point
from gracie_blue.geometry.borders import (
    build_border_pieces,
    document_outer_silhouette_in,
)
from gracie_blue.geometry.fpp import (
    world_fpp_piece_polygons,
)
from gracie_blue.geometry.grid import (
    build_sashing_pieces,
    cell_placement_polygon,
    create_grid_geometry,
    map_patch_to_cell,
)
from gracie_blue.models import (
    DEFAULT_CANVAS_COLOR_HEX,
    DEFAULT_SINGLE_GRID_LINE_COLOR,
    BorderLayer,
    Fabric,
    FPPLayer,
    FreeformLayer,
    FussyCutTransform,
    GridLayer,
    Point,
    QuiltDocument,
    RectBounds,
    resolve_grid_line_color,
)
from gracie_blue.operations.recolor import (
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
)

FALLBACK_FABRIC_HEX = "#E6E4DF"

PdfPageSizeName = Literal["letter", "a4"]

PAGE_DIMENSIONS_IN: dict[str, tuple[float, float]] = {
    "letter": (8.5, 11.0),
    "a4": (210.0 / 25.4, 297.0 / 25.4),
}


@dataclass(frozen=True)
class _RenderPolygon:
    points: list[Point]
    fabric: Fabric | None
    label: str = ""
    label_pos: Point | None = None
    fussy_cut: FussyCutTransform | None = None
    anchor_in: Point | None = None
    holes: tuple[tuple[Point, ...], ...] = ()


def _bounds_center(points: list[Point]) -> Point:
    if not points:
        return (0.0, 0.0)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return ((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5)


@dataclass(frozen=True)
class _RenderLayerGroup:
    layer_id: str
    layer_name: str
    layer_type: str
    opacity: float
    polygons: list[_RenderPolygon]
    grid_outlines: list[list[Point]]
    grid_line_color: str = DEFAULT_SINGLE_GRID_LINE_COLOR


def _collect_render_groups(
    doc: QuiltDocument,
    *,
    show_grid_lines: bool = False,
    show_fpp_numbers: bool = True,
) -> list[_RenderLayerGroup]:
    """Collect all visible renderable polygons across every layer in z-order."""
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    groups: list[_RenderLayerGroup] = []

    cb = doc.canvas_background
    bg_fab: Fabric | None = None
    emit_bg = False
    if cb.mode == "fabric":
        bg_fab = doc.fabrics.get(cb.fabric_id) if cb.fabric_id is not None else None
        emit_bg = bg_fab is not None
    elif cb.mode == "color" and cb.color_hex.upper() != DEFAULT_CANVAS_COLOR_HEX:
        bg_fab = Fabric(name="Canvas Background", color_hex=cb.color_hex)
        emit_bg = True
    if emit_bg:
        from gracie_blue.geometry.borders import document_outer_silhouette_in

        outer_sil = document_outer_silhouette_in(doc)
        bg_pts = (
            outer_sil
            if outer_sil is not None and len(outer_sil) >= 3
            else [
                (0.0, 0.0),
                (doc.width_in, 0.0),
                (doc.width_in, doc.height_in),
                (0.0, doc.height_in),
            ]
        )
        groups.append(
            _RenderLayerGroup(
                layer_id="canvas_background",
                layer_name="Canvas Background",
                layer_type="background",
                opacity=1.0,
                polygons=[_RenderPolygon(points=bg_pts, fabric=bg_fab)],
                grid_outlines=[],
            )
        )

    for layer in doc.layers:
        if not layer.visible:
            continue

        polys: list[_RenderPolygon] = []
        outlines: list[list[Point]] = []
        grid_color = DEFAULT_SINGLE_GRID_LINE_COLOR

        if isinstance(layer, GridLayer):
            grid_color = resolve_grid_line_color(doc.layers, layer)
            for sp in build_sashing_pieces(layer.grid_spec):
                if len(sp.points) >= 3:
                    fab = doc.fabrics.get(sp.fabric_id) if sp.fabric_id is not None else None
                    polys.append(_RenderPolygon(points=sp.points, fabric=fab))
            geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
            clip_poly = geom.clip_polygon() if hasattr(geom, "clip_polygon") else None
            for cell_key in geom.all_cell_keys():
                cell_poly = geom.cell_polygon(cell_key)
                if show_grid_lines:
                    outlines.append(cell_poly)
                placement = layer.cells.get(cell_key)
                if placement is None or placement.block_key not in doc.blocks:
                    continue
                unclipped = (
                    geom.unclipped_cell_polygon(cell_key)
                    if hasattr(geom, "unclipped_cell_polygon")
                    else cell_poly
                )
                has_custom_xf = placement.has_custom_transform()
                target_poly = (
                    cell_placement_polygon(unclipped, placement) if has_custom_xf else unclipped
                )
                patch_rot = 0 if has_custom_xf else placement.rotation_deg
                block = doc.blocks[placement.block_key]
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        target_poly,
                        rotation_deg=patch_rot,
                        flip_h=placement.flip_h,
                        flip_v=placement.flip_v,
                        clip_polygon=clip_poly,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_patch_fabric(doc, layer, cell_key, patch.patch_index)
                    fab = doc.fabrics.get(fab_id) if fab_id is not None else None
                    fc = placement.fussy_cuts.get(patch.patch_index)
                    lbl = (
                        patch.fpp_display_label()
                        if (show_fpp_numbers and block.is_fpp)
                        else ""
                    )
                    polys.append(
                        _RenderPolygon(
                            points=pts,
                            fabric=fab,
                            label=lbl,
                            label_pos=polygon_interior_point(pts) if lbl else None,
                            fussy_cut=fc,
                            anchor_in=_bounds_center(pts) if fc is not None else None,
                        )
                    )
            for fb in layer.modular_blocks:
                block = doc.blocks.get(fb.block_key)
                if block is None:
                    continue
                cell_poly = fb.cell_polygon()
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        cell_poly,
                        flip_h=fb.flip_h,
                        flip_v=fb.flip_v,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_floating_patch_fabric(doc, layer, fb.id, patch.patch_index)
                    fab = doc.fabrics.get(fab_id) if fab_id is not None else None
                    fc = fb.fussy_cuts.get(patch.patch_index)
                    lbl = (
                        patch.fpp_display_label()
                        if (show_fpp_numbers and block.is_fpp)
                        else ""
                    )
                    polys.append(
                        _RenderPolygon(
                            points=pts,
                            fabric=fab,
                            label=lbl,
                            label_pos=polygon_interior_point(pts) if lbl else None,
                            fussy_cut=fc,
                            anchor_in=_bounds_center(pts) if fc is not None else None,
                        )
                    )

        elif isinstance(layer, BorderLayer):
            for piece in build_border_pieces(layer.border_spec, doc):
                if len(piece.points) < 3:
                    continue
                fab = doc.fabrics.get(piece.fabric_id) if piece.fabric_id is not None else None
                lbl = piece.fpp_label if show_fpp_numbers else ""
                polys.append(
                    _RenderPolygon(
                        points=piece.points,
                        fabric=fab,
                        label=lbl,
                        label_pos=polygon_interior_point(piece.points) if lbl else None,
                    )
                )

        elif isinstance(layer, FreeformLayer):
            for poly in layer.polygons:
                pts = poly.world_points()
                if len(pts) < 3:
                    continue
                fab = doc.fabrics.get(poly.fabric_id) if poly.fabric_id is not None else None
                fc = poly.fussy_cut
                world_holes = tuple(
                    tuple(h) for h in poly.world_holes() if len(h) >= 3
                )
                polys.append(
                    _RenderPolygon(
                        points=pts,
                        fabric=fab,
                        fussy_cut=fc,
                        anchor_in=_bounds_center(pts) if fc is not None else None,
                        holes=world_holes,
                    )
                )
            for fb in layer.blocks:
                block = doc.blocks.get(fb.block_key)
                if block is None:
                    continue
                cell_poly = fb.cell_polygon()
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        cell_poly,
                        flip_h=fb.flip_h,
                        flip_v=fb.flip_v,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_floating_patch_fabric(doc, layer, fb.id, patch.patch_index)
                    fab = doc.fabrics.get(fab_id) if fab_id is not None else None
                    fc = fb.fussy_cuts.get(patch.patch_index)
                    lbl = (
                        patch.fpp_display_label()
                        if (show_fpp_numbers and block.is_fpp)
                        else ""
                    )
                    polys.append(
                        _RenderPolygon(
                            points=pts,
                            fabric=fab,
                            label=lbl,
                            label_pos=polygon_interior_point(pts) if lbl else None,
                            fussy_cut=fc,
                            anchor_in=_bounds_center(pts) if fc is not None else None,
                        )
                    )

        elif isinstance(layer, FPPLayer):
            for section in layer.sections:
                for piece, pts in world_fpp_piece_polygons(section):
                    fab = doc.fabrics.get(piece.fabric_id) if piece.fabric_id is not None else None
                    lbl = section.piece_display_label(piece) if (
                        show_fpp_numbers and layer.show_numbers
                    ) else ""
                    lbl_pos = polygon_interior_point(pts) if lbl else None
                    fc = piece.fussy_cut
                    polys.append(
                        _RenderPolygon(
                            points=pts,
                            fabric=fab,
                            label=lbl,
                            label_pos=lbl_pos,
                            fussy_cut=fc,
                            anchor_in=_bounds_center(pts) if fc is not None else None,
                        )
                    )

        else:
            # Reference layers are design-aid underlays, skipped in pattern/quilt exports
            continue

        groups.append(
            _RenderLayerGroup(
                layer_id=layer.id,
                layer_name=layer.name,
                layer_type=layer.type,
                opacity=layer.opacity,
                polygons=polys,
                grid_outlines=outlines,
                grid_line_color=grid_color,
            )
        )

    return groups


def _fabric_hex(fabric: Fabric | None) -> str:
    if fabric is None:
        return FALLBACK_FABRIC_HEX
    color = QColor(fabric.color_hex)
    return color.name().upper() if color.isValid() else FALLBACK_FABRIC_HEX


def _safe_brush(
    fabric: Fabric | None,
    *,
    units_per_inch: float,
    fussy_cut: FussyCutTransform | None = None,
    anchor_in: Point | None = None,
) -> QBrush:
    """Use full tiled texture brush when Qt GUI is active, else solid QColor brush."""
    if QGuiApplication.instance() is not None:
        from gracie_blue.ui.textures import build_fabric_brush

        return build_fabric_brush(
            fabric,
            units_per_inch=units_per_inch,
            fussy_cut=fussy_cut,
            anchor_in=anchor_in,
        )
    return QBrush(QColor(_fabric_hex(fabric)))


def _poly_to_qpolygon(points: list[Point], scale: float) -> QPolygonF:
    return QPolygonF([QPointF(x * scale, y * scale) for x, y in points])


def _ensure_gui_app() -> None:
    if QGuiApplication.instance() is None:
        try:
            from PySide6.QtWidgets import QApplication

            QApplication([])
        except Exception:
            QGuiApplication([])


def _paint_quilt_groups(
    painter: QPainter,
    doc: QuiltDocument,
    groups: list[_RenderLayerGroup],
    *,
    scale_px_per_in: float,
    seam_line_px: float = 1.0,
    include_quilting_overlay: bool = False,
    fabric_realism: bool = False,
) -> None:
    """Paint the full quilt document onto a QPainter in inch-scaled pixel coordinates."""
    quilt_rect = QRectF(
        0.0,
        0.0,
        doc.width_in * scale_px_per_in,
        doc.height_in * scale_px_per_in,
    )
    outer_sil = document_outer_silhouette_in(doc)
    sil_path: QPainterPath | None = None
    if outer_sil is not None and len(outer_sil) >= 3:
        sil_path = QPainterPath()
        sil_path.addPolygon(_poly_to_qpolygon(outer_sil, scale_px_per_in))
        sil_path.closeSubpath()
        painter.fillPath(sil_path, QColor("#FCFCFA"))
    else:
        painter.fillRect(quilt_rect, QColor("#FCFCFA"))

    seam_pen = QPen(QColor("#24272B"), seam_line_px)
    seam_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)

    has_gui = QGuiApplication.instance() is not None

    painter.save()
    if sil_path is not None:
        painter.setClipPath(sil_path)

    for group in groups:
        painter.save()
        painter.setOpacity(group.opacity)
        is_bg_group = group.layer_type == "background"
        painter.setPen(Qt.PenStyle.NoPen if is_bg_group else seam_pen)

        for rpoly in group.polygons:
            qpoly = _poly_to_qpolygon(rpoly.points, scale_px_per_in)
            if (
                fabric_realism
                and has_gui
                and (rpoly.fabric is None or not rpoly.fabric.image_path)
            ):
                from gracie_blue.ui.canvas.realism import build_cotton_weave_brush

                col = QColor(_fabric_hex(rpoly.fabric))
                brush = build_cotton_weave_brush(col, units_per_inch=scale_px_per_in)
            else:
                brush = _safe_brush(
                    rpoly.fabric,
                    units_per_inch=scale_px_per_in,
                    fussy_cut=rpoly.fussy_cut,
                    anchor_in=rpoly.anchor_in,
                )
            painter.setBrush(brush)
            if fabric_realism and not is_bg_group:
                is_app = group.layer_type == "freeform"
                sh_dx = (0.04 if is_app else 0.015) * scale_px_per_in
                sh_dy = (0.05 if is_app else 0.018) * scale_px_per_in
                painter.save()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(15, 23, 42, 65 if is_app else 38))
                painter.drawPolygon(qpoly.translated(sh_dx, sh_dy))
                painter.restore()
                painter.setBrush(brush)
            if rpoly.holes:
                path = QPainterPath()
                path.setFillRule(Qt.FillRule.OddEvenFill)
                path.addPolygon(qpoly)
                for h_ring in rpoly.holes:
                    if len(h_ring) >= 3:
                        path.addPolygon(_poly_to_qpolygon(h_ring, scale_px_per_in))
                painter.drawPath(path)
            else:
                painter.drawPolygon(qpoly)

            if rpoly.label and rpoly.label_pos is not None and has_gui:
                lx, ly = rpoly.label_pos
                font = QFont("Sans Serif")
                font.setBold(True)
                font.setPixelSize(max(10, int(0.32 * scale_px_per_in)))
                painter.save()
                painter.setFont(font)
                painter.setPen(QPen(QColor("#111827")))
                box = QRectF(
                    lx * scale_px_per_in - 1.0 * scale_px_per_in,
                    ly * scale_px_per_in - 0.5 * scale_px_per_in,
                    2.0 * scale_px_per_in,
                    1.0 * scale_px_per_in,
                )
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, rpoly.label)
                painter.restore()

        if group.grid_outlines:
            g_col = QColor(group.grid_line_color)
            g_col.setAlpha(190)
            layer_grid_pen = QPen(
                g_col,
                max(0.8, seam_line_px * 0.8),
                Qt.PenStyle.DashLine,
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(layer_grid_pen)
            for outline in group.grid_outlines:
                painter.drawPolygon(_poly_to_qpolygon(outline, scale_px_per_in))

        painter.restore()

    if include_quilting_overlay and doc.quilting_overlay.enabled:
        from gracie_blue.geometry.quilting import build_quilting_paths

        q_paths = build_quilting_paths(doc.width_in, doc.height_in, doc.quilting_overlay)
        if q_paths:
            q_col = QColor(doc.quilting_overlay.thread_color_hex)
            if not q_col.isValid():
                q_col = QColor("#FFFFFF")
            q_col.setAlphaF(doc.quilting_overlay.opacity)
            style = getattr(doc.quilting_overlay, "stitch_style", "running")
            use_shadow = bool(
                fabric_realism or getattr(doc.quilting_overlay, "show_stitch_shadow", True)
            )
            st_w = (
                max(0.8, seam_line_px * 1.15)
                if style == "triple_bean"
                else max(0.6, seam_line_px * 0.8)
            )
            pen_style = Qt.PenStyle.SolidLine if style == "continuous" else Qt.PenStyle.DashLine
            if use_shadow:
                sh_col = QColor(15, 23, 42, 65)
                sh_col.setAlphaF(doc.quilting_overlay.opacity * 0.45)
                sh_pen = QPen(sh_col, st_w * 1.25, pen_style)
                sh_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(sh_pen)
                d_px = max(0.7, seam_line_px * 0.65)
                for poly in q_paths:
                    for i in range(len(poly) - 1):
                        painter.drawLine(
                            QPointF(
                                poly[i][0] * scale_px_per_in + d_px,
                                poly[i][1] * scale_px_per_in + d_px,
                            ),
                            QPointF(
                                poly[i + 1][0] * scale_px_per_in + d_px,
                                poly[i + 1][1] * scale_px_per_in + d_px,
                            ),
                        )
            q_pen = QPen(q_col, st_w, pen_style)
            q_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(q_pen)
            for poly in q_paths:
                for i in range(len(poly) - 1):
                    painter.drawLine(
                        QPointF(poly[i][0] * scale_px_per_in, poly[i][1] * scale_px_per_in),
                        QPointF(
                            poly[i + 1][0] * scale_px_per_in, poly[i + 1][1] * scale_px_per_in
                        ),
                    )

    painter.restore()

    border_pen = QPen(QColor("#4B5563"), max(1.0, seam_line_px * 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(border_pen)
    if sil_path is not None:
        painter.drawPath(sil_path)
    else:
        painter.drawRect(quilt_rect)


def compute_tile_grid(
    content_width_in: float,
    content_height_in: float,
    *,
    page_size: PdfPageSizeName = "letter",
    margin_in: float = 0.5,
    header_in: float = 0.55,
    overlap_in: float = 0.25,
) -> tuple[int, int, float, float, float, float]:
    """Return (cols, rows, tile_w_in, tile_h_in, step_x_in, step_y_in) for 1:1 tiling."""
    if page_size not in PAGE_DIMENSIONS_IN:
        raise ValueError(f"Unsupported page_size: {page_size!r} (expected 'letter' or 'a4').")
    page_w, page_h = PAGE_DIMENSIONS_IN[page_size]
    tile_w = page_w - 2.0 * margin_in
    tile_h = page_h - 2.0 * margin_in - header_in
    if tile_w <= 1.0 or tile_h <= 1.0:
        raise ValueError("Margins/header leave insufficient printable area on the page.")
    step_x = tile_w - overlap_in
    step_y = tile_h - overlap_in
    if step_x <= 0.5 or step_y <= 0.5:
        raise ValueError("Overlap is too large for printable page dimensions.")

    cols = 1 if content_width_in <= tile_w + 1e-6 else (
        1 + math.ceil((content_width_in - tile_w - 1e-6) / step_x)
    )
    rows = 1 if content_height_in <= tile_h + 1e-6 else (
        1 + math.ceil((content_height_in - tile_h - 1e-6) / step_y)
    )
    return (cols, rows, tile_w, tile_h, step_x, step_y)


def _tile_rect_px(
    *,
    dpi: float,
    margin_in: float,
    header_in: float,
    tile_w_in: float,
    tile_h_in: float,
) -> QRectF:
    return QRectF(
        margin_in * dpi,
        (margin_in + header_in) * dpi,
        tile_w_in * dpi,
        tile_h_in * dpi,
    )


def _draw_tile_chrome(
    painter: QPainter,
    *,
    dpi: float,
    margin_in: float,
    header_in: float,
    tile_w_in: float,
    tile_h_in: float,
    title: str,
    subtitle: str,
    draw_scale_check: bool,
    overlap_in: float = 0.0,
    tile_row: int = 0,
    tile_col: int = 0,
    tile_rows: int = 1,
    tile_cols: int = 1,
) -> QRectF:
    """Draw header, tile border, overlap alignment ticks, crosshairs & 1\" scale box."""
    left_px = margin_in * dpi
    top_px = (margin_in + header_in) * dpi
    w_px = tile_w_in * dpi
    h_px = tile_h_in * dpi
    tile_rect = QRectF(left_px, top_px, w_px, h_px)

    has_gui = QGuiApplication.instance() is not None
    if has_gui:
        painter.save()
        title_font = QFont("Sans Serif")
        title_font.setBold(True)
        title_font.setPixelSize(int(0.16 * dpi))
        painter.setFont(title_font)
        painter.setPen(QPen(QColor("#111827")))
        painter.drawText(
            QRectF(left_px, margin_in * dpi, w_px - 1.5 * dpi, 0.24 * dpi),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )

        sub_font = QFont("Sans Serif")
        sub_font.setPixelSize(int(0.11 * dpi))
        painter.setFont(sub_font)
        painter.setPen(QPen(QColor("#4B5563")))
        painter.drawText(
            QRectF(left_px, (margin_in + 0.24) * dpi, w_px - 1.5 * dpi, 0.22 * dpi),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            subtitle,
        )
        painter.restore()

    # Outer tile guide frame (light dashed line)
    frame_pen = QPen(QColor("#9CA3AF"), max(1.0, dpi * 0.006), Qt.PenStyle.DashLine)
    painter.save()
    painter.setPen(frame_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(tile_rect)

    # Interior overlap trim/alignment marks at exact overlap_in inset on shared edges
    if overlap_in > 1e-4 and (tile_rows > 1 or tile_cols > 1):
        ov_px = overlap_in * dpi
        ov_pen = QPen(QColor("#DC2626"), max(1.0, dpi * 0.007), Qt.PenStyle.DashLine)
        painter.setPen(ov_pen)
        tick = 0.18 * dpi
        if tile_col > 0:
            x_l = left_px + ov_px
            painter.drawLine(QPointF(x_l, top_px), QPointF(x_l, top_px + tick))
            painter.drawLine(QPointF(x_l, top_px + h_px - tick), QPointF(x_l, top_px + h_px))
        if tile_col < tile_cols - 1:
            x_r = left_px + w_px - ov_px
            painter.drawLine(QPointF(x_r, top_px), QPointF(x_r, top_px + tick))
            painter.drawLine(QPointF(x_r, top_px + h_px - tick), QPointF(x_r, top_px + h_px))
        if tile_row > 0:
            y_t = top_px + ov_px
            painter.drawLine(QPointF(left_px, y_t), QPointF(left_px + tick, y_t))
            painter.drawLine(QPointF(left_px + w_px - tick, y_t), QPointF(left_px + w_px, y_t))
        if tile_row < tile_rows - 1:
            y_b = top_px + h_px - ov_px
            painter.drawLine(QPointF(left_px, y_b), QPointF(left_px + tick, y_b))
            painter.drawLine(QPointF(left_px + w_px - tick, y_b), QPointF(left_px + w_px, y_b))

    # Registration crosshairs at all 4 corners for taping tiles together
    cross_pen = QPen(QColor("#374151"), max(1.2, dpi * 0.008))
    painter.setPen(cross_pen)
    arm = 0.14 * dpi
    for cx, cy in [
        (left_px, top_px),
        (left_px + w_px, top_px),
        (left_px + w_px, top_px + h_px),
        (left_px, top_px + h_px),
    ]:
        painter.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
        painter.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))

    # 1" x 1" Scale Verification Box drawn with opaque white backdrop so content never hides it
    if draw_scale_check:
        box_size = 1.0 * dpi
        bx = left_px + w_px - box_size - 0.15 * dpi
        by = top_px + 0.15 * dpi
        scale_rect = QRectF(bx, by, box_size, box_size)
        painter.fillRect(scale_rect, QColor(255, 255, 255, 255))
        painter.setPen(QPen(QColor("#111827"), max(1.5, dpi * 0.01)))
        painter.drawRect(scale_rect)
        if has_gui:
            sf = QFont("Sans Serif")
            sf.setBold(True)
            sf.setPixelSize(int(0.11 * dpi))
            painter.setFont(sf)
            painter.drawText(scale_rect, Qt.AlignmentFlag.AlignCenter, '1" × 1"\nSCALE')
    painter.restore()
    return tile_rect
