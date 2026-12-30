from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtWidgets import QApplication

from gracie_blue.geometry.block_builder import BlockDesignerState, SubUnitKind
from gracie_blue.geometry.block_builder.precision import (
    auto_extend_block_segment,
    block_sewability_warnings,
    move_block_vertex,
    offset_block_seam,
    stamp_subunit_span,
    subdivide_block_seam,
)
from gracie_blue.geometry.drafting_grid import DraftingGridSpec, RulerGuide, SnapSettings
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.block_designer import BlockDesignerDialog
from gracie_blue.ui.block_designer.tools import BlockEditorTool


def test_block_precision_geometry_ops() -> None:
    state = BlockDesignerState(grid_cols=4, grid_rows=4)
    # Auto-extend short diagonal to full block boundary
    ext = auto_extend_block_segment(state, (0.25, 0.25), (0.75, 0.75))
    assert ext is not None
    assert math.hypot(ext[0][0], ext[0][1]) < 1e-4
    assert math.hypot(ext[1][0] - 1.0, ext[1][1] - 1.0) < 1e-4

    # Offset top boundary inward by 3" on a 12" block -> y = 0.25
    assert offset_block_seam(
        state, (0.0, 0.0), (1.0, 0.0), 3.0, block_width_in=12.0, block_height_in=12.0, side=1.0
    )
    assert len(state.patches) == 2

    # Move vertex on the offset seam from (0, 0.25) -> (0, 0.5)
    moved = move_block_vertex(state, (0.0, 0.25), (0.0, 0.5))
    assert moved == (0.0, 0.5)
    assert state.undo() is True
    assert state.redo() is True

    # Subdivide bottom boundary into 3 equal vertical bands
    assert subdivide_block_seam(state, (0.0, 1.0), (1.0, 1.0), 3) == 2

    # Multi-cell span stamp (2x1 Flying Geese + Square-in-a-Square + Hourglass + Strip Set)
    s2 = BlockDesignerState(grid_cols=4, grid_rows=4)
    assert stamp_subunit_span(s2, 0, 0, 1, 0, SubUnitKind.FLYING_GEESE)
    assert stamp_subunit_span(s2, 2, 0, 3, 1, SubUnitKind.SQUARE_IN_SQUARE)
    assert stamp_subunit_span(s2, 0, 2, 1, 3, SubUnitKind.HOURGLASS)
    assert stamp_subunit_span(s2, 2, 2, 3, 3, SubUnitKind.STRIP_SET)
    assert len(s2.patches) >= 12

    # Sewability warning catches tiny slivers at 6" block size
    s3 = BlockDesignerState(grid_cols=4, grid_rows=4)
    s3.add_seam((0.0, 0.03), (1.0, 0.03))
    warns = block_sewability_warnings(s3, width_in=6.0, height_in=6.0, min_piece_in=0.5)
    assert len(warns) >= 1


def test_block_designer_precision_ui_and_layout(qapp: QApplication, tmp_path: Path) -> None:
    repo = LibraryRepository(tmp_path / "blk.db")
    dlg = BlockDesignerDialog(fabrics=repo.list_fabrics())
    dlg.resize(1280, 720)
    dlg.show()
    qapp.processEvents()

    # Switch through all 5 drafting grid modes
    for mode in ("rectangular", "inch", "octagonal", "polar", "isometric"):
        dlg.grid_mode_picker.set_spec(DraftingGridSpec(mode=mode))  # type: ignore[arg-type]
        dlg.canvas.set_grid_spec(dlg.grid_mode_picker.spec)
        assert dlg.canvas.grid_spec.mode == mode

    # Add guide + construction circle and confirm intersection snapping
    dlg.canvas.add_ruler_guide(RulerGuide(id="g1", orientation="h", pos_norm=0.5))
    dlg.canvas.add_construction_item("circle", (0.5, 0.5), (0.75, 0.5))
    dlg.canvas.set_snap_settings(SnapSettings(snap_grid=False, snap_intersections=True))
    res = dlg.canvas.resolve_snap((0.76, 0.49))
    assert res.kind == "intersection"
    assert abs(res.point[0] - 0.75) < 1e-2

    # Switch through all 3 new tools
    for tool in (
        BlockEditorTool.EDIT_VERTICES,
        BlockEditorTool.OFFSET_SEAM,
        BlockEditorTool.CONSTRUCTION,
    ):
        dlg.set_tool(tool)
        qapp.processEvents()
        assert dlg.canvas.tool == tool

    # Sewability overlay toggle
    dlg.sew_overlay_check.setChecked(True)
    assert dlg.canvas.show_sewability_overlay is True

    # Confirm top options bar fits cleanly inside 1280px width
    dlg.set_tool(BlockEditorTool.DRAW_SEAM)
    qapp.processEvents()
    assert dlg.width() <= 1280

    dlg.close()
    repo.close()
