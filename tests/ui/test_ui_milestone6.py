from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import AppliqueShapeKind
from gracie_blue.models import FreeformLayer, ReferenceLayer
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    BlockDesignerDialog,
    CanvasTool,
    FreeformDrawMode,
    MainWindow,
)
from gracie_blue.ui.properties_panel import PAGE_FREEFORM, PAGE_REFERENCE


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


def _create_sample_sketch_png(tmp_path: Path, name: str = "sketch.png") -> Path:
    path = tmp_path / name
    img = Image.new("RGB", (200, 100), (230, 235, 240))
    for x in range(20, 180):
        img.putpixel((x, 50), (40, 60, 90))
    img.save(path)
    return path


def test_reference_layer_add_render_and_properties(window: MainWindow, tmp_path: Path) -> None:
    sketch = _create_sample_sketch_png(tmp_path)
    ref = window.add_reference_layer(sketch)

    assert isinstance(ref, ReferenceLayer)
    # Inserted at bottom of stack, locked by default at 45% opacity, aspect-fitted (2:1 -> 48x24)
    assert window.document.layers[0] is ref
    assert ref.locked is True
    assert ref.opacity == pytest.approx(0.45)
    assert ref.width_in == pytest.approx(48.0)
    assert ref.height_in == pytest.approx(24.0)
    assert ref.y_in == pytest.approx(12.0)
    assert len(window.canvas.reference_items()) == 1

    # Select reference layer -> Properties pane shows PAGE_REFERENCE
    window.select_active_layer(ref.id)
    props = window.properties_panel
    assert props.type_stack.currentIndex() == PAGE_REFERENCE
    props.ref_rot_spin.setValue(30.0)
    assert ref.rotation_deg == pytest.approx(30.0)

    # Fit Image to Quilt Canvas resets rotation and re-centers
    props.ref_fit_btn.click()
    assert ref.rotation_deg == pytest.approx(0.0)
    assert ref.width_in == pytest.approx(48.0)


def test_freeform_stamp_draw_floating_block_recolor_and_properties(window: MainWindow) -> None:
    # 1. Switch to Freeform / Appliqué tool and stamp a Star appliqué on canvas
    window.set_tool(CanvasTool.DRAW_FREEFORM)
    assert window.palette.select_fabric_by_name("Kona Terracotta")
    window.tool_options.freeform_size_spin.setValue(10.0)
    window.tool_options.freeform_rotation_spin.setValue(15.0)
    window.canvas.click_inch_point(24.0, 24.0)

    # Automatically created a FreeformLayer and stamped the Star
    free_layer = next(
        (layer for layer in window.document.layers if isinstance(layer, FreeformLayer)),
        None,
    )
    assert free_layer is not None
    assert len(free_layer.polygons) == 1
    assert free_layer.polygons[0].name == "Star"
    assert free_layer.polygons[0].rotation_deg == pytest.approx(15.0)
    assert len(window.canvas.freeform_items()) == 1

    # 2. Switch to Draw Polygon mode, trace a triangle, and finish it
    draw_idx = window.tool_options.freeform_mode_combo.findData(
        FreeformDrawMode.DRAW_POLYGON.value
    )
    window.tool_options.freeform_mode_combo.setCurrentIndex(draw_idx)
    window.canvas.click_inch_point(4.0, 4.0)
    window.canvas.click_inch_point(12.0, 4.0)
    window.canvas.click_inch_point(8.0, 12.0)
    assert window.canvas.finish_draft_polygon() is True
    assert len(free_layer.polygons) == 2

    # 3. Switch to Floating Block mode and drop a rotated Nine-Patch
    fb_idx = window.tool_options.freeform_mode_combo.findData(
        FreeformDrawMode.FLOATING_BLOCK.value
    )
    window.tool_options.freeform_mode_combo.setCurrentIndex(fb_idx)
    assert window.palette.select_block_by_name("Nine-Patch")
    window.tool_options.freeform_size_spin.setValue(12.0)
    window.tool_options.freeform_rotation_spin.setValue(30.0)
    window.canvas.click_inch_point(36.0, 36.0)
    assert len(free_layer.blocks) == 1
    assert free_layer.blocks[0].rotation_deg == pytest.approx(30.0)
    # 2 polygons + 9 patches of floating Nine-Patch = 11 freeform graphics items
    assert len(window.canvas.freeform_items()) == 11

    # 4. Recolor the stamped Star at (24, 24) with Kona Sage
    window.set_tool(CanvasTool.RECOLOR)
    assert window.palette.select_fabric_by_name("Kona Sage")
    window.canvas.click_inch_point(24.0, 24.0)
    star_fab_key = free_layer.polygons[0].fabric_id
    assert star_fab_key is not None
    assert window.document.fabrics[star_fab_key].name == "Kona Sage"

    # 5. Live Properties editing on PAGE_FREEFORM
    props = window.properties_panel
    assert props.type_stack.currentIndex() == PAGE_FREEFORM
    assert props.freeform_item_combo.count() == 3
    props.select_freeform_item("polygon", free_layer.polygons[0].id)
    props.freeform_scale_spin.setValue(1.5)
    assert free_layer.polygons[0].scale == pytest.approx(1.5)

    # Delete selected item via Properties button
    props.freeform_delete_item_btn.click()
    assert len(free_layer.polygons) == 1

    # Stamp a Heart programmatically to confirm helper works cleanly
    heart = window.stamp_applique_shape(16.0, 16.0, AppliqueShapeKind.HEART, size_in=8.0)
    assert heart.name == "Heart"


