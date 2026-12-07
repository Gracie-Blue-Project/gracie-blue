from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    ModularGrid,
    create_grid_geometry,
    is_modular_grid,
    snap_modular_block_position,
    snap_modular_block_size,
)
from gracie_blue.geometry.grid import RectBounds
from gracie_blue.models import (
    CellPlacement,
    Fabric,
    FloatingBlock,
    GridLayer,
    GridSpec,
    QuiltDocument,
)
from gracie_blue.operations import (
    FloatingBlockPatchTarget,
    RecolorScope,
    apply_colorway,
    compute_on_point_setting_triangles,
    compute_quilt_value_distribution,
    estimate_yardage,
    extract_hero_print_palette,
    recolor,
    save_colorway,
)
from gracie_blue.storage import (
    LibraryRepository,
    SwatchStore,
    export_pattern_summary_pdf,
    export_quilt_png,
    export_quilt_svg,
    load_project,
    save_project,
)
from gracie_blue.ui import (
    CanvasTool,
    HeroPaletteDialog,
    MainWindow,
    ValueDistributionBarWidget,
    YardageDialog,
)
from gracie_blue.ui.canvas import FloatingBlockPatchGraphicsItem


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture
def window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    repo = LibraryRepository(tmp_path / "library.db")
    swatch_store = SwatchStore(tmp_path / "swatches")
    win = MainWindow(library_repo=repo, swatch_store=swatch_store)
    win.show()
    qapp.processEvents()
    yield win
    win._is_modified = False
    win.close()
    repo.close()


# ======================================================================
# 1. On-Point Setting & Corner Triangles (Exact Straight-of-Grain Math)
# ======================================================================


def test_on_point_setting_triangle_exact_math_and_report(tmp_path: Path) -> None:
    repo = LibraryRepository(tmp_path / "lib.db")
    block = repo.get_block_by_name("Nine-Patch")
    assert block is not None
    navy = Fabric(name="Navy", color_hex="#1D3557", width_in=44.0)
    cream = Fabric(name="Cream", color_hex="#F1FAEE", width_in=44.0)

    layer = GridLayer(
        id="on_point_1",
        name="On-Point Top",
        grid_spec=GridSpec(
            grid_type="on_point",
            cols=3,
            rows=3,
            cell_width_in=12.0,
            cell_height_in=12.0,
        ),
        cells={
            "0,0": CellPlacement(block_key="nine_patch", slot_fabrics={1: "navy", 2: "cream"}),
            "1,1": CellPlacement(block_key="nine_patch", slot_fabrics={1: "navy", 2: "cream"}),
        },
    )
    doc = QuiltDocument(
        name="On-Point Sampler",
        width_in=48.0,
        height_in=48.0,
        seam_allowance_in=0.25,
        fabrics={"navy": navy, "cream": cream},
        blocks={"nine_patch": block},
        layers=[layer],
    )

    spec = compute_on_point_setting_triangles(layer, seam_allowance_in=0.25)
    # 12 * sqrt(2) + 1.25 = 18.22056 -> rounds up to nearest 1/8" = 18.25"
    assert spec.side_square_cut_in == pytest.approx(18.25)
    # 12 / sqrt(2) + 0.875 = 9.36028 -> rounds up to nearest 1/8" = 9.375"
    assert spec.corner_square_cut_in == pytest.approx(9.375)
    # 3x3 on-point: 2*(3+3-2) = 8 side triangles -> 2 QST squares; 4 corners -> 2 HST squares
    assert spec.side_triangle_count == 8
    assert spec.side_squares_to_cut == 2
    assert spec.corner_triangle_count == 4
    assert spec.corner_squares_to_cut == 2

    report = estimate_yardage(doc)
    assert len(report.setting_triangle_specs) == 1
    assert report.setting_triangle_specs[0].side_square_cut_in == pytest.approx(18.25)
    text_report = report.format_text_report()
    assert "On-Point Setting & Corner Triangles" in text_report
    assert '18.25"' in text_report
    assert '9.38"' in text_report or '9.375"' in text_report

    # Verify Pattern Summary PDF includes On-Point specs cleanly without error
    pdf_path = tmp_path / "on_point_summary.pdf"
    export_pattern_summary_pdf(doc, pdf_path)
    assert pdf_path.exists() and pdf_path.stat().st_size > 1000
    repo.close()


