from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    build_fpp_template,
    convex_hull_polygon,
    validate_fpp_section_sewing_order,
)
from gracie_blue.models import Fabric, GridLayer
from gracie_blue.operations import (
    estimate_yardage,
    generate_photo_fpp_pattern,
    generate_photo_mosaic_quilt,
)
from gracie_blue.storage import (
    LibraryRepository,
    SwatchStore,
    build_fpp_assembly_instructions,
    export_fpp_pattern_pdf,
    export_tiled_pdf,
    load_project,
    save_project,
)
from gracie_blue.ui import MainWindow, PhotoToQuiltDialog


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    repo = LibraryRepository(tmp_path / "library.db")
    swatch_store = SwatchStore(tmp_path / "swatches")
    win = MainWindow(library_repo=repo, swatch_store=swatch_store)
    win.show()
    qapp.processEvents()
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def _make_diagonal_mountain_photo(path: Path) -> Path:
    """Create a crisp 120x120 graphic mountain + sun image with clear diagonal seams."""
    img = Image.new("RGB", (120, 120), (140, 195, 235))  # Sky blue
    for y in range(120):
        for x in range(120):
            # Bright yellow sun in upper right
            if (x - 90) ** 2 + (y - 28) ** 2 <= 16**2:
                img.putpixel((x, y), (244, 196, 48))
            # Diagonal mountain ridge across the middle
            elif y > 105 - int(abs(x - 55) * 0.95) and y >= 45:
                img.putpixel((x, y), (38, 82, 56))  # Forest green
            elif y >= 92:
                img.putpixel((x, y), (27, 42, 73))  # Deep navy foreground
    img.save(path)
    return path


def _make_diagonal_split_photo(path: Path) -> Path:
    """Sharp 2-color diagonal split ideal for testing HST detection."""
    img = Image.new("RGB", (96, 96))
    for y in range(96):
        for x in range(96):
            if x + y < 96:
                img.putpixel((x, y), (25, 45, 95))  # Navy
            else:
                img.putpixel((x, y), (245, 240, 225))  # Cream
    img.save(path)
    return path


# ======================================================================
# 1. Stage 1: Photo-to-Mosaic & HST Quilt Engine
# ======================================================================


def test_photo_to_mosaic_squares_hst_dither_and_value(tmp_path: Path) -> None:
    repo = LibraryRepository(tmp_path / "lib.db")
    solids = [f for f in repo.list_fabrics() if f.fabric_type == "solid"]
    photo = _make_diagonal_mountain_photo(tmp_path / "mountain.png")

    # Standard square mosaic with dithering
    res_sq = generate_photo_mosaic_quilt(
        photo,
        solids,
        name="Mountain Mosaic",
        cols=12,
        rows=12,
        cell_size_in=2.0,
        max_fabrics=6,
        cell_style="square",
        dither=True,
    )
    assert res_sq.cols == 12
    assert res_sq.rows == 12
    assert res_sq.square_cell_count == 144
    assert res_sq.hst_cell_count == 0
    assert res_sq.document.width_in == pytest.approx(24.0)
    assert len(res_sq.selected_fabrics) <= 6
    layer = res_sq.document.layers[0]
    assert isinstance(layer, GridLayer)
    assert len(layer.cells) == 144

    # Yardage + .gracie save/load roundtrip
    report = estimate_yardage(res_sq.document)
    assert report.total_piece_count == 144
    assert report.total_recommended_yards > 0.0
    proj_path = tmp_path / "mountain_mosaic.gracie"
    save_project(res_sq.document, proj_path)
    loaded = load_project(proj_path)
    assert loaded.name == "Mountain Mosaic"
    assert isinstance(loaded.layers[0], GridLayer)
    assert len(loaded.layers[0].cells) == 144

    # HST mode detects clean diagonal cells and places Half-Square Triangles!
    diag_photo = _make_diagonal_split_photo(tmp_path / "diag.png")
    res_hst = generate_photo_mosaic_quilt(
        diag_photo,
        solids,
        name="Diagonal HST",
        cols=8,
        rows=8,
        cell_size_in=3.0,
        max_fabrics=4,
        cell_style="hst",
    )
    assert res_hst.hst_cell_count >= 6
    assert res_hst.square_cell_count + res_hst.hst_cell_count == 64

    # Value-matching mode with small custom stash pool (strictly respects pool!)
    stash_pool = [
        Fabric(name="Stash White", color_hex="#FAFAFA"),
        Fabric(name="Stash Mid", color_hex="#7A7A7A"),
        Fabric(name="Stash Dark", color_hex="#1B1B1B"),
    ]
    res_val = generate_photo_mosaic_quilt(
        photo,
        stash_pool,
        cols=10,
        rows=10,
        max_fabrics=3,
        match_by_value=True,
    )
    used_names = {f.name for f in res_val.selected_fabrics}
    assert used_names.issubset({"Stash White", "Stash Mid", "Stash Dark"})
    repo.close()


# ======================================================================
# 2. Stage 2: Zero-Y-Seam BSP Photo-to-FPP Vectorizer
# ======================================================================


