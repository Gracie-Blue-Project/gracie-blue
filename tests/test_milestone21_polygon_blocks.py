from __future__ import annotations

import math
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    BlockDesignerState,
    SymmetryMode,
    create_grid_geometry,
    extract_planar_faces,
    map_patch_to_cell,
    polygon_grid_lines,
    polygon_interior_point,
    polygon_signed_area,
    polygon_snap_points,
)
from gracie_blue.models import (
    BLOCK_GEOMETRY_ASPECT_RATIOS,
    Block,
    CellPlacement,
    Fabric,
    FloatingBlock,
    GridLayer,
    GridSpec,
    Patch,
    QuiltDocument,
    RectBounds,
    block_boundary_polygon,
)
from gracie_blue.operations import estimate_yardage
from gracie_blue.storage import (
    LibraryRepository,
    build_quilt_svg,
    builtin_starter_blocks,
    export_blocks_pack,
    import_blocks_pack,
    load_project,
    save_project,
)
from gracie_blue.ui.block_designer import BlockDesignerDialog
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.icons import render_block_icon
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_polygon_block_model_boundaries_aspect_and_recommended_sizes() -> None:
    expected_areas = {
        "square": 1.0,
        "hex": 0.75,
        "triangle": 0.5,
        "diamond": 0.5,
    }
    expected_badges = {
        "square": "1:1",
        "hex": "Hex",
        "triangle": "60° Tri",
        "diamond": "60° Dia",
    }

    for family, expected_area in expected_areas.items():
        poly = block_boundary_polygon(family)
        assert abs(polygon_signed_area(poly)) == pytest.approx(expected_area, abs=1e-6)
        blk = Block(
            name=f"Test {family}",
            geometry_family=family,
            grid_cols=2,
            grid_rows=2,
            suggested_size_in=8.0,
            min_size_in=4.0,
            patches=[Patch(0, list(poly), color_slot=1)],
        )
        assert blk.is_polygon_block is (family != "square")
        expected_aspect = BLOCK_GEOMETRY_ASPECT_RATIOS.get(family, 1.0)
        assert blk.aspect_ratio == pytest.approx(expected_aspect, rel=1e-6)
        assert blk.aspect_label() == expected_badges[family]

        sugg = blk.effective_suggested_size_in()
        assert sugg is not None
        assert sugg[0] == pytest.approx(8.0)
        if family != "square":
            assert sugg[1] == pytest.approx(round((8.0 / blk.aspect_ratio) * 4.0) / 4.0)

        (min_w, min_h), (rec_w, rec_h) = blk.recommended_rect_sizes_in()
        assert min_w >= 2.0 and min_h >= 2.0
        assert rec_w >= min_w and rec_h >= min_h
        if family != "square":
            # Height must honor true geometric aspect ratio (rounded to 1/4")
            assert rec_h == pytest.approx(round((rec_w / blk.aspect_ratio) * 4.0) / 4.0)


