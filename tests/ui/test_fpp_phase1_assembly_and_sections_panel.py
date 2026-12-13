from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    FPPDesignerState,
    validate_fpp_section_assembly,
    validate_fpp_section_sewing_order,
)
from gracie_blue.geometry.fpp import FPPDesignerPiece
from gracie_blue.storage import (
    build_fpp_assembly_instructions,
    builtin_starter_fpp_patterns,
)
from gracie_blue.ui import FPPDesignerDialog
from gracie_blue.ui.fpp_designer.sections_panel import COL_LOCKED, COL_VISIBLE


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
# 1. Inter-Section Assembly Validator & Binary Solver
# ======================================================================


def test_assembly_validates_two_section_and_t_junction_and_offset_quadrants() -> None:
    # A) 2-section vertical split
    two_sec = [
        ("A", _rect(0.0, 0.0, 0.5, 1.0)),
        ("B", _rect(0.5, 0.0, 1.0, 1.0)),
    ]
    res2 = validate_fpp_section_assembly(two_sec)
    assert res2.is_valid is True
    assert res2.is_connected is True
    assert len(res2.steps) == 1
    assert res2.steps[0].description == "Join A + B"

    # B) 3-section T-junction: A top strip, B bottom-left, C bottom-right
    # Must join B + C first, then A + (B+C)
    t_junc = [
        ("A", _rect(0.0, 0.0, 1.0, 0.5)),
        ("B", _rect(0.0, 0.5, 0.5, 1.0)),
        ("C", _rect(0.5, 0.5, 1.0, 1.0)),
    ]
    res_t = validate_fpp_section_assembly(t_junc)
    assert res_t.is_valid is True
    assert len(res_t.steps) == 2
    assert res_t.steps[0].left_sections == ("B",)
    assert res_t.steps[0].right_sections == ("C",)
    assert res_t.steps[1].left_sections == ("A",)
    assert res_t.steps[1].right_sections == ("B", "C")

    # C) 4-section offset quadrants (horizontal cut y=0.5, offset verticals x=0.35 / x=0.7)
    quads = [
        ("A", _rect(0.0, 0.0, 0.35, 0.5)),
        ("B", _rect(0.35, 0.0, 1.0, 0.5)),
        ("C", _rect(0.0, 0.5, 0.7, 1.0)),
        ("D", _rect(0.7, 0.5, 1.0, 1.0)),
    ]
    res_q = validate_fpp_section_assembly(quads)
    assert res_q.is_valid is True
    assert len(res_q.steps) == 3
    descs = [s.description for s in res_q.steps]
    assert "Join A + B" in descs
    assert "Join C + D" in descs
    assert "Join (A+B) + (C+D)" in descs


def test_assembly_validates_all_builtin_starter_fpp_patterns() -> None:
    patterns = builtin_starter_fpp_patterns()
    assert len(patterns) >= 4
    for pat in patterns:
        st = FPPDesignerState.from_pattern(pat)
        res = st.validate_assembly()
        assert res.is_valid is True, f"{pat.name} failed assembly check: {res.message}"
        assert res.is_connected is True