@pytest.mark.parametrize("layout,expected_secs", [("1", 1), ("2v", 2), ("2h", 2), ("4", 4)])
def test_photo_to_fpp_bsp_zero_y_seams_all_layouts(
    qapp: QApplication, tmp_path: Path, layout: str, expected_secs: int
) -> None:
    repo = LibraryRepository(tmp_path / f"lib_{layout}.db")
    solids = [f for f in repo.list_fabrics() if f.fabric_type == "solid"]
    photo = _make_diagonal_mountain_photo(tmp_path / f"mtn_{layout}.png")

    res = generate_photo_fpp_pattern(
        photo,
        solids,
        name=f"Mountain FPP {layout}",
        width_in=12.0,
        height_in=12.0,
        section_layout=layout,  # type: ignore[arg-type]
        pieces_per_section=7,
        max_fabrics=8,
    )
    assert res.all_sections_valid is True
    assert len(res.pattern.sections) == expected_secs
    assert res.pattern.total_piece_count >= expected_secs * 2

    # Independently verify ZERO Y-seams on every generated section
    for sec in res.pattern.sections:
        val = validate_fpp_section_sewing_order(
            [(p.piece_number, p.points) for p in sec.pieces],
            section_label=sec.label,
        )
        assert val.is_valid, f"Layout {layout} Section {sec.label} invalid: {val.message}"

    # Verify Assembly Key + 1:1 Mirrored PDF export succeeds cleanly
    if layout == "2v":
        pdf_path = tmp_path / "photo_fpp_2v.pdf"
        pages = export_fpp_pattern_pdf(res.pattern, pdf_path)
        assert pages >= 3
        assert pdf_path.exists() and pdf_path.stat().st_size > 1500
    repo.close()


# ======================================================================
# 3. PhotoToQuiltDialog & MainWindow Integration
# ======================================================================


def test_photo_to_quilt_dialog_and_main_window_launch(
    window: MainWindow, qapp: QApplication, tmp_path: Path
) -> None:
    assert hasattr(window, "action_photo_to_quilt")
    photo = _make_diagonal_mountain_photo(tmp_path / "studio_photo.png")

    # Verify triggering MainWindow menu action launches PhotoToQuiltDialog cleanly
    launched: list[str] = []
    orig_exec = PhotoToQuiltDialog.exec

    def _fake_exec(self_dlg: PhotoToQuiltDialog) -> int:
        launched.append(self_dlg.windowTitle())
        return int(PhotoToQuiltDialog.DialogCode.Rejected)

    PhotoToQuiltDialog.exec = _fake_exec  # type: ignore[method-assign]
    try:
        window.action_photo_to_quilt.trigger()
    finally:
        PhotoToQuiltDialog.exec = orig_exec  # type: ignore[method-assign]
    assert len(launched) == 1

    # Exercise both Mosaic & Geometric FPP tabs inside PhotoToQuiltDialog
    dlg = PhotoToQuiltDialog(
        library_fabrics=window._library_repo.list_fabrics(),
        stash_ids=window._library_repo.stash_fabric_ids(),
        parent=window,
    )
    qapp.processEvents()
    assert not dlg.create_quilt_btn.isEnabled()

    assert dlg.load_photo(str(photo)) is True
    qapp.processEvents()
    assert dlg.mosaic_result is not None
    assert dlg.create_quilt_btn.isEnabled()
    assert "Mosaic Quilt Ready" in dlg.summary_label.text()

    # Switch to Geometric FPP mode -> auto-generates zero-Y-seam FPP preview
    dlg.mode_tabs.setCurrentIndex(1)
    qapp.processEvents()
    assert dlg.fpp_result is not None
    assert dlg.fpp_result.all_sections_valid is True
    assert dlg.open_fpp_designer_btn.isEnabled()
    assert dlg.export_fpp_pdf_btn.isEnabled()
    assert "Zero Y-seams" in dlg.summary_label.text()
    dlg.close()


