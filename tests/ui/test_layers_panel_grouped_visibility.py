from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTreeWidgetItem

from gracie_blue.operations.archetypes import build_quilt_from_archetype
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.layers_panel_tree import COL_NAME, COL_VISIBLE, ROLE_ITEM_KIND
from gracie_blue.ui.main_window.window import MainWindow


def _find_item_by_id(
    win: MainWindow, item_id: str, kind: str = "layer"
) -> QTreeWidgetItem | None:
    tree = win.layers_panel.tree
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        if top is None:
            continue
        if (
            top.data(COL_NAME, ROLE_ITEM_KIND) == kind
            and top.data(COL_NAME, Qt.ItemDataRole.UserRole) == item_id
        ):
            return top
        for c in range(top.childCount()):
            ch = top.child(c)
            if (
                ch is not None
                and ch.data(COL_NAME, ROLE_ITEM_KIND) == kind
                and ch.data(COL_NAME, Qt.ItemDataRole.UserRole) == item_id
            ):
                return ch
    return None


def _click_visibility_checkbox(win: MainWindow, item: QTreeWidgetItem) -> None:
    tree = win.layers_panel.tree
    tree.scrollToItem(item)
    QApplication.processEvents()
    idx = tree.indexFromItem(item, COL_VISIBLE)
    rect = tree.visualRect(idx)
    QTest.mouseClick(
        tree.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        rect.center(),
    )
    QApplication.processEvents()


def test_grouped_layers_visibility_toggle_no_crash(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "layers_crash.db")
    win = MainWindow(library_repo=repo)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()

    try:
        doc = build_quilt_from_archetype("modern_applique")
        win.load_document(doc)
        grid = win.add_grid_layer("Top Grid")
        qapp.processEvents()

        ff = next(ly for ly in doc.layers if ly.type == "freeform")

        # Group the freeform layer so the tree has active groups alongside a top-level layer
        grp = win.group_layers([ff.id])
        assert grp is not None
        qapp.processEvents()

        # Toggle top-level Grid checkbox 4 times (no SIGSEGV, state flips cleanly)
        expected_grid = grid.visible
        for _ in range(4):
            item = _find_item_by_id(win, grid.id, "layer")
            assert item is not None
            _click_visibility_checkbox(win, item)
            expected_grid = not expected_grid
            assert grid.visible is expected_grid
            assert _find_item_by_id(win, grid.id, "layer") is item

        # Toggle child layer checkbox inside the group 4 times
        expected_ff = ff.visible
        for _ in range(4):
            item = _find_item_by_id(win, ff.id, "layer")
            assert item is not None
            _click_visibility_checkbox(win, item)
            expected_ff = not expected_ff
            assert ff.visible is expected_ff
            assert _find_item_by_id(win, ff.id, "layer") is item

        # Toggle the group folder's own checkbox 4 times
        for _ in range(4):
            prev_ff = ff.visible
            g_item = _find_item_by_id(win, grp.id, "group")
            assert g_item is not None
            _click_visibility_checkbox(win, g_item)
            assert ff.visible is (not prev_ff)
            assert _find_item_by_id(win, grp.id, "group") is g_item
    finally:
        win._is_modified = False
        win.close()
