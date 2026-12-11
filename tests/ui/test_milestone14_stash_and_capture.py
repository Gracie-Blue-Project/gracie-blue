from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from PySide6.QtWidgets import QApplication

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from gracie_blue.geometry import add_stacked_border_layer
from gracie_blue.models import BORDER_EDGES, BorderWidths, StashItem
from gracie_blue.operations import (
    apply_stash_proposal_as_colorway,
    estimate_yardage,
    export_stash_csv,
    find_backing_stash_candidates,
    find_eligible_stash_fabrics,
    generate_stash_colorways,
    import_stash_csv,
    parse_stash_shorthand,
    suggest_precut_quilt_plans,
)
from gracie_blue.storage import (
    LibraryRepository,
    SwatchStore,
    auto_trim_swatch_borders,
    import_fabric_folder,
    parse_swatch_filename_metadata,
    perspective_straighten_image,
    read_image_dpi_scale_in,
    split_multi_swatch_image,
    white_balance_by_sample,
)
from gracie_blue.ui import (
    BatchImportFabricsDialog,
    MainWindow,
    SmartStashPlannerDialog,
    StashManagerDialog,
    SwatchImportDialog,
)


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def studio_window(tmp_path: Path, qt_app: QApplication) -> Generator[MainWindow]:
    repo = LibraryRepository(tmp_path / "library.db")
    win = MainWindow(library_repo=repo)
    yield win
    win._is_modified = False
    win.close()
    repo.close()


# ======================================================================
# Smart Swatch Capture & Ingestion Tests
# ======================================================================


def test_scanner_dpi_auto_scale_and_web_dpi_ignored(tmp_path: Path) -> None:
    scan_path = tmp_path / "scan_300dpi.png"
    Image.new("RGB", (1200, 1200), (40, 80, 130)).save(scan_path, dpi=(300, 300))
    with Image.open(scan_path) as img:
        res = read_image_dpi_scale_in(img)
        assert res is not None
        dpi, width_in = res
        assert dpi == 300.0
        assert abs(width_in - 4.0) < 1e-3

    # Web/screen 72 DPI should be ignored
    web_path = tmp_path / "web_72dpi.png"
    Image.new("RGB", (600, 600), (40, 80, 130)).save(web_path, dpi=(72, 72))
    with Image.open(web_path) as img:
        assert read_image_dpi_scale_in(img) is None


