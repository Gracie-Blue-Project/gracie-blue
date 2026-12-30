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

from gracie_blue.geometry.fpp import (
    FPPTemplateGeometry,
    build_fpp_template,
    validate_fpp_section_assembly,
)
from gracie_blue.geometry.grid import map_patch_to_cell
from gracie_blue.models import (
    Block,
    BorderLayer,
    Fabric,
    FPPLayer,
    FPPPiece,
    FPPSection,
    FreeformLayer,
    GridLayer,
    Layer,
    QuiltDocument,
)
from gracie_blue.storage.export._render import (
    PAGE_DIMENSIONS_IN,
    PdfPageSizeName,
    _draw_tile_chrome,
    _poly_to_qpolygon,
    compute_tile_grid,
)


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


def fpp_sections_from_placed_block(
    block: Block,
    width_in: float,
    height_in: float,
    *,
    slot_fabrics: dict[int, str] | None = None,
    patch_overrides: dict[int, str] | None = None,
    id_prefix: str = "fppblk",
    label_prefix: str = "",
) -> list[FPPSection]:
    """Build scaled ``FPPSection``s for a placed FPP ``Block`` at ``width_in × height_in``."""
    if not block.is_fpp or block.fpp_pattern is None:
        return []
    pat = block.fpp_pattern
    sx = max(0.25, float(width_in)) / max(1e-6, float(pat.width_in))
    sy = max(0.25, float(height_in)) / max(1e-6, float(pat.height_in))
    slots = slot_fabrics or {}
    overrides = patch_overrides or {}

    # Map (section_label, piece_number) -> patch_index for resolving patch_overrides
    patch_idx_lookup: dict[tuple[str, int], int] = {
        (p.fpp_section_label, p.fpp_piece_number): p.patch_index
        for p in block.patches
        if p.fpp_section_label and p.fpp_piece_number is not None
    }

    out_sections: list[FPPSection] = []
    for s_idx, src_sec in enumerate(pat.sections, start=1):
        new_pieces: list[FPPPiece] = []
        for p in src_sec.pieces:
            pidx = patch_idx_lookup.get((src_sec.label, p.piece_number))
            fab_id = p.fabric_id
            if pidx is not None and pidx in overrides:
                fab_id = overrides[pidx]
            elif p.color_slot in slots:
                fab_id = slots[p.color_slot]
            new_pieces.append(
                FPPPiece(
                    piece_number=p.piece_number,
                    points=list(p.points),
                    color_slot=p.color_slot,
                    fabric_id=fab_id,
                    label=p.label,
                    fussy_cut=p.fussy_cut,
                )
            )
        sec_label = f"{label_prefix}{src_sec.label}" if label_prefix else src_sec.label
        out_sections.append(
            FPPSection(
                id=f"{id_prefix}_{s_idx}_{src_sec.id}",
                label=sec_label,
                x_in=src_sec.x_in * sx,
                y_in=src_sec.y_in * sy,
                width_in=max(0.25, src_sec.width_in * sx),
                height_in=max(0.25, src_sec.height_in * sy),
                rotation_deg=src_sec.rotation_deg,
                pieces=new_pieces,
            )
        )
    return out_sections


