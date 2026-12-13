from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    cell_placement_polygon,
    smart_scale_rect,
    snap_rotation_angle,
)
from gracie_blue.models import (
    BorderLayer,
    BorderWidths,
    CellPlacement,
    FPPLayer,
    FPPPattern,
    FPPPiece,
    FPPSection,
    FreeformLayer,
    GridLayer,
    GridSpec,
)
from gracie_blue.storage import (
    LibraryRepository,
    load_project,
    save_project,
)
from gracie_blue.ui import (
    CanvasTool,
    MainWindow,
)


@pytest.fixture
def window(qapp: QApplication) -> Iterator[MainWindow]:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def _make_custom_fpp(name: str = "Rect Goose", w_in: float = 6.0, h_in: float = 8.0) -> FPPPattern:
    sec = FPPSection(
        id="sec_a",
        label="A",
        width_in=w_in,
        height_in=h_in,
        pieces=[
            FPPPiece(
                piece_number=1,
                points=[(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)],
                color_slot=1,
            ),
            FPPPiece(
                piece_number=2,
                points=[(0.0, 0.0), (0.5, 1.0), (0.0, 1.0)],
                color_slot=2,
            ),
            FPPPiece(
                piece_number=3,
                points=[(1.0, 0.0), (1.0, 1.0), (0.5, 1.0)],
                color_slot=2,
            ),
        ],
    )
    return FPPPattern(
        name=name,
        sections=[sec],
        width_in=w_in,
        height_in=h_in,
        is_builtin=False,
    )


# ======================================================================
# 1. FPP Blocks Use Suggested Dimensions by Default + Overrides in Grids
# ======================================================================


