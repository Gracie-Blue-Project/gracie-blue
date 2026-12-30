from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry.block_builder import SymmetryMode
from gracie_blue.geometry.drafting_grid import DraftingGridSpec, SnapSettings
from gracie_blue.geometry.fpp import FPPDesignerState, expand_symmetric_segments
from gracie_blue.geometry.fpp.precision import (
    apply_manual_sequence_order,
    move_shared_seam_parallel,
    offset_fpp_seam,
    partition_section_by_seam,
    slide_vertex_along_host_edge,
    split_piece_radial_fan,
    valid_next_sequence_pieces,
)
from gracie_blue.ui.fpp_designer import FPPDesignerDialog, FPPEditorTool


def _make_2x2_state(width_in: float = 10.0, height_in: float = 7.0) -> FPPDesignerState:
    st = FPPDesignerState(name="Precision FPP", width_in=width_in, height_in=height_in)
    st.add_split_line((0.5, 0.0), (0.5, 1.0))
    st.add_split_line((0.0, 0.5), (1.0, 0.5))
    return st


def test_fpp_parallel_seam_slide_zero_y_seam() -> None:
    st = _make_2x2_state()
    assert len(st.pieces) == 4
    # Split into valid left/right sections A & B first (single-section 2x2 has a 4-way center)
    assert partition_section_by_seam(st, (0.5, 0.0), (0.5, 1.0)) == "B"

    ok = move_shared_seam_parallel(st, (0.5, 0.0), (0.5, 1.0), (0.65, 0.5))
    assert ok is True
    # Every vertex originally at x=0.5 should now be at x=0.65 (no bent Y-seam)
    xs = sorted({round(v[0], 3) for p in st.pieces for v in p.points})
    assert xs == [0.0, 0.65, 1.0]
    for val in st.validate_all_sections().values():
        assert val.is_valid is True


def test_fpp_slide_vertex_along_host_edge_stays_collinear() -> None:
    st = FPPDesignerState(name="T-Junction", width_in=8.0, height_in=8.0)
    st.add_split_line((0.5, 0.0), (0.5, 1.0))
    # Split only the right half horizontally to create a T-junction at (0.5, 0.5)
    st.add_split_line((0.5, 0.5), (1.0, 0.5))

    moved = slide_vertex_along_host_edge(st, (0.5, 0.5), (0.72, 0.3))
    assert moved is not None
    assert abs(moved[0] - 0.5) <= 1e-3
    assert abs(moved[1] - 0.3) <= 1e-2


def test_fpp_offset_seam_creates_parallel_split_in_inches() -> None:
    st = FPPDesignerState(name="Offset Test", width_in=10.0, height_in=8.0)
    # Vertical seam at x=0.5 (5.0") -> offset by +2.0" gives x=0.7 (7.0")
    st.add_split_line((0.5, 0.0), (0.5, 1.0))
    splits = offset_fpp_seam(st, (0.5, 0.0), (0.5, 1.0), 2.0, side=-1.0, auto_extend=True)
    if splits == 0:
        splits = offset_fpp_seam(st, (0.5, 0.0), (0.5, 1.0), 2.0, side=1.0, auto_extend=True)
    assert splits >= 1
    xs = sorted({round(v[0], 2) for p in st.pieces for v in p.points})
    assert any(abs(x - 0.7) <= 0.02 or abs(x - 0.3) <= 0.02 for x in xs)


def test_fpp_partition_section_by_seam_a_to_a_plus_b() -> None:
    st = _make_2x2_state()
    assert st.section_labels() == ["A"]

    new_lbl = partition_section_by_seam(st, (0.5, 0.0), (0.5, 1.0))
    assert new_lbl == "B"
    assert st.section_labels() == ["A", "B"]
    assert len(st.pieces_in_section("A")) == 2
    assert len(st.pieces_in_section("B")) == 2


def test_fpp_split_piece_radial_fan() -> None:
    st = FPPDesignerState(name="Fan Test", width_in=8.0, height_in=8.0)
    pid = st.pieces[0].piece_id
    splits = split_piece_radial_fan(st, pid, (0.0, 0.0), (1.0, 0.0), (1.0, 1.0), 3)
    assert splits >= 2
    assert len(st.pieces) >= 3