def test_polygon_drafting_engine_snap_grids_symmetry_and_rotations() -> None:
    for family, expected_area in (("hex", 0.75), ("triangle", 0.5), ("diamond", 0.5)):
        snaps = polygon_snap_points(family, subdivisions=2)
        assert len(snaps) >= 6
        lines = polygon_grid_lines(family, subdivisions=2)
        assert len(lines) >= 3
        faces = extract_planar_faces([], geometry_family=family)
        assert len(faces) == 1
        assert abs(polygon_signed_area(faces[0])) == pytest.approx(expected_area, abs=1e-5)

    # 6-fold rotational symmetry inside Hexagon splits into 6 equal radial wedges
    state = BlockDesignerState(grid_cols=2, grid_rows=2, geometry_family="hex")
    assert len(state.patches) == 1
    state.symmetry = SymmetryMode.ROTATE_6
    state.add_seam((0.5, 0.5), (0.5, 0.0))
    assert len(state.patches) == 6
    total_hex_area = sum(abs(polygon_signed_area(f.points)) for f in state.patches)
    assert total_hex_area == pytest.approx(0.75, abs=1e-4)

    # Undo restores single whole hexagon; Redo restores 6 wedges
    assert state.undo() is True
    assert len(state.patches) == 1
    assert state.redo() is True
    assert len(state.patches) == 6

    # Native 60° rotation preserves hexagon area and patch count
    state.rotate_block_90()
    assert len(state.patches) == 6
    assert sum(abs(polygon_signed_area(f.points)) for f in state.patches) == pytest.approx(
        0.75, abs=1e-4
    )

    # Switching geometry_family via set_geometry_family supports Undo/Redo
    state.set_geometry_family("triangle")
    assert state.geometry_family == "triangle"
    assert len(state.patches) == 1
    assert abs(polygon_signed_area(state.patches[0].points)) == pytest.approx(0.5, abs=1e-5)
    assert state.undo() is True
    assert state.geometry_family == "hex"
    assert len(state.patches) == 6

    # 3-fold symmetry on 60° Triangle from centroid to apex yields 3 equal sub-triangles
    tri_state = BlockDesignerState(grid_cols=2, grid_rows=2, geometry_family="triangle")
    tri_state.symmetry = SymmetryMode.ROTATE_3
    tri_state.add_seam((0.5, 2.0 / 3.0), (0.5, 0.0))
    assert len(tri_state.patches) == 3
    tri_area = sum(abs(polygon_signed_area(f.points)) for f in tri_state.patches)
    assert tri_area == pytest.approx(0.5, abs=1e-4)

    # 120° rotation on triangle preserves exact triangle area
    tri_state.rotate_block_90()
    assert len(tri_state.patches) == 3
    assert sum(abs(polygon_signed_area(f.points)) for f in tri_state.patches) == pytest.approx(
        0.5, abs=1e-4
    )

    # 6-way kaleidoscope (TRI_6) on triangle works cleanly
    tri_k = BlockDesignerState(grid_cols=2, grid_rows=2, geometry_family="triangle")
    tri_k.symmetry = SymmetryMode.TRI_6
    tri_k.add_seam((0.5, 2.0 / 3.0), (0.5, 0.0))
    assert len(tri_k.patches) >= 3
    assert sum(abs(polygon_signed_area(f.points)) for f in tri_k.patches) == pytest.approx(
        0.5, abs=1e-4
    )

    # 12-way kaleidoscope (HEX_12) on hexagon works cleanly
    hex_k = BlockDesignerState(grid_cols=2, grid_rows=2, geometry_family="hex")
    hex_k.symmetry = SymmetryMode.HEX_12
    hex_k.add_seam((0.5, 0.5), (0.5, 0.0))
    assert len(hex_k.patches) == 6
    built = hex_k.to_block(name="Custom Hex Star")
    assert built.geometry_family == "hex"
    assert len(built.patches) == 6


