from __future__ import annotations

import math
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    HexGrid,
    TriangleGrid,
    add_stacked_border_layer,
    create_grid_geometry,
    map_patch_to_cell,
    polygon_signed_area,
)
from gracie_blue.models import (
    BorderWidths,
    FloatingBlock,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
)
from gracie_blue.operations import resolve_patch_fabric
from gracie_blue.storage import (
    LibraryRepository,
    builtin_starter_blocks,
    load_project,
    save_project,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.dialogs import AddGridLayerDialog, NewQuiltDialog, create_new_quilt_document
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_hex_and_triangle_orientations_and_exact_polygon_mapping(tmp_path: Path) -> None:
    starters = {b.name: b for b in builtin_starter_blocks()}
    hex_blk = starters["Hexagon Star (Hex)"]
    tri_blk = starters["Kaleidoscope Wedge (60° Tri)"]

    # 1. Flat-top HexGrid geometry & vertex-exact Hexagon Star mapping
    flat_spec = GridSpec(
        grid_type="hex",
        cols=4,
        rows=4,
        cell_width_in=6.0,
        cell_height_in=6.0,
        clip_width_in=30.0,
        clip_height_in=30.0,
        orientation="flat",
    )
    flat_hex = create_grid_geometry(flat_spec)
    assert isinstance(flat_hex, HexGrid)
    assert flat_hex.is_flat_top is True
    sample_key = next(
        k
        for k in flat_hex.all_cell_keys()
        if len(flat_hex.cell_polygon(k)) == 6
    )
    cell = flat_hex.cell_polygon(sample_key)
    xs = [p[0] for p in cell]
    ys = [p[1] for p in cell]
    # Flat-top hexagon is wider than tall (width = 2R, height = sqrt(3)*R)
    assert (max(xs) - min(xs)) > (max(ys) - min(ys))
    cell_area = abs(polygon_signed_area(cell))
    for rot in (0, 60, 120):
        mapped_area = sum(
            abs(
                polygon_signed_area(
                    map_patch_to_cell(p.points, cell, rotation_deg=rot, geometry_family="hex")
                )
            )
            for p in hex_blk.patches
        )
        assert mapped_area == pytest.approx(cell_area, rel=1e-4)

    # 2. Vertical TriangleGrid (Left / Right) & vertex-exact Kaleidoscope Wedge mapping
    tri_h = round(6.0 * math.sqrt(3.0) / 2.0, 2)
    vert_spec = GridSpec(
        grid_type="triangle",
        cols=4,
        rows=4,
        cell_width_in=6.0,
        cell_height_in=tri_h,
        clip_width_in=30.0,
        clip_height_in=30.0,
        orientation="vertical",
    )
    vert_tri = create_grid_geometry(vert_spec)
    assert isinstance(vert_tri, TriangleGrid)
    assert vert_tri.is_vertical is True

    # Find both right-pointing and left-pointing interior 3-vertex triangles
    def _points_right(pts: list[tuple[float, float]]) -> bool:
        if len(pts) != 3:
            return False
        cx = sum(x for x, _ in pts) / 3.0
        return sum(1 for x, _ in pts if x > cx) == 1

    right_key = next(
        k for k in vert_tri.all_cell_keys() if _points_right(vert_tri.cell_polygon(k))
    )
    left_key = next(
        k
        for k in vert_tri.all_cell_keys()
        if len(vert_tri.cell_polygon(k)) == 3 and not _points_right(vert_tri.cell_polygon(k))
    )
    for key in (right_key, left_key):
        tcell = vert_tri.cell_polygon(key)
        tarea = abs(polygon_signed_area(tcell))
        for rot in (0, 120, 240):
            mapped_area = sum(
                abs(
                    polygon_signed_area(
                        map_patch_to_cell(
                            p.points, tcell, rotation_deg=rot, geometry_family="triangle"
                        )
                    )
                )
                for p in tri_blk.patches
            )
            assert mapped_area == pytest.approx(tarea, rel=1e-4)

    # 3. .gracie save/load round-trip preserves orientation
    doc = create_new_quilt_document(
        name="Flat Hex Quilt",
        cell_width_in=6.0,
        grid_type="hex",
        quilt_width_in=36.0,
        quilt_height_in=48.0,
        orientation="flat",
    )
    out = tmp_path / "flat_hex.gracie"
    save_project(doc, out)
    loaded = load_project(out)
    assert isinstance(loaded.layers[0], GridLayer)
    assert loaded.layers[0].grid_spec.orientation == "flat"


def test_multiselect_marquee_group_move_maintains_connections_and_snaps(
    qapp: QApplication,
) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        mod_doc = create_new_quilt_document(
            name="Group Move Test",
            grid_type="modular",
            quilt_width_in=48.0,
            quilt_height_in=48.0,
        )
        hst = repo.get_block_by_name("Half-Square Triangle")
        assert hst is not None
        blk_key = mod_doc.ensure_library_block(hst)
        grid = mod_doc.layers[0]
        assert isinstance(grid, GridLayer)

        # Place 2 connected 8"x8" blocks touching seam-to-seam + 1 neighbor target block
        b1 = FloatingBlock(
            id="b1", block_key=blk_key, x_in=6.0, y_in=6.0, width_in=8.0, height_in=8.0
        )
        b2 = FloatingBlock(
            id="b2", block_key=blk_key, x_in=14.0, y_in=6.0, width_in=8.0, height_in=8.0
        )
        neighbor = FloatingBlock(
            id="nb", block_key=blk_key, x_in=30.0, y_in=20.0, width_in=8.0, height_in=8.0
        )
        grid.modular_blocks = [b1, b2, neighbor]
        win.load_document(mod_doc)
        win.set_tool(CanvasTool.SELECT_CELLS)

        # Select both b1 and b2
        win.canvas.set_selected_freeform_items([(grid.id, "block", "b1"), (grid.id, "block", "b2")])
        assert len(win.canvas.selected_freeform_items) == 2

        # Press inside group marquee box and drag near neighbor left edge (26.0)
        win.canvas._begin_select_press(
            win.canvas.inches_to_scene(10.0, 6.0),
            Qt.KeyboardModifier.NoModifier,
        )
        assert win.canvas._ff_drag_mode == "group_move"
        # Move right ~8.3" so group right edge (26.3) snaps cleanly to 26.0
        win.canvas._update_freeform_drag(18.3, 10.0, Qt.KeyboardModifier.NoModifier)

        # Verify zero crash, snap fired, and exact relative spacing (8.0" apart) preserved
        assert b2.x_in - b1.x_in == pytest.approx(8.0, abs=1e-4)
        assert b2.y_in - b1.y_in == pytest.approx(0.0, abs=1e-4)
        # Group right edge snapped flush to neighbor left edge (26.0 -> b2.x_in == 22.0)
        assert b2.x_in + 4.0 == pytest.approx(26.0, abs=1e-3)
        assert len(win.canvas._active_snap_guides) >= 1

        # Also test Freeform group drag by clicking in the empty gap inside the marquee box
        ff = FreeformLayer(id="ff_1", name="Appliqué")
        p1 = FreeformPolygon(
            id="p1",
            name="Sq 1",
            points=[(-2.0, -2.0), (2.0, -2.0), (2.0, 2.0), (-2.0, 2.0)],
            x_in=6.0,
            y_in=6.0,
        )
        p2 = FreeformPolygon(
            id="p2",
            name="Sq 2",
            points=[(-2.0, -2.0), (2.0, -2.0), (2.0, 2.0), (-2.0, 2.0)],
            x_in=18.0,
            y_in=18.0,
        )
        ff.polygons = [p1, p2]
        win.document.add_layer(ff)
        win.select_active_layer(ff.id)
        win.canvas.rebuild_scene()
        win.canvas.set_selected_freeform_items([(ff.id, "polygon", "p1"), (ff.id, "polygon", "p2")])

        # Click at (12.0, 12.0) — empty gap in the middle of the group marquee box!
        win.canvas._begin_select_press(
            win.canvas.inches_to_scene(12.0, 12.0),
            Qt.KeyboardModifier.NoModifier,
        )
        assert win.canvas._ff_drag_mode == "group_move"
        win.canvas._update_freeform_drag(16.0, 15.0, Qt.KeyboardModifier.NoModifier)
        assert p2.x_in - p1.x_in == pytest.approx(12.0, abs=1e-4)
        assert p2.y_in - p1.y_in == pytest.approx(12.0, abs=1e-4)
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_properties_orientation_exact_60_and_fit_whole_units_inside_borders(
    qapp: QApplication,
) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        # 1. Start with a 60"x72" Square Grid + 4" constrained border -> inner body = 52"x64"
        doc = create_new_quilt_document(
            name="Bordered Square",
            cols=4,
            rows=4,
            cell_width_in=15.0,
            cell_height_in=18.0,
            grid_type="square",
        )
        add_stacked_border_layer(
            doc,
            layer_id="border_1",
            name="Outer Border",
            widths_in=BorderWidths(4.0, 4.0, 4.0, 4.0),
            auto_expand_canvas=False,
            fit_to_canvas=True,
        )
        win.load_document(doc)
        grid = doc.layers[0]
        assert isinstance(grid, GridLayer)
        win.select_active_layer(grid.id)

        # Before fit: 4x4 inside 52"x64" -> 13"x16" (non-square)
        before_err = abs(grid.grid_spec.cell_width_in - grid.grid_spec.cell_height_in)
        assert before_err > 2.0

        # Click Fit Whole Units Inside Borders -> cells become nearly square!
        assert win.fit_grid_units_to_inner_body(grid.id) is True
        after_err = abs(grid.grid_spec.cell_width_in - grid.grid_spec.cell_height_in)
        assert after_err < before_err
        assert after_err <= 0.5

        # 2. Switch Grid Properties to Triangle -> Exact 60° auto-locks height & Orientation works
        tri_idx = win.properties_panel.grid_type_combo.findData("triangle")
        win.properties_panel.grid_type_combo.setCurrentIndex(tri_idx)
        assert win.properties_panel.grid_exact_60_check.isChecked() is True
        win.properties_panel.grid_cell_w_spin.set_inches(8.0)
        assert grid.grid_spec.cell_height_in == pytest.approx(
            round(8.0 * math.sqrt(3.0) / 2.0, 2), abs=0.05
        )
        vert_idx = win.properties_panel.grid_orientation_combo.findData("vertical")
        assert vert_idx >= 0
        win.properties_panel.grid_orientation_combo.setCurrentIndex(vert_idx)
        assert grid.grid_spec.orientation == "vertical"

        # 3. Switch to Hex -> Orientation offers Flat-Top
        hex_idx = win.properties_panel.grid_type_combo.findData("hex")
        win.properties_panel.grid_type_combo.setCurrentIndex(hex_idx)
        flat_idx = win.properties_panel.grid_orientation_combo.findData("flat")
        assert flat_idx >= 0
        win.properties_panel.grid_orientation_combo.setCurrentIndex(flat_idx)
        assert grid.grid_spec.orientation == "flat"

        # 4. NewQuiltDialog & AddGridLayerDialog expose orientation & exact 60° too
        nq = NewQuiltDialog(initial_grid_type="hex")
        try:
            nq_flat = nq.orientation_combo.findData("flat")
            assert nq_flat >= 0
            nq.orientation_combo.setCurrentIndex(nq_flat)
            built = nq.build_document()
            assert isinstance(built.layers[0], GridLayer)
            assert built.layers[0].grid_spec.orientation == "flat"
        finally:
            nq.close()

        agd = AddGridLayerDialog()
        try:
            agd.grid_type_combo.setCurrentIndex(agd.grid_type_combo.findData("triangle"))
            agd.cell_width_spin.setValue(6.0)
            assert agd.exact_60_check.isChecked() is True
            assert agd.cell_height_spin.value() == pytest.approx(
                round(6.0 * math.sqrt(3.0) / 2.0, 2)
            )
            agd.orientation_combo.setCurrentIndex(agd.orientation_combo.findData("vertical"))
            _, spec = agd.build_name_and_spec()
            assert spec.orientation == "vertical"
        finally:
            agd.close()
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_quick_eyedropper_and_recolor_right_click_workflow(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        # Place two Solid Square blocks with two different fabrics
        assert win.palette.select_block_by_name("Solid Square")
        assert win.palette.select_fabric_by_name("Kona Indigo")
        win.set_tool(CanvasTool.PLACE_BLOCK)
        win.canvas.click_inch_point(6.0, 6.0)  # cell 0,0 -> Kona Indigo

        assert win.palette.select_fabric_by_name("Kona Ochre")
        win.set_tool(CanvasTool.PLACE_BLOCK)
        win.canvas.click_inch_point(18.0, 6.0)  # cell 1,0 -> Kona Ochre

        grid = win.document.layers[0]
        assert isinstance(grid, GridLayer)
        indigo_key = grid.cells["0,0"].slot_fabrics[1]
        ochre_key = grid.cells["1,0"].slot_fabrics[1]
        assert indigo_key != ochre_key

        # 1. In EYEDROPPER: Left-click cell 0,0 samples Indigo; Right-click cell 1,0 paints Indigo!
        win.set_tool(CanvasTool.EYEDROPPER)
        win.canvas.click_inch_point(6.0, 6.0, button=Qt.MouseButton.LeftButton)
        assert win.palette.selected_fabric() is not None
        assert win.palette.selected_fabric().name == "Kona Indigo"

        win.canvas.click_inch_point(18.0, 6.0, button=Qt.MouseButton.RightButton)
        assert resolve_patch_fabric(win.document, grid, "1,0", 0) == indigo_key

        # 2. Place Kona Sage at cell 0,1; in RECOLOR right-click samples, left-click paints
        assert win.palette.select_fabric_by_name("Kona Sage")
        win.set_tool(CanvasTool.PLACE_BLOCK)
        win.canvas.click_inch_point(6.0, 18.0)  # cell 0,1 -> Kona Sage
        sage_key = resolve_patch_fabric(win.document, grid, "0,1", 0)

        assert win.palette.select_fabric_by_name("Kona Indigo")
        win.set_tool(CanvasTool.RECOLOR)
        # Right-click cell 0,1 -> instant Eyedropper sample (Kona Sage)
        win.canvas.click_inch_point(6.0, 18.0, button=Qt.MouseButton.RightButton)
        assert win.palette.selected_fabric() is not None
        assert win.palette.selected_fabric().name == "Kona Sage"

        # Left-click cell 0,0 -> paints Kona Sage!
        win.canvas.click_inch_point(6.0, 6.0, button=Qt.MouseButton.LeftButton)
        assert resolve_patch_fabric(win.document, grid, "0,0", 0) == sage_key
    finally:
        win._is_modified = False
        win.close()
        repo.close()
