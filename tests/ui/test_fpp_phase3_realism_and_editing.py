from __future__ import annotations

import math
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    FPPDesignerState,
    analyze_fpp_sewability,
    find_editable_vertices,
)
from gracie_blue.geometry.fpp import FPPDesignerPiece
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
# 1. Sewability Warnings & Shared-Vertex Nudge Math
# ======================================================================


def test_sewability_analysis_flags_narrow_pieces_and_sharp_angles() -> None:
    # Standard 6"x12" halves on a 12"x12" block have 0 warnings
    clean = [
        FPPDesignerPiece(piece_id=1, points=_rect(0.0, 0.0, 0.5, 1.0), section_label="A"),
        FPPDesignerPiece(piece_id=2, points=_rect(0.5, 0.0, 1.0, 1.0), section_label="A"),
    ]
    assert analyze_fpp_sewability(clean, width_in=12.0, height_in=12.0) == []

    # Narrow 0.36" strip (0.03 * 12") -> tiny_piece; sharp 10 deg sliver -> sharp_angle
    risky = [
        FPPDesignerPiece(
            piece_id=1,
            points=_rect(0.0, 0.0, 0.03, 1.0),
            section_label="A",
            piece_number=1,
        ),
        FPPDesignerPiece(
            piece_id=2,
            points=[(0.0, 0.0), (1.0, 0.0), (1.0, 0.14)],
            section_label="B",
            piece_number=1,
        ),
    ]
    warnings = analyze_fpp_sewability(risky, width_in=12.0, height_in=12.0)
    assert len(warnings) == 2
    by_sec = {w.section_label: w for w in warnings}
    assert "tiny_piece" in by_sec["A"].reasons
    assert "sharp_angle" in by_sec["B"].reasons


def test_vertex_nudge_updates_shared_polygons_and_respects_constraints_and_locks() -> None:
    st = FPPDesignerState()
    # Horizontal cut y=0.5 + vertical cut x=0.5 -> 4 pieces meeting at (0.5, 0.5)
    assert st.add_split_line((0.0, 0.5), (1.0, 0.5)) == 1
    assert st.add_split_line((0.5, 0.0), (0.5, 1.0)) == 2
    assert len(st.pieces) == 4

    verts = find_editable_vertices(st.pieces)
    center = next((v for v in verts if v.constraint == "free"), None)
    assert center is not None
    assert center.point == pytest.approx((0.5, 0.5))
    assert len(center.piece_ids) == 4

    # Move center vertex cleanly from (0.5, 0.5) to (0.4, 0.6)
    moved = st.move_shared_vertex((0.5, 0.5), (0.4, 0.6))
    assert moved == pytest.approx((0.4, 0.6), abs=1e-4)
    for pid in center.piece_ids:
        piece = next(p for p in st.pieces if p.piece_id == pid)
        assert any(pytest.approx((0.4, 0.6), abs=1e-4) == pt for pt in piece.points)

    # Reject invalid inverted drag (e.g. way past corner to (0.98, 0.02))
    assert st.move_shared_vertex((0.4, 0.6), (0.98, 0.02)) is None

    # Undo restores (0.5, 0.5) cleanly
    assert st.undo() is True
    for pid in center.piece_ids:
        piece = next(p for p in st.pieces if p.piece_id == pid)
        assert any(pytest.approx((0.5, 0.5), abs=1e-4) == pt for pt in piece.points)

    # Border vertex stays constrained along its border (y=0)
    top_mid = st.move_shared_vertex((0.5, 0.0), (0.35, 0.4))
    assert top_mid == pytest.approx((0.35, 0.0), abs=1e-4)

    # Locking one touching section removes center vertex from editable list
    tr = st.piece_at_point((0.75, 0.25))
    assert tr is not None
    st.assign_section(tr.piece_id, "B")
    st.toggle_section_locked("B")
    locked_verts = st.editable_vertices()
    assert not any(
        math.hypot(v.point[0] - 0.5, v.point[1] - 0.5) < 1e-3 for v in locked_verts
    )


def test_t_junction_vertex_slides_along_supporting_edge() -> None:
    st = FPPDesignerState()
    assert st.add_split_line((0.5, 0.0), (0.5, 1.0)) == 1
    # Cut only left half [0..0.5] at y=0.5 -> T-junction at (0.5, 0.5)
    assert st.add_split_line((0.0, 0.5), (0.5, 0.5)) == 1

    verts = st.editable_vertices()
    t_vert = next(
        (v for v in verts if abs(v.point[0] - 0.5) < 1e-4 and abs(v.point[1] - 0.5) < 1e-4),
        None,
    )
    assert t_vert is not None
    assert t_vert.constraint == "edge_slide"

    # Attempt diagonal drag (0.2, 0.7): slides strictly along x=0.5 edge to (0.5, 0.7)
    slid = st.move_shared_vertex((0.5, 0.5), (0.2, 0.7))
    assert slid == pytest.approx((0.5, 0.7), abs=1e-4)


# ======================================================================
# 2. Canvas Modes & Dialog Phase 3 Integration (Light & Dark Modes)
# ======================================================================


