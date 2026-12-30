from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
    QPolygonF,
)
from shapely.geometry import Polygon as ShapelyPolygon

from gracie_blue.geometry.block_builder import polygon_interior_point
from gracie_blue.geometry.fpp import (
    offset_polygon_outward,
)
from gracie_blue.models import (
    FreeformLayer,
    Point,
    QuiltDocument,
)
from gracie_blue.storage.export._render import (
    FALLBACK_FABRIC_HEX,
    PAGE_DIMENSIONS_IN,
    PdfPageSizeName,
    _draw_tile_chrome,
    _ensure_gui_app,
    _poly_to_qpolygon,
    _tile_rect_px,
    compute_tile_grid,
)


def _hole_safe_label_point(
    outer: list[Point],
    holes: tuple[tuple[Point, ...], ...],
) -> Point:
    if not holes:
        return polygon_interior_point(outer)
    try:
        sp = ShapelyPolygon(outer, [list(h) for h in holes if len(h) >= 3])
        if not sp.is_valid:
            sp = sp.buffer(0)
        if not sp.is_empty:
            pt = sp.representative_point()
            return (float(pt.x), float(pt.y))
    except Exception:
        pass
    return polygon_interior_point(outer)


def _shapely_outward_offset(local: list[Point], sa: float) -> list[Point]:
    if sa <= 1e-6 or len(local) < 3:
        return list(local)
    sp = ShapelyPolygon(local)
    if not sp.is_valid:
        sp = sp.buffer(0)
    buf = sp.buffer(sa, join_style="mitre", mitre_limit=3.0)
    if hasattr(buf, "geoms"):
        polys = [g for g in buf.geoms if g.geom_type == "Polygon" and not g.is_empty]
        buf = max(polys, key=lambda g: g.area) if polys else ShapelyPolygon()
    if buf.geom_type == "Polygon" and not buf.is_empty:
        coords = list(buf.exterior.coords)
        if len(coords) > 1 and coords[0] == coords[-1]:
            coords = coords[:-1]
        if len(coords) >= 3:
            return [(float(px), float(py)) for px, py in coords]
    return offset_polygon_outward(local, sa)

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
    world_holes_in: tuple[tuple[Point, ...], ...] = ()
    finished_holes_local_in: tuple[tuple[Point, ...], ...] = ()
    cut_holes_local_in: tuple[tuple[Point, ...], ...] = ()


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
            raw_holes_local = [
                [(x - min_x, y - min_y) for x, y in hole]
                for hole in poly.world_holes()
                if len(hole) >= 3
            ]
            fin_holes: list[tuple[Point, ...]] = []
            cut_holes: list[tuple[Point, ...]] = []
            if mode == "fusible":
                # Mirror horizontally so tracing onto fusible web irons right-side-up
                local = [(w_in - x, y) for x, y in local]
                local.reverse()
                cut_local = list(local)
                for h_ring in raw_holes_local:
                    mirrored_h = [(w_in - x, y) for x, y in h_ring]
                    mirrored_h.reverse()
                    fin_holes.append(tuple(mirrored_h))
                    cut_holes.append(tuple(mirrored_h))
                box_w, box_h = w_in, h_in
            else:
                sa = max(0.0, float(turn_under_in))
                cut_raw = _shapely_outward_offset(local, sa) if sa > 1e-6 else list(local)
                cxs = [p[0] for p in cut_raw]
                cys = [p[1] for p in cut_raw]
                c_min_x, c_min_y = min(cxs), min(cys)
                local = [(x - c_min_x, y - c_min_y) for x, y in local]
                cut_local = [(x - c_min_x, y - c_min_y) for x, y in cut_raw]
                for h_ring in raw_holes_local:
                    shifted_h = [(x - c_min_x, y - c_min_y) for x, y in h_ring]
                    fin_holes.append(tuple(shifted_h))
                    if sa > 1e-6:
                        sp_h = ShapelyPolygon(shifted_h)
                        if not sp_h.is_valid:
                            sp_h = sp_h.buffer(0)
                        shrunk = sp_h.buffer(-sa)
                        if shrunk.geom_type == "Polygon" and not shrunk.is_empty:
                            coords = list(shrunk.exterior.coords)[:-1]
                            if len(coords) >= 3:
                                cut_holes.append(
                                    tuple((float(px), float(py)) for px, py in coords)
                                )
                    else:
                        cut_holes.append(tuple(shifted_h))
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
                    world_holes_in=tuple(
                        tuple(h) for h in poly.world_holes() if len(h) >= 3
                    ),
                    finished_holes_local_in=tuple(fin_holes),
                    cut_holes_local_in=tuple(cut_holes),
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
    _ensure_gui_app()
    has_gui = QGuiApplication.instance() is not None

    if mode == "needle_turn" and turn_under_in > 1e-6:
        cut_pen = QPen(QColor("#4B5563"), max(1.4, dpi * 0.011), Qt.PenStyle.DashLine)
        painter.save()
        painter.setPen(cut_pen)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        if piece.cut_holes_local_in:
            cut_path = QPainterPath()
            cut_path.setFillRule(Qt.FillRule.OddEvenFill)
            cut_path.addPolygon(_poly_to_qpolygon(piece.cut_local_in, dpi))
            for h_ring in piece.cut_holes_local_in:
                cut_path.addPolygon(_poly_to_qpolygon(list(h_ring), dpi))
            painter.drawPath(cut_path)
        else:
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
    if piece.finished_holes_local_in:
        fin_path = QPainterPath()
        fin_path.setFillRule(Qt.FillRule.OddEvenFill)
        fin_path.addPolygon(_poly_to_qpolygon(piece.finished_local_in, dpi))
        for h_ring in piece.finished_holes_local_in:
            fin_path.addPolygon(_poly_to_qpolygon(list(h_ring), dpi))
        painter.drawPath(fin_path)
    else:
        painter.drawPolygon(_poly_to_qpolygon(piece.finished_local_in, dpi))

    if has_gui:
        lx_in, ly_in = _hole_safe_label_point(
            piece.finished_local_in, piece.finished_holes_local_in
        )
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
    _ensure_gui_app()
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
                if piece.world_holes_in:
                    diag_path = QPainterPath()
                    diag_path.setFillRule(Qt.FillRule.OddEvenFill)
                    diag_path.addPolygon(qpoly)
                    for h_ring in piece.world_holes_in:
                        diag_path.addPolygon(
                            QPolygonF(
                                [QPointF(ox + x * scale, oy + y * scale) for x, y in h_ring]
                            )
                        )
                    painter.drawPath(diag_path)
                else:
                    painter.drawPolygon(qpoly)

                if has_gui:
                    ix, iy = _hole_safe_label_point(
                        piece.world_points_in, piece.world_holes_in
                    )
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
                max_y = top_px + content_h - 0.25 * dpi
                painter.setFont(f_row)
                truncated = 0
                for p_i, piece in enumerate(pieces):
                    if tbl_y + row_h > max_y:
                        truncated = len(pieces) - p_i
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
                if truncated > 0:
                    painter.setPen(QColor("#6B7280"))
                    painter.drawText(
                        QRectF(left_px + 0.04 * dpi, tbl_y, content_w, row_h),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        f"… {truncated} more piece(s)",
                    )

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
                if cur_x + p.box_w_in > max_row_x:
                    if cur_x > 0.16:
                        cur_x = 0.15
                        cur_y += shelf_h + pad_in
                        shelf_h = 0.0
                    elif cur_y < 1.35:
                        # First-in-row piece wider than top-right safe band: push below scale box
                        cur_y = 1.35
                if cur_y + p.box_h_in > usable_h_in - 0.15 and cur_page:
                    packed_pages.append(cur_page)
                    cur_page = []
                    cur_x = 0.15
                    cur_y = 1.35 if p.box_w_in > (usable_w_in - 1.5) else 0.15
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
            tile_rect = _tile_rect_px(
                dpi=dpi,
                margin_in=margin_in,
                header_in=header_in,
                tile_w_in=usable_w_in,
                tile_h_in=usable_h_in,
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
            _draw_tile_chrome(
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
                    tile_rect = _tile_rect_px(
                        dpi=dpi,
                        margin_in=margin_in,
                        header_in=header_in,
                        tile_w_in=tile_w,
                        tile_h_in=tile_h,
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
                    _draw_tile_chrome(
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
                        overlap_in=overlap_in,
                        tile_row=row,
                        tile_col=col,
                        tile_rows=rows,
                        tile_cols=cols,
                    )
    finally:
        painter.end()

    return total_pages
