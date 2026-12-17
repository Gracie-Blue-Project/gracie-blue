from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication, QSplitter

from gracie_blue.geometry import polygon_interior_point, validate_fpp_section_sewing_order
from gracie_blue.models import Fabric, GridLayer
from gracie_blue.operations import (
    FocusRegion,
    PhotoAdjustments,
    apply_fpp_piece_override,
    apply_mosaic_region_override,
    estimate_yardage,
    generate_photo_fpp_pattern,
    generate_photo_mosaic_quilt,
    srgb_to_oklab,
)
from gracie_blue.operations.photo_quilt.color_ops import (
    apply_photo_adjustments,
    build_focus_weight_grid,
)
from gracie_blue.storage import LibraryRepository, SwatchStore, load_project, save_project
from gracie_blue.ui import DARK_STUDIO, MainWindow, PhotoToQuiltDialog


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _make_offgrid_split_photo(path: Path, split_x_norm: float = 0.31) -> Path:
    img = Image.new("RGB", (120, 120))
    arr = np.zeros((120, 120, 3), dtype=np.uint8)
    split_col = round(split_x_norm * 120)
    arr[:, :split_col] = (24, 46, 98)  # Deep navy
    arr[:, split_col:] = (244, 238, 220)  # Warm cream
    img = Image.fromarray(arr, mode="RGB")
    img.save(path)
    return path


def _make_qst_hourglass_photo(path: Path) -> Path:
    """Create a 96x96 (8x8 cells at 12px) graphic photo with 4-triangle QST quadrants."""
    arr = np.zeros((96, 96, 3), dtype=np.uint8)
    cell = 12
    for r in range(8):
        for c in range(8):
            y0, y1 = r * cell, (r + 1) * cell
            x0, x1 = c * cell, (c + 1) * cell
            if (r + c) % 2 == 0:
                for j in range(cell):
                    v = (j + 0.5) / cell
                    for i in range(cell):
                        u = (i + 0.5) / cell
                        if v < u and u + v < 1.0:
                            arr[y0 + j, x0 + i] = (205, 42, 54)  # Top: red
                        elif u >= v and u + v >= 1.0:
                            arr[y0 + j, x0 + i] = (245, 240, 225)  # Right: cream
                        elif v > u and u + v >= 1.0:
                            arr[y0 + j, x0 + i] = (24, 48, 96)  # Bottom: navy
                        else:
                            arr[y0 + j, x0 + i] = (232, 184, 44)  # Left: gold
            else:
                arr[y0:y1, x0:x1] = (42, 108, 72)  # Solid forest green
    Image.fromarray(arr, mode="RGB").save(path)
    return path


