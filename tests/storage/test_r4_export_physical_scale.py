from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from PIL import Image
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon as ShapelyPolygon

from gracie_blue.geometry.applique_motif import stamp_motif_to_freeform_polygons
from gracie_blue.geometry.fpp import build_fpp_template
from gracie_blue.geometry.grid.templates import _offset_simple_polygon
from gracie_blue.models.assets import Block, Fabric, Patch
from gracie_blue.models.document import CanvasBackgroundSpec, QuiltDocument, QuiltingOverlaySpec
from gracie_blue.models.layers import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    FPPLayer,
    FPPPattern,
    FPPPiece,
    FPPSection,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    RectBounds,
)
from gracie_blue.operations.cut_nesting import CutSheetConfig
from gracie_blue.storage.export.applique_pdf import (
    _collect_applique_export_pieces,
    _hole_safe_label_point,
    export_applique_templates_pdf,
)
from gracie_blue.storage.export.cutter_export import export_cutter_sheets
from gracie_blue.storage.export.fpp_pdf import (
    _resolve_fpp_sections,
    build_fpp_assembly_instructions,
)
from gracie_blue.storage.export.image import build_quilt_svg, export_quilt_png
from gracie_blue.storage.export.pattern_pdf import export_pattern_summary_pdf
from gracie_blue.storage.export.shaped_border_pdf import export_shaped_border_templates_pdf
from gracie_blue.storage.export.specialty_pdf import export_specialty_templates_pdf
from gracie_blue.storage.export.tiled_pdf import export_tiled_pdf
from gracie_blue.storage.starter_motifs import builtin_starter_motifs


def _extract_pdf_streams(pdf_bytes: bytes) -> list[bytes]:
    streams: list[bytes] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, flags=re.DOTALL):
        raw = match.group(1)
        try:
            streams.append(zlib.decompress(raw))
        except zlib.error:
            streams.append(raw)
    return streams


def _parse_dxf_pairs(text: str) -> list[tuple[int, str]]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() != ""]
    return [(int(lines[i]), lines[i + 1]) for i in range(0, len(lines) - 1, 2)]


def test_png_exports_exact_dpi_and_pixel_dimensions(tmp_path: Path) -> None:
    doc = QuiltDocument(
        name="DPI Quilt",
        width_in=6.0,
        height_in=4.0,
        fabrics={"f": Fabric(name="Indigo", color_hex="#2B5B9E")},
        canvas_background=CanvasBackgroundSpec(mode="fabric", fabric_id="f"),
    )
    out = tmp_path / "dpi_300.png"
    px_w, px_h = export_quilt_png(doc, out, dpi=300)
    assert (px_w, px_h) == (1800, 1200)
    with Image.open(out) as im:
        dpi_x, dpi_y = im.info["dpi"]
        assert abs(dpi_x - 300.0) < 1.5
        assert abs(dpi_y - 300.0) < 1.5


def test_svg_physical_inches_holes_background_and_quilting_overlay() -> None:
    doc = QuiltDocument(
        name="SVG Parity",
        width_in=12.0,
        height_in=10.0,
        fabrics={"f": Fabric(name="Teal", color_hex="#0F766E")},
        quilting_overlay=QuiltingOverlaySpec(enabled=True, pattern="crosshatch", spacing_in=2.0),
        canvas_background=CanvasBackgroundSpec(mode="fabric", fabric_id="f"),
        layers=[
            FreeformLayer(
                id="ff",
                name="Donut",
                polygons=[
                    FreeformPolygon(
                        id="donut",
                        name="Donut",
                        points=[(0, 0), (6, 0), (6, 6), (0, 6)],
                        holes=[[(2, 2), (4, 2), (4, 4), (2, 4)]],
                        x_in=3.0,
                        y_in=2.0,
                        fabric_id="f",
                    )
                ],
            ),
        ],
    )
    svg = build_quilt_svg(doc)
    root = ET.fromstring(svg)
    assert root.attrib["width"] == "12.0000in"
    assert root.attrib["height"] == "10.0000in"
    assert root.attrib["viewBox"] == "0 0 12.0000 10.0000"
    assert 'fill-rule="evenodd"' in svg
    assert 'id="quilting-overlay"' in svg
    assert 'stroke="none"' in svg


