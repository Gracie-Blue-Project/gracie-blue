from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    AppliqueShapeKind,
    applique_shape_points,
    build_fpp_template,
    fpp_section_from_block,
    offset_polygon_outward,
    polygon_signed_area,
    swap_fpp_piece_order,
)
from gracie_blue.models import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CellPlacement,
    Fabric,
    FPPLayer,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations import (
    FPPPieceTarget,
    RecolorScope,
    estimate_yardage,
    format_yardage_fraction,
    recolor,
    round_up_eighth_yard,
)
from gracie_blue.storage import (
    builtin_starter_blocks,
    compute_tile_grid,
    export_quilt_png,
    export_quilt_svg,
    export_tiled_pdf,
    load_project,
    save_project,
)


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def _make_sample_document() -> QuiltDocument:
    blocks = {b.name: b for b in builtin_starter_blocks()}
    hst = blocks["Half-Square Triangle"]
    hst.is_builtin = False
    star = blocks["Nine-Patch"]
    star.is_builtin = False

    fabrics = {
        "navy": Fabric(name="Navy", color_hex="#1E3A8A", width_in=42.0),
        "cream": Fabric(name="Cream", color_hex="#F8F5EE", width_in=42.0),
        "coral": Fabric(name="Coral", color_hex="#E06D53", width_in=42.0),
        "sage": Fabric(name="Sage", color_hex="#5F8575", width_in=42.0),
    }

    grid = GridLayer(
        id="grid_1",
        name="Main Grid",
        grid_spec=GridSpec(cols=2, rows=2, cell_width_in=12.0, cell_height_in=12.0),
        cells={
            "0,0": CellPlacement(block_key="hst", slot_fabrics={1: "navy", 2: "cream"}),
            "1,0": CellPlacement(
                block_key="hst", rotation_deg=90, slot_fabrics={1: "navy", 2: "cream"}
            ),
            "0,1": CellPlacement(
                block_key="hst", rotation_deg=270, slot_fabrics={1: "navy", 2: "cream"}
            ),
            "1,1": CellPlacement(
                block_key="hst", rotation_deg=180, slot_fabrics={1: "navy", 2: "cream"}
            ),
        },
    )

    border = BorderLayer(
        id="border_1",
        name="Outer Border",
        border_spec=BorderSpec(
            inner_bounds_in=RectBounds(x=2.0, y=2.0, width=20.0, height=20.0),
            widths_in=BorderWidths(top=2.0, right=2.0, bottom=2.0, left=2.0),
            corner_style="butt",
            fill_mode="solid",
            edge_fabrics={
                "top": "sage",
                "right": "sage",
                "bottom": "sage",
                "left": "sage",
            },
            fit_to_canvas=False,
        ),
    )

    freeform = FreeformLayer(
        id="ff_1",
        name="Applique",
        polygons=[
            FreeformPolygon(
                id="poly_1",
                name="Center Star",
                points=applique_shape_points(AppliqueShapeKind.STAR, size_in=6.0),
                x_in=12.0,
                y_in=12.0,
                fabric_id="coral",
            )
        ],
    )

    fpp_sec = fpp_section_from_block(
        star,
        section_id="sec_a",
        label="A",
        x_in=6.0,
        y_in=6.0,
        width_in=12.0,
        height_in=12.0,
        slot_fabrics={1: "navy", 2: "coral", 3: "cream"},
    )
    fpp = FPPLayer(id="fpp_1", name="Star FPP", sections=[fpp_sec], show_numbers=True)

    return QuiltDocument(
        name="Milestone 7 Sample",
        width_in=24.0,
        height_in=24.0,
        seam_allowance_in=0.25,
        fabrics=fabrics,
        blocks={"hst": hst, "star": star},
        layers=[grid, border, freeform, fpp],
    )


