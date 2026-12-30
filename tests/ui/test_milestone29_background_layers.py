from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from gracie_blue.models import (
    DEFAULT_CANVAS_COLOR_HEX,
    CanvasBackgroundSpec,
    Fabric,
    FreeformLayer,
    FreeformPolygon,
    QuiltDocument,
)
from gracie_blue.operations import (
    apply_colorway,
    estimate_yardage,
    save_colorway,
    swap_fabric_in_document,
)
from gracie_blue.storage import (
    deserialize_document,
    load_project,
    save_project,
    serialize_document,
)
from gracie_blue.storage.export._render import _collect_render_groups
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.main_window import MainWindow


def test_canvas_background_spec_persistence_and_legacy_migration(tmp_path: Path) -> None:
    fab = Fabric(name="Natural Linen", color_hex="#E8E4DA", width_in=44.0)
    doc = QuiltDocument(
        name="Backdrop Test",
        width_in=40.0,
        height_in=50.0,
        fabrics={"linen": fab},
        canvas_background=CanvasBackgroundSpec(
            mode="fabric",
            color_hex="#DDEEFF",
            fabric_id="linen",
            include_in_yardage=True,
        ),
        layers=[
            FreeformLayer(
                id="ff_1",
                name="Motifs",
                polygons=[FreeformPolygon(id="p1", points=[(4, 4), (10, 4), (7, 12)])],
            )
        ],
    )
    proj_path = tmp_path / "backdrop.gracie"
    save_project(doc, proj_path)
    loaded = load_project(proj_path)
    assert loaded.canvas_background.mode == "fabric"
    assert loaded.canvas_background.color_hex == "#DDEEFF"
    assert loaded.canvas_background.fabric_id == "linen"
    assert loaded.canvas_background.include_in_yardage is True
    assert len(loaded.layers) == 1

    # Invalid mode raises cleanly
    with pytest.raises(ValueError):
        CanvasBackgroundSpec(mode="invalid")  # type: ignore[arg-type]

    # Legacy .gracie JSON with BackgroundLayer auto-migrates without crashing
    raw = serialize_document(doc)
    raw.pop("canvas_background", None)
    raw["layers"].insert(
        0,
        {
            "id": "old_bg",
            "name": "Old BG",
            "type": "background",
            "visible": True,
            "background_spec": {
                "fabric_id": "linen",
                "yardage_mode": "visual_only",
            },
        },
    )
    migrated = deserialize_document(raw)
    assert all(ly.type != "background" for ly in migrated.layers)
    assert migrated.canvas_background.mode == "fabric"
    assert migrated.canvas_background.fabric_id == "linen"
    assert migrated.canvas_background.include_in_yardage is False


def test_canvas_background_yardage_colorways_swap_and_export() -> None:
    fab_a = Fabric(name="Linen", color_hex="#EAE6DC", width_in=42.0)
    fab_b = Fabric(name="Charcoal", color_hex="#2D3748", width_in=42.0)
    doc = QuiltDocument(
        name="Wholecloth Study",
        width_in=36.0,
        height_in=48.0,
        fabrics={"a": fab_a, "b": fab_b},
        canvas_background=CanvasBackgroundSpec(
            mode="fabric", fabric_id="a", include_in_yardage=True
        ),
    )

    # Yardage includes wholecloth fabric when enabled
    rep_yes = estimate_yardage(doc, waste_factor=1.0)
    assert rep_yes.total_piece_count == 1
    assert rep_yes.entries[0].fabric_id == "a"

    # Yardage skips wholecloth when disabled
    doc.canvas_background.include_in_yardage = False
    rep_no = estimate_yardage(doc, waste_factor=1.0)
    assert rep_no.total_piece_count == 0

    # Colorway captures & restores canvas_background
    cw1 = save_colorway(doc, "Light")
    doc.canvas_background.mode = "color"
    doc.canvas_background.color_hex = "#112233"
    cw2 = save_colorway(doc, "Dark Backdrop")
    apply_colorway(doc, cw1.id)
    assert doc.canvas_background.mode == "fabric"
    assert doc.canvas_background.fabric_id == "a"
    apply_colorway(doc, cw2.id)
    assert doc.canvas_background.mode == "color"
    assert doc.canvas_background.color_hex == "#112233"

    # Non-default solid canvas color exports as a background render group
    groups_col = _collect_render_groups(doc)
    assert len(groups_col) == 1
    assert groups_col[0].layer_type == "background"
    assert groups_col[0].polygons[0].fabric is not None
    assert groups_col[0].polygons[0].fabric.color_hex == "#112233"

    # Default color omits empty export group
    doc.canvas_background.color_hex = DEFAULT_CANVAS_COLOR_HEX
    assert _collect_render_groups(doc) == []

    # Global fabric swap updates fabric-mode canvas background
    doc.canvas_background.mode = "fabric"
    doc.canvas_background.fabric_id = "a"
    res = swap_fabric_in_document(doc, "a", "b")
    assert res.changed_count == 1
    assert doc.canvas_background.fabric_id == "b"


def test_canvas_background_ui_controls_and_undo(tmp_path: Path, qapp: QApplication) -> None:
    repo = LibraryRepository(tmp_path / "cb_ui.db")
    win = MainWindow(library_repo=repo)
    win.show()
    qapp.processEvents()

    try:
        props = win.properties_panel
        assert win._document.canvas_background.mode == "color"
        assert props.canvas_bg_color_btn.isVisible() is True
        assert props.canvas_bg_fabric_btn.isVisible() is False

        # Switch to custom color & reset
        win.set_canvas_background(CanvasBackgroundSpec(mode="color", color_hex="#336699"))
        qapp.processEvents()
        assert win._document.canvas_background.color_hex == "#336699"
        assert props.canvas_bg_color_btn.text() == "#336699"

        props.canvas_bg_reset_btn.click()
        qapp.processEvents()
        assert win._document.canvas_background.color_hex == DEFAULT_CANVAS_COLOR_HEX

        # Switch to wholecloth fabric mode via UI combo
        fab_idx = props.canvas_bg_mode_combo.findData("fabric")
        props.canvas_bg_mode_combo.setCurrentIndex(fab_idx)
        qapp.processEvents()
        assert win._document.canvas_background.mode == "fabric"
        assert win._document.canvas_background.fabric_id is not None
        assert props.canvas_bg_fabric_btn.isVisible() is True
        assert props.canvas_bg_yardage_check.isVisible() is True
        assert all(ly.type != "background" for ly in win._document.layers)

        # Undo restores color mode
        win.undo()
        qapp.processEvents()
        assert win._document.canvas_background.mode == "color"
    finally:
        win._is_modified = False
        win.close()
