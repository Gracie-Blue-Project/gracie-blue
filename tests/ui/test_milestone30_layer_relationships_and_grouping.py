from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import create_grid_geometry
from gracie_blue.models import (
    BackgroundLayer,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    FPPLayer,
    FPPSection,
    FreeformLayer,
    FreeformPolygon,
    GridLayer,
    GridSpec,
    LayerGroup,
    QuiltDocument,
    RectBounds,
    ReferenceLayer,
)
from gracie_blue.operations import detect_layer_overlaps
from gracie_blue.storage import LibraryRepository, load_project, save_project
from gracie_blue.ui.dialogs import AddBorderDialog
from gracie_blue.ui.layers_panel import COL_NAME, ROLE_ITEM_KIND
from gracie_blue.ui.main_window import MainWindow


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _make_window(tmp_path: Path, name: str = "m30.db") -> MainWindow:
    _app()
    repo = LibraryRepository(db_path=tmp_path / name)
    return MainWindow(library_repo=repo)


def _close_enough(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(a - b) <= tol


def test_grid_bound_borders_attach_follow_and_detach(tmp_path: Path) -> None:
    win = _make_window(tmp_path, "grid_bound.db")
    try:
        doc = win._document
        grid = doc.layers[0]
        assert isinstance(grid, GridLayer)

        # Position grid as an explicit sub-panel inside a larger canvas
        win.set_quilt_size(60.0, 72.0)
        sub_spec = GridSpec(
            grid_type="square",
            cols=4,
            rows=4,
            cell_width_in=6.0,
            cell_height_in=6.0,
            origin_x_in=10.0,
            origin_y_in=12.0,
            fit_to_canvas=False,
        )
        win.update_grid_layer_spec(grid.id, sub_spec)
        grid = win._document.get_layer(grid.id)
        assert isinstance(grid, GridLayer)

        b1 = win.add_border_layer(
            name="Medallion Inner",
            widths_in=BorderWidths.uniform(2.0),
            target_layer_id=grid.id,
        )
        b2 = win.add_border_layer(
            name="Medallion Outer",
            widths_in=BorderWidths.uniform(3.0),
            target_layer_id=grid.id,
        )

        # Check inner bounds of b1 match grid bounds, and b2 wraps b1's outer bounds
        grid_bounds = create_grid_geometry(grid.grid_spec).bounds_in()
        assert b1.border_spec.target_layer_id == grid.id
        assert b2.border_spec.target_layer_id == grid.id
        assert b1.border_spec.inner_bounds_in == grid_bounds
        b1_outer = b1.border_spec.outer_bounds_in()
        assert b2.border_spec.inner_bounds_in == b1_outer
        assert b2.border_spec.outer_bounds_in() == RectBounds(
            grid_bounds.x - 5.0,
            grid_bounds.y - 5.0,
            grid_bounds.width + 10.0,
            grid_bounds.height + 10.0,
        )

        # Resize & move target grid: both bound borders must follow automatically
        moved_spec = GridSpec(
            grid_type="square",
            cols=3,
            rows=3,
            cell_width_in=8.0,
            cell_height_in=8.0,
            origin_x_in=20.0,
            origin_y_in=18.0,
            fit_to_canvas=False,
        )
        win.update_grid_layer_spec(grid.id, moved_spec)
        b1_after = win._document.get_layer(b1.id)
        b2_after = win._document.get_layer(b2.id)
        assert isinstance(b1_after, BorderLayer) and isinstance(b2_after, BorderLayer)
        new_grid_bounds = RectBounds(20.0, 18.0, 24.0, 24.0)
        assert b1_after.border_spec.inner_bounds_in == new_grid_bounds
        assert b2_after.border_spec.inner_bounds_in == b1_after.border_spec.outer_bounds_in()

        # Deleting the target grid detaches bound borders cleanly without crashing
        assert win.delete_layer(grid.id) is True
        b1_detached = win._document.get_layer(b1.id)
        b2_detached = win._document.get_layer(b2.id)
        assert isinstance(b1_detached, BorderLayer) and isinstance(b2_detached, BorderLayer)
        assert b1_detached.border_spec.target_layer_id is None
        assert b2_detached.border_spec.target_layer_id is None
    finally:
        win._is_modified = False
        win.close()


def test_grid_bound_border_dialogs_and_properties_panel(tmp_path: Path) -> None:
    win = _make_window(tmp_path, "border_ui.db")
    try:
        doc = win._document
        grid = doc.layers[0]
        assert isinstance(grid, GridLayer)

        # 1. AddBorderDialog target_layer_combo
        dlg = AddBorderDialog(
            fabrics=win.palette.all_fabrics(),
            blocks=win._library_repo.list_blocks(),
            grid_layers=[grid],
            default_target_layer_id=grid.id,
        )
        try:
            assert dlg.target_layer_combo.currentData() == grid.id
            assert not dlg.keep_quilt_size_check.isEnabled()
            assert not dlg.keep_quilt_size_check.isChecked()
            cfg = dlg.build_config()
            assert cfg["target_layer_id"] == grid.id

            # Switch back to whole canvas
            dlg.target_layer_combo.setCurrentIndex(0)
            assert dlg.target_layer_combo.currentData() is None
            assert dlg.keep_quilt_size_check.isEnabled()
            assert dlg.build_config()["target_layer_id"] is None
        finally:
            dlg.close()

        # 2. PropertiesPanelWidget.border_target_combo
        border = win.add_border_layer(
            name="Target Test Border",
            widths_in=BorderWidths.uniform(3.0),
            target_layer_id=None,
        )
        win.layers_panel.select_layer(border.id)
        pp = win.properties_panel
        assert pp.border_target_combo.currentData() is None
        assert pp.border_fit_canvas_check.isEnabled()

        # Select grid target via PropertiesPanel combo; verify emitted spec and disabled fields
        emitted_specs: list[tuple[str, BorderSpec]] = []
        pp.border_spec_changed.connect(lambda lid, sp: emitted_specs.append((lid, sp)))
        g_idx = pp.border_target_combo.findData(grid.id)
        assert g_idx >= 1
        pp.border_target_combo.setCurrentIndex(g_idx)

        assert emitted_specs
        _, last_spec = emitted_specs[-1]
        assert last_spec.target_layer_id == grid.id
        assert not pp.border_fit_canvas_check.isEnabled()
        assert not pp.border_inner_x_spin.isEnabled()
        assert not pp.wrap_border_btn.isEnabled()
    finally:
        win._is_modified = False
        win.close()


def test_project_io_roundtrip_and_legacy_compat_for_m30_fields(tmp_path: Path) -> None:
    grid = GridLayer(
        id="g1",
        name="Center Grid",
        group_id="grp_1",
        grid_spec=GridSpec(
            grid_type="square",
            cols=4,
            rows=4,
            cell_width_in=5.0,
            cell_height_in=5.0,
            origin_x_in=10.0,
            origin_y_in=10.0,
            fit_to_canvas=False,
        ),
    )
    border = BorderLayer(
        id="b1",
        name="Frame",
        group_id="grp_1",
        border_spec=BorderSpec(
            widths_in=BorderWidths.uniform(2.5),
            fit_to_canvas=False,
            target_layer_id="g1",
            inner_bounds_in=RectBounds(10.0, 10.0, 20.0, 20.0),
        ),
    )
    grp = LayerGroup(id="grp_1", name="Medallion Unit", collapsed=True, color_hex="#3B82F6")
    doc = QuiltDocument(
        name="M30 Roundtrip",
        width_in=40.0,
        height_in=40.0,
        layers=[grid, border],
        layer_groups=[grp],
    )

    out_path = tmp_path / "m30_roundtrip.gracie"
    save_project(doc, out_path)
    loaded = load_project(out_path)

    assert len(loaded.layer_groups) == 1
    assert loaded.layer_groups[0].id == "grp_1"
    assert loaded.layer_groups[0].name == "Medallion Unit"
    assert loaded.layer_groups[0].collapsed is True
    assert loaded.layer_groups[0].color_hex == "#3B82F6"
    loaded_g = loaded.get_layer("g1")
    loaded_b = loaded.get_layer("b1")
    assert loaded_g.group_id == "grp_1"
    assert isinstance(loaded_b, BorderLayer)
    assert loaded_b.group_id == "grp_1"
    assert loaded_b.border_spec.target_layer_id == "g1"

    # Legacy JSON without layer_groups, group_id, or target_layer_id loads cleanly
    raw = json.loads(out_path.read_text(encoding="utf-8"))
    raw.pop("layer_groups", None)
    for layer_dict in raw["layers"]:
        layer_dict.pop("group_id", None)
        if isinstance(layer_dict.get("border_spec"), dict):
            layer_dict["border_spec"].pop("target_layer_id", None)
    legacy_path = tmp_path / "legacy.gracie"
    legacy_path.write_text(json.dumps(raw), encoding="utf-8")

    legacy_doc = load_project(legacy_path)
    assert legacy_doc.layer_groups == []
    assert legacy_doc.get_layer("g1").group_id is None
    legacy_b = legacy_doc.get_layer("b1")
    assert isinstance(legacy_b, BorderLayer)
    assert legacy_b.border_spec.target_layer_id is None


def test_layer_grouping_operations_undo_and_tree_ui(tmp_path: Path) -> None:
    app = _app()
    win = _make_window(tmp_path, "grouping.db")
    try:
        win.set_quilt_size(80.0, 80.0)
        g1 = win._document.layers[0]
        assert isinstance(g1, GridLayer)
        win.update_grid_layer_spec(
            g1.id,
            GridSpec(
                grid_type="square",
                cols=2,
                rows=2,
                cell_width_in=6.0,
                cell_height_in=6.0,
                origin_x_in=10.0,
                origin_y_in=10.0,
                fit_to_canvas=False,
            ),
        )
        b1 = win.add_border_layer(
            name="G1 Frame",
            widths_in=BorderWidths.uniform(2.0),
            target_layer_id=g1.id,
        )
        g2 = win.add_grid_layer(name="Top Grid")
        win.update_grid_layer_spec(
            g2.id,
            GridSpec(
                grid_type="square",
                cols=2,
                rows=2,
                cell_width_in=6.0,
                cell_height_in=6.0,
                origin_x_in=50.0,
                origin_y_in=50.0,
                fit_to_canvas=False,
            ),
        )

        # Group g1 + b1 together
        grp = win.group_layers([g1.id, b1.id], name="Star Medallion")
        app.processEvents()
        panel = win.layers_panel

        # Tree renders top-level group folder row + child items
        top_kinds = [
            panel.tree.topLevelItem(i).data(COL_NAME, ROLE_ITEM_KIND)
            for i in range(panel.tree.topLevelItemCount())
        ]
        assert "group" in top_kinds
        assert panel.displayed_layer_ids() == [ly.id for ly in reversed(win._document.layers)]
        group_menu = panel.build_group_context_menu(grp.id)
        assert group_menu is not None
        menu_labels = [a.text() for a in group_menu.actions() if not a.isSeparator()]
        assert "Hide Group" in menu_labels
        assert "Lock Group" in menu_labels
        assert "Duplicate Group" in menu_labels
        assert "Move Group Position…" in menu_labels
        assert "Ungroup" in menu_labels

        # Visibility, lock, rename, and z-order movement as a unit
        assert win.set_group_visible(grp.id, False)
        assert not win._document.get_layer(g1.id).visible
        assert not win._document.get_layer(b1.id).visible
        assert win._document.get_layer(g2.id).visible

        assert win.set_group_locked(grp.id, True)
        assert win._document.get_layer(g1.id).locked
        assert win._document.get_layer(b1.id).locked

        assert win.rename_layer_group(grp.id, "Block Unit A")
        assert win._document.get_group(grp.id).name == "Block Unit A"

        # Group starts below g2; move_layer_group_in_stack(+1) moves both members above g2
        assert win.move_layer_group_in_stack(grp.id, 1)
        layer_ids = [ly.id for ly in win._document.layers]
        assert layer_ids.index(g1.id) > layer_ids.index(g2.id)
        assert layer_ids.index(b1.id) > layer_ids.index(g2.id)

        # Translate group by (5, 7) -> g1 moves to (15, 17) and bound border moves once (15, 17)
        assert win.translate_layer_group(grp.id, 5.0, 7.0)
        g1_moved = win._document.get_layer(g1.id)
        b1_moved = win._document.get_layer(b1.id)
        assert isinstance(g1_moved, GridLayer) and isinstance(b1_moved, BorderLayer)
        assert _close_enough(g1_moved.grid_spec.origin_x_in, 15.0)
        assert _close_enough(g1_moved.grid_spec.origin_y_in, 17.0)
        assert b1_moved.border_spec.inner_bounds_in == RectBounds(15.0, 17.0, 12.0, 12.0)

        # Duplicate group -> cloned border target_layer_id remaps to cloned grid's new ID
        dup_grp = win.duplicate_layer_group(grp.id)
        assert dup_grp is not None
        dup_members = win._document.group_layers(dup_grp.id)
        dup_grids = [ly for ly in dup_members if isinstance(ly, GridLayer)]
        dup_borders = [ly for ly in dup_members if isinstance(ly, BorderLayer)]
        assert len(dup_grids) == 1 and len(dup_borders) == 1
        assert dup_borders[0].border_spec.target_layer_id == dup_grids[0].id
        assert dup_borders[0].border_spec.target_layer_id != g1.id

        # Add/remove a loose layer to/from group
        assert win.add_layer_to_group(g2.id, grp.id)
        assert win._document.get_layer(g2.id).group_id == grp.id
        assert win.remove_layer_from_group(g2.id)
        assert win._document.get_layer(g2.id).group_id is None

        # Undo translates back, then Redo restores translation
        win.undo()  # undoes remove_layer_from_group
        assert win._document.get_layer(g2.id).group_id == grp.id
        win.redo()
        assert win._document.get_layer(g2.id).group_id is None

        # Ungroup both groups -> LayersPanelWidget reverts cleanly to flat top-level rows
        assert win.ungroup_layer_group(dup_grp.id)
        assert win.ungroup_layer_group(grp.id)
        assert win._document.layer_groups == []
        assert panel.tree.topLevelItemCount() == len(win._document.layers)
        for i in range(panel.tree.topLevelItemCount()):
            assert panel.tree.topLevelItem(i).data(COL_NAME, ROLE_ITEM_KIND) == "layer"
    finally:
        win._is_modified = False
        win.close()


def test_overlap_detection_and_non_blocking_banner_ui(tmp_path: Path) -> None:
    app = _app()
    win = _make_window(tmp_path, "overlaps.db")
    try:
        win.set_quilt_size(60.0, 60.0)
        doc = win._document
        g1 = doc.layers[0]
        assert isinstance(g1, GridLayer)
        win.update_grid_layer_spec(
            g1.id,
            GridSpec(
                grid_type="square",
                cols=4,
                rows=4,
                cell_width_in=6.0,
                cell_height_in=6.0,
                origin_x_in=10.0,
                origin_y_in=10.0,
                fit_to_canvas=False,
            ),
        )

        # Clean quilt with Background, Reference, framing Border, and Freeform appliqué on top
        bg = BackgroundLayer(id="bg_clean", name="Back")
        ref = ReferenceLayer(id="ref_clean", name="Ref", width_in=40.0, height_in=40.0)
        ff = FreeformLayer(
            id="ff_clean",
            name="Applique",
            polygons=[FreeformPolygon(id="p1", points=[(12.0, 12.0), (18.0, 12.0), (15.0, 18.0)])],
        )
        win._document.layers.insert(0, bg)
        win._document.layers.insert(1, ref)
        win._document.layers.append(ff)
        b_frame = win.add_border_layer(
            name="Framing Border",
            widths_in=BorderWidths.uniform(3.0),
            target_layer_id=g1.id,
        )
        app.processEvents()

        assert detect_layer_overlaps(win._document) == []
        assert win.layers_panel.overlap_warning_banner.isHidden()

        # Case 1: Overlapping visible GridLayer triggers warning and shows banner
        g2 = win.add_grid_layer(name="Overlap Grid")
        win.update_grid_layer_spec(
            g2.id,
            GridSpec(
                grid_type="square",
                cols=2,
                rows=2,
                cell_width_in=6.0,
                cell_height_in=6.0,
                origin_x_in=15.0,
                origin_y_in=15.0,
                fit_to_canvas=False,
            ),
        )
        app.processEvents()

        warnings = detect_layer_overlaps(win._document)
        assert any(
            {w.layer_a_id, w.layer_b_id} == {g1.id, g2.id} and w.overlap_area_sq_in > 0.25
            for w in warnings
        )
        assert not win.layers_panel.overlap_warning_banner.isHidden()

        # Verify Dark Studio theme + details quick-action menu work without errors
        win.layers_panel.set_theme("dark")
        details_menu = win.layers_panel.overlap_warning_banner
        assert details_menu is not None
        from gracie_blue.ui.layers_panel_menus import build_overlap_details_menu

        q_menu = build_overlap_details_menu(win.layers_panel, warnings)
        assert len(q_menu.actions()) == len(warnings)

        # Hiding overlapping grid clears that overlap
        win.set_layer_visible(g2.id, False)
        assert detect_layer_overlaps(win._document) == []
        assert win.layers_panel.overlap_warning_banner.isHidden()

        # Case 2: Misaligned border overlapping g1 triggers warning; binding to g1 resolves it
        mis_border = win.add_border_layer(
            name="Misaligned Border",
            widths_in=BorderWidths.uniform(4.0),
            target_layer_id=None,
        )
        # Manually set unattached inner bounds that pass right through g1
        win.update_border_layer_spec(
            mis_border.id,
            BorderSpec(
                widths_in=BorderWidths.uniform(4.0),
                fit_to_canvas=False,
                target_layer_id=None,
                inner_bounds_in=RectBounds(18.0, 18.0, 20.0, 20.0),
            ),
        )
        assert any(
            {w.layer_a_id, w.layer_b_id} == {g1.id, mis_border.id}
            for w in detect_layer_overlaps(win._document)
        )
        assert not win.layers_panel.overlap_warning_banner.isHidden()

        # Attach misaligned border to g1 -> wraps outside g1 and b_frame cleanly -> 0 overlaps
        assert b_frame.border_spec.target_layer_id == g1.id
        win.update_border_layer_spec(
            mis_border.id,
            BorderSpec(
                widths_in=BorderWidths.uniform(4.0),
                fit_to_canvas=False,
                target_layer_id=g1.id,
            ),
        )
        assert detect_layer_overlaps(win._document) == []
        assert win.layers_panel.overlap_warning_banner.isHidden()

        # Case 3: Overlapping FPPLayer on g1 triggers warning
        fpp = FPPLayer(
            id="fpp_overlap",
            name="FPP Block",
            sections=[
                FPPSection(id="s1", label="A", x_in=12.0, y_in=12.0, width_in=10.0, height_in=10.0)
            ],
        )
        win._document.layers.append(fpp)
        win._refresh_layers_panel()
        fpp_warnings = detect_layer_overlaps(win._document)
        assert any({w.layer_a_id, w.layer_b_id} == {g1.id, "fpp_overlap"} for w in fpp_warnings)
    finally:
        win._is_modified = False
        win.close()
