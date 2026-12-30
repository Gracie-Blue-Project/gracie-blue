from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPolygonF
from PySide6.QtWidgets import QApplication, QGraphicsScene

from gracie_blue.models import (
    CellPlacement,
    Fabric,
    FreeformLayer,
    FreeformPolygon,
    FussyCutTransform,
    GridLayer,
    RectBounds,
)
from gracie_blue.operations.modular_layout import align_canvas_items, distribute_canvas_items
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.canvas.fussy_loupe import (
    build_kaleidoscope_wedge_points,
    compute_fussy_loupe_drag,
    compute_fussy_loupe_wheel,
    paint_fussy_loupe_overlay,
)
from gracie_blue.ui.canvas.smart_guides import (
    compute_canvas_smart_snap,
    render_canvas_smart_guides,
)
from gracie_blue.ui.fussy_cut_dialog import FussyCutDialog
from gracie_blue.ui.main_window import MainWindow


def test_compute_canvas_smart_snap_and_distance_labels(qapp: QApplication) -> None:
    _ = qapp
    canvas_b = RectBounds(0.0, 0.0, 40.0, 40.0)
    # Center of moving item is 19.85 -> snaps right to canvas center 20.0 (+0.15)
    mv = RectBounds(14.85, 5.0, 10.0, 8.0)
    match = compute_canvas_smart_snap(mv, canvas_bounds=canvas_b, sibling_bounds=())
    assert math.isclose(match.snapped_x_in, 15.0, abs_tol=1e-4)
    assert match.guide_lines_in
    assert match.distance_labels

    # Alt/suspend skips snap completely
    unsnapped = compute_canvas_smart_snap(
        mv, canvas_bounds=canvas_b, sibling_bounds=(), suspend=True
    )
    assert unsnapped.dx_in == 0.0
    assert unsnapped.guide_lines_in == ()

    scene = QGraphicsScene()
    items = render_canvas_smart_guides(scene, match, units_per_inch=10.0)
    assert len(items) >= 2


def test_single_item_align_to_canvas_and_distribute() -> None:
    p1 = FreeformPolygon(id="p1", points=[(0, 0), (4, 0), (4, 4), (0, 4)], x_in=2.0, y_in=2.0)
    p2 = FreeformPolygon(id="p2", points=[(0, 0), (4, 0), (4, 4), (0, 4)], x_in=10.0, y_in=2.0)
    p3 = FreeformPolygon(id="p3", points=[(0, 0), (4, 0), (4, 4), (0, 4)], x_in=26.0, y_in=2.0)
    layer = FreeformLayer(id="ff", name="FF", polygons=[p1, p2, p3])
    cb = RectBounds(0.0, 0.0, 40.0, 40.0)

    # Single-item center horizontally in 40" canvas -> left x moves to 18.0" (center 20.0")
    moved = align_canvas_items(layer, [("polygon", "p1")], "center_x", canvas_bounds=cb)
    assert moved == 1
    assert math.isclose(p1.x_in, 18.0, abs_tol=1e-4)

    # Reset p1 and distribute 3 items horizontally between x=2 and x=30
    p1.x_in = 2.0
    d_moved = distribute_canvas_items(
        layer,
        [("polygon", "p1"), ("polygon", "p2"), ("polygon", "p3")],
        "horizontal",
    )
    assert d_moved >= 1
    assert math.isclose(p2.x_in, 14.0, abs_tol=1e-4)