def test_fpp_blocks_use_suggested_size_by_default_and_allow_override(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    saved_pat = window._save_fpp_pattern_to_library(_make_custom_fpp("Rect Goose", 6.0, 8.0))
    window._refresh_palette()
    window.palette.upper_tabs.setCurrentIndex(1)
    assert window.palette.select_fpp_pattern_by_name(saved_pat.name)

    # Tool Options shows suggested FPP dimensions checked by default
    opts = window.tool_options
    assert opts.fpp_use_suggested_size() is True
    assert opts.fpp_placement_override_size_in() == (6.0, 8.0)
    assert opts.place_fpp_use_suggested_check.isChecked()

    # Place on default 12"x12" square grid -> preserves 6" x 8" suggested dimensions!
    grid = window.canvas.active_grid_layer()
    assert isinstance(grid, GridLayer)
    window.canvas.click_inch_point(6.0, 6.0)  # cell 0,0
    pl_00 = grid.cells["0,0"]
    assert pl_00.custom_width_in == pytest.approx(6.0)
    assert pl_00.custom_height_in == pytest.approx(8.0)
    assert pl_00.effective_size_in(12.0, 12.0) == (6.0, 8.0)

    # Override size when placing into cell (1, 0)
    opts.place_fpp_w_spin.setValue(9.0)
    opts.place_fpp_h_spin.setValue(10.0)
    assert opts.fpp_use_suggested_size() is False
    window.canvas.click_inch_point(18.0, 6.0)  # cell 1,0
    pl_10 = grid.cells["1,0"]
    assert pl_10.custom_width_in == pytest.approx(9.0)
    assert pl_10.custom_height_in == pytest.approx(10.0)

    # Override to Fit Cell when placing into cell (0, 1)
    opts.place_fpp_fit_cell_btn.click()
    assert opts.fpp_fit_cell_mode() is True
    window.canvas.click_inch_point(6.0, 18.0)  # cell 0,1
    pl_01 = grid.cells["0,1"]
    assert pl_01.custom_width_in is None
    assert pl_01.custom_height_in is None
    assert pl_01.effective_size_in(12.0, 12.0) == (12.0, 12.0)

    # Re-enable suggested, switch to Modular Grid -> defaults to 6" x 8"
    opts.place_fpp_use_suggested_check.setChecked(True)
    mod_layer = GridLayer(
        id="mod_sugg",
        name="Modular FPP",
        grid_spec=GridSpec(
            grid_type="modular",
            cols=1,
            rows=1,
            cell_width_in=48.0,
            cell_height_in=48.0,
        ),
    )
    window._document.add_layer(mod_layer)
    window.select_active_layer("mod_sugg")
    assert opts.modular_block_size_in() == (6.0, 8.0)
    mod_fb = window.place_modular_block(12.0, 12.0)
    assert mod_fb is not None
    assert mod_fb.width_in == pytest.approx(6.0)
    assert mod_fb.height_in == pytest.approx(8.0)

    # Freeform Floating Block defaults to suggested dimensions too
    window.add_freeform_layer("FF FPP")
    ff_fb = window.place_floating_block(24.0, 24.0)
    assert ff_fb is not None
    assert ff_fb.width_in == pytest.approx(6.0)
    assert ff_fb.height_in == pytest.approx(8.0)

    # Round-trip save/load preserves CellPlacement custom dimensions
    gracie_path = tmp_path / "fpp_sugg.gracie"
    save_project(window.document, gracie_path)
    loaded = load_project(gracie_path)
    loaded_grid = loaded.get_layer(grid.id)
    assert isinstance(loaded_grid, GridLayer)
    assert loaded_grid.cells["0,0"].custom_width_in == pytest.approx(6.0)
    assert loaded_grid.cells["0,0"].custom_height_in == pytest.approx(8.0)
    assert loaded_grid.cells["1,0"].custom_width_in == pytest.approx(9.0)
    assert loaded_grid.cells["1,0"].custom_height_in == pytest.approx(10.0)


# ======================================================================
# 2. Duplicate Layer
# ======================================================================


def test_duplicate_layer_deep_copy_insertion_naming_and_undo(window: MainWindow) -> None:
    # Populate base grid layer + add Border, Freeform, and FPP layers
    assert window.palette.select_block_by_name("Nine-Patch")
    window.canvas.click_inch_point(6.0, 6.0)
    base_grid = window.canvas.active_grid_layer()
    assert isinstance(base_grid, GridLayer)

    dup_grid = window.duplicate_layer(base_grid.id)
    assert isinstance(dup_grid, GridLayer)
    assert dup_grid.id != base_grid.id
    assert dup_grid.name == f"{base_grid.name} Copy"
    assert window.document.layers.index(dup_grid) == window.document.layers.index(base_grid) + 1
    assert "0,0" in dup_grid.cells
    # Mutating duplicate does not mutate original
    dup_grid.cells.pop("0,0")
    assert "0,0" in base_grid.cells

    # Second duplicate produces "Copy 2"
    dup_grid_2 = window.duplicate_layer(base_grid.id)
    assert dup_grid_2 is not None
    assert dup_grid_2.name == f"{base_grid.name} Copy 2"

    # Undo removes duplicate layer cleanly
    assert window.undo()
    assert all(lyr.id != dup_grid_2.id for lyr in window.document.layers)

    # Border, Freeform, and FPP layers also duplicate cleanly via panel & action
    border = window.add_border_layer(
        name="Frame Border",
        widths_in=BorderWidths.uniform(2.0),
        corner_style="butt",
        fill_mode="solid",
    )
    ff = window.add_freeform_layer("Applique")
    fpp_pat = _make_custom_fpp("FPP Layer Copy Test", 8.0, 8.0)
    fpp_lyr = FPPLayer(id="fpp_1", name="FPP Sheet", sections=fpp_pat.sections)
    window.document.add_layer(fpp_lyr)
    window._refresh_layers_panel()

    window.select_active_layer(border.id)
    window.action_duplicate_layer.trigger()
    assert any(
        isinstance(lyr, BorderLayer) and lyr.name == "Frame Border Copy"
        for lyr in window.document.layers
    )

    window.layers_panel.layer_duplicated.emit(ff.id)
    assert any(
        isinstance(lyr, FreeformLayer) and lyr.name == "Applique Copy"
        for lyr in window.document.layers
    )

    dup_fpp = window.duplicate_layer(fpp_lyr.id)
    assert isinstance(dup_fpp, FPPLayer)
    assert dup_fpp.name == "FPP Sheet Copy"
    assert len(dup_fpp.sections) == len(fpp_lyr.sections)

    # LayersPanel button & context menu expose Duplicate Layer
    menu = window.layers_panel.build_layer_context_menu(base_grid.id)
    assert menu is not None
    assert any("Duplicate Layer" in a.text() for a in menu.actions())
    assert window.layers_panel.duplicate_button.isEnabled()


# ======================================================================
# 3 & 4. Auto-Switch Tools on Fabric/Color and Block/FPP Selection
# ======================================================================


def test_auto_switch_tools_on_fabric_color_block_and_fpp_selection(window: MainWindow) -> None:
    # Start in Select tool
    window.set_tool(CanvasTool.SELECT_CELLS)
    assert window.canvas.active_tool == CanvasTool.SELECT_CELLS

    # Selecting a fabric switches to Recolor
    assert window.palette.select_fabric_by_name("Kona Indigo")
    assert window.canvas.active_tool == CanvasTool.RECOLOR

    # Selecting a Block switches to Place Block
    assert window.palette.select_block_by_name("Nine-Patch")
    assert window.canvas.active_tool == CanvasTool.PLACE_BLOCK

    # Selecting a Sketch Color switches to Recolor
    window.set_tool(CanvasTool.SELECT_CELLS)
    window.palette.add_sketch_color("#2B5B84", "Denim Blue")
    assert window.canvas.active_tool == CanvasTool.RECOLOR

    # Selecting an FPP Pattern switches to Place Block
    pat = window._library_repo.list_fpp_patterns()[0]
    window.palette.upper_tabs.setCurrentIndex(1)
    assert window.palette.select_fpp_pattern_by_name(pat.name)
    assert window.canvas.active_tool == CanvasTool.PLACE_BLOCK

    # Re-clicking already-selected fabric in palette while in Select switches to Recolor
    window.set_tool(CanvasTool.SELECT_CELLS)
    cur_fab_idx = window.palette.fabric_list.currentIndex()
    window.palette._on_fabric_index_clicked(cur_fab_idx)
    assert window.canvas.active_tool == CanvasTool.RECOLOR

    # Re-clicking already-selected block in palette while in Recolor switches to Place Block
    cur_blk_item = window.palette.block_list.currentItem()
    assert cur_blk_item is not None
    window.palette._on_block_clicked(cur_blk_item)
    assert window.canvas.active_tool == CanvasTool.PLACE_BLOCK

    # Eyedropper Alt+Click and active Draw Freeform do NOT get kicked out of those tools
    window.set_tool(CanvasTool.DRAW_FREEFORM)
    assert window.palette.select_fabric_by_name("Kona Terracotta")
    assert window.canvas.active_tool == CanvasTool.DRAW_FREEFORM

    window.set_tool(CanvasTool.EYEDROPPER)
    window._on_eyedropper_sampled(
        window.document.ensure_library_fabric(window.palette.selected_fabric()),
        "",
    )
    assert window.canvas.active_tool == CanvasTool.EYEDROPPER


# ======================================================================
# 5. Block Properties & FPP Pattern Properties in Properties Panel
# ======================================================================


def test_block_and_fpp_pattern_properties_panel(window: MainWindow) -> None:
    props = window.properties_panel

    # Palette Block selected -> Block Properties visible, FPP Pattern Properties hidden
    assert window.palette.select_block_by_name("Half-Square Triangle")
    assert props.block_props_section.isVisibleTo(props) or not props.block_props_section.isHidden()
    assert props.fpp_pattern_props_section.isHidden()
    assert "Half-Square Triangle" in props.block_prop_name_label.text()

    # Place HST at cell 0,0 and select it -> Selected Placement fields populate and edit cleanly
    window.canvas.click_inch_point(6.0, 6.0)
    window.set_tool(CanvasTool.SELECT_CELLS)
    window.canvas.click_inch_point(6.0, 6.0)
    assert not props.block_placed_group.isHidden()

    props.block_placed_rot_spin.setValue(45.0)
    props.block_placed_w_spin.setValue(8.0)
    grid = window.canvas.active_grid_layer()
    assert isinstance(grid, GridLayer)
    assert grid.cells["0,0"].effective_rotation_deg() == pytest.approx(45.0)
    assert grid.cells["0,0"].custom_width_in == pytest.approx(8.0)

    # Reset to Cell clears custom transforms
    props.block_placed_reset_btn.click()
    assert not grid.cells["0,0"].has_custom_transform()

    # Custom FPP Pattern selected -> FPP Pattern Properties visible + editable default size
    saved_fpp = window._save_fpp_pattern_to_library(_make_custom_fpp("Prop Goose", 6.0, 8.0))
    window._refresh_palette()
    window.palette.upper_tabs.setCurrentIndex(1)
    assert window.palette.select_fpp_pattern_by_name(saved_fpp.name)
    assert not props.fpp_pattern_props_section.isHidden()
    assert props.block_props_section.isHidden()
    assert "Prop Goose" in props.fpp_prop_name_label.text()
    assert props.fpp_prop_sugg_w_spin.isEnabled()

    props.fpp_prop_sugg_w_spin.setValue(10.0)
    reloaded = window._library_repo.get_fpp_pattern(saved_fpp.source_library_id)
    assert reloaded is not None
    assert reloaded.width_in == pytest.approx(10.0)

    # Place FPP block and select -> Placed FPP Instance controls work (W/H/Rot + Reset)
    window.canvas.click_inch_point(18.0, 6.0)
    window.set_tool(CanvasTool.SELECT_CELLS)
    window.canvas.click_inch_point(18.0, 6.0)
    assert not props.fpp_placed_group.isHidden()
    props.fpp_placed_w_spin.setValue(6.0)
    assert grid.cells["1,0"].custom_width_in == pytest.approx(6.0)
    props.fpp_placed_fit_cell_btn.click()
    assert not grid.cells["1,0"].has_custom_transform()
    props.fpp_placed_use_suggested_btn.click()
    assert grid.cells["1,0"].custom_width_in == pytest.approx(10.0)


# ======================================================================
# 6. Toolbars Snap to Inside Edge Along Canvas or Top/Bottom of Canvas
# ======================================================================


def test_toolbars_snap_to_canvas_workspace_edges_and_persist(window: MainWindow) -> None:
    ws = window.canvas_workspace
    assert window.centralWidget() is ws
    assert ws.centralWidget() is window.canvas_container

    # Default positions inside canvas workspace (between Palette and Layers docks)
    assert ws.toolBarArea(window.tools_toolbar) == Qt.ToolBarArea.LeftToolBarArea
    assert ws.toolBarArea(window.options_toolbar) == Qt.ToolBarArea.TopToolBarArea
    assert ws.toolBarArea(window.studios_toolbar) == Qt.ToolBarArea.TopToolBarArea

    # Snap Tools to Canvas Inside Right and Bottom; Tool Options to Bottom
    assert window.snap_toolbar_to_canvas_edge(window.tools_toolbar, Qt.ToolBarArea.RightToolBarArea)
    assert ws.toolBarArea(window.tools_toolbar) == Qt.ToolBarArea.RightToolBarArea

    assert window.snap_toolbar_to_canvas_edge(
        window.options_toolbar, Qt.ToolBarArea.BottomToolBarArea
    )
    assert ws.toolBarArea(window.options_toolbar) == Qt.ToolBarArea.BottomToolBarArea

    assert window.snap_toolbar_to_canvas_edge(
        window.studios_toolbar, Qt.ToolBarArea.BottomToolBarArea
    )
    assert ws.toolBarArea(window.studios_toolbar) == Qt.ToolBarArea.BottomToolBarArea

    # Tool Options honors its Top/Bottom-only constraint
    assert not window.snap_toolbar_to_canvas_edge(
        window.options_toolbar, Qt.ToolBarArea.LeftToolBarArea
    )

    # Save & restore studio settings persists canvas_workspace toolbar areas
    window.save_studio_settings()
    assert window.snap_toolbar_to_canvas_edge(window.tools_toolbar, Qt.ToolBarArea.LeftToolBarArea)
    window.restore_studio_settings()
    assert ws.toolBarArea(window.tools_toolbar) == Qt.ToolBarArea.RightToolBarArea
    assert ws.toolBarArea(window.options_toolbar) == Qt.ToolBarArea.BottomToolBarArea

    # Vertical docking switches Studios toolbar to compact icon-only mode and back cleanly
    assert window.snap_toolbar_to_canvas_edge(
        window.studios_toolbar, Qt.ToolBarArea.LeftToolBarArea
    )
    assert window.studios_toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert window.snap_toolbar_to_canvas_edge(
        window.studios_toolbar, Qt.ToolBarArea.TopToolBarArea
    )
    assert (
        window.studios_toolbar.toolButtonStyle()
        == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    )

    # Scrollable options bar keeps window compact instead of blowing out minimum width
    assert window.minimumSizeHint().width() <= 1240

    # Legacy outer MainWindow saved state never steals canvas toolbars or adds blank top gap
    from PySide6.QtWidgets import QMainWindow, QToolBar

    legacy_mw = QMainWindow()
    for legacy_name, legacy_area in (
        ("MainToolBar", Qt.ToolBarArea.LeftToolBarArea),
        ("StudiosToolBar", Qt.ToolBarArea.TopToolBarArea),
        ("ToolOptionsBar", Qt.ToolBarArea.TopToolBarArea),
    ):
        tb = QToolBar(legacy_name, legacy_mw)
        tb.setObjectName(legacy_name)
        legacy_mw.addToolBar(legacy_area, tb)
    window._settings.setValue("window/state", legacy_mw.saveState())
    window.show()
    window.restore_studio_settings()
    QApplication.processEvents()
    for tb in (window.tools_toolbar, window.studios_toolbar, window.options_toolbar):
        assert window.toolBarArea(tb) == Qt.ToolBarArea.NoToolBarArea
    assert ws.y() == window.menuBar().height()

    # Repeated top/bottom snapping cycles keep workspace and canvas offsets invariant
    window.snap_toolbar_to_canvas_edge(window.studios_toolbar, Qt.ToolBarArea.TopToolBarArea)
    window.snap_toolbar_to_canvas_edge(window.options_toolbar, Qt.ToolBarArea.TopToolBarArea)
    QApplication.processEvents()
    baseline_ws_y = ws.y()
    baseline_cc_y = window.canvas_container.y()
    for _ in range(3):
        window.snap_toolbar_to_canvas_edge(
            window.options_toolbar, Qt.ToolBarArea.BottomToolBarArea
        )
        QApplication.processEvents()
        window.snap_toolbar_to_canvas_edge(
            window.options_toolbar, Qt.ToolBarArea.TopToolBarArea
        )
        QApplication.processEvents()
        assert ws.y() == baseline_ws_y
        assert window.canvas_container.y() == baseline_cc_y


# ======================================================================
# 7. Select Tool Free Transform & Smart Scaling (Math + Canvas UI)
# ======================================================================


def test_smart_scale_rect_math_aspect_edge_center_and_snapping() -> None:
    # 1. Corner drag preserves aspect ratio and pins opposite corner (TL stays at 0,0)
    res_corner = smart_scale_rect(
        handle="br",
        pointer_in=(18.2, 17.8),
        orig_x=6.0,
        orig_y=6.0,
        orig_w=12.0,
        orig_h=12.0,
        preserve_aspect=True,
        snap_enabled=True,
        snap_increment_in=1.0,
    )
    assert res_corner.width_in == pytest.approx(18.0)
    assert res_corner.height_in == pytest.approx(18.0)
    assert res_corner.x_in == pytest.approx(9.0)
    assert res_corner.y_in == pytest.approx(9.0)

    # 2. Shift-unlocked corner or single-axis edge allows independent width stretch
    res_edge = smart_scale_rect(
        handle="right",
        pointer_in=(16.1, 6.0),
        orig_x=6.0,
        orig_y=6.0,
        orig_w=12.0,
        orig_h=12.0,
        preserve_aspect=False,
        snap_enabled=True,
        snap_increment_in=1.0,
    )
    assert res_edge.width_in == pytest.approx(16.0)
    assert res_edge.height_in == pytest.approx(12.0)
    assert res_edge.x_in == pytest.approx(8.0)

    # 3. Alt from_center scales symmetrically around original center
    res_center = smart_scale_rect(
        handle="right",
        pointer_in=(11.0, 6.0),
        orig_x=6.0,
        orig_y=6.0,
        orig_w=12.0,
        orig_h=12.0,
        preserve_aspect=False,
        from_center=True,
        snap_enabled=True,
        snap_increment_in=1.0,
    )
    assert res_center.x_in == pytest.approx(6.0)
    assert res_center.y_in == pytest.approx(6.0)
    assert res_center.width_in == pytest.approx(10.0)

    # 4. Suggested size magnetic snap & min-size warning & neighbor snap guide
    res_sugg = smart_scale_rect(
        handle="right",
        pointer_in=(9.15, 6.0),
        orig_x=4.0,
        orig_y=6.0,
        orig_w=6.0,
        orig_h=8.0,
        preserve_aspect=True,
        snap_enabled=True,
        suggested_size_in=(8.0, 10.67),
        min_size_in=9.0,
    )
    assert res_sugg.width_in == pytest.approx(8.0)
    assert res_sugg.below_min_size is True

    assert snap_rotation_angle(88.5, shift_held=False, snap_enabled=True) == pytest.approx(90.0)
    assert snap_rotation_angle(34.0, shift_held=True, snap_enabled=True) == pytest.approx(30.0)

    pl = CellPlacement(block_key="b1", custom_width_in=6.0, custom_height_in=8.0, offset_x_in=1.0)
    quad = cell_placement_polygon([(0.0, 0.0), (12.0, 0.0), (12.0, 12.0), (0.0, 12.0)], pl)
    xs = [p[0] for p in quad]
    ys = [p[1] for p in quad]
    assert max(xs) - min(xs) == pytest.approx(6.0)
    assert max(ys) - min(ys) == pytest.approx(8.0)
    assert sum(xs) / 4.0 == pytest.approx(7.0)


def test_select_tool_free_transform_and_smart_scaling_on_grid_and_modular_blocks(
    window: MainWindow,
) -> None:
    # 1. Fixed grid regular block + FPP block free transform & smart scaling
    assert window.palette.select_block_by_name("Nine-Patch")
    window.canvas.click_inch_point(6.0, 6.0)  # cell 0,0 (12x12)

    window.set_tool(CanvasTool.SELECT_CELLS)
    window.canvas.click_inch_point(6.0, 6.0)
    handles = window.canvas.cell_transform_handle_positions_in()
    assert {
        "tl",
        "tr",
        "br",
        "bl",
        "top",
        "right",
        "bottom",
        "left",
        "rotate",
        "move",
    }.issubset(handles.keys())

    # Corner drag inward proportionally scales cell 0,0 from (12, 12) to (8, 8) pinning TL (0, 0)
    history_before = window.history.current_index
    br = handles["br"]
    window.canvas.drag_inch_points(br, (8.0, 8.0))
    grid = window.canvas.active_grid_layer()
    assert isinstance(grid, GridLayer)
    pl = grid.cells["0,0"]
    assert pl.custom_width_in == pytest.approx(8.0)
    assert pl.custom_height_in == pytest.approx(8.0)
    assert window.history.current_index == history_before + 1

    # Rotate handle drag rotates cell cleanly
    handles = window.canvas.cell_transform_handle_positions_in()
    rot_pt = handles["rotate"]
    cx = 4.0
    cy = 4.0
    window.canvas.drag_inch_points(
        rot_pt, (cx + 4.0, cy), modifiers=Qt.KeyboardModifier.ShiftModifier
    )
    assert pl.effective_rotation_deg() == pytest.approx(90.0, abs=1.0)

    # Center move handle drag offsets cell cleanly (4.0 -> 6.5 gives offset_x=+0.5, offset_y=-1.0)
    handles = window.canvas.cell_transform_handle_positions_in()
    mv_pt = handles["move"]
    window.canvas.drag_inch_points(mv_pt, (mv_pt[0] + 2.5, mv_pt[1] + 1.0))
    assert pl.offset_x_in == pytest.approx(0.5)
    assert pl.offset_y_in == pytest.approx(-1.0)

    # Undo reverses transform step cleanly
    assert window.undo()

    # 2. Modular FPP block smart scaling with 8 handles + corner pinning
    fpp_pat = _make_custom_fpp("Transform Goose", 6.0, 8.0)
    saved = window._save_fpp_pattern_to_library(fpp_pat)
    window._refresh_palette()
    mod_layer = GridLayer(
        id="mod_xf",
        name="Modular Transform",
        grid_spec=GridSpec(
            grid_type="modular",
            cols=1,
            rows=1,
            cell_width_in=48.0,
            cell_height_in=48.0,
            snap_increment_in=1.0,
        ),
    )
    window.document.add_layer(mod_layer)
    window.select_active_layer("mod_xf")
    window.palette.upper_tabs.setCurrentIndex(1)
    assert window.palette.select_fpp_pattern_by_name(saved.name)
    fb = window.place_modular_block(12.0, 12.0)
    assert fb is not None

    window.set_tool(CanvasTool.SELECT_CELLS)
    window.canvas.click_inch_point(12.0, 12.0)
    ff_handles = window.canvas.freeform_handle_positions_in()
    assert {"tl", "tr", "br", "bl", "top", "right", "bottom", "left", "rotate"}.issubset(
        ff_handles.keys()
    )

    # Drag right edge handle (unshifted -> independent width change) by +3"
    r_pt = ff_handles["right"]
    window.canvas.drag_inch_points(r_pt, (r_pt[0] + 3.0, r_pt[1]))
    assert fb.width_in == pytest.approx(9.0)
    assert fb.height_in == pytest.approx(8.0)