def test_assembly_detects_bent_l_boundary_pinwheel_and_disconnected_sections() -> None:
    # 1) Bent L-boundary: Section A wraps two perpendicular sides of Section B (corner inset)
    # A consists of two connected strips A1 (top) and A2 (bottom-left); B sits in bottom-right
    bent_pieces = [
        ("A", _rect(0.0, 0.0, 1.0, 0.5)),
        ("A", _rect(0.0, 0.5, 0.5, 1.0)),
        ("B", _rect(0.5, 0.5, 1.0, 1.0)),
    ]
    res_bent = validate_fpp_section_assembly(bent_pieces)
    assert res_bent.is_valid is False
    assert any(c.kind == "bent_boundary" for c in res_bent.conflicts)
    bent_c = next(c for c in res_bent.conflicts if c.kind == "bent_boundary")
    assert len(bent_c.segments) >= 2
    assert len(bent_c.junction_points) >= 1

    # 2) Classic 3-spoke Y-junction around (0.5, 0.5):
    y_spokes = [
        ("A", [(0.0, 0.0), (1.0, 0.0), (0.5, 0.5), (0.0, 0.5)]),
        ("B", [(1.0, 0.0), (1.0, 1.0), (0.5, 1.0), (0.5, 0.5)]),
        ("C", [(0.0, 0.5), (0.5, 0.5), (0.5, 1.0), (0.0, 1.0)]),
    ]
    res_y = validate_fpp_section_assembly(y_spokes)
    assert res_y.is_valid is False
    assert len(res_y.conflicts) >= 1

    # 5-section pinwheel wrapping clockwise around center E (no guillotine cut exists)
    pinwheel_5 = [
        ("A", _rect(0.0, 0.0, 0.7, 0.3)),
        ("B", _rect(0.7, 0.0, 1.0, 0.7)),
        ("C", _rect(0.3, 0.7, 1.0, 1.0)),
        ("D", _rect(0.0, 0.3, 0.3, 1.0)),
        ("E", _rect(0.3, 0.3, 0.7, 0.7)),
    ]
    res_pw = validate_fpp_section_assembly(pinwheel_5)
    assert res_pw.is_valid is False
    assert any(c.kind == "cycle_pinwheel" for c in res_pw.conflicts)
    pw_c = next(c for c in res_pw.conflicts if c.kind == "cycle_pinwheel")
    assert len(pw_c.segments) > 0
    assert len(pw_c.junction_points) >= 4

    # 3) Disconnected sections
    disconn = [
        ("A", _rect(0.0, 0.0, 0.4, 1.0)),
        ("B", _rect(0.6, 0.0, 1.0, 1.0)),
    ]
    res_disc = validate_fpp_section_assembly(disconn)
    assert res_disc.is_valid is False
    assert res_disc.is_connected is False
    assert any(c.kind == "disconnected" for c in res_disc.conflicts)


# ======================================================================
# 2. FPPDesignerState Phase 1 Mechanics
# ======================================================================


def test_state_lock_visibility_solo_islands_merge_reorder_anchor_and_undo() -> None:
    st = FPPDesignerState()
    # Split vertically into left (piece 1) and right (piece 2)
    assert st.add_split_line((0.5, 0.0), (0.5, 1.0)) == 1
    right = st.piece_at_point((0.75, 0.5))
    left = st.piece_at_point((0.25, 0.5))
    assert right is not None and left is not None
    assert st.assign_section(right.piece_id, "B") is True

    # Visibility & Solo
    assert st.is_section_visible("A") is True
    assert st.is_section_visible("B") is True
    assert st.toggle_section_hidden("B") is True
    assert st.is_section_visible("B") is False
    # Clicking inside hidden section ignores piece by default
    assert st.piece_at_point((0.75, 0.5)) is None
    assert st.piece_at_point((0.75, 0.5), include_hidden=True) is not None
    st.toggle_section_hidden("B")  # unhide

    st.set_section_solo("A")
    assert st.is_section_visible("A") is True
    assert st.is_section_visible("B") is False
    st.set_section_solo(None)
    assert st.is_section_visible("B") is True

    # Lock enforcement on Section A
    assert st.toggle_section_locked("A") is True
    assert st.add_split_line((0.0, 0.5), (1.0, 0.5)) == 1  # Only splits unlocked B!
    assert len(st.pieces_in_section("A")) == 1
    assert len(st.pieces_in_section("B")) == 2
    assert st.paint_piece(left.piece_id, color_slot=3) is False
    b_pcs = st.pieces_in_section("B")
    assert st.assign_section(b_pcs[0].piece_id, "A") is False  # target A locked
    assert st.merge_pieces(left.piece_id, b_pcs[0].piece_id) is False
    assert st.toggle_section_locked("A") is False  # unlock A

    # Friendly names, Reorder + Undo/Redo preserving metadata
    assert st.set_section_name("A", "Left Wing") is True
    assert st.section_name("A") == "Left Wing"
    mapping = st.reorder_sections(["B", "A"])
    assert mapping == {"B": "A", "A": "B"}
    assert st.section_name("B") == "Left Wing"
    assert st.undo() is True
    assert st.section_name("A") == "Left Wing"
    assert st.redo() is True
    assert st.section_name("B") == "Left Wing"

    # Anchor #1 preservation via preferred_first_id
    # Swap piece order manually then set second piece as #1 Anchor
    a_pcs = st.pieces_in_section("A")
    assert len(a_pcs) == 2
    second_id = a_pcs[1].piece_id
    assert st.set_anchor_piece("A", second_id) is True
    new_a_pcs = st.pieces_in_section("A")
    assert new_a_pcs[0].piece_id == second_id
    assert new_a_pcs[0].piece_number == 1
    # Verify preferred_first_id directly
    val_pref = validate_fpp_section_sewing_order(
        [(p.piece_id, p.points) for p in new_a_pcs],
        section_label="A",
        preferred_first_id=second_id,
    )
    assert val_pref.is_valid is True
    assert val_pref.valid_order[0] == second_id

    # Manual swap_piece_order
    assert st.swap_piece_order("A", new_a_pcs[0].piece_id, new_a_pcs[1].piece_id) is True
    swapped = st.pieces_in_section("A")
    assert swapped[0].piece_id == a_pcs[0].piece_id

    # Merge / Delete section
    assert st.delete_or_reassign_section("B") is True
    assert st.section_labels() == ["A"]


