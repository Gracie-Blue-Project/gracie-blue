from __future__ import annotations

import os
import sqlite3
from collections.abc import Generator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gracie_blue.models import CellPlacement, Fabric, GridLayer, StashItem
from gracie_blue.operations import (
    compare_yardage_with_stash,
    deduct_quilt_from_stash,
    estimate_yardage,
)
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import MainWindow, StashManagerDialog, YardageDialog
from gracie_blue.ui.dialogs import create_new_quilt_document


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


@pytest.fixture()
def window(qapp: QApplication) -> Generator[MainWindow]:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    win.show()
    qapp.processEvents()
    yield win
    win._is_modified = False
    win.close()
    repo.close()


def test_sqlite_v2_to_v3_migration_preserves_data_and_adds_stash(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_v2.db"
    # Build a real v2 database and simulate an older schema version before reopening
    repo1 = LibraryRepository(db_file)
    indigo = next(f for f in repo1.list_fabrics() if f.name == "Kona Indigo")
    assert indigo.source_library_id is not None
    repo1.close()

    # Drop v3 tables and set PRAGMA user_version = 2 to prove seamless migration
    conn = sqlite3.connect(str(db_file))
    conn.execute("DROP TABLE IF EXISTS stash_transactions;")
    conn.execute("DROP TABLE IF EXISTS stash_items;")
    conn.execute("PRAGMA user_version = 2;")
    conn.commit()
    conn.close()

    # Reopen with LibraryRepository -> auto-migrates cleanly to current schema (>= v3)
    repo2 = LibraryRepository(db_file)
    version = int(repo2._conn.execute("PRAGMA user_version;").fetchone()[0])
    assert version >= 3
    item = repo2.add_stash_item(
        StashItem(
            fabric_id=indigo.source_library_id,
            cut_kind="yardage",
            width_in=42.0,
            length_in=72.0,
            quantity=1,
            location="Blue Bin",
            prewashed=True,
        )
    )
    assert item.id is not None
    assert repo2.stash_fabric_ids() == {indigo.source_library_id}
    assert repo2.stash_summary_by_fabric()[indigo.source_library_id] == pytest.approx(2.0)
    repo2.close()


def test_stash_crud_area_math_and_reversible_deduction_split() -> None:
    repo = LibraryRepository(":memory:")
    fabrics = {f.name: f for f in repo.list_fabrics()}
    indigo_id = fabrics["Kona Indigo"].source_library_id
    snow_id = fabrics["Kona Snow"].source_library_id
    ochre_id = fabrics["Kona Ochre"].source_library_id
    assert indigo_id is not None and snow_id is not None and ochre_id is not None

    # Add 2 × 1 yd yardage cuts of Indigo, plus 4 Fat Quarters of Snow (~1.0476 yd)
    c_indigo = repo.add_stash_item(
        StashItem(
            fabric_id=indigo_id, cut_kind="yardage", width_in=42.0, length_in=36.0, quantity=2
        )
    )
    c_snow = repo.add_stash_item(
        StashItem(
            fabric_id=snow_id, cut_kind="fat_quarter", width_in=22.0, length_in=18.0, quantity=4
        )
    )
    assert c_indigo.id is not None and c_snow.id is not None
    summary_before = repo.stash_summary_by_fabric()
    assert summary_before[indigo_id] == pytest.approx(2.0)
    assert summary_before[snow_id] == pytest.approx((22.0 * 18.0 * 4) / (42.0 * 36.0))

    # Deduct 1.25 yd of Indigo (should consume 1 whole piece + trim 9" off the 2nd)
    # and 0.50 yd of Snow (should consume 1 whole FQ + split a partial remainder FQ)
    batch_id, txs = repo.deduct_project_from_stash(
        "Star Throw",
        {indigo_id: 1.25, snow_id: 0.50, ochre_id: 1.0},
    )
    assert batch_id
    assert len(txs) == 2  # Ochre had 0 in stash so skipped cleanly
    summary_after = repo.stash_summary_by_fabric()
    assert summary_after[indigo_id] == pytest.approx(0.75, abs=0.01)
    assert summary_after[snow_id] == pytest.approx(summary_before[snow_id] - 0.50, abs=0.01)

    # Revert the batch -> exact original quantities & lengths restored!
    reverted = repo.revert_stash_batch(batch_id)
    assert reverted == 2
    summary_restored = repo.stash_summary_by_fabric()
    assert summary_restored[indigo_id] == pytest.approx(summary_before[indigo_id], abs=1e-4)
    assert summary_restored[snow_id] == pytest.approx(summary_before[snow_id], abs=1e-4)
    restored_indigo = repo.get_stash_item(c_indigo.id)
    restored_snow = repo.get_stash_item(c_snow.id)
    assert restored_indigo is not None and restored_indigo.quantity == 2
    assert restored_indigo.length_in == pytest.approx(36.0)
    assert restored_snow is not None and restored_snow.quantity == 4
    assert restored_snow.length_in == pytest.approx(18.0)

    # Double-reverting same batch is an idempotent no-op
    assert repo.revert_stash_batch(batch_id) == 0
    repo.close()


def test_yardage_stash_cross_check_shopping_list_and_ui_dialogs(
    window: MainWindow,
    tmp_path: Path,
) -> None:
    repo = window._library_repo
    fabrics = {f.name: f for f in repo.list_fabrics()}
    indigo = fabrics["Kona Indigo"]
    snow = fabrics["Kona Snow"]
    ochre = fabrics["Kona Ochre"]
    assert indigo.source_library_id is not None
    assert snow.source_library_id is not None
    assert ochre.source_library_id is not None

    # Put plenty of Indigo (5 yd) and partial Snow (0.25 yd) in stash; leave Ochre unowned
    repo.add_stash_item(
        StashItem(
            fabric_id=indigo.source_library_id,
            cut_kind="yardage",
            width_in=42.0,
            length_in=180.0,
            location="Shelf 1",
        )
    )
    repo.add_stash_item(
        StashItem(
            fabric_id=snow.source_library_id,
            cut_kind="remnant",
            width_in=42.0,
            length_in=9.0,
            location="Scrap Basket",
        )
    )
    window.refresh_stash_indicators()

    # Verify Design-From-Stash ("In My Stash") palette filter & inline stash badge
    in_stash_idx = window.palette.fabric_filter_combo.findData("in_stash")
    assert in_stash_idx >= 0
    window.palette.fabric_filter_combo.setCurrentIndex(in_stash_idx)
    visible = window.palette.visible_fabrics()
    assert {f.name for f in visible} == {"Kona Indigo", "Kona Snow"}
    indigo_row = window.palette.fabric_model.find_row_by_name("Kona Indigo")
    badge_text = str(
        window.palette.fabric_model.data(
            window.palette.fabric_model.index(indigo_row, 0),
            int(Qt.ItemDataRole.DisplayRole),
        )
    )
    assert "[5.00 yd]" in badge_text

    # Build a 4x4 quilt using Indigo, Snow, and Ochre
    doc = create_new_quilt_document(name="Stash Test Quilt", cols=4, rows=4, cell_width_in=10.0)
    solid_blk = repo.get_block_by_name("Solid Square")
    assert solid_blk is not None
    blk_key = doc.ensure_library_block(solid_blk)
    f_indigo = doc.ensure_library_fabric(indigo)
    f_snow = doc.ensure_library_fabric(snow)
    f_ochre = doc.ensure_library_fabric(ochre)
    unlinked_fab = Fabric(name="Mystery Local Print", color_hex="#AA55CC")
    f_unlinked = doc.add_fabric(unlinked_fab)

    layer = doc.layers[0]
    assert isinstance(layer, GridLayer)
    keys = [f_indigo, f_snow, f_ochre, f_unlinked]
    for r in range(4):
        for c in range(4):
            layer.cells[f"{c},{r}"] = CellPlacement(
                block_key=blk_key,
                slot_fabrics={1: keys[r]},
            )

    report = estimate_yardage(doc)
    cross = compare_yardage_with_stash(doc, report, repo)
    assert cross.item_by_fabric_id(f_indigo).status == "sufficient"
    assert cross.item_by_fabric_id(f_indigo).shortfall_yards == 0.0
    assert cross.item_by_fabric_id(f_snow).status == "short"
    assert cross.item_by_fabric_id(f_snow).shortfall_yards > 0.0
    assert cross.item_by_fabric_id(f_ochre).status == "not_owned"
    assert cross.item_by_fabric_id(f_unlinked).status == "unlinked"

    shopping_text = cross.format_shopping_list_text()
    assert "Kona Indigo" not in shopping_text
    assert "Kona Snow" in shopping_text
    assert "Kona Ochre" in shopping_text
    assert "Mystery Local Print" in shopping_text

    # Verify YardageDialog displays 9 stash columns, exports shopping list, and deducts/reverts
    yd_dialog = YardageDialog(doc, parent=window, library_repo=repo)
    assert yd_dialog.table.columnCount() == 9
    assert yd_dialog.table.rowCount() == 4
    shop_file = yd_dialog.export_shopping_list(tmp_path / "shopping.txt")
    assert shop_file.is_file()
    assert "Kona Ochre" in shop_file.read_text(encoding="utf-8")

    indigo_before = repo.stash_summary_by_fabric()[indigo.source_library_id]
    batch_id = yd_dialog.deduct_from_stash()
    assert batch_id
    assert yd_dialog.last_deduction_batch_id == batch_id
    assert repo.stash_summary_by_fabric()[indigo.source_library_id] < indigo_before

    # Undo Last Deduction right from YardageDialog restores Indigo yardage!
    assert yd_dialog.revert_last_deduction() == 2
    assert repo.stash_summary_by_fabric()[indigo.source_library_id] == pytest.approx(indigo_before)
    yd_dialog.close()

    # Verify StashManagerDialog adds a cut via preset, updates, and deletes cleanly
    mgr = StashManagerDialog(repo, initial_fabric_id=ochre.source_library_id, parent=window)
    assert mgr.inventory_table.rowCount() == 2
    # Select Fat Quarter preset and add 2 FQs of Ochre
    fq_idx = next(
        i
        for i in range(mgr.preset_combo.count())
        if "Fat Quarter" in mgr.preset_combo.itemText(i)
    )
    mgr.preset_combo.setCurrentIndex(fq_idx)
    mgr.qty_spin.setValue(2)
    mgr.location_edit.setText("Warm Drawer")
    added = mgr.add_cut_from_form()
    assert added is not None and added.cut_kind == "fat_quarter"
    assert added.location == "Warm Drawer"
    assert mgr.inventory_table.rowCount() == 3

    # Also test deduct_quilt_from_stash + revert via StashManagerDialog transactions tab
    b_id, _ = deduct_quilt_from_stash(doc, report, repo)
    assert b_id
    mgr.refresh()
    cut_row = next(
        idx
        for idx, tx in enumerate(mgr._visible_transactions)
        if tx.batch_id == b_id and tx.reason == "project_cut"
    )
    mgr.tx_table.selectRow(cut_row)
    assert mgr.revert_selected_batch() >= 2
    mgr.close()