@pytest.mark.parametrize("dark_mode", [False, True])
def test_dialog_phase3_view_modes_dynamic_slots_and_photo_hide(
    qapp: QApplication, dark_mode: bool, tmp_path: Path
) -> None:
    st = FPPDesignerState(name="Phase 3 Block", width_in=12.0, height_in=12.0)
    # Create a normal cut plus a tiny narrow cut so sewability warning triggers cleanly
    assert st.add_split_line((0.5, 0.0), (0.5, 1.0)) == 1
    assert st.add_split_line((0.03, 0.0), (0.03, 1.0)) == 1

    dlg = FPPDesignerDialog(initial_pattern=st.to_pattern(), dark_mode=dark_mode)
    dlg.show()
    qapp.processEvents()

    try:
        # 1) Green valid banner keeps exact color + appends concise sewability note
        assert "All sections valid" in dlg.validation_label.text()
        assert "Sewability note" in dlg.validation_label.text()
        expected_green_bg = "#14532D" if dark_mode else "#DCFCE7"
        assert expected_green_bg in dlg.validation_label.styleSheet()

        # 2) Mirror preview flips coordinate mapping without mutating geometry
        orig_pts = list(dlg.designer_state.pieces[0].points)
        p_norm = (0.2, 0.3)
        x_normal = dlg.canvas._norm_to_scene(p_norm).x()
        dlg.mirror_preview_check.setChecked(True)
        qapp.processEvents()
        assert dlg.canvas._mirrored_preview is True
        x_mirrored = dlg.canvas._norm_to_scene(p_norm).x()
        assert x_mirrored > x_normal
        assert dlg.canvas._scene_to_norm(dlg.canvas._norm_to_scene(p_norm)) == pytest.approx(
            p_norm, abs=1e-4
        )
        assert dlg.designer_state.pieces[0].points == orig_pts

        # 3) Wireframe and 1/4" SA toggles update canvas state cleanly
        dlg.wireframe_check.setChecked(True)
        dlg.sa_overlay_check.setChecked(True)
        qapp.processEvents()
        assert dlg.canvas._wireframe_mode is True
        assert dlg.canvas._show_seam_allowance is True

        # 4) Edit Vertices tool shows vertex handles on canvas
        dlg.set_tool(FPPEditorTool.EDIT_VERTICES)
        assert dlg.btn_vertices.isChecked() is True

        # 5) Dynamic Color Slots (> 6 -> 12 slots, quick_slot_combo visible > 10)
        assert dlg.slot_combo.count() == 6
        assert len(dlg.slot_chip_buttons) == 6
        for _ in range(6):
            dlg.add_color_slot(switch_tool=True)
        qapp.processEvents()
        assert dlg.slot_combo.count() == 12
        assert len(dlg.slot_chip_buttons) == 10
        assert dlg.quick_slot_combo.isVisible() is True
        assert dlg.slot_combo.currentData() == 12

        # 6) Hide/Show Reference Photo toggle (H) preserves opacity
        img_path = tmp_path / "trace.png"
        Image.new("RGB", (64, 64), (180, 120, 90)).save(img_path)
        assert dlg.load_reference_photo(str(img_path)) is True
        orig_opacity = dlg.canvas._ref_opacity
        assert dlg.ref_visible_check.isEnabled() is True
        assert dlg.ref_visible_check.isChecked() is True
        dlg.ref_visible_check.setChecked(False)
        qapp.processEvents()
        assert dlg.canvas.reference_photo_visible is False
        assert dlg.canvas._ref_opacity == pytest.approx(orig_opacity)
        dlg.ref_visible_check.setChecked(True)
        qapp.processEvents()
        assert dlg.canvas.reference_photo_visible is True
    finally:
        dlg.close()


def test_dialog_right_inspector_fits_without_horizontal_cropping(qapp: QApplication) -> None:
    st = FPPDesignerState(name="Layout Check Block", width_in=12.0, height_in=12.0)
    assert st.add_split_line((0.5, 0.0), (0.5, 1.0)) == 1
    assert st.add_split_line((0.0, 0.5), (1.0, 0.5)) == 2
    for idx, piece in enumerate(st.pieces):
        st.assign_section(piece.piece_id, ("A", "B", "C", "D")[idx])

    dlg = FPPDesignerDialog(initial_pattern=st.to_pattern())
    dlg.show()
    qapp.processEvents()
    try:
        dlg.ref_section.set_expanded(True)
        asm_idx = dlg.step_mode_combo.findData("assembly")
        assert asm_idx >= 0
        dlg.step_mode_combo.setCurrentIndex(asm_idx)
        dlg.step_preview_check.setChecked(True)
        dlg.step_slider.setValue(dlg.step_slider.maximum())
        qapp.processEvents()

        vp_w = dlg.inspector_scroll.viewport().width()
        host_min_w = dlg.inspector_host.minimumSizeHint().width()
        assert host_min_w <= vp_w, f"Inspector min width {host_min_w} exceeds viewport {vp_w}"

        host_x = dlg.inspector_host.mapFromGlobal
        for w in (
            dlg.auto_number_btn,
            dlg.sections_panel.auto_num_panel_btn,
            dlg.sections_panel.delete_btn,
            dlg.add_slot_btn,
            dlg.ref_visible_check,
        ):
            right_edge = host_x(w.mapToGlobal(w.rect().topRight())).x()
            assert right_edge <= vp_w, f"Widget {w.text()} cropped on right ({right_edge} > {vp_w})"
    finally:
        dlg.close()
