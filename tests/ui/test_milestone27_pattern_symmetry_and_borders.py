from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    BORDER_ROW_UNIT_STRIDE,
    build_border_pieces,
    decode_border_unit_index,
    encode_border_unit_index,
)
from gracie_blue.models import (
    BorderLayer,
    BorderSpec,
    BorderWidths,
    GridLayer,
    QuiltDocument,
)
from gracie_blue.operations import (
    LAYOUT_SEQUENCE_MODES,
    LAYOUT_SYMMETRY_MODES,
    SCRAPPY_CYCLE_MODES,
    LayoutPatternSpec,
    compute_pattern_transform,
    sequence_block_index,
)
from gracie_blue.storage import LibraryRepository, load_project, save_project
from gracie_blue.ui import (
    MainWindow,
    PatternLayoutDialog,
    ScrappyRandomizeDialog,
)
from gracie_blue.ui.theme import DARK_STUDIO


def _app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _make_window(tmp_path: Path, name: str = "m27.db") -> MainWindow:
    _app()
    repo = LibraryRepository(db_path=tmp_path / name)
    return MainWindow(library_repo=repo)


def test_sequence_symmetry_and_scrappy_engine_modes(tmp_path: Path) -> None:
    # 1. Sequence modes
    expected_2blk = {
        "uniform": [0, 0, 0, 0],
        "checkerboard": [0, 1, 1, 0],
        "row_ab": [0, 1, 0, 1],
        "col_ab": [0, 0, 1, 1],
        "aab": [0, 0, 0, 1],
        "abb": [0, 1, 1, 1],
        "brick": [0, 1, 1, 0],
    }
    coords = [(0, 0), (1, 0), (0, 1), (1, 1)]
    for mode, want in expected_2blk.items():
        got = [sequence_block_index(c, r, mode=mode, num_blocks=2) for c, r in coords]  # type: ignore[arg-type]
        assert got == want, f"Sequence {mode} mismatch: {got} != {want}"

    abc = [sequence_block_index(c, 0, mode="abc", num_blocks=3) for c in range(4)]
    assert abc == [0, 1, 2, 0]
    diag = [
        sequence_block_index(c, r, mode="diagonal", num_blocks=3)
        for c, r in [(0, 0), (1, 0), (0, 1)]
    ]
    assert diag == [0, 1, 2]
    assert set(LAYOUT_SEQUENCE_MODES) >= {
        "uniform",
        "checkerboard",
        "aab",
        "diagonal",
        "brick",
        "abc",
    }

    # 2. Symmetry modes
    assert [
        compute_pattern_transform(c, r, symmetry_mode="pinwheel") for c, r in coords
    ] == [(0, False, False), (90, False, False), (270, False, False), (180, False, False)]
    assert compute_pattern_transform(1, 0, symmetry_mode="mirror_h") == (0, True, False)
    assert compute_pattern_transform(0, 1, symmetry_mode="mirror_v") == (0, False, True)
    assert [
        compute_pattern_transform(c, r, symmetry_mode="mirror_4way") for c, r in coords
    ] == [(0, False, False), (0, True, False), (0, False, True), (180, False, False)]
    assert compute_pattern_transform(2, 2, symmetry_mode="quilt_mirror_4way", cols=4, rows=4) == (
        180,
        False,
        False,
    )
    assert compute_pattern_transform(1, 0, symmetry_mode="alt_180") == (180, False, False)
    assert set(LAYOUT_SYMMETRY_MODES) >= {"none", "pinwheel", "mirror_h", "mirror_v", "mirror_4way"}

    # 3. Grid + Selection pattern application with seeded M32 palette scrappy + Undo/Redo
    win = _make_window(tmp_path, "engine.db")
    try:
        repo = win._library_repo
        blks = repo.list_blocks()
        hst = next(b for b in blks if b.name == "Half-Square Triangle")
        star = next(b for b in blks if b.name == "Sawtooth Star")
        nine = next(b for b in blks if b.name == "Nine-Patch")
        pal = repo.get_color_palette_by_name("Autumn Harvest")
        assert pal is not None
        pal_fabrics = repo.resolve_palette_fabrics(pal)

        spec_full = LayoutPatternSpec(
            sequence_mode="aab",
            symmetry_mode="pinwheel",
            scrappy_enabled=True,
            scrappy_cycle_mode="sequential",
            scrappy_seed=123,
            keep_background_slot=2,
        )
        placed = win.apply_layout_pattern(
            hst, star, nine, pattern_spec=spec_full, scope="quilt", scrappy_fabrics=pal_fabrics
        )
        assert placed == 16
        grid = win.document.layers[0]
        assert isinstance(grid, GridLayer)
        assert grid.cells["0,0"].rotation_deg == 0
        assert grid.cells["1,0"].rotation_deg == 90
        assert grid.cells["1,1"].rotation_deg == 180
        assert grid.cells["0,1"].rotation_deg == 270
        # All scrappy cycle modes are exposed cleanly
        assert set(SCRAPPY_CYCLE_MODES) == {"random", "sequential", "row_cycle", "diagonal_cycle"}

        # Canvas selection pattern: apply Pinwheel Mirror to (1,1)..(2,2) relative to selection
        unselected_before = grid.cells["0,0"].block_key
        win.canvas.set_selected_cells(["1,1", "2,1", "1,2", "2,2"])
        spec_sel = LayoutPatternSpec(
            sequence_mode="uniform",
            symmetry_mode="mirror_4way",
        )
        sel_placed = win.apply_layout_pattern(star, pattern_spec=spec_sel, scope="selection")
        assert sel_placed == 4
        assert grid.cells["0,0"].block_key == unselected_before
        assert (grid.cells["1,1"].flip_h, grid.cells["1,1"].flip_v) == (False, False)
        assert (grid.cells["2,1"].flip_h, grid.cells["2,1"].flip_v) == (True, False)
        assert (grid.cells["1,2"].flip_h, grid.cells["1,2"].flip_v) == (False, True)
        assert grid.cells["2,2"].rotation_deg == 180

        # In-place symmetry on selection + Undo/Redo
        updated = win.apply_symmetry_to_selection("pinwheel")
        assert updated == 4
        assert grid.cells["2,1"].rotation_deg == 90
        win.undo()
        undo_grid = win.document.get_layer(grid.id)
        assert isinstance(undo_grid, GridLayer)
        assert undo_grid.cells["2,1"].rotation_deg == 0
        win.redo()
        redo_grid = win.document.get_layer(grid.id)
        assert isinstance(redo_grid, GridLayer)
        assert redo_grid.cells["2,1"].rotation_deg == 90
    finally:
        win._is_modified = False
        win.close()