def test_fpp_section_conversion_reordering_and_mirrored_template() -> None:
    blocks = {b.name: b for b in builtin_starter_blocks()}
    star = blocks["Quarter-Square Triangle"]
    sec = fpp_section_from_block(
        star,
        section_id="sec_star",
        label="B",
        width_in=10.0,
        height_in=10.0,
        slot_fabrics={1: "navy", 2: "cream"},
    )
    assert len(sec.pieces) == len(star.patches)
    assert [p.piece_number for p in sec.pieces] == list(range(1, len(star.patches) + 1))
    assert sec.piece_display_label(sec.pieces[0]) == "B1"

    # Swap sewing order between piece #1 and #2
    orig_pts_1 = list(sec.get_piece(1).points)
    orig_pts_2 = list(sec.get_piece(2).points)
    assert swap_fpp_piece_order(sec, 1, 2) is True
    assert sec.get_piece(1).points == orig_pts_2
    assert sec.get_piece(2).points == orig_pts_1

    # Mirrored template flips horizontal coordinates and adds seam allowance around perimeter
    sa = 0.25
    tmpl_mirrored = build_fpp_template(sec, seam_allowance_in=sa, mirror=True)
    tmpl_unmirrored = build_fpp_template(sec, seam_allowance_in=sa, mirror=False)

    assert tmpl_mirrored.mirrored is True
    assert tmpl_mirrored.width_in == pytest.approx(10.5)
    assert tmpl_mirrored.height_in == pytest.approx(10.5)

    fin_area = abs(polygon_signed_area(tmpl_mirrored.finished_outline_in))
    cut_area = abs(polygon_signed_area(tmpl_mirrored.cut_outline_in))
    assert fin_area == pytest.approx(100.0)
    assert cut_area == pytest.approx(10.5 * 10.5)

    # Every mirrored piece label X coordinate reflects across width_in / 2
    for mp, up in zip(tmpl_mirrored.pieces, tmpl_unmirrored.pieces, strict=True):
        expected_x = tmpl_mirrored.width_in - up.label_pos_in[0]
        assert mp.label_pos_in[0] == pytest.approx(expected_x, abs=0.05)
        assert mp.label_pos_in[1] == pytest.approx(up.label_pos_in[1], abs=0.05)


def test_offset_polygon_outward_expands_square_accurately() -> None:
    sq = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]
    expanded = offset_polygon_outward(sq, 0.25)
    assert abs(polygon_signed_area(expanded)) == pytest.approx(4.5 * 4.5, rel=1e-4)


def test_fpp_layer_gracie_round_trip(tmp_path: Path) -> None:
    doc = _make_sample_document()
    out_file = tmp_path / "fpp_quilt.gracie"
    save_project(doc, out_file)
    loaded = load_project(out_file)
    assert loaded == doc

    loaded_fpp = loaded.get_layer("fpp_1")
    assert isinstance(loaded_fpp, FPPLayer)
    assert loaded_fpp.show_numbers is True
    assert len(loaded_fpp.sections) == 1
    assert loaded_fpp.sections[0].label == "A"


def test_fpp_four_scope_recoloring_and_locks() -> None:
    doc = _make_sample_document()
    fpp = doc.get_layer("fpp_1")
    assert isinstance(fpp, FPPLayer)
    sec = fpp.sections[0]

    # 1. PATCH scope recolors only piece #1
    res_patch = recolor(
        doc,
        FPPPieceTarget(layer_id="fpp_1", section_id="sec_a", piece_number=1),
        "sage",
        RecolorScope.PATCH,
    )
    assert res_patch.changed_count == 1
    assert sec.get_piece(1).fabric_id == "sage"

    # 2. BLOCK scope recolors all pieces sharing color_slot with piece #2 in that section
    slot2 = sec.get_piece(2).color_slot
    res_block = recolor(
        doc,
        FPPPieceTarget(layer_id="fpp_1", section_id="sec_a", piece_number=2),
        "sage",
        RecolorScope.BLOCK,
    )
    assert res_block.changed_count >= 1
    for p in sec.pieces:
        if p.color_slot == slot2:
            assert p.fabric_id == "sage"

    # 3. ALL_LAYERS scope swaps "navy" -> "coral" across both GridLayer and FPPLayer
    navy_target = next(p.piece_number for p in sec.pieces if p.fabric_id == "navy")
    res_all = recolor(
        doc,
        FPPPieceTarget(layer_id="fpp_1", section_id="sec_a", piece_number=navy_target),
        "coral",
        RecolorScope.ALL_LAYERS,
    )
    assert "grid_1" in res_all.affected_layer_ids
    assert "fpp_1" in res_all.affected_layer_ids

    # 4. Locked FPP layer is protected
    fpp.locked = True
    res_locked = recolor(
        doc,
        FPPPieceTarget(layer_id="fpp_1", section_id="sec_a", piece_number=1),
        "cream",
        RecolorScope.PATCH,
    )
    assert res_locked.changed_count == 0
    assert res_locked.skipped_locked_layer_ids == ["fpp_1"]


