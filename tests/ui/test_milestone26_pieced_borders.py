from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    BorderPiece,
    analyze_pieced_border_fit,
    build_border_pieces,
    polygon_signed_area,
)
from gracie_blue.models import (
    Block,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    Fabric,
    Patch,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations import estimate_yardage
from gracie_blue.storage import (
    LibraryRepository,
    export_pattern_summary_pdf,
    export_quilt_png,
    export_quilt_svg,
    load_project,
    save_project,
)
from gracie_blue.ui import CanvasTool, MainWindow


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_hst_block(name: str = "HST Unit") -> Block:
    return Block(
        name=name,
        patches=[
            Patch(patch_index=0, points=[(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], color_slot=1),
            Patch(patch_index=1, points=[(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=2),
        ],
    )


def _make_pinwheel_chiral_block(name: str = "Chiral Wedge") -> Block:
    """Asymmetric block whose 4-fold rotation differs from mirror reflection."""
    return Block(
        name=name,
        patches=[
            Patch(patch_index=0, points=[(0.0, 0.0), (0.8, 0.0), (0.2, 0.5)], color_slot=1),
            Patch(patch_index=1, points=[(0.8, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=2),
        ],
    )


def _make_base_doc() -> QuiltDocument:
    doc = QuiltDocument(name="Border Studio Test", width_in=48.0, height_in=40.0)
    doc.fabrics["f1"] = Fabric(name="Navy", color_hex="#1E3A5F", width_in=42.0)
    doc.fabrics["f2"] = Fabric(name="Cream", color_hex="#F7F5EF", width_in=42.0)
    doc.fabrics["f3"] = Fabric(name="Gold", color_hex="#D4A017", width_in=42.0)
    doc.blocks["hst"] = _make_hst_block()
    doc.blocks["chiral"] = _make_pinwheel_chiral_block()
    doc.blocks["center_star"] = Block(
        name="Center Star",
        patches=[
            Patch(
                patch_index=0,
                points=[(0.5, 0.0), (1.0, 0.5), (0.5, 1.0), (0.0, 0.5)],
                color_slot=3,
            ),
            Patch(patch_index=1, points=[(0.0, 0.0), (0.5, 0.0), (0.0, 0.5)], color_slot=1),
            Patch(patch_index=2, points=[(0.5, 0.0), (1.0, 0.0), (1.0, 0.5)], color_slot=1),
            Patch(patch_index=3, points=[(1.0, 0.5), (1.0, 1.0), (0.5, 1.0)], color_slot=1),
            Patch(patch_index=4, points=[(0.0, 0.5), (0.5, 1.0), (0.0, 1.0)], color_slot=1),
        ],
    )
    return doc


def _centroid(pts: list[tuple[float, float]]) -> tuple[float, float]:
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def _find_edge_unit(
    pieces: list[BorderPiece], edge: str, unit_index: int, color_slot: int = 1
) -> BorderPiece:
    return next(
        p
        for p in pieces
        if p.region_name == edge and p.unit_index == unit_index and p.color_slot == color_slot
    )


def _find_corner_slot(
    pieces: list[BorderPiece], corner: str, color_slot: int = 1
) -> BorderPiece:
    return next(
        p
        for p in pieces
        if p.region_kind == "cornerstone"
        and p.region_name == corner
        and p.color_slot == color_slot
    )


def test_border_spec_validation_and_gracie_round_trip(tmp_path: Path) -> None:
    spec = BorderSpec(
        inner_bounds_in=RectBounds(4.0, 4.0, 40.0, 32.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="butt",
        fill_mode="pieced",
        edge_fabrics={"top": "f1", "right": "f1", "bottom": "f1", "left": "f1"},
        pieced_block_key="hst",
        pieced_unit_length_in=4.0,
        pieced_slot_fabrics={1: "f1", 2: "f2", 3: "f3"},
        cornerstone_block_key="center_star",
        strip_orientation="pinwheel_cw",
        pieced_lock_unit_size=True,
        pieced_base_rotation_deg=90,
        pieced_alternate_rotation_deg=180,
        pieced_edge_symmetry="mirror_inward",
        pieced_center_block_key="center_star",
        pieced_quilt_symmetry="mirror",
        pieced_corner_mode="dedicated_corner",
        pieced_unit_overrides={"top": {0: 90, 2: 360}, "right": {1: 270}},
    )
    assert spec.pieced_unit_overrides == {"top": {0: 90}, "right": {1: 270}}

    with pytest.raises(ValueError, match="strip_orientation"):
        BorderSpec(strip_orientation="diagonal")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="pieced_base_rotation_deg"):
        BorderSpec(pieced_base_rotation_deg=45)
    with pytest.raises(ValueError, match="Unit rotation override"):
        BorderSpec(pieced_unit_overrides={"top": {0: 45}})

    doc = _make_base_doc()
    doc.add_layer(BorderLayer(id="b1", name="Pieced Border", border_spec=spec))
    path = tmp_path / "m26_roundtrip.gracie"
    save_project(doc, path)

    loaded = load_project(path)
    loaded_layer = loaded.get_layer("b1")
    assert isinstance(loaded_layer, BorderLayer)
    lspec = loaded_layer.border_spec
    assert lspec.strip_orientation == "pinwheel_cw"
    assert lspec.pieced_lock_unit_size is True
    assert lspec.pieced_base_rotation_deg == 90
    assert lspec.pieced_alternate_rotation_deg == 180
    assert lspec.pieced_edge_symmetry == "mirror_inward"
    assert lspec.pieced_center_block_key == "center_star"
    assert lspec.pieced_quilt_symmetry == "mirror"
    assert lspec.pieced_corner_mode == "dedicated_corner"
    assert lspec.pieced_unit_overrides == {"top": {0: 90}, "right": {1: 270}}

    # Backward compatibility: strip all new keys from JSON and load as legacy file
    raw = json.loads(path.read_text(encoding="utf-8"))
    bs_dict = raw["layers"][0]["border_spec"]
    for k in (
        "strip_orientation",
        "pieced_lock_unit_size",
        "pieced_base_rotation_deg",
        "pieced_alternate_rotation_deg",
        "pieced_edge_symmetry",
        "pieced_center_block_key",
        "pieced_quilt_symmetry",
        "pieced_corner_mode",
        "pieced_unit_overrides",
    ):
        bs_dict.pop(k, None)
    legacy_path = tmp_path / "legacy_border.gracie"
    legacy_path.write_text(json.dumps(raw), encoding="utf-8")
    legacy_doc = load_project(legacy_path)
    leg_layer = legacy_doc.get_layer("b1")
    assert isinstance(leg_layer, BorderLayer)
    assert leg_layer.border_spec.strip_orientation == "top_bottom_full"
    assert leg_layer.border_spec.pieced_lock_unit_size is False
    assert leg_layer.border_spec.pieced_quilt_symmetry == "rotational"
    assert leg_layer.border_spec.pieced_corner_mode == "cornerstone"
    assert leg_layer.border_spec.pieced_unit_overrides == {}


@pytest.mark.parametrize(
    ("orientation", "expected_cuts"),
    [
        ("top_bottom_full", {(4.5, 40.5): 2, (4.5, 58.5): 2}),
        ("sides_full", {(4.5, 48.5): 2, (4.5, 50.5): 2}),
        ("pinwheel_cw", {(4.5, 44.5): 2, (4.5, 54.5): 2}),
        ("pinwheel_ccw", {(4.5, 44.5): 2, (4.5, 54.5): 2}),
    ],
)
def test_butt_strip_orientation_geometry_yardage_and_exports(
    tmp_path: Path,
    orientation: str,
    expected_cuts: dict[tuple[float, float], int],
) -> None:
    _ensure_app()
    doc = QuiltDocument(name="Strip Orientation", width_in=58.0, height_in=48.0)
    doc.fabrics["f1"] = Fabric(name="Border Solid", color_hex="#2B4C7E", width_in=42.0)
    spec = BorderSpec(
        inner_bounds_in=RectBounds(4.0, 4.0, 50.0, 40.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="butt",
        fill_mode="solid",
        edge_fabrics={"top": "f1", "right": "f1", "bottom": "f1", "left": "f1"},
        strip_orientation=orientation,  # type: ignore[arg-type]
    )
    doc.add_layer(BorderLayer(id="b1", name="Outer", border_spec=spec))

    pieces = build_border_pieces(spec, doc)
    assert len(pieces) == 4
    total_area = sum(abs(polygon_signed_area(p.points)) for p in pieces)
    expected_area = 58.0 * 48.0 - 50.0 * 40.0
    assert total_area == pytest.approx(expected_area, abs=1e-6)

    report = estimate_yardage(doc)
    entry = report.entries[0]
    cuts = {
        (round(g.cut_width_in, 3), round(g.cut_height_in, 3)): g.count
        for g in entry.cutting_groups
    }
    assert cuts == expected_cuts

    png_path = tmp_path / f"{orientation}.png"
    svg_path = tmp_path / f"{orientation}.svg"
    pdf_path = tmp_path / f"{orientation}_summary.pdf"
    export_quilt_png(doc, png_path)
    export_quilt_svg(doc, svg_path)
    pages = export_pattern_summary_pdf(doc, pdf_path)
    assert png_path.exists() and png_path.stat().st_size > 0
    assert svg_path.exists() and "<polygon" in svg_path.read_text(encoding="utf-8")
    assert pages >= 1 and pdf_path.exists()


def test_lock_unit_size_prevents_stretching_and_adds_end_spacers() -> None:
    doc = _make_base_doc()
    # Inner 42x34 + width 4 -> outer top/bottom span 50" (12*4 + 2"), left/right span 34" (8*4 + 2")
    spec = BorderSpec(
        inner_bounds_in=RectBounds(4.0, 4.0, 42.0, 34.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="butt",
        fill_mode="pieced",
        edge_fabrics={"top": "f1", "right": "f1", "bottom": "f1", "left": "f1"},
        pieced_block_key="hst",
        pieced_unit_length_in=4.0,
        pieced_slot_fabrics={1: "f1", 2: "f2"},
        pieced_lock_unit_size=True,
    )
    pieces = build_border_pieces(spec, doc)

    top_units = [p for p in pieces if p.region_name == "top" and p.unit_index is not None]
    left_units = [p for p in pieces if p.region_name == "left" and p.unit_index is not None]
    top_spacers = [p for p in pieces if p.region_name == "top" and p.unit_index is None]
    left_spacers = [p for p in pieces if p.region_name == "left" and p.unit_index is None]

    assert {p.unit_index for p in top_units} == set(range(12))
    assert {p.unit_index for p in left_units} == set(range(8))
    assert len(top_spacers) == 2
    assert len(left_spacers) == 2

    top0_xs = [pt[0] for p in top_units if p.unit_index == 0 for pt in p.points]
    left0_ys = [pt[1] for p in left_units if p.unit_index == 0 for pt in p.points]
    assert max(top0_xs) - min(top0_xs) == pytest.approx(4.0)
    assert max(left0_ys) - min(left0_ys) == pytest.approx(4.0)

    sp0_w = (
        max(pt[0] for pt in top_spacers[0].points) - min(pt[0] for pt in top_spacers[0].points)
    )
    sp1_w = (
        max(pt[0] for pt in top_spacers[1].points) - min(pt[0] for pt in top_spacers[1].points)
    )
    assert sp0_w == pytest.approx(1.0)
    assert sp1_w == pytest.approx(1.0)


def test_fit_whole_units_constrained_and_unconstrained_with_undo(tmp_path: Path) -> None:
    _ensure_app()
    repo = LibraryRepository(tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        # 50"x48" canvas with 4" butt border -> top/bottom span 50" (off by 2"), sides 40" (exact)
        win.set_quilt_size(50.0, 48.0)
        hst = _make_hst_block("HST")
        fab1 = win.palette.all_fabrics()[0]
        fab2 = win.palette.all_fabrics()[1]
        layer = win.add_border_layer(
            name="Pieced Outer",
            widths_in=BorderWidths.uniform(4.0),
            corner_style="butt",
            fill_mode="pieced",
            primary_fabric=fab1,
            secondary_fabric=fab2,
            pieced_block=hst,
            pieced_unit_length_in=4.0,
        )
        pre_fit = analyze_pieced_border_fit(layer.border_spec)
        assert not pre_fit.all_exact
        assert "off by" in pre_fit.status_message.lower()
        assert pre_fit.spacer_lr_in == pytest.approx(1.0)
        assert pre_fit.spacer_tb_in == pytest.approx(0.0)

        assert win.fit_pieced_border_whole_units(layer.id) is True
        post_fit = analyze_pieced_border_fit(layer.border_spec)
        assert post_fit.all_exact is True
        assert layer.border_spec.pieced_lock_unit_size is True
        spacers = [
            lay
            for lay in win.document.layers
            if isinstance(lay, BorderLayer) and "Spacer" in lay.name
        ]
        assert len(spacers) == 1
        assert spacers[0].border_spec.widths_in.left == pytest.approx(1.0)
        assert spacers[0].border_spec.widths_in.top == pytest.approx(0.0)

        # Undo removes spacer and restores state
        win.undo()
        assert not any("Spacer" in lay.name for lay in win.document.layers)
        restored = win.document.get_layer(layer.id)
        assert isinstance(restored, BorderLayer)
        layer = restored
        assert layer.border_spec.pieced_lock_unit_size is False

        # Unconstrained fit expands outward
        layer.border_spec.fit_to_canvas = False
        layer.border_spec.inner_bounds_in = RectBounds(4.0, 4.0, 42.0, 40.0)
        assert win.fit_pieced_border_whole_units(layer.id) is True
        assert analyze_pieced_border_fit(layer.border_spec).all_exact is True
        assert layer.border_spec.inner_bounds_in.width == pytest.approx(44.0)
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_rotation_alternate_edge_symmetry_center_unit_and_quilt_symmetry() -> None:
    doc = _make_base_doc()
    base_kwargs = {
        "inner_bounds_in": RectBounds(4.0, 4.0, 20.0, 20.0),
        "widths_in": BorderWidths.uniform(4.0),
        "corner_style": "cornerstone",
        "fill_mode": "pieced",
        "edge_fabrics": {"top": "f1", "right": "f1", "bottom": "f1", "left": "f1"},
        "pieced_block_key": "hst",
        "pieced_unit_length_in": 4.0,
        "pieced_slot_fabrics": {1: "f1", 2: "f2", 3: "f3"},
    }

    # 1. Base rotation + alternate rotation (zigzag HST)
    spec_alt = BorderSpec(
        **base_kwargs,  # type: ignore[arg-type]
        pieced_base_rotation_deg=0,
        pieced_alternate_rotation_deg=90,
    )
    pieces_alt = build_border_pieces(spec_alt, doc)
    top_slot1 = [p for p in pieces_alt if p.region_name == "top" and p.color_slot == 1]
    assert len(top_slot1) == 5
    u0_cx, u0_cy = _centroid(top_slot1[0].points)
    u1_cx, u1_cy = _centroid(top_slot1[1].points)
    assert u0_cx < 4.0 + 2.0 and u0_cy < 2.0
    assert u1_cx > 8.0 + 2.0 and u1_cy < 2.0

    # 2. Edge symmetry (mirror_inward) + dedicated center unit on odd count (5 units)
    spec_sym = BorderSpec(
        **base_kwargs,  # type: ignore[arg-type]
        pieced_edge_symmetry="mirror_inward",
        pieced_center_block_key="center_star",
    )
    pieces_sym = build_border_pieces(spec_sym, doc)
    center_pieces = [p for p in pieces_sym if p.region_name == "top" and p.unit_index == 2]
    assert any(p.color_slot == 3 for p in center_pieces)

    u0_p = _find_edge_unit(pieces_sym, "top", 0)
    u4_p = _find_edge_unit(pieces_sym, "top", 4)
    c0x, c0y = _centroid(u0_p.points)
    c4x, c4y = _centroid(u4_p.points)
    assert c0x - 4.0 == pytest.approx(24.0 - c4x, abs=1e-5)
    assert c0y == pytest.approx(c4y, abs=1e-5)

    # 3. Mirror outward flips first half instead of second half
    spec_out = BorderSpec(**base_kwargs, pieced_edge_symmetry="mirror_outward")  # type: ignore[arg-type]
    pieces_out = build_border_pieces(spec_out, doc)
    out0 = _find_edge_unit(pieces_out, "top", 0)
    out4 = _find_edge_unit(pieces_out, "top", 4)
    o0x, _ = _centroid(out0.points)
    o4x, _ = _centroid(out4.points)
    assert o0x - 4.0 == pytest.approx(24.0 - o4x, abs=1e-5)
    assert o0x != pytest.approx(c0x, abs=0.1)

    # 4. Around-quilt Rotational vs Mirror symmetry on chiral block
    chiral_kwargs = dict(base_kwargs, pieced_block_key="chiral")
    rot_pieces = build_border_pieces(
        BorderSpec(**chiral_kwargs, pieced_quilt_symmetry="rotational"),  # type: ignore[arg-type]
        doc,
    )
    mir_pieces = build_border_pieces(
        BorderSpec(**chiral_kwargs, pieced_quilt_symmetry="mirror"),  # type: ignore[arg-type]
        doc,
    )

    r_top0 = _centroid(_find_edge_unit(rot_pieces, "top", 0).points)
    m_bot0 = _centroid(_find_edge_unit(mir_pieces, "bottom", 0).points)
    r_bot0 = _centroid(_find_edge_unit(rot_pieces, "bottom", 0).points)
    assert m_bot0[0] == pytest.approx(r_top0[0], abs=1e-5)
    assert m_bot0[1] == pytest.approx(28.0 - r_top0[1], abs=1e-5)
    assert r_bot0[0] != pytest.approx(m_bot0[0], abs=0.1)


def test_corner_modes_and_click_to_rotate_with_properties_panel(tmp_path: Path) -> None:
    _ensure_app()
    doc = _make_base_doc()
    cont_spec = BorderSpec(
        inner_bounds_in=RectBounds(4.0, 4.0, 16.0, 16.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="cornerstone",
        fill_mode="pieced",
        pieced_block_key="hst",
        pieced_slot_fabrics={1: "f1", 2: "f2", 3: "f3"},
        pieced_corner_mode="continuous",
    )
    cont_pieces = build_border_pieces(cont_spec, doc)
    tl_s1 = _find_corner_slot(cont_pieces, "top_left")
    tr_s1 = _find_corner_slot(cont_pieces, "top_right")
    assert _centroid(tl_s1.points)[0] < 2.0
    assert _centroid(tr_s1.points)[0] > 22.0

    ded_spec = BorderSpec(
        inner_bounds_in=RectBounds(4.0, 4.0, 16.0, 16.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="cornerstone",
        fill_mode="pieced",
        pieced_block_key="hst",
        cornerstone_block_key="center_star",
        pieced_slot_fabrics={1: "f1", 2: "f2", 3: "f3"},
        pieced_corner_mode="dedicated_corner",
    )
    ded_pieces = build_border_pieces(ded_spec, doc)
    assert any(p.region_kind == "cornerstone" and p.color_slot == 3 for p in ded_pieces)

    repo = LibraryRepository(tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        win.set_quilt_size(32.0, 32.0)
        hst = _make_hst_block("HST")
        fabs = win.palette.all_fabrics()
        layer = win.add_border_layer(
            name="Interactive Border",
            widths_in=BorderWidths.uniform(4.0),
            corner_style="butt",
            fill_mode="pieced",
            primary_fabric=fabs[0],
            secondary_fabric=fabs[1],
            pieced_block=hst,
            pieced_unit_length_in=4.0,
        )
        win.set_tool(CanvasTool.ROTATE)
        win.canvas.border_clicked.emit(
            layer.id,
            "edge",
            "top",
            1,
            1,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert layer.border_spec.pieced_unit_overrides == {"top": {1: 90}}
        assert win.properties_panel.reset_border_unit_rot_btn.isEnabled()

        win.canvas.border_clicked.emit(
            layer.id,
            "edge",
            "top",
            1,
            1,
            Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert layer.border_spec.pieced_unit_overrides == {}

        win.rotate_pieced_border_unit(layer.id, "top", 2, step_deg=180)
        assert layer.border_spec.pieced_unit_overrides == {"top": {2: 180}}
        win.properties_panel.reset_border_unit_rot_btn.click()
        assert layer.border_spec.pieced_unit_overrides == {}

        so_idx = win.properties_panel.border_strip_orient_combo.findData("sides_full")
        win.properties_panel.border_strip_orient_combo.setCurrentIndex(so_idx)
        assert layer.border_spec.strip_orientation == "sides_full"

        alt_idx = win.properties_panel.border_pieced_alt_rot_combo.findData(90)
        win.properties_panel.border_pieced_alt_rot_combo.setCurrentIndex(alt_idx)
        assert layer.border_spec.pieced_alternate_rotation_deg == 90
    finally:
        win._is_modified = False
        win.close()
        repo.close()
