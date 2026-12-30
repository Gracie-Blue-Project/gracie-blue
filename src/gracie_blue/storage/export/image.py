from __future__ import annotations

import copy
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QPainter,
)

from gracie_blue.geometry.borders import (
    document_outer_silhouette_in,
)
from gracie_blue.models import (
    QuiltDocument,
)
from gracie_blue.storage.export._render import (
    _collect_render_groups,
    _fabric_hex,
    _paint_quilt_groups,
)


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
    if doc.quilting_overlay.enabled:
        from gracie_blue.geometry.quilting import build_quilting_paths

        q_paths = build_quilting_paths(doc.width_in, doc.height_in, doc.quilting_overlay)
        if q_paths:
            q_color = QColor(doc.quilting_overlay.thread_color_hex)
            q_hex = q_color.name().upper() if q_color.isValid() else "#FFFFFF"
            q_op = max(0.0, min(1.0, float(doc.quilting_overlay.opacity)))
            lines.append(
                f'  <g id="quilting-overlay" fill="none" stroke="{q_hex}" '
                f'stroke-width="0.03" stroke-dasharray="0.18 0.14" opacity="{q_op:.3f}">'
            )
            for poly in q_paths:
                if len(poly) >= 2:
                    pts_str = " ".join(f"{x:.4f},{y:.4f}" for x, y in poly)
                    lines.append(f'    <polyline points="{pts_str}" />')
            lines.append("  </g>")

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
        is_bg = group.layer_type == "background"
        stroke_attr = (
            'stroke="none"'
            if is_bg
            else 'stroke="#24272B" stroke-width="0.035" stroke-linejoin="miter"'
        )
        for rpoly in group.polygons:
            fill_hex = _fabric_hex(rpoly.fabric)
            if rpoly.holes:
                subpaths = [
                    "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in rpoly.points) + " Z"
                ]
                for hole in rpoly.holes:
                    if len(hole) >= 3:
                        subpaths.append(
                            "M " + " L ".join(f"{x:.4f},{y:.4f}" for x, y in hole) + " Z"
                        )
                d_attr = " ".join(subpaths)
                lines.append(
                    f'    <path d="{d_attr}" fill-rule="evenodd" fill="{fill_hex}" '
                    f"{stroke_attr} />"
                )
            else:
                pts_str = " ".join(f"{x:.4f},{y:.4f}" for x, y in rpoly.points)
                lines.append(
                    f'    <polygon points="{pts_str}" fill="{fill_hex}" '
                    f"{stroke_attr} />"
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

    if doc.quilting_overlay.enabled:
        from gracie_blue.geometry.quilting import build_quilting_paths

        q_paths = build_quilting_paths(doc.width_in, doc.height_in, doc.quilting_overlay)
        if q_paths:
            q_color = QColor(doc.quilting_overlay.thread_color_hex)
            q_hex = q_color.name().upper() if q_color.isValid() else "#FFFFFF"
            q_op = max(0.0, min(1.0, float(doc.quilting_overlay.opacity)))
            lines.append(
                f'  <g id="quilting-overlay" fill="none" stroke="{q_hex}" '
                f'stroke-width="0.03" stroke-dasharray="0.18 0.14" opacity="{q_op:.3f}">'
            )
            for poly in q_paths:
                if len(poly) >= 2:
                    pts_str = " ".join(f"{x:.4f},{y:.4f}" for x, y in poly)
                    lines.append(f'    <polyline points="{pts_str}" />')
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
    fabric_realism: bool = False,
) -> tuple[int, int]:
    """Export the full quilt design to a raster PNG at the requested DPI."""
    if dpi < 10 or dpi > 600:
        raise ValueError("dpi must be between 10 and 600.")

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    px_w = max(1, round(doc.width_in * dpi))
    px_h = max(1, round(doc.height_in * dpi))
    image = QImage(px_w, px_h, QImage.Format.Format_ARGB32)
    dpm = round(dpi / 0.0254)
    image.setDotsPerMeterX(dpm)
    image.setDotsPerMeterY(dpm)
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
            include_quilting_overlay=True,
            fabric_realism=fabric_realism,
        )
    finally:
        painter.end()

    if not image.save(str(target), "PNG"):
        raise OSError(f"Failed to write PNG image to {target}.")
    return (px_w, px_h)


def render_quilt_thumbnail(
    doc: QuiltDocument,
    *,
    max_px: int = 320,
    show_grid_lines: bool = False,
    show_fpp_numbers: bool = False,
    grayscale: bool = False,
) -> QImage:
    """Render an in-memory QImage thumbnail of a QuiltDocument (optionally grayscale)."""
    side = max(48, int(max_px))
    w_in = max(1.0, float(doc.width_in))
    h_in = max(1.0, float(doc.height_in))
    scale = side / max(w_in, h_in)
    px_w = max(1, round(w_in * scale))
    px_h = max(1, round(h_in * scale))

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
            scale_px_per_in=scale,
            seam_line_px=max(0.75, scale / 80.0),
        )
    finally:
        painter.end()

    if grayscale:
        return image.convertToFormat(QImage.Format.Format_Grayscale8)
    return image


def render_colorway_thumbnail(
    doc: QuiltDocument,
    colorway_id: str | None,
    *,
    max_px: int = 320,
    grayscale: bool = False,
) -> QImage:
    """Render a QImage thumbnail for either the live quilt or a saved ColorwayVariation."""
    if colorway_id is None:
        return render_quilt_thumbnail(doc, max_px=max_px, grayscale=grayscale)
    from gracie_blue.operations.colorways import apply_colorway

    scratch = copy.deepcopy(doc)
    apply_colorway(scratch, colorway_id)
    return render_quilt_thumbnail(scratch, max_px=max_px, grayscale=grayscale)