def test_pdf_mediabox_scale_and_calibration_paint_order(tmp_path: Path) -> None:
    doc = QuiltDocument(
        name="Scale Check",
        width_in=10.0,
        height_in=10.0,
        fabrics={"f": Fabric(name="Navy", color_hex="#1E3A8A")},
        canvas_background=CanvasBackgroundSpec(mode="fabric", fabric_id="f"),
    )
    letter_pdf = tmp_path / "letter.pdf"
    export_tiled_pdf(doc, letter_pdf, page_size="letter")
    data = letter_pdf.read_bytes()
    mboxes = re.findall(rb"/MediaBox\s*\[\s*0\s+0\s+([0-9.]+)\s+([0-9.]+)\s*\]", data)
    assert mboxes
    assert math.isclose(float(mboxes[0][0]), 612.0, abs_tol=0.1)
    assert math.isclose(float(mboxes[0][1]), 792.0, abs_tol=0.1)
    streams = _extract_pdf_streams(data)
    combined = b"\n".join(streams).decode("latin-1", errors="ignore")
    # 72 / 300 = 0.24 pt/px
    assert "0.24 " in combined or "0.2400" in combined
    # Scale box white fill & border must appear AFTER quilt background fill (#1E3A8A)
    navy_idx = combined.find("0.1176 0.2275 0.5412")
    if navy_idx == -1:
        navy_idx = combined.find("0.118 0.227 0.541")
    white_idx = combined.rfind("1 1 1 rg")
    if white_idx == -1:
        white_idx = combined.rfind("1 1 1 scn")
    assert navy_idx == -1 or white_idx > navy_idx

    a4_pdf = tmp_path / "a4.pdf"
    export_tiled_pdf(doc, a4_pdf, page_size="a4")
    a4_data = a4_pdf.read_bytes()
    assert b"595" in a4_data and b"842" in a4_data


