from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from xml.sax.saxutils import escape

from gracie_blue.models import Point, QuiltDocument
from gracie_blue.operations.cut_nesting import (
    CutSheetConfig,
    NestedCutPlan,
    NestedCutSheet,
    build_nested_cut_plan,
)

CUT_COLOR_HEX = "#FF0000"
SCORE_COLOR_HEX = "#0000FF"
CALIBRATION_COLOR_HEX = "#00AA00"
LABEL_COLOR_HEX = "#111827"


def _slugify(name: str, fallback: str = "item") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_").lower()
    return cleaned or fallback


def _svg_path_d(outer: list[Point], holes: tuple[tuple[Point, ...], ...]) -> str:
    rings = [outer] + [list(h) for h in holes if len(h) >= 3]
    parts: list[str] = []
    for ring in rings:
        if len(ring) < 3:
            continue
        coords = " L ".join(f"{x:.4f},{y:.4f}" for x, y in ring)
        parts.append(f"M {coords} Z")
    return " ".join(parts)


def build_cut_sheet_svg(sheet: NestedCutSheet, *, config: CutSheetConfig) -> str:
    """Render one NestedCutSheet to a physical-inch, color-coded laser/plotter SVG."""
    w = sheet.sheet_width_in
    h = sheet.sheet_height_in
    m = sheet.margin_in
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w:.4f}in" height="{h:.4f}in" viewBox="0 0 {w:.4f} {h:.4f}">'
        ),
        (
            f"  <title>{escape(sheet.fabric_name)} — Sheet {sheet.sheet_index} "
            f"({len(sheet.pieces)} pieces, {sheet.utilization_pct:.1f}% util)</title>"
        ),
        '  <g id="sheet-boundary">',
        (
            f'    <rect x="0" y="0" width="{w:.4f}" height="{h:.4f}" '
            f'fill="none" stroke="#9CA3AF" stroke-width="0.012" />'
        ),
    ]
    if m > 1e-6 and w > 2 * m and h > 2 * m:
        lines.append(
            f'    <rect x="{m:.4f}" y="{m:.4f}" '
            f'width="{w - 2 * m:.4f}" height="{h - 2 * m:.4f}" '
            f'fill="none" stroke="#CBD5E1" stroke-width="0.008" stroke-dasharray="0.15 0.15" />'
        )
    lines.append("  </g>")

    if sheet.calibration_rect_in is not None:
        cx, cy, cw, ch = sheet.calibration_rect_in
        lines.append('  <g id="calibration">')
        lines.append(
            f'    <rect x="{cx:.4f}" y="{cy:.4f}" width="{cw:.4f}" height="{ch:.4f}" '
            f'fill="none" stroke="{CALIBRATION_COLOR_HEX}" stroke-width="0.010" />'
        )
        lines.append(
            f'    <text x="{cx + cw * 0.5:.4f}" y="{cy + ch * 0.5:.4f}" '
            f'text-anchor="middle" dominant-baseline="central" font-family="sans-serif" '
            f'font-size="0.18" fill="{CALIBRATION_COLOR_HEX}">1 in</text>'
        )
        lines.append("  </g>")

    if config.include_score_lines:
        lines.append('  <g id="score-seam-lines">')
        for piece in sheet.pieces:
            d = _svg_path_d(piece.score_outline_in, piece.score_holes_in)
            if d:
                lines.append(
                    f'    <path d="{d}" fill="none" stroke="{SCORE_COLOR_HEX}" '
                    f'stroke-width="0.008" stroke-dasharray="0.06 0.04" />'
                )
        lines.append("  </g>")

    lines.append('  <g id="cut-lines">')
    for piece in sheet.pieces:
        d = _svg_path_d(piece.cut_outline_in, piece.cut_holes_in)
        if d:
            lines.append(
                f'    <path id="{escape(piece.piece_id)}" d="{d}" fill="none" '
                f'stroke="{CUT_COLOR_HEX}" stroke-width="0.004" />'
            )
    lines.append("  </g>")

    if config.include_labels:
        lines.append('  <g id="labels">')
        for piece in sheet.pieces:
            lx, ly = piece.label_pos_in
            pw = piece.bounds_in[2] - piece.bounds_in[0]
            ph = piece.bounds_in[3] - piece.bounds_in[1]
            font_in = max(0.11, min(0.24, min(pw, ph) * 0.16))
            lines.append(
                f'    <text x="{lx:.4f}" y="{ly:.4f}" text-anchor="middle" '
                f'dominant-baseline="central" font-family="sans-serif" '
                f'font-size="{font_in:.3f}" fill="{LABEL_COLOR_HEX}">'
                f"{escape(piece.label)}</text>"
            )
        lines.append("  </g>")

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _dxf_ascii(text: str) -> str:
    replacements = {
        "×": "x",
        "÷": "/",
        "—": "-",
        "–": "-",
        "½": "1/2",
        "¼": "1/4",
        "¾": "3/4",
        "°": " deg",
        "•": "-",
        "→": "->",
        "’": "'",
        "“": '"',
        "”": '"',
    }
    out = text
    for src, dst in replacements.items():
        out = out.replace(src, dst)
    return out.encode("ascii", errors="replace").decode("ascii")