def test_perspective_straighten_white_balance_and_auto_trim() -> None:
    # Draw a red trapezoid inside a 400x400 blue canvas and straighten it
    src = Image.new("RGB", (400, 400), (20, 30, 180))
    draw = ImageDraw.Draw(src)
    corners = [(70.0, 60.0), (320.0, 85.0), (350.0, 340.0), (50.0, 320.0)]
    draw.polygon(corners, fill=(210, 50, 40))

    flat = perspective_straighten_image(src, corners, output_px=256)
    assert flat.size == (256, 256)
    center_px = flat.getpixel((128, 128))
    assert isinstance(center_px, tuple)
    assert center_px[0] > 170 and center_px[2] < 80

    # Warm-cast gray photo should become neutral gray after white balance
    warm = Image.new("RGB", (64, 64), (210, 175, 130))
    balanced = white_balance_by_sample(warm, (210, 175, 130))
    bpx = balanced.getpixel((32, 32))
    assert isinstance(bpx, tuple)
    assert max(bpx) - min(bpx) <= 3

    # White vendor margin around a dark navy swatch should be trimmed
    bordered = Image.new("RGB", (200, 200), (255, 255, 255))
    bordered.paste(Image.new("RGB", (140, 140), (30, 55, 95)), (30, 30))
    trimmed = auto_trim_swatch_borders(bordered)
    assert trimmed.width <= 150 and trimmed.height <= 150
    tpx = trimmed.getpixel((trimmed.width // 2, trimmed.height // 2))
    assert isinstance(tpx, tuple) and tpx[2] > tpx[0]


def test_filename_metadata_parsing_and_multi_swatch_split(tmp_path: Path) -> None:
    meta = parse_swatch_filename_metadata("Moda_Grunge_30150-11_White.jpg")
    assert meta.manufacturer == "Moda"
    assert meta.collection == "Grunge"
    assert meta.sku == "30150-11"
    assert meta.name == "White"

    meta2 = parse_swatch_filename_metadata("Kona_K001-1339_Indigo.png")
    assert meta2.manufacturer == "Robert Kaufman"
    assert meta2.collection == "Kona Solids"
    assert meta2.sku == "K001-1339"
    assert meta2.name == "Indigo"

    # Multi-swatch 2x2 flatbed scan splitting
    scan = Image.new("RGB", (400, 400), (255, 255, 255))
    colors = [(200, 40, 40), (40, 160, 60), (40, 60, 200), (220, 180, 40)]
    boxes = [(0, 0), (200, 0), (0, 200), (200, 200)]
    for (ox, oy), col in zip(boxes, colors, strict=True):
        scan.paste(Image.new("RGB", (180, 180), col), (ox + 10, oy + 10))
    regions = [
        (0.05, 0.05, 0.40, 0.40),
        (0.55, 0.05, 0.40, 0.40),
        (0.05, 0.55, 0.40, 0.40),
        (0.55, 0.55, 0.40, 0.40),
    ]
    tiles = split_multi_swatch_image(scan, regions)
    assert len(tiles) == 4
    assert tiles[0].getpixel((50, 50))[0] > 160  # type: ignore[index]
    assert tiles[1].getpixel((50, 50))[1] > 120  # type: ignore[index]

    # Folder import honors scanner DPI and filename metadata
    folder = tmp_path / "inbox"
    folder.mkdir()
    Image.new("RGB", (900, 900), (50, 90, 140)).save(
        folder / "Moda_Bella_9900-11_Navy.png", dpi=(300, 300)
    )
    store = SwatchStore(tmp_path / "swatches")
    fabrics = import_fabric_folder(folder, store)
    assert len(fabrics) == 1
    assert fabrics[0].manufacturer == "Moda"
    assert fabrics[0].collection == "Bella"
    assert fabrics[0].name == "Navy"
    assert abs(fabrics[0].swatch_scale_in - 3.0) < 1e-2


# ======================================================================
# Shorthand Parser, Bulk/Bundle/CSV & Smart Stash Planner Tests
# ======================================================================


def test_shorthand_parser_and_csv_roundtrip(tmp_path: Path) -> None:
    repo = LibraryRepository(tmp_path / "stash.db")
    try:
        fabrics = repo.list_fabrics()

        e1 = parse_stash_shorthand("3 fq Kona Indigo Bin B prewashed", fabrics)
        assert e1.fabric.name == "Kona Indigo"
        assert e1.cut_kind == "fat_quarter"
        assert e1.quantity == 3
        assert e1.location == "Bin B"
        assert e1.prewashed is True

        e2 = parse_stash_shorthand("Kona Snow 2.5yd Shelf A", fabrics)
        assert e2.fabric.name == "Kona Snow"
        assert e2.cut_kind == "yardage"
        assert abs(e2.length_in - 90.0) < 1e-6
        assert e2.location == "Shelf A"

        e3 = parse_stash_shorthand("2 charm packs Kona Sage", fabrics)
        assert e3.fabric.name == "Kona Sage"
        assert e3.cut_kind == "precut"
        assert e3.quantity == 84  # 2 packs * 42 squares

        repo.add_stash_item(e1.to_stash_item())
        repo.add_stash_item(e2.to_stash_item())
        csv_text = export_stash_csv(repo)
        assert "Kona Indigo" in csv_text
        assert "Kona Snow" in csv_text

        repo2 = LibraryRepository(tmp_path / "stash_imported.db")
        try:
            added, skipped = import_stash_csv(csv_text, repo2)
            assert added == 2
            assert skipped == []
            assert len(repo2.list_stash_items()) == 2
        finally:
            repo2.close()
    finally:
        repo.close()


def test_eligible_matcher_autocolor_backing_and_precut_planner(
    studio_window: MainWindow,
) -> None:
    repo = studio_window._library_repo
    doc = studio_window.document

    # Populate quilt with HST blocks + a 48" continuous border
    studio_window.palette.select_block_by_name("Half-Square Triangle")
    studio_window.fill_empty_cells_on_active_layer()
    add_stacked_border_layer(
        doc,
        layer_id="border_1",
        name="Outer Border",
        widths_in=BorderWidths.uniform(4.0),
        edge_fabrics=dict.fromkeys(BORDER_EDGES, "fab_1"),
        fit_to_canvas=True,
    )
    report = estimate_yardage(doc)

    fabrics = repo.list_fabrics()
    indigo = next(f for f in fabrics if f.name == "Kona Indigo")
    snow = next(f for f in fabrics if f.name == "Kona Snow")
    ochre = next(f for f in fabrics if f.name == "Kona Ochre")
    sage = next(f for f in fabrics if f.name == "Kona Sage")
    terracotta = next(f for f in fabrics if f.name == "Kona Terracotta")

    assert indigo.source_library_id is not None
    assert snow.source_library_id is not None
    assert ochre.source_library_id is not None
    assert sage.source_library_id is not None
    assert terracotta.source_library_id is not None

    # Add yardage (feasible for long border) + FQs (infeasible for continuous 48" strip)
    repo.add_stash_item(
        StashItem(
            fabric_id=indigo.source_library_id,
            cut_kind="yardage",
            width_in=44.0,
            length_in=144.0,  # 4 yd
            quantity=1,
        )
    )
    repo.add_stash_item(
        StashItem(
            fabric_id=sage.source_library_id,
            cut_kind="fat_quarter",
            width_in=22.0,
            length_in=18.0,
            quantity=16,  # 4 equiv yd, but max cut is 22"
        )
    )
    repo.add_stash_item(
        StashItem(
            fabric_id=snow.source_library_id,
            cut_kind="yardage",
            width_in=108.0,  # 108" wideback!
            length_in=72.0,  # 2 yd wideback
            quantity=1,
        )
    )
    repo.add_stash_item(
        StashItem(
            fabric_id=ochre.source_library_id,
            cut_kind="precut",
            width_in=5.0,
            length_in=5.0,
            quantity=42,  # Charm pack
        )
    )
    repo.add_stash_item(
        StashItem(
            fabric_id=terracotta.source_library_id,
            cut_kind="yardage",
            width_in=44.0,
            length_in=108.0,
            quantity=1,
        )
    )

    # 1. Eligible matcher checks yardage AND cut-size feasibility
    candidates = find_eligible_stash_fabrics(doc, report, "fab_1", repo)
    by_name = {c.fabric.name: c for c in candidates}
    assert "Kona Indigo" in by_name
    assert by_name["Kona Indigo"].cut_size_feasible is True
    assert "Kona Sage" in by_name
    assert by_name["Kona Sage"].cut_size_feasible is False
    assert "piecing" in by_name["Kona Sage"].feasibility_note.lower()

    # 2. Auto-color from stash generates feasible colorways & applies cleanly
    proposals = generate_stash_colorways(doc, report, repo, count=3)
    assert len(proposals) >= 2
    cw = apply_stash_proposal_as_colorway(doc, proposals[0])
    assert cw.name == proposals[0].name
    assert len(doc.colorways) >= 2  # Original + stash colorway

    # 3. Backing & Wideback Finder identifies 1-Piece Seamless Wideback
    backing = find_backing_stash_candidates(doc.width_in, doc.height_in, repo)
    assert any(b.fabric.name == "Kona Snow" and b.is_seamless for b in backing)

    # 4. Precut "What Can I Make?" Calculator finds Charm Pack + Fat Quarter plans
    plans = suggest_precut_quilt_plans(repo)
    labels = [p.precut_label for p in plans]
    assert any("Charm" in lbl for lbl in labels)
    assert any("Fat Quarter" in lbl for lbl in labels)


def test_stash_manager_swatch_importer_and_live_meter_ui(
    tmp_path: Path,
    studio_window: MainWindow,
) -> None:
    # 1. Shorthand + steppers + bulk + bundle tabs in StashManagerDialog
    dlg = StashManagerDialog(studio_window._library_repo, parent=studio_window)
    dlg.shorthand_edit.setText("2 fq Kona Indigo Bin C prewashed")
    added = dlg.add_cut_from_shorthand()
    assert added is not None
    assert added.location == "Bin C" and added.prewashed is True

    # Select row 0 and step +1 qty
    dlg.inventory_table.selectRow(0)
    stepped = dlg.step_selected_qty(1)
    assert stepped is not None and stepped.quantity == 3

    # Bulk entry tab commit
    dlg.bulk_table.item(0, 2).setText("1.5")  # type: ignore[union-attr]
    assert dlg.commit_bulk_entries() == 1

    # Bundle tab commit
    dlg.bundle_fabric_list.item(0).setSelected(True)  # type: ignore[union-attr]
    dlg.bundle_fabric_list.item(1).setSelected(True)  # type: ignore[union-attr]
    assert dlg.add_selected_bundle() == 2
    dlg.close()

    # 2. SwatchImportDialog DPI auto-scale + Also Add to Stash
    scan_path = tmp_path / "Moda_Grunge_30150-11_Cream.png"
    Image.new("RGB", (900, 900), (240, 232, 215)).save(scan_path, dpi=(300, 300))
    sw_dlg = SwatchImportDialog(studio_window)
    sw_dlg._apply_image_file_metadata(str(scan_path))
    sw_dlg.image_path_edit.setText(str(scan_path))
    assert abs(sw_dlg.scale_spin.value() - 3.0) < 0.05
    assert sw_dlg.manufacturer_edit.text() == "Moda"
    sw_dlg.add_to_stash_check.setChecked(True)
    si = sw_dlg.build_stash_item(fabric_id=1)
    assert si is not None and si.fabric_id == 1
    sw_dlg.close()

    # 3. BatchImportFabricsDialog Multi-Swatch Scan Splitter tab
    scan_multi = tmp_path / "multi_scan.png"
    Image.new("RGB", (600, 600), (80, 120, 160)).save(scan_multi, dpi=(300, 300))
    b_dlg = BatchImportFabricsDialog(studio_window)
    b_dlg.tabs.setCurrentIndex(2)
    b_dlg.split_file_edit.setText(str(scan_multi))
    split_fabrics = b_dlg.run_import(SwatchStore(tmp_path / "split_store"))
    assert len(split_fabrics) == 4
    b_dlg.close()

    # 4. SmartStashPlannerDialog + Live Stash Usage Meter in MainWindow
    studio_window.fill_empty_cells_on_active_layer()
    studio_window.refresh_stash_indicators()
    assert "Stash:" in studio_window.stash_meter_button.text()
    assert "covered" in studio_window.stash_meter_button.text()

    planner = SmartStashPlannerDialog(
        studio_window.document,
        studio_window._library_repo,
        parent=studio_window,
    )
    assert planner.tabs.count() == 4
    planner.close()