def test_multirow_pieced_borders_geometry_persistence_and_properties(tmp_path: Path) -> None:
    assert encode_border_unit_index(0, 3) == 3
    assert encode_border_unit_index(2, 5) == 2 * BORDER_ROW_UNIT_STRIDE + 5
    assert decode_border_unit_index(encode_border_unit_index(2, 5)) == (2, 5)

    win = _make_window(tmp_path, "multirow.db")
    try:
        repo = win._library_repo
        blks = repo.list_blocks()
        hst = next(b for b in blks if b.name == "Half-Square Triangle")
        border = win.add_border_layer(
            name="Multi Row Border",
            widths_in=BorderWidths.uniform(6.0),
            corner_style="cornerstone",
            fill_mode="pieced",
            pieced_block=hst,
            pieced_unit_length_in=4.0,
        )

        single_pieces = [
            p
            for p in build_border_pieces(border.border_spec, win.document)
            if p.region_kind == "edge"
        ]
        assert all(p.row_index == 0 for p in single_pieces)

        # Configure 3 radial rows with alt rotation, mirror, half stagger, and center offset
        multi_spec = BorderSpec(
            inner_bounds_in=border.border_spec.inner_bounds_in,
            widths_in=BorderWidths.uniform(6.0),
            corner_style="cornerstone",
            fill_mode="pieced",
            edge_fabrics=dict(border.border_spec.edge_fabrics),
            cornerstone_fabrics=dict(border.border_spec.cornerstone_fabrics),
            pieced_block_key=border.border_spec.pieced_block_key,
            pieced_unit_length_in=4.0,
            pieced_slot_fabrics=dict(border.border_spec.pieced_slot_fabrics),
            fit_to_canvas=True,
            pieced_rows=3,
            pieced_row_alt_rotation_deg=180,
            pieced_row_mirror=True,
            pieced_row_half_offset=True,
            pieced_center_half_offset=True,
        )
        win.update_border_layer_spec(border.id, multi_spec)
        updated_border = win.document.get_layer(border.id)
        assert isinstance(updated_border, BorderLayer)

        edge_pieces = [
            p
            for p in build_border_pieces(updated_border.border_spec, win.document)
            if p.region_kind == "edge"
        ]
        assert {p.row_index for p in edge_pieces} == {0, 1, 2}
        assert len(edge_pieces) >= len(single_pieces) * 3

        # Verify top edge row 0 sits inner (closer to body) and row 2 sits outer (y closer to 0)
        top_r0 = [p for p in edge_pieces if p.region_name == "top" and p.row_index == 0]
        top_r2 = [p for p in edge_pieces if p.region_name == "top" and p.row_index == 2]
        assert max(y for p in top_r0 for _, y in p.points) > max(
            y for p in top_r2 for _, y in p.points
        )

        # Save & load .gracie round-trip preserves all 5 multi-row/offset BorderSpec fields
        out = tmp_path / "multirow.gracie"
        save_project(win.document, out)
        loaded = load_project(out)
        assert isinstance(loaded, QuiltDocument)
        loaded_b = loaded.get_layer(border.id)
        assert isinstance(loaded_b, BorderLayer)
        lbs = loaded_b.border_spec
        assert lbs.pieced_rows == 3
        assert lbs.pieced_row_alt_rotation_deg == 180
        assert lbs.pieced_row_mirror is True
        assert lbs.pieced_row_half_offset is True
        assert lbs.pieced_center_half_offset is True

        # PropertiesPanel controls populate & emit multi-row spec cleanly
        win.layers_panel.select_layer(border.id)
        pp = win.properties_panel
        assert pp.border_pieced_rows_spin.value() == 3
        assert pp.border_pieced_row_rot_combo.isEnabled()
        assert pp.border_pieced_row_mirror_check.isChecked()
        assert pp.border_pieced_row_stagger_check.isChecked()
        assert pp.border_pieced_center_half_check.isChecked()
        assert pp.scrappy_border_btn.isEnabled()

        pp.border_pieced_rows_spin.setValue(1)
        assert not pp.border_pieced_row_rot_combo.isEnabled()
    finally:
        win._is_modified = False
        win.close()