def test_vertex_exact_polygon_mapping_on_hex_triangle_diamond_and_modular() -> None:
    starters = {b.name: b for b in builtin_starter_blocks()}
    hex_blk = starters["Hexagon Star (Hex)"]
    tri_blk = starters["Kaleidoscope Wedge (60° Tri)"]
    dia_blk = starters["Tumbling Star (60° Dia)"]

    # 1. HexGrid: interior hex cell mapped with all 6 rotations (0..300° step 60°)
    hex_spec = GridSpec(grid_type="hex", cols=4, rows=4, cell_width_in=6.0, cell_height_in=6.0)
    hex_geom = create_grid_geometry(hex_spec)
    # Pick an interior unclipped hex cell
    hex_key = "1,1"
    hex_cell = hex_geom.cell_polygon(hex_key)
    cell_area = abs(polygon_signed_area(hex_cell))
    for rot in (0, 60, 120, 180, 240, 300):
        mapped_area = 0.0
        for p in hex_blk.patches:
            pts = map_patch_to_cell(
                p.points,
                hex_cell,
                rotation_deg=rot,
                geometry_family="hex",
            )
            mapped_area += abs(polygon_signed_area(pts))
        assert mapped_area == pytest.approx(cell_area, rel=1e-4)

    # 2. TriangleGrid: verify BOTH upright and inverted 3-vertex cells + 0/120/240° rotations
    tri_spec = GridSpec(
        grid_type="triangle", cols=6, rows=4, cell_width_in=6.0, cell_height_in=6.0
    )
    tri_geom = create_grid_geometry(tri_spec)
    def _is_upright_tri(pts: list[tuple[float, float]]) -> bool:
        if len(pts) != 3:
            return False
        cy = sum(y for _, y in pts) / 3.0
        return sum(1 for _, y in pts if y < cy) == 1

    upright_key = next(
        k for k in tri_geom.all_cell_keys() if _is_upright_tri(tri_geom.cell_polygon(k))
    )
    inverted_key = next(
        k
        for k in tri_geom.all_cell_keys()
        if len(tri_geom.cell_polygon(k)) == 3 and not _is_upright_tri(tri_geom.cell_polygon(k))
    )
    for key in (upright_key, inverted_key):
        tcell = tri_geom.cell_polygon(key)
        tarea = abs(polygon_signed_area(tcell))
        for rot in (0, 120, 240):
            mapped_area = sum(
                abs(
                    polygon_signed_area(
                        map_patch_to_cell(
                            p.points,
                            tcell,
                            rotation_deg=rot,
                            geometry_family="triangle",
                        )
                    )
                )
                for p in tri_blk.patches
            )
            assert mapped_area == pytest.approx(tarea, rel=1e-4)

    # 3. DiamondGrid: vertical 4-vertex diamond cell + 0/180° rotations
    dia_spec = GridSpec(
        grid_type="diamond", cols=4, rows=4, cell_width_in=6.0, cell_height_in=10.5
    )
    dia_geom = create_grid_geometry(dia_spec)
    dia_key = "1,1"
    dcell = dia_geom.cell_polygon(dia_key)
    darea = abs(polygon_signed_area(dcell))
    for rot in (0, 180):
        mapped_area = sum(
            abs(
                polygon_signed_area(
                    map_patch_to_cell(
                        p.points,
                        dcell,
                        rotation_deg=rot,
                        geometry_family="diamond",
                    )
                )
            )
            for p in dia_blk.patches
        )
        assert mapped_area == pytest.approx(darea, rel=1e-4)

    # 4. Modular FloatingBlock quad preserves exact polygon silhouette (area = 0.75 * W * H)
    fb = FloatingBlock(
        id="fb_hex",
        block_key="hex_star",
        x_in=2.0,
        y_in=2.0,
        width_in=8.0,
        height_in=9.25,
    )
    quad = fb.cell_polygon()
    mapped_mod_area = sum(
        abs(
            polygon_signed_area(
                map_patch_to_cell(p.points, quad, rotation_deg=60, geometry_family="hex")
            )
        )
        for p in hex_blk.patches
    )
    assert mapped_mod_area == pytest.approx(0.75 * 8.0 * 9.25, rel=1e-3)


def test_polygon_blocks_persistence_pack_yardage_and_svg_export(tmp_path: Path) -> None:
    starters = {b.name: b for b in builtin_starter_blocks()}
    hex_blk = starters["Hexagon Star (Hex)"]
    tri_blk = starters["Kaleidoscope Wedge (60° Tri)"]
    dia_blk = starters["Tumbling Star (60° Dia)"]

    # .gracieblock export/import preserves geometry_family and patches
    pack_path = tmp_path / "polygon_blocks.gracieblock"
    export_blocks_pack([hex_blk, tri_blk, dia_blk], pack_path)
    imported = import_blocks_pack(pack_path)
    assert [b.geometry_family for b in imported] == ["hex", "triangle", "diamond"]
    assert [len(b.patches) for b in imported] == [12, 4, 4]

    # Full quilt save/load + yardage + SVG export on HexGrid
    hex_copy = Block(
        name=hex_blk.name,
        geometry_family=hex_blk.geometry_family,
        grid_cols=hex_blk.grid_cols,
        grid_rows=hex_blk.grid_rows,
        suggested_size_in=hex_blk.suggested_size_in,
        suggested_height_in=hex_blk.suggested_height_in,
        min_size_in=hex_blk.min_size_in,
        min_height_in=hex_blk.min_height_in,
        patches=list(hex_blk.patches),
    )
    spec = GridSpec(grid_type="hex", cols=3, rows=3, cell_width_in=6.0, cell_height_in=6.0)
    geom = create_grid_geometry(spec, canvas_bounds=RectBounds(0.0, 0.0, 24.0, 24.0))
    keys = geom.all_cell_keys()

    doc = QuiltDocument(
        name="Hexagon Star Quilt",
        width_in=24.0,
        height_in=24.0,
        fabrics={
            "f1": Fabric(name="Indigo", color_hex="#2B4C7E"),
            "f2": Fabric(name="Snow", color_hex="#F7F7F4"),
            "f3": Fabric(name="Ochre", color_hex="#C88A2B"),
        },
        blocks={"hex_star": hex_copy},
        layers=[
            GridLayer(
                id="grid_hex",
                name="Hex Stars",
                grid_spec=spec,
                cells={
                    k: CellPlacement(
                        block_key="hex_star",
                        rotation_deg=60,
                        slot_fabrics={1: "f1", 2: "f2", 3: "f3"},
                    )
                    for k in keys
                },
            )
        ],
    )
    out = tmp_path / "hex_star.gracie"
    save_project(doc, out)
    loaded = load_project(out)
    assert loaded == doc

    report = estimate_yardage(loaded)
    assert report.total_piece_count >= len(keys) * 6
    svg = build_quilt_svg(loaded)
    assert svg.count("<polygon") >= len(keys) * 6