def test_yardage_dialog_shows_on_point_setting_triangles(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "lib.db")
    block = repo.get_block_by_name("Four-Patch")
    assert block is not None
    doc = QuiltDocument(
        name="On-Point Dialog Check",
        width_in=48.0,
        height_in=48.0,
        fabrics={"blue": Fabric(name="Blue", color_hex="#2563EB")},
        blocks={"fp": block},
        layers=[
            GridLayer(
                id="g1",
                name="On-Point Main",
                grid_spec=GridSpec(
                    grid_type="on_point",
                    cols=3,
                    rows=3,
                    cell_width_in=10.0,
                    cell_height_in=10.0,
                ),
                cells={"0,0": CellPlacement(block_key="fp", slot_fabrics={1: "blue", 2: "blue"})},
            )
        ],
    )
    dlg = YardageDialog(doc)
    qapp.processEvents()
    assert "On-Point Setting" in dlg.summary_label.text()
    dlg.close()
    repo.close()


# ======================================================================
# 2. Live Value Distribution Bar (Light / Medium / Dark %)
# ======================================================================


def test_value_distribution_balanced_and_low_contrast_hints(tmp_path: Path) -> None:
    repo = LibraryRepository(tmp_path / "lib.db")
    solid = repo.get_block_by_name("Solid Square")
    assert solid is not None

    light_fab = Fabric(name="Snow", color_hex="#F8FAFC")
    med_fab = Fabric(name="Slate", color_hex="#64748B")
    dark_fab = Fabric(name="Obsidian", color_hex="#0F172A")

    balanced_doc = QuiltDocument(
        name="Balanced Values",
        width_in=36.0,
        height_in=12.0,
        fabrics={"l": light_fab, "m": med_fab, "d": dark_fab},
        blocks={"solid": solid},
        layers=[
            GridLayer(
                id="g1",
                name="Top",
                grid_spec=GridSpec(cols=3, rows=1, cell_width_in=12.0, cell_height_in=12.0),
                cells={
                    "0,0": CellPlacement(block_key="solid", slot_fabrics={1: "l"}),
                    "1,0": CellPlacement(block_key="solid", slot_fabrics={1: "m"}),
                    "2,0": CellPlacement(block_key="solid", slot_fabrics={1: "d"}),
                },
            )
        ],
    )
    dist = compute_quilt_value_distribution(balanced_doc)
    assert not dist.is_empty
    assert dist.light_pct == pytest.approx(33.3, abs=0.5)
    assert dist.medium_pct == pytest.approx(33.4, abs=0.5)
    assert dist.dark_pct == pytest.approx(33.3, abs=0.5)
    assert "Balanced" in dist.contrast_hint

    # All-medium quilt triggers contrast coaching hint
    flat_doc = QuiltDocument(
        name="All Medium",
        width_in=24.0,
        height_in=12.0,
        fabrics={"m": med_fab},
        blocks={"solid": solid},
        layers=[
            GridLayer(
                id="g1",
                name="Top",
                grid_spec=GridSpec(cols=2, rows=1, cell_width_in=12.0, cell_height_in=12.0),
                cells={
                    "0,0": CellPlacement(block_key="solid", slot_fabrics={1: "m"}),
                    "1,0": CellPlacement(block_key="solid", slot_fabrics={1: "m"}),
                },
            )
        ],
    )
    flat_dist = compute_quilt_value_distribution(flat_doc)
    assert flat_dist.medium_pct == pytest.approx(100.0)
    assert "Heavy medium" in flat_dist.contrast_hint
    repo.close()


