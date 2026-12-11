from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    BlockDesignerState,
    SubUnitKind,
    SymmetryMode,
    polygon_signed_area,
)
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import BlockDesignerDialog, BlockEditorTool, MainWindow


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture()
def window(qapp: QApplication) -> Generator[MainWindow]:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    win.show()
    qapp.processEvents()
    yield win
    win._is_modified = False
    win.close()
    repo.close()


@pytest.mark.parametrize(
    ("kind", "expected_patches"),
    [
        (SubUnitKind.DRUNKARDS_PATH, 2),
        (SubUnitKind.ORANGE_PEEL, 3),
        (SubUnitKind.ARCH, 2),
        (SubUnitKind.CIRCLE, 5),
    ],
)
def test_curved_subunits_produce_exact_unit_area_patches(
    kind: SubUnitKind,
    expected_patches: int,
) -> None:
    state = BlockDesignerState(grid_cols=1, grid_rows=1)
    assert state.stamp_subunit(0, 0, kind, rotation_deg=0)
    assert len(state.patches) == expected_patches
    total_area = sum(abs(polygon_signed_area(p.points)) for p in state.patches)
    assert total_area == pytest.approx(1.0, abs=1e-4)

    # All curved sub-units also erase cleanly in a single click!
    mid_seg = state.segments[len(state.segments) // 2]
    mid_pt = ((mid_seg[0][0] + mid_seg[1][0]) * 0.5, (mid_seg[0][1] + mid_seg[1][1]) * 0.5)
    assert state.erase_seam_near(mid_pt)
    assert len(state.patches) == 1
    assert state.segments == []


def test_quadratic_bezier_curve_seams_symmetry_and_whole_curve_erase() -> None:
    # Draw one curved arc across a quadrant with 4-way mirror -> splits into 5 clean regions
    state = BlockDesignerState(grid_cols=2, grid_rows=2, symmetry=SymmetryMode.MIRROR_4)
    assert state.add_curve_seam((0.0, 0.5), (0.35, 0.35), (0.5, 0.0), steps=12)
    assert len(state.patches) == 5
    total_area = sum(abs(polygon_signed_area(p.points)) for p in state.patches)
    assert total_area == pytest.approx(1.0, abs=1e-4)

    # Clicking near one point on the curve erases the ENTIRE 4-way curved stroke at once
    sample_seg = state.segments[0]
    hit_pt = (
        (sample_seg[0][0] + sample_seg[1][0]) * 0.5,
        (sample_seg[0][1] + sample_seg[1][1]) * 0.5,
    )
    assert state.erase_seam_near(hit_pt)
    assert state.segments == []
    assert len(state.patches) == 1

    # Undo restores the full 5-patch curved block
    assert state.undo()
    assert len(state.patches) == 5


def test_whole_block_rotate_and_flip_with_undo() -> None:
    state = BlockDesignerState(grid_cols=2, grid_rows=2)
    assert state.stamp_subunit(0, 0, SubUnitKind.DRUNKARDS_PATH, rotation_deg=0)
    p_corner = state.patch_index_at((0.1, 0.1))
    assert p_corner is not None
    assert state.paint_patch_slot(p_corner, 3)

    # Rotate 90° CW -> top-left corner (0.1, 0.1) moves to top-right (0.9, 0.1)
    state.rotate_block_90(ccw=False)
    tr_idx = state.patch_index_at((0.9, 0.1))
    assert tr_idx is not None
    assert next(p for p in state.patches if p.patch_index == tr_idx).color_slot == 3

    # Flip horizontally -> moves back to top-left (0.1, 0.1)
    state.flip_block(vertical=False)
    tl_idx = state.patch_index_at((0.1, 0.1))
    assert tl_idx is not None
    assert next(p for p in state.patches if p.patch_index == tl_idx).color_slot == 3

    # Undo restores pre-flip state
    assert state.undo()
    tr_again = state.patch_index_at((0.9, 0.1))
    assert tr_again is not None
    assert next(p for p in state.patches if p.patch_index == tr_again).color_slot == 3


def test_block_designer_start_from_existing_block_curves_and_preview_ui(
    window: MainWindow,
) -> None:
    all_blocks = window._library_repo.list_blocks()
    dialog = BlockDesignerDialog(library_blocks=all_blocks, parent=window)

    # 1. Template picker lists all library blocks and supports live search filtering
    assert dialog.template_combo.count() == len(all_blocks) + 1
    dialog.template_search_edit.setText("Sawtooth Star")
    assert dialog.template_combo.count() >= 2  # Blank + Sawtooth Star

    sawtooth = next(b for b in all_blocks if b.name == "Sawtooth Star")
    assert dialog.load_template_block(sawtooth)
    assert len(dialog.state.patches) == len(sawtooth.patches)
    assert dialog.name_edit.text() == "Sawtooth Star Variant"
    assert dialog.btn_undo.isEnabled()

    # Built-in template is never overwritten when saved
    built = dialog.build_block()
    assert built.source_library_id is None
    assert built.name == "Sawtooth Star Variant"

    # Undo reverts back to blank canvas cleanly
    dialog._on_undo()
    assert len(dialog.state.patches) == 1

    # 2. Switch to Draw Curve tool, draw curved seam, and test 3x3 alternating preview
    dialog.set_tool(BlockEditorTool.DRAW_CURVE)
    assert "Draw Curve" in dialog.hint_label.text()
    assert dialog.canvas.draw_curve_norm((0.0, 0.0), (0.8, 0.2), (1.0, 1.0))
    assert len(dialog.state.patches) == 2

    idx_3x3 = dialog.preview_grid_combo.findData(3)
    assert idx_3x3 >= 0
    dialog.preview_grid_combo.setCurrentIndex(idx_3x3)
    dialog.preview_alt_rotate_check.setChecked(True)
    assert dialog.repeat_preview.repeat_count == 3
    assert dialog.repeat_preview.alternating_rotate is True

    dialog.close()


def test_block_suggested_and_minimum_sizes_end_to_end(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    from gracie_blue.models import GridLayer, GridSpec
    from gracie_blue.operations import estimate_yardage
    from gracie_blue.storage import (
        LibraryRepository,
        export_blocks_pack,
        import_blocks_pack,
        load_project,
        save_project,
    )

    all_blocks = window._library_repo.list_blocks()
    assert all(
        b.suggested_size_in is not None
        and b.min_size_in is not None
        and b.min_size_in <= b.suggested_size_in
        for b in all_blocks
    )

    # 1. BlockDesignerDialog sets/auto-calculates sizes and updates live smallest-piece readout
    dlg = BlockDesignerDialog(library_blocks=all_blocks, parent=window)
    sawtooth = next(b for b in all_blocks if b.name == "Sawtooth Star")
    assert dlg.load_template_block(sawtooth)
    assert dlg.suggested_size_spin.value() == pytest.approx(12.0)
    assert dlg.min_size_spin.value() == pytest.approx(6.0)
    assert "smallest piece" in dlg.sewability_label.text()

    dlg.name_edit.setText("Heirloom Star")
    dlg.suggested_size_spin.setValue(16.0)
    dlg.min_size_spin.setValue(8.0)
    built = dlg.build_block()
    assert built.suggested_size_in == pytest.approx(16.0)
    assert built.min_size_in == pytest.approx(8.0)

    # Clicking Auto computes ruler-friendly sizes
    dlg._on_auto_fill_sizes()
    assert dlg.suggested_size_spin.value() >= dlg.min_size_spin.value() >= 2.0
    dlg.close()

    # 2. Persistence across SQLite LibraryRepository, .gracieblock, and .gracie
    db_path = tmp_path / "sizes.db"
    with LibraryRepository(db_path, seed=False) as repo:
        saved = repo.add_block(built)
        assert saved.suggested_size_in == pytest.approx(16.0)
        assert saved.min_size_in == pytest.approx(8.0)
    with LibraryRepository(db_path, seed=False) as repo:
        reloaded = repo.get_block_by_name("Heirloom Star")
        assert reloaded is not None
        assert reloaded.suggested_size_in == pytest.approx(16.0)
        assert reloaded.min_size_in == pytest.approx(8.0)

    pack_path = tmp_path / "sizes.gracieblock"
    export_blocks_pack([built], pack_path)
    imported = import_blocks_pack(pack_path)
    assert imported[0].suggested_size_in == pytest.approx(16.0)
    assert imported[0].min_size_in == pytest.approx(8.0)

    # 3. Palette tooltip shows Suggested & Min sizes
    assert window.palette.select_block_by_name("Sawtooth Star")
    cur_item = window.palette.block_list.currentItem()
    assert cur_item is not None
    assert 'Suggested: 12"' in cur_item.toolTip()
    assert 'Min: 6"' in cur_item.toolTip()

    # 4. Placing Sawtooth Star into a tiny 4" cell is ALLOWED (non-blocking) and emits advisories
    tiny_layer = window.add_custom_grid_layer(
        "Mini Grid",
        GridSpec(
            grid_type="square",
            cols=2,
            rows=2,
            cell_width_in=4.0,
            cell_height_in=4.0,
            fit_to_canvas=False,
        ),
    )
    assert isinstance(tiny_layer, GridLayer)
    window._place_or_rotate_cell("0,0")
    assert "0,0" in tiny_layer.cells
    assert "recommended min" in window.statusBar().currentMessage()

    report = estimate_yardage(window.document)
    assert len(report.size_warnings) >= 1
    assert "Sawtooth Star" in report.size_warnings[0]
    assert "Block Size Advisories" in report.format_text_report()

    # .gracie round-trip preserves block sizing metadata
    proj_path = tmp_path / "mini_star.gracie"
    save_project(window.document, proj_path)
    reloaded_doc = load_project(proj_path)
    reloaded_star = next(b for b in reloaded_doc.blocks.values() if b.name == "Sawtooth Star")
    assert reloaded_star.suggested_size_in == pytest.approx(12.0)
    assert reloaded_star.min_size_in == pytest.approx(6.0)

    # 5. Modular grid automatically adopts a selected block's Suggested Size
    mod_layer = window.add_custom_grid_layer(
        "Modular Test",
        GridSpec(grid_type="modular", cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0),
    )
    window.select_active_layer(mod_layer.id)
    assert window.tool_options.modular_grid_mode is True
    log_cabin = next(b for b in all_blocks if b.name == "Log Cabin")
    window._on_palette_block_selected(log_cabin)
    assert window.tool_options.modular_width_spin.value() == pytest.approx(10.0)
    assert window.tool_options.modular_height_spin.value() == pytest.approx(10.0)
