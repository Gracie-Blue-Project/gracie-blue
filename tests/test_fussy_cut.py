from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image, ImageDraw
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    CellPlacement,
    Fabric,
    FloatingBlock,
    FPPLayer,
    FPPPiece,
    FPPSection,
    FreeformLayer,
    FreeformPolygon,
    FussyCutTransform,
    GridLayer,
    GridSpec,
    QuiltDocument,
)
from gracie_blue.storage import LibraryRepository, export_quilt_png, load_project, save_project
from gracie_blue.ui import (
    CanvasTool,
    FussyCutApplyScope,
    FussyCutDialog,
    MainWindow,
    build_fabric_brush,
)


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _make_patterned_swatch(path: Path) -> Path:
    img = Image.new("RGBA", (128, 128), (245, 240, 230, 255))
    draw = ImageDraw.Draw(img)
    # Distinct red circle in top-left quadrant, blue square in center so rotation/offset are visible
    draw.ellipse((8, 8, 44, 44), fill=(200, 50, 50, 255))
    draw.rectangle((48, 48, 80, 80), fill=(35, 75, 160, 255))
    img.save(path)
    return path


def test_fussy_cut_transform_and_project_roundtrip(tmp_path: Path) -> None:
    repo = LibraryRepository(":memory:")
    try:
        star = next(b for b in repo.list_blocks() if b.name == "Sawtooth Star")
        swatch = _make_patterned_swatch(tmp_path / "print.png")
        fab = Fabric(
            name="Test Rose Print",
            color_hex="#F5F0E6",
            image_path=str(swatch),
            swatch_scale_in=4.0,
        )
        doc = QuiltDocument(name="Fussy Cut Roundtrip", width_in=24.0, height_in=24.0)
        fk = doc.add_fabric(fab)
        bk = doc.add_block(star)

        fc_grid = FussyCutTransform(
            offset_x_in=0.75, offset_y_in=-0.5, rotation_deg=45.0, scale=1.25, flip_h=True
        )
        fc_mod = FussyCutTransform(offset_x_in=-1.0, offset_y_in=0.25, rotation_deg=90.0)
        fc_poly = FussyCutTransform(offset_x_in=0.5, offset_y_in=0.5, rotation_deg=180.0, scale=0.8)
        fc_fpp = FussyCutTransform(
            offset_x_in=0.1, offset_y_in=-0.2, rotation_deg=270.0, flip_h=True
        )

        assert not fc_grid.is_identity()
        assert FussyCutTransform().is_identity()

        grid = GridLayer(
            id="grid_1",
            name="Blocks",
            grid_spec=GridSpec(cols=2, rows=2, cell_width_in=12.0, cell_height_in=12.0),
            cells={
                "0,0": CellPlacement(
                    block_key=bk,
                    slot_fabrics={1: fk, 2: fk, 3: fk},
                    fussy_cuts={0: fc_grid},
                )
            },
            modular_blocks=[
                FloatingBlock(
                    id="mb_1",
                    block_key=bk,
                    x_in=18.0,
                    y_in=18.0,
                    width_in=12.0,
                    height_in=12.0,
                    slot_fabrics={1: fk, 2: fk, 3: fk},
                    fussy_cuts={1: fc_mod},
                )
            ],
        )
        freeform = FreeformLayer(
            id="ff_1",
            name="Applique",
            polygons=[
                FreeformPolygon(
                    id="poly_1",
                    points=[(0.0, 0.0), (4.0, 0.0), (2.0, 4.0)],
                    x_in=6.0,
                    y_in=6.0,
                    fabric_id=fk,
                    fussy_cut=fc_poly,
                )
            ],
            blocks=[
                FloatingBlock(
                    id="fb_1",
                    block_key=bk,
                    x_in=12.0,
                    y_in=12.0,
                    width_in=8.0,
                    height_in=8.0,
                    slot_fabrics={1: fk},
                    fussy_cuts={0: fc_mod},
                )
            ],
        )
        fpp = FPPLayer(
            id="fpp_1",
            name="FPP",
            sections=[
                FPPSection(
                    id="sec_a",
                    label="A",
                    x_in=2.0,
                    y_in=2.0,
                    width_in=8.0,
                    height_in=8.0,
                    pieces=[
                        FPPPiece(
                            piece_number=1,
                            points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                            fabric_id=fk,
                            fussy_cut=fc_fpp,
                        )
                    ],
                )
            ],
        )
        doc.add_layer(grid)
        doc.add_layer(freeform)
        doc.add_layer(fpp)

        save_path = tmp_path / "fussy_roundtrip.gracie"
        save_project(doc, save_path)
        reloaded = load_project(save_path)

        r_grid = reloaded.get_layer("grid_1")
        assert isinstance(r_grid, GridLayer)
        assert r_grid.cells["0,0"].fussy_cuts[0] == fc_grid
        assert r_grid.modular_blocks[0].fussy_cuts[1] == fc_mod

        r_ff = reloaded.get_layer("ff_1")
        assert isinstance(r_ff, FreeformLayer)
        assert r_ff.polygons[0].fussy_cut == fc_poly
        assert r_ff.blocks[0].fussy_cuts[0] == fc_mod

        r_fpp = reloaded.get_layer("fpp_1")
        assert isinstance(r_fpp, FPPLayer)
        assert r_fpp.sections[0].pieces[0].fussy_cut == fc_fpp
    finally:
        repo.close()