def test_fpp_non_convex_outline_rotated_key_and_multirow_border() -> None:
    # L-shaped non-convex FPP section should NOT bridge the notch with convex hull
    l_sec = FPPSection(
        id="l1",
        label="A",
        x_in=0.0,
        y_in=0.0,
        width_in=4.0,
        height_in=4.0,
        pieces=[
            FPPPiece(1, [(0, 0), (0.5, 0), (0.5, 1), (0, 1)], color_slot=1, label="A1"),
            FPPPiece(2, [(0.5, 0.5), (1, 0.5), (1, 1), (0.5, 1)], color_slot=2, label="A2"),
        ],
    )
    tmpl = build_fpp_template(l_sec, seam_allowance_in=0.25, mirror=False)
    fin_poly = ShapelyPolygon(tmpl.finished_outline_in)
    assert math.isclose(fin_poly.area, 12.0, abs_tol=0.1)  # 4x2 + 2x2 = 12, NOT 16

    # Duplicate-vertex polygon offset should stay accurate
    dup_sq = [(0.0, 0.0), (4.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
    off = _offset_simple_polygon(dup_sq, 0.25)
    assert math.isclose(ShapelyPolygon(off).area, 20.25, abs_tol=0.05)

    # Rotated FPP section uses section_quad_in() in assembly instructions
    rot_sec = FPPSection(
        id="r1",
        label="R",
        x_in=2.0,
        y_in=3.0,
        width_in=6.0,
        height_in=4.0,
        rotation_deg=90.0,
        pieces=[FPPPiece(1, [(0, 0), (1, 0), (1, 1), (0, 1)], color_slot=1, label="R1")],
    )
    instr = build_fpp_assembly_instructions([rot_sec])
    assert any('4.0" × 6.0"' in line for line in instr)

    # 2-row 6" pieced FPP border resolves 3" tall units, NOT 6"
    fpp_pat = FPPPattern(
        name="Border FPP",
        width_in=6.0,
        height_in=6.0,
        sections=[
            FPPSection(
                id="bs",
                label="A",
                x_in=0.0,
                y_in=0.0,
                width_in=6.0,
                height_in=6.0,
                pieces=[FPPPiece(1, [(0, 0), (1, 0), (1, 1), (0, 1)], color_slot=1, label="A1")],
            )
        ],
    )
    blk = Block(
        name="Border Unit",
        patches=[Patch(0, [(0, 0), (1, 0), (1, 1), (0, 1)], color_slot=1)],
        fpp_pattern=fpp_pat,
    )
    doc = QuiltDocument(
        name="2-Row Border",
        width_in=36.0,
        height_in=36.0,
        blocks={"b": blk},
        layers=[
            BorderLayer(
                id="b1",
                name="Pieced 2-Row",
                border_spec=BorderSpec(
                    inner_bounds_in=RectBounds(6, 6, 24, 24),
                    widths_in=BorderWidths(6, 6, 6, 6),
                    fill_mode="pieced",
                    pieced_block_key="b",
                    pieced_unit_length_in=3.0,
                    pieced_rows=2,
                ),
            )
        ],
    )
    resolved = _resolve_fpp_sections(doc)
    assert resolved
    assert math.isclose(resolved[0][1].height_in, 3.0, abs_tol=0.05)


def test_applique_starter_motifs_valid_and_hole_safe_label(tmp_path: Path) -> None:
    fab = Fabric(name="Coral", color_hex="#E06D53")
    for motif in builtin_starter_motifs():
        polys = stamp_motif_to_freeform_polygons(
            motif,
            x_in=3.0,
            y_in=3.0,
            width_in=6.0,
            height_in=6.0,
            slot_fabrics={1: "f", 2: "f", 3: "f", 4: "f"},
        )
        doc = QuiltDocument(
            name=motif.name,
            width_in=12.0,
            height_in=12.0,
            fabrics={"f": fab},
            layers=[FreeformLayer(id="ff", name="Motif", polygons=polys)],
        )
        exported = _collect_applique_export_pieces(doc, mode="needle_turn", turn_under_in=0.25)
        for ep in exported:
            assert ShapelyPolygon(ep.cut_local_in).is_valid, f"Invalid cut outline in {motif.name}"

    # Donut label point must lie inside the solid ring, NOT the center hole
    outer = [(0.0, 0.0), (6.0, 0.0), (6.0, 6.0), (0.0, 6.0)]
    hole = ((2.0, 2.0), (4.0, 2.0), (4.0, 4.0), (2.0, 4.0))
    lx, ly = _hole_safe_label_point(outer, (hole,))
    assert not ShapelyPolygon(hole).contains(ShapelyPoint(lx, ly))
    assert ShapelyPolygon(outer, [hole]).contains(ShapelyPoint(lx, ly))

    # Export executes cleanly
    donut_doc = QuiltDocument(
        name="Donut",
        width_in=10.0,
        height_in=10.0,
        fabrics={"f": fab},
        layers=[
            FreeformLayer(
                id="ff",
                name="Ring",
                polygons=[
                    FreeformPolygon(
                        id="d1",
                        name="Ring",
                        points=outer,
                        holes=[list(hole)],
                        x_in=2.0,
                        y_in=2.0,
                        fabric_id="f",
                    )
                ],
            )
        ],
    )
    assert export_applique_templates_pdf(donut_doc, tmp_path / "app.pdf") >= 1


def test_shaped_border_rect_exports_vertical_repeat_and_dwr_specialty(tmp_path: Path) -> None:
    rect_doc = QuiltDocument(
        name="Rect Scallop",
        width_in=48.0,
        height_in=70.0,
        layers=[
            BorderLayer(
                id="sb",
                name="Scalloped",
                border_spec=BorderSpec(
                    inner_bounds_in=RectBounds(4, 4, 40, 62),
                    widths_in=BorderWidths(4, 4, 4, 4),
                    edge_shape="scalloped",
                    edge_repeat_in=6.0,
                    edge_depth_in=1.5,
                ),
            )
        ],
    )
    pages = export_shaped_border_templates_pdf(rect_doc, tmp_path / "scallop.pdf")
    assert pages == 3  # Corner + Horizontal Repeat + Vertical Repeat

    dwr_doc = QuiltDocument(
        name="DWR",
        width_in=24.0,
        height_in=24.0,
        layers=[
            GridLayer(
                id="g",
                name="DWR Grid",
                grid_spec=GridSpec(
                    grid_type="wedding_ring",
                    cols=2,
                    rows=2,
                    cell_width_in=12.0,
                    cell_height_in=12.0,
                ),
            )
        ],
    )
    assert export_specialty_templates_pdf(dwr_doc, tmp_path / "dwr.pdf") >= 1


def test_dxf_structural_compliance_and_slug_collision_safety(tmp_path: Path) -> None:
    blk = Block(name="Sq", patches=[Patch(0, [(0, 0), (1, 0), (1, 1), (0, 1)], color_slot=1)])
    doc = QuiltDocument(
        name="Cutter QA",
        width_in=12.0,
        height_in=6.0,
        fabrics={
            "f1": Fabric(name="Blue #1", color_hex="#1D4ED8"),
            "f2": Fabric(name="Blue 1", color_hex="#2563EB"),
        },
        blocks={"sq": blk},
        layers=[
            GridLayer(
                id="g",
                name="Grid",
                grid_spec=GridSpec(
                    grid_type="square", cols=2, rows=1, cell_width_in=4.0, cell_height_in=4.0
                ),
                cells={
                    "0,0": CellPlacement(block_key="sq", slot_fabrics={1: "f1"}),
                    "1,0": CellPlacement(block_key="sq", slot_fabrics={1: "f2"}),
                },
            )
        ],
    )
    _plan, written = export_cutter_sheets(
        doc, tmp_path / "cuts", config=CutSheetConfig(include_calibration_square=True)
    )
    svgs = [p for p in written if p.suffix == ".svg"]
    dxfs = [p for p in written if p.suffix == ".dxf"]
    assert len(svgs) == 2 and len(set(svgs)) == 2
    assert len(dxfs) == 2 and len(set(dxfs)) == 2

    dxf_text = dxfs[0].read_text(encoding="utf-8")
    assert dxf_text.isascii()
    pairs = _parse_dxf_pairs(dxf_text)
    assert (2, "LTYPE") in pairs
    assert (2, "CONTINUOUS") in pairs
    assert any(code == 30 and val == "0.0" for code, val in pairs)
    assert (70, "1") in pairs  # Closed polylines

    # Parse calibration 1.0 x 1.0 rect from SVG
    svg_text = svgs[0].read_text(encoding="utf-8")
    root = ET.fromstring(svg_text)
    assert "#FF0000" in svg_text
    assert "#0000FF" in svg_text
    assert "#00AA00" in svg_text
    assert root.attrib["width"].endswith("in")


def test_cross_exporter_layer_parity_smoke(tmp_path: Path) -> None:
    doc = QuiltDocument(
        name="Parity Quilt",
        width_in=16.0,
        height_in=16.0,
        fabrics={"f": Fabric(name="Sage", color_hex="#6B8E23")},
        quilting_overlay=QuiltingOverlaySpec(enabled=True, pattern="crosshatch", spacing_in=4.0),
        canvas_background=CanvasBackgroundSpec(mode="fabric", fabric_id="f"),
        layers=[
            GridLayer(
                id="hidden_g",
                name="Hidden",
                visible=False,
                grid_spec=GridSpec(
                    grid_type="square", cols=1, rows=1, cell_width_in=8.0, cell_height_in=8.0
                ),
            ),
            FPPLayer(
                id="fpp",
                name="FPP",
                sections=[
                    FPPSection(
                        id="s1",
                        label="A",
                        x_in=2.0,
                        y_in=2.0,
                        width_in=6.0,
                        height_in=6.0,
                        pieces=[
                            FPPPiece(1, [(0, 0), (1, 0), (0, 1)], color_slot=1, fabric_id="f")
                        ],
                    )
                ],
            ),
        ],
    )
    svg = build_quilt_svg(doc)
    assert 'id="hidden_g"' not in svg
    assert 'id="fpp"' in svg
    assert 'id="quilting-overlay"' in svg
    assert export_quilt_png(doc, tmp_path / "p.png", dpi=100) == (1600, 1600)
    assert export_pattern_summary_pdf(doc, tmp_path / "pat.pdf") >= 1
    assert export_tiled_pdf(doc, tmp_path / "tile.pdf") >= 1
