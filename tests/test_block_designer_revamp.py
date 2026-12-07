from __future__ import annotations

import os
from collections.abc import Generator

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