def test_build_fabric_brush_and_png_export_with_fussy_cut(
    tmp_path: Path, qt_app: QApplication
) -> None:
    swatch = _make_patterned_swatch(tmp_path / "motif.png")
    fab = Fabric(name="Motif", color_hex="#F5F0E6", image_path=str(swatch), swatch_scale_in=4.0)

    plain_brush = build_fabric_brush(fab, units_per_inch=24.0)
    fc = FussyCutTransform(
        offset_x_in=1.0, offset_y_in=-0.5, rotation_deg=45.0, scale=1.5, flip_h=True
    )
    fussy_brush = build_fabric_brush(fab, units_per_inch=24.0, fussy_cut=fc, anchor_in=(6.0, 6.0))
    assert fussy_brush.transform() != plain_brush.transform()

    # Export a quilt with fussy-cut patches to PNG and verify non-empty valid image output
    repo = LibraryRepository(":memory:")
    try:
        sq = next(b for b in repo.list_blocks() if b.name == "Solid Square")
        doc = QuiltDocument(name="Fussy Export", width_in=12.0, height_in=6.0)
        fk = doc.add_fabric(fab)
        bk = doc.add_block(sq)
        grid = GridLayer(
            id="g1",
            name="Grid",
            grid_spec=GridSpec(cols=2, rows=1, cell_width_in=6.0, cell_height_in=6.0),
            cells={
                "0,0": CellPlacement(block_key=bk, slot_fabrics={1: fk}),
                "1,0": CellPlacement(
                    block_key=bk,
                    slot_fabrics={1: fk},
                    fussy_cuts={0: fc},
                ),
            },
        )
        doc.add_layer(grid)
        png_path = tmp_path / "fussy_export.png"
        export_quilt_png(doc, png_path, dpi=24)
        assert png_path.is_file()
        with Image.open(png_path) as out_img:
            # Left cell (continuous) and right cell (fussy cut) should render visibly differently
            left_crop = out_img.crop((10, 10, out_img.width // 2 - 10, out_img.height - 10))
            right_crop = out_img.crop(
                (out_img.width // 2 + 10, 10, out_img.width - 10, out_img.height - 10)
            )
            assert left_crop.tobytes() != right_crop.tobytes()
    finally:
        repo.close()


def test_fussy_cut_dialog_drag_controls_swatch_load_and_reset(
    tmp_path: Path, qt_app: QApplication
) -> None:
    swatch = _make_patterned_swatch(tmp_path / "floral.png")
    solid_fab = Fabric(name="Kona Indigo", color_hex="#2B4C7E")
    patch_pts = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]

    dlg = FussyCutDialog(fabric=solid_fab, patch_points_in=patch_pts, dark_mode=True)
    dlg.show()
    qt_app.processEvents()

    # Solid fabric displays guidance note until a print swatch is loaded
    assert dlg.solid_note_label.isVisible() is True
    assert dlg.load_print_image(str(swatch)) is True
    assert dlg.fabric_image_changed is True
    assert dlg.updated_fabric.image_path == str(swatch)
    assert dlg.solid_note_label.isVisible() is False

    # Dragging in the preview window updates offset_x / offset_y spins live
    p0 = QPointF(200.0, 200.0)
    p1 = QPointF(240.0, 180.0)
    left = Qt.MouseButton.LeftButton
    none = Qt.MouseButton.NoButton
    mods = Qt.KeyboardModifier.NoModifier
    dlg.preview.mousePressEvent(
        QMouseEvent(QMouseEvent.Type.MouseButtonPress, p0, p0, left, left, mods)
    )
    dlg.preview.mouseMoveEvent(
        QMouseEvent(QMouseEvent.Type.MouseMove, p1, p1, none, left, mods)
    )
    dlg.preview.mouseReleaseEvent(
        QMouseEvent(QMouseEvent.Type.MouseButtonRelease, p1, p1, left, none, mods)
    )
    assert dlg.offset_x_spin.value() > 0.0
    assert dlg.offset_y_spin.value() < 0.0

    # Rotation, scale, flip controls update result transform cleanly
    dlg.rotation_spin.setValue(45.0)
    dlg.scale_spin.setValue(140.0)
    dlg.flip_h_check.setChecked(True)
    res = dlg.result_transform()
    assert res is not None
    assert res.rotation_deg == pytest.approx(45.0)
    assert res.scale == pytest.approx(1.4)
    assert res.flip_h is True

    # Reset to Continuous sets result_transform() to None
    dlg._on_reset_continuous()
    assert dlg.reset_to_continuous is True
    assert dlg.result_transform() is None
    dlg.close()


def test_main_window_fussy_cut_mode_scopes_and_undo(tmp_path: Path, qt_app: QApplication) -> None:
    repo = LibraryRepository(tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        # Activate via menu action
        win.action_fussy_cut_mode.trigger()
        assert win.canvas.active_tool == CanvasTool.RECOLOR
        assert win.tool_options.fussy_cut_mode_enabled() is True

        # Place two Sawtooth Star blocks with the same fabric on the default grid
        layer = win.canvas.active_grid_layer()
        assert isinstance(layer, GridLayer)
        star = next(b for b in repo.list_blocks() if b.name == "Sawtooth Star")
        fab_a = repo.list_fabrics()[0]
        fab_b = repo.list_fabrics()[1]
        bk = win._document.ensure_library_block(star)
        fk_a = win._document.ensure_library_fabric(fab_a)
        fk_b = win._document.ensure_library_fabric(fab_b)
        layer.cells["0,0"] = CellPlacement(block_key=bk, slot_fabrics={1: fk_a, 2: fk_b, 3: fk_a})
        layer.cells["1,0"] = CellPlacement(block_key=bk, slot_fabrics={1: fk_a, 2: fk_b, 3: fk_a})
        win._mark_modified_and_redraw("Place Stars")

        fc = FussyCutTransform(offset_x_in=0.5, offset_y_in=-0.5, rotation_deg=30.0)

        # 1. Single patch scope
        assert win.apply_fussy_cut_grid_patch(
            layer.id, "0,0", 0, fc, scope=FussyCutApplyScope.PATCH
        ) == 1
        assert 0 in layer.cells["0,0"].fussy_cuts
        assert 0 not in layer.cells["1,0"].fussy_cuts

        # Undo removes the fussy cut cleanly
        win.action_undo.trigger()
        layer = win.canvas.active_grid_layer()
        assert isinstance(layer, GridLayer)
        assert 0 not in layer.cells["0,0"].fussy_cuts

        # 2. Same patch in matching blocks scope applies to BOTH cells at once
        assert win.apply_fussy_cut_grid_patch(
            layer.id, "0,0", 0, fc, scope=FussyCutApplyScope.SAME_BLOCK_PATCH
        ) == 2
        assert layer.cells["0,0"].fussy_cuts[0] == fc
        assert layer.cells["1,0"].fussy_cuts[0] == fc

        # 3. Reset to continuous (None) clears both
        assert win.apply_fussy_cut_grid_patch(
            layer.id, "0,0", 0, None, scope=FussyCutApplyScope.SAME_BLOCK_PATCH
        ) == 2
        assert 0 not in layer.cells["0,0"].fussy_cuts
        assert 0 not in layer.cells["1,0"].fussy_cuts
    finally:
        win._is_modified = False
        win.close()
        repo.close()