def test_yardage_estimator_across_all_layer_types_and_wof() -> None:
    doc = _make_sample_document()
    report = estimate_yardage(doc, waste_factor=1.15)

    assert report.quilt_width_in == pytest.approx(24.0)
    assert report.quilt_height_in == pytest.approx(24.0)
    assert report.seam_allowance_in == pytest.approx(0.25)
    assert report.unassigned_piece_count == 0
    assert len(report.entries) == 4  # navy, cream, coral, sage

    # All 4 layer types contributed pieces
    all_sources = {
        src
        for entry in report.entries
        for grp in entry.cutting_groups
        for src in grp.sources
    }
    assert {"Grid", "Border", "Freeform", "FPP"}.issubset(all_sources)

    # Every recommended yardage is a positive 1/8-yard multiple >= exact_yards
    for entry in report.entries:
        assert entry.piece_count > 0
        assert entry.cut_area_sq_in > entry.finished_area_sq_in
        assert entry.recommended_yards >= entry.exact_yards - 1e-9
        assert round(entry.recommended_yards * 8.0) == pytest.approx(entry.recommended_yards * 8.0)

    # Narrower WOF requires more linear inches for the same pieces
    doc_narrow = _make_sample_document()
    doc_narrow.fabrics["navy"].width_in = 22.0
    report_narrow = estimate_yardage(doc_narrow, waste_factor=1.15)
    assert (
        report_narrow.entry_by_fabric_id("navy").linear_inches
        > report.entry_by_fabric_id("navy").linear_inches
    )

    # Higher waste factor increases linear inches
    report_high_waste = estimate_yardage(doc, waste_factor=1.30)
    assert (
        report_high_waste.entry_by_fabric_id("navy").linear_inches
        > report.entry_by_fabric_id("navy").linear_inches
    )

    # Hidden layer excluded by default, included when requested
    doc.get_layer("border_1").visible = False
    report_vis = estimate_yardage(doc, include_hidden=False)
    report_all = estimate_yardage(doc, include_hidden=True)
    assert report_all.total_piece_count > report_vis.total_piece_count

    # Backing & binding sanity + text formatting
    assert report.backing_width_in == pytest.approx(32.0)
    assert report.backing_height_in == pytest.approx(32.0)
    assert report.backing_yards == pytest.approx(round_up_eighth_yard(32.0 / 36.0))
    assert report.binding_strips >= 3
    assert report.binding_yards >= 0.25
    assert format_yardage_fraction(1.375) == "1 3/8 yd"
    txt = report.format_text_report()
    assert "Milestone 7 Sample" in txt
    assert "Backing" in txt
    assert "Binding" in txt


def test_export_svg_png_and_tiled_pdfs(qapp: QApplication, tmp_path: Path) -> None:
    doc = _make_sample_document()

    # 1. SVG export
    svg_path = tmp_path / "quilt.svg"
    svg_text = export_quilt_svg(doc, svg_path, show_fpp_numbers=True)
    assert svg_path.is_file()
    root = ET.fromstring(svg_text)
    assert root.attrib["width"] == "24.0000in"
    assert root.attrib["height"] == "24.0000in"
    ns = {"svg": "http://www.w3.org/2000/svg"}
    groups = root.findall("svg:g", ns)
    assert len(groups) == 4
    texts = [el.text for el in root.findall(".//svg:text", ns)]
    assert "A1" in texts

    # 2. PNG export
    png_path = tmp_path / "quilt.png"
    px_w, px_h = export_quilt_png(doc, png_path, dpi=25)
    assert (px_w, px_h) == (600, 600)
    with Image.open(png_path) as img:
        assert img.size == (600, 600)

    # 3. Full-quilt 1:1 Tiled PDF (Letter & A4)
    pdf_letter = tmp_path / "quilt_letter.pdf"
    expected_cols, expected_rows, *_ = compute_tile_grid(
        doc.width_in, doc.height_in, page_size="letter"
    )
    pages_letter = export_tiled_pdf(doc, pdf_letter, page_size="letter", fpp_mode=False)
    assert pages_letter == expected_cols * expected_rows
    assert pages_letter > 1  # 24"x24" tiles across multiple Letter pages
    raw_pdf = pdf_letter.read_bytes()
    assert raw_pdf.startswith(b"%PDF-")
    assert len(raw_pdf) > 2000

    pdf_a4 = tmp_path / "quilt_a4.pdf"
    pages_a4 = export_tiled_pdf(doc, pdf_a4, page_size="a4", fpp_mode=False)
    assert pages_a4 >= 1
    assert pdf_a4.read_bytes().startswith(b"%PDF-")

    # 4. Mirrored FPP Templates 1:1 PDF
    pdf_fpp = tmp_path / "fpp_mirrored.pdf"
    pages_fpp = export_tiled_pdf(
        doc,
        pdf_fpp,
        page_size="letter",
        fpp_mode=True,
        mirror_fpp=True,
    )
    # 12.5" x 12.5" template (12" + 2*0.25" SA) tiles across 2x2 = 4 Letter pages
    assert pages_fpp == 4
    assert pdf_fpp.read_bytes().startswith(b"%PDF-")
