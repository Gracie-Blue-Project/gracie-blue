from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
    QPolygonF,
)

from gracie_blue.geometry.block_builder import polygon_interior_point
from gracie_blue.geometry.grid import (
    TEMPLATE_GRID_TYPES,
    SpecialtyGridTemplate,
    build_specialty_grid_templates,
    create_grid_geometry,
)
from gracie_blue.models import (
    GridLayer,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.storage.export._render import (
    PAGE_DIMENSIONS_IN,
    PdfPageSizeName,
    _draw_tile_chrome,
    _ensure_gui_app,
    _tile_rect_px,
    compute_tile_grid,
)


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

    _ensure_gui_app()
    sa = max(0.0, float(doc.seam_allowance_in))
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    entries: list[tuple[str, SpecialtyGridTemplate, int]] = []
    for layer in doc.layers:
        if not layer.visible or not isinstance(layer, GridLayer):
            continue
        if layer.grid_spec.grid_type not in TEMPLATE_GRID_TYPES:
            continue
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        all_keys = list(layer.cells.keys()) if layer.cells else list(geom.all_cell_keys())
        total_cells = len(all_keys)
        for tmpl in build_specialty_grid_templates(layer.grid_spec, seam_allowance_in=sa):
            if layer.grid_spec.grid_type == "wedding_ring":
                lbl = tmpl.label
                if "Center" in lbl:
                    count = sum(1 for k in all_keys if k.startswith("c:"))
                elif "Melon" in lbl:
                    count = sum(1 for k in all_keys if k.startswith(("mh:", "mv:")))
                elif "Arc Wedge" in lbl:
                    count = sum(1 for k in all_keys if k.startswith("a"))
                elif "Cornerstone" in lbl:
                    count = sum(1 for k in all_keys if k.startswith("x:"))
                else:
                    count = total_cells
                entries.append((layer.name, tmpl, count))
            else:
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
            max_row_x = usable_w_in - 1.35 if cy < 1.35 else usable_w_in - 0.1
            if cx + bw > max_row_x:
                if cx > 0.16:
                    cx = 0.15
                    cy += row_h + gap_in
                    row_h = 0.0
                elif cy < 1.35:
                    cy = 1.35
            if cy > 0.16 and cy + bh > usable_h_in - 0.1:
                packed_pages.append(cur)
                cur = []
                cx = 0.15
                cy = 1.35 if bw > (usable_w_in - 1.5) else 0.15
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
            tile_rect = _tile_rect_px(
                dpi=dpi,
                margin_in=margin_in,
                header_in=header_in,
                tile_w_in=usable_w_in,
                tile_h_in=usable_h_in,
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
            _draw_tile_chrome(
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
                    _paint_specialty_template(
                        painter,
                        tmpl,
                        seam_allowance_in=sa,
                        dpi=dpi,
                        layer_name=lname,
                        piece_count=cnt,
                    )
                    painter.restore()
                    _draw_tile_chrome(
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
                        overlap_in=overlap_in,
                        tile_row=row,
                        tile_col=col,
                        tile_rows=rows,
                        tile_cols=cols,
                    )
    finally:
        painter.end()

    return total_pages