def test_fpp_sequencer_valid_next_and_manual_order() -> None:
    st = FPPDesignerState(name="Seq Test", width_in=8.0, height_in=8.0)
    st.add_split_line((0.5, 0.0), (0.5, 1.0))
    assert len(st.pieces) == 2
    p1, p2 = st.pieces[0], st.pieces[1]

    valid, blocked = valid_next_sequence_pieces(st, "A", [p1.piece_id])
    assert p2.piece_id in valid
    assert blocked == set()

    assert apply_manual_sequence_order(st, "A", [p2.piece_id, p1.piece_id]) is True
    nums = {p.piece_id: p.piece_number for p in st.pieces_in_section("A")}
    assert nums[p2.piece_id] == 1
    assert nums[p1.piece_id] == 2


def test_fpp_symmetry_rotate_4_and_octagonal_8() -> None:
    rot4 = expand_symmetric_segments((0.2, 0.1), (0.4, 0.2), SymmetryMode.ROTATE_4)
    assert len(rot4) == 4
    oct8 = expand_symmetric_segments((0.2, 0.1), (0.4, 0.2), SymmetryMode.OCTAGONAL_8)
    assert len(oct8) == 8


def test_fpp_dialog_precision_grids_snaps_tools_and_edges(
    qapp: QApplication, tmp_path: Path
) -> None:
    img_path = tmp_path / "ref_edges.png"
    im = Image.new("RGB", (120, 90), (245, 245, 245))
    draw = ImageDraw.Draw(im)
    draw.rectangle((25, 20, 95, 70), fill=(40, 80, 160))
    im.save(img_path)

    st = _make_2x2_state(width_in=10.0, height_in=7.0)
    dlg = FPPDesignerDialog(initial_pattern=st.to_pattern())
    dlg.show()
    qapp.processEvents()

    try:
        # 1. All 5 drafting grid modes on non-square 10"x7" canvas
        for mode in ("rectangular", "inch", "octagonal", "polar", "isometric"):
            spec = DraftingGridSpec(mode=mode)  # type: ignore[arg-type]
            dlg.grid_picker.set_spec(spec)
            dlg.canvas.set_grid_spec(spec)
            qapp.processEvents()
            assert dlg.canvas._grid_spec.mode == mode

        # 2. Snap popover + construction circle intersection snap
        dlg.canvas.set_snap_settings(SnapSettings(enabled=True, snap_guides=True))
        dlg.canvas.add_construction_item("circle", (0.5, 0.5), (0.7, 0.5))
        dlg.canvas.add_construction_item("line", (0.0, 0.5), (1.0, 0.5))
        snap_res = dlg.canvas.resolve_fpp_snap((0.705, 0.504))
        assert math.hypot(snap_res.point[0] - 0.7, snap_res.point[1] - 0.5) <= 0.02

        # 3. All 4 new tools switch & update badge cleanly
        for tool, btn in (
            (FPPEditorTool.OFFSET_SEAM, dlg.btn_offset),
            (FPPEditorTool.SPLIT_SECTION, dlg.btn_split_section),
            (FPPEditorTool.ORDER_PIECES, dlg.btn_order_pieces),
            (FPPEditorTool.CONSTRUCTION, dlg.btn_construction),
        ):
            dlg.set_tool(tool)
            assert btn.isChecked() is True

        # 4. Symmetry dropdown includes Rotate 4 & 8-Way Oct
        assert dlg.symmetry_combo.findData(SymmetryMode.ROTATE_4) >= 0
        assert dlg.symmetry_combo.findData(SymmetryMode.OCTAGONAL_8) >= 0

        # 5. Sobel edge overlay loads and toggles cleanly
        assert dlg.canvas.load_reference_image(str(img_path)) is True
        dlg._sync_ref_controls()
        assert dlg.ref_edges_action.isEnabled() is True
        dlg.ref_edges_action.setChecked(True)
        qapp.processEvents()
        assert dlg.canvas._ref_edge_detect_enabled is True
        assert dlg.canvas._ref_edge_pixmap is not None

        # 6. HUD label updates
        dlg.canvas.hud_updated.emit((0.5, 0.5), "intersection", (0.2, 0.5), "")
        assert '5.00"' in dlg.hud_label.text()
        assert '3.50"' in dlg.hud_label.text()

        # 7. Compact View popover keeps dialog comfortably inside 1280x720
        assert dlg.width() <= 1240
        assert dlg.height() <= 690
    finally:
        dlg.close()
