from __future__ import annotations

import os
from collections.abc import Iterator

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.models import BorderWidths, GridLayer
from gracie_blue.operations import RecolorScope
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import CanvasTool, MainWindow, RotateClickAction
from gracie_blue.ui.properties_panel import PAGE_BORDER, PAGE_GRID


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def window(qapp: QApplication) -> Iterator[MainWindow]:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def test_floatable_toolbars_and_context_sensitive_tool_options(window: MainWindow) -> None:
    # Toolbars are movable and free-floating
    assert window.tools_toolbar.isMovable()
    assert window.tools_toolbar.isFloatable()
    assert window.tools_toolbar.allowedAreas() == Qt.ToolBarArea.AllToolBarAreas
    assert window.options_toolbar.isMovable()
    assert window.options_toolbar.isFloatable()

    # Switching tools reveals each tool's dedicated options page
    seen_pages: set[int] = set()
    for tool in CanvasTool:
        window.set_tool(tool)
        seen_pages.add(window.tool_options.current_tool_page_index())
    assert len(seen_pages) == len(CanvasTool)

    # Place Block options: pre-rotation + Flip H + Fill Empty Cells
    window.set_tool(CanvasTool.PLACE_BLOCK)
    rot_idx = window.tool_options.place_rotation_combo.findData(90)
    window.tool_options.place_rotation_combo.setCurrentIndex(rot_idx)
    window.tool_options.place_flip_h_check.setChecked(True)
    window.canvas.click_inch_point(6.0, 6.0)

    layer = window.canvas.active_grid_layer()
    assert isinstance(layer, GridLayer)
    assert layer.cells["0,0"].rotation_deg == 90
    assert layer.cells["0,0"].flip_h is True

    # Fill Empty Cells fills the remaining 15 cells of the 4x4 grid
    window.tool_options.fill_empty_button.click()
    assert len(layer.cells) == 16

    # Rotate / Flip options: set click action to Flip Vertical
    window.set_tool(CanvasTool.ROTATE)
    fv_idx = window.tool_options.rotate_action_combo.findData(RotateClickAction.FLIP_V)
    window.tool_options.rotate_action_combo.setCurrentIndex(fv_idx)
    window.canvas.click_inch_point(6.0, 6.0)
    assert layer.cells["0,0"].flip_v is True

    # Recolor options: scope toggle buttons and fabric dropdown stay synced
    window.set_tool(CanvasTool.RECOLOR)
    window.tool_options.scope_buttons[RecolorScope.LAYER].click()
    assert window.recolor_scope == RecolorScope.LAYER
    assert window.action_scope_layer.isChecked()
    terra_idx = window.tool_options.recolor_fabric_combo.findData("Kona Terracotta")
    assert terra_idx >= 0
    window.tool_options.recolor_fabric_combo.setCurrentIndex(terra_idx)
    assert window.palette.selected_fabric() is not None
    assert window.palette.selected_fabric().name == "Kona Terracotta"

    # Clear Cell options: Clear All Cells empties the active grid layer
    window.set_tool(CanvasTool.CLEAR_CELL)
    window.tool_options.clear_all_cells_button.click()
    assert layer.cells == {}

    # Select Cells options: updates count and button states
    window.set_tool(CanvasTool.SELECT_CELLS)
    assert not window.tool_options.save_selection_button.isEnabled()
    window.canvas.set_selected_cells(["0,0", "1,0", "0,1", "1,1"])
    assert window.tool_options.selection_count_label.text() == "4 cells selected"
    assert window.tool_options.save_selection_button.isEnabled()
    window.tool_options.clear_selection_button.click()
    assert window.canvas.selected_cells == []