def test_state_split_disconnected_islands() -> None:
    st = FPPDesignerState()
    # Two disconnected strips labeled A separated by strip labeled B
    st.pieces = [
        FPPDesignerPiece(
            piece_id=1, points=_rect(0.0, 0.0, 0.3, 1.0), section_label="A", piece_number=1
        ),
        FPPDesignerPiece(
            piece_id=2, points=_rect(0.3, 0.0, 0.7, 1.0), section_label="B", piece_number=1
        ),
        FPPDesignerPiece(
            piece_id=3, points=_rect(0.7, 0.0, 1.0, 1.0), section_label="A", piece_number=2
        ),
    ]
    st._next_id = 4

    comps = st.section_connected_components("A")
    assert len(comps) == 2
    created = st.split_disconnected_islands("A")
    assert created == ["C"]
    assert st.section_labels() == ["A", "B", "C"]
    assert all(v.is_valid for v in st.validate_all_sections().values())
    assert st.validate_assembly().is_valid is True


# ======================================================================
# 3. Dialog + FPPSectionsPanelWidget + PDF Assembly Instructions
# ======================================================================


@pytest.mark.parametrize("dark_mode", [False, True])
def test_dialog_sections_panel_amber_banner_and_dual_step_through(
    qapp: QApplication, dark_mode: bool
) -> None:
    st = FPPDesignerState(name="Phase 1 Block", width_in=12.0, height_in=12.0)
    # Build 3-section T-junction (valid internal & valid binary assembly)
    st.pieces = [
        FPPDesignerPiece(
            piece_id=1, points=_rect(0.0, 0.0, 1.0, 0.5), section_label="A", piece_number=1
        ),
        FPPDesignerPiece(
            piece_id=2, points=_rect(0.0, 0.5, 0.5, 1.0), section_label="B", piece_number=1
        ),
        FPPDesignerPiece(
            piece_id=3, points=_rect(0.5, 0.5, 1.0, 1.0), section_label="C", piece_number=1
        ),
    ]
    st._next_id = 4

    dlg = FPPDesignerDialog(initial_pattern=st.to_pattern(), dark_mode=dark_mode)
    dlg.show()
    qapp.processEvents()

    try:
        panel = dlg.sections_panel
        assert panel.tree.topLevelItemCount() == 6
        top_a = panel.tree.topLevelItem(0)
        assert top_a is not None
        assert "Section A" in top_a.text(2)
        assert top_a.childCount() == 1
        top_d = panel.tree.topLevelItem(3)
        assert top_d is not None and top_d.text(3) == "Empty"

        # Valid green banner includes All sections valid + solved assembly order
        assert "All sections valid" in dlg.validation_label.text()
        assert "B + C" in dlg.validation_label.text()
        expected_green_bg = "#14532D" if dark_mode else "#DCFCE7"
        assert expected_green_bg in dlg.validation_label.styleSheet()

        # Vis checkbox hides Section B on state
        top_b = panel.tree.topLevelItem(1)
        assert top_b is not None
        top_b.setCheckState(COL_VISIBLE, Qt.CheckState.Unchecked)
        qapp.processEvents()
        assert dlg.designer_state.is_section_hidden("B") is True

        # Lock checkbox locks Section B on state (re-fetch item after sync rebuild)
        top_b = panel.tree.topLevelItem(1)
        assert top_b is not None
        top_b.setCheckState(COL_LOCKED, Qt.CheckState.Checked)
        qapp.processEvents()
        assert dlg.designer_state.is_section_locked("B") is True

        # Solo toggle solos active section
        panel.solo_btn.click()
        qapp.processEvents()
        assert dlg.designer_state.solo_section is not None
        panel.solo_btn.click()  # turn Solo back off
        qapp.processEvents()
        assert dlg.designer_state.solo_section is None

        # Selecting child piece updates highlighted piece & enables Anchor #1
        top_a = panel.tree.topLevelItem(0)
        assert top_a is not None
        child_a1 = top_a.child(0)
        assert child_a1 is not None
        top_a.setExpanded(True)
        panel.tree.setCurrentItem(child_a1)
        qapp.processEvents()
        assert dlg.canvas._highlighted_piece_id is not None

        # Dual-mode Step-Through: switch to Section Assembly
        asm_idx = dlg.step_mode_combo.findData("assembly")
        assert asm_idx >= 0
        dlg.step_mode_combo.setCurrentIndex(asm_idx)
        dlg.step_preview_check.setChecked(True)
        qapp.processEvents()
        assert dlg.step_slider.maximum() == 2
        assert "Step 1/2:" in dlg.step_label.text()
        dlg.step_slider.setValue(2)
        qapp.processEvents()
        assert "Step 2/2:" in dlg.step_label.text()
        assert dlg.canvas._step_preview_assembly_step == 2

        # Introduce an inter-section bent L-boundary while keeping each section valid:
        # Merge B into A: A stays valid internally, yet A & C now form a bent L-boundary
        top_b = panel.tree.topLevelItem(1)
        assert top_b is not None
        top_b.setCheckState(COL_LOCKED, Qt.CheckState.Unchecked)
        qapp.processEvents()
        dlg.designer_state.merge_section_into("B", "A")
        dlg.canvas.rebuild()
        dlg._sync_ui_from_state()
        qapp.processEvents()

        # Both sections A and C are internally valid, yet inter-section boundary is a bent L!
        assert "Inter-section conflict" in dlg.validation_label.text()
        expected_amber_bg = "#78350F" if dark_mode else "#FEF3C7"
        assert expected_amber_bg in dlg.validation_label.styleSheet()
    finally:
        dlg.close()


def test_pdf_instructions_emit_solved_zero_y_seam_assembly_steps() -> None:
    compass = next(p for p in builtin_starter_fpp_patterns() if "Compass" in p.name)
    inst = build_fpp_assembly_instructions(compass.sections, seam_allowance_in=0.25)
    text = "\n".join(inst)
    assert "STEP 2 — JOIN SECTIONS IN ZERO-Y-SEAM ORDER" in text
    assert "Join A + B along straight seam" in text
    assert "Join C + D along straight seam" in text
    assert "Join (A+B) + (C+D) along straight seam" in text
