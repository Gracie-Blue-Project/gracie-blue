from __future__ import annotations

import os
import sqlite3
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    FPPDesignerState,
    build_fpp_template,
    merge_adjacent_polygons,
    split_polygon_by_line,
    validate_fpp_section_sewing_order,
)
from gracie_blue.models import FPPLayer, FPPPattern, FPPPiece, FPPSection
from gracie_blue.operations import estimate_yardage
from gracie_blue.storage import (
    CURRENT_LIBRARY_SCHEMA_VERSION,
    LibraryRepository,
    SwatchStore,
    builtin_starter_fpp_patterns,
    export_fpp_pack,
    export_fpp_pattern_pdf,
    import_fpp_pack,
    load_project,
    save_project,
)
from gracie_blue.ui import (
    CanvasTool,
    FPPDesignerDialog,
    FPPEditorTool,
    MainWindow,
    render_fpp_pattern_icon,
)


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


# ======================================================================
# 1. SQLite Schema v4 Migration, Starter FPP Patterns & CRUD
# ======================================================================


def test_fpp_library_v4_migration_starters_and_crud(tmp_path: Path) -> None:
    db_path = tmp_path / "lib.db"
    repo = LibraryRepository(db_path)
    assert repo.count_fpp_patterns() == 4
    starters = repo.list_fpp_patterns()
    assert len(starters) == 4

    # Every single section in every built-in starter pattern must have a valid FPP sewing order!
    for pat in starters:
        assert pat.is_builtin is True
        assert pat.total_piece_count >= 10
        for sec in pat.sections:
            val = validate_fpp_section_sewing_order(
                [(p.piece_number, p.points) for p in sec.pieces],
                section_label=sec.label,
            )
            assert val.is_valid, f"{pat.name} Section {sec.label} failed: {val.message}"

    # CRUD: add, search, update, delete custom pattern
    custom = FPPPattern(
        name="Mountain Peak",
        width_in=10.0,
        height_in=8.0,
        notes="Simple 2-piece mountain peak",
        sections=[
            FPPSection(
                id="sec_a",
                label="A",
                width_in=10.0,
                height_in=8.0,
                pieces=[
                    FPPPiece(1, [(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)], color_slot=2),
                    FPPPiece(2, [(0.0, 0.0), (0.5, 1.0), (0.0, 1.0)], color_slot=1),
                ],
            )
        ],
    )
    saved = repo.add_fpp_pattern(custom)
    assert saved.source_library_id is not None
    assert repo.count_fpp_patterns() == 5
    assert [p.name for p in repo.list_fpp_patterns(search="Mountain")] == ["Mountain Peak"]

    saved.notes = "Updated notes"
    updated = repo.update_fpp_pattern(saved.source_library_id, saved)
    assert updated.notes == "Updated notes"
    assert repo.delete_fpp_pattern(saved.source_library_id) is True
    assert repo.count_fpp_patterns() == 4
    repo.close()

    # Simulate pre-v4 database (drop fpp_patterns & set user_version = 3) and confirm auto-upgrade
    conn = sqlite3.connect(str(db_path))
    conn.execute("DROP TABLE fpp_patterns;")
    conn.execute("DELETE FROM library_meta WHERE key = 'starter_fpp_seeded';")
    conn.execute("PRAGMA user_version = 3;")
    conn.commit()
    conn.close()

    repo2 = LibraryRepository(db_path)
    ver = int(repo2._conn.execute("PRAGMA user_version;").fetchone()[0])
    assert ver == CURRENT_LIBRARY_SCHEMA_VERSION
    assert repo2.count_fpp_patterns() == 4
    repo2.close()


# ======================================================================
# 2. FPP Splitting, Merging, Exact Y-Seam Validator & Tight Templates
# ======================================================================


