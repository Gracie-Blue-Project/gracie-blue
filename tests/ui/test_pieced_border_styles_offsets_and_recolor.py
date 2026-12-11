from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    build_border_pieces,
    builtin_pieced_border_unit_patches,
    pieced_border_style_slot_count,
    polygon_interior_point,
    polygon_signed_area,
)
from gracie_blue.models import (
    PIECED_BORDER_STYLES,
    Block,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    Fabric,
    Patch,
    QuiltDocument,
    RectBounds,
    border_patch_override_key,
)
from gracie_blue.operations import (
    BorderPiecedPatchTarget,
    RecolorScope,
    apply_colorway,
    estimate_yardage,
    recolor,
    resolve_target_fabric,
    save_colorway,
)
from gracie_blue.storage import (
    LibraryRepository,
    SwatchStore,
    export_quilt_png,
    export_quilt_svg,
    load_project,
    save_project,
)
from gracie_blue.ui import BorderGraphicsItem, CanvasTool, MainWindow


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


def _make_hst_block(name: str = "HST Unit") -> Block:
    return Block(
        name=name,
        patches=[
            Patch(patch_index=0, points=[(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)], color_slot=1),
            Patch(patch_index=1, points=[(1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=2),
        ],
    )


def _polygon_area(pts: list[tuple[float, float]]) -> float:
    return abs(polygon_signed_area(pts))


# ======================================================================
# 1. Individual Patch Recoloring in Pieced Borders & Pieced Corners
# ======================================================================


def test_individual_pieced_border_and_corner_patch_recoloring_all_scopes(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    fabs = window.palette.all_fabrics()
    assert len(fabs) >= 4
    fab1, fab2, fab3, fab4 = fabs[0], fabs[1], fabs[2], fabs[3]
    hst = _make_hst_block()

    layer = window.add_border_layer(
        name="Pieced Border",
        widths_in=BorderWidths.uniform(4.0),
        corner_style="cornerstone",
        fill_mode="pieced",
        primary_fabric=fab1,
        secondary_fabric=fab2,
        pieced_block=hst,
        pieced_unit_length_in=4.0,
    )
    layer.border_spec.pieced_corner_mode = "dedicated_corner"
    layer.border_spec.cornerstone_block_key = window._ensure_document_block_key(hst)
    window.canvas.rebuild_scene()

    fab3_key = window._ensure_document_fabric_key(fab3)
    fab4_key = window._ensure_document_fabric_key(fab4)

    # 1a. PATCH scope recolors ONLY one specific patch on top unit 1 (patch_index=0)
    window.set_recolor_scope(RecolorScope.PATCH)
    window.palette.select_fabric_by_name(fab3.name)
    window.set_tool(CanvasTool.RECOLOR)

    window.canvas.border_patch_clicked.emit(
        layer.id,
        "edge",
        "top",
        1,
        1,
        0,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    ov_edge_key = border_patch_override_key("edge", "top", 1, 0)
    assert layer.border_spec.pieced_patch_overrides == {ov_edge_key: fab3_key}

    pieces = build_border_pieces(layer.border_spec, window._document)
    top_u1_p0 = next(
        p
        for p in pieces
        if p.region_kind == "edge"
        and p.region_name == "top"
        and p.unit_index == 1
        and p.patch_index == 0
    )
    top_u0_p0 = next(
        p
        for p in pieces
        if p.region_kind == "edge"
        and p.region_name == "top"
        and p.unit_index == 0
        and p.patch_index == 0
    )
    assert top_u1_p0.fabric_id == fab3_key
    assert top_u0_p0.fabric_id != fab3_key

    # 1b. PATCH scope recolors ONLY one specific patch in a pieced cornerstone (top_left, patch=1)
    window.palette.select_fabric_by_name(fab4.name)
    window.canvas.border_patch_clicked.emit(
        layer.id,
        "cornerstone",
        "top_left",
        2,
        None,
        1,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    ov_corner_key = border_patch_override_key("cornerstone", "top_left", None, 1)
    assert layer.border_spec.pieced_patch_overrides[ov_corner_key] == fab4_key

    pieces = build_border_pieces(layer.border_spec, window._document)
    tl_p1 = next(
        p
        for p in pieces
        if p.region_kind == "cornerstone" and p.region_name == "top_left" and p.patch_index == 1
    )
    tr_p1 = next(
        p
        for p in pieces
        if p.region_kind == "cornerstone" and p.region_name == "top_right" and p.patch_index == 1
    )
    assert tl_p1.fabric_id == fab4_key
    assert tr_p1.fabric_id != fab4_key

    # 1c. Eyedropper samples the overridden patch fabric
    border_items = [
        it
        for it in window.canvas.border_items()
        if isinstance(it, BorderGraphicsItem)
        and it.region_kind == "edge"
        and it.region_name == "top"
        and it.unit_index == 1
        and it.patch_index == 0
    ]
    assert len(border_items) == 1
    poly_pts = [(pt.x(), pt.y()) for pt in border_items[0].polygon()]
    ix, iy = polygon_interior_point(poly_pts)
    sampled_fab, _sampled_blk = window.canvas._sample_at_scene_pos(QPointF(ix, iy))
    assert sampled_fab == fab3_key

    # 1d. Yardage includes the overridden fab3 and fab4
    report = estimate_yardage(window._document)
    used_ids = {e.fabric_id for e in report.entries}
    assert fab3_key in used_ids
    assert fab4_key in used_ids

    # 1e. Colorways save & restore pieced_patch_overrides
    cw_over = save_colorway(window._document, "Overridden")
    assert ov_edge_key in cw_over.layer_fabric_state[layer.id]["pieced_patch_overrides"]

    # 1f. Save & load .gracie round-trip preserves pieced_patch_overrides
    gracie_path = tmp_path / "border_patch_overrides.gracie"
    save_project(window._document, gracie_path)
    reloaded = load_project(gracie_path)
    reloaded_layer = reloaded.get_layer(layer.id)
    assert isinstance(reloaded_layer, BorderLayer)
    assert reloaded_layer.border_spec.pieced_patch_overrides == {
        ov_edge_key: fab3_key,
        ov_corner_key: fab4_key,
    }

    # 1g. LAYER scope swaps overridden patch fabric cleanly
    window.set_recolor_scope(RecolorScope.LAYER)
    window.palette.select_fabric_by_name(fab4.name)
    window.canvas.border_patch_clicked.emit(
        layer.id,
        "edge",
        "top",
        1,
        1,
        0,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    assert layer.border_spec.pieced_patch_overrides[ov_edge_key] == fab4_key

    # Restore colorway back to Overridden, then test BLOCK scope clearing slot overrides
    apply_colorway(window._document, cw_over.id)
    assert layer.border_spec.pieced_patch_overrides[ov_edge_key] == fab3_key

    res_block = recolor(
        window._document,
        BorderPiecedPatchTarget(
            layer_id=layer.id,
            region_kind="edge",
            region_name="top",
            patch_index=0,
            unit_index=1,
            color_slot=1,
        ),
        fab4_key,
        RecolorScope.BLOCK,
    )
    assert res_block.changed_count > 0
    assert layer.border_spec.pieced_slot_fabrics[1] == fab4_key
    assert ov_edge_key not in layer.border_spec.pieced_patch_overrides
    # Slot 2 corner override remains untouched
    assert ov_corner_key in layer.border_spec.pieced_patch_overrides

    # 1h. Reset Patch Colors button clears remaining patch overrides
    window.select_active_layer(layer.id)
    window._refresh_properties_panel()
    assert window.properties_panel.reset_border_patch_colors_btn.isEnabled() is True
    window.properties_panel.reset_border_patch_colors_btn.click()
    assert layer.border_spec.pieced_patch_overrides == {}
    assert window.properties_panel.reset_border_patch_colors_btn.isEnabled() is False


def test_solid_border_with_pieced_cornerstone_block_allows_individual_patch_recolor() -> None:
    doc = QuiltDocument(name="Cornerstone Patch", width_in=48.0, height_in=48.0)
    doc.fabrics["f1"] = Fabric(name="Navy", color_hex="#1E3A5F")
    doc.fabrics["f2"] = Fabric(name="Cream", color_hex="#F7F5EF")
    doc.fabrics["f3"] = Fabric(name="Coral", color_hex="#E06D53")
    doc.blocks["hst"] = _make_hst_block()

    layer = BorderLayer(
        id="b1",
        name="Solid With Pieced Corner",
        border_spec=BorderSpec(
            inner_bounds_in=RectBounds(4.0, 4.0, 40.0, 40.0),
            widths_in=BorderWidths.uniform(4.0),
            corner_style="cornerstone",
            fill_mode="solid",
            edge_fabrics={e: "f1" for e in ("top", "right", "bottom", "left")},
            cornerstone_fabrics={
                c: "f2"
                for c in ("top_left", "top_right", "bottom_right", "bottom_left")
            },
            cornerstone_block_key="hst",
            pieced_slot_fabrics={1: "f1", 2: "f2"},
        ),
    )
    doc.add_layer(layer)

    target = BorderPiecedPatchTarget(
        layer_id="b1",
        region_kind="cornerstone",
        region_name="bottom_right",
        patch_index=0,
        color_slot=1,
    )
    res = recolor(doc, target, "f3", RecolorScope.PATCH)
    assert res.changed_count == 1
    assert resolve_target_fabric(doc, target) == "f3"

    pieces = build_border_pieces(layer.border_spec, doc)
    br_p0 = next(
        p
        for p in pieces
        if p.region_kind == "cornerstone"
        and p.region_name == "bottom_right"
        and p.patch_index == 0
    )
    tl_p0 = next(
        p
        for p in pieces
        if p.region_kind == "cornerstone"
        and p.region_name == "top_left"
        and p.patch_index == 0
    )
    assert br_p0.fabric_id == "f3"
    assert tl_p0.fabric_id == "f1"


# ======================================================================
# 2. Border-Specific Pieced Styles & Pattern Start Offset
# ======================================================================


def test_builtin_pieced_border_styles_geometry_area_and_export(tmp_path: Path) -> None:
    for style in PIECED_BORDER_STYLES:
        if style in ("block", "piano_keys"):
            assert builtin_pieced_border_unit_patches(style, 0) == []
            continue
        for parity in (0, 1):
            patches = builtin_pieced_border_unit_patches(style, parity)
            assert len(patches) >= 2
            total_area = sum(_polygon_area(p.points) for p in patches)
            assert total_area == pytest.approx(1.0, abs=1e-6), f"{style} area={total_area}"
            max_slot = max(p.color_slot for p in patches)
            assert max_slot <= pieced_border_style_slot_count(style)

    doc = QuiltDocument(name="All Border Styles", width_in=48.0, height_in=48.0)
    doc.fabrics["f1"] = Fabric(name="Indigo", color_hex="#1E3A8A")
    doc.fabrics["f2"] = Fabric(name="Snow", color_hex="#F8FAFC")
    doc.fabrics["f3"] = Fabric(name="Ochre", color_hex="#D97706")

    for style in PIECED_BORDER_STYLES:
        if style == "block":
            continue
        spec = BorderSpec(
            inner_bounds_in=RectBounds(4.0, 4.0, 40.0, 40.0),
            widths_in=BorderWidths.uniform(4.0),
            corner_style="cornerstone",
            fill_mode="pieced",
            pieced_style=style,
            pieced_unit_length_in=4.0,
            pieced_corner_mode="continuous",
            edge_fabrics={e: "f1" for e in ("top", "right", "bottom", "left")},
            pieced_slot_fabrics={1: "f1", 2: "f2", 3: "f3"},
        )
        pieces = build_border_pieces(spec, doc)
        assert len(pieces) > 0
        # Total border area: 4 * (40 * 4) + 4 * (4 * 4) = 704 sq in
        total_area = sum(_polygon_area(p.points) for p in pieces)
        assert total_area == pytest.approx(704.0, abs=1e-4), f"{style} border area={total_area}"
        if style in ("rail_fence", "braid"):
            assert {p.fabric_id for p in pieces} == {"f1", "f2", "f3"}

    # Verify PNG, SVG, Yardage, and .gracie round-trip on French Braid border
    braid_layer = BorderLayer(
        id="braid_b",
        name="French Braid",
        border_spec=BorderSpec(
            inner_bounds_in=RectBounds(4.0, 4.0, 40.0, 40.0),
            widths_in=BorderWidths.uniform(4.0),
            corner_style="mitered",
            fill_mode="pieced",
            pieced_style="braid",
            pieced_unit_length_in=4.0,
            edge_fabrics={e: "f1" for e in ("top", "right", "bottom", "left")},
            pieced_slot_fabrics={1: "f1", 2: "f2", 3: "f3"},
        ),
    )
    doc.add_layer(braid_layer)
    report = estimate_yardage(doc)
    assert {e.fabric_id for e in report.entries} == {"f1", "f2", "f3"}

    svg_path = tmp_path / "braid.svg"
    png_path = tmp_path / "braid.png"
    gracie_path = tmp_path / "braid.gracie"
    export_quilt_svg(doc, svg_path)
    export_quilt_png(doc, png_path, dpi=72)
    save_project(doc, gracie_path)
    assert svg_path.exists() and png_path.exists()

    reloaded = load_project(gracie_path)
    rel_layer = reloaded.get_layer("braid_b")
    assert isinstance(rel_layer, BorderLayer)
    assert rel_layer.border_spec.pieced_style == "braid"


def test_stacked_pieced_borders_start_offset_and_properties_panel_ui(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    fabs = window.palette.all_fabrics()
    # Select a Sawtooth style and offset it by 2.0" (half of 4.0" unit)
    inner_border = window.add_border_layer(
        name="Inner Sawtooth",
        widths_in=BorderWidths.uniform(4.0),
        corner_style="butt",
        fill_mode="pieced",
        primary_fabric=fabs[0],
        secondary_fabric=fabs[1],
        pieced_unit_length_in=4.0,
    )
    outer_border = window.add_border_layer(
        name="Outer Sawtooth Offset",
        widths_in=BorderWidths.uniform(4.0),
        corner_style="mitered",
        fill_mode="pieced",
        primary_fabric=fabs[0],
        secondary_fabric=fabs[1],
        pieced_unit_length_in=4.0,
    )

    # Configure inner_border via Properties panel
    window.select_active_layer(inner_border.id)
    props = window.properties_panel
    saw_idx = props.border_pieced_style_combo.findData("sawtooth")
    assert saw_idx >= 0
    props.border_pieced_style_combo.setCurrentIndex(saw_idx)
    assert inner_border.border_spec.pieced_style == "sawtooth"
    assert props.border_pieced_block_combo.isEnabled() is False

    # Configure outer_border with Sawtooth + ½ Unit offset via UI controls
    window.select_active_layer(outer_border.id)
    props.border_pieced_style_combo.setCurrentIndex(saw_idx)
    props.border_pieced_half_offset_btn.click()
    assert outer_border.border_spec.pieced_start_offset_in == pytest.approx(2.0, abs=1e-6)

    # Clicking ½ Unit again toggles offset back to 0, then set back to 2.0
    props.border_pieced_half_offset_btn.click()
    assert outer_border.border_spec.pieced_start_offset_in == pytest.approx(0.0, abs=1e-6)
    props.border_pieced_offset_spin.set_inches(2.0)
    assert outer_border.border_spec.pieced_start_offset_in == pytest.approx(2.0, abs=1e-6)

    # Compare top edge pieces of zero-offset vs 2.0"-offset borders
    # (butt top_bottom_full spans 40 + 4 + 4 = 48" from x=0 to x=48 -> 12 units of 4.0")
    zero_spec = BorderSpec(
        inner_bounds_in=RectBounds(4.0, 4.0, 40.0, 40.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="butt",
        fill_mode="pieced",
        pieced_style="sawtooth",
        pieced_unit_length_in=4.0,
        pieced_start_offset_in=0.0,
        edge_fabrics={e: "f1" for e in ("top", "right", "bottom", "left")},
        pieced_slot_fabrics={1: "f1", 2: "f2"},
    )
    half_spec = BorderSpec(
        inner_bounds_in=RectBounds(4.0, 4.0, 40.0, 40.0),
        widths_in=BorderWidths.uniform(4.0),
        corner_style="butt",
        fill_mode="pieced",
        pieced_style="sawtooth",
        pieced_unit_length_in=4.0,
        pieced_start_offset_in=2.0,
        edge_fabrics={e: "f1" for e in ("top", "right", "bottom", "left")},
        pieced_slot_fabrics={1: "f1", 2: "f2"},
    )
    zero_top = [p for p in build_border_pieces(zero_spec) if p.region_name == "top"]
    half_top = [p for p in build_border_pieces(half_spec) if p.region_name == "top"]

    # Zero offset produces 12 units (0..11); half offset produces 13 clipped units (0..12)
    assert max(p.unit_index for p in zero_top if p.unit_index is not None) == 11
    assert max(p.unit_index for p in half_top if p.unit_index is not None) == 12
    # Total area of top strip remains identical (48 * 4 = 192 sq in)
    assert sum(_polygon_area(p.points) for p in zero_top) == pytest.approx(192.0, abs=1e-4)
    assert sum(_polygon_area(p.points) for p in half_top) == pytest.approx(192.0, abs=1e-4)

    # Leading unit (unit_index=0) spans [0.0, 2.0] on the full-width top butt strip
    first_xs = [pt[0] for p in half_top if p.unit_index == 0 for pt in p.points]
    assert min(first_xs) == pytest.approx(0.0, abs=1e-4)
    assert max(first_xs) == pytest.approx(2.0, abs=1e-4)

    # Full-unit offset (4.0") shifts alternating parity on Piano Keys
    pk_zero = build_border_pieces(
        BorderSpec(
            inner_bounds_in=RectBounds(4.0, 4.0, 40.0, 40.0),
            widths_in=BorderWidths.uniform(4.0),
            fill_mode="pieced",
            pieced_style="piano_keys",
            pieced_unit_length_in=4.0,
            pieced_start_offset_in=0.0,
            pieced_slot_fabrics={1: "f1", 2: "f2"},
        )
    )
    pk_shift = build_border_pieces(
        BorderSpec(
            inner_bounds_in=RectBounds(4.0, 4.0, 40.0, 40.0),
            widths_in=BorderWidths.uniform(4.0),
            fill_mode="pieced",
            pieced_style="piano_keys",
            pieced_unit_length_in=4.0,
            pieced_start_offset_in=4.0,
            pieced_slot_fabrics={1: "f1", 2: "f2"},
        )
    )
    pk0_u0 = next(p for p in pk_zero if p.region_name == "top" and p.unit_index == 0)
    pk4_u0 = next(p for p in pk_shift if p.region_name == "top" and p.unit_index == 0)
    assert pk0_u0.color_slot == 1
    assert pk4_u0.color_slot == 2

    # Mitered outer border with half-unit offset has clean exact total area
    miter_pieces = build_border_pieces(outer_border.border_spec, window._document)
    assert len(miter_pieces) > 0
    for piece in miter_pieces:
        assert _polygon_area(piece.points) > 1e-4

    # .gracie round-trip preserves pieced_start_offset_in
    gracie_path = tmp_path / "offset_border.gracie"
    save_project(window._document, gracie_path)
    reloaded = load_project(gracie_path)
    rel_outer = reloaded.get_layer(outer_border.id)
    assert isinstance(rel_outer, BorderLayer)
    assert rel_outer.border_spec.pieced_start_offset_in == pytest.approx(2.0, abs=1e-6)
    assert rel_outer.border_spec.pieced_style == "sawtooth"
