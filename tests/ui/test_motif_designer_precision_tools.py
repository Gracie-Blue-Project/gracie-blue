from __future__ import annotations

import math
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from PySide6.QtCore import QSizeF, Qt
from PySide6.QtGui import QPageSize, QPainter, QPdfWriter, QPen
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry.applique_motif import build_preset_motif_piece, piece_bounds_norm
from gracie_blue.geometry.applique_precision import (
    align_motif_pieces,
    apply_mirror_symmetry,
    build_turn_under_preview_polygons,
    delete_bezier_anchor,
    distribute_motif_pieces,
    duplicate_pieces,
    flip_piece,
    insert_bezier_anchor,
    rotate_pieces_around_anchor,
    scale_pieces_around_anchor,
    selection_bounds_norm,
    svg_shapes_to_motif_pieces,
    toggle_anchor_smooth,
)
from gracie_blue.geometry.drafting_grid import ConstructionItem, DraftingGridSpec, RulerGuide
from gracie_blue.models import AppliqueMotif, Fabric
from gracie_blue.storage import SvgAppliqueShape
from gracie_blue.ui.motif_designer.dialog import AppliqueMotifDesignerDialog


def test_applique_precision_transforms_and_bezier_ops() -> None:
    p1 = build_preset_motif_piece("petal", cx=0.25, cy=0.30, rx=0.10, ry=0.15, color_slot=1)
    assert p1.anchors

    # Flip horizontal mirrors around x=0.5
    fh = flip_piece(p1, vertical=False, origin=(0.5, 0.5))
    b1 = piece_bounds_norm(p1)
    bh = piece_bounds_norm(fh)
    assert math.isclose((b1[0] + b1[2]) * 0.5 + (bh[0] + bh[2]) * 0.5, 1.0, abs_tol=1e-3)

    # Duplicate creates unique IDs shifted by (dx, dy)
    duped, new_ids = duplicate_pieces([p1], {p1.id}, dx=0.1, dy=0.05)
    assert len(duped) == 2 and len(new_ids) == 1
    assert p1.id not in new_ids

    # Mirror symmetry H / V / Both
    mh = apply_mirror_symmetry([p1], {p1.id}, axis="h")
    assert len(mh) == 2
    mb = apply_mirror_symmetry([p1], {p1.id}, axis="both")
    assert len(mb) == 4

    # Scale & rotate around anchor
    scaled = scale_pieces_around_anchor([p1], {p1.id}, 1.5, 1.5, (0.25, 0.30))
    sb = piece_bounds_norm(scaled[0])
    assert (sb[2] - sb[0]) > (b1[2] - b1[0]) * 1.35

    rotated = rotate_pieces_around_anchor([p1], {p1.id}, 90.0, (0.5, 0.5))
    rb = piece_bounds_norm(rotated[0])
    assert abs(((rb[0] + rb[2]) * 0.5) - ((b1[0] + b1[2]) * 0.5)) > 0.1

    # Single-item align to board & 3-item distribute
    aligned = align_motif_pieces([p1], {p1.id}, "center_x")
    ab = piece_bounds_norm(aligned[0])
    assert math.isclose((ab[0] + ab[2]) * 0.5, 0.5, abs_tol=1e-3)

    a = build_preset_motif_piece("circle", cx=0.15, cy=0.5, rx=0.05, ry=0.05)
    b = build_preset_motif_piece("circle", cx=0.30, cy=0.5, rx=0.05, ry=0.05)
    c = build_preset_motif_piece("circle", cx=0.85, cy=0.5, rx=0.05, ry=0.05)
    dist = distribute_motif_pieces([a, b, c], {a.id, b.id, c.id}, "horizontal")
    mid_b = piece_bounds_norm(dist[1])
    assert math.isclose((mid_b[0] + mid_b[2]) * 0.5, 0.5, abs_tol=1e-3)
    assert selection_bounds_norm(dist, {a.id, b.id, c.id}) is not None

    # Bezier node toggle smooth/corner, insert & delete
    orig_n = len(p1.anchors)
    start_smooth = p1.anchors[0].smooth
    toggled = toggle_anchor_smooth(p1, 0)
    assert toggled.anchors[0].smooth is (not start_smooth)
    toggled_back = toggle_anchor_smooth(toggled, 0)
    assert toggled_back.anchors[0].smooth is start_smooth
    if not toggled_back.anchors[0].smooth:
        assert toggled_back.anchors[0].in_dx == 0.0 and toggled_back.anchors[0].out_dx == 0.0

    inserted, idx = insert_bezier_anchor(p1, (0.25, 0.20))
    assert idx >= 0 and len(inserted.anchors) == orig_n + 1
    deleted = delete_bezier_anchor(inserted, idx)
    assert len(deleted.anchors) == orig_n

    # Turn-under preview & SVG shape conversion
    outlines = build_turn_under_preview_polygons([p1], 0.25, width_in=8.0, height_in=8.0)
    assert len(outlines) == 1 and len(outlines[0]) >= 3

    shapes = [
        SvgAppliqueShape(
            name="Leaf A",
            local_points=[(-1.0, 0.0), (0.0, -2.0), (1.0, 0.0), (0.0, 2.0)],
            offset_x_in=0.0,
            offset_y_in=0.0,
            fill_hex="#2E7D32",
        )
    ]
    pieces = svg_shapes_to_motif_pieces(shapes, start_z=2)
    assert len(pieces) == 1 and pieces[0].z_order == 2 and pieces[0].color_slot == 1


