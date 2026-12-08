from __future__ import annotations

import math
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
    QPolygonF,
)

from gracie_blue.geometry.block_builder import polygon_interior_point
from gracie_blue.geometry.borders import (
    analyze_shaped_border,
    build_border_pieces,
    build_shaped_outer_silhouette,
    document_outer_silhouette_in,
    outermost_shaped_border_layer,
)
from gracie_blue.geometry.fpp import (
    FPPTemplateGeometry,
    build_fpp_template,
    offset_polygon_outward,
    world_fpp_piece_polygons,
)
from gracie_blue.geometry.grid import (
    TEMPLATE_GRID_TYPES,
    SpecialtyGridTemplate,
    build_sashing_pieces,
    build_specialty_grid_templates,
    create_grid_geometry,
    map_patch_to_cell,
)
from gracie_blue.models import (
    DEFAULT_SINGLE_GRID_LINE_COLOR,
    BorderLayer,
    Fabric,
    FPPLayer,
    FPPSection,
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
                block = doc.blocks[placement.block_key]
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        unclipped,
                        rotation_deg=placement.rotation_deg,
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
                    polys.append(
                        _RenderPolygon(
                            points=pts,
                            fabric=fab,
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
                    polys.append(
                        _RenderPolygon(
                            points=pts,
                            fabric=fab,
                            fussy_cut=fc,
                            anchor_in=_bounds_center(pts) if fc is not None else None,
                        )
                    )

        elif isinstance(layer, BorderLayer):
            for piece in build_border_pieces(layer.border_spec, doc):
                if len(piece.points) < 3:
                    continue
                fab = doc.fabrics.get(piece.fabric_id) if piece.fabric_id is not None else None
                polys.append(_RenderPolygon(points=piece.points, fabric=fab))

        elif isinstance(layer, FreeformLayer):
            for poly in layer.polygons:
                pts = poly.world_points()
                if len(pts) < 3:
                    continue
                fab = doc.fabrics.get(poly.fabric_id) if poly.fabric_id is not None else None
                fc = poly.fussy_cut
                polys.append(
                    _RenderPolygon(
                        points=pts,
                        fabric=fab,
                        fussy_cut=fc,
                        anchor_in=_bounds_center(pts) if fc is not None else None,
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
                    polys.append(
                        _RenderPolygon(
                            points=pts,
                            fabric=fab,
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


def _paint_quilt_groups(
    painter: QPainter,
    doc: QuiltDocument,
    groups: list[_RenderLayerGroup],
    *,
    scale_px_per_in: float,
    seam_line_px: float = 1.0,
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
        painter.setPen(seam_pen)

        for rpoly in group.polygons:
            qpoly = _poly_to_qpolygon(rpoly.points, scale_px_per_in)
            painter.setBrush(
                _safe_brush(
                    rpoly.fabric,
                    units_per_inch=scale_px_per_in,
                    fussy_cut=rpoly.fussy_cut,
                    anchor_in=rpoly.anchor_in,
                )
            )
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

    painter.restore()

    border_pen = QPen(QColor("#4B5563"), max(1.0, seam_line_px * 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(border_pen)
    if sil_path is not None:
        painter.drawPath(sil_path)
    else:
        painter.drawRect(quilt_rect)


def build_quilt_svg(
    doc: QuiltDocument,
    *,
    show_grid_lines: bool = False,
    show_fpp_numbers: bool = True,
) -> str:
    """Serialize a QuiltDocument to a precision physical-inch SVG string."""
    w = doc.width_in
    h = doc.height_in
    groups = _collect_render_groups(
        doc,
        show_grid_lines=show_grid_lines,
        show_fpp_numbers=show_fpp_numbers,
    )

    outer_sil = document_outer_silhouette_in(doc)
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w:.4f}in" height="{h:.4f}in" viewBox="0 0 {w:.4f} {h:.4f}">'
        ),
        f"  <title>{escape(doc.name)}</title>",
    ]
    if outer_sil is not None and len(outer_sil) >= 3:
        sil_pts_str = " ".join(f"{x:.4f},{y:.4f}" for x, y in outer_sil)
        lines.extend(
            [
                "  <defs>",
                '    <clipPath id="quilt-outer-silhouette">',
                f'      <polygon points="{sil_pts_str}" />',
                "    </clipPath>",
                "  </defs>",
                f'  <polygon points="{sil_pts_str}" fill="#FCFCFA" stroke="none" />',
                '  <g clip-path="url(#quilt-outer-silhouette)">',
            ]
        )
    else:
        lines.append(
            f'  <rect x="0" y="0" width="{w:.4f}" height="{h:.4f}" '
            f'fill="#FCFCFA" stroke="#5C6370" stroke-width="0.06" />'
        )

    for group in groups:
        lines.append(
            f'  <g id="{escape(group.layer_id)}" '
            f'data-name="{escape(group.layer_name)}" '
            f'data-type="{escape(group.layer_type)}" '
            f'opacity="{group.opacity:.3f}">'
        )
        for rpoly in group.polygons:
            pts_str = " ".join(f"{x:.4f},{y:.4f}" for x, y in rpoly.points)
            fill_hex = _fabric_hex(rpoly.fabric)
            lines.append(
                f'    <polygon points="{pts_str}" fill="{fill_hex}" '
                f'stroke="#24272B" stroke-width="0.035" stroke-linejoin="miter" />'
            )
            if rpoly.label and rpoly.label_pos is not None:
                lx, ly = rpoly.label_pos
                lines.append(
                    f'    <text x="{lx:.4f}" y="{ly:.4f}" text-anchor="middle" '
                    f'dominant-baseline="central" font-family="sans-serif" '
                    f'font-size="0.45" font-weight="bold" fill="#111827">'
                    f"{escape(rpoly.label)}</text>"
                )
        for outline in group.grid_outlines:
            pts_str = " ".join(f"{x:.4f},{y:.4f}" for x, y in outline)
            lines.append(
                f'    <polygon points="{pts_str}" fill="none" stroke="{group.grid_line_color}" '
                f'stroke-width="0.025" stroke-dasharray="0.12 0.12" />'
            )
        lines.append("  </g>")

    if outer_sil is not None and len(outer_sil) >= 3:
        sil_pts_str = " ".join(f"{x:.4f},{y:.4f}" for x, y in outer_sil)
        lines.append("  </g>")
        lines.append(
            f'  <polygon points="{sil_pts_str}" fill="none" '
            f'stroke="#334155" stroke-width="0.06" stroke-linejoin="round" />'
        )

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def export_quilt_svg(
    doc: QuiltDocument,
    path: Path | str,
    *,
    show_grid_lines: bool = False,
    show_fpp_numbers: bool = True,
) -> str:
    """Export the quilt design to an SVG file in physical inches."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    svg_text = build_quilt_svg(
        doc,
        show_grid_lines=show_grid_lines,
        show_fpp_numbers=show_fpp_numbers,
    )
    target.write_text(svg_text, encoding="utf-8")
    return svg_text


def export_quilt_png(
    doc: QuiltDocument,
    path: Path | str,
    *,
    dpi: int = 100,
    show_grid_lines: bool = False,
    show_fpp_numbers: bool = True,
) -> tuple[int, int]:
    """Export the full quilt design to a raster PNG at the requested DPI."""
    if dpi < 10 or dpi > 600:
        raise ValueError("dpi must be between 10 and 600.")

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    px_w = max(1, round(doc.width_in * dpi))
    px_h = max(1, round(doc.height_in * dpi))
    image = QImage(px_w, px_h, QImage.Format.Format_ARGB32)
    has_shaped = document_outer_silhouette_in(doc) is not None
    image.fill(Qt.GlobalColor.transparent if has_shaped else QColor("#FCFCFA"))

    groups = _collect_render_groups(
        doc,
        show_grid_lines=show_grid_lines,
        show_fpp_numbers=show_fpp_numbers,
    )

    painter = QPainter(image)
    try:
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        _paint_quilt_groups(
            painter,
            doc,
            groups,
            scale_px_per_in=float(dpi),
            seam_line_px=max(1.0, dpi / 80.0),
        )
    finally:
        painter.end()

    if not image.save(str(target), "PNG"):
        raise OSError(f"Failed to write PNG image to {target}.")
    return (px_w, px_h)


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
) -> QRectF:
    """Draw page header, tile border, registration crosshairs, and optional 1\" scale box."""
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

    # 1" x 1" Scale Verification Box on first page (placed inside top-right corner of tile)
    if draw_scale_check:
        box_size = 1.0 * dpi
        bx = left_px + w_px - box_size - 0.15 * dpi
        by = top_px + 0.15 * dpi
        scale_rect = QRectF(bx, by, box_size, box_size)
        painter.fillRect(scale_rect, QColor(255, 255, 255, 220))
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


def _paint_fpp_template(
    painter: QPainter,
    doc: QuiltDocument,
    tmpl: FPPTemplateGeometry,
    *,
    dpi: float,
    include_color_fills: bool = True,
) -> None:
    """Paint a 1:1 FPP template with solid sewing lines, dashed seam allowance, and labels."""
    has_gui = QGuiApplication.instance() is not None

    # 1. Cut outline (outer seam allowance, dashed)
    cut_pen = QPen(QColor("#4B5563"), max(1.5, dpi * 0.012), Qt.PenStyle.DashLine)
    painter.save()
    painter.setPen(cut_pen)
    painter.setBrush(QBrush(QColor("#FFFFFF")))
    painter.drawPolygon(_poly_to_qpolygon(tmpl.cut_outline_in, dpi))
    painter.restore()

    # 2. Individual sewing-order pieces (solid sewing lines)
    sew_pen = QPen(QColor("#111827"), max(1.8, dpi * 0.014))
    sew_pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)

    for piece in tmpl.pieces:
        qpoly = _poly_to_qpolygon(piece.points_in, dpi)
        if include_color_fills and piece.fabric_id and piece.fabric_id in doc.fabrics:
            col = QColor(doc.fabrics[piece.fabric_id].color_hex)
            if col.isValid():
                # Pale pastel tint so printed paper-piecing lines stay razor clear
                tint = QColor(col.red(), col.green(), col.blue(), 46)
                painter.setBrush(QBrush(tint))
            else:
                painter.setBrush(QBrush(QColor("#FFFFFF")))
        else:
            painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.setPen(sew_pen)
        painter.drawPolygon(qpoly)

        if has_gui:
            lx, ly = piece.label_pos_in
            fab_hint = ""
            if piece.fabric_id and piece.fabric_id in doc.fabrics:
                fab_name = doc.fabrics[piece.fabric_id].name
                fab_hint = f"\n{fab_name[:12]}"
            painter.save()
            font = QFont("Sans Serif")
            font.setBold(True)
            font.setPixelSize(int(0.18 * dpi))
            painter.setFont(font)
            painter.setPen(QPen(QColor("#111827")))
            lbl_rect = QRectF(
                (lx - 1.2) * dpi,
                (ly - 0.5) * dpi,
                2.4 * dpi,
                1.0 * dpi,
            )
            painter.drawText(
                lbl_rect,
                Qt.AlignmentFlag.AlignCenter,
                f"{piece.label}{fab_hint}",
            )
            painter.restore()

    # 3. Bold outer finished perimeter line
    fin_pen = QPen(QColor("#000000"), max(2.4, dpi * 0.018))
    painter.save()
    painter.setPen(fin_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolygon(_poly_to_qpolygon(tmpl.finished_outline_in, dpi))
    painter.restore()


def _resolve_fpp_sections(
    doc: QuiltDocument,
    *,
    fpp_layer_id: str | None = None,
    fpp_section_id: str | None = None,
) -> list[tuple[FPPLayer, FPPSection]]:
    sections: list[tuple[FPPLayer, FPPSection]] = []
    for layer in doc.layers:
        if not isinstance(layer, FPPLayer):
            continue
        if fpp_layer_id is not None and layer.id != fpp_layer_id:
            continue
        if fpp_layer_id is None and not layer.visible:
            continue
        for sec in layer.sections:
            if fpp_section_id is not None and sec.id != fpp_section_id:
                continue
            sections.append((layer, sec))
    return sections


def export_tiled_pdf(
    doc: QuiltDocument,
    path: Path | str,
    *,
    page_size: PdfPageSizeName = "letter",
    margin_in: float = 0.5,
    overlap_in: float = 0.25,
    fpp_mode: bool = False,
    mirror_fpp: bool = True,
    fpp_layer_id: str | None = None,
    fpp_section_id: str | None = None,
    include_color_fills: bool = True,
    show_grid_lines: bool = False,
    include_assembly_guide: bool = False,
) -> int:
    """Export a 1:1 physical-scale tiled printable PDF (full quilt or FPP templates).

    Returns the total number of PDF pages written.
    """
    if page_size not in PAGE_DIMENSIONS_IN:
        raise ValueError(f"Unsupported page_size: {page_size!r}.")

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    header_in = 0.55
    dpi = 300.0
    qt_page_id = (
        QPageSize.PageSizeId.Letter if page_size == "letter" else QPageSize.PageSizeId.A4
    )

    if fpp_mode:
        target_sections = _resolve_fpp_sections(
            doc, fpp_layer_id=fpp_layer_id, fpp_section_id=fpp_section_id
        )
        if not target_sections:
            raise ValueError("No FPP sections found to export.")

    writer = QPdfWriter(str(target))
    writer.setResolution(int(dpi))
    writer.setPageSize(QPageSize(qt_page_id))
    writer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Unit.Inch)
    writer.setCreator("Gracie Blue")
    writer.setTitle(doc.name)

    painter = QPainter(writer)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )

    total_pages = 0
    try:
        if fpp_mode:
            target_sections = _resolve_fpp_sections(
                doc, fpp_layer_id=fpp_layer_id, fpp_section_id=fpp_section_id
            )
            if include_assembly_guide and target_sections:
                sec_list = [sec for _lyr, sec in target_sections]
                guide_pages = _paint_fpp_assembly_guide_pages(
                    painter,
                    writer,
                    title=doc.name,
                    sections=sec_list,
                    fabrics_lookup=doc.fabrics,
                    seam_allowance_in=doc.seam_allowance_in,
                    page_size=page_size,
                    margin_in=margin_in,
                    header_in=header_in,
                    overlap_in=overlap_in,
                    dpi=dpi,
                    notes="",
                )
                total_pages += guide_pages
            for _layer, section in target_sections:
                tmpl = build_fpp_template(
                    section,
                    seam_allowance_in=doc.seam_allowance_in,
                    mirror=mirror_fpp,
                )
                cols, rows, tile_w, tile_h, step_x, step_y = compute_tile_grid(
                    tmpl.width_in,
                    tmpl.height_in,
                    page_size=page_size,
                    margin_in=margin_in,
                    header_in=header_in,
                    overlap_in=overlap_in,
                )
                sec_total = cols * rows
                sec_page = 0
                mirror_tag = "MIRRORED FOR FPP" if mirror_fpp else "UNMIRRORED"
                for row in range(rows):
                    for col in range(cols):
                        if total_pages > 0:
                            writer.newPage()
                        total_pages += 1
                        sec_page += 1
                        tile_rect = _draw_tile_chrome(
                            painter,
                            dpi=dpi,
                            margin_in=margin_in,
                            header_in=header_in,
                            tile_w_in=tile_w,
                            tile_h_in=tile_h,
                            title=f"{doc.name} — FPP Section {tmpl.section_label} ({mirror_tag})",
                            subtitle=(
                                f"Tile R{row + 1}C{col + 1} (Sheet {sec_page}/{sec_total}) | "
                                f'SA: {tmpl.seam_allowance_in:.2f}" (dashed) | '
                                f"Print at 100% / Actual Size"
                            ),
                            draw_scale_check=(sec_page == 1),
                        )
                        painter.save()
                        painter.setClipRect(tile_rect)
                        painter.translate(
                            tile_rect.left() - col * step_x * dpi,
                            tile_rect.top() - row * step_y * dpi,
                        )
                        _paint_fpp_template(
                            painter,
                            doc,
                            tmpl,
                            dpi=dpi,
                            include_color_fills=include_color_fills,
                        )
                        painter.restore()
        else:
            groups = _collect_render_groups(
                doc,
                show_grid_lines=show_grid_lines,
                show_fpp_numbers=True,
            )
            cols, rows, tile_w, tile_h, step_x, step_y = compute_tile_grid(
                doc.width_in,
                doc.height_in,
                page_size=page_size,
                margin_in=margin_in,
                header_in=header_in,
                overlap_in=overlap_in,
            )
            quilt_total = cols * rows
            for row in range(rows):
                for col in range(cols):
                    if total_pages > 0:
                        writer.newPage()
                    total_pages += 1
                    tile_rect = _draw_tile_chrome(
                        painter,
                        dpi=dpi,
                        margin_in=margin_in,
                        header_in=header_in,
                        tile_w_in=tile_w,
                        tile_h_in=tile_h,
                        title=f"{doc.name} — Full-Scale 1:1 Quilt Pattern",
                        subtitle=(
                            f"Tile R{row + 1}C{col + 1} (Page {total_pages}/{quilt_total}) | "
                            f'Quilt: {doc.width_in:.1f}" × {doc.height_in:.1f}" | '
                            f"Print at 100% / Actual Size"
                        ),
                        draw_scale_check=(total_pages == 1),
                    )
                    painter.save()
                    painter.setClipRect(tile_rect)
                    painter.translate(
                        tile_rect.left() - col * step_x * dpi,
                        tile_rect.top() - row * step_y * dpi,
                    )
                    _paint_quilt_groups(
                        painter,
                        doc,
                        groups,
                        scale_px_per_in=dpi,
                        seam_line_px=2.0,
                    )
                    painter.restore()
    finally:
        painter.end()

    return total_pages



def _paint_cutting_diagram_block(
    painter: QPainter,
    diagram: object,
    rect: QRectF,
    *,
    dpi: int,
    completed_cut_keys: set[str] | None = None,
) -> float:
    """Draw one fabric's visual WOF cutting diagram + checklist inside rect; return height (px)."""
    from gracie_blue.models import cutting_strip_key
    from gracie_blue.operations.yardage import FabricCuttingDiagram, format_yardage_fraction

    assert isinstance(diagram, FabricCuttingDiagram)
    scale_pt = dpi / 72.0
    pad = 8.0 * scale_pt
    y = rect.top()

    # Fabric title + swatch chip
    chip_sz = 12.0 * scale_pt
    chip_col = QColor(diagram.color_hex)
    if not chip_col.isValid():
        chip_col = QColor(FALLBACK_FABRIC_HEX)
    painter.setBrush(QBrush(chip_col))
    painter.setPen(QPen(QColor("#1F2937"), max(1.0, 0.8 * scale_pt)))
    painter.drawRect(QRectF(rect.left(), y, chip_sz, chip_sz))

    hdr_font = QFont("Sans Serif")
    hdr_font.setPointSizeF(9.5)
    hdr_font.setBold(True)
    painter.setFont(hdr_font)
    painter.setPen(QPen(QColor("#111827")))
    hdr_text = (
        f'{diagram.fabric_name} — Buy {format_yardage_fraction(diagram.recommended_yards)} '
        f'(WOF {diagram.wof_in:.0f}", {len(diagram.strips)} strip(s), '
        f'{diagram.total_linear_in:.1f}" linear)'
    )
    painter.drawText(
        QRectF(rect.left() + chip_sz + pad, y - 1.0, rect.width() - chip_sz - pad, 16.0 * scale_pt),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        hdr_text,
    )
    y += 18.0 * scale_pt

    if not diagram.strips:
        return y - rect.top() + pad

    # Scale bolt diagram horizontally across rect.width()
    max_strips_drawn = min(len(diagram.strips), 10)
    drawn_strips = diagram.strips[:max_strips_drawn]
    total_h_in = sum(s.strip_height_in for s in drawn_strips)
    max_diag_h_px = min(145.0 * scale_pt, max(42.0 * scale_pt, rect.bottom() - y - 16.0 * scale_pt))
    px_per_in_x = rect.width() / max(1.0, diagram.wof_in)
    px_per_in_y = min(px_per_in_x, max_diag_h_px / max(1.0, total_h_in))

    bolt_w_px = diagram.wof_in * px_per_in_x
    usable_w_px = diagram.usable_wof_in * px_per_in_x
    bolt_h_px = total_h_in * px_per_in_y

    # Bolt background + shaded selvage margin
    painter.setBrush(QBrush(QColor("#F9FAFB")))
    painter.setPen(QPen(QColor("#374151"), max(1.0, 0.9 * scale_pt)))
    painter.drawRect(QRectF(rect.left(), y, bolt_w_px, bolt_h_px))

    if bolt_w_px > usable_w_px + 1.0:
        painter.setBrush(QBrush(QColor("#E5E7EB")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(
            QRectF(rect.left() + usable_w_px, y, bolt_w_px - usable_w_px, bolt_h_px)
        )

    # Tinted fill for cut pieces
    piece_col = QColor(chip_col)
    piece_col.setAlpha(110)
    piece_pen = QPen(QColor("#111827"), max(0.8, 0.7 * scale_pt))
    lbl_font = QFont("Sans Serif")
    lbl_font.setPointSizeF(6.5)
    painter.setFont(lbl_font)

    cur_y_px = y
    for strip in drawn_strips:
        sh_px = strip.strip_height_in * px_per_in_y
        # Strip separator
        painter.setPen(QPen(QColor("#6B7280"), max(0.7, 0.6 * scale_pt), Qt.PenStyle.DashLine))
        painter.drawLine(
            QPointF(rect.left(), cur_y_px + sh_px),
            QPointF(rect.left() + bolt_w_px, cur_y_px + sh_px),
        )
        for piece in strip.pieces:
            pr = QRectF(
                rect.left() + piece.x_in * px_per_in_x,
                cur_y_px,
                piece.width_in * px_per_in_x,
                sh_px,
            )
            painter.setBrush(QBrush(piece_col))
            painter.setPen(piece_pen)
            painter.drawRect(pr)
            if pr.width() > 26.0 * scale_pt and pr.height() > 9.0 * scale_pt:
                painter.setPen(QPen(QColor("#111827")))
                painter.drawText(pr, Qt.AlignmentFlag.AlignCenter, piece.label)
        cur_y_px += sh_px

    y += bolt_h_px + 4.0 * scale_pt
    if len(diagram.strips) > max_strips_drawn:
        note_font = QFont("Sans Serif")
        note_font.setPointSizeF(7.5)
        painter.setFont(note_font)
        painter.setPen(QPen(QColor("#4B5563")))
        painter.drawText(
            QRectF(rect.left(), y, rect.width(), 12.0 * scale_pt),
            Qt.AlignmentFlag.AlignLeft,
            f"… plus {len(diagram.strips) - max_strips_drawn} additional strip(s) of same WOF.",
        )
        y += 12.0 * scale_pt

    # Printable Cutting Mat Checklist rows ([ ] / [✓] per WOF strip)
    done_keys = completed_cut_keys or set()
    chk_font = QFont("Sans Serif")
    chk_font.setPointSizeF(7.5)
    painter.setFont(chk_font)
    box_sz = 7.5 * scale_pt
    line_h = 11.5 * scale_pt
    max_list = min(len(diagram.strips), 14)
    for strip in diagram.strips[:max_list]:
        if y + line_h > rect.bottom():
            break
        skey = cutting_strip_key(diagram.fabric_id, strip.strip_index, strip.strip_label)
        is_done = skey in done_keys
        box_rect = QRectF(rect.left() + 2.0 * scale_pt, y + 1.8 * scale_pt, box_sz, box_sz)
        painter.setBrush(QBrush(QColor("#DCFCE7" if is_done else "#FFFFFF")))
        painter.setPen(QPen(QColor("#374151"), max(0.7, 0.65 * scale_pt)))
        painter.drawRect(box_rect)
        if is_done:
            painter.setPen(QPen(QColor("#15803D"), max(1.0, 0.95 * scale_pt)))
            painter.drawLine(
                QPointF(box_rect.left() + box_sz * 0.2, box_rect.top() + box_sz * 0.55),
                QPointF(box_rect.left() + box_sz * 0.45, box_rect.bottom() - box_sz * 0.2),
            )
            painter.drawLine(
                QPointF(box_rect.left() + box_sz * 0.45, box_rect.bottom() - box_sz * 0.2),
                QPointF(box_rect.right() - box_sz * 0.18, box_rect.top() + box_sz * 0.22),
            )
        painter.setPen(QPen(QColor("#6B7280" if is_done else "#1F2937")))
        painter.drawText(
            QRectF(
                box_rect.right() + 5.0 * scale_pt,
                y,
                rect.width() - box_sz - 10.0 * scale_pt,
                line_h,
            ),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            strip.strip_label,
        )
        y += line_h
    if len(diagram.strips) > max_list and y + line_h <= rect.bottom():
        painter.setPen(QPen(QColor("#6B7280")))
        painter.drawText(
            QRectF(rect.left() + 2.0 * scale_pt, y, rect.width(), line_h),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"… {len(diagram.strips) - max_list} more strip(s) omitted.",
        )
        y += line_h

    return (y - rect.top()) + pad


def export_pattern_summary_pdf(
    doc: QuiltDocument,
    path: Path | str,
    *,
    page_size: PdfPageSizeName = "letter",
    waste_factor: float = 1.15,
    dpi: int = 150,
) -> int:
    """Export a printable Pattern Summary & Cutting Guide PDF (overview, legend, WOF diagrams)."""
    from gracie_blue.geometry.quilting import build_quilting_paths
    from gracie_blue.operations.yardage import (
        build_wof_cutting_diagram,
        estimate_yardage,
        format_yardage_fraction,
    )

    if QGuiApplication.instance() is None:
        QGuiApplication([])
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    page_w_in, page_h_in = PAGE_DIMENSIONS_IN[page_size]
    margin_in = 0.5
    content_w = (page_w_in - 2.0 * margin_in) * dpi
    content_h = (page_h_in - 2.0 * margin_in) * dpi
    left_px = margin_in * dpi
    top_px = margin_in * dpi
    scale_pt = dpi / 72.0

    writer = QPdfWriter(str(out_path))
    writer.setResolution(dpi)
    writer.setTitle(f"{doc.name} — Pattern Summary & Cutting Guide")
    writer.setCreator("Gracie Blue")
    q_size_id = (
        QPageSize.PageSizeId.Letter if page_size == "letter" else QPageSize.PageSizeId.A4
    )
    layout = QPageLayout(
        QPageSize(q_size_id),
        QPageLayout.Orientation.Portrait,
        QMarginsF(0.0, 0.0, 0.0, 0.0),
    )
    writer.setPageLayout(layout)

    report = estimate_yardage(doc, waste_factor=waste_factor)
    groups = _collect_render_groups(doc, show_grid_lines=False, show_fpp_numbers=True)
    diagrams = [build_wof_cutting_diagram(entry) for entry in report.entries]

    painter = QPainter(writer)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    total_pages = 1

    try:
        # ---- Page 1: Title, Quilt Overview Diagram, Fabric Legend & Yardage Table ----
        title_font = QFont("Sans Serif")
        title_font.setPointSizeF(14.0)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QPen(QColor("#111827")))
        painter.drawText(
            QRectF(left_px, top_px, content_w, 22.0 * scale_pt),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"{doc.name} — Pattern Summary & Cutting Guide",
        )

        active_cw = next((c.name for c in doc.colorways if c.id == doc.active_colorway_id), None)
        cw_part = f" | Colorway: {active_cw}" if active_cw else ""
        sub_font = QFont("Sans Serif")
        sub_font.setPointSizeF(8.5)
        painter.setFont(sub_font)
        painter.setPen(QPen(QColor("#4B5563")))
        painter.drawText(
            QRectF(left_px, top_px + 22.0 * scale_pt, content_w, 14.0 * scale_pt),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            (
                f'Finished Size: {doc.width_in:.1f}" × {doc.height_in:.1f}" | '
                f'Seam Allowance: {doc.seam_allowance_in:.2f}" | '
                f"Total Pieces: {report.total_piece_count}{cw_part}"
            ),
        )

        # Overview quilt diagram (compact slightly when Project Spec Card is populated)
        has_spec = doc.project_spec.has_content()
        overview_top = top_px + 42.0 * scale_pt
        overview_max_h = content_h * (0.35 if has_spec else 0.42)
        overview_scale = min(
            content_w / max(1.0, doc.width_in),
            overview_max_h / max(1.0, doc.height_in),
        )
        draw_w = doc.width_in * overview_scale
        draw_h = doc.height_in * overview_scale
        ox = left_px + (content_w - draw_w) / 2.0
        oy = overview_top + (overview_max_h - draw_h) / 2.0

        painter.save()
        painter.translate(ox, oy)
        painter.setBrush(QBrush(QColor("#FCFCFA")))
        painter.setPen(QPen(QColor("#374151"), max(1.0, 1.0 * scale_pt)))
        painter.drawRect(QRectF(0.0, 0.0, draw_w, draw_h))
        _paint_quilt_groups(
            painter,
            doc,
            groups,
            scale_px_per_in=overview_scale,
            seam_line_px=max(0.6, 0.55 * scale_pt),
        )
        # Render quilting overlay preview if enabled
        q_paths = build_quilting_paths(doc.width_in, doc.height_in, doc.quilting_overlay)
        if q_paths:
            q_col = QColor(doc.quilting_overlay.thread_color_hex)
            if not q_col.isValid():
                q_col = QColor("#FFFFFF")
            q_col.setAlphaF(doc.quilting_overlay.opacity)
            q_pen = QPen(q_col, max(0.6, 0.5 * scale_pt), Qt.PenStyle.DashLine)
            painter.setPen(q_pen)
            for poly in q_paths:
                for i in range(len(poly) - 1):
                    painter.drawLine(
                        QPointF(poly[i][0] * overview_scale, poly[i][1] * overview_scale),
                        QPointF(poly[i + 1][0] * overview_scale, poly[i + 1][1] * overview_scale),
                    )
        painter.restore()

        # Fabric Legend & Yardage Table (lower half of page 1)
        tbl_y = overview_top + overview_max_h + 14.0 * scale_pt
        sec_font = QFont("Sans Serif")
        sec_font.setPointSizeF(10.5)
        sec_font.setBold(True)
        painter.setFont(sec_font)
        painter.setPen(QPen(QColor("#111827")))
        painter.drawText(
            QRectF(left_px, tbl_y, content_w, 16.0 * scale_pt),
            Qt.AlignmentFlag.AlignLeft,
            "Fabric Legend & Yardage Summary",
        )
        tbl_y += 18.0 * scale_pt

        row_h = 15.0 * scale_pt
        tbl_font = QFont("Sans Serif")
        tbl_font.setPointSizeF(8.0)
        painter.setFont(tbl_font)

        # Table header bar
        painter.setBrush(QBrush(QColor("#E5E7EB")))
        painter.setPen(QPen(QColor("#9CA3AF"), max(0.7, 0.5 * scale_pt)))
        painter.drawRect(QRectF(left_px, tbl_y, content_w, row_h))
        col_xs = [
            left_px + 4.0 * scale_pt,
            left_px + content_w * 0.44,
            left_px + content_w * 0.54,
            left_px + content_w * 0.66,
            left_px + content_w * 0.80,
        ]
        painter.setPen(QPen(QColor("#111827")))
        for cx, h_lbl in zip(
            col_xs, ("Fabric", "WOF", "Pieces", "Exact", "Buy (1/8 yd)"), strict=True
        ):
            painter.drawText(
                QRectF(cx, tbl_y, content_w * 0.25, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                h_lbl,
            )
        tbl_y += row_h

        for entry in report.entries:
            if tbl_y + row_h > top_px + content_h - 40.0 * scale_pt:
                break
            swatch = QColor(entry.color_hex)
            if not swatch.isValid():
                swatch = QColor(FALLBACK_FABRIC_HEX)
            painter.setBrush(QBrush(swatch))
            painter.setPen(QPen(QColor("#374151"), max(0.6, 0.5 * scale_pt)))
            painter.drawRect(
                QRectF(col_xs[0], tbl_y + 2.5 * scale_pt, 10.0 * scale_pt, 10.0 * scale_pt)
            )
            painter.setPen(QPen(QColor("#111827")))
            painter.drawText(
                QRectF(col_xs[0] + 14.0 * scale_pt, tbl_y, content_w * 0.40, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                entry.fabric_name,
            )
            painter.drawText(
                QRectF(col_xs[1], tbl_y, content_w * 0.10, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f'{entry.width_in:.0f}"',
            )
            painter.drawText(
                QRectF(col_xs[2], tbl_y, content_w * 0.12, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                str(entry.piece_count),
            )
            painter.drawText(
                QRectF(col_xs[3], tbl_y, content_w * 0.14, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{entry.exact_yards:.2f} yd",
            )
            painter.drawText(
                QRectF(col_xs[4], tbl_y, content_w * 0.18, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                format_yardage_fraction(entry.recommended_yards),
            )
            tbl_y += row_h

        # Totals footer on Page 1
        tbl_y += 6.0 * scale_pt
        painter.setPen(QPen(QColor("#1F2937")))
        footer_text = (
            f"Quilt Top Total: {format_yardage_fraction(report.total_recommended_yards)}   |   "
            f'Backing (+8", 42" WOF): {format_yardage_fraction(report.backing_yards)}   |   '
            f"Binding ({report.binding_strips} strips): "
            f"{format_yardage_fraction(report.binding_yards)}"
        )
        painter.drawText(
            QRectF(left_px, tbl_y, content_w, 16.0 * scale_pt),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            footer_text,
        )
        if report.setting_triangle_specs:
            tbl_y += 18.0 * scale_pt
            for st in report.setting_triangle_specs:
                painter.drawText(
                    QRectF(left_px, tbl_y, content_w, 15.0 * scale_pt),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"On-Point Setting Triangles — {st.summary_line}",
                )
                tbl_y += 15.0 * scale_pt

        # Project Spec Card box on Page 1 (only when populated)
        if has_spec:
            spec_pairs = doc.project_spec.summary_pairs()
            tbl_y += 22.0 * scale_pt
            spec_line_h = 12.5 * scale_pt
            rows_needed = (len(spec_pairs) + 1) // 2
            box_h = 20.0 * scale_pt + rows_needed * spec_line_h + 6.0 * scale_pt
            if tbl_y + box_h <= top_px + content_h:
                box_rect = QRectF(left_px, tbl_y, content_w, box_h)
                painter.setBrush(QBrush(QColor("#F9FAFB")))
                painter.setPen(QPen(QColor("#D1D5DB"), max(0.8, 0.7 * scale_pt)))
                painter.drawRoundedRect(box_rect, 4.0 * scale_pt, 4.0 * scale_pt)

                spec_hdr_font = QFont("Sans Serif")
                spec_hdr_font.setPointSizeF(9.0)
                spec_hdr_font.setBold(True)
                painter.setFont(spec_hdr_font)
                painter.setPen(QPen(QColor("#111827")))
                painter.drawText(
                    QRectF(
                        left_px + 8.0 * scale_pt,
                        tbl_y + 4.0 * scale_pt,
                        content_w - 16.0 * scale_pt,
                        14.0 * scale_pt,
                    ),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    "Project Spec Card",
                )

                spec_body_font = QFont("Sans Serif")
                spec_body_font.setPointSizeF(7.8)
                painter.setFont(spec_body_font)
                painter.setPen(QPen(QColor("#374151")))
                col_w = (content_w - 20.0 * scale_pt) / 2.0
                sy = tbl_y + 20.0 * scale_pt
                for idx, (label, val) in enumerate(spec_pairs):
                    col = idx % 2
                    row = idx // 2
                    cx = left_px + 8.0 * scale_pt + col * (col_w + 4.0 * scale_pt)
                    cy = sy + row * spec_line_h
                    flat_val = " ".join(val.splitlines())
                    painter.drawText(
                        QRectF(cx, cy, col_w, spec_line_h),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        f"{label}: {flat_val}",
                    )

        # ---- Page 2+: Visual WOF Strip-Cutting Diagrams & Printable Checklists ----
        if diagrams:
            writer.newPage()
            total_pages += 1
            cur_y = top_px
            done_cut_set = set(doc.completed_cut_keys)

            def _draw_cut_page_header() -> float:
                painter.setFont(sec_font)
                painter.setPen(QPen(QColor("#111827")))
                painter.drawText(
                    QRectF(left_px, top_px, content_w, 18.0 * scale_pt),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"{doc.name} — Visual WOF Strip-Cutting Guide (Page {total_pages})",
                )
                return top_px + 24.0 * scale_pt

            cur_y = _draw_cut_page_header()
            for diag in diagrams:
                strip_rows = min(len(diag.strips), 14)
                est_need = (135.0 + strip_rows * 11.5) * scale_pt
                if cur_y + est_need > top_px + content_h and cur_y > top_px + 30.0 * scale_pt:
                    writer.newPage()
                    total_pages += 1
                    cur_y = _draw_cut_page_header()
                used_h = _paint_cutting_diagram_block(
                    painter,
                    diag,
                    QRectF(left_px, cur_y, content_w, top_px + content_h - cur_y),
                    dpi=dpi,
                    completed_cut_keys=done_cut_set,
                )
                cur_y += used_h + 6.0 * scale_pt
    finally:
        painter.end()

    return total_pages



def build_fpp_assembly_instructions(
    sections: list[FPPSection],
    *,
    seam_allowance_in: float = 0.25,
    section_sheet_counts: dict[str, int] | None = None,
    custom_join_steps: list[str] | None = None,
) -> list[str]:
    """Generate clear step-by-step FPP sewing, tiling, and section-joining instructions."""
    if not sections:
        return []
    sheet_map = section_sheet_counts or {}

    # Compute each section's physical bounding box and centroid for spatial row grouping
    sec_meta: list[tuple[FPPSection, float, float, float, float]] = []
    for sec in sections:
        if sec.pieces:
            xs = [sec.x_in + u * sec.width_in for p in sec.pieces for (u, _v) in p.points]
            ys = [sec.y_in + v * sec.height_in for p in sec.pieces for (_u, v) in p.points]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            cx = (min_x + max_x) * 0.5
            cy = (min_y + max_y) * 0.5
            sw = max(0.25, max_x - min_x)
            sh = max(0.25, max_y - min_y)
        else:
            cx = sec.x_in + sec.width_in * 0.5
            cy = sec.y_in + sec.height_in * 0.5
            sw, sh = sec.width_in, sec.height_in
        sec_meta.append((sec, cx, cy, sw, sh))

    # Cluster sections into horizontal rows by centroid Y (within 35% of median section height)
    heights = sorted(m[4] for m in sec_meta)
    med_h = heights[len(heights) // 2] if heights else 4.0
    row_tol = max(0.35, med_h * 0.45)

    sec_meta.sort(key=lambda m: (m[2], m[1]))
    rows: list[list[tuple[FPPSection, float, float, float, float]]] = []
    for item in sec_meta:
        placed = False
        for row in rows:
            avg_y = sum(r[2] for r in row) / len(row)
            if abs(item[2] - avg_y) <= row_tol:
                row.append(item)
                placed = True
                break
        if not placed:
            rows.append([item])
    for row in rows:
        row.sort(key=lambda m: m[1])

    sa_str = f'{seam_allowance_in:.2f}"'
    total_pcs = sum(len(s.pieces) for s in sections)
    lines: list[str] = [
        "PRINTING & TILING CHECK:",
        f"• Print all mirrored template sheets at 100% / Actual Size (SA = {sa_str} dashed).",
        '• Verify the 1.00" × 1.00" scale square on Sheet 1 with a ruler before cutting.',
        "• For multi-sheet sections (R#C# tiles), trim along overlap marks and tape flat.",
        "",
        f"STEP 1 — PAPER-PIECE EACH SECTION ({len(sections)} section(s), {total_pcs} total pcs):",
    ]
    for sec, _cx, _cy, sw, sh in sec_meta:
        nums = sorted(p.piece_number for p in sec.pieces)
        if len(nums) <= 6:
            seq = " → ".join(f"{sec.label}{n}" for n in nums)
        else:
            seq = f"{sec.label}{nums[0]} → {sec.label}{nums[1]} → … → {sec.label}{nums[-1]}"
        sheets = sheet_map.get(sec.id, 1)
        tile_note = f", {sheets} tiled sheets" if sheets > 1 else ", 1 sheet"
        lines.append(
            f'• Section {sec.label} ({len(nums)} pcs, {sw:.1f}" × {sh:.1f}"{tile_note}): sew {seq}'
        )

    if len(sections) > 1:
        lines.append("")
        if custom_join_steps:
            lines.append(
                f"STEP 2 — JOIN ORGANIC SECTIONS IN ZERO-Y-SEAM ORDER ({sa_str} SA):"
            )
            for idx, step in enumerate(custom_join_steps, start=1):
                lines.append(f"• {idx}. {step}")
            lines.append("")
            lines.append("STEP 3 — FINISHING:")
            lines.append(
                "• Leave paper foundations attached while joining angled outer section seams "
                "for bias stability; press seams flat and remove paper after final assembly."
            )
            return lines

        lines.append("STEP 2 — JOIN SECTIONS INTO ROWS (RIGHT SIDES TOGETHER):")
        for r_idx, row in enumerate(rows, start=1):
            press_dir = "left" if r_idx % 2 == 1 else "right"
            if len(row) == 1:
                lines.append(
                    f"• Row {r_idx}: Section {row[0][0].label} (single full-width section)."
                )
            else:
                chain = " → ".join(item[0].label for item in row)
                lines.append(
                    f"• Row {r_idx}: Join {chain} along vertical seams ({sa_str} SA); "
                    f"press seams {press_dir}."
                )

        if len(rows) > 1:
            row_chain = " → ".join(f"Row {i}" for i in range(1, len(rows) + 1))
            lines.append("")
            lines.append("STEP 3 — FINAL ASSEMBLY:")
            lines.append(
                f"• Join {row_chain} along horizontal seams ({sa_str} SA), matching & pinning "
                "all section intersections cleanly."
            )
            lines.append(
                "• Leave paper foundations attached while joining outer section seams for "
                "stability, then carefully tear away paper once final seams are pressed."
            )
        else:
            lines.append("")
            lines.append("STEP 3 — FINISHING:")
            lines.append(
                "• Trim outer perimeter to the dashed seam-allowance line and remove paper "
                "foundations once section seams are joined and pressed."
            )
    return lines


def _paint_fpp_assembly_guide_pages(
    painter: QPainter,
    writer: QPdfWriter,
    *,
    title: str,
    sections: list[FPPSection],
    fabrics_lookup: dict[str, Fabric],
    seam_allowance_in: float,
    page_size: PdfPageSizeName,
    margin_in: float,
    header_in: float,
    overlap_in: float,
    dpi: float,
    notes: str = "",
    custom_join_steps: list[str] | None = None,
) -> int:
    """Paint Page 1 Assembly Key + Page 2+ Step-by-Step Assembly Instructions.

    Assumes ``writer`` is already positioned on a fresh page for Page 1; returns pages painted.
    """
    from gracie_blue.geometry.block_builder import polygon_interior_point
    from gracie_blue.geometry.fpp import convex_hull_polygon

    page_w_in, page_h_in = PAGE_DIMENSIONS_IN[page_size]
    scale_pt = dpi / 72.0
    left_px = margin_in * dpi
    top_px = margin_in * dpi
    content_w = (page_w_in - 2.0 * margin_in) * dpi
    content_h = (page_h_in - 2.0 * margin_in) * dpi
    pages_written = 1

    # Compute combined world bounding box across all sections
    world_xs: list[float] = []
    world_ys: list[float] = []
    for sec in sections:
        if sec.pieces:
            for p in sec.pieces:
                for u, v in p.points:
                    world_xs.append(sec.x_in + u * sec.width_in)
                    world_ys.append(sec.y_in + v * sec.height_in)
        else:
            world_xs.extend([sec.x_in, sec.x_in + sec.width_in])
            world_ys.extend([sec.y_in, sec.y_in + sec.height_in])
    min_wx, max_wx = (min(world_xs), max(world_xs)) if world_xs else (0.0, 12.0)
    min_wy, max_wy = (min(world_ys), max(world_ys)) if world_ys else (0.0, 12.0)
    total_w_in = max(1.0, max_wx - min_wx)
    total_h_in = max(1.0, max_wy - min_wy)
    total_pcs = sum(len(s.pieces) for s in sections)

    # Precompute tile counts per section so assembly instructions list exact sheet counts
    sheet_counts: dict[str, int] = {}
    for sec in sections:
        tmpl = build_fpp_template(sec, seam_allowance_in=seam_allowance_in, mirror=True)
        c_t, r_t, *_ = compute_tile_grid(
            tmpl.width_in,
            tmpl.height_in,
            page_size=page_size,
            margin_in=margin_in,
            header_in=header_in,
            overlap_in=overlap_in,
        )
        sheet_counts[sec.id] = c_t * r_t

    sec_accents = ("#2563EB", "#059669", "#D97706", "#7C3AED", "#DB2777", "#0891B2")

    # ---- Page 1: Unmirrored Colored Assembly Key ----
    title_font = QFont("Sans Serif")
    title_font.setPointSizeF(13.5)
    title_font.setBold(True)
    painter.setFont(title_font)
    painter.setPen(QPen(QColor("#111827")))
    painter.drawText(
        QRectF(left_px, top_px, content_w, 22.0 * scale_pt),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        f"{title} — FPP Assembly Key (Right Side Up / Unmirrored)",
    )

    sub_font = QFont("Sans Serif")
    sub_font.setPointSizeF(8.5)
    painter.setFont(sub_font)
    painter.setPen(QPen(QColor("#4B5563")))
    sec_preview = (
        ", ".join(s.label for s in sections)
        if len(sections) <= 12
        else f"{sections[0].label}–{sections[-1].label} ({len(sections)} sections)"
    )
    painter.drawText(
        QRectF(left_px, top_px + 22.0 * scale_pt, content_w, 15.0 * scale_pt),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        (
            f'Finished Size: {total_w_in:.1f}" × {total_h_in:.1f}" | '
            f'Seam Allowance: {seam_allowance_in:.2f}" | '
            f"Sections: {sec_preview} | Total Pieces: {total_pcs}"
        ),
    )

    key_top = top_px + 44.0 * scale_pt
    key_max_h = content_h * 0.74
    key_scale = min(content_w / total_w_in, key_max_h / total_h_in)
    draw_w = total_w_in * key_scale
    draw_h = total_h_in * key_scale
    ox = left_px + (content_w - draw_w) / 2.0
    oy = key_top + (key_max_h - draw_h) / 2.0

    painter.save()
    painter.setBrush(QBrush(QColor("#FCFCFA")))
    painter.setPen(QPen(QColor("#1F2937"), max(1.2, 1.0 * scale_pt)))
    painter.drawRect(QRectF(ox, oy, draw_w, draw_h))

    piece_lbl_font = QFont("Sans Serif")
    piece_lbl_font.setPointSizeF(7.0 if len(sections) <= 6 else 5.2)
    piece_lbl_font.setBold(True)
    sec_badge_font = QFont("Sans Serif")
    sec_badge_font.setPointSizeF(9.0 if len(sections) <= 16 else 6.8)
    sec_badge_font.setBold(True)

    show_piece_labels = len(sections) <= 8
    for s_idx, sec in enumerate(sections):
        acc = QColor(sec_accents[s_idx % len(sec_accents)])
        sec_xs: list[float] = []
        sec_ys: list[float] = []
        for piece in sorted(sec.pieces, key=lambda x: x.piece_number):
            pts_px = [
                QPointF(
                    ox + (sec.x_in + u * sec.width_in - min_wx) * key_scale,
                    oy + (sec.y_in + v * sec.height_in - min_wy) * key_scale,
                )
                for (u, v) in piece.points
            ]
            sec_xs.extend(p.x() for p in pts_px)
            sec_ys.extend(p.y() for p in pts_px)
            fab = fabrics_lookup.get(piece.fabric_id or "")
            fill_col = (
                QColor(fab.color_hex)
                if fab is not None and QColor(fab.color_hex).isValid()
                else QColor(
                    ("#2B4C7E", "#F7F7F4", "#C88A2B", "#7A9A7E", "#C45B43", "#6B8299")[
                        (piece.color_slot - 1) % 6
                    ]
                )
            )
            painter.setBrush(QBrush(fill_col))
            painter.setPen(QPen(QColor("#374151"), max(0.5, 0.45 * scale_pt)))
            painter.drawPolygon(QPolygonF(pts_px))

            if show_piece_labels:
                cx_u, cy_v = polygon_interior_point(piece.points)
                tx = ox + (sec.x_in + cx_u * sec.width_in - min_wx) * key_scale
                ty = oy + (sec.y_in + cy_v * sec.height_in - min_wy) * key_scale
                lum = 0.299 * fill_col.red() + 0.587 * fill_col.green() + 0.114 * fill_col.blue()
                painter.setFont(piece_lbl_font)
                painter.setPen(QPen(QColor("#FFFFFF" if lum < 125 else "#111827")))
                painter.drawText(
                    QRectF(
                        tx - 20.0 * scale_pt,
                        ty - 7.0 * scale_pt,
                        40.0 * scale_pt,
                        14.0 * scale_pt,
                    ),
                    Qt.AlignmentFlag.AlignCenter,
                    sec.piece_display_label(piece),
                )

        # Draw crisp exact polygonal section boundary & centered badge (true shapes for organic!)
        if sec_xs and sec_ys:
            sec_pts_px = list(zip(sec_xs, sec_ys, strict=True))
            hull = convex_hull_polygon(sec_pts_px)
            if len(hull) >= 3:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(acc, max(1.5, 1.4 * scale_pt)))
                painter.drawPolygon(QPolygonF([QPointF(px, py) for px, py in hull]))
                icx, icy = polygon_interior_point(hull)
                bw_avail = max(sec_xs) - min(sec_xs)
                bh_avail = max(sec_ys) - min(sec_ys)
            else:
                s_rect = QRectF(
                    min(sec_xs), min(sec_ys), max(sec_xs) - min(sec_xs), max(sec_ys) - min(sec_ys)
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(acc, max(1.4, 1.3 * scale_pt)))
                painter.drawRect(s_rect)
                icx, icy = s_rect.center().x(), s_rect.center().y()
                bw_avail, bh_avail = s_rect.width(), s_rect.height()

            if not show_piece_labels or len(sections) > 1:
                badge_w = min(bw_avail * 0.80, 22.0 * scale_pt)
                badge_h = min(bh_avail * 0.55, 13.0 * scale_pt)
                b_rect = QRectF(
                    icx - badge_w * 0.5,
                    icy - badge_h * 0.5,
                    badge_w,
                    badge_h,
                )
                painter.setBrush(QBrush(QColor(255, 255, 255, 215)))
                painter.setPen(QPen(acc, max(0.8, 0.7 * scale_pt)))
                painter.drawRoundedRect(b_rect, 2.5 * scale_pt, 2.5 * scale_pt)
                painter.setFont(sec_badge_font)
                painter.setPen(QPen(QColor("#111827")))
                painter.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, sec.label)
    painter.restore()

    # Notes + quick fabric legend at bottom of Page 1
    foot_y = key_top + key_max_h + 12.0 * scale_pt
    foot_font = QFont("Sans Serif")
    foot_font.setPointSizeF(8.0)
    painter.setFont(foot_font)
    painter.setPen(QPen(QColor("#1F2937")))
    total_sheets = sum(sheet_counts.values())
    painter.drawText(
        QRectF(left_px, foot_y, content_w, 14.0 * scale_pt),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        f"Template Packet: {len(sections)} section(s) across {total_sheets} tiled 1:1 sheet(s). "
        "See next page for step-by-step assembly & joining instructions.",
    )
    if notes.strip():
        painter.setPen(QPen(QColor("#4B5563")))
        painter.drawText(
            QRectF(left_px, foot_y + 16.0 * scale_pt, content_w, 28.0 * scale_pt),
            Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
            f"Notes: {notes.strip()}",
        )

    # ---- Page 2+: Step-by-Step FPP Assembly & Joining Instructions ----
    inst_lines = build_fpp_assembly_instructions(
        sections,
        seam_allowance_in=seam_allowance_in,
        section_sheet_counts=sheet_counts,
        custom_join_steps=custom_join_steps,
    )
    if inst_lines:
        writer.newPage()
        pages_written += 1

        def _draw_inst_header(pg_num: int) -> float:
            painter.setFont(title_font)
            painter.setPen(QPen(QColor("#111827")))
            painter.drawText(
                QRectF(left_px, top_px, content_w, 20.0 * scale_pt),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{title} — FPP Assembly Instructions (Page {pg_num})",
            )
            return top_px + 28.0 * scale_pt

        cur_y = _draw_inst_header(pages_written)
        hdr_font = QFont("Sans Serif")
        hdr_font.setPointSizeF(9.5)
        hdr_font.setBold(True)
        body_font = QFont("Sans Serif")
        body_font.setPointSizeF(8.3)
        line_h = 13.5 * scale_pt

        for line in inst_lines:
            if cur_y + line_h > top_px + content_h:
                writer.newPage()
                pages_written += 1
                cur_y = _draw_inst_header(pages_written)
            if not line:
                cur_y += 6.0 * scale_pt
                continue
            is_heading = line.endswith(":") and not line.startswith("•")
            painter.setFont(hdr_font if is_heading else body_font)
            painter.setPen(QPen(QColor("#111827" if is_heading else "#374151")))
            painter.drawText(
                QRectF(left_px, cur_y, content_w, line_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                line,
            )
            cur_y += line_h

    return pages_written


def export_fpp_pattern_pdf(
    pattern: object,
    path: Path | str,
    *,
    seam_allowance_in: float = 0.25,
    page_size: PdfPageSizeName = "letter",
    margin_in: float = 0.5,
    overlap_in: float = 0.25,
    mirror_fpp: bool = True,
    include_color_fills: bool = True,
    fabrics_by_name: dict[str, Fabric] | None = None,
) -> int:
    """Export a standalone FPPPattern PDF: Assembly Key + Joining Instructions + 1:1 Mirrored Tiles.

    Returns the total number of PDF pages written.
    """
    from gracie_blue.models import FPPLayer, FPPPattern

    assert isinstance(pattern, FPPPattern)
    if page_size not in PAGE_DIMENSIONS_IN:
        raise ValueError(f"Unsupported page_size: {page_size!r}.")
    if not pattern.sections:
        raise ValueError("FPPPattern has no sections to export.")

    if QGuiApplication.instance() is None:
        QGuiApplication([])

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    # Build a lightweight temporary document so _paint_fpp_template can resolve named fabrics
    temp_fabrics: dict[str, Fabric] = {}
    fab_lookup = fabrics_by_name or {}
    for sec in pattern.sections:
        for p in sec.pieces:
            if p.fabric_id and p.fabric_id not in temp_fabrics:
                if p.fabric_id in fab_lookup:
                    temp_fabrics[p.fabric_id] = fab_lookup[p.fabric_id]
    temp_doc = QuiltDocument(
        name=pattern.name,
        width_in=pattern.width_in,
        height_in=pattern.height_in,
        seam_allowance_in=seam_allowance_in,
        fabrics=temp_fabrics,
        layers=[FPPLayer(id="fpp_export", name=pattern.name, sections=list(pattern.sections))],
    )

    dpi = 300.0
    header_in = 0.55
    qt_page_id = (
        QPageSize.PageSizeId.Letter if page_size == "letter" else QPageSize.PageSizeId.A4
    )

    writer = QPdfWriter(str(target))
    writer.setResolution(int(dpi))
    writer.setPageSize(QPageSize(qt_page_id))
    writer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Unit.Inch)
    writer.setCreator("Gracie Blue")
    writer.setTitle(f"{pattern.name} — FPP Assembly Key, Instructions & Templates")

    painter = QPainter(writer)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )

    total_pages = 0
    try:
        # ---- Page 1+: Assembly Key & Step-by-Step Joining Instructions ----
        total_pages += _paint_fpp_assembly_guide_pages(
            painter,
            writer,
            title=pattern.name,
            sections=list(pattern.sections),
            fabrics_lookup=temp_fabrics,
            seam_allowance_in=seam_allowance_in,
            page_size=page_size,
            margin_in=margin_in,
            header_in=header_in,
            overlap_in=overlap_in,
            dpi=dpi,
            notes=pattern.notes,
            custom_join_steps=pattern.assembly_steps or None,
        )

        # ---- Subsequent Pages: 1:1 Mirrored Printable Section Templates (Tiled as Needed) ----
        mirror_tag = "MIRRORED FOR FPP" if mirror_fpp else "UNMIRRORED"
        for section in pattern.sections:
            tmpl = build_fpp_template(
                section,
                seam_allowance_in=seam_allowance_in,
                mirror=mirror_fpp,
            )
            cols, rows, tile_w, tile_h, step_x, step_y = compute_tile_grid(
                tmpl.width_in,
                tmpl.height_in,
                page_size=page_size,
                margin_in=margin_in,
                header_in=header_in,
                overlap_in=overlap_in,
            )
            sec_total = cols * rows
            sec_page = 0
            for row in range(rows):
                for col in range(cols):
                    writer.newPage()
                    total_pages += 1
                    sec_page += 1
                    tile_rect = _draw_tile_chrome(
                        painter,
                        dpi=dpi,
                        margin_in=margin_in,
                        header_in=header_in,
                        tile_w_in=tile_w,
                        tile_h_in=tile_h,
                        title=f"{pattern.name} — Section {tmpl.section_label} ({mirror_tag})",
                        subtitle=(
                            f"Tile R{row + 1}C{col + 1} (Sheet {sec_page}/{sec_total}) | "
                            f'SA: {tmpl.seam_allowance_in:.2f}" (dashed) | '
                            f"Print at 100% / Actual Size"
                        ),
                        draw_scale_check=(sec_page == 1),
                    )
                    painter.save()
                    painter.setClipRect(tile_rect)
                    painter.translate(
                        tile_rect.left() - col * step_x * dpi,
                        tile_rect.top() - row * step_y * dpi,
                    )
                    _paint_fpp_template(
                        painter,
                        temp_doc,
                        tmpl,
                        dpi=dpi,
                        include_color_fills=include_color_fills,
                    )
                    painter.restore()
    finally:
        painter.end()

    return total_pages



AppliqueTemplateMode = Literal["fusible", "needle_turn"]


@dataclass(frozen=True)
class _AppliqueExportPiece:
    index: int
    name: str
    layer_name: str
    fabric_name: str
    color_hex: str
    world_points_in: list[Point]
    finished_local_in: list[Point]  # translated to (0, 0), mirrored if fusible
    cut_local_in: list[Point]  # equals finished for fusible; offset outward for needle-turn
    width_in: float
    height_in: float
    box_w_in: float
    box_h_in: float


def _collect_applique_export_pieces(
    doc: QuiltDocument,
    *,
    mode: AppliqueTemplateMode,
    turn_under_in: float,
) -> list[_AppliqueExportPiece]:
    """Collect visible FreeformPolygon appliqué pieces in bottom-to-top Z-order."""
    pieces: list[_AppliqueExportPiece] = []
    idx = 0
    for layer in doc.layers:
        if not layer.visible or not isinstance(layer, FreeformLayer):
            continue
        for poly in layer.polygons:
            world = poly.world_points()
            if len(world) < 3:
                continue
            idx += 1
            xs = [p[0] for p in world]
            ys = [p[1] for p in world]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            w_in = max(0.05, max_x - min_x)
            h_in = max(0.05, max_y - min_y)

            local = [(x - min_x, y - min_y) for x, y in world]
            if mode == "fusible":
                # Mirror horizontally so tracing onto fusible web irons right-side-up
                local = [(w_in - x, y) for x, y in local]
                local.reverse()
                cut_local = list(local)
                box_w, box_h = w_in, h_in
            else:
                sa = max(0.0, float(turn_under_in))
                cut_raw = offset_polygon_outward(local, sa) if sa > 1e-6 else list(local)
                cxs = [p[0] for p in cut_raw]
                cys = [p[1] for p in cut_raw]
                c_min_x, c_min_y = min(cxs), min(cys)
                local = [(x - c_min_x, y - c_min_y) for x, y in local]
                cut_local = [(x - c_min_x, y - c_min_y) for x, y in cut_raw]
                box_w = max(0.05, max(cxs) - c_min_x)
                box_h = max(0.05, max(cys) - c_min_y)

            fab = doc.fabrics.get(poly.fabric_id) if poly.fabric_id else None
            pieces.append(
                _AppliqueExportPiece(
                    index=idx,
                    name=poly.name or f"Shape {idx}",
                    layer_name=layer.name,
                    fabric_name=fab.name if fab is not None else "Unassigned",
                    color_hex=fab.color_hex if fab is not None else FALLBACK_FABRIC_HEX,
                    world_points_in=world,
                    finished_local_in=local,
                    cut_local_in=cut_local,
                    width_in=w_in,
                    height_in=h_in,
                    box_w_in=box_w,
                    box_h_in=box_h,
                )
            )
    return pieces


def _paint_applique_piece(
    painter: QPainter,
    piece: _AppliqueExportPiece,
    *,
    mode: AppliqueTemplateMode,
    turn_under_in: float,
    dpi: float,
    include_color_fills: bool = True,
) -> None:
    """Paint one 1:1 appliqué template piece at the current painter origin (in pixels)."""
    has_gui = QGuiApplication.instance() is not None

    if mode == "needle_turn" and turn_under_in > 1e-6:
        cut_pen = QPen(QColor("#4B5563"), max(1.4, dpi * 0.011), Qt.PenStyle.DashLine)
        painter.save()
        painter.setPen(cut_pen)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.drawPolygon(_poly_to_qpolygon(piece.cut_local_in, dpi))
        painter.restore()

    fin_pen = QPen(QColor("#111827"), max(1.8, dpi * 0.014))
    fin_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    col = QColor(piece.color_hex)
    if include_color_fills and col.isValid():
        fill = QBrush(QColor(col.red(), col.green(), col.blue(), 42))
    else:
        fill = QBrush(QColor("#FFFFFF"))

    painter.save()
    painter.setPen(fin_pen)
    painter.setBrush(fill)
    painter.drawPolygon(_poly_to_qpolygon(piece.finished_local_in, dpi))

    if has_gui:
        lx_in, ly_in = polygon_interior_point(piece.finished_local_in)
        lx, ly = lx_in * dpi, ly_in * dpi
        min_dim = min(piece.width_in, piece.height_in)
        title_px = max(14, min(38, int(min_dim * dpi * 0.11)))
        sub_px = max(11, min(24, int(title_px * 0.65)))

        f_num = QFont("Sans Serif")
        f_num.setBold(True)
        f_num.setPixelSize(title_px)
        painter.setFont(f_num)
        painter.setPen(QColor("#111827"))
        label_w = max(piece.width_in * dpi * 0.9, 1.8 * dpi)
        painter.drawText(
            QRectF(lx - label_w * 0.5, ly - title_px * 1.1, label_w, title_px * 1.4),
            Qt.AlignmentFlag.AlignCenter,
            f"#{piece.index} {piece.name}",
        )
        if min_dim >= 1.4:
            f_sub = QFont("Sans Serif")
            f_sub.setPixelSize(sub_px)
            painter.setFont(f_sub)
            painter.setPen(QColor("#4B5563"))
            mode_note = (
                "MIRRORED (FUSIBLE)"
                if mode == "fusible"
                else f'+{turn_under_in:.3g}" TURN-UNDER'
            )
            painter.drawText(
                QRectF(lx - label_w * 0.5, ly + title_px * 0.2, label_w, sub_px * 2.6),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                f"{piece.fabric_name}\n{mode_note}",
            )
    painter.restore()


def export_applique_templates_pdf(
    doc: QuiltDocument,
    path: Path | str,
    *,
    mode: AppliqueTemplateMode = "fusible",
    turn_under_in: float = 0.1875,
    page_size: PdfPageSizeName = "letter",
    margin_in: float = 0.5,
    header_in: float = 0.55,
    overlap_in: float = 0.5,
    dpi: int = 300,
    include_placement_key: bool = True,
    include_color_fills: bool = True,
) -> int:
    """Export 1:1 printable Appliqué templates with optional Page 1 Placement & Layering Key.

    - ``mode="fusible"`` mirrors templates horizontally with 0" seam allowance for tracing
      onto fusible web (Steam-A-Seam, HeatnBond, etc.).
    - ``mode="needle_turn"`` keeps templates right-side-up with a solid finished fold line
      and a dashed outer cut line offset by ``turn_under_in`` (default 3/16").

    Returns the total number of PDF pages written.
    """
    pieces = _collect_applique_export_pieces(
        doc,
        mode=mode,
        turn_under_in=turn_under_in,
    )
    if not pieces:
        raise ValueError("No visible appliqué shapes found to export.")

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    writer = QPdfWriter(str(target))
    writer.setResolution(dpi)
    q_size = QPageSize(
        QPageSize.PageSizeId.A4 if page_size == "a4" else QPageSize.PageSizeId.Letter
    )
    writer.setPageLayout(
        QPageLayout(
            q_size,
            QPageLayout.Orientation.Portrait,
            QMarginsF(0, 0, 0, 0),
            QPageLayout.Unit.Inch,
        )
    )
    writer.setTitle(f"{doc.name} — Appliqué Templates")

    page_w_in, page_h_in = PAGE_DIMENSIONS_IN[page_size]
    usable_w_in = max(1.0, page_w_in - 2.0 * margin_in)
    usable_h_in = max(1.0, page_h_in - 2.0 * margin_in - header_in)
    has_gui = QGuiApplication.instance() is not None

    mode_title = (
        "RAW-EDGE FUSIBLE (MIRRORED)"
        if mode == "fusible"
        else f'NEEDLE-TURN (+{turn_under_in:.3g}" ALLOWANCE)'
    )
    mode_desc = (
        'Templates are MIRRORED horizontally (0" allowance) — trace onto paper side of '
        "fusible web."
        if mode == "fusible"
        else (
            "Templates are right-side-up: solid = finished fold line, "
            f'dashed = +{turn_under_in:.3g}" cut line.'
        )
    )

    painter = QPainter(writer)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )

    total_pages = 0
    try:
        # ---- Page 1: Placement & Layering Key ----
        if include_placement_key:
            total_pages += 1
            left_px = margin_in * dpi
            top_px = margin_in * dpi
            content_w = usable_w_in * dpi
            content_h = (page_h_in - 2.0 * margin_in) * dpi

            if has_gui:
                f_h1 = QFont("Sans Serif")
                f_h1.setBold(True)
                f_h1.setPixelSize(int(0.22 * dpi))
                painter.setFont(f_h1)
                painter.setPen(QColor("#111827"))
                painter.drawText(
                    QRectF(left_px, top_px, content_w, 0.30 * dpi),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"{doc.name} — Appliqué Placement & Layering Key",
                )
                f_sub = QFont("Sans Serif")
                f_sub.setPixelSize(int(0.115 * dpi))
                painter.setFont(f_sub)
                painter.setPen(QColor("#4B5563"))
                painter.drawText(
                    QRectF(left_px, top_px + 0.30 * dpi, content_w, 0.24 * dpi),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"{mode_desc}  Layer order: #1 (bottom) → #{len(pieces)} (top).",
                )

            # Scaled placement diagram (top 54% of page)
            diag_top = top_px + 0.62 * dpi
            diag_h = content_h * 0.54
            diag_box = QRectF(left_px, diag_top, content_w, diag_h)
            painter.fillRect(diag_box, QColor("#F8FAFC"))
            painter.setPen(QPen(QColor("#CBD5E1"), max(1.0, dpi * 0.008)))
            painter.drawRect(diag_box)

            pad_d = 0.22 * dpi
            scale = min(
                (diag_box.width() - 2 * pad_d) / max(1.0, doc.width_in),
                (diag_box.height() - 2 * pad_d) / max(1.0, doc.height_in),
            )
            ox = diag_box.center().x() - doc.width_in * scale * 0.5
            oy = diag_box.center().y() - doc.height_in * scale * 0.5

            # Quilt outline
            quilt_rect = QRectF(ox, oy, doc.width_in * scale, doc.height_in * scale)
            painter.fillRect(quilt_rect, QColor("#FFFFFF"))
            painter.setPen(QPen(QColor("#94A3B8"), max(1.2, dpi * 0.009)))
            painter.drawRect(quilt_rect)

            # Appliqué shapes in exact Z-order with numbered badges
            outline_pen = QPen(QColor("#1F2937"), max(1.2, dpi * 0.009))
            for piece in pieces:
                qpoly = QPolygonF(
                    [QPointF(ox + x * scale, oy + y * scale) for x, y in piece.world_points_in]
                )
                col = QColor(piece.color_hex)
                painter.setBrush(
                    QBrush(col if col.isValid() else QColor(FALLBACK_FABRIC_HEX))
                )
                painter.setPen(outline_pen)
                painter.drawPolygon(qpoly)

                if has_gui:
                    ix, iy = polygon_interior_point(piece.world_points_in)
                    px_i, py_i = ox + ix * scale, oy + iy * scale
                    rad = 0.11 * dpi
                    painter.setBrush(QBrush(QColor(255, 255, 255, 230)))
                    painter.setPen(QPen(QColor("#111827"), max(1.0, dpi * 0.007)))
                    painter.drawEllipse(QPointF(px_i, py_i), rad, rad)
                    f_badge = QFont("Sans Serif")
                    f_badge.setBold(True)
                    f_badge.setPixelSize(int(0.11 * dpi))
                    painter.setFont(f_badge)
                    painter.setPen(QColor("#111827"))
                    painter.drawText(
                        QRectF(px_i - rad, py_i - rad, rad * 2.0, rad * 2.0),
                        Qt.AlignmentFlag.AlignCenter,
                        str(piece.index),
                    )

            # Layering & Piece Legend Table below diagram
            tbl_y = diag_box.bottom() + 0.22 * dpi
            row_h = 0.23 * dpi
            if has_gui:
                f_hdr = QFont("Sans Serif")
                f_hdr.setBold(True)
                f_hdr.setPixelSize(int(0.11 * dpi))
                f_row = QFont("Sans Serif")
                f_row.setPixelSize(int(0.105 * dpi))

                col_xs = [
                    left_px,
                    left_px + 0.45 * dpi,
                    left_px + 2.55 * dpi,
                    left_px + 4.35 * dpi,
                    left_px + 6.15 * dpi,
                ]
                col_ws = [0.42 * dpi, 2.05 * dpi, 1.75 * dpi, 1.75 * dpi, content_w - 6.15 * dpi]
                painter.fillRect(QRectF(left_px, tbl_y, content_w, row_h), QColor("#E2E8F0"))
                painter.setFont(f_hdr)
                painter.setPen(QColor("#111827"))
                for cx, cw, htxt in zip(
                    col_xs,
                    col_ws,
                    ("#", "Piece Name", "Layer", "Fabric / Color", "Finished Size"),
                    strict=True,
                ):
                    painter.drawText(
                        QRectF(cx + 0.04 * dpi, tbl_y, cw - 0.08 * dpi, row_h),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        htxt,
                    )
                tbl_y += row_h
                max_y = top_px + content_h - 0.1 * dpi
                painter.setFont(f_row)
                for piece in pieces:
                    if tbl_y + row_h > max_y:
                        break
                    if piece.index % 2 == 0:
                        painter.fillRect(
                            QRectF(left_px, tbl_y, content_w, row_h), QColor("#F8FAFC")
                        )
                    painter.setPen(QColor("#111827"))
                    # Small fabric swatch dot
                    sw_r = 0.055 * dpi
                    painter.save()
                    painter.setBrush(QBrush(QColor(piece.color_hex)))
                    painter.setPen(QPen(QColor("#374151"), 1.0))
                    painter.drawRect(
                        QRectF(
                            col_xs[3] + 0.04 * dpi,
                            tbl_y + (row_h - sw_r * 2) * 0.5,
                            sw_r * 2,
                            sw_r * 2,
                        )
                    )
                    painter.restore()
                    vals = (
                        f"#{piece.index}",
                        piece.name,
                        piece.layer_name,
                        f"   {piece.fabric_name}",
                        f'{piece.width_in:.2f}" × {piece.height_in:.2f}"',
                    )
                    for cx, cw, txt in zip(col_xs, col_ws, vals, strict=True):
                        painter.drawText(
                            QRectF(cx + 0.04 * dpi, tbl_y, cw - 0.08 * dpi, row_h),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                            txt,
                        )
                    tbl_y += row_h

        # ---- Partition pieces into shelf-packable (<= 1 page) vs oversized (auto-tiled) ----
        pad_in = 0.35
        small_pieces: list[_AppliqueExportPiece] = []
        large_pieces: list[_AppliqueExportPiece] = []
        # Reserve space at top-right of first packed page for 1"x1" scale box
        for p in pieces:
            if p.box_w_in <= usable_w_in - 0.2 and p.box_h_in <= usable_h_in - 0.2:
                small_pieces.append(p)
            else:
                large_pieces.append(p)

        # Shelf-pack small/medium pieces cleanly onto 1:1 sheets
        packed_pages: list[list[tuple[float, float, _AppliqueExportPiece]]] = []
        if small_pieces:
            cur_page: list[tuple[float, float, _AppliqueExportPiece]] = []
            cur_x = 0.15
            cur_y = 0.15
            shelf_h = 0.0
            for p in small_pieces:
                # Leave room for 1"x1" scale box on top-right of each packed sheet
                max_row_x = (
                    usable_w_in - 1.35 if cur_y < 1.35 else usable_w_in - 0.15
                )
                if cur_x + p.box_w_in > max_row_x and cur_x > 0.16:
                    cur_x = 0.15
                    cur_y += shelf_h + pad_in
                    shelf_h = 0.0
                if cur_y + p.box_h_in > usable_h_in - 0.15 and cur_page:
                    packed_pages.append(cur_page)
                    cur_page = []
                    cur_x = 0.15
                    cur_y = 0.15
                    shelf_h = 0.0
                cur_page.append((cur_x, cur_y, p))
                cur_x += p.box_w_in + pad_in
                shelf_h = max(shelf_h, p.box_h_in)
            if cur_page:
                packed_pages.append(cur_page)

        for sheet_idx, placements in enumerate(packed_pages, start=1):
            if total_pages > 0:
                writer.newPage()
            total_pages += 1
            tile_rect = _draw_tile_chrome(
                painter,
                dpi=dpi,
                margin_in=margin_in,
                header_in=header_in,
                tile_w_in=usable_w_in,
                tile_h_in=usable_h_in,
                title=f"{doc.name} — Appliqué Templates ({mode_title})",
                subtitle=(
                    f"Template Sheet {sheet_idx}/{len(packed_pages)} | "
                    f"Print at 100% / Actual Size"
                ),
                draw_scale_check=True,
            )
            painter.save()
            painter.setClipRect(tile_rect)
            for px_in, py_in, piece in placements:
                painter.save()
                painter.translate(
                    tile_rect.left() + px_in * dpi,
                    tile_rect.top() + py_in * dpi,
                )
                _paint_applique_piece(
                    painter,
                    piece,
                    mode=mode,
                    turn_under_in=turn_under_in,
                    dpi=dpi,
                    include_color_fills=include_color_fills,
                )
                painter.restore()
            painter.restore()

        # Auto-tile any oversized appliqué pieces across multiple 1:1 sheets
        for piece in large_pieces:
            cols, rows, tile_w, tile_h, step_x, step_y = compute_tile_grid(
                piece.box_w_in + 0.3,
                piece.box_h_in + 0.3,
                page_size=page_size,
                margin_in=margin_in,
                header_in=header_in,
                overlap_in=overlap_in,
            )
            total_tiles = cols * rows
            t_num = 0
            for row in range(rows):
                for col in range(cols):
                    if total_pages > 0:
                        writer.newPage()
                    total_pages += 1
                    t_num += 1
                    tile_rect = _draw_tile_chrome(
                        painter,
                        dpi=dpi,
                        margin_in=margin_in,
                        header_in=header_in,
                        tile_w_in=tile_w,
                        tile_h_in=tile_h,
                        title=(
                            f"{doc.name} — Piece #{piece.index} {piece.name} ({mode_title})"
                        ),
                        subtitle=(
                            f"Tile R{row + 1}C{col + 1} (Sheet {t_num}/{total_tiles}) | "
                            f"Print at 100% / Actual Size"
                        ),
                        draw_scale_check=(t_num == 1),
                    )
                    painter.save()
                    painter.setClipRect(tile_rect)
                    painter.translate(
                        tile_rect.left() + (0.15 - col * step_x) * dpi,
                        tile_rect.top() + (0.15 - row * step_y) * dpi,
                    )
                    _paint_applique_piece(
                        painter,
                        piece,
                        mode=mode,
                        turn_under_in=turn_under_in,
                        dpi=dpi,
                        include_color_fills=include_color_fills,
                    )
                    painter.restore()
    finally:
        painter.end()

    return total_pages



def _paint_specialty_template(
    painter: QPainter,
    tmpl: SpecialtyGridTemplate,
    *,
    seam_allowance_in: float,
    dpi: float,
    layer_name: str = "",
    piece_count: int = 0,
) -> None:
    """Paint one 1:1 physical-scale curved/shaped cutting template with notches & grainline."""
    painter.save()

    cut_poly = QPolygonF([QPointF(x * dpi, y * dpi) for x, y in tmpl.cut_points])
    fin_poly = QPolygonF([QPointF(x * dpi, y * dpi) for x, y in tmpl.finished_points])

    # Subtle seam-allowance halo + crisp light body inside finished seam line
    if seam_allowance_in > 1e-6:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(219, 234, 254, 70)))
        painter.drawPolygon(cut_poly)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(QColor("#F8FAFC")))
    painter.drawPolygon(fin_poly)

    # Outer dashed cutting line (+ seam allowance)
    if seam_allowance_in > 1e-6:
        cut_pen = QPen(QColor("#1D4ED8"), max(1.0, dpi / 160.0), Qt.PenStyle.DashLine)
        painter.setPen(cut_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(cut_poly)

    # Solid inner finished seam line
    fin_pen = QPen(QColor("#111827"), max(1.4, dpi / 115.0))
    painter.setPen(fin_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPolygon(fin_poly)

    # Crisp crimson registration notches across the finished seam line
    notch_pen = QPen(QColor("#DC2626"), max(1.2, dpi / 130.0))
    painter.setPen(notch_pen)
    for (x0, y0), (x1, y1) in tmpl.notches:
        painter.drawLine(QPointF(x0 * dpi, y0 * dpi), QPointF(x1 * dpi, y1 * dpi))

    # Straight-of-grain double-ended arrow
    (gx0, gy0), (gx1, gy1) = tmpl.grainline
    grain_pen = QPen(QColor("#475569"), max(0.9, dpi / 180.0))
    painter.setPen(grain_pen)
    p_top = QPointF(gx0 * dpi, gy0 * dpi)
    p_bot = QPointF(gx1 * dpi, gy1 * dpi)
    painter.drawLine(p_top, p_bot)
    arrow = 0.09 * dpi
    painter.drawLine(p_top, QPointF(p_top.x() - arrow * 0.55, p_top.y() + arrow))
    painter.drawLine(p_top, QPointF(p_top.x() + arrow * 0.55, p_top.y() + arrow))
    painter.drawLine(p_bot, QPointF(p_bot.x() - arrow * 0.55, p_bot.y() - arrow))
    painter.drawLine(p_bot, QPointF(p_bot.x() + arrow * 0.55, p_bot.y() - arrow))

    # Label block centered near interior of finished piece
    if QGuiApplication.instance() is not None and tmpl.finished_points:
        ix, iy = polygon_interior_point(tmpl.finished_points)
        font = QFont()
        is_small = min(tmpl.finished_width_in, tmpl.finished_height_in) < 3.0
        font.setPointSizeF(7.5 if is_small else 8.5)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(QColor("#0F172A")))

        count_line = f"  •  {piece_count} pcs" if piece_count > 0 else ""
        sa_note = f'+{seam_allowance_in:g}" SA' if seam_allowance_in > 1e-6 else '0" SA'
        lines = [
            tmpl.label,
            f'Fin: {tmpl.finished_width_in:g}"×{tmpl.finished_height_in:g}" ({sa_note})',
            f"Area: {tmpl.finished_area_sq_in:.2f} sq in{count_line}",
        ]
        if layer_name:
            lines.append(layer_name)
        box_w = max(1.8, min(tmpl.cut_width_in * 0.92, 4.4)) * dpi
        box_h = 0.95 * dpi
        label_rect = QRectF(
            ix * dpi - box_w * 0.5,
            iy * dpi - box_h * 0.5,
            box_w,
            box_h,
        )
        painter.drawText(
            label_rect,
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            "\n".join(lines),
        )
    painter.restore()


def export_specialty_templates_pdf(
    doc: QuiltDocument,
    path: Path | str,
    *,
    page_size: PdfPageSizeName = "letter",
    margin_in: float = 0.5,
    header_in: float = 0.65,
    overlap_in: float = 0.5,
    dpi: int = 300,
) -> int:
    """Export 1:1 cutting templates for Clamshell, Apple Core, Tumbler, and polygon grids.

    Each template includes a solid finished seam line, dashed outer seam-allowance cut line,
    crimson curved-piecing registration notches, straight-of-grain arrow, and a 1" calibration
    verification square. Returns the total number of PDF pages written.
    """
    if page_size not in PAGE_DIMENSIONS_IN:
        raise ValueError(f"Unsupported page_size: {page_size!r}.")

    sa = max(0.0, float(doc.seam_allowance_in))
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    entries: list[tuple[str, SpecialtyGridTemplate, int]] = []
    for layer in doc.layers:
        if not layer.visible or not isinstance(layer, GridLayer):
            continue
        if layer.grid_spec.grid_type not in TEMPLATE_GRID_TYPES:
            continue
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        total_cells = len(layer.cells) if layer.cells else len(geom.all_cell_keys())
        for tmpl in build_specialty_grid_templates(layer.grid_spec, seam_allowance_in=sa):
            entries.append((layer.name, tmpl, total_cells))

    if not entries:
        raise ValueError(
            "No visible specialty curved or shaped grid layers "
            "(Clamshell, Apple Core, Tumbler, Hexagon, Triangle, Diamond, or Double Wedding Ring) "
            "found to export."
        )

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    writer = QPdfWriter(str(target))
    writer.setResolution(dpi)
    q_size = QPageSize(
        QPageSize.PageSizeId.A4 if page_size == "a4" else QPageSize.PageSizeId.Letter
    )
    writer.setPageLayout(
        QPageLayout(
            q_size,
            QPageLayout.Orientation.Portrait,
            QMarginsF(0, 0, 0, 0),
            QPageLayout.Unit.Inch,
        )
    )
    writer.setCreator("Gracie Blue")
    writer.setTitle(f"{doc.name} — 1:1 Cutting Templates")

    page_w_in, page_h_in = PAGE_DIMENSIONS_IN[page_size]
    usable_w_in = max(1.0, page_w_in - 2.0 * margin_in)
    usable_h_in = max(1.0, page_h_in - 2.0 * margin_in - header_in)

    gap_in = 0.45
    small: list[tuple[str, SpecialtyGridTemplate, int]] = []
    large: list[tuple[str, SpecialtyGridTemplate, int]] = []
    for item in entries:
        _lname, tmpl, _cnt = item
        if tmpl.cut_width_in + 0.3 <= usable_w_in and tmpl.cut_height_in + 0.3 <= usable_h_in:
            small.append(item)
        else:
            large.append(item)

    packed_pages: list[list[tuple[float, float, str, SpecialtyGridTemplate, int]]] = []
    if small:
        cur: list[tuple[float, float, str, SpecialtyGridTemplate, int]] = []
        cx = 0.15
        cy = 0.15
        row_h = 0.0
        for lname, tmpl, cnt in small:
            bw = tmpl.cut_width_in
            bh = tmpl.cut_height_in
            if cx > 0.16 and cx + bw > usable_w_in - 0.1:
                cx = 0.15
                cy += row_h + gap_in
                row_h = 0.0
            if cy > 0.16 and cy + bh > usable_h_in - 0.1:
                packed_pages.append(cur)
                cur = []
                cx = 0.15
                cy = 0.15
                row_h = 0.0
            cur.append((cx, cy, lname, tmpl, cnt))
            cx += bw + gap_in
            row_h = max(row_h, bh)
        if cur:
            packed_pages.append(cur)

    painter = QPainter(writer)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )
    total_pages = 0
    try:
        for sheet_idx, placements in enumerate(packed_pages, start=1):
            if total_pages > 0:
                writer.newPage()
            total_pages += 1
            tile_rect = _draw_tile_chrome(
                painter,
                dpi=dpi,
                margin_in=margin_in,
                header_in=header_in,
                tile_w_in=usable_w_in,
                tile_h_in=usable_h_in,
                title=f'{doc.name} — 1:1 Cutting Templates (+{sa:g}" Seam Allowance)',
                subtitle=(
                    f"Template Sheet {sheet_idx}/{len(packed_pages)} | "
                    "Solid = Seam Line, Dashed = Cut Line, Red Ticks = Registration Notches | "
                    "Print at 100%"
                ),
                draw_scale_check=True,
            )
            painter.save()
            painter.setClipRect(tile_rect)
            for px_in, py_in, lname, tmpl, cnt in placements:
                painter.save()
                painter.translate(tile_rect.left() + px_in * dpi, tile_rect.top() + py_in * dpi)
                _paint_specialty_template(
                    painter,
                    tmpl,
                    seam_allowance_in=sa,
                    dpi=dpi,
                    layer_name=lname,
                    piece_count=cnt,
                )
                painter.restore()
            painter.restore()

        for lname, tmpl, cnt in large:
            cols, rows, tile_w, tile_h, step_x, step_y = compute_tile_grid(
                tmpl.cut_width_in + 0.3,
                tmpl.cut_height_in + 0.3,
                page_size=page_size,
                margin_in=margin_in,
                header_in=header_in,
                overlap_in=overlap_in,
            )
            total_tiles = cols * rows
            t_num = 0
            for row in range(rows):
                for col in range(cols):
                    if total_pages > 0:
                        writer.newPage()
                    total_pages += 1
                    t_num += 1
                    tile_rect = _draw_tile_chrome(
                        painter,
                        dpi=dpi,
                        margin_in=margin_in,
                        header_in=header_in,
                        tile_w_in=tile_w,
                        tile_h_in=tile_h,
                        title=f"{doc.name} — {tmpl.label}",
                        subtitle=(
                            f"Tile R{row + 1}C{col + 1} (Sheet {t_num}/{total_tiles}) | "
                            "Print at 100% / Actual Size"
                        ),
                        draw_scale_check=(t_num == 1),
                    )
                    painter.save()
                    painter.setClipRect(tile_rect)
                    painter.translate(
                        tile_rect.left() + (0.15 - col * step_x) * dpi,
                        tile_rect.top() + (0.15 - row * step_y) * dpi,
                    )
                    _paint_specialty_template(
                        painter,
                        tmpl,
                        seam_allowance_in=sa,
                        dpi=dpi,
                        layer_name=lname,
                        piece_count=cnt,
                    )
                    painter.restore()
    finally:
        painter.end()

    return total_pages


def export_shaped_border_templates_pdf(
    doc: QuiltDocument,
    path: Path | str,
    *,
    page_size: PdfPageSizeName = "letter",
    margin_in: float = 0.5,
    header_in: float = 0.65,
    dpi: int = 300,
) -> int:
    """Export 1:1 corner-turn and edge-repeat marking templates for a shaped outer border.

    Prints exact 1:1 trim-marking guides showing the shaped outer edge, the inner border seam
    alignment line, 45° corner fold guide, and a 1" calibration square.
    """
    if page_size not in PAGE_DIMENSIONS_IN:
        raise ValueError(f"Unsupported page_size: {page_size!r}.")

    border_layer = outermost_shaped_border_layer(doc)
    if border_layer is None:
        raise ValueError(
            "No visible outer BorderLayer with a non-straight edge shape "
            "(Scalloped, Rounded Corners, Wavy, or Sawtooth) found to export."
        )

    spec = border_layer.border_spec
    info = analyze_shaped_border(spec)
    sil = build_shaped_outer_silhouette(spec)
    outer = spec.outer_bounds_in()
    ib = spec.inner_bounds_in

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    writer = QPdfWriter(str(target))
    writer.setResolution(dpi)
    q_size = QPageSize(
        QPageSize.PageSizeId.A4 if page_size == "a4" else QPageSize.PageSizeId.Letter
    )
    writer.setPageLayout(
        QPageLayout(
            q_size,
            QPageLayout.Orientation.Portrait,
            QMarginsF(0, 0, 0, 0),
            QPageLayout.Unit.Inch,
        )
    )
    writer.setCreator("Gracie Blue")
    writer.setTitle(f"{doc.name} — Shaped Border Marking Templates")

    page_w_in, page_h_in = PAGE_DIMENSIONS_IN[page_size]
    usable_w_in = max(1.0, page_w_in - 2.0 * margin_in)
    usable_h_in = max(1.0, page_h_in - 2.0 * margin_in - header_in)

    sil_path = QPainterPath()
    sil_path.addPolygon(_poly_to_qpolygon(sil, float(dpi)))
    sil_path.closeSubpath()

    painter = QPainter(writer)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )
    total_pages = 0
    try:
        # Sheet 1: 1:1 Top-Left Corner Turn Marking Template
        total_pages += 1
        tile_rect = _draw_tile_chrome(
            painter,
            dpi=dpi,
            margin_in=margin_in,
            header_in=header_in,
            tile_w_in=usable_w_in,
            tile_h_in=usable_h_in,
            title=f"{doc.name} — Shaped Border Corner Template ({info.edge_shape.title()})",
            subtitle=(
                f'Corner Turn 1:1 | Depth/Radius: {info.depth_in:g}" | '
                f'Perimeter: {info.perimeter_in:.1f}" '
                f"({'Bias Binding' if info.needs_bias_binding else 'Straight/Angled'}) | "
                "Print at 100%"
            ),
            draw_scale_check=True,
        )
        painter.save()
        painter.setClipRect(tile_rect)
        pad_in = 0.25
        painter.translate(
            tile_rect.left() + (pad_in - outer.x) * dpi,
            tile_rect.top() + (pad_in - outer.y) * dpi,
        )
        # Soft template fill clipped to visible corner region
        painter.setBrush(QBrush(QColor(219, 234, 254, 70)))
        painter.setPen(QPen(QColor("#111827"), max(1.6, dpi / 110.0)))
        painter.drawPath(sil_path)

        # Dashed outer rectangular quilt reference box (pre-trim edge)
        ref_pen = QPen(QColor("#94A3B8"), max(0.9, dpi / 180.0), Qt.PenStyle.DotLine)
        painter.setPen(ref_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(
            QRectF(outer.x * dpi, outer.y * dpi, outer.width * dpi, outer.height * dpi)
        )

        # Dashed inner border seam alignment guide
        inner_pen = QPen(QColor("#2563EB"), max(1.1, dpi / 140.0), Qt.PenStyle.DashLine)
        painter.setPen(inner_pen)
        painter.drawRect(QRectF(ib.x * dpi, ib.y * dpi, ib.width * dpi, ib.height * dpi))

        # 45° corner fold / miter alignment line
        miter_pen = QPen(QColor("#DC2626"), max(1.0, dpi / 150.0), Qt.PenStyle.DashDotLine)
        painter.setPen(miter_pen)
        miter_len = min(usable_w_in, usable_h_in) * 0.7
        painter.drawLine(
            QPointF(outer.x * dpi, outer.y * dpi),
            QPointF((outer.x + miter_len) * dpi, (outer.y + miter_len) * dpi),
        )
        painter.restore()

        # Sheet 2: Straight-Edge Repeat Marking Template (for Scalloped / Wavy / Sawtooth)
        if info.edge_shape in ("scalloped", "wavy", "sawtooth"):
            writer.newPage()
            total_pages += 1
            tile_rect2 = _draw_tile_chrome(
                painter,
                dpi=dpi,
                margin_in=margin_in,
                header_in=header_in,
                tile_w_in=usable_w_in,
                tile_h_in=usable_h_in,
                title=f"{doc.name} — Shaped Border Edge Repeat ({info.edge_shape.title()})",
                subtitle=(
                    f'Horizontal Repeat: {info.horiz_repeat_in:.2f}" ({info.horiz_count}×) | '
                    f'Vertical Repeat: {info.vert_repeat_in:.2f}" ({info.vert_count}×) | '
                    "Align blue dashed line to inner border seam"
                ),
                draw_scale_check=False,
            )
            painter.save()
            painter.setClipRect(tile_rect2)
            # Show the top edge starting right at the first full edge repeat
            start_x = outer.x + info.corner_inset_in
            painter.translate(
                tile_rect2.left() + (0.25 - start_x) * dpi,
                tile_rect2.top() + (0.45 - outer.y) * dpi,
            )
            painter.setBrush(QBrush(QColor(219, 234, 254, 70)))
            painter.setPen(QPen(QColor("#111827"), max(1.6, dpi / 110.0)))
            painter.drawPath(sil_path)

            inner_pen = QPen(QColor("#2563EB"), max(1.1, dpi / 140.0), Qt.PenStyle.DashLine)
            painter.setPen(inner_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(QRectF(ib.x * dpi, ib.y * dpi, ib.width * dpi, ib.height * dpi))

            # Crimson registration ticks at each horizontal repeat boundary
            tick_pen = QPen(QColor("#DC2626"), max(1.2, dpi / 130.0))
            painter.setPen(tick_pen)
            for idx in range(info.horiz_count + 1):
                tx = start_x + idx * info.horiz_repeat_in
                painter.drawLine(
                    QPointF(tx * dpi, (outer.y - 0.12) * dpi),
                    QPointF(tx * dpi, (ib.y + 0.18) * dpi),
                )
            painter.restore()
    finally:
        painter.end()

    return total_pages
