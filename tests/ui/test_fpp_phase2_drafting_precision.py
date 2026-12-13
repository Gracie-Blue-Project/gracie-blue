from __future__ import annotations

import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    FPPDesignerState,
    SymmetryMode,
    extend_split_segment_to_bounds,
    line_metrics_in,
    snap_fpp_point,
    snap_line_angle,
)
from gracie_blue.geometry.fpp import FPPDesignerPiece
from gracie_blue.models import Fabric
from gracie_blue.ui import FPPDesignerDialog, FPPEditorTool


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _rect(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


# ======================================================================
# 1. Pure Drafting Math Helpers (Snap Kinds, Angle Lock, Auto-Extend)
# ======================================================================


def test_snap_fpp_point_reports_all_six_snap_kinds() -> None:
    pieces = [
        FPPDesignerPiece(piece_id=1, points=_rect(0.0, 0.0, 0.5, 1.0)),
        FPPDesignerPiece(piece_id=2, points=_rect(0.5, 0.0, 1.0, 1.0)),
    ]

    # Vertex
    r_v = snap_fpp_point(pieces, (0.51, 0.01), grid_divisions=8, tolerance=0.035)
    assert r_v.kind == "vertex"
    assert r_v.point == pytest.approx((0.5, 0.0))

    # Edge midpoint ((0.5, 0.5) on shared seam)
    r_m = snap_fpp_point(pieces, (0.505, 0.505), grid_divisions=8, tolerance=0.035)
    assert r_m.kind == "midpoint"
    assert r_m.point == pytest.approx((0.5, 0.5))

    # Seam edge away from grid/vertex/midpoint
    r_e = snap_fpp_point(pieces, (0.51, 0.31), grid_divisions=4, tolerance=0.035)
    assert r_e.kind == "edge"
    assert r_e.point[0] == pytest.approx(0.5, abs=1e-4)

    # Interior grid point away from edges
    r_g = snap_fpp_point(pieces, (0.26, 0.24), grid_divisions=4, tolerance=0.035)
    assert r_g.kind == "grid"
    assert r_g.point == pytest.approx((0.25, 0.25))

    # Border snap when grid is off and point is within border band (0.026 < d < 0.035)
    r_b = snap_fpp_point(pieces, (0.31, 0.97), grid_divisions=0, tolerance=0.035)
    assert r_b.kind == "border"
    assert r_b.point[1] == pytest.approx(1.0)

    # Free point ("none")
    r_n = snap_fpp_point(pieces, (0.31, 0.37), grid_divisions=0, tolerance=0.035)
    assert r_n.kind == "none"


def test_snap_line_angle_respects_physical_aspect_and_line_metrics() -> None:
    # Square 12"x12": near 45 deg snaps cleanly to 45 deg
    snapped_sq = snap_line_angle((0.0, 0.0), (0.5, 0.46), width_in=12.0, height_in=12.0)
    length_in, deg = line_metrics_in((0.0, 0.0), snapped_sq, width_in=12.0, height_in=12.0)
    assert deg == pytest.approx(45.0, abs=0.5)
    assert snapped_sq[0] == pytest.approx(snapped_sq[1], abs=1e-3)
    assert length_in > 7.5

    # Rectangular 12"x6": physical 45 deg means dy_norm = 2 * dx_norm
    snapped_rect = snap_line_angle((0.0, 0.0), (0.25, 0.48), width_in=12.0, height_in=6.0)
    length_r, deg_r = line_metrics_in((0.0, 0.0), snapped_rect, width_in=12.0, height_in=6.0)
    assert deg_r == pytest.approx(45.0, abs=0.5)
    assert snapped_rect[1] == pytest.approx(snapped_rect[0] * 2.0, abs=1e-3)
    assert length_r == pytest.approx(math.hypot(0.25 * 12.0, 0.48 * 6.0), abs=0.2)


def test_extend_split_segment_clips_to_touched_polygons_without_spilling() -> None:
    left_poly = _rect(0.0, 0.0, 0.5, 1.0)
    right_poly = _rect(0.5, 0.0, 1.0, 1.0)

    # Short horizontal drag strictly inside left_poly extends only across left_poly [0, 0.5]
    p1, p2 = extend_split_segment_to_bounds(
        (0.15, 0.4), (0.35, 0.4), polygons=[left_poly, right_poly]
    )
    assert p1 == pytest.approx((0.0, 0.4), abs=1e-4)
    assert p2 == pytest.approx((0.5, 0.4), abs=1e-4)

    # Drag crossing the shared seam touches both and extends wall-to-wall [0, 1]
    q1, q2 = extend_split_segment_to_bounds(
        (0.4, 0.6), (0.6, 0.6), polygons=[left_poly, right_poly]
    )
    assert q1 == pytest.approx((0.0, 0.6), abs=1e-4)
    assert q2 == pytest.approx((1.0, 0.6), abs=1e-4)


# ======================================================================
# 2. FPPDesignerState Auto-Extend, Symmetry, & Single-Click Seam Dissolve
# ======================================================================


def test_state_auto_extend_symmetry_single_undo_and_lock_guards() -> None:
    st = FPPDesignerState()
    # Single mirrored H split at x=0.2 creates cuts at x=0.2 and x=0.8 -> 3 vertical strips
    splits = st.add_split_line((0.2, 0.0), (0.2, 1.0), symmetry=SymmetryMode.MIRROR_H)
    assert splits == 2
    assert len(st.pieces) == 3
    assert st.can_undo is True

    # Single Undo collapses both mirrored cuts at once!
    assert st.undo() is True
    assert len(st.pieces) == 1
    assert st.redo() is True
    assert len(st.pieces) == 3

    # Assign right strip to Section B and lock Section A, then run MIRROR_V + auto_extend
    right = st.piece_at_point((0.9, 0.5))
    assert right is not None
    st.assign_section(right.piece_id, "B")
    st.toggle_section_locked("A")
    # Short horizontal cut inside right strip with MIRROR_V & auto_extend only splits B cleanly
    b_splits = st.add_split_line(
        (0.85, 0.25), (0.95, 0.25), auto_extend=True, symmetry=SymmetryMode.MIRROR_V
    )
    assert b_splits == 2
    assert len(st.pieces_in_section("A")) == 2  # untouched because locked
    assert len(st.pieces_in_section("B")) == 3  # cut cleanly at y=0.25 and y=0.75


def test_single_click_seam_dissolve_on_canvas(qapp: QApplication) -> None:
    st = FPPDesignerState()
    assert st.add_split_line((0.5, 0.0), (0.5, 1.0)) == 1
    assert len(st.pieces) == 2

    match = st.find_shared_seam_at_point((0.505, 0.5), tolerance=0.025)
    assert match is not None

    dlg = FPPDesignerDialog(initial_pattern=st.to_pattern())
    dlg.show()
    qapp.processEvents()
    try:
        dlg.set_tool(FPPEditorTool.MERGE_PIECES)
        seam_scene = dlg.canvas._norm_to_scene((0.5, 0.5))
        vp_pt = dlg.canvas.mapFromScene(seam_scene)
        QTest.mouseClick(dlg.canvas.viewport(), Qt.MouseButton.LeftButton, pos=vp_pt)
        qapp.processEvents()
        assert len(dlg.designer_state.pieces) == 1
    finally:
        dlg.close()


# ======================================================================
# 3. Dialog Phase 2 UI Integration (Light & Dark Modes)
# ======================================================================


@pytest.mark.parametrize("dark_mode", [False, True])
def test_dialog_phase2_eyedropper_symmetry_auto_extend_and_hud(
    qapp: QApplication, dark_mode: bool
) -> None:
    st = FPPDesignerState(name="Phase 2 Block", width_in=12.0, height_in=12.0)
    st.add_split_line((0.5, 0.0), (0.5, 1.0))
    right = st.piece_at_point((0.75, 0.5))
    assert right is not None
    st.assign_section(right.piece_id, "B")
    st.paint_piece(right.piece_id, color_slot=4, fabric_name="Kona Navy")

    fabrics = [
        Fabric(name="Kona Navy", manufacturer="Kaufman", color_hex="#1E3A8A")
    ]
    dlg = FPPDesignerDialog(
        initial_pattern=st.to_pattern(),
        fabrics=fabrics,
        dark_mode=dark_mode,
    )
    dlg.show()
    qapp.processEvents()

    try:
        # Split Line contextual bar shows Auto-Extend & Symmetry combos
        assert dlg.auto_extend_check.isVisible() is True
        assert dlg.symmetry_combo.isVisible() is True

        dlg.auto_extend_check.setChecked(True)
        assert dlg.canvas._auto_extend is True

        sym_idx = dlg.symmetry_combo.findData(SymmetryMode.MIRROR_4)
        assert sym_idx >= 0
        dlg.symmetry_combo.setCurrentIndex(sym_idx)
        assert dlg.canvas._symmetry_mode == SymmetryMode.MIRROR_4

        # Live drag overlay creates HUD pill without errors
        dlg.canvas._drag_start = (0.1, 0.2)
        dlg.canvas._drag_current = (0.4, 0.2)
        dlg.canvas._angle_snapped = True
        dlg.canvas._hover_pt = (0.4, 0.2)
        dlg.canvas._update_interactive_overlay()
        assert len(dlg.canvas._overlay_items) >= 3

        # Switch to Eyedropper tool and sample piece right -> switches to Paint & sets slot 4
        dlg.set_tool(FPPEditorTool.EYEDROPPER)
        assert dlg.btn_eyedropper.isChecked() is True
        assert dlg.auto_extend_check.isVisible() is False

        r_piece = dlg.designer_state.piece_at_point((0.75, 0.5))
        assert r_piece is not None
        dlg.canvas.piece_sampled.emit(r_piece.piece_id, True)
        qapp.processEvents()

        assert dlg.slot_combo.currentData() == 4
        assert dlg.slot_chip_buttons[3].isChecked() is True
        assert dlg.section_combo.currentData() == "B"
        assert dlg.canvas._tool == FPPEditorTool.ASSIGN_SECTION
    finally:
        dlg.close()