def test_block_designer_reference_tracing_underlay_and_freehand(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    sketch = _create_sample_sketch_png(tmp_path, "improv_ref.png")
    dialog = BlockDesignerDialog(parent=window)

    assert not dialog.clear_ref_btn.isEnabled()
    assert dialog.load_reference_image(sketch) is True
    assert dialog.clear_ref_btn.isEnabled()
    assert dialog.ref_opacity_slider.isEnabled()
    assert dialog.canvas.reference_image_path == str(sketch)

    dialog.ref_opacity_slider.setValue(30)
    assert dialog.canvas.reference_opacity == pytest.approx(0.30)

    # Freehand mode disables magnetic grid snapping for organic improv seams
    assert dialog.canvas.snap_point((0.26, 0.51)) == (0.25, 0.5)
    dialog.freehand_check.setChecked(True)
    assert dialog.canvas.snap_point((0.26, 0.51)) == pytest.approx((0.26, 0.51))

    # Clearing reference image resets controls
    dialog.clear_ref_btn.click()
    assert dialog.canvas.reference_image_path is None
    assert not dialog.clear_ref_btn.isEnabled()


def test_select_move_scale_and_rotate_individual_freeform_shapes_on_canvas(
    window: MainWindow,
) -> None:
    # Stamp two shapes on a freeform layer: a Star at (14, 14) and a Circle at (34, 34)
    star = window.stamp_applique_shape(14.0, 14.0, AppliqueShapeKind.STAR, size_in=10.0)
    circle = window.stamp_applique_shape(34.0, 34.0, AppliqueShapeKind.CIRCLE, size_in=8.0)

    # Switch to Select / Move (V) tool
    window.set_tool(CanvasTool.SELECT_CELLS)

    # Click directly on the Star at (14, 14) -> selects Star and shows all 5 handles
    window.canvas.click_inch_point(14.0, 14.0)
    assert window.canvas.selected_freeform_item is not None
    assert window.canvas.selected_freeform_item[2] == star.id
    handles = window.canvas.freeform_handle_positions_in()
    assert set(handles) == {"tl", "tr", "br", "bl", "rotate"}
    assert "Star" in window.tool_options.selection_count_label.text()
    assert window.properties_panel.freeform_x_spin.value() == pytest.approx(14.0)
    assert window.properties_panel.freeform_name_edit.text() == "Star"

    # Rename the Star via Properties pane -> updates model, dropdown, and Tool Options label
    window.properties_panel.freeform_name_edit.setText("North Star Center")
    window.properties_panel.freeform_name_edit.editingFinished.emit()
    assert star.name == "North Star Center"
    assert "North Star Center" in window.properties_panel.freeform_item_combo.currentText()
    assert "North Star Center" in window.tool_options.selection_count_label.text()

    # Drag-move the Star by (+6, +4) -> lands at (20, 18) and syncs Properties spinboxes
    window.canvas.drag_inch_points((14.0, 14.0), (20.0, 18.0))
    assert star.x_in == pytest.approx(20.0)
    assert star.y_in == pytest.approx(18.0)
    assert window.properties_panel.freeform_x_spin.value() == pytest.approx(20.0)
    assert window.properties_panel.freeform_y_spin.value() == pytest.approx(18.0)
    # Circle stayed untouched at (34, 34)
    assert circle.x_in == pytest.approx(34.0)

    # Drag bottom-right corner handle outward -> scales Star up proportionally
    handles = window.canvas.freeform_handle_positions_in()
    br_x, br_y = handles["br"]
    farther = (20.0 + (br_x - 20.0) * 1.5, 18.0 + (br_y - 18.0) * 1.5)
    window.canvas.drag_inch_points((br_x, br_y), farther)
    assert star.scale == pytest.approx(1.5, abs=0.05)

    # Drag top rotation handle 90 degrees clockwise (from above center to right of center)
    handles = window.canvas.freeform_handle_positions_in()
    rot_pt = handles["rotate"]
    window.canvas.drag_inch_points(rot_pt, (28.0, 18.0))
    assert star.rotation_deg == pytest.approx(90.0, abs=1.0)

    # Click directly on the Circle at (34, 34) -> selection switches to Circle
    window.canvas.click_inch_point(34.0, 34.0)
    assert window.canvas.selected_freeform_item is not None
    assert window.canvas.selected_freeform_item[2] == circle.id

    # Delete selected Circle via Tool Options button
    window.tool_options.delete_freeform_button.click()
    assert window.canvas.selected_freeform_item is None
    free_layer = next(
        layer for layer in window.document.layers if isinstance(layer, FreeformLayer)
    )
    assert [p.id for p in free_layer.polygons] == [star.id]