def _dxf_polyline(ring: list[Point], *, layer: str, color_aci: int, height_in: float) -> list[str]:
    if len(ring) < 3:
        return []
    out: list[str] = [
        "0",
        "POLYLINE",
        "8",
        layer,
        "62",
        str(color_aci),
        "66",
        "1",
        "10",
        "0.0",
        "20",
        "0.0",
        "30",
        "0.0",
        "70",
        "1",
    ]
    for x, y in ring:
        out.extend(
            [
                "0",
                "VERTEX",
                "8",
                layer,
                "10",
                f"{x:.6f}",
                "20",
                f"{height_in - y:.6f}",
                "30",
                "0.0",
            ]
        )
    out.extend(["0", "SEQEND", "8", layer])
    return out


def _dxf_text(
    text: str,
    *,
    x: float,
    y: float,
    height_in: float,
    text_h: float,
    layer: str,
    color_aci: int,
) -> list[str]:
    clean_txt = _dxf_ascii(text.replace("\n", " ").replace("\r", " "))[:48]
    y_inv = height_in - y
    return [
        "0",
        "TEXT",
        "8",
        layer,
        "62",
        str(color_aci),
        "10",
        f"{x:.6f}",
        "20",
        f"{y_inv:.6f}",
        "30",
        "0.0",
        "40",
        f"{text_h:.4f}",
        "1",
        clean_txt,
        "72",
        "1",
        "11",
        f"{x:.6f}",
        "21",
        f"{y_inv:.6f}",
        "31",
        "0.0",
        "73",
        "2",
    ]