def test_fpp_split_merge_undo_and_exact_y_seam_detection() -> None:
    unit = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    halves = split_polygon_by_line(unit, (0.5, 0.0), (0.5, 1.0))
    assert halves is not None
    merged = merge_adjacent_polygons(halves[0], halves[1])
    assert merged is not None
    assert len(merged) == 4

    # Construct an exact 3-piece Y-seam (Mercedez/Y junction meeting at center (0.5, 0.5)):
    # Piece 1 (top), Piece 2 (bottom-left), Piece 3 (bottom-right) — NO straight line peels any one!
    y_pieces = [
        (1, [(0.0, 0.0), (1.0, 0.0), (1.0, 0.5), (0.5, 0.5), (0.0, 0.5)]),
        (2, [(0.0, 0.5), (0.5, 0.5), (0.5, 1.0), (0.0, 1.0)]),
        (3, [(0.5, 0.5), (1.0, 0.5), (1.0, 1.0), (0.5, 1.0)]),
    ]
    # Note: y_pieces actually has a horizontal straight seam along y=0.5! So Piece 1 CAN peel!
    val_t_seam = validate_fpp_section_sewing_order(y_pieces, section_label="A")
    assert val_t_seam.is_valid is True

    # True Y-seam: 3 rays at 120° meeting at (0.5, 0.5) -> no pair of edges is collinear!
    true_y = [
        (1, [(0.5, 0.5), (0.5, 0.0), (1.0, 0.0), (1.0, 0.8)]),
        (2, [(0.5, 0.5), (1.0, 0.8), (1.0, 1.0), (0.0, 1.0), (0.0, 0.8)]),
        (3, [(0.5, 0.5), (0.0, 0.8), (0.0, 0.0), (0.5, 0.0)]),
    ]
    val_y = validate_fpp_section_sewing_order(true_y, section_label="A")
    assert val_y.is_valid is False
    assert "Y-seam" in val_y.message
    assert set(val_y.conflicting_ids) == {1, 2, 3}

    # Moving piece 1 to Section B resolves the Y-seam in Section A!
    val_a_fixed = validate_fpp_section_sewing_order(true_y[1:], section_label="A")
    assert val_a_fixed.is_valid is True

    # FPPDesignerState interactive splits, section assign, undo/redo
    state = FPPDesignerState(name="Split Demo", width_in=12.0, height_in=12.0)
    assert state.add_split_line((0.5, 0.0), (0.5, 1.0)) == 1
    assert len(state.pieces) == 2
    assert state.add_split_line((0.0, 0.5), (0.5, 0.5)) == 1
    assert len(state.pieces) == 3
    assert state.can_undo is True
    assert state.undo() is True
    assert len(state.pieces) == 2
    assert state.redo() is True
    assert len(state.pieces) == 3

    # Assign rightmost piece to Section B -> valid 2-section pattern
    right_piece = state.piece_at_point((0.75, 0.5))
    assert right_piece is not None
    assert state.assign_section(right_piece.piece_id, "B") is True
    assert state.section_labels() == ["A", "B"]
    vals = state.validate_all_sections()
    assert all(v.is_valid for v in vals.values())

    # Tight per-section template sizing: Section B covers x=[0.5, 1.0] -> 6" + 0.5" SA = 6.5"
    pat = state.to_pattern()
    sec_b = next(s for s in pat.sections if s.label == "B")
    tmpl_b = build_fpp_template(sec_b, seam_allowance_in=0.25, mirror=True)
    assert tmpl_b.width_in == pytest.approx(6.5)
    assert tmpl_b.height_in == pytest.approx(12.5)


# ======================================================================
# 3. .graciefpp Pack Export/Import & Assembly Key + Mirrored PDF
# ======================================================================


def test_fpp_pack_io_and_assembly_key_pdf(qapp: QApplication, tmp_path: Path) -> None:
    starters = builtin_starter_fpp_patterns()
    heart = next(p for p in starters if "Heart" in p.name)

    pack_path = tmp_path / "hearts.graciefpp"
    export_fpp_pack([heart], pack_path)
    loaded = import_fpp_pack(pack_path)
    assert len(loaded) == 1
    assert loaded[0].name == heart.name
    assert len(loaded[0].sections) == 2
    assert loaded[0].total_piece_count == heart.total_piece_count

    # Export standalone Assembly Key (Page 1) + Mirrored 1:1 Sections (Page 2+)
    pdf_path = tmp_path / "origami_heart_fpp.pdf"
    pages = export_fpp_pattern_pdf(heart, pdf_path)
    # 1 Assembly Key page + at least 2 mirrored section pages (A and B)
    assert pages >= 3
    assert pdf_path.exists() and pdf_path.stat().st_size > 2000

    # Thumbnail icon renders cleanly
    icon = render_fpp_pattern_icon(heart, 44)
    assert not icon.isNull()