def test_motif_designer_precision_dialog_pdf_svg_and_fabrics(
    tmp_path: Path, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "gracie_blue.storage.pdf_import.default_data_dir", lambda: tmp_path / "app_data"
    )
    fab_red = Fabric(name="Cherry Solid", color_hex="#DC2626")
    fab_teal = Fabric(name="Ocean Teal", color_hex="#0D9488")
    existing = AppliqueMotif(name="Existing Motif", default_width_in=12.0, default_height_in=6.0)
    dlg = AppliqueMotifDesignerDialog(initial_motif=existing, fabrics=[fab_red, fab_teal])
    try:
        dlg.show()
        qapp.processEvents()

        # Non-square board aspect ratio follows width/height spins
        board = dlg.canvas._board_rect()
        assert board.width() == pytest.approx(board.height() * 2.0, rel=0.05)

        # All 5 drafting grid modes + ruler guide + construction item repaint cleanly
        for mode in ("rectangular", "inch", "octagonal", "polar", "isometric"):
            dlg.canvas.set_grid_spec(DraftingGridSpec(mode=mode))
            dlg.canvas.repaint()
        dlg.canvas.add_ruler_guide(RulerGuide(id="g1", orientation="v", pos_norm=0.5))
        dlg.canvas._constructions.append(
            ConstructionItem(id="c1", kind="circle", p1=(0.5, 0.5), p2=(0.75, 0.5))
        )
        dlg.canvas.repaint()

        # Add preset, duplicate, flip, mirror, nudge, turn-under preview
        p = dlg.add_preset("heart")
        assert dlg.canvas.selected_ids() == {p.id}
        dlg.duplicate_selected()
        assert len(dlg._pieces) == 2
        dlg.flip_selected(vertical=False)
        dlg.apply_mirror_symmetry_to_selected("h")
        assert len(dlg._pieces) == 3

        b_before = piece_bounds_norm(dlg._pieces[0])
        dlg.canvas.set_selected_ids({dlg._pieces[0].id})
        assert dlg.canvas.nudge_selected(0.25, 0.0) is True
        b_after = piece_bounds_norm(dlg._pieces[0])
        assert b_after[0] > b_before[0]

        dlg.toggle_turn_under_preview(True, allowance_in=0.25)
        assert dlg.canvas._show_turn_under is True
        dlg.canvas.repaint()

        # Real fabric slot assignment & Eyedropper tool
        dlg.set_slot_fabric(3, fab_teal)
        assert dlg.canvas._slot_fabrics[3].name == "Ocean Teal"
        dlg.set_tool("eyedropper")
        dlg.set_tool("construction")
        dlg.set_tool("select")

        # Reference PDF + Sobel edges + Hide toggle
        pdf_path = tmp_path / "applique_ref.pdf"
        writer = QPdfWriter(str(pdf_path))
        writer.setPageSize(QPageSize(QSizeF(8.0, 6.0), QPageSize.Unit.Inch))
        painter = QPainter(writer)
        painter.setPen(QPen(Qt.GlobalColor.black, 3))
        painter.drawEllipse(80, 80, 260, 200)
        painter.end()

        assert dlg.load_reference_image(pdf_path, page_index=0, dpi=100) is True
        assert dlg.canvas.has_reference_image is True
        assert dlg.inspector.ref_edges_check.isEnabled() is True
        dlg.inspector.ref_edges_check.setChecked(True)
        qapp.processEvents()
        assert dlg.canvas._ref_edge_pixmap is not None
        dlg.inspector.hide_ref_btn.setChecked(True)
        assert dlg.canvas._ref_hidden is True

        # Reference PNG also loads cleanly
        png_path = tmp_path / "ref.png"
        im = Image.new("RGB", (120, 120), (255, 255, 255))
        ImageDraw.Draw(im).rectangle((20, 20, 100, 100), outline=(0, 0, 0), width=4)
        im.save(png_path)
        assert dlg.load_reference_image(png_path) is True

        # SVG import adds editable motif pieces
        svg_path = tmp_path / "leaf.svg"
        svg_path.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            '<polygon points="50,10 85,50 50,90 15,50" fill="#2E7D32"/>'
            "</svg>",
            encoding="utf-8",
        )
        imported = dlg.import_svg_file(svg_path)
        assert imported == 1

        # Save As New / Save & Stamp flags
        assert dlg.save_as_new_btn.isVisible() is True
        dlg._on_save_and_stamp()
        assert dlg.stamp_after_save is True
        assert dlg.save_as_new is False
        assert dlg.result_motif() is not None
    finally:
        dlg.close()