def test_fussy_loupe_helpers_and_kaleidoscope_dialog(qapp: QApplication) -> None:
    fc0 = FussyCutTransform(offset_x_in=0.0, offset_y_in=0.0, scale=1.0, rotation_deg=0.0)
    fc1 = compute_fussy_loupe_drag(fc0, 1.25, -0.5)
    assert (fc1.offset_x_in, fc1.offset_y_in) == (1.25, -0.5)
    fc2 = compute_fussy_loupe_wheel(fc1, 120, shift_held=False)
    assert fc2.scale > 1.0
    fc3 = compute_fussy_loupe_wheel(fc1, 120, shift_held=True)
    assert fc3.rotation_deg == 5.0

    scene = QGraphicsScene()
    fab = Fabric(name="Floral", color_hex="#C026D3")
    qpoly = QPolygonF([QPointF(0, 0), QPointF(40, 0), QPointF(40, 40), QPointF(0, 40)])
    items = paint_fussy_loupe_overlay(
        scene, fabric=fab, patch_poly_scene=qpoly, fussy_cut=fc0, units_per_inch=10.0
    )
    assert len(items) == 3
    w = build_kaleidoscope_wedge_points(QPointF(50, 50), 40.0, 6, 0)
    assert w.size() == 3

    dlg = FussyCutDialog(
        fabric=fab,
        patch_points_in=[(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)],
    )
    dlg.show()
    qapp.processEvents()
    try:
        for mode in ("single", "mirror_4", "spin_4", "kaleid_6", "kaleid_8"):
            idx = dlg.kaleidoscope_combo.findData(mode)
            assert idx >= 0
            dlg.kaleidoscope_combo.setCurrentIndex(idx)
            qapp.processEvents()
            assert dlg.preview._kaleidoscope_mode == mode
    finally:
        dlg.close()


def test_mainwindow_interactive_fussy_cut_loupe_drag_wheel_and_undo(
    tmp_path: Path, qapp: QApplication
) -> None:
    swatch_path = tmp_path / "motif.png"
    img = Image.new("RGB", (64, 64), (240, 236, 224))
    draw = ImageDraw.Draw(img)
    draw.ellipse((16, 16, 48, 48), fill=(192, 38, 211))
    img.save(swatch_path)

    repo = LibraryRepository(tmp_path / "lib.db")
    win = MainWindow(library_repo=repo)
    try:
        win.resize(1280, 800)
        layer = win.canvas.active_grid_layer()
        assert isinstance(layer, GridLayer)
        star = next(b for b in repo.list_blocks() if b.name == "Sawtooth Star")
        print_fab = Fabric(
            name="Floral Print",
            color_hex="#C026D3",
            image_path=str(swatch_path),
            swatch_scale_in=4.0,
        )
        bk = win._document.ensure_library_block(star)
        fk = win._document.add_fabric(print_fab)
        layer.cells["0,0"] = CellPlacement(block_key=bk, slot_fabrics={1: fk, 2: fk, 3: fk})
        win.canvas.rebuild_scene()

        # Enable Fussy Cut Mode -> activates on-canvas loupe
        win.action_fussy_cut_mode.trigger()
        qapp.processEvents()
        assert win.canvas._fussy_loupe_enabled is True

        # Hover over center of cell 0,0 paints the translucent loupe ring overlay
        win.canvas._update_fussy_loupe_hover(win.canvas.inches_to_scene(6.0, 6.0))
        assert len(win.canvas._fussy_loupe_overlay_items) == 3

        # Live drag pans the print transform and records 1 undo step
        assert win.canvas.fussy_loupe_drag_inch_points((6.0, 6.0), (7.5, 5.0)) is True
        fc_map = layer.cells["0,0"].fussy_cuts
        assert fc_map
        pidx, fc = next(iter(fc_map.items()))
        assert math.isclose(fc.offset_x_in, 1.5, abs_tol=1e-3)
        assert math.isclose(fc.offset_y_in, -1.0, abs_tol=1e-3)

        # Wheel scales and Shift+Wheel rotates
        assert win.canvas.fussy_loupe_wheel_at_inch_point((6.0, 6.0), 120, rotate=False) is True
        assert layer.cells["0,0"].fussy_cuts[pidx].scale > 1.0
        assert win.canvas.fussy_loupe_wheel_at_inch_point((6.0, 6.0), 120, rotate=True) is True
        assert math.isclose(layer.cells["0,0"].fussy_cuts[pidx].rotation_deg, 5.0, abs_tol=1e-3)

        # Undo cleanly reverts last wheel step
        win.action_undo.trigger()
        layer = win.canvas.active_grid_layer()
        assert isinstance(layer, GridLayer)
        assert math.isclose(layer.cells["0,0"].fussy_cuts[pidx].rotation_deg, 0.0, abs_tol=1e-3)

        # Disabling Fussy Cut Mode clears overlay
        win.action_fussy_cut_mode.trigger()
        assert win.canvas._fussy_loupe_enabled is False
        assert win.canvas._fussy_loupe_overlay_items == []
    finally:
        win._is_modified = False
        win.close()
        repo.close()
