from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    CellPlacement,
    Fabric,
    FloatingBlock,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    QuiltDocument,
    RectBounds,
)
from gracie_blue.operations import (
    align_canvas_items,
    convert_square_grid_to_modular,
    copy_canvas_items,
    distribute_canvas_items,
    fill_modular_empty_region,
    fill_modular_quilt,
    fill_modular_run,
    paste_canvas_items,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.storage.starter_catalog import builtin_starter_blocks
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.studio_dialogs import StartScreenDialog


def _make_modular_doc() -> tuple[QuiltDocument, GridLayer]:
    geese = next(b for b in builtin_starter_blocks() if b.name == "Flying Geese (2:1)")
    star = next(b for b in builtin_starter_blocks() if b.name == "Sawtooth Star")
    geese.is_builtin = False
    star.is_builtin = False
    layer = GridLayer(
        id="mod",
        name="Modular Quilt",
        grid_spec=GridSpec(
            grid_type="modular", cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0
        ),
    )
    doc = QuiltDocument(
        name="Modular Test",
        width_in=24.0,
        height_in=24.0,
        fabrics={
            "f1": Fabric(name="Indigo", color_hex="#2B4C7E"),
            "f2": Fabric(name="Snow", color_hex="#F7F7F4"),
        },
        blocks={"geese": geese, "star": star},
        layers=[layer],
    )
    return doc, layer


def test_modular_fill_quilt_uniform_brick_and_skip_occupied() -> None:
    doc, layer = _make_modular_doc()

    # Place a 12"x12" focal star in the top-left corner, then fill remaining quilt with 8"x4" geese
    focal = FloatingBlock(
        id="mblk_1",
        block_key="star",
        name="Sawtooth Star",
        x_in=6.0,
        y_in=6.0,
        width_in=12.0,
        height_in=12.0,
        slot_fabrics={1: "f1", 2: "f2"},
    )
    layer.modular_blocks.append(focal)

    added = fill_modular_quilt(
        doc,
        layer,
        "geese",
        {1: "f1", 2: "f2"},
        width_in=8.0,
        height_in=4.0,
        skip_occupied=True,
    )
    # 24x24 fits 3x6 = 18 blocks of 8x4; top-left 12x12 blocks 2 cols x 3 rows = 6 spots -> 12 added
    assert len(added) == 12
    assert len(layer.modular_blocks) == 13

    # Brick half-drop on fresh modular layer shifts odd rows by +4" (so odd rows fit 2 tiles of 8")
    doc2, layer2 = _make_modular_doc()
    brick_added = fill_modular_quilt(
        doc2,
        layer2,
        "geese",
        {1: "f1", 2: "f2"},
        width_in=8.0,
        height_in=4.0,
        brick_offset=True,
        alternating_rotate=True,
    )
    # 3 even rows * 3 + 3 odd rows * 2 = 15 tiles
    assert len(brick_added) == 15
    assert any(b.rotation_deg == 180.0 for b in brick_added)


def test_modular_fill_horizontal_vertical_runs_and_empty_region() -> None:
    doc, layer = _make_modular_doc()

    # Anchor a single 8"x4" Flying Geese at x=4, y=10 -> horizontal run adds 2 more (x=12, x=20)
    seed = FloatingBlock(
        id="mblk_1",
        block_key="geese",
        name="Flying Geese (2:1)",
        x_in=4.0,
        y_in=10.0,
        width_in=8.0,
        height_in=4.0,
        slot_fabrics={1: "f1", 2: "f2"},
    )
    layer.modular_blocks.append(seed)
    row_added = fill_modular_run(
        doc,
        layer,
        "horizontal",
        "geese",
        {1: "f1", 2: "f2"},
        anchor_x_in=seed.x_in,
        anchor_y_in=seed.y_in,
        width_in=8.0,
        height_in=4.0,
    )
    assert len(row_added) == 2
    assert sorted(b.x_in for b in layer.modular_blocks) == pytest.approx([4.0, 12.0, 20.0])

    # Vertical run in fresh quilt from y=12 with 6"x6" blocks adds 3 more -> 4 total along column
    doc2, layer2 = _make_modular_doc()
    col_added = fill_modular_run(
        doc2,
        layer2,
        "vertical",
        "star",
        {1: "f1", 2: "f2"},
        anchor_x_in=3.0,
        anchor_y_in=9.0,
        width_in=6.0,
        height_in=6.0,
    )
    assert len(col_added) == 4
    assert sorted(b.y_in for b in col_added) == pytest.approx([3.0, 9.0, 15.0, 21.0])

    # Empty region fill below the horizontal band (y=12..24, x=0..24) with 12"x12" stars adds 2
    region_added = fill_modular_empty_region(
        doc,
        layer,
        10.0,
        18.0,
        "star",
        {1: "f1", 2: "f2"},
        width_in=12.0,
        height_in=12.0,
    )
    assert len(region_added) == 2


def test_copy_paste_align_distribute_and_square_to_modular_conversion() -> None:
    doc, layer = _make_modular_doc()
    b1 = FloatingBlock(id="m1", block_key="star", x_in=3.0, y_in=3.0, width_in=6.0, height_in=6.0)
    b2 = FloatingBlock(id="m2", block_key="star", x_in=11.0, y_in=5.0, width_in=6.0, height_in=6.0)
    b3 = FloatingBlock(id="m3", block_key="star", x_in=21.0, y_in=4.0, width_in=6.0, height_in=6.0)
    layer.modular_blocks.extend([b1, b2, b3])

    # Align top edges -> all 3 centers at y = 3.0
    sel_all = [("block", "m1"), ("block", "m2"), ("block", "m3")]
    assert align_canvas_items(layer, sel_all, "top") == 2
    assert [b.y_in for b in layer.modular_blocks] == pytest.approx([3.0, 3.0, 3.0])

    # Distribute horizontally between x=3 (left=0) and x=21 (right=24) -> middle center at x=12.0
    assert distribute_canvas_items(
        layer, [("block", "m1"), ("block", "m2"), ("block", "m3")], "horizontal"
    ) == 1
    assert b2.x_in == pytest.approx(12.0)

    # Copy cluster (b1) and paste seam-flush -> marches to x=9.0, then x=15.0
    clip = copy_canvas_items(doc, layer, [("block", "m1")])
    assert clip is not None and clip.item_count == 1
    pasted1 = paste_canvas_items(doc, layer, clip, snap_flush=True)
    assert len(pasted1) == 1
    pb1 = layer.get_modular_block(pasted1[0][1])
    assert (pb1.x_in, pb1.y_in) == pytest.approx((9.0, 3.0))

    # Freeform polygon copy & paste
    ff = FreeformLayer(id="ff", name="Appliqué")
    poly = FreeformPolygon(
        id="poly_1",
        name="Diamond",
        points=[(-3.0, 0.0), (0.0, -3.0), (3.0, 0.0), (0.0, 3.0)],
        x_in=4.0,
        y_in=4.0,
        fabric_id="f1",
    )
    ff.polygons.append(poly)
    doc.layers.append(ff)
    ff_clip = copy_canvas_items(doc, ff, [("polygon", poly.id)])
    assert ff_clip is not None
    pasted_ff = paste_canvas_items(doc, ff, ff_clip, snap_flush=True)
    assert len(pasted_ff) == 1
    assert len(ff.polygons) == 2

    # Convert SquareGrid -> Modular preserves blocks & rotations
    sq_layer = GridLayer(
        id="sq",
        name="Square Grid",
        grid_spec=GridSpec(
            grid_type="square",
            cols=2,
            rows=2,
            cell_width_in=12.0,
            cell_height_in=12.0,
            fit_to_canvas=False,
        ),
        cells={
            "0,0": CellPlacement(block_key="star", rotation_deg=90, slot_fabrics={1: "f1"}),
            "1,1": CellPlacement(
                block_key="geese", rotation_deg=180, flip_h=True, slot_fabrics={1: "f2"}
            ),
        },
    )
    doc.layers.append(sq_layer)
    converted = convert_square_grid_to_modular(doc, sq_layer)
    assert converted == 2
    assert sq_layer.grid_spec.grid_type == "modular"
    assert len(sq_layer.cells) == 0
    assert len(sq_layer.modular_blocks) == 2
    assert {b.rotation_deg for b in sq_layer.modular_blocks} == {90.0, 180.0}


def test_ui_modular_fills_multi_select_copy_paste_convert_and_start_screen(
    tmp_path: Path,
) -> None:
    app = QApplication.instance() or QApplication([])
    repo = LibraryRepository(db_path=tmp_path / "m20.db")
    win = MainWindow(library_repo=repo)
    try:
        # StartScreenDialog promotes Modular / Multi-Size Blocks first
        start = StartScreenDialog(parent=win)
        assert start.grid_type_combo.currentData() == "modular"
        start.close()

        # Place 2 blocks on default SquareGrid, then convert to Modular (and test Undo!)
        win.fill_empty_cells_on_active_layer()
        sq_layer = win.canvas.active_grid_layer()
        assert sq_layer is not None and len(sq_layer.cells) == 16
        converted = win.convert_active_grid_to_modular()
        assert converted == 16
        assert sq_layer.grid_spec.grid_type == "modular"
        assert len(sq_layer.modular_blocks) == 16

        # Undo restores SquareGrid cleanly
        win.undo()
        sq_restored = win.canvas.active_grid_layer()
        assert sq_restored is not None
        assert sq_restored.grid_spec.grid_type == "square"
        assert len(sq_restored.cells) == 16

        # Fresh Modular layer: fill row + marquee select + Copy/Paste + Align + Duplicate
        mod = win.add_custom_grid_layer(
            "Studio Modular",
            GridSpec(grid_type="modular", cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0),
        )
        app.processEvents()
        win.set_tool(CanvasTool.PLACE_BLOCK)
        assert not win.tool_options.modular_fill_button.isHidden()

        # Select Flying Geese (2:1) -> 8"x4", then run Fill Horizontally -> 6 blocks across 48"
        for i in range(win.palette.block_list.count()):
            if win.palette.block_list.item(i).text() == "Flying Geese (2:1)":
                win.palette.block_list.setCurrentRow(i)
                break
        app.processEvents()
        row_count = win.modular_fill_run("horizontal")
        assert row_count == 6
        assert len(mod.modular_blocks) == 6

        # Marquee select first 3 blocks in Select / Move tool
        win.set_tool(CanvasTool.SELECT_CELLS)
        selected = win.canvas.select_items_in_rect(RectBounds(0.0, 0.0, 22.0, 6.0))
        assert len(selected) == 3
        assert not win.tool_options.align_items_button.isHidden()
        assert win.tool_options.copy_selection_button.isEnabled()

        # Unified Ctrl+C / Ctrl+V copies & pastes the 3-block cluster!
        assert win.copy_selected_cells() is True
        pasted_ids = win.paste_cells()
        assert len(pasted_ids) == 3
        assert len(mod.modular_blocks) == 9

        # Duplicate selected cluster (Ctrl+D) adds 3 more
        win._on_duplicate_selected_freeform()
        assert len(mod.modular_blocks) == 12

        # Delete selected cluster removes those 3 in one step
        win._on_delete_selected_freeform()
        assert len(mod.modular_blocks) == 9
    finally:
        win._is_modified = False
        win.close()
        repo.close()
