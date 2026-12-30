from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import (
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
)

from gracie_blue.geometry.fpp import (
    build_fpp_template,
)
from gracie_blue.models import (
    QuiltDocument,
)
from gracie_blue.storage.export._render import (
    PAGE_DIMENSIONS_IN,
    PdfPageSizeName,
    _collect_render_groups,
    _draw_tile_chrome,
    _ensure_gui_app,
    _paint_quilt_groups,
    _tile_rect_px,
    compute_tile_grid,
)
from gracie_blue.storage.export.fpp_pdf import (
    _paint_fpp_assembly_guide_pages,
    _paint_fpp_template,
    _resolve_fpp_sections,
)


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
    _ensure_gui_app()
    dpi = 300.0
    qt_page_id = (
        QPageSize.PageSizeId.Letter if page_size == "letter" else QPageSize.PageSizeId.A4
    )

    target_sections = []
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
                        _draw_tile_chrome(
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
                            overlap_in=overlap_in,
                            tile_row=row,
                            tile_col=col,
                            tile_rows=rows,
                            tile_cols=cols,
                        )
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
                        tile_rect.left() - col * step_x * dpi,
                        tile_rect.top() - row * step_y * dpi,
                    )
                    _paint_quilt_groups(
                        painter,
                        doc,
                        groups,
                        scale_px_per_in=dpi,
                        seam_line_px=2.0,
                        include_quilting_overlay=True,
                    )
                    painter.restore()
                    _draw_tile_chrome(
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
                        overlap_in=overlap_in,
                        tile_row=row,
                        tile_col=col,
                        tile_rows=rows,
                        tile_cols=cols,
                    )
    finally:
        painter.end()

    return total_pages