# ======================================================================
# 4. FPP Designer Dialog, FPP Library Tab & Quilt Canvas Placement
# ======================================================================


def test_fpp_designer_workshop_and_quilt_integration(
    window: MainWindow, qapp: QApplication, tmp_path: Path
) -> None:
    # Verify FPP tab exists in AssetPaletteWidget and lists built-in FPP patterns
    assert window.palette.upper_tabs.count() == 2
    assert window.palette.upper_tabs.tabText(1) == "FPP"
    assert window.palette.fpp_list.count() == 4
    assert hasattr(window, "action_fpp_designer")

    # Open FPPDesignerDialog from the starter Origami Heart
    heart = window._library_repo.get_fpp_pattern_by_name("Origami Heart (2-Section FPP)")
    assert heart is not None
    dlg = FPPDesignerDialog(
        initial_pattern=heart,
        fabrics=window._library_repo.list_fabrics(),
        blocks=window._library_repo.list_blocks(),
        parent=window,
    )
    qapp.processEvents()
    assert "All sections valid" in dlg.validation_label.text()

    # Exercise tools and step-through sewing preview
    dlg.set_tool(FPPEditorTool.PAINT_FABRIC)
    assert "Paint Fabric" in dlg.hint_label.text()
    dlg.step_preview_check.setChecked(True)
    dlg.step_slider.setValue(2)
    qapp.processEvents()
    assert "A2 /" in dlg.step_label.text()

    built = dlg.build_pattern()
    assert built.name == "Origami Heart (2-Section FPP) Copy"
    assert len(built.sections) == 2
    dlg.close()

    # Save custom pattern to library & place directly onto quilt canvas
    saved = window._save_fpp_pattern_to_library(built)
    window._refresh_palette()
    assert window.palette.fpp_list.count() == 5

    layer = window.place_fpp_pattern_on_quilt(saved)
    assert isinstance(layer, FPPLayer)
    assert len(layer.sections) == 2
    assert sum(len(s.pieces) for s in layer.sections) == saved.total_piece_count

    # Placed FPP pattern flows cleanly into Yardage Estimator and .gracie save/reload
    report = estimate_yardage(window.document)
    assert report.total_piece_count == saved.total_piece_count
    assert report.total_recommended_yards > 0.0

    # Verify FPPDesignerDialog launches cleanly through real MainWindow actions/buttons
    launched_titles: list[str] = []
    orig_exec = FPPDesignerDialog.exec

    def _fake_exec(self_dlg: FPPDesignerDialog) -> int:
        launched_titles.append(self_dlg.windowTitle())
        return int(FPPDesignerDialog.DialogCode.Rejected)

    FPPDesignerDialog.exec = _fake_exec  # type: ignore[method-assign]
    try:
        window.action_fpp_designer.trigger()
        window.palette.design_fpp_button.click()
        window.palette.edit_fpp_button.click()
        window.apply_theme("dark")
        window.action_fpp_designer.trigger()
        window.apply_theme("light")
    finally:
        FPPDesignerDialog.exec = orig_exec  # type: ignore[method-assign]
    assert len(launched_titles) == 4

    # Placed multi-section FPP pattern moves cleanly with the Select/Move tool (all sections!)
    window.set_tool(CanvasTool.SELECT_CELLS)
    qapp.processEvents()
    orig_x = layer.sections[0].x_in
    orig_y = layer.sections[0].y_in
    cx = orig_x + layer.sections[0].width_in * 0.5
    cy = orig_y + layer.sections[0].height_in * 0.5
    window.canvas.drag_inch_points((cx, cy), (cx + 5.0, cy + 3.0))
    qapp.processEvents()
    assert window.canvas.selected_freeform_item == (layer.id, "fpp_layer", "__all__")
    for sec in layer.sections:
        assert sec.x_in == pytest.approx(orig_x + 5.0, abs=0.75)
        assert sec.y_in == pytest.approx(orig_y + 3.0, abs=0.75)

    # Scale & rotate FPP pattern cleanly
    moved_cx = layer.sections[0].x_in + layer.sections[0].width_in * 0.5
    moved_cy = layer.sections[0].y_in + layer.sections[0].height_in * 0.5
    orig_w = layer.sections[0].width_in
    window.update_freeform_item_transform(
        layer.id, "fpp_layer", "__all__", moved_cx, moved_cy, 1.5, 45.0
    )
    for sec in layer.sections:
        assert sec.width_in == pytest.approx(orig_w * 1.5)
        assert sec.rotation_deg == pytest.approx(45.0)

    save_path = tmp_path / "quilt_with_fpp.gracie"
    save_project(window.document, save_path)
    reloaded = load_project(save_path)
    reloaded_fpp = reloaded.get_layer(layer.id)
    assert isinstance(reloaded_fpp, FPPLayer)
    assert len(reloaded_fpp.sections) == 2


