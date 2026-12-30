from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
)

from gracie_blue.geometry.borders import (
    analyze_shaped_border,
    build_shaped_outer_silhouette,
    outermost_shaped_border_layer,
)
from gracie_blue.models import (
    QuiltDocument,
)
from gracie_blue.storage.export._render import (
    PAGE_DIMENSIONS_IN,
    PdfPageSizeName,
    _draw_tile_chrome,
    _ensure_gui_app,
    _poly_to_qpolygon,
    _tile_rect_px,
)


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

    _ensure_gui_app()
    painter = QPainter(writer)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )
    total_pages = 0
    try:
        # Sheet 1: 1:1 Top-Left Corner Turn Marking Template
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
        _draw_tile_chrome(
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

        # Sheet 2: Horizontal Edge Repeat Marking Template (for Scalloped / Wavy / Sawtooth)
        if info.edge_shape in ("scalloped", "wavy", "sawtooth"):
            writer.newPage()
            total_pages += 1
            tile_rect2 = _tile_rect_px(
                dpi=dpi,
                margin_in=margin_in,
                header_in=header_in,
                tile_w_in=usable_w_in,
                tile_h_in=usable_h_in,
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
            _draw_tile_chrome(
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

            # Sheet 3: Vertical Edge Repeat Template when H & V repeats differ on rectangles
            if abs(info.horiz_repeat_in - info.vert_repeat_in) > 0.02 and info.vert_count > 0:
                writer.newPage()
                total_pages += 1
                tile_rect3 = _tile_rect_px(
                    dpi=dpi,
                    margin_in=margin_in,
                    header_in=header_in,
                    tile_w_in=usable_w_in,
                    tile_h_in=usable_h_in,
                )
                painter.save()
                painter.setClipRect(tile_rect3)
                start_y = outer.y + info.corner_inset_in
                painter.translate(
                    tile_rect3.left() + (0.45 - outer.x) * dpi,
                    tile_rect3.top() + (0.25 - start_y) * dpi,
                )
                painter.setBrush(QBrush(QColor(219, 234, 254, 70)))
                painter.setPen(QPen(QColor("#111827"), max(1.6, dpi / 110.0)))
                painter.drawPath(sil_path)

                inner_pen = QPen(QColor("#2563EB"), max(1.1, dpi / 140.0), Qt.PenStyle.DashLine)
                painter.setPen(inner_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(QRectF(ib.x * dpi, ib.y * dpi, ib.width * dpi, ib.height * dpi))

                tick_pen = QPen(QColor("#DC2626"), max(1.2, dpi / 130.0))
                painter.setPen(tick_pen)
                for idx in range(info.vert_count + 1):
                    ty = start_y + idx * info.vert_repeat_in
                    painter.drawLine(
                        QPointF((outer.x - 0.12) * dpi, ty * dpi),
                        QPointF((ib.x + 0.18) * dpi, ty * dpi),
                    )
                painter.restore()
                _draw_tile_chrome(
                    painter,
                    dpi=dpi,
                    margin_in=margin_in,
                    header_in=header_in,
                    tile_w_in=usable_w_in,
                    tile_h_in=usable_h_in,
                    title=(
                        f"{doc.name} — Shaped Border Vertical Repeat ({info.edge_shape.title()})"
                    ),
                    subtitle=(
                        f'Vertical Repeat: {info.vert_repeat_in:.2f}" ({info.vert_count}×) | '
                        "Align blue dashed line to inner border seam"
                    ),
                    draw_scale_check=False,
                )
    finally:
        painter.end()

    return total_pages
