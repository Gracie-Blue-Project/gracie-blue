from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.geometry import (
    apply_radial_symmetry,
    apply_underlap_bulk_trim,
    boolean_punch_hole,
    boolean_weld_pieces,
    build_preset_motif_piece,
    piece_to_shapely,
    sample_bezier_contour,
    stamp_motif_to_freeform_polygons,
)
from gracie_blue.models import (
    AppliqueMotif,
    Fabric,
    FreeformLayer,
    FreeformPolygon,
    QuiltDocument,
)
from gracie_blue.storage import (
    CURRENT_LIBRARY_SCHEMA_VERSION,
    LibraryRepository,
    build_quilt_svg,
    export_applique_templates_pdf,
    export_motif_pack,
    import_motif_pack,
    load_project,
    save_project,
)
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.motif_designer import AppliqueMotifDesignerDialog


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_motif_bezier_booleans_symmetry_and_underlap_trim() -> None:
    circle = build_preset_motif_piece("circle", cx=0.5, cy=0.5, rx=0.35, ry=0.35, color_slot=1)
    pts = sample_bezier_contour(circle.anchors, samples_per_segment=10)
    assert len(pts) == 40
    assert piece_to_shapely(circle).area == pytest.approx(3.14159 * 0.35 * 0.35, rel=0.05)

    # Radial symmetry + Weld (overlapping petals merge cleanly into 1 silhouette)
    petal = build_preset_motif_piece("petal", cx=0.5, cy=0.36, rx=0.22, ry=0.22, color_slot=2)
    radial = apply_radial_symmetry([petal], {petal.id}, folds=4)
    assert len(radial) == 4
    welded = boolean_weld_pieces(radial, {p.id for p in radial})
    assert len(welded) == 1

    # Punch Hole creates an interior ring
    outer = build_preset_motif_piece(
        "circle", cx=0.5, cy=0.5, rx=0.35, ry=0.35, color_slot=1, z_order=0
    )
    cutter = build_preset_motif_piece(
        "circle", cx=0.5, cy=0.5, rx=0.15, ry=0.15, color_slot=2, z_order=1
    )
    punched = boolean_punch_hole([outer, cutter], cutter.id)
    assert len(punched) == 1
    assert len(punched[0].holes) == 1

    # Trim Underlap Bulk removes hidden inner core from bottom piece while keeping overlap margin
    base = build_preset_motif_piece(
        "circle", cx=0.5, cy=0.5, rx=0.32, ry=0.32, color_slot=1, z_order=0
    )
    top = build_preset_motif_piece(
        "circle", cx=0.5, cy=0.5, rx=0.20, ry=0.20, color_slot=2, z_order=1
    )
    orig_base_area = piece_to_shapely(base).area
    trimmed = apply_underlap_bulk_trim([base, top], overlap_margin_norm=0.03)
    assert len(trimmed) == 2
    assert len(trimmed[0].holes) == 1
    assert piece_to_shapely(trimmed[0]).area < orig_base_area
    assert piece_to_shapely(trimmed[1]).area == pytest.approx(piece_to_shapely(top).area, rel=1e-4)


def test_library_v6_motif_pack_project_io_svg_and_applique_pdf(tmp_path: Path) -> None:
    assert CURRENT_LIBRARY_SCHEMA_VERSION == 6
    with LibraryRepository(":memory:") as repo:
        motifs = repo.list_motifs()
        assert len(motifs) == 6
        halo = repo.get_motif_by_name("Scalloped Halo Frame")
        assert halo is not None
        assert any(p.holes for p in halo.pieces)

        pack_path = export_motif_pack(motifs, tmp_path / "motifs.graciemotif")
        imported = import_motif_pack(pack_path)
        assert len(imported) == 6
        assert any(p.holes for m in imported for p in m.pieces)

    # Stamp halo onto FreeformLayer -> .gracie round-trip -> SVG & Applique PDF with holes
    fab1 = Fabric(name="Rose Red", color_hex="#9E1B32")
    fab2 = Fabric(name="Gold", color_hex="#C88A2B")
    polys = stamp_motif_to_freeform_polygons(
        halo,
        x_in=12.0,
        y_in=12.0,
        width_in=10.0,
        height_in=10.0,
        slot_fabrics={1: "red", 3: "gold"},
    )
    assert any(p.holes for p in polys)
    assert len({p.motif_group_id for p in polys}) == 1

    doc = QuiltDocument(
        name="Motif Hole Export Test",
        width_in=24.0,
        height_in=24.0,
        fabrics={"red": fab1, "gold": fab2},
        layers=[FreeformLayer(id="ff_1", name="Appliqué", polygons=polys)],
    )
    proj = tmp_path / "motif_holes.gracie"
    save_project(doc, proj)
    reloaded = load_project(proj)
    assert isinstance(reloaded.layers[0], FreeformLayer)
    assert any(isinstance(p, FreeformPolygon) and p.holes for p in reloaded.layers[0].polygons)

    svg = build_quilt_svg(reloaded)
    assert 'fill-rule="evenodd"' in svg

    fusible_pages = export_applique_templates_pdf(
        reloaded, tmp_path / "fusible.pdf", mode="fusible"
    )
    nt_pages = export_applique_templates_pdf(
        reloaded, tmp_path / "needle_turn.pdf", mode="needle_turn", turn_under_in=0.1875
    )
    assert fusible_pages >= 2
    assert nt_pages >= 2


def test_ui_motif_designer_dialog_and_main_window_dock(qapp: QApplication) -> None:
    dlg = AppliqueMotifDesignerDialog()
    try:
        p1 = dlg.add_preset("circle")
        dlg.set_active_slot(2)
        p2 = dlg.add_preset("circle")
        # Shrink second circle strictly inside first so punching produces a single clean ring hole
        dlg._pieces[1] = build_preset_motif_piece(
            "circle", cx=0.5, cy=0.5, rx=0.10, ry=0.10, color_slot=2, z_order=1
        )
        p2 = dlg._pieces[1]
        dlg._sync_views()
        assert len(dlg.canvas.pieces()) == 2
        dlg.canvas.set_selected_ids({p1.id, p2.id})
        dlg.punch_hole_with_selected()
        assert len(dlg.canvas.pieces()) == 1
        assert len(dlg.canvas.pieces()[0].holes) == 1
        dlg.undo()
        assert len(dlg.canvas.pieces()) == 2
        dlg.redo()
        assert len(dlg.canvas.pieces()) == 1
        snap = dlg.build_motif_snapshot()
        assert isinstance(snap, AppliqueMotif)
        assert len(snap.pieces) == 1
    finally:
        dlg.close()

    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        win.show()
        qapp.processEvents()
        assert win.palette.motifs_tab.motif_list.count() == 6
        assert win.motifs_dock.isVisible() or not win.motifs_dock.isHidden()
        assert win.palette.motifs_tab.select_motif_by_name("Scalloped Halo Frame")
        stamped = win.stamp_motif_to_active_canvas()
        assert len(stamped) >= 2
        assert any(p.holes for p in stamped)
        assert win.palette.upper_tabs.count() == 2
    finally:
        win._is_modified = False
        win.close()
        repo.close()