def test_fpp_designer_reference_photo_unscaled_transform_and_crop(
    qapp: QApplication, tmp_path: Path
) -> None:
    from PIL import Image

    # Create a distinct non-square 320x160 test photo (left half blue, right half coral)
    img = Image.new("RGB", (320, 160), (40, 90, 180))
    for y in range(160):
        for x in range(160, 320):
            img.putpixel((x, y), (220, 95, 75))
    photo_path = tmp_path / "wide_subject.png"
    img.save(photo_path)

    dlg = FPPDesignerDialog()
    qapp.processEvents()
    assert not dlg.canvas.has_reference_photo
    assert not dlg.set_crop_ref_btn.isEnabled()

    # Load photo -> unmodified native size (scale=1.0), unlocked, auto-enters POSITION_PHOTO mode
    assert dlg.load_reference_photo(str(photo_path)) is True
    qapp.processEvents()
    assert dlg.canvas.has_reference_photo
    assert dlg.canvas._ref_pixmap is not None
    assert (dlg.canvas._ref_pixmap.width(), dlg.canvas._ref_pixmap.height()) == (320, 160)
    assert dlg.canvas._ref_scale == pytest.approx(1.0)
    assert dlg.canvas.reference_photo_locked is False
    assert dlg.canvas.reference_cropped_pixmap is None
    assert dlg.canvas._tool == FPPEditorTool.POSITION_PHOTO
    assert dlg.set_crop_ref_btn.isEnabled()

    # Move, scale, rotate, and flip freely without distorting or locking
    dlg.canvas.set_reference_transform(
        offset_x=35.0, offset_y=-20.0, scale=1.4, rotation_deg=15.0, flip_h=True
    )
    qapp.processEvents()
    assert dlg.ref_scale_spin.value() == pytest.approx(140.0)
    assert dlg.ref_rot_spin.value() == pytest.approx(15.0)
    assert dlg.ref_flip_h_check.isChecked() is True
    assert dlg.canvas.reference_cropped_pixmap is None

    # Click "Set & Crop Photo" -> bakes cropped pixmap to FPP frame and switches to SPLIT_LINE
    dlg._on_toggle_set_crop_ref()
    qapp.processEvents()
    assert dlg.canvas.reference_photo_locked is True
    assert dlg.canvas.reference_cropped_pixmap is not None
    assert not dlg.canvas.reference_cropped_pixmap.isNull()
    assert dlg.canvas._tool == FPPEditorTool.SPLIT_LINE
    assert "Re-Adjust" in dlg.set_crop_ref_btn.text()

    # Click "Re-Adjust Photo" -> returns non-destructively to original 320x160 photo & transform
    dlg._on_toggle_set_crop_ref()
    qapp.processEvents()
    assert dlg.canvas.reference_photo_locked is False
    assert dlg.canvas.reference_cropped_pixmap is None
    assert dlg.canvas._tool == FPPEditorTool.POSITION_PHOTO
    assert dlg.canvas._ref_scale == pytest.approx(1.4)
    assert dlg.canvas._ref_offset_x == pytest.approx(35.0)
    dlg.close()