def _resolve_fpp_sections(
    doc: QuiltDocument,
    *,
    fpp_layer_id: str | None = None,
    fpp_section_id: str | None = None,
) -> list[tuple[Layer, FPPSection]]:
    sections: list[tuple[Layer, FPPSection]] = []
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

    if fpp_layer_id is not None or fpp_section_id is not None:
        return sections

    # Also include deduplicated FPP Blocks placed on Grid, Modular, Freeform, and Border layers
    seen_specs: set[tuple[str, float, float]] = set()
    placed_entries: list[
        tuple[Layer, Block, float, float, dict[int, str], dict[int, str]]
    ] = []

    def _record_block(
        layer: Layer,
        block_key: str | None,
        w_in: float,
        h_in: float,
        slot_fabrics: dict[int, str] | None = None,
        patch_overrides: dict[int, str] | None = None,
    ) -> None:
        if not block_key:
            return
        blk = doc.blocks.get(block_key)
        if blk is None or not blk.is_fpp or blk.fpp_pattern is None:
            return
        sig = (block_key, round(w_in, 3), round(h_in, 3))
        if sig in seen_specs:
            return
        seen_specs.add(sig)
        placed_entries.append(
            (layer, blk, w_in, h_in, slot_fabrics or {}, patch_overrides or {})
        )

    for layer in doc.layers:
        if not layer.visible:
            continue
        if isinstance(layer, GridLayer):
            for cell in layer.cells.values():
                eff_w, eff_h = cell.effective_size_in(
                    layer.grid_spec.cell_width_in,
                    layer.grid_spec.cell_height_in,
                )
                _record_block(
                    layer,
                    cell.block_key,
                    eff_w,
                    eff_h,
                    cell.slot_fabrics,
                    cell.patch_overrides,
                )
            for fb in layer.modular_blocks:
                _record_block(
                    layer,
                    fb.block_key,
                    fb.width_in * fb.scale,
                    fb.height_in * fb.scale,
                    fb.slot_fabrics,
                    fb.patch_overrides,
                )
        elif isinstance(layer, FreeformLayer):
            for fb in layer.blocks:
                _record_block(
                    layer,
                    fb.block_key,
                    fb.width_in * fb.scale,
                    fb.height_in * fb.scale,
                    fb.slot_fabrics,
                    fb.patch_overrides,
                )
        elif isinstance(layer, BorderLayer) and layer.border_spec.fill_mode == "pieced":
            spec = layer.border_spec
            num_rows = max(1, int(spec.pieced_rows))
            tb_widths = [w for w in (spec.widths_in.top, spec.widths_in.bottom) if w > 0]
            lr_widths = [w for w in (spec.widths_in.left, spec.widths_in.right) if w > 0]
            tb_band = (tb_widths[0] / num_rows) if tb_widths else None
            lr_band = (lr_widths[0] / num_rows) if lr_widths else None
            distinct_bands: list[float] = []
            for b in (tb_band, lr_band):
                if b is not None and all(abs(b - prev) > 1e-3 for prev in distinct_bands):
                    distinct_bands.append(b)
            if not distinct_bands:
                distinct_bands = [spec.pieced_unit_length_in]
            for bh in distinct_bands:
                _record_block(
                    layer,
                    spec.pieced_block_key,
                    spec.pieced_unit_length_in,
                    bh,
                    spec.pieced_slot_fabrics,
                )
                _record_block(
                    layer,
                    spec.pieced_center_block_key,
                    spec.pieced_unit_length_in,
                    bh,
                    spec.pieced_slot_fabrics,
                )
            cw_corner = lr_band if lr_band is not None else distinct_bands[0]
            ch_corner = tb_band if tb_band is not None else distinct_bands[0]
            _record_block(
                layer,
                spec.cornerstone_block_key,
                cw_corner,
                ch_corner,
                spec.pieced_slot_fabrics,
            )

    multi_distinct = (len(sections) > 0 and len(placed_entries) > 0) or len(placed_entries) > 1
    for idx, (layer, blk, w_in, h_in, slots, overrides) in enumerate(placed_entries, start=1):
        prefix = f"{blk.name} — " if multi_distinct else ""
        for sec in fpp_sections_from_placed_block(
            blk,
            w_in,
            h_in,
            slot_fabrics=slots,
            patch_overrides=overrides,
            id_prefix=f"placed_{idx}",
            label_prefix=prefix,
        ):
            sections.append((layer, sec))

    return sections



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
        quad = sec.section_quad_in()
        if sec.pieces:
            world_pts = [pt for p in sec.pieces for pt in map_patch_to_cell(p.points, quad)]
            xs = [pt[0] for pt in world_pts]
            ys = [pt[1] for pt in world_pts]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            cx = (min_x + max_x) * 0.5
            cy = (min_y + max_y) * 0.5
            sw = max(0.25, max_x - min_x)
            sh = max(0.25, max_y - min_y)
        else:
            xs = [pt[0] for pt in quad]
            ys = [pt[1] for pt in quad]
            cx = (min(xs) + max(xs)) * 0.5
            cy = (min(ys) + max(ys)) * 0.5
            sw = max(0.25, max(xs) - min(xs))
            sh = max(0.25, max(ys) - min(ys))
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
        solved_steps: list[str] | None = None
        if not custom_join_steps and 1 < len(sections) <= 12:
            world_pieces = [
                (sec.label, map_patch_to_cell(p.points, sec.section_quad_in()))
                for sec in sections
                for p in sec.pieces
            ]
            asm = validate_fpp_section_assembly(
                world_pieces,
                section_order=[sec.label for sec in sections],
            )
            if asm.is_valid and asm.steps:
                solved_steps = [
                    f"{step.description} along straight seam ({sa_str} SA)."
                    for step in asm.steps
                ]

        active_steps = custom_join_steps or solved_steps
        if active_steps:
            header = (
                f"STEP 2 — JOIN ORGANIC SECTIONS IN ZERO-Y-SEAM ORDER ({sa_str} SA):"
                if custom_join_steps
                else f"STEP 2 — JOIN SECTIONS IN ZERO-Y-SEAM ORDER ({sa_str} SA):"
            )
            lines.append(header)
            for idx, step in enumerate(active_steps, start=1):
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

    # Compute combined world bounding box across all sections (honoring rotation_deg)
    world_xs: list[float] = []
    world_ys: list[float] = []
    for sec in sections:
        quad = sec.section_quad_in()
        if sec.pieces:
            for p in sec.pieces:
                for wx, wy in map_patch_to_cell(p.points, quad):
                    world_xs.append(wx)
                    world_ys.append(wy)
        else:
            for wx, wy in quad:
                world_xs.append(wx)
                world_ys.append(wy)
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
        quad = sec.section_quad_in()
        sec_xs: list[float] = []
        sec_ys: list[float] = []
        for piece in sorted(sec.pieces, key=lambda x: x.piece_number):
            pts_px = [
                QPointF(
                    ox + (wx - min_wx) * key_scale,
                    oy + (wy - min_wy) * key_scale,
                )
                for (wx, wy) in map_patch_to_cell(piece.points, quad)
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
        from gracie_blue.storage.export._render import _ensure_gui_app

        _ensure_gui_app()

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
                    tile_rect = QRectF(
                        margin_in * dpi,
                        (margin_in + header_in) * dpi,
                        tile_w * dpi,
                        tile_h * dpi,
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
                    _draw_tile_chrome(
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
                        overlap_in=overlap_in,
                        tile_row=row,
                        tile_col=col,
                        tile_rows=rows,
                        tile_cols=cols,
                    )
    finally:
        painter.end()

    return total_pages