def test_ui_block_designer_palette_icons_and_polygon_grid_placement(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        # 1. Palette filter for Polygon (Hex / 60°) and Rectangular Blocks
        pal = win.palette
        poly_idx = pal.block_filter_combo.findData("polygon")
        assert poly_idx >= 0
        pal.block_filter_combo.setCurrentIndex(poly_idx)
        poly_names = {
            pal.block_list.item(i).data(0x0100).name for i in range(pal.block_list.count())
        }
        assert poly_names == {
            "Hexagon Star (Hex)",
            "Kaleidoscope Wedge (60° Tri)",
            "Tumbling Star (60° Dia)",
        }

        rect_idx = pal.block_filter_combo.findData("rectangular")
        assert rect_idx >= 0
        pal.block_filter_combo.setCurrentIndex(rect_idx)
        assert pal.block_list.count() == 3

        pal.block_filter_combo.setCurrentIndex(pal.block_filter_combo.findData("all"))
        assert pal.block_list.count() == 22

        # 2. True-shape polygon block thumbnails render cleanly
        for blk_name in (
            "Hexagon Star (Hex)",
            "Kaleidoscope Wedge (60° Tri)",
            "Tumbling Star (60° Dia)",
        ):
            blk = repo.get_block_by_name(blk_name)
            assert blk is not None
            icon = render_block_icon(blk, size=48)
            assert not icon.isNull()
            assert not icon.pixmap(48, 48).isNull()

        # 3. BlockDesignerDialog supports opening & switching polygon shapes
        hex_blk = repo.get_block_by_name("Hexagon Star (Hex)")
        assert hex_blk is not None
        dlg = BlockDesignerDialog(
            initial_block=hex_blk,
            library_blocks=repo.list_blocks(),
            fabrics=repo.list_fabrics(),
        )
        try:
            assert dlg.shape_combo.currentData() == "hex"
            assert dlg.state.geometry_family == "hex"
            # Switch shape to 60° Triangle and confirm symmetry options update
            tri_shape_idx = dlg.shape_combo.findData("triangle")
            assert tri_shape_idx >= 0
            dlg.shape_combo.setCurrentIndex(tri_shape_idx)
            assert dlg.state.geometry_family == "triangle"
            assert dlg.symmetry_combo.findData(SymmetryMode.ROTATE_3) >= 0
            assert dlg.symmetry_combo.findData(SymmetryMode.TRI_6) >= 0
            built_tri = dlg.build_block()
            assert built_tri.geometry_family == "triangle"
            assert math.isclose(
                sum(abs(polygon_signed_area(p.points)) for p in built_tri.patches),
                0.5,
                abs_tol=1e-4,
            )
        finally:
            dlg.close()

        # 4. Seamless HexGrid pieced placement + 60° rotation + Solid fallback
        hex_grid_idx = win.properties_panel.grid_type_combo.findData("hex")
        assert hex_grid_idx >= 0
        win.properties_panel.grid_type_combo.setCurrentIndex(hex_grid_idx)
        # Default HST is square -> fabric-first mode stays active
        assert win.tool_options.fabric_grid_mode is True

        # Selecting Hexagon Star (Hex) seamlessly enables pieced polygon placement
        assert pal.select_block_by_name("Hexagon Star (Hex)") is True
        assert win.tool_options.fabric_grid_mode is False
        win.set_tool(CanvasTool.PLACE_BLOCK)

        layer = win.canvas.active_grid_layer()
        assert isinstance(layer, GridLayer)
        geom = create_grid_geometry(
            layer.grid_spec,
            canvas_bounds=RectBounds(0.0, 0.0, win.document.width_in, win.document.height_in),
        )
        target_key = "1,1" if "1,1" in geom.all_cell_keys() else geom.all_cell_keys()[0]
        pt = polygon_interior_point(geom.cell_polygon(target_key))
        win.canvas.click_inch_point(*pt)

        assert target_key in layer.cells
        placed = layer.cells[target_key]
        assert win.document.blocks[placed.block_key].geometry_family == "hex"
        assert placed.rotation_deg == 0
        assert len(win.canvas.patch_items()) == 12

        # Rotate tool advances Hexagon Star by 60°
        win.set_tool(CanvasTool.ROTATE)
        win.canvas.click_inch_point(*pt)
        assert layer.cells[target_key].rotation_deg == 60

        # Fill Empty Cells fills remaining hex cells with pieced Hexagon Star blocks
        filled = win.fill_empty_cells_on_active_layer()
        assert filled > 0
        assert len(layer.cells) == len(geom.all_cell_keys())

        # Switching back to Solid Square restores fabric-first mode
        assert pal.select_block_by_name("Solid Square") is True
        assert win.tool_options.fabric_grid_mode is True

        # 5. TriangleGrid + Kaleidoscope Wedge (60° Tri) -> 120° native rotation
        tri_grid_idx = win.properties_panel.grid_type_combo.findData("triangle")
        win.properties_panel.grid_type_combo.setCurrentIndex(tri_grid_idx)
        assert pal.select_block_by_name("Kaleidoscope Wedge (60° Tri)") is True
        assert win.tool_options.fabric_grid_mode is False
        win.set_tool(CanvasTool.PLACE_BLOCK)

        tlayer = win.canvas.active_grid_layer()
        assert isinstance(tlayer, GridLayer)
        tgeom = create_grid_geometry(
            tlayer.grid_spec,
            canvas_bounds=RectBounds(0.0, 0.0, win.document.width_in, win.document.height_in),
        )
        tkey = next(k for k in tgeom.all_cell_keys() if len(tgeom.cell_polygon(k)) == 3)
        tpt = polygon_interior_point(tgeom.cell_polygon(tkey))
        win.canvas.click_inch_point(*tpt)
        assert tkey in tlayer.cells
        win.set_tool(CanvasTool.ROTATE)
        win.canvas.click_inch_point(*tpt)
        assert tlayer.cells[tkey].rotation_deg == 120

        # 6. DiamondGrid + Tumbling Star (60° Dia) -> 180° native rotation
        dia_grid_idx = win.properties_panel.grid_type_combo.findData("diamond")
        win.properties_panel.grid_type_combo.setCurrentIndex(dia_grid_idx)
        assert pal.select_block_by_name("Tumbling Star (60° Dia)") is True
        assert win.tool_options.fabric_grid_mode is False
        win.set_tool(CanvasTool.PLACE_BLOCK)

        dlayer = win.canvas.active_grid_layer()
        assert isinstance(dlayer, GridLayer)
        dgeom = create_grid_geometry(
            dlayer.grid_spec,
            canvas_bounds=RectBounds(0.0, 0.0, win.document.width_in, win.document.height_in),
        )
        dkey = next(k for k in dgeom.all_cell_keys() if len(dgeom.cell_polygon(k)) == 4)
        dpt = polygon_interior_point(dgeom.cell_polygon(dkey))
        win.canvas.click_inch_point(*dpt)
        assert dkey in dlayer.cells
        win.set_tool(CanvasTool.ROTATE)
        win.canvas.click_inch_point(*dpt)
        assert dlayer.cells[dkey].rotation_deg == 180
    finally:
        win._is_modified = False
        win.close()
        repo.close()