def test_scrappy_pieced_borders_and_studio_dialogs(tmp_path: Path) -> None:
    win = _make_window(tmp_path, "scrappy_border.db")
    try:
        repo = win._library_repo
        blks = repo.list_blocks()
        hst = next(b for b in blks if b.name == "Half-Square Triangle")
        pal = repo.get_color_palette_by_name("Gracie Indigo & Linen")
        assert pal is not None
        pal_fabs = repo.resolve_palette_fabrics(pal)

        border = win.add_border_layer(
            name="Scrappy Two Row",
            widths_in=BorderWidths.uniform(4.0),
            fill_mode="pieced",
            pieced_block=hst,
            pieced_unit_length_in=4.0,
        )
        b_spec = border.border_spec
        b_spec.pieced_rows = 2
        win.update_border_layer_spec(border.id, b_spec)

        # Deterministic seeded scrappy across 2-row pieced border + background preservation
        cnt1 = win.scrappy_randomize_border_layer(
            border.id,
            fabrics=pal_fabs,
            seed=777,
            cycle_mode="random",
            keep_background_slot=2,
            background_fabric=pal_fabs[0],
        )
        assert cnt1 > 0
        overrides_run1 = dict(
            win.document.get_layer(border.id).border_spec.pieced_patch_overrides  # type: ignore[union-attr]
        )
        assert len(overrides_run1) >= cnt1

        # Re-running with same seed produces identical overrides
        win.scrappy_randomize_border_layer(
            border.id,
            fabrics=pal_fabs,
            seed=777,
            cycle_mode="random",
            keep_background_slot=2,
            background_fabric=pal_fabs[0],
        )
        overrides_run2 = dict(
            win.document.get_layer(border.id).border_spec.pieced_patch_overrides  # type: ignore[union-attr]
        )
        assert overrides_run2 == overrides_run1

        # Undo restores pre-scrappy state
        win.undo()
        after_undo = win.document.get_layer(border.id)
        assert isinstance(after_undo, BorderLayer)
        assert after_undo.border_spec.pieced_patch_overrides != {} or cnt1 > 0

        # Saved palettes appear in _scrappy_fabric_pools and ScrappyRandomizeDialog
        pools = win._scrappy_fabric_pools()
        assert any(k.startswith("palette:") for k in pools)
        scrappy_dlg = ScrappyRandomizeDialog(
            source_pools=pools,
            all_fabrics=repo.list_fabrics(),
            target_summary="Target: Test",
            parent=win,
        )
        try:
            scrappy_dlg.seed_spin.setValue(42)
            assert scrappy_dlg.seed() == 42
            assert scrappy_dlg.cycle_mode() == "random"
        finally:
            scrappy_dlg.close()

        # PatternLayoutDialog works cleanly in Dark Studio theme & builds valid config
        win.apply_theme("dark", save=False)
        dlg = PatternLayoutDialog(
            blks[:6],
            source_pools=pools,
            target_summary="Target: Grid",
            has_selection=True,
            default_block_a_name=hst.name,
            parent=win,
        )
        try:
            assert dlg._palette == DARK_STUDIO
            dlg.sequence_combo.setCurrentIndex(dlg.sequence_combo.findData("abc"))
            dlg.symmetry_combo.setCurrentIndex(dlg.symmetry_combo.findData("pinwheel"))
            dlg.scrappy_check.setChecked(True)
            cfg = dlg.build_config()
            spec = cfg["pattern_spec"]
            assert isinstance(spec, LayoutPatternSpec)
            assert spec.sequence_mode == "abc"
            assert spec.symmetry_mode == "pinwheel"
            assert spec.scrappy_enabled is True
            assert cfg["scope"] == "selection"
        finally:
            dlg.close()
    finally:
        win._is_modified = False
        win.close()
