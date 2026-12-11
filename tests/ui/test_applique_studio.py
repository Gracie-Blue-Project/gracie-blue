"""Tests for upgraded Appliqué Studio: 12 motifs, smooth curves, Z-order, SVG, Text & PDF export."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    APPLIQUE_SHAPE_LABELS,
    AppliqueShapeKind,
    applique_shape_points,
    flip_polygon_points,
    polygon_signed_area,
    smooth_closed_polygon,
)
from gracie_blue.models import FreeformPolygon, is_sketch_fabric, make_sketch_fabric
from gracie_blue.storage import (
    LibraryRepository,
    export_applique_templates_pdf,
    import_applique_from_svg_text,
)
from gracie_blue.ui import (
    AddTextAppliqueDialog,
    CanvasTool,
    ExportAppliquePdfDialog,
    FreeformDrawMode,
    MainWindow,
    text_to_applique_shapes,
)


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_all_12_applique_motifs_smooth_curves_and_flip_geometry() -> None:
    assert len(APPLIQUE_SHAPE_LABELS) == 12
    assert len(list(AppliqueShapeKind)) == 12

    for _label, kind in APPLIQUE_SHAPE_LABELS:
        pts = applique_shape_points(kind, size_in=8.0)
        assert len(pts) >= 4
        area = abs(polygon_signed_area(pts))
        assert area > 1.0, f"{kind} produced tiny area {area}"

    # Smooth closed Catmull-Rom spline increases vertices smoothly and preserves positive area
    diamond = [(0.0, -3.0), (2.0, 0.0), (0.0, 3.0), (-2.0, 0.0)]
    smoothed = smooth_closed_polygon(diamond, subdivisions=6)
    assert len(smoothed) == 24
    assert abs(polygon_signed_area(smoothed)) > 8.0

    # Horizontal & vertical flip mirror coordinates while keeping signed area consistent
    asym = [(0.0, -2.0), (3.0, 0.0), (0.5, 2.0)]
    orig_area = polygon_signed_area(asym)
    fh = flip_polygon_points(asym, horizontal=True)
    fv = flip_polygon_points(asym, horizontal=False)
    assert polygon_signed_area(fh) == pytest.approx(orig_area, rel=1e-5)
    assert polygon_signed_area(fv) == pytest.approx(orig_area, rel=1e-5)
    assert min(x for x, _ in fh) == pytest.approx(-3.0)
    assert max(y for _, y in fv) == pytest.approx(2.0)


def test_import_svg_applique_preserves_aspect_ratio_layout_and_colors() -> None:
    svg = """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">
      <rect id="stem" x="95" y="40" width="10" height="55" fill="#3B5E53"/>
      <ellipse id="left_leaf" cx="70" cy="65" rx="22" ry="10" fill="#7A9A7E"/>
      <circle id="flower_center" cx="100" cy="25" r="20" fill="#E8A225"/>
    </svg>
    """
    shapes = import_applique_from_svg_text(svg, target_size_in=10.0)
    assert len(shapes) == 3
    names = [s.name for s in shapes]
    assert names == ["Stem", "Left Leaf", "Flower Center"]
    assert shapes[0].fill_hex == "#3B5E53"
    assert shapes[1].fill_hex == "#7A9A7E"
    assert shapes[2].fill_hex == "#E8A225"

    # Overall motif spans 10.0" along its longest dimension and preserves relative positions
    assert shapes[1].offset_x_in < shapes[0].offset_x_in
    assert shapes[2].offset_y_in < shapes[0].offset_y_in


def test_text_to_applique_shapes_handles_letters_with_holes() -> None:
    _ensure_app()
    shapes = text_to_applique_shapes("AOB", height_in=4.0, bold=True)
    assert len(shapes) >= 3
    all_ys = [s.offset_y_in + y for s in shapes for _, y in s.local_points]
    assert (max(all_ys) - min(all_ys)) == pytest.approx(4.0, abs=0.15)
    for shape in shapes:
        assert len(shape.local_points) >= 3
        assert abs(polygon_signed_area(shape.local_points)) > 1e-4


def test_main_window_applique_workflow_and_1to1_pdf_export(tmp_path: Path) -> None:
    _ensure_app()
    repo = LibraryRepository(tmp_path / "applique.db")
    win = MainWindow(library_repo=repo)
    try:
        # 1. Tool Options has all 12 motifs + Smooth Curve + Import SVG + Add Text buttons
        win.set_tool(CanvasTool.DRAW_FREEFORM)
        assert win.tool_options.freeform_shape_combo.count() == 12
        assert win.tool_options.freeform_import_svg_button.isEnabled()
        assert win.tool_options.freeform_add_text_button.isEnabled()

        # Switch to Draw Polygon + Smooth Curve and trace a 4-point control polygon
        draw_idx = win.tool_options.freeform_mode_combo.findData(
            FreeformDrawMode.DRAW_POLYGON.value
        )
        win.tool_options.freeform_mode_combo.setCurrentIndex(draw_idx)
        assert win.tool_options.freeform_smooth_curve_check.isEnabled()
        win.tool_options.freeform_smooth_curve_check.setChecked(True)

        layer = win.add_freeform_layer("Appliqué Motifs")
        win.canvas._draft_polygon_pts = [(10.0, 10.0), (16.0, 10.0), (16.0, 16.0), (10.0, 16.0)]
        assert win.canvas.finish_draft_polygon() is True
        assert len(layer.polygons) == 1
        assert len(layer.polygons[0].points) == 24  # Catmull-Rom smoothed!

        # 2. Import multi-shape SVG motif
        svg_path = tmp_path / "blossom.svg"
        svg_path.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            '<rect id="stem" x="46" y="45" width="8" height="50" fill="#3B5E53"/>'
            '<circle id="bud" cx="50" cy="30" r="22" fill="#D93829"/>'
            "</svg>",
            encoding="utf-8",
        )
        imported = win.import_svg_applique_file(svg_path, target_size_in=8.0)
        assert len(imported) == 2
        assert len(layer.polygons) == 3

        # 3. Z-Order reordering (Send to Back / Bring to Front / Forward / Backward)
        bud_id = imported[1].id
        assert layer.polygons[-1].id == bud_id
        assert win.reorder_freeform_item(layer.id, "polygon", bud_id, "back") is True
        assert layer.polygons[0].id == bud_id
        assert win.reorder_freeform_item(layer.id, "polygon", bud_id, "forward") is True
        assert layer.polygons[1].id == bud_id
        assert win.reorder_freeform_item(layer.id, "polygon", bud_id, "front") is True
        assert layer.polygons[-1].id == bud_id

        # 4. Duplicate + Flip H + Fabric/Sketch Color via Properties
        dup_id = win.duplicate_freeform_item(layer.id, "polygon", bud_id)
        assert dup_id is not None and dup_id != bud_id
        assert len(layer.polygons) == 4
        assert win.flip_freeform_item(layer.id, "polygon", dup_id, "h") is True
        sketch_teal = make_sketch_fabric("#1E7F8C", "Sketch: Teal")
        assert win.apply_freeform_fabric(layer.id, dup_id, sketch_teal) is True
        dup_poly = layer.get_polygon(dup_id)
        assert dup_poly.fabric_id is not None
        assert is_sketch_fabric(win.document.fabrics[dup_poly.fabric_id])

        # Properties panel accurately syncs the selected polygon's sketch color
        win.properties_panel.set_layer(layer, document=win.document)
        win.properties_panel.select_freeform_item("polygon", dup_id)
        assert win.properties_panel.freeform_fabric_combo.currentText() == "Sketch: Teal"
        assert win.properties_panel.freeform_front_btn.isEnabled()
        assert win.properties_panel.freeform_duplicate_btn.isEnabled()

        # 5. Add Text / Monogram Appliqué
        text_polys = win.add_text_applique("HI", height_in=4.0, fabric=sketch_teal)
        assert len(text_polys) >= 2

        # Dialog sanity checks
        text_dlg = AddTextAppliqueDialog(
            fabrics=win.palette.all_fabrics(),
            initial_fabric=sketch_teal,
            parent=win,
        )
        assert text_dlg.build_config()["text"] == "QUILT"
        text_dlg.close()

        pdf_dlg = ExportAppliquePdfDialog(piece_count=len(layer.polygons), parent=win)
        assert pdf_dlg.build_config()["mode"] == "fusible"
        assert not pdf_dlg.turn_under_spin.isEnabled()
        nt_idx = pdf_dlg.mode_combo.findData("needle_turn")
        pdf_dlg.mode_combo.setCurrentIndex(nt_idx)
        assert pdf_dlg.turn_under_spin.isEnabled()
        pdf_dlg.close()

        # 6. Export 1:1 Appliqué Templates PDF in BOTH Fusible (Mirrored) & Needle-Turn modes
        # Also include an oversized 14" shape to exercise automatic multi-page tiling
        layer.polygons.append(
            FreeformPolygon(
                id="poly_big",
                points=applique_shape_points(AppliqueShapeKind.FLOWER, size_in=14.0),
                x_in=24.0,
                y_in=24.0,
                fabric_id=dup_poly.fabric_id,
                name="Giant Blossom",
            )
        )
        fusible_pdf = tmp_path / "applique_fusible.pdf"
        pages_fusible = export_applique_templates_pdf(
            win.document,
            fusible_pdf,
            mode="fusible",
            include_placement_key=True,
        )
        assert pages_fusible >= 3  # Page 1 Key + packed small sheet(s) + tiled big blossom
        assert fusible_pdf.is_file() and fusible_pdf.stat().st_size > 2000

        needle_pdf = tmp_path / "applique_needle_turn.pdf"
        pages_needle = export_applique_templates_pdf(
            win.document,
            needle_pdf,
            mode="needle_turn",
            turn_under_in=0.1875,
            include_placement_key=True,
        )
        assert pages_needle >= 3
        assert needle_pdf.is_file() and needle_pdf.stat().st_size > 2000
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_edit_points_vertex_drag_insert_delete_and_select_top_bar(tmp_path: Path) -> None:
    _ensure_app()
    repo = LibraryRepository(tmp_path / "edit_points.db")
    win = MainWindow(library_repo=repo)
    try:
        layer = win.add_freeform_layer("Appliqué Layer")
        fab_key = win._ensure_document_fabric_key(repo.list_fabrics()[0])
        poly = FreeformPolygon(
            id="p_diamond",
            points=[(0.0, -4.0), (3.0, 0.0), (0.0, 4.0), (-3.0, 0.0)],
            x_in=15.0,
            y_in=18.0,
            scale=1.5,
            rotation_deg=90.0,
            fabric_id=fab_key,
            name="Diamond",
        )
        layer.polygons.append(poly)
        win.set_tool(CanvasTool.SELECT_CELLS)
        win.canvas.rebuild_scene()

        # Selecting the polygon switches the existing Select top bar to contextual appliqué actions
        win.canvas.set_selected_freeform_item(layer.id, "polygon", poly.id)
        to = win.tool_options
        assert not to.edit_freeform_nodes_button.isHidden()
        assert not to.duplicate_freeform_button.isHidden()
        assert not to.flip_h_freeform_button.isHidden()
        assert not to.flip_v_freeform_button.isHidden()
        assert not to.forward_freeform_button.isHidden()
        assert not to.backward_freeform_button.isHidden()
        assert not to.center_freeform_button.isHidden()
        assert to.save_selection_button.isHidden()

        # Center button centers shape on the quilt canvas
        to.center_freeform_button.click()
        assert poly.x_in == pytest.approx(win.document.width_in * 0.5)
        assert poly.y_in == pytest.approx(win.document.height_in * 0.5)

        # Toggle Edit Points mode -> exposes 4 vertex handles instead of bounding-box corners
        to.edit_freeform_nodes_button.setChecked(True)
        assert win.canvas.freeform_node_edit_mode is True
        handles = win.canvas.freeform_handle_positions_in()
        assert set(handles.keys()) == {"node:0", "node:1", "node:2", "node:3"}

        # Drag vertex 0 on a rotated & scaled polygon -> world point lands at exact target!
        target_world = (30.0, 20.0)
        assert win.canvas.move_selected_polygon_vertex(0, *target_world) is True
        w0 = poly.world_points()[0]
        assert w0[0] == pytest.approx(target_world[0], abs=1e-4)
        assert w0[1] == pytest.approx(target_world[1], abs=1e-4)

        # Insert vertex along edge 1->2
        w_pts = poly.world_points()
        mid_12 = ((w_pts[1][0] + w_pts[2][0]) * 0.5, (w_pts[1][1] + w_pts[2][1]) * 0.5)
        assert win.canvas.insert_selected_polygon_vertex_at(*mid_12, max_dist_in=1.0) is True
        assert len(poly.points) == 5

        # Delete vertex 2 -> back to 4 vertices
        assert win.canvas.delete_selected_polygon_vertex(2) is True
        assert len(poly.points) == 4

        # Deselecting restores grid-cell selection bar & exits Edit Points mode cleanly
        win.canvas.clear_freeform_selection()
        assert win.canvas.freeform_node_edit_mode is False
        assert not to.edit_freeform_nodes_button.isChecked()
        assert to.edit_freeform_nodes_button.isHidden()
        assert not to.save_selection_button.isHidden()
    finally:
        win._is_modified = False
        win.close()
        repo.close()
