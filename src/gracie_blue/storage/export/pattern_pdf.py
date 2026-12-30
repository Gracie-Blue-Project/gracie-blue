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
)

from gracie_blue.models import (
    QuiltDocument,
)
from gracie_blue.storage.export._render import (
    FALLBACK_FABRIC_HEX,
    PAGE_DIMENSIONS_IN,
    PdfPageSizeName,
    _collect_render_groups,
    _paint_quilt_groups,
)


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
    from gracie_blue.operations.yardage import (
        build_wof_cutting_diagram,
        estimate_yardage,
        format_yardage_fraction,
    )

    if QGuiApplication.instance() is None:
        from gracie_blue.storage.export._render import _ensure_gui_app

        _ensure_gui_app()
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
        _paint_quilt_groups(
            painter,
            doc,
            groups,
            scale_px_per_in=overview_scale,
            seam_line_px=max(0.6, 0.55 * scale_pt),
            include_quilting_overlay=True,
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

        truncated_fabrics = 0
        for e_idx, entry in enumerate(report.entries):
            if tbl_y + row_h > top_px + content_h - 54.0 * scale_pt:
                truncated_fabrics = len(report.entries) - e_idx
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

        if truncated_fabrics > 0:
            painter.setPen(QPen(QColor("#6B7280")))
            painter.drawText(
                QRectF(col_xs[0], tbl_y, content_w, row_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"… {truncated_fabrics} more fabric(s) — see cutting list pages",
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

        # ---- Optional Smart Rotary Sub-Cut & Speed-Piecing Shortcuts Page ----
        from gracie_blue.operations.rotary_subcuts import analyze_rotary_subcuts

        subcuts = analyze_rotary_subcuts(doc)
        if subcuts:
            writer.newPage()
            total_pages += 1
            painter.setFont(sec_font)
            painter.setPen(QPen(QColor("#111827")))
            painter.drawText(
                QRectF(left_px, top_px, content_w, 18.0 * scale_pt),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                f"{doc.name} — Rotary Sub-Cut & Speed-Piecing Shortcuts (Page {total_pages})",
            )
            sy = top_px + 28.0 * scale_pt
            sub_title_font = QFont("Sans Serif")
            sub_title_font.setPointSizeF(9.5)
            sub_title_font.setBold(True)
            sub_body_font = QFont("Sans Serif")
            sub_body_font.setPointSizeF(8.2)
            for rec in subcuts:
                if sy + 46.0 * scale_pt > top_px + content_h:
                    writer.newPage()
                    total_pages += 1
                    sy = top_px + 12.0 * scale_pt
                painter.setFont(sub_title_font)
                painter.setPen(QPen(QColor("#111827")))
                painter.drawText(
                    QRectF(left_px, sy, content_w, 15.0 * scale_pt),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"{rec.title} — Need {rec.yield_count} (makes {rec.total_yield})",
                )
                sy += 15.5 * scale_pt
                painter.setFont(sub_body_font)
                painter.setPen(QPen(QColor("#374151")))
                detail = rec.instruction
                if rec.magic_8_note:
                    detail = f"{detail}  |  {rec.magic_8_note}"
                painter.drawText(
                    QRectF(
                        left_px + 8.0 * scale_pt,
                        sy,
                        content_w - 8.0 * scale_pt,
                        28.0 * scale_pt,
                    ),
                    Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignTop
                    | Qt.TextFlag.TextWordWrap,
                    detail,
                )
                sy += 34.0 * scale_pt
    finally:
        painter.end()

    return total_pages
