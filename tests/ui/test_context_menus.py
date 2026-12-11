from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication

from gracie_blue.models import Block, FreeformPolygon, GridLayer, GridSpec, Patch
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.main_window import MainWindow


def _action_texts(menu: object) -> list[str]:
    return [a.text() for a in menu.actions() if not a.isSeparator()]  # type: ignore[attr-defined]


def test_blocks_palette_and_layers_panel_context_menus(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    repo = LibraryRepository(db_path=tmp_path / "ctx_lib.db")
    win = MainWindow(library_repo=repo)
    try:
        # 1. Blocks palette context menu: built-in vs custom block
        builtin_blk = win.palette.selected_block()
        assert builtin_blk is not None and builtin_blk.is_builtin
        builtin_menu = win.palette.build_block_context_menu(builtin_blk)
        b_texts = _action_texts(builtin_menu)
        assert "Place / Select Block" in b_texts
        assert "Fill Quilt / Empty Cells with Block" in b_texts
        assert "Customize Copy in Block Designer…" in b_texts
        assert "Export Block (.gracieblock)…" in b_texts
        assert "Delete Custom Block" not in b_texts

        # Trigger "Fill Quilt / Empty Cells with Block" from context menu
        fill_act = next(
            a for a in builtin_menu.actions() if a.text() == "Fill Quilt / Empty Cells with Block"
        )
        fill_act.trigger()
        app.processEvents()
        grid = win.canvas.active_grid_layer()
        assert isinstance(grid, GridLayer) and len(grid.cells) == 16

        # Custom block includes "Edit in Block Designer…" and "Delete Custom Block"
        custom = win.save_block_to_library(
            Block(
                name="My Context Block",
                patches=[Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=1)],
            )
        )
        custom_menu = win.palette.build_block_context_menu(custom)
        c_texts = _action_texts(custom_menu)
        assert "Edit in Block Designer…" in c_texts
        assert "Delete Custom Block" in c_texts

        # 2. Layers panel context menu on Square Grid layer
        layer_menu = win.layers_panel.build_layer_context_menu(grid.id)
        assert layer_menu is not None
        l_texts = _action_texts(layer_menu)
        assert "Rename Layer…" in l_texts
        assert "Hide Layer" in l_texts
        assert "Lock Layer" in l_texts
        assert "Change Grid Line Color…" in l_texts
        assert "Convert Square Grid to Modular Layout" in l_texts
        del_act = next(a for a in layer_menu.actions() if a.text() == "Delete Layer")
        assert not del_act.isEnabled()  # Last remaining layer cannot be deleted

        # Triggering Convert Square Grid to Modular Layout converts the layer cleanly
        conv_act = next(
            a for a in layer_menu.actions() if a.text() == "Convert Square Grid to Modular Layout"
        )
        conv_act.trigger()
        app.processEvents()
        assert grid.grid_spec.grid_type == "modular"
        assert len(grid.modular_blocks) == 16
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_canvas_select_mode_context_menus(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    repo = LibraryRepository(db_path=tmp_path / "ctx_canvas.db")
    win = MainWindow(library_repo=repo)
    try:
        win.set_tool(CanvasTool.SELECT_CELLS)

        # 1. Fixed Grid cell (occupied)
        win.fill_empty_cells_on_active_layer()
        sq_layer = win.canvas.active_grid_layer()
        assert sq_layer is not None
        win.canvas.set_selected_cells(["0,0"])
        cell_menu = win.build_canvas_context_menu(
            {
                "kind": "grid_cell",
                "layer_id": sq_layer.id,
                "cell_key": "0,0",
                "patch_index": 0,
                "x_in": 6.0,
                "y_in": 6.0,
            }
        )
        cell_texts = _action_texts(cell_menu)
        assert "Rotate 90° CW" in cell_texts
        assert "Copy Selected Cells (Ctrl+C)" in cell_texts
        assert "Save Selection as Block…" in cell_texts
        assert "Fussy Cut This Patch…" in cell_texts
        assert "Clear Cell" in cell_texts

        # 2. Modular layer: single block, multi-selection, and empty region fill
        mod = win.add_custom_grid_layer(
            "Modular",
            GridSpec(grid_type="modular", cols=4, rows=4, cell_width_in=12.0, cell_height_in=12.0),
        )
        fb1 = win.place_modular_block(6.0, 6.0, width_in=12.0, height_in=12.0)
        fb2 = win.place_modular_block(18.0, 6.0, width_in=12.0, height_in=12.0)
        assert fb1 is not None and fb2 is not None

        win.canvas.set_selected_freeform_item(mod.id, "block", fb1.id)
        mod_single = win.build_canvas_context_menu(
            {
                "kind": "block",
                "layer_id": mod.id,
                "item_id": fb1.id,
                "patch_index": 0,
                "x_in": 6.0,
                "y_in": 6.0,
            }
        )
        ms_texts = _action_texts(mod_single)
        assert "Copy (Ctrl+C)" in ms_texts
        assert "Duplicate (Ctrl+D)" in ms_texts
        assert "Rotate 90° CW" in ms_texts
        assert "Fill Horizontally (Row Run)" in ms_texts
        assert "Fill Vertically (Column Run)" in ms_texts
        assert "Fussy Cut This Patch…" in ms_texts

        # Trigger Rotate 90° CW from context menu
        rot_act = next(a for a in mod_single.actions() if a.text() == "Rotate 90° CW")
        rot_act.trigger()
        app.processEvents()
        assert mod.get_modular_block(fb1.id).rotation_deg == 90.0

        # Multi-selected Modular blocks show Align & Distribute + multi-delete
        win.canvas.set_selected_freeform_items(
            [(mod.id, "block", fb1.id), (mod.id, "block", fb2.id)]
        )
        mod_multi = win.build_canvas_context_menu(
            {"kind": "block", "layer_id": mod.id, "item_id": fb2.id, "x_in": 18.0, "y_in": 6.0}
        )
        mm_texts = _action_texts(mod_multi)
        assert "Align && Distribute" in mm_texts
        assert "Delete (2 Blocks)" in mm_texts

        # Empty Modular canvas menu has Fill Empty Region Here + Fit Quilt in View
        empty_mod = win.build_canvas_context_menu(
            {"kind": "empty", "layer_id": mod.id, "x_in": 36.0, "y_in": 36.0}
        )
        em_texts = _action_texts(empty_mod)
        assert "Fill Empty Region Here" in em_texts
        assert "Fill Quilt with Block…" in em_texts
        assert "Fit Quilt in View" in em_texts

        # 3. Freeform Appliqué polygon context menu
        ff = win.add_freeform_layer("Appliqué")
        poly = FreeformPolygon(
            id="poly_1",
            name="Petal",
            points=[(-3.0, 0.0), (0.0, -3.0), (3.0, 0.0), (0.0, 3.0)],
            x_in=12.0,
            y_in=12.0,
        )
        ff.polygons.append(poly)
        win.canvas.rebuild_scene()
        win.canvas.set_selected_freeform_item(ff.id, "polygon", poly.id)
        ff_menu = win.build_canvas_context_menu(
            {"kind": "polygon", "layer_id": ff.id, "item_id": poly.id, "x_in": 12.0, "y_in": 12.0}
        )
        ff_texts = _action_texts(ff_menu)
        assert "Edit Points" in ff_texts
        assert "Duplicate (Ctrl+D)" in ff_texts
        assert "Bring Forward" in ff_texts
        assert "Center on Quilt" in ff_texts
        assert "Fussy Cut Fabric…" in ff_texts
    finally:
        win._is_modified = False
        win.close()
        repo.close()
