from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QSplitter

from gracie_blue.models import Fabric, StashItem
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.fabric_manager import FabricManagerDialog, FabricManagerMode
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_fabric_manager_shares_studio_shell_in_light_and_dark(qt_app: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    try:
        blocks = repo.list_blocks()
        for dark in (False, True):
            dlg = FabricManagerDialog(repo, blocks=blocks, dark_mode=dark)
            try:
                assert isinstance(dlg.workspace_splitter, QSplitter)
                assert dlg.workspace_splitter.childrenCollapsible() is False
                for attr in (
                    "tool_badge",
                    "hint_label",
                    "zoom_label",
                    "save_btn",
                    "save_as_new_btn",
                    "use_btn",
                    "cancel_btn",
                    "btn_mode_gallery",
                    "btn_mode_color_map",
                    "btn_mode_compare",
                    "btn_mode_stash",
                    "btn_mode_cleanup",
                ):
                    assert hasattr(dlg, attr), f"Missing {attr}"
                assert dlg.cancel_btn.text() == "Close"
            finally:
                dlg.close()
    finally:
        repo.close()


def test_fabric_manager_single_edit_save_as_new_undo_and_batch_ops(
    qt_app: QApplication,
) -> None:
    repo = LibraryRepository(":memory:", seed=False)
    try:
        f1 = repo.add_fabric(Fabric(name="Alpha Blue", color_hex="#2B4C7E", tags=["cool"]))
        f2 = repo.add_fabric(Fabric(name="Beta Gold", color_hex="#C88A2B", tags=["warm"]))
        f3 = repo.add_fabric(Fabric(name="Gamma Sage", color_hex="#7A9A7E"))
        assert f1.source_library_id and f2.source_library_id and f3.source_library_id

        dlg = FabricManagerDialog(repo, initial_fabric_id=f1.source_library_id)
        dlg.show()
        qt_app.processEvents()
        try:
            # Single edit + Save Changes + Undo/Redo
            dlg.edit_name.setText("Alpha Cobalt")
            dlg.edit_tags.setText("cool, cobalt")
            dlg.edit_favorite_check.setChecked(True)
            saved = dlg._save_current_fabric_edits()
            assert saved is not None
            assert saved.name == "Alpha Cobalt"
            assert saved.is_favorite is True
            assert set(saved.tags) == {"cool", "cobalt"}

            dlg._on_undo()
            reverted = repo.get_fabric(f1.source_library_id)
            assert reverted is not None and reverted.name == "Alpha Blue"
            dlg._on_redo()
            redone = repo.get_fabric(f1.source_library_id)
            assert redone is not None and redone.name == "Alpha Cobalt"

            # Save As New creates an independent copy
            dlg.edit_name.setText("Alpha Cobalt Variant")
            copied = dlg._save_current_as_new()
            assert copied is not None
            assert copied.source_library_id != f1.source_library_id
            assert repo.count_fabrics() == 4

            # Multi-select batch edit + delete
            sm = dlg.gallery_view.selectionModel()
            assert sm is not None
            sm.clearSelection()
            for r in (0, 1):
                sm.select(dlg.gallery_model.index(r, 0), sm.SelectionFlag.Select)
            qt_app.processEvents()
            assert dlg.inspector_stack.currentIndex() == 2

            dlg.chk_batch_mfr.setChecked(True)
            dlg.batch_mfr_edit.setText("Batch Brand")
            dlg.chk_batch_add_tags.setChecked(True)
            dlg.batch_add_tags_edit.setText("batch-tag")
            dlg._on_apply_batch_edits()

            assert repo.get_fabric(f1.source_library_id).manufacturer == "Batch Brand"  # type: ignore[union-attr]
            assert "batch-tag" in repo.get_fabric(f2.source_library_id).tags  # type: ignore[union-attr]

            # Delete 2 selected fabrics cleanly
            deleted_count = dlg.delete_selected_fabrics(confirm=False)
            assert deleted_count == 2
            assert repo.count_fabrics() == 2
        finally:
            dlg._inspector_dirty = False
            dlg.close()
    finally:
        repo.close()


def test_fabric_manager_modes_color_map_compare_stash_and_cleanup(
    qt_app: QApplication,
) -> None:
    repo = LibraryRepository(":memory:", seed=False)
    try:
        a = repo.add_fabric(Fabric(name="Deep Navy", color_hex="#1B2A49", manufacturer="Moda"))
        b = repo.add_fabric(Fabric(name="Deep Navy", color_hex="#1B2A49", manufacturer="Moda"))
        c = repo.add_fabric(Fabric(name="Bright Snow", color_hex="#F7F7F4", manufacturer="Moda"))
        assert a.source_library_id and b.source_library_id and c.source_library_id
        repo.add_stash_item(
            StashItem(
                fabric_id=b.source_library_id,
                cut_kind="yardage",
                width_in=42.0,
                length_in=36.0,
            )
        )

        dlg = FabricManagerDialog(
            repo,
            blocks=repo.list_blocks(),
            initial_fabric_id=a.source_library_id,
        )
        dlg.show()
        qt_app.processEvents()
        try:
            # Color & Value Map modes
            dlg.set_mode(FabricManagerMode.COLOR_MAP)
            dlg.map_layout_combo.setCurrentIndex(1)  # value_columns
            dlg.map_gray_btn.setChecked(True)
            dlg.color_map_canvas.repaint()
            assert dlg.color_map_canvas.layout_mode() == "value_columns"

            # Compare & Audition board
            dlg._pin_fabric_ids([a.source_library_id, c.source_library_id])
            dlg.set_mode(FabricManagerMode.COMPARE)
            dlg.compare_canvas.repaint()
            min_de, pair, val_range = dlg.compare_canvas.contrast_summary()
            assert min_de is not None and min_de > 30.0
            assert pair is not None
            assert val_range is not None and val_range[1] > val_range[0]
            dlg.compare_canvas.cycle_slots(1)

            # Stash View + shorthand add
            dlg.set_mode(FabricManagerMode.STASH)
            dlg.stash_shorthand_edit.setText("2 fq Bright Snow Bin A")
            dlg._on_shorthand_stash_add()
            assert repo.stash_summary_by_fabric().get(c.source_library_id, 0.0) > 0.0

            # Cleanup & Tags: scan + merge duplicate cluster + restore starters
            dlg.set_mode(FabricManagerMode.CLEANUP)
            clusters = dlg.cleanup_widget.scan_duplicates()
            assert len(clusters) == 1
            merged = dlg.cleanup_widget.merge_selected_cluster(cluster_idx=0)
            assert merged == 1
            # Stash from b migrated onto kept cluster fabric
            assert sum(repo.stash_summary_by_fabric().values()) > 1.0

            restored = dlg.cleanup_widget.restore_starters_direct()
            assert restored > 10
        finally:
            dlg._inspector_dirty = False
            dlg.close()
    finally:
        repo.close()


def test_mainwindow_and_palette_fabric_deletion_and_studio_integration(
    qt_app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = LibraryRepository(db_path=tmp_path / "mw_fabrics.db")
    win = MainWindow(library_repo=repo)
    try:
        assert hasattr(win, "action_fabric_manager")
        assert win.action_fabric_manager.shortcut().toString() == "Ctrl+Shift+L"

        # Paint cell (0, 0) with Kona Indigo, then delete Kona Indigo from library
        indigo = next(f for f in repo.list_fabrics() if f.name == "Kona Indigo")
        assert indigo.source_library_id is not None
        win.palette.select_fabric_by_name("Kona Indigo")
        assert win.palette.delete_fabric_button.isEnabled() is True

        layer = win.canvas.active_grid_layer()
        assert layer is not None
        assert win._paint_fabric_cell(layer, "0,0") is True
        assert any(
            f.source_library_id == indigo.source_library_id for f in win._document.fabrics.values()
        )

        monkeypatch.setattr(
            QMessageBox, "question", lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes
        )
        win.palette.delete_fabric_button.click()
        qt_app.processEvents()

        # Deleted from SQLite, yet painted quilt cell retains its detached local snapshot
        assert repo.get_fabric(indigo.source_library_id) is None
        doc_indigos = [f for f in win._document.fabrics.values() if f.name == "Kona Indigo"]
        assert len(doc_indigos) == 1
        assert doc_indigos[0].source_library_id is None

        # Deleting an unused fabric removes it from both library and palette
        ochre = next(f for f in repo.list_fabrics() if f.name == "Kona Ochre")
        assert ochre.source_library_id is not None
        assert win.delete_fabric_from_library(ochre) is True
        assert repo.get_fabric(ochre.source_library_id) is None
        assert all(f.name != "Kona Ochre" for f in win.palette.all_fabrics())

        # Palette Delete key triggers delete_fabric_requested
        butter = next(f for f in repo.list_fabrics() if f.name == "Kona Butter")
        win.palette.select_fabric_by_name("Kona Butter")
        QTest.keyClick(win.palette.fabric_list, Qt.Key.Key_Delete)
        qt_app.processEvents()
        assert repo.get_fabric(butter.source_library_id) is None  # type: ignore[arg-type]

        # FabricManagerDialog Use on Quilt selects fabric and switches to RECOLOR
        snow = next(f for f in repo.list_fabrics() if f.name == "Kona Snow")
        win.set_tool(CanvasTool.SELECT_CELLS)

        def _fake_exec(self: FabricManagerDialog) -> int:
            assert snow.source_library_id is not None
            self.select_fabric_by_id(snow.source_library_id)
            self._on_use_on_quilt()
            return int(FabricManagerDialog.DialogCode.Accepted)

        monkeypatch.setattr(FabricManagerDialog, "exec", _fake_exec)
        win.open_fabric_manager()
        assert win.canvas.active_tool == CanvasTool.RECOLOR
        sel = win.palette.selected_fabric()
        assert sel is not None and sel.name == "Kona Snow"
    finally:
        win._is_modified = False
        win.close()
        repo.close()