def test_photo_to_fpp_64_subsections_sewability_and_universal_assembly_pdf(
    window: MainWindow, qapp: QApplication, tmp_path: Path
) -> None:
    solids = [f for f in window._library_repo.list_fabrics() if f.fabric_type == "solid"]
    photo = _make_diagonal_mountain_photo(tmp_path / "hi_detail.png")

    # 8x8 = 64 subsections with Auto-split sewable sizing on a 48"x48" quilt
    res_64 = generate_photo_fpp_pattern(
        photo,
        solids,
        name="64-Section Mountain Wall Hanging",
        width_in=48.0,
        height_in=48.0,
        section_cols=8,
        section_rows=8,
        pieces_per_section=None,  # Auto all sewable!
        min_piece_in=0.75,
        max_fabrics=14,
    )
    assert res_64.all_sections_valid is True
    assert len(res_64.pattern.sections) == 64
    assert res_64.pattern.section_labels[0] == "A"
    assert res_64.pattern.section_labels[26] == "AA"
    assert res_64.pattern.section_labels[-1] == "BL"
    assert res_64.pattern.total_piece_count > 64

    # Verify step-by-step assembly instructions group all 64 sections into 8 rows cleanly
    inst = build_fpp_assembly_instructions(res_64.pattern.sections, seam_allowance_in=0.25)
    inst_text = "\n".join(inst)
    assert "STEP 1 — PAPER-PIECE EACH SECTION (64 section(s)" in inst_text
    assert "Row 1: Join A → B → C → D → E → F → G → H" in inst_text
    assert "Row 8:" in inst_text
    assert "STEP 3 — FINAL ASSEMBLY:" in inst_text

    # Verify standalone export_fpp_pattern_pdf includes Assembly Key + Instructions + 1:1 Tiles
    res_16 = generate_photo_fpp_pattern(
        photo,
        solids,
        name="16-Section Tiled Test",
        width_in=36.0,
        height_in=36.0,
        section_cols=4,
        section_rows=4,
        pieces_per_section=None,
        min_piece_in=0.75,
    )
    assert len(res_16.pattern.sections) == 16
    pdf_pat = tmp_path / "fpp_16_packet.pdf"
    pages_pat = export_fpp_pattern_pdf(res_16.pattern, pdf_pat)
    # 1 Assembly Key + >=1 Instructions + >=16 section tile sheets (9"x9" each -> tiled!)
    assert pages_pat >= 18
    assert pdf_pat.exists() and pdf_pat.stat().st_size > 4000

    # Verify universal FPP printouts also work on placed FPPLayers via export_tiled_pdf!
    layer = window.place_fpp_pattern_on_quilt(res_16.pattern)
    assert layer is not None
    pdf_quilt_fpp = tmp_path / "quilt_fpp_with_guide.pdf"
    pages_no_guide = export_tiled_pdf(
        window.document,
        tmp_path / "quilt_fpp_raw.pdf",
        fpp_mode=True,
        fpp_layer_id=layer.id,
        include_assembly_guide=False,
    )
    pages_with_guide = export_tiled_pdf(
        window.document,
        pdf_quilt_fpp,
        fpp_mode=True,
        fpp_layer_id=layer.id,
        include_assembly_guide=True,
    )
    assert pages_with_guide >= pages_no_guide + 2
    assert pdf_quilt_fpp.exists() and pdf_quilt_fpp.stat().st_size > 4000


def test_photo_to_fpp_organic_non_grid_shapes_angled_seams_and_tree_instructions(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "organic_lib.db")
    solids = [f for f in repo.list_fabrics() if f.fabric_type == "solid"]
    photo = _make_diagonal_mountain_photo(tmp_path / "organic_mtn.png")

    res = generate_photo_fpp_pattern(
        photo,
        solids,
        name="Organic Mountain FPP",
        width_in=36.0,
        height_in=36.0,
        section_mode="organic",
        target_sections=16,
        pieces_per_section=None,
        min_piece_in=0.75,
        max_fabrics=12,
    )
    assert res.all_sections_valid is True
    assert 4 <= len(res.pattern.sections) <= 16
    assert len(res.pattern.assembly_steps) == len(res.pattern.sections) - 1
    assert "Finished Quilt Top" in res.pattern.assembly_steps[-1]

    # Verify EVERY organic section passes strict zero-Y-seam validation
    non_rect_count = 0
    for sec in res.pattern.sections:
        val = validate_fpp_section_sewing_order(
            [(p.piece_number, p.points) for p in sec.pieces],
            section_label=sec.label,
        )
        assert val.is_valid, f"Organic section {sec.label} failed: {val.message}"

        # Check section outer hull — organic BSP produces angled/triangular/pentagonal shapes!
        all_pts = [pt for p in sec.pieces for pt in p.points]
        hull = convex_hull_polygon(all_pts)
        is_axis_rect = len(hull) == 4 and all(
            abs(hull[i][0] - hull[(i + 1) % 4][0]) < 1e-4
            or abs(hull[i][1] - hull[(i + 1) % 4][1]) < 1e-4
            for i in range(4)
        )
        if not is_axis_rect:
            non_rect_count += 1
            tmpl = build_fpp_template(sec, seam_allowance_in=0.25, mirror=True)
            assert len(tmpl.finished_outline_in) == len(hull)
            assert len(tmpl.cut_outline_in) >= len(hull)
    assert non_rect_count >= 2, "Expected genuine odd-shaped non-rectangular FPP sections!"

    # Verify tree-ordered joining instructions and full PDF export
    inst = build_fpp_assembly_instructions(
        res.pattern.sections,
        seam_allowance_in=0.25,
        custom_join_steps=res.pattern.assembly_steps,
    )
    inst_text = "\n".join(inst)
    assert "STEP 2 — JOIN ORGANIC SECTIONS IN ZERO-Y-SEAM ORDER" in inst_text
    assert "Finished Quilt Top" in inst_text

    pdf_path = tmp_path / "organic_mountain_fpp.pdf"
    pages = export_fpp_pattern_pdf(res.pattern, pdf_path)
    assert pages >= len(res.pattern.sections) + 2
    assert pdf_path.exists() and pdf_path.stat().st_size > 4000
    repo.close()
