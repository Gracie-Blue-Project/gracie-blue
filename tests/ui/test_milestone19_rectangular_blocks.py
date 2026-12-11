from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import BlockDesignerState, SymmetryMode
from gracie_blue.geometry.grid import snap_modular_block_position
from gracie_blue.models import (
    Block,
    CellPlacement,
    Fabric,
    FloatingBlock,
    GridLayer,
    GridSpec,
    Patch,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations.yardage import estimate_yardage
from gracie_blue.storage import (
    export_blocks_pack,
    import_blocks_pack,
    load_project,
    save_project,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.storage.starter_catalog import builtin_starter_blocks
from gracie_blue.ui.block_designer import BLOCK_CANVAS_SIZE, BlockDesignerDialog
from gracie_blue.ui.icons import render_block_icon
from gracie_blue.ui.main_window import MainWindow


def test_rectangular_block_model_aspect_and_sizing_helpers() -> None:
    geese = next(b for b in builtin_starter_blocks() if b.name == "Flying Geese (2:1)")
    house = next(b for b in builtin_starter_blocks() if b.name == "Tall House (3:4)")
    sq = next(b for b in builtin_starter_blocks() if b.name == "Solid Square")

    assert geese.is_rectangular is True
    assert geese.aspect_ratio == pytest.approx(2.0)
    assert geese.aspect_label() == "2:1"
    assert geese.effective_suggested_size_in() == (8.0, 4.0)
    assert geese.effective_min_size_in() == (4.0, 2.0)
    # At 8" x 4", sky triangles are 4" x 4" -> smallest piece = 4.0"
    assert geese.smallest_piece_at_rect_in(8.0, 4.0) == pytest.approx(4.0)

    assert house.is_rectangular is True
    assert house.aspect_ratio == pytest.approx(0.75)
    assert house.aspect_label() == "3:4"
    assert house.effective_suggested_size_in() == (9.0, 12.0)
    assert house.effective_min_size_in() == (6.0, 8.0)
    # Upper wall strip is 0.125 * 12" = 1.5" tall
    assert house.smallest_piece_at_rect_in(9.0, 12.0) == pytest.approx(1.5)

    assert sq.is_rectangular is False
    assert sq.aspect_label() == "1:1"
    assert sq.effective_suggested_size_in() == (6.0, 6.0)

    # Auto recommendation preserves 2:1 aspect ratio
    (mw, mh), (sw, sh) = geese.recommended_rect_sizes_in()
    assert mw == pytest.approx(mh * 2.0)
    assert sw == pytest.approx(sh * 2.0)
    assert sw >= mw >= 4.0


def test_rectangular_block_sqlite_project_and_pack_round_trip(tmp_path: Path) -> None:
    rect_blk = Block(
        name="Custom Strip 3x2",
        grid_cols=3,
        grid_rows=2,
        suggested_size_in=9.0,
        suggested_height_in=6.0,
        min_size_in=4.5,
        min_height_in=3.0,
        patches=[
            Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 0.5), (0.0, 0.5)], color_slot=1),
            Patch(1, [(0.0, 0.5), (1.0, 0.5), (1.0, 1.0), (0.0, 1.0)], color_slot=2),
        ],
    )

    # SQLite Library round-trip
    repo = LibraryRepository(db_path=tmp_path / "lib.db")
    try:
        saved = repo.add_block(rect_blk)
        loaded = repo.get_block(saved.source_library_id or 0)
        assert loaded is not None
        assert (loaded.grid_cols, loaded.grid_rows) == (3, 2)
        assert loaded.effective_suggested_size_in() == (9.0, 6.0)
        assert loaded.effective_min_size_in() == (4.5, 3.0)
    finally:
        repo.close()

    # .gracieblock pack round-trip
    pack_path = tmp_path / "rect.gracieblock"
    export_blocks_pack([rect_blk], pack_path)
    imported = import_blocks_pack(pack_path)
    assert len(imported) == 1
    assert imported[0].effective_suggested_size_in() == (9.0, 6.0)
    assert imported[0].effective_min_size_in() == (4.5, 3.0)

    # .gracie project round-trip
    doc = QuiltDocument(
        name="Rect Project",
        width_in=24.0,
        height_in=24.0,
        blocks={"rect": rect_blk},
    )
    proj_path = tmp_path / "rect.gracie"
    save_project(doc, proj_path)
    reloaded_doc = load_project(proj_path)
    assert reloaded_doc.blocks["rect"].effective_suggested_size_in() == (9.0, 6.0)
    assert reloaded_doc.blocks["rect"].effective_min_size_in() == (4.5, 3.0)


def test_block_designer_state_rotate_swaps_grid_and_undo_restores() -> None:
    state = BlockDesignerState(grid_cols=4, grid_rows=2, symmetry=SymmetryMode.ROTATE_4)
    state.set_grid_dimensions(4, 2)
    assert state.symmetry == SymmetryMode.MIRROR_4

    state.rotate_block_90()
    assert (state.grid_cols, state.grid_rows) == (2, 4)
    assert state.undo() is True
    assert (state.grid_cols, state.grid_rows) == (4, 2)
    assert state.redo() is True
    assert (state.grid_cols, state.grid_rows) == (2, 4)


