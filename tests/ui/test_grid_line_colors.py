from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QGraphicsPathItem

from gracie_blue.models import (
    DEFAULT_SINGLE_GRID_LINE_COLOR,
    LAYER_GRID_LINE_PALETTE,
    BorderLayer,
    BorderSpec,
    GridLayer,
    GridSpec,
    QuiltDocument,
    resolve_grid_line_color,
    should_show_grid_color_badge,
)
from gracie_blue.storage import load_project, save_project
from gracie_blue.storage.export import build_quilt_svg
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.layers_panel import COL_NAME
from gracie_blue.ui.main_window import MainWindow


def test_grid_spec_color_normalization_and_validation() -> None:
    assert GridSpec().grid_line_color is None
    assert GridSpec(grid_line_color="  ").grid_line_color is None
    assert GridSpec(grid_line_color="#abc").grid_line_color == "#AABBCC"
    assert GridSpec(grid_line_color="2563eb").grid_line_color == "#2563EB"

    with pytest.raises(ValueError, match="Invalid grid_line_color"):
        GridSpec(grid_line_color="not-a-color")


def test_resolve_grid_line_color_single_multi_and_custom() -> None:
    g1 = GridLayer(id="g1", name="Main Grid", grid_spec=GridSpec())
    border = BorderLayer(id="b1", name="Border", border_spec=BorderSpec())

    # Single grid layer stays neutral gray with no color badge
    assert resolve_grid_line_color([g1, border], g1) == DEFAULT_SINGLE_GRID_LINE_COLOR
    assert should_show_grid_color_badge([g1, border], g1) is False

    # Explicit override on single grid layer is honored and enables badge
    g1_custom = GridLayer(id="g1", name="Main Grid", grid_spec=GridSpec(grid_line_color="#e11d48"))
    assert resolve_grid_line_color([g1_custom], g1_custom) == "#E11D48"
    assert should_show_grid_color_badge([g1_custom], g1_custom) is True

    # Multiple grid layers auto-assign distinct palette colors (skipping non-grid layers)
    g2 = GridLayer(id="g2", name="On-Point", grid_spec=GridSpec(grid_type="on_point"))
    g3 = GridLayer(
        id="g3",
        name="Hex Custom",
        grid_spec=GridSpec(grid_type="hex", grid_line_color="#112233"),
    )
    layers = [g1, border, g2, g3]
    assert resolve_grid_line_color(layers, g1) == LAYER_GRID_LINE_PALETTE[0]
    assert resolve_grid_line_color(layers, g2) == LAYER_GRID_LINE_PALETTE[1]
    assert resolve_grid_line_color(layers, g3) == "#112233"
    assert should_show_grid_color_badge(layers, g1) is True
    assert should_show_grid_color_badge(layers, g2) is True
    assert should_show_grid_color_badge(layers, g3) is True


def test_grid_line_color_project_round_trip_and_svg_export(tmp_path: Path) -> None:
    g1 = GridLayer(id="g1", name="Square Base", grid_spec=GridSpec(cols=2, rows=2))
    g2 = GridLayer(
        id="g2",
        name="Custom Accent",
        grid_spec=GridSpec(
            grid_type="on_point",
            cols=2,
            rows=2,
            cell_width_in=12.0,
            cell_height_in=12.0,
            grid_line_color="#E11D48",
        ),
    )
    doc = QuiltDocument(name="Multi Grid Test", width_in=24.0, height_in=24.0, layers=[g1, g2])

    project_path = tmp_path / "multi_grid.gracie"
    save_project(doc, project_path)
    reloaded = load_project(project_path)

    r_g1 = reloaded.get_layer("g1")
    r_g2 = reloaded.get_layer("g2")
    assert isinstance(r_g1, GridLayer)
    assert isinstance(r_g2, GridLayer)
    assert r_g1.grid_spec.grid_line_color is None
    assert r_g2.grid_spec.grid_line_color == "#E11D48"

    svg = build_quilt_svg(reloaded, show_grid_lines=True)
    assert f'stroke="{LAYER_GRID_LINE_PALETTE[0]}"' in svg
    assert 'stroke="#E11D48"' in svg


def test_ui_multi_grid_layer_colors_badges_and_properties(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    repo = LibraryRepository(db_path=tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        # Single default grid: shows its grid line color dot in Layers panel, Auto button disabled
        top_item = win.layers_panel.tree.topLevelItem(0)
        assert top_item is not None
        assert not top_item.icon(COL_NAME).isNull()
        assert not win.properties_panel.grid_line_color_auto_btn.isEnabled()

        # Add a second grid layer -> both grid layers get distinct color badges
        layer2 = win.add_custom_grid_layer(
            "On-Point Grid",
            GridSpec(
                grid_type="on_point",
                cols=4,
                rows=4,
                cell_width_in=10.0,
                cell_height_in=10.0,
                fit_to_canvas=True,
            ),
        )
        app.processEvents()

        assert win.layers_panel.tree.topLevelItemCount() == 2
        row0 = win.layers_panel.tree.topLevelItem(0)
        row1 = win.layers_panel.tree.topLevelItem(1)
        assert row0 is not None and row1 is not None
        assert not row0.icon(COL_NAME).isNull()
        assert not row1.icon(COL_NAME).isNull()
        assert LAYER_GRID_LINE_PALETTE[1] in row0.toolTip(COL_NAME)
        assert LAYER_GRID_LINE_PALETTE[0] in row1.toolTip(COL_NAME)

        # Canvas draws distinct grid outline pen colors for both visible grid layers
        path_colors = {
            item.pen().color().name().upper()
            for item in win.canvas.scene().items()
            if isinstance(item, QGraphicsPathItem)
        }
        assert LAYER_GRID_LINE_PALETTE[0] in path_colors
        assert LAYER_GRID_LINE_PALETTE[1] in path_colors

        # Set a custom color on the active grid layer via Properties panel
        win.properties_panel.set_grid_line_color("#9333EA")
        app.processEvents()
        updated = win._document.get_layer(layer2.id)
        assert isinstance(updated, GridLayer)
        assert updated.grid_spec.grid_line_color == "#9333EA"
        assert win.properties_panel.grid_line_color_auto_btn.isEnabled()
        assert "#9333EA" in win.properties_panel.grid_line_color_btn.text()

        row0_after = win.layers_panel.tree.topLevelItem(0)
        assert row0_after is not None
        assert "#9333EA" in row0_after.toolTip(COL_NAME)

        # Adding another grid layer via add_grid_layer() should NOT clone the custom color
        layer3 = win.add_grid_layer("Third Grid")
        assert layer3.grid_spec.grid_line_color is None

        # Resetting back to Auto clears custom grid_line_color
        win.layers_panel.select_layer(layer2.id)
        app.processEvents()
        win.properties_panel.set_grid_line_color(None)
        app.processEvents()
        reset_layer = win._document.get_layer(layer2.id)
        assert isinstance(reset_layer, GridLayer)
        assert reset_layer.grid_spec.grid_line_color is None
        assert not win.properties_panel.grid_line_color_auto_btn.isEnabled()
    finally:
        win._is_modified = False
        win.close()