def test_value_distribution_bar_widget_and_main_window_toggle(
    window: MainWindow, qapp: QApplication
) -> None:
    assert isinstance(window.value_distribution_bar, ValueDistributionBarWidget)
    assert window.value_distribution_bar.distribution.is_empty

    # Place a block and confirm the value bar updates live
    window.fill_empty_cells_on_active_layer()
    qapp.processEvents()
    assert not window.value_distribution_bar.distribution.is_empty
    total_pct = (
        window.value_distribution_bar.distribution.light_pct
        + window.value_distribution_bar.distribution.medium_pct
        + window.value_distribution_bar.distribution.dark_pct
    )
    assert total_pct == pytest.approx(100.0, abs=0.2)

    # Clicking the bar toggles Grayscale Value Check
    assert not window.action_toggle_grayscale.isChecked()
    window.value_distribution_bar.clicked.emit()
    qapp.processEvents()
    assert window.action_toggle_grayscale.isChecked()


# ======================================================================
# 3. Hero Print -> Matching Palette Extractor
# ======================================================================


def test_hero_print_palette_extractor_image_and_solid_fallback(
    qapp: QApplication, tmp_path: Path
) -> None:
    # Build a synthetic 4-quadrant hero print image: Navy, Coral, Cream, Sage
    img = Image.new("RGB", (80, 80))
    for y in range(80):
        for x in range(80):
            if x < 40 and y < 40:
                img.putpixel((x, y), (25, 45, 95))  # Navy
            elif x >= 40 and y < 40:
                img.putpixel((x, y), (225, 95, 85))  # Coral
            elif x < 40 and y >= 40:
                img.putpixel((x, y), (245, 240, 225))  # Cream
            else:
                img.putpixel((x, y), (110, 155, 115))  # Sage
    swatch_path = tmp_path / "floral_hero.png"
    img.save(swatch_path)

    hero = Fabric(
        name="Botanical Hero Print",
        color_hex="#6E9B73",
        image_path=str(swatch_path),
        fabric_type="print",
        source_library_id=100,
    )
    library = [
        hero,
        Fabric(name="Kona Navy", color_hex="#192D5F", fabric_type="solid", source_library_id=1),
        Fabric(name="Kona Coral", color_hex="#E15F55", fabric_type="solid", source_library_id=2),
        Fabric(name="Kona Cream", color_hex="#F5F0E1", fabric_type="solid", source_library_id=3),
        Fabric(name="Kona Sage", color_hex="#6E9B73", fabric_type="solid", source_library_id=4),
        Fabric(
            name="Unrelated Neon", color_hex="#FF00FF", fabric_type="solid", source_library_id=5
        ),
    ]

    result = extract_hero_print_palette(
        hero,
        library,
        stash_ids={1, 3},
        num_colors=4,
        solids_only=True,
    )
    assert result.used_image is True
    assert len(result.extracted_colors) == 4
    matched_names = {m.matched_fabric.name for m in result.matches}
    assert matched_names == {"Kona Navy", "Kona Coral", "Kona Cream", "Kona Sage"}
    in_stash_names = {m.matched_fabric.name for m in result.matches if m.in_stash}
    assert in_stash_names == {"Kona Navy", "Kona Cream"}

    # Solid fabric without image falls back cleanly to color-wheel harmony suggestions
    solid_hero = Fabric(name="Ocean Solid", color_hex="#1E6091", fabric_type="solid")
    solid_res = extract_hero_print_palette(solid_hero, library, num_colors=4)
    assert solid_res.used_image is False
    assert len(solid_res.extracted_colors) == 5
    assert len(solid_res.matches) >= 3

    # Verify HeroPaletteDialog renders and emits selection signal
    dlg = HeroPaletteDialog(hero, library, stash_ids={1, 3})
    qapp.processEvents()
    assert dlg.table.rowCount() == len(dlg._result.matches) if dlg._result else False
    emitted: list[str] = []
    dlg.fabric_selected_for_palette.connect(emitted.append)
    dlg.table.selectRow(0)
    dlg._on_select_clicked()
    assert len(emitted) == 1
    assert emitted[0] in {"Kona Navy", "Kona Coral", "Kona Cream", "Kona Sage"}
    dlg.close()


# ======================================================================
# 4. Modular / Mixed-Size Snapping Grid
# ======================================================================