def build_cut_sheet_dxf(sheet: NestedCutSheet, *, config: CutSheetConfig) -> str:
    """Render one NestedCutSheet to a physical-inch AutoCAD R12 (AC1009) ASCII DXF."""
    w = sheet.sheet_width_in
    h = sheet.sheet_height_in
    out: list[str] = [
        "0",
        "SECTION",
        "2",
        "HEADER",
        "9",
        "$ACADVER",
        "1",
        "AC1009",
        "9",
        "$INSUNITS",
        "70",
        "1",
        "9",
        "$MEASUREMENT",
        "70",
        "0",
        "9",
        "$EXTMIN",
        "10",
        "0.0",
        "20",
        "0.0",
        "30",
        "0.0",
        "9",
        "$EXTMAX",
        "10",
        f"{w:.6f}",
        "20",
        f"{h:.6f}",
        "30",
        "0.0",
        "0",
        "ENDSEC",
        "0",
        "SECTION",
        "2",
        "TABLES",
        "0",
        "TABLE",
        "2",
        "LTYPE",
        "70",
        "1",
        "0",
        "LTYPE",
        "2",
        "CONTINUOUS",
        "70",
        "0",
        "3",
        "Solid line",
        "72",
        "65",
        "73",
        "0",
        "40",
        "0.0",
        "0",
        "ENDTAB",
        "0",
        "TABLE",
        "2",
        "LAYER",
        "70",
        "4",
    ]
    for lname, aci in (("CUT", 1), ("SCORE", 5), ("CALIBRATION", 3), ("LABELS", 7)):
        out.extend(
            [
                "0",
                "LAYER",
                "2",
                lname,
                "70",
                "0",
                "62",
                str(aci),
                "6",
                "CONTINUOUS",
            ]
        )
    out.extend(["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"])

    # Sheet outer reference box on CALIBRATION
    out.extend(
        _dxf_polyline(
            [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)],
            layer="CALIBRATION",
            color_aci=8,
            height_in=h,
        )
    )

    if sheet.calibration_rect_in is not None:
        cx, cy, cw, ch = sheet.calibration_rect_in
        out.extend(
            _dxf_polyline(
                [(cx, cy), (cx + cw, cy), (cx + cw, cy + ch), (cx, cy + ch)],
                layer="CALIBRATION",
                color_aci=3,
                height_in=h,
            )
        )
        out.extend(
            _dxf_text(
                "1 IN CAL",
                x=cx + 0.08,
                y=cy + ch * 0.6,
                height_in=h,
                text_h=0.14,
                layer="CALIBRATION",
                color_aci=3,
            )
        )

    if config.include_score_lines:
        for piece in sheet.pieces:
            out.extend(
                _dxf_polyline(piece.score_outline_in, layer="SCORE", color_aci=5, height_in=h)
            )
            for hole in piece.score_holes_in:
                out.extend(_dxf_polyline(list(hole), layer="SCORE", color_aci=5, height_in=h))

    for piece in sheet.pieces:
        out.extend(_dxf_polyline(piece.cut_outline_in, layer="CUT", color_aci=1, height_in=h))
        for hole in piece.cut_holes_in:
            out.extend(_dxf_polyline(list(hole), layer="CUT", color_aci=1, height_in=h))

    if config.include_labels:
        for piece in sheet.pieces:
            lx, ly = piece.label_pos_in
            out.extend(
                _dxf_text(
                    piece.label,
                    x=lx,
                    y=ly,
                    height_in=h,
                    text_h=0.14,
                    layer="LABELS",
                    color_aci=7,
                )
            )

    out.extend(["0", "ENDSEC", "0", "EOF"])
    return "\n".join(out) + "\n"


def export_cutter_sheets(
    doc: QuiltDocument,
    output_dir: Path | str,
    *,
    config: CutSheetConfig | None = None,
    formats: Sequence[str] = ("svg", "dxf"),
) -> tuple[NestedCutPlan, list[Path]]:
    """Build nested cut sheets for a QuiltDocument and write SVG/DXF files per fabric sheet."""
    cfg = config or CutSheetConfig()
    plan = build_nested_cut_plan(doc, cfg)
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    quilt_slug = _slugify(doc.name, "quilt")
    norm_formats = tuple(
        fmt.strip().lower().lstrip(".")
        for fmt in formats
        if fmt.strip().lower().lstrip(".") in ("svg", "dxf")
    )
    if not norm_formats:
        raise ValueError("formats must include at least one of 'svg' or 'dxf'.")

    written: list[Path] = []
    used_stems: set[str] = set()
    for sheet in plan.sheets:
        fab_slug = _slugify(sheet.fabric_name, "fabric")
        base_stem = f"{quilt_slug}_{fab_slug}_sheet{sheet.sheet_index:02d}"
        stem = base_stem
        if stem in used_stems:
            fid_slug = _slugify(sheet.fabric_id or "", "")
            if fid_slug:
                stem = f"{quilt_slug}_{fab_slug}_{fid_slug}_sheet{sheet.sheet_index:02d}"
            counter = 2
            while stem in used_stems:
                stem = f"{base_stem}_{counter}"
                counter += 1
        used_stems.add(stem)
        if "svg" in norm_formats:
            svg_path = out_root / f"{stem}.svg"
            svg_path.write_text(build_cut_sheet_svg(sheet, config=cfg), encoding="utf-8")
            written.append(svg_path)
        if "dxf" in norm_formats:
            dxf_path = out_root / f"{stem}.dxf"
            dxf_path.write_text(build_cut_sheet_dxf(sheet, config=cfg), encoding="utf-8")
            written.append(dxf_path)
    return (plan, written)