def test_rotated_modular_block_footprint_and_flush_snapping() -> None:
    # A 12" x 6" block rotated 90° has a 6" x 12" footprint
    anchor = FloatingBlock(
        id="m1",
        block_key="geese",
        x_in=3.0,
        y_in=6.0,
        width_in=12.0,
        height_in=6.0,
        rotation_deg=90.0,
    )
    assert anchor.footprint_size_in() == pytest.approx((6.0, 12.0))

    # Moving another 6" x 12" block near x=9.2 should snap flush to x=9.0 (right edge of m1 is 6.0)
    cx, cy, _guides = snap_modular_block_position(
        9.2,
        6.1,
        6.0,
        12.0,
        [anchor],
        bounds=RectBounds(0.0, 0.0, 48.0, 48.0),
        snap_enabled=True,
        snap_increment_in=1.0,
    )
    assert cx == pytest.approx(9.0)
    assert cy == pytest.approx(6.0)


def test_yardage_size_warning_for_rectangular_block() -> None:
    house = next(b for b in builtin_starter_blocks() if b.name == "Tall House (3:4)")
    house.is_builtin = False
    fab = Fabric(name="Snow", color_hex="#F7F7F4")
    doc = QuiltDocument(
        name="Small House Test",
        width_in=12.0,
        height_in=12.0,
        fabrics={"f1": fab},
        blocks={"house": house},
        layers=[
            GridLayer(
                id="g1",
                name="Main",
                grid_spec=GridSpec(
                    cols=4,
                    rows=2,
                    cell_width_in=3.0,
                    cell_height_in=6.0,
                    fit_to_canvas=False,
                ),
                cells={"0,0": CellPlacement(block_key="house", slot_fabrics={1: "f1"})},
            )
        ],
    )
    report = estimate_yardage(doc)
    assert any("Tall House (3:4)" in w and '6" × 8"' in w for w in report.size_warnings)


def test_ui_block_designer_true_aspect_brick_preview_and_modular_auto_size(
    tmp_path: Path,
) -> None:
    app = QApplication.instance() or QApplication([])
    geese = next(b for b in builtin_starter_blocks() if b.name == "Flying Geese (2:1)")
    house = next(b for b in builtin_starter_blocks() if b.name == "Tall House (3:4)")

    # True-aspect icon renders cleanly without crashing
    icon_2x1 = render_block_icon(geese, 48)
    assert not icon_2x1.isNull()

    # Block Designer opens rectangular block at true aspect ratio
    dlg = BlockDesignerDialog(initial_block=geese, edit_in_place=True)
    try:
        assert dlg.canvas.canvas_width == pytest.approx(BLOCK_CANVAS_SIZE)
        assert dlg.canvas.canvas_height == pytest.approx(BLOCK_CANVAS_SIZE / 2.0)
        assert (dlg.grid_cols_spin.value(), dlg.grid_rows_spin.value()) == (2, 1)
        assert dlg.grid_combo.currentText() == "2×1 (2:1 Wide)"
        assert dlg.suggested_size_spin.value() == pytest.approx(8.0)
        assert dlg.suggested_height_spin.value() == pytest.approx(4.0)

        # Brick offset toggle works in Repeat Preview
        dlg.preview_brick_check.setChecked(True)
        assert dlg.repeat_preview.brick_offset is True

        # Rotating 90° swaps grid dims (2x1 -> 1x2) and W x H sizes (8x4 -> 4x8)
        dlg._on_rotate_block()
        assert (dlg.state.grid_cols, dlg.state.grid_rows) == (1, 2)
        assert dlg.canvas.canvas_width == pytest.approx(BLOCK_CANVAS_SIZE / 2.0)
        assert dlg.canvas.canvas_height == pytest.approx(BLOCK_CANVAS_SIZE)
        assert dlg.suggested_size_spin.value() == pytest.approx(4.0)
        assert dlg.suggested_height_spin.value() == pytest.approx(8.0)

        built = dlg.build_block()
        assert (built.grid_cols, built.grid_rows) == (1, 2)
        assert built.effective_suggested_size_in() == (4.0, 8.0)
    finally:
        dlg.close()

    # MainWindow Modular auto-sizing + rectangular SquareGrid 180° click-rotation
    repo = LibraryRepository(db_path=tmp_path / "ui_lib.db")
    win = MainWindow(library_repo=repo)
    try:
        # Switch to Modular layer and select Tall House (3:4) -> auto-sets 9" x 12"
        win.add_custom_grid_layer(
            "Modular Layer",
            GridSpec(grid_type="modular", cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0),
        )
        app.processEvents()
        win._on_palette_block_selected(house)
        assert win.tool_options.modular_width_spin.value() == pytest.approx(9.0)
        assert win.tool_options.modular_height_spin.value() == pytest.approx(12.0)

        # Rectangular 8" x 4" SquareGrid + Flying Geese (2:1): second click rotates 180° (not 90°)
        rect_grid = win.add_custom_grid_layer(
            "Geese Grid",
            GridSpec(
                grid_type="square",
                cols=3,
                rows=6,
                cell_width_in=8.0,
                cell_height_in=4.0,
                fit_to_canvas=False,
            ),
        )
        app.processEvents()
        for i in range(win.palette.block_list.count()):
            if win.palette.block_list.item(i).text() == "Flying Geese (2:1)":
                win.palette.block_list.setCurrentRow(i)
                break
        app.processEvents()
        win._on_cell_clicked("0,0", Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        assert rect_grid.cells["0,0"].rotation_deg == 0
        win._on_cell_clicked("0,0", Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        assert rect_grid.cells["0,0"].rotation_deg == 180
    finally:
        win._is_modified = False
        win.close()
        repo.close()