def test_modular_snap_math_enabled_vs_disabled() -> None:
    assert is_modular_grid("modular")
    assert not is_modular_grid("square")

    spec = GridSpec(
        grid_type="modular",
        cols=4,
        rows=4,
        cell_width_in=12.0,
        cell_height_in=12.0,
        snap_blocks_together=True,
        snap_increment_in=1.0,
    )
    geom = create_grid_geometry(spec)
    assert isinstance(geom, ModularGrid)
    assert geom.bounds_in() == RectBounds(0.0, 0.0, 48.0, 48.0)

    # Existing 12"x12" block spanning x=[0, 12], y=[0, 12] (center at 6, 6)
    anchor = FloatingBlock(
        id="mblk_1",
        block_key="nine_patch",
        name="Nine Patch",
        x_in=6.0,
        y_in=6.0,
        width_in=12.0,
        height_in=12.0,
    )

    # Place a 6"x6" block near right edge of anchor (raw left = 12.35 -> raw center = 15.35, 3.2)
    bounds = RectBounds(0.0, 0.0, 48.0, 48.0)
    sx, sy, guides = snap_modular_block_position(
        15.35,
        3.2,
        6.0,
        6.0,
        [anchor],
        bounds=bounds,
        snap_enabled=True,
        snap_increment_in=1.0,
    )
    # Left edge snaps flush to anchor's right edge (x=12 -> cx=15.0)
    # Top edge snaps flush to anchor's top edge (y=0 -> cy=3.0)
    assert sx == pytest.approx(15.0)
    assert sy == pytest.approx(3.0)
    assert len(guides) == 2

    # When snap_enabled=False, raw coordinates pass through untouched with no guides
    fx, fy, free_guides = snap_modular_block_position(
        15.35,
        3.2,
        6.0,
        6.0,
        [anchor],
        bounds=bounds,
        snap_enabled=False,
        snap_increment_in=1.0,
    )
    assert fx == pytest.approx(15.35)
    assert fy == pytest.approx(3.2)
    assert free_guides == []

    # Size snapping
    assert snap_modular_block_size(7.8, 12.2, snap_enabled=True, snap_increment_in=1.0) == (
        8.0,
        12.0,
    )
    assert snap_modular_block_size(7.8, 12.2, snap_enabled=False, snap_increment_in=1.0) == (
        7.8,
        12.2,
    )