def test_properties_panel_live_grid_and_border_editing(window: MainWindow) -> None:
    props = window.properties_panel

    # Active layer is layer_1 (GridLayer, constrained to 48x48 quilt canvas by default)
    assert props.type_stack.currentIndex() == PAGE_GRID
    assert props.name_edit.text() == "Main Grid"
    assert props.grid_fit_canvas_check.isChecked()
    assert not props.grid_origin_x_spin.isEnabled()
    assert not props.grid_cell_w_spin.isEnabled()

    # In guided mode, changing cols from 4 -> 5 auto-fits cell_width_in = 48 / 5 = 9.6"
    props.grid_cols_spin.setValue(5)
    layer1 = window.document.get_layer("layer_1")
    assert isinstance(layer1, GridLayer)
    assert layer1.grid_spec.cols == 5
    assert layer1.grid_spec.cell_width_in == pytest.approx(9.6)

    # Resizing Quilt Max Width to 60" automatically reflows the constrained grid (60 / 5 = 12")
    props.quilt_width_spin.setValue(60.0)
    assert window.document.width_in == pytest.approx(60.0)
    assert layer1.grid_spec.cell_width_in == pytest.approx(12.0)

    # Switch grid geometry live to Hex -> fills and crops to full 60x48 canvas
    hex_idx = props.grid_type_combo.findData("hex")
    props.grid_type_combo.setCurrentIndex(hex_idx)
    assert layer1.grid_spec.grid_type == "hex"
    assert layer1.grid_spec.clip_width_in == pytest.approx(60.0)
    assert layer1.grid_spec.clip_height_in == pytest.approx(48.0)
    assert props.grid_cell_w_spin.isEnabled()
    assert not props.grid_cell_h_spin.isEnabled()

    # Uncheck Fit to Quilt Canvas -> unlocks custom Origin X/Y and Fit Quilt Size to Layers
    props.grid_fit_canvas_check.setChecked(False)
    assert props.grid_origin_x_spin.isEnabled()
    assert props.fit_quilt_btn.isEnabled()
    props.grid_origin_x_spin.setValue(2.0)
    assert layer1.grid_spec.origin_x_in == pytest.approx(2.0)
    props.fit_quilt_btn.click()
    assert layer1.grid_spec.origin_x_in == pytest.approx(0.0)

    # Re-constrain back to 48x48 square 4x4 grid for border tests
    props.grid_fit_canvas_check.setChecked(True)
    sq_idx = props.grid_type_combo.findData("square")
    props.grid_type_combo.setCurrentIndex(sq_idx)
    props.grid_cols_spin.setValue(4)
    props.grid_rows_spin.setValue(4)
    props.quilt_width_spin.setValue(48.0)
    props.quilt_height_spin.setValue(48.0)
    assert layer1.grid_spec.cell_width_in == pytest.approx(12.0)

    # Add a solid butt border (constrained inside 48x48) -> Properties pane switches to PAGE_BORDER
    border = window.add_border_layer(
        name="Frame Border",
        widths_in=BorderWidths.uniform(3.0),
        corner_style="butt",
        fill_mode="solid",
    )
    assert props.type_stack.currentIndex() == PAGE_BORDER
    assert props.border_fit_canvas_check.isChecked()
    assert not props.border_inner_w_spin.isEnabled()
    assert window.document.width_in == pytest.approx(48.0)
    assert border.border_spec.inner_bounds_in.width == pytest.approx(42.0)
    assert layer1.grid_spec.origin_x_in == pytest.approx(3.0)
    assert layer1.grid_spec.cell_width_in == pytest.approx(42.0 / 4.0)
    assert len(window.canvas.border_items()) == 4

    # Linked width change to 4" keeps quilt at 48x48 and reflows inner grid to 40x40 (10" cells)
    props.border_top_spin.setValue(4.0)
    assert border.border_spec.widths_in == BorderWidths.uniform(4.0)
    assert border.border_spec.inner_bounds_in.width == pytest.approx(40.0)
    assert layer1.grid_spec.cell_width_in == pytest.approx(10.0)

    # Unlink widths -> independent asymmetric top edge
    props.border_link_widths_check.setChecked(False)
    props.border_top_spin.setValue(6.0)
    assert border.border_spec.widths_in.top == pytest.approx(6.0)
    assert border.border_spec.widths_in.left == pytest.approx(4.0)

    # Live Corner Style change: butt -> cornerstone -> 8 border items
    cs_idx = props.border_corner_combo.findData("cornerstone")
    props.border_corner_combo.setCurrentIndex(cs_idx)
    assert border.border_spec.corner_style == "cornerstone"
    assert len(window.canvas.border_items()) == 8

    # Live Fill Mode change: solid -> pieced (Piano Keys) -> > 40 pieces
    pieced_idx = props.border_fill_combo.findData("pieced")
    props.border_fill_combo.setCurrentIndex(pieced_idx)
    assert border.border_spec.fill_mode == "pieced"
    assert len(window.canvas.border_items()) > 40

    # Live Pieced Unit Block change -> Half-Square Triangle
    hst_idx = next(
        i
        for i in range(props.border_pieced_block_combo.count())
        if props.border_pieced_block_combo.itemText(i) == "Half-Square Triangle"
    )
    props.border_pieced_block_combo.setCurrentIndex(hst_idx)
    assert border.border_spec.pieced_block_key is not None

    # Live Edge Fabric change via Properties pane
    ochre_idx = props.border_edge_fabric_combo.findText("Kona Ochre")
    assert ochre_idx >= 0
    props.border_edge_fabric_combo.setCurrentIndex(ochre_idx)
    edge_fab_key = border.border_spec.edge_fabrics["top"]
    assert window.document.fabrics[edge_fab_key].name == "Kona Ochre"

    # Unlock border -> manual inner bounds & Wrap Layers Below button become enabled
    props.border_fit_canvas_check.setChecked(False)
    assert props.border_inner_w_spin.isEnabled()
    assert props.wrap_border_btn.isEnabled()
    props.border_inner_w_spin.setValue(20.0)
    assert border.border_spec.inner_bounds_in.width == pytest.approx(20.0)
    props.wrap_border_btn.click()
    assert border.border_spec.inner_bounds_in.width == pytest.approx(40.0)
