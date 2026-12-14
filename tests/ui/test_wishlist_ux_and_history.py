from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gracie_blue.models import Fabric, GridLayer, QuiltDocument
from gracie_blue.operations import DocumentHistory
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.fabric_manager import FabricManagerDialog, FabricManagerMode
from gracie_blue.ui.history_panel import HistoryPanelWidget
from gracie_blue.ui.layers_panel import COL_NAME
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.swatch_importer import SwatchTilePreviewWidget


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_palette_and_swatch_preview_zoom_controls(
    qt_app: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        pal = win.palette
        assert pal.fabric_zoom_slider.minimum() == 24
        assert pal.fabric_zoom_slider.maximum() == 96
        assert pal.fabric_zoom_slider.value() == 28
        assert pal.fabric_zoom_label.text() == "28px"

        pal.set_fabric_zoom(72)
        assert pal.fabric_zoom_slider.value() == 72
        assert pal.fabric_zoom_label.text() == "72px"
        assert pal.fabric_list.iconSize().width() == 72

        # Grid mode preserves manual zoom or snaps between defaults
        pal.grid_mode_button.setChecked(True)
        assert pal.fabric_list.gridSize().width() > 72

        # FabricListModel switches from cached thumbnail to full image path above 64px
        src_img = tmp_path / "full_swatch.png"
        thumb_img = tmp_path / "thumb_swatch.png"
        Image.new("RGB", (320, 320), (40, 90, 140)).save(src_img)
        Image.new("RGB", (64, 64), (40, 90, 140)).save(thumb_img)
        fab = Fabric(
            name="High Res Floral",
            color_hex="#285A8C",
            image_path=str(src_img),
            thumb_path=str(thumb_img),
        )
        pal.fabric_model.set_icon_size(32)
        assert pal.fabric_model._source_path_for(fab) == str(thumb_img)
        pal.fabric_model.set_icon_size(80)
        assert pal.fabric_model._source_path_for(fab) == str(src_img)

        # SwatchTilePreviewWidget supports zoom in/out/reset/clamp & wheel zoom
        prev = SwatchTilePreviewWidget()
        prev.set_tile_image(Image.new("RGB", (64, 64), (180, 60, 40)))
        assert prev.zoom_percent() == 100
        prev.zoom_in()
        assert prev.zoom_percent() == 125
        prev.zoom_out()
        prev.zoom_out()
        assert prev.zoom_percent() == 75
        prev.set_zoom(10.0)
        assert prev.zoom_percent() == 300
        prev.set_zoom(0.1)
        assert prev.zoom_percent() == 50
        prev.reset_zoom()
        assert prev.zoom_percent() == 100
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_fabric_manager_gallery_and_stash_zoom(qt_app: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    try:
        dlg = FabricManagerDialog(repo, blocks=repo.list_blocks())
        assert dlg.tile_size_slider.minimum() == 48
        assert dlg.tile_size_slider.maximum() == 180
        dlg.tile_size_slider.setValue(140)
        assert dlg.tile_size_label.text() == "140px"
        assert dlg.gallery_model._icon_size == 118

        dlg.set_mode(FabricManagerMode.STASH)
        dlg._on_zoom_in()
        assert dlg._stash_icon_px == 44
        dlg._on_zoom_fit()
        assert dlg._stash_icon_px == 36
        dlg.close()
    finally:
        repo.close()


def test_layers_and_properties_ux_polish_solo_and_unlock(qt_app: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        g1 = win._document.layers[0]
        g2 = win.add_grid_layer("Top Blocks")
        border = win.add_border_layer(name="Outer Border")
        assert g1.visible and g2.visible and border.visible

        # Non-grid layer gets a crisp type icon while single/multi-grid keeps color badge contract
        top_item = win.layers_panel.tree.topLevelItem(0)
        assert top_item is not None
        assert not top_item.icon(COL_NAME).isNull()

        # Solo hides other layers, double-solo restores visibility, Show All is undoable
        win.solo_layer(g2.id)
        assert win._document.get_layer(g2.id).visible is True
        assert win._document.get_layer(g1.id).visible is False
        assert win._document.get_layer(border.id).visible is False

        win.solo_layer(g2.id)
        assert all(ly.visible for ly in win._document.layers)

        win.set_layer_visible(g1.id, False)
        win.show_all_layers()
        assert all(ly.visible for ly in win._document.layers)
        assert win.undo() is True
        assert win._document.get_layer(g1.id).visible is False
        assert win.redo() is True
        assert win._document.get_layer(g1.id).visible is True

        # Context menu exposes Solo / Show All / Unlock All cleanly
        win.set_layer_locked(g1.id, True)
        win.select_active_layer(g1.id)
        assert win.properties_panel.locked_banner.isHidden() is False
        QTest.mouseClick(win.properties_panel.unlock_banner_btn, Qt.MouseButton.LeftButton)
        assert win._document.get_layer(g1.id).locked is False
        assert win.properties_panel.locked_banner.isHidden() is True

        # Unlock All & Quit summary header check
        win.set_layer_locked(g1.id, True)
        ctx = win.layers_panel.build_layer_context_menu(g1.id)
        assert ctx is not None
        labels = [a.text() for a in ctx.actions() if a.text()]
        assert any("Solo Layer" in t for t in labels)
        assert any("Unlock All Layers" in t for t in labels)
        win.unlock_all_layers()
        assert all(not ly.locked for ly in win._document.layers)

        # Compact Quilt Canvas summary updates in toggle button text
        assert "×" in win.properties_panel.quilt_section.toggle_button.text()
        assert "▾" in win.properties_panel.quilt_section.toggle_button.text()

        # Keyboard shortcuts in Layers tree (Space toggles visibility, Delete/F2 wired)
        win.select_active_layer(g2.id)
        vis_before = win._document.get_layer(g2.id).visible
        space_evt = QKeyEvent(
            QKeyEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier
        )
        win.layers_panel.tree.keyPressEvent(space_evt)
        assert win._document.get_layer(g2.id).visible is (not vis_before)
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_document_history_snapshots_timestamps_trim_and_clear() -> None:
    doc = QuiltDocument(
        width_in=48.0,
        height_in=48.0,
        layers=[GridLayer(id="layer_1", name="Main Grid")],
    )
    hist = DocumentHistory(max_steps=4)
    hist.reset(doc, active_layer_id=doc.layers[0].id, label="Initial State")
    assert hist.entries[0].created_at != ""

    doc.width_in = 54.0
    hist.push(doc, "Resize 54")
    snap = hist.save_snapshot("Midpoint Check")
    assert snap is not None
    assert snap.name == "Midpoint Check"
    assert snap.document.width_in == 54.0

    # Push past max_steps=4 — pinned snapshot must survive overflow and branching
    for w in (60.0, 66.0, 72.0, 78.0):
        doc.width_in = w
        hist.push(doc, f"Resize {int(w)}")
    assert len(hist.entries) == 4
    assert len(hist.snapshots) == 1
    assert hist.snapshots[0].document.width_in == 54.0

    # Restore snapshot pushes an undoable entry
    restored = hist.restore_snapshot(snap.id)
    assert restored is not None
    assert restored.document.width_in == 54.0
    assert restored.label == "Restore Snapshot: Midpoint Check"
    undone = hist.undo()
    assert undone is not None and undone.document.width_in == 78.0

    # Rename entry & snapshot, trim_after, and clear_history (keeping snapshots)
    assert hist.rename_entry(0, "Custom Step") is True
    assert hist.entries[0].label == "Custom Step"
    assert hist.rename_snapshot(snap.id, "Approved Layout") is True
    assert hist.snapshots[0].name == "Approved Layout"

    trimmed = hist.trim_after(1)
    assert trimmed >= 1
    assert len(hist.entries) == 2

    assert hist.clear_history() is True
    assert len(hist.entries) == 1
    assert len(hist.snapshots) == 1
    assert hist.delete_snapshot(snap.id) is True
    assert len(hist.snapshots) == 0


def test_history_panel_filter_snapshots_and_main_window_actions(
    qt_app: QApplication,
) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        win.set_quilt_size(52.0, 52.0)
        snap_id = win.save_history_snapshot("Milestone One")
        assert snap_id is not None
        win.set_quilt_size(64.0, 64.0)

        hp: HistoryPanelWidget = win.history_panel
        assert hp.snapshots_header_btn.isHidden() is False
        assert hp.snapshot_list.count() == 1
        assert "Snapshot" in hp.summary_label.text()

        # Filter preserves UserRole true timeline index even when subset is shown
        hp.filter_edit.setText("Initial")
        assert hp.list_widget.count() == 1
        assert hp.list_widget.item(0).data(Qt.ItemDataRole.UserRole) == 0
        hp.filter_edit.clear()

        # Restore via MainWindow and verify undo reverts it cleanly
        assert win.restore_history_snapshot(snap_id) is True
        assert abs(win._document.width_in - 52.0) < 1e-6
        assert win.undo() is True
        assert abs(win._document.width_in - 64.0) < 1e-6

        # Step context menu + MainWindow rename/trim/clear work cleanly
        menu = hp.build_step_context_menu(1)
        assert menu is not None
        act_texts = [a.text() for a in menu.actions() if a.text()]
        assert "Save Snapshot Here…" in act_texts
        assert "Rename Step…" in act_texts
        assert "Delete States After This" in act_texts

        assert win.rename_history_step(1, "Square 52") is True
        assert win.history.entries[1].label == "Square 52"
        assert win.action_clear_history.isEnabled() is True
        assert win.clear_history() is True
        assert win.action_clear_history.isEnabled() is False
        assert len(win.history.snapshots) == 1

        # Also exercise Ctrl+Wheel zoom on canvas palette list cleanly
        wheel_evt = QWheelEvent(
            QPointF(10, 10),
            QPointF(10, 10),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.ControlModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        before_zoom = win.palette.fabric_zoom_slider.value()
        win.palette.fabric_list.wheelEvent(wheel_evt)
        assert win.palette.fabric_zoom_slider.value() > before_zoom
    finally:
        win._is_modified = False
        win.close()
        repo.close()