def test_modular_grid_end_to_end_workflow(
    window: MainWindow, qapp: QApplication, tmp_path: Path
) -> None:
    # Switch the active grid layer to Modular / Mixed-Size mode
    layer = window.canvas.active_grid_layer()
    assert layer is not None
    layer.grid_spec.grid_type = "modular"
    layer.grid_spec.snap_blocks_together = True
    layer.grid_spec.snap_increment_in = 1.0
    window._sync_grid_mode_ui()
    window.canvas.rebuild_scene()
    qapp.processEvents()

    assert window.tool_options.modular_grid_mode is True
    assert window.tool_options.modular_snap_enabled() is True

    # Place a 12"x12" block near (6.1, 6.2) -> snaps flush to canvas corner (6.0, 6.0)
    b1 = window.place_modular_block(6.1, 6.2, width_in=12.0, height_in=12.0)
    assert b1 is not None
    assert b1.x_in == pytest.approx(6.0)
    assert b1.y_in == pytest.approx(6.0)
    assert b1.width_in == pytest.approx(12.0)

    # Place a 6"x6" block near b1's right seam -> snaps flush at x=15.0 (left=12.0), y=3.0 (top=0.0)
    b2 = window.place_modular_block(15.3, 3.3, width_in=6.0, height_in=6.0)
    assert b2 is not None
    assert b2.x_in == pytest.approx(15.0)
    assert b2.y_in == pytest.approx(3.0)
    assert b2.width_in == pytest.approx(6.0)

    # Uncheck Snap Together and place a 4"x8" block at arbitrary non-snapped coordinates
    window.tool_options.modular_snap_check.setChecked(False)
    qapp.processEvents()
    assert layer.grid_spec.snap_blocks_together is False
    b3 = window.place_modular_block(27.37, 19.63, width_in=4.0, height_in=8.0)
    assert b3 is not None
    assert b3.x_in == pytest.approx(27.37)
    assert b3.y_in == pytest.approx(19.63)
    assert len(layer.modular_blocks) == 3

    # Verify FloatingBlockPatchGraphicsItem rendered for modular blocks & Eyedropper works
    mod_items = [
        item
        for item in window.canvas.scene().items()
        if isinstance(item, FloatingBlockPatchGraphicsItem) and item.layer_id == layer.id
    ]
    assert len(mod_items) >= 3
    sampled_fab, sampled_blk = window.canvas._sample_at_scene_pos(QPointF(6.0, 6.0))
    assert sampled_fab != ""
    assert sampled_blk == b1.block_key

    # Recolor a patch on modular block b2 and confirm it updates cleanly
    all_fabrics = window.palette.all_fabrics()
    alt_fab = all_fabrics[-1]
    alt_key = window._ensure_document_fabric_key(alt_fab)
    res = recolor(
        window.document,
        FloatingBlockPatchTarget(layer_id=layer.id, item_id=b2.id, patch_index=0),
        alt_key,
        RecolorScope.PATCH,
    )
    assert res.changed_count == 1
    assert b2.patch_overrides[0] == alt_key

    # Colorway capture & restore includes modular_blocks
    cw = save_colorway(window.document, "Modular Snapshot")
    assert b2.id in cw.layer_fabric_state[layer.id]["modular_blocks"]
    b2.patch_overrides.clear()
    apply_colorway(window.document, cw.id)
    assert b2.patch_overrides[0] == alt_key

    # Transform (move + rotate) and delete modular block b3 via MainWindow helpers
    window.update_freeform_item_transform(
        layer.id,
        "block",
        b3.id,
        x_in=30.0,
        y_in=20.0,
        scale=1.0,
        rotation_deg=90.0,
    )
    assert b3.x_in == pytest.approx(30.0)
    assert b3.rotation_deg == pytest.approx(90.0)
    assert window.delete_freeform_item(layer.id, "block", b3.id) is True
    assert len(layer.modular_blocks) == 2

    # Yardage estimation includes both the 12" and 6" modular blocks (distinct finished areas)
    report = estimate_yardage(window.document)
    assert sum(e.piece_count for e in report.entries) > 0
    assert report.total_recommended_yards > 0.0
    # 12x12 (144 sq in) + 6x6 (36 sq in) = 180 sq in total finished area across fabrics
    total_finished_area = sum(e.finished_area_sq_in for e in report.entries)
    assert total_finished_area == pytest.approx(180.0, abs=0.5)

    # Save & load .gracie roundtrip preserves modular_blocks and snap settings
    save_path = tmp_path / "modular_quilt.gracie"
    save_project(window.document, save_path)
    loaded = load_project(save_path)
    loaded_layer = loaded.get_layer(layer.id)
    assert isinstance(loaded_layer, GridLayer)
    assert loaded_layer.grid_spec.grid_type == "modular"
    assert loaded_layer.grid_spec.snap_blocks_together is False
    assert len(loaded_layer.modular_blocks) == 2
    assert loaded_layer.modular_blocks[0].width_in == pytest.approx(12.0)
    assert loaded_layer.modular_blocks[1].width_in == pytest.approx(6.0)
    assert loaded_layer.modular_blocks[1].patch_overrides[0] == alt_key

    # Export SVG & PNG cleanly with modular blocks rendered
    svg_path = tmp_path / "modular.svg"
    png_path = tmp_path / "modular.png"
    export_quilt_svg(loaded, svg_path)
    export_quilt_png(loaded, png_path, dpi=24)
    assert svg_path.exists() and "<polygon" in svg_path.read_text(encoding="utf-8")
    assert png_path.exists() and png_path.stat().st_size > 500

    # Verify tool hint updates cleanly for Modular Place mode
    window.set_tool(CanvasTool.PLACE_BLOCK)
    assert "Modular" in window._hint_label.text()