def _make_focused_subject_photo(path: Path) -> Path:
    """Photo with a high-contrast geometric subject in (0.25..0.65, 0.25..0.65) and subtle bg."""
    arr = np.zeros((160, 160, 3), dtype=np.uint8)
    # Subtle soft blue-gray background gradient
    for y in range(160):
        arr[y, :, 0] = 148 + (y // 16)
        arr[y, :, 1] = 166 + (y // 20)
        arr[y, :, 2] = 186
    # Sharp multi-color subject inside (40..104, 40..104)
    arr[40:72, 40:72] = (220, 48, 52)
    arr[40:72, 72:104] = (246, 200, 46)
    arr[72:104, 40:72] = (24, 48, 98)
    arr[72:104, 72:104] = (244, 240, 228)
    Image.fromarray(arr, mode="RGB").save(path)
    return path


def test_oklab_color_space_adjustments_and_focus_weights() -> None:
    samples = np.array(
        [
            [0.0, 0.0, 0.0],
            [255.0, 255.0, 255.0],
            [128.0, 128.0, 128.0],
            [240.0, 220.0, 40.0],
            [25.0, 50.0, 140.0],
        ]
    )
    lab = srgb_to_oklab(samples)
    assert lab[0, 0] == pytest.approx(0.0, abs=1e-6)
    assert lab[1, 0] == pytest.approx(1.0, abs=1e-4)
    assert abs(lab[1, 1]) < 1e-4 and abs(lab[1, 2]) < 1e-4
    assert abs(lab[2, 1]) < 1e-4 and abs(lab[2, 2]) < 1e-4
    # Perceptual lightness ordering: white > yellow > mid-gray > navy > black
    assert lab[1, 0] > lab[3, 0] > lab[2, 0] > lab[4, 0] > lab[0, 0]

    # Adjustments + edge-preserving bilateral pre-smooth
    rng = np.random.default_rng(7)
    base = np.full((64, 64, 3), 60, dtype=np.uint8)
    base[:, 32:] = 200
    noisy = np.clip(base.astype(np.int16) + rng.integers(-18, 19, size=base.shape), 0, 255)
    img = Image.fromarray(noisy.astype(np.uint8), mode="RGB")

    smoothed = apply_photo_adjustments(
        img,
        PhotoAdjustments(brightness=1.1, contrast=1.2, saturation=1.0, pre_smooth=2.0),
    )
    arr_in = np.asarray(img, dtype=np.float64)
    arr_out = np.asarray(smoothed, dtype=np.float64)
    # Flat left region variance drops sharply while left-vs-right step stays strong
    assert np.std(arr_out[:, :24]) < np.std(arr_in[:, :24])
    assert float(np.mean(arr_out[:, 40:]) - np.mean(arr_out[:, :24])) > 90.0

    # Focus weight grid (box + brush)
    w = build_focus_weight_grid(
        40,
        40,
        FocusRegion(
            rect_norm=(0.25, 0.25, 0.25, 0.25),
            brush_points=((0.8, 0.8, 0.1),),
            weight=5.0,
        ),
    )
    assert w.shape == (40, 40)
    assert w[0, 0] == pytest.approx(1.0)
    assert w[15, 15] == pytest.approx(5.0)
    assert w[32, 32] == pytest.approx(5.0)


def test_prefix_sum_bsp_off_grid_sharp_split_and_focal_weighting(tmp_path: Path) -> None:
    pool = [
        Fabric(name="Navy", color_hex="#182E62"),
        Fabric(name="Cream", color_hex="#F4EEDC"),
        Fabric(name="Red", color_hex="#DC3034"),
        Fabric(name="Gold", color_hex="#F6C82E"),
        Fabric(name="Mist", color_hex="#9BB0C4"),
    ]
    split_photo = _make_offgrid_split_photo(tmp_path / "split31.png", split_x_norm=0.31)
    res_split = generate_photo_fpp_pattern(
        split_photo,
        pool,
        width_in=12.0,
        height_in=12.0,
        section_mode="grid",
        section_layout="1",
        pieces_per_section=4,
        min_piece_in=0.75,
        max_fabrics=4,
    )
    assert res_split.all_sections_valid is True
    sec = res_split.pattern.sections[0]
    assert len(sec.pieces) == 2
    # Seam line x-coords must snap near 0.31 (not stuck at 0.25 or 0.375)
    interior_xs = [
        pt[0] for piece in sec.pieces for pt in piece.points if 0.05 < pt[0] < 0.95
    ]
    assert interior_xs
    assert all(abs(x - 0.31) <= 0.03 for x in interior_xs), f"Unexpected seam xs: {interior_xs}"

    # Focal weighting allocates detail to the focused subject region
    subj_photo = _make_focused_subject_photo(tmp_path / "subject.png")
    focus = FocusRegion(rect_norm=(0.24, 0.24, 0.44, 0.44), weight=6.0)
    res_focus = generate_photo_fpp_pattern(
        subj_photo,
        pool,
        width_in=24.0,
        height_in=24.0,
        section_mode="organic",
        target_sections=8,
        pieces_per_section=6,
        min_piece_in=0.75,
        max_fabrics=5,
        focus_region=focus,
    )
    assert res_focus.all_sections_valid is True
    inside_focus = 0
    for s in res_focus.pattern.sections:
        val = validate_fpp_section_sewing_order(
            [(p.piece_number, p.points) for p in s.pieces], section_label=s.label
        )
        assert val.is_valid
        for p in s.pieces:
            cx, cy = polygon_interior_point(p.points)
            if 0.24 <= cx <= 0.68 and 0.24 <= cy <= 0.68:
                inside_focus += 1
    assert inside_focus >= 4


def test_expanded_mosaic_styles_qst_brick_hex_yardage_and_roundtrip(tmp_path: Path) -> None:
    pool = [
        Fabric(name="Red", color_hex="#CD2A36"),
        Fabric(name="Cream", color_hex="#F5F0E1"),
        Fabric(name="Navy", color_hex="#183060"),
        Fabric(name="Gold", color_hex="#E8B82C"),
        Fabric(name="Forest", color_hex="#2A6C48"),
    ]
    qst_photo = _make_qst_hourglass_photo(tmp_path / "qst.png")

    # 1. QST style
    res_qst = generate_photo_mosaic_quilt(
        qst_photo,
        pool,
        name="QST Mosaic",
        cols=8,
        rows=8,
        cell_size_in=2.0,
        max_fabrics=5,
        cell_style="qst",
    )
    assert res_qst.qst_cell_count >= 16
    assert res_qst.qst_cell_count + res_qst.hst_cell_count + res_qst.square_cell_count == 64
    rep_qst = estimate_yardage(res_qst.document)
    assert rep_qst.total_piece_count > 64
    assert rep_qst.total_recommended_yards > 0.0
    p_qst = tmp_path / "qst.gracie"
    save_project(res_qst.document, p_qst)
    assert len(load_project(p_qst).layers) == 1

    # 2. Brick / Subway Tile style
    res_brick = generate_photo_mosaic_quilt(
        qst_photo,
        pool,
        name="Brick Mosaic",
        cols=8,
        rows=8,
        cell_size_in=2.0,
        max_fabrics=5,
        cell_style="brick",
    )
    assert res_brick.brick_cell_count == 4 * 8 + 4 * 9  # 4 even rows * 8 + 4 odd rows * 9
    brick_layer = res_brick.document.layers[0]
    assert isinstance(brick_layer, GridLayer)
    assert brick_layer.grid_spec.grid_type == "modular"
    assert len(brick_layer.modular_blocks) == res_brick.brick_cell_count
    rep_brick = estimate_yardage(res_brick.document)
    assert rep_brick.total_piece_count == res_brick.brick_cell_count
    assert rep_brick.total_recommended_yards > 0.0
    p_brick = tmp_path / "brick.gracie"
    save_project(res_brick.document, p_brick)
    loaded_brick = load_project(p_brick)
    assert isinstance(loaded_brick.layers[0], GridLayer)
    assert len(loaded_brick.layers[0].modular_blocks) == res_brick.brick_cell_count

    # 3. Hexagon Mosaic style
    res_hex = generate_photo_mosaic_quilt(
        qst_photo,
        pool,
        name="Hex Mosaic",
        cols=8,
        rows=8,
        cell_size_in=2.0,
        max_fabrics=5,
        cell_style="hex",
    )
    assert res_hex.hex_cell_count >= 48
    hex_layer = res_hex.document.layers[0]
    assert isinstance(hex_layer, GridLayer)
    assert hex_layer.grid_spec.grid_type == "hex"
    assert len(hex_layer.cells) == res_hex.hex_cell_count
    rep_hex = estimate_yardage(res_hex.document)
    assert rep_hex.total_piece_count == res_hex.hex_cell_count
    assert rep_hex.total_recommended_yards > 0.0
    p_hex = tmp_path / "hex.gracie"
    save_project(res_hex.document, p_hex)
    loaded_hex = load_project(p_hex)
    assert isinstance(loaded_hex.layers[0], GridLayer)
    assert len(loaded_hex.layers[0].cells) == res_hex.hex_cell_count


def test_palette_curation_and_region_overrides(tmp_path: Path) -> None:
    from gracie_blue.operations.photo_quilt import _select_best_fabric_subset

    pool = [
        Fabric(name="Navy", color_hex="#182E62"),
        Fabric(name="Cream", color_hex="#F4EEDC"),
        Fabric(name="Gold", color_hex="#F2C84B"),
        Fabric(name="Slate", color_hex="#3A5A9B"),
        Fabric(name="Emerald", color_hex="#237A4B"),
    ]
    photo = _make_offgrid_split_photo(tmp_path / "curate.png", split_x_norm=0.5)

    with Image.open(photo) as im:
        subset = _select_best_fabric_subset(
            im,
            pool,
            max_fabrics=3,
            locked_fabrics=("Emerald",),
            excluded_fabrics=("Navy",),
        )
    subset_names = {f.name for f, _, _ in subset}
    assert "Emerald" in subset_names
    assert "Navy" not in subset_names

    res_cur = generate_photo_mosaic_quilt(
        photo,
        pool,
        cols=6,
        rows=6,
        max_fabrics=3,
        locked_fabrics=("Emerald",),
        excluded_fabrics=("Navy",),
        fabric_swaps={"Cream": "Gold"},
    )
    names = {f.name for f in res_cur.selected_fabrics}
    assert "Navy" not in names
    assert "Gold" in names

    # Artistic non-nearest swap (Cream -> Slate) maps Cream regions directly to Slate
    res_art = generate_photo_mosaic_quilt(
        photo,
        pool,
        cols=6,
        rows=6,
        max_fabrics=3,
        excluded_fabrics=("Navy",),
        fabric_swaps={"Cream": "Slate"},
    )
    assert "Slate" in {f.name for f in res_art.selected_fabrics}

    # Direct single-region mosaic override
    over_mos = apply_mosaic_region_override(res_cur, "0,0", pool[4])
    assert over_mos.fabric_counts.get("Emerald", 0) >= 1

    # Direct single-piece FPP override
    res_fpp = generate_photo_fpp_pattern(
        photo, pool, width_in=12.0, height_in=12.0, section_mode="grid", section_layout="1"
    )
    first_sec = res_fpp.pattern.sections[0]
    first_piece = first_sec.pieces[0]
    over_fpp = apply_fpp_piece_override(
        res_fpp, first_sec.label, first_piece.piece_number, pool[4], fabric_pool=pool
    )
    assert over_fpp.pattern.sections[0].pieces[0].fabric_id == "Emerald"
    assert over_fpp.fabric_counts.get("Emerald", 0) >= 1


def test_photo_studio_v2_ui_textured_preview_split_wipe_curation_and_async_worker(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "lib.db")
    swatch_store = SwatchStore(tmp_path / "swatches")
    win = MainWindow(library_repo=repo, swatch_store=swatch_store)
    win.apply_theme("dark", save=False)

    # Create a real swatch texture PNG and attach to a fabric in the pool
    tex_path = tmp_path / "woven_swatch.png"
    Image.new("RGB", (64, 64), (35, 85, 130)).save(tex_path)
    textured_fab = Fabric(
        name="Textured Indigo",
        color_hex="#235582",
        fabric_type="solid",
        image_path=str(tex_path),
        swatch_scale_in=2.0,
    )
    fabrics = [textured_fab, *repo.list_fabrics()]
    photo = _make_qst_hourglass_photo(tmp_path / "studio_v2.png")

    dlg = PhotoToQuiltDialog(library_fabrics=fabrics, parent=win)
    try:
        assert isinstance(dlg.main_splitter, QSplitter)
        assert isinstance(dlg.preview_splitter, QSplitter)
        assert dlg._palette == DARK_STUDIO

        # Verify all 5 mosaic styles & dithering toggle rule
        assert dlg.mosaic_style_combo.count() == 5
        assert dlg.mosaic_dither_check.isEnabled()
        dlg.mosaic_style_combo.setCurrentIndex(dlg.mosaic_style_combo.findData("qst"))
        assert not dlg.mosaic_dither_check.isEnabled()

        assert dlg.load_photo(str(photo)) is True
        assert dlg.mosaic_result is not None
        assert dlg.result_canvas.polygon_count() > 0

        # Exercise crop / focus box / focus brush controls
        dlg.crop_canvas.set_crop_norm(0.05, 0.05, 0.9, 0.9, emit=False)
        dlg.crop_canvas.set_focus_rect_norm((0.2, 0.2, 0.4, 0.4), emit=False)
        dlg.crop_canvas.add_focus_brush_point(0.5, 0.5, 0.08, emit=False)
        assert dlg.crop_canvas.focus_region().is_active
        dlg.crop_canvas.reset_crop()
        assert dlg.crop_canvas.crop_norm() == (0.0, 0.0, 1.0, 1.0)
        dlg.crop_canvas.clear_focus()
        assert not dlg.crop_canvas.focus_region().is_active

        # Exercise textured QPainter preview toggles + hit test + grab()
        dlg.seams_check.setChecked(False)
        dlg.grayscale_check.setChecked(True)
        dlg.split_wipe_check.setChecked(True)
        dlg.result_canvas.set_wipe_position(0.45)
        dlg.overlay_slider.setValue(35)
        dlg.result_canvas.set_highlighted_fabric(dlg.mosaic_result.selected_fabrics[0].name)
        dlg.result_canvas.resize(360, 360)
        rendered = dlg.result_canvas.grab()
        assert not rendered.isNull()
        hit = dlg.result_canvas.hit_test_region_norm(0.25, 0.25)
        assert hit is not None

        # Exercise direct region reassignment & palette strip curation
        assert dlg.reassign_region(hit[0], textured_fab) is True
        assert dlg.palette_strip.chip_for("Textured Indigo") is not None
        dlg._on_lock_toggled("Textured Indigo", True)
        assert "Textured Indigo" in dlg._locked_fabrics
        dlg._on_exclude_requested(dlg.mosaic_result.selected_fabrics[-1].name)
        assert dlg.palette_strip.reset_excluded_btn is not None
        dlg._on_reset_excluded()
        assert dlg.palette_strip.reset_excluded_btn is None

        # Exercise async QThread worker path (Mosaic + FPP) and cancellation
        dlg.mosaic_cols_spin.setValue(8)
        dlg.mosaic_rows_spin.setValue(8)
        assert dlg.generate_preview(async_run=True) is True
        assert dlg.wait_for_generation(8000) is True
        qapp.processEvents()
        assert dlg.mosaic_result is not None

        dlg.mode_tabs.setCurrentIndex(1)
        assert dlg.generate_preview(async_run=True) is True
        assert dlg.wait_for_generation(8000) is True
        qapp.processEvents()
        assert dlg.fpp_result is not None
        assert dlg.fpp_result.all_sections_valid is True

        # Cancellation safety
        dlg.generate_preview(async_run=True)
        dlg._cancel_active_worker()
        assert not dlg.is_generating()
    finally:
        dlg.close()
        win._is_modified = False
        win.close()
        repo.close()
