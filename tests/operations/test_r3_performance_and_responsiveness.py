"""Regression & invariant tests for R3: Performance & Responsiveness Pass."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication
from shapely.geometry import Polygon

from gracie_blue.geometry import create_grid_geometry
from gracie_blue.geometry.fpp import FPPDesignerState, validate_fpp_section_sewing_order
from gracie_blue.models import CellPlacement, Fabric, GridLayer, GridSpec, QuiltDocument
from gracie_blue.operations.archetypes import build_quilt_from_archetype
from gracie_blue.operations.cut_nesting import CutSheetConfig, build_nested_cut_plan
from gracie_blue.operations.photo_quilt import (
    PhotoAdjustments,
    _select_best_fabric_subset,
    generate_photo_fpp_pattern,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    _bilateral_smooth_rgb,
    kmeans_oklab_weighted,
    srgb_to_oklab,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.storage.starter_catalog import builtin_starter_blocks
from gracie_blue.ui.cutter_export_dialog import ExportCutterSheetsDialog
from gracie_blue.ui.fabric_manager.color_map import FabricColorMapCanvas
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.textures import (
    _PIXMAP_CACHE,
    MAX_PIXMAP_CACHE_ENTRIES,
    clear_texture_cache,
    load_swatch_pixmap,
)


def _assert_no_cut_overlaps(plan_sheets: list) -> None:
    for sh in plan_sheets:
        polys = [Polygon(p.cut_outline_in) for p in sh.pieces]
        for i in range(len(polys)):
            for j in range(i + 1, len(polys)):
                assert polys[i].intersection(polys[j]).area <= 1e-4, (
                    f"Overlap on sheet {sh.global_sheet_number} between "
                    f"{sh.pieces[i].piece_id} and {sh.pieces[j].piece_id}"
                )


def test_cutter_nesting_fast_and_non_overlapping() -> None:
    sampler = build_quilt_from_archetype("classic_sampler")
    t0 = time.perf_counter()
    plan_s = build_nested_cut_plan(sampler, CutSheetConfig())
    elapsed_s = time.perf_counter() - t0
    assert plan_s.total_piece_count == 316
    assert elapsed_s < 5.0
    _assert_no_cut_overlaps(plan_s.sheets)

    repo = LibraryRepository(":memory:")
    try:
        fabrics = repo.list_fabrics()
        pineapple = next(b for b in builtin_starter_blocks() if b.name == "Pineapple (CG)")
        doc = QuiltDocument(name="Stress 36 Pineapples", width_in=60.0, height_in=60.0)
        for i in range(4):
            doc.add_fabric(fabrics[i], f"fab_{i}")
        doc.add_block(pineapple, "pineapple")
        grid = GridLayer(
            id="g1",
            name="Grid",
            grid_spec=GridSpec(
                grid_type="square", cols=6, rows=6, cell_width_in=10.0, cell_height_in=10.0
            ),
        )
        for r in range(6):
            for c in range(6):
                grid.cells[f"{r},{c}"] = CellPlacement(
                    block_key="pineapple",
                    slot_fabrics={1: "fab_0", 2: "fab_1", 3: "fab_2", 4: "fab_3"},
                )
        doc.add_layer(grid)

        t0 = time.perf_counter()
        plan_m = build_nested_cut_plan(doc, CutSheetConfig())
        elapsed_m = time.perf_counter() - t0
        assert plan_m.total_piece_count == 1044
        assert elapsed_m < 15.0
        _assert_no_cut_overlaps(plan_m.sheets)
    finally:
        repo.close()


def test_cutter_export_dialog_overlay_reuses_plan_and_debounce(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    doc = build_quilt_from_archetype("classic_sampler")
    dlg = ExportCutterSheetsDialog(doc, library_repo=repo)
    try:
        initial_plan = dlg.plan()
        assert initial_plan is not None
        assert not dlg._preview_timer.isActive()

        # Toggling visual overlay checkboxes must reuse existing plan without re-nesting
        dlg.score_lines_check.setChecked(not dlg.score_lines_check.isChecked())
        dlg.labels_check.setChecked(not dlg.labels_check.isChecked())
        qapp.processEvents()
        assert dlg._plan is initial_plan
        assert not dlg._preview_timer.isActive()

        # Changing a nesting parameter schedules debounce; plan() flushes immediately
        dlg.kerf_spin.setValue(0.25)
        assert dlg._preview_timer.isActive()
        updated_plan = dlg.plan()
        assert not dlg._preview_timer.isActive()
        assert updated_plan is not initial_plan
        assert updated_plan.config.kerf_spacing_in == 0.25
    finally:
        dlg.close()
        repo.close()


def test_photo_quilt_vectorized_color_ops_and_fpp_large_pool(tmp_path: Path) -> None:
    arr = np.zeros((160, 200, 3), dtype=np.uint8)
    y, x = np.mgrid[0:160, 0:200]
    arr[..., 0] = (x * 255 // 200).astype(np.uint8)
    arr[..., 1] = (y * 255 // 160).astype(np.uint8)
    arr[..., 2] = (((x - 100) ** 2 + (y - 80) ** 2 < 45**2) * 190 + 30).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")

    smoothed = _bilateral_smooth_rgb(img, 1.5)
    assert smoothed.size == img.size
    assert smoothed.mode == "RGB"

    lab = srgb_to_oklab(np.asarray(img, dtype=np.float64)).reshape(-1, 3)
    w = np.ones((lab.shape[0],), dtype=np.float64)
    centers, cw = kmeans_oklab_weighted(lab, w, 8, max_iter=8, seed=0)
    assert centers.dtype == np.float64
    assert cw.dtype == np.float64
    assert 1 <= len(centers) <= 8

    pool = [
        Fabric(
            name=f"Solid {i:03d}",
            color_hex=f"#{(i * 37) % 256:02X}{(i * 73) % 256:02X}{(i * 109) % 256:02X}",
        )
        for i in range(250)
    ]
    subset = _select_best_fabric_subset(img, pool, max_fabrics=10)
    assert len(subset) == 10
    subset_val = _select_best_fabric_subset(img, pool, max_fabrics=10, match_by_value=True)
    assert len(subset_val) == 10

    img_path = tmp_path / "photo.png"
    img.save(img_path)
    res = generate_photo_fpp_pattern(
        img_path,
        pool,
        max_fabrics=10,
        pieces_per_section=8,
        target_sections=6,
        section_mode="organic",
        adjustments=PhotoAdjustments(pre_smooth=1.2),
    )
    assert len(res.pattern.sections) >= 1


def test_fpp_validation_bbox_prefilter_matches_exact() -> None:
    # A 1D strip section (all vertical splits) is straight-line sewable
    st_strip = FPPDesignerState(name="Strip", width_in=12.0, height_in=12.0)
    for i in range(1, 6):
        st_strip.add_split_line((i / 6.0, 0.0), (i / 6.0, 1.0))
    vals_strip = st_strip.validate_all_sections()
    assert vals_strip["A"].is_valid
    assert len(vals_strip["A"].valid_order) == len(st_strip.pieces)

    # A 5x4 grid in a single section has Y-seams and must report a conflict
    st = FPPDesignerState(name="Complex", width_in=12.0, height_in=12.0)
    for i in range(1, 5):
        st.add_split_line((i / 5.0, 0.0), (i / 5.0, 1.0))
    for i in range(1, 4):
        st.add_split_line((0.0, i / 4.0), (1.0, i / 4.0))
    vals = st.validate_all_sections()
    assert "A" in vals
    assert not vals["A"].is_valid

    # Disconnected far-apart pieces must still be detected as invalid
    res = validate_fpp_section_sewing_order(
        [
            (1, [(0.0, 0.0), (0.2, 0.0), (0.2, 0.2), (0.0, 0.2)]),
            (2, [(0.8, 0.8), (1.0, 0.8), (1.0, 1.0), (0.8, 1.0)]),
        ],
        section_label="A",
    )
    assert not res.is_valid


def test_color_map_layout_cache_and_texture_lru_bound(
    qapp: QApplication, tmp_path: Path
) -> None:
    canvas = FabricColorMapCanvas()
    fabs = [
        Fabric(
            source_library_id=i + 1,
            name=f"Fab {i:03d}",
            color_hex=f"#{(i * 29) % 256:02X}{(i * 53) % 256:02X}{(i * 97) % 256:02X}",
            color_hue=float((i * 19) % 360),
            color_value=float((i * 7) % 100),
        )
        for i in range(120)
    ]
    canvas.resize(800, 560)
    canvas.set_fabrics(fabs)
    canvas.grab()
    key_before = canvas._layout_cache_key
    assert key_before is not None

    # Selection & rubber-band updates must preserve the cached layout key
    canvas.set_selected_ids({1, 2, 3})
    canvas.grab()
    assert canvas._layout_cache_key == key_before
    canvas.select_in_rect(QRectF(50, 50, 200, 200))
    canvas.grab()
    assert canvas._layout_cache_key == key_before
    canvas.close()

    # Texture LRU cache must stay bounded at MAX_PIXMAP_CACHE_ENTRIES
    clear_texture_cache()
    try:
        total = MAX_PIXMAP_CACHE_ENTRIES + 20
        for i in range(total):
            p = tmp_path / f"sw_{i:03d}.png"
            Image.new("RGB", (16, 16), (i % 256, (i * 3) % 256, (i * 7) % 256)).save(p)
            pm = load_swatch_pixmap(p)
            assert pm is not None and not pm.isNull()
        assert len(_PIXMAP_CACHE) == MAX_PIXMAP_CACHE_ENTRIES
    finally:
        clear_texture_cache()


def test_drag_paint_fast_path_and_deferred_stash_meter(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    fabrics = repo.list_fabrics()
    doc = QuiltDocument(name="Hex Paint Test", width_in=40.0, height_in=40.0)
    doc.add_fabric(fabrics[0], "f0")
    doc.add_fabric(fabrics[1], "f1")
    grid = GridLayer(
        id="g_hex",
        name="Hex",
        grid_spec=GridSpec(
            grid_type="hex", cell_width_in=4.0, cell_height_in=4.0, fit_to_canvas=True
        ),
    )
    doc.add_layer(grid)
    win = MainWindow(library_repo=repo, document=doc)
    try:
        win.show()
        qapp.processEvents()
        geom = create_grid_geometry(grid.grid_spec)
        keys = list(geom.all_cell_keys())
        assert len(keys) >= 2

        win.palette.select_fabric_by_name(fabrics[0].name)
        win._on_cell_drag_painted(keys[0])
        assert win._stash_meter_timer.isActive()
        win._on_paint_stroke_finished()
        assert not win._stash_meter_timer.isActive()

        # Repainting an existing cell uses the in-place fast path (no scene clear)
        win.palette.select_fabric_by_name(fabrics[1].name)
        item_before = win.canvas._cell_patch_items[(grid.id, keys[0])][0]
        win._on_cell_drag_painted(keys[0])
        item_after = win.canvas._cell_patch_items[(grid.id, keys[0])][0]
        assert item_after is item_before
        assert win._stash_meter_timer.isActive()

        win._on_paint_stroke_finished()
        assert not win._stash_meter_timer.isActive()
    finally:
        win._is_modified = False
        win.close()
        repo.close()
