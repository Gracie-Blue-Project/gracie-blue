"""Regression tests for R2: End-to-End Quilter Workflow & Ergonomics Audit."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFormLayout, QLineEdit, QWidget
from shapely.geometry import Polygon
from shapely.ops import unary_union

from gracie_blue.models import BorderLayer, GridLayer
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.storage.starter_catalog import builtin_starter_blocks
from gracie_blue.ui.cutter_export_dialog import ExportCutterSheetsDialog
from gracie_blue.ui.dialogs import create_new_quilt_document
from gracie_blue.ui.dialogs.yardage import YardageDialog
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.motif_designer.dialog import AppliqueMotifDesignerDialog
from gracie_blue.ui.preflight_dialog import PreflightCheckDialog
from gracie_blue.ui.properties_panel.widgets import sync_form_row_enabled


def test_sync_form_row_enabled_restores_visibility(qapp: QApplication) -> None:
    host = QWidget()
    form = QFormLayout(host)
    field = QLineEdit()
    form.addRow("Field:", field)

    sync_form_row_enabled(form, field, False, hide_when_disabled=True)
    assert not field.isEnabled()
    assert not form.isRowVisible(field)

    sync_form_row_enabled(form, field, False, hide_when_disabled=False)
    assert not field.isEnabled()
    assert form.isRowVisible(field)

    sync_form_row_enabled(form, field, True, hide_when_disabled=True)
    assert field.isEnabled()
    assert form.isRowVisible(field)


def test_grid_and_border_fine_tuning_controls_visibility(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        win.show()
        qapp.processEvents()
        pp = win.properties_panel
        gf = pp._grid_form

        # Default square grid with fit_to_canvas=True: Origin X/Y stay visible (disabled)
        assert pp.grid_fit_canvas_check.isChecked()
        assert gf.isRowVisible(pp.grid_origin_x_spin)
        assert gf.isRowVisible(pp.grid_origin_y_spin)
        assert not pp.grid_origin_x_spin.isEnabled()
        assert not pp.grid_origin_y_spin.isEnabled()

        # Uncheck fit_to_canvas: Origin X/Y become enabled and Fit Quilt button appears
        pp.grid_fit_canvas_check.setChecked(False)
        qapp.processEvents()
        assert pp.grid_origin_x_spin.isEnabled()
        assert pp.grid_origin_y_spin.isEnabled()
        assert gf.isRowVisible(pp.fit_quilt_btn)

        # Switch to hex grid: Fill Width/Height become visible and enabled
        hex_idx = pp.grid_type_combo.findData("hex")
        assert hex_idx >= 0
        pp.grid_type_combo.setCurrentIndex(hex_idx)
        qapp.processEvents()
        assert gf.isRowVisible(pp.grid_fill_w_spin)
        assert gf.isRowVisible(pp.grid_fill_h_spin)
        assert pp.grid_fill_w_spin.isEnabled()

        # Fit to canvas on hex: Fill W/H stay visible (disabled)
        pp.grid_fit_canvas_check.setChecked(True)
        qapp.processEvents()
        assert gf.isRowVisible(pp.grid_fill_w_spin)
        assert not pp.grid_fill_w_spin.isEnabled()

        # Switch to strip, then back to square: Cell Width/Height rows must reappear
        strip_idx = pp.grid_type_combo.findData("strip")
        assert strip_idx >= 0
        pp.grid_type_combo.setCurrentIndex(strip_idx)
        qapp.processEvents()
        assert not gf.isRowVisible(pp.grid_cell_w_spin)

        sq_idx = pp.grid_type_combo.findData("square")
        pp.grid_type_combo.setCurrentIndex(sq_idx)
        qapp.processEvents()
        assert gf.isRowVisible(pp.grid_cell_w_spin)
        assert gf.isRowVisible(pp.grid_cell_h_spin)

        # Switch to modular, then back to square
        mod_idx = pp.grid_type_combo.findData("modular")
        assert mod_idx >= 0
        pp.grid_type_combo.setCurrentIndex(mod_idx)
        qapp.processEvents()
        assert not gf.isRowVisible(pp.grid_cols_spin)
        pp.grid_type_combo.setCurrentIndex(sq_idx)
        qapp.processEvents()
        assert gf.isRowVisible(pp.grid_cols_spin)
        assert gf.isRowVisible(pp.grid_rows_spin)

        # Border Fit to Canvas reappears when detaching from a target grid
        grid_layer = next(ly for ly in win.document.layers if isinstance(ly, GridLayer))
        border = win.add_border_layer(name="Test Border", target_layer_id=grid_layer.id)
        win.select_active_layer(border.id)
        qapp.processEvents()
        assert not pp.border_fit_canvas_check.isEnabled()
        detach_idx = pp.border_target_combo.findData(None)
        assert detach_idx >= 0
        pp.border_target_combo.setCurrentIndex(detach_idx)
        qapp.processEvents()
        assert pp.border_fit_canvas_check.isEnabled()
        assert pp._border_form.isRowVisible(pp.border_fit_canvas_check)
        assert isinstance(win.document.get_layer(border.id), BorderLayer)
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_builtin_blocks_geometry_and_fixes() -> None:
    blocks = builtin_starter_blocks()
    by_name = {b.name: b for b in blocks}
    assert len(blocks) == 52

    for blk in blocks:
        polys = [Polygon(p.points) for p in blk.patches]
        for poly in polys:
            assert poly.is_valid, f"Invalid polygon in {blk.name}"
        if blk.geometry_family == "square":
            assert abs(sum(p.area for p in polys) - 1.0) < 1e-3, blk.name
            assert abs(unary_union(polys).area - 1.0) < 1e-3, blk.name

    # Specific R2 fixes
    assert len(by_name["Square in a Square"].patches) == 5
    assert by_name["Cat's Cradle (CG)"].patches != by_name["Economy Block"].patches

    # Card Trick uses 4 distinct card color slots plus background (slot 2)
    ct_slots = {p.color_slot for p in by_name["Card Trick"].patches}
    assert ct_slots == {1, 2, 3, 4, 5}

    # Bear Paw has 2x2 inner paw pads at r,c in {1,2}..{4,5} adjacent to sashing
    bp_patches = by_name["Bear Paw"].patches
    # Row 1, Col 1..2 center points should be slot 1
    pad_pt = Polygon([(0.2, 0.2), (0.21, 0.2), (0.2, 0.21)]).centroid
    assert any(p.color_slot == 1 and Polygon(p.points).contains(pad_pt) for p in bp_patches)
    # Row 0, Col 0 outer corner should be background slot 2
    corner_pt = Polygon([(0.05, 0.05), (0.06, 0.05), (0.05, 0.06)]).centroid
    assert any(p.color_slot == 2 and Polygon(p.points).contains(corner_pt) for p in bp_patches)

    # Disappearing Nine-Patch has accent slot 3 in outer TR and BL corners
    d9_accent = [p for p in by_name["Disappearing Nine-Patch"].patches if p.color_slot == 3]
    assert len(d9_accent) == 4
    centers = [(Polygon(p.points).centroid.x, Polygon(p.points).centroid.y) for p in d9_accent]
    assert any(x > 0.8 and y < 0.2 for x, y in centers)
    assert any(x < 0.2 and y > 0.8 for x, y in centers)

    # Maple Leaf has stem slot 3 in bottom-left cell
    ml_stems = [p for p in by_name["Maple Leaf"].patches if p.color_slot == 3]
    assert len(ml_stems) == 1
    assert Polygon(ml_stems[0].points).centroid.x < 1.0 / 3.0
    assert Polygon(ml_stems[0].points).centroid.y > 2.0 / 3.0

    # Snail's Trail alternates slot 1 and 2 on outer ring
    st_outer = by_name["Snail's Trail"].patches[:4]
    assert [p.color_slot for p in st_outer] == [1, 2, 1, 2]

    # Hunter's Star (CG) has 4 dark central squares meeting near (0.5, 0.5)
    hs_dark_center = [
        p
        for p in by_name["Hunter's Star (CG)"].patches
        if p.color_slot == 1
        and 0.25 <= Polygon(p.points).centroid.x <= 0.75
        and 0.25 <= Polygon(p.points).centroid.y <= 0.75
        and abs(Polygon(p.points).area - 0.0625) < 1e-4
    ]
    assert len(hs_dark_center) == 4


def test_mainwindow_no_duplicate_shortcuts_and_tab_esc_behavior(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        win.show()
        qapp.processEvents()

        seen: dict[str, list[str]] = {}
        for act in win.findChildren(QAction):
            sc = act.shortcut().toString()
            if sc:
                seen.setdefault(sc, []).append(act.text())
        dups = {k: v for k, v in seen.items() if len(v) > 1}
        assert dups == {}, f"Duplicate shortcuts found: {dups}"
        assert win.action_add_freeform.shortcut().toString() == "Ctrl+Shift+F"
        assert win.action_fpp_designer.shortcut().toString() == "Ctrl+Alt+F"

        # Tab inside name_edit must NOT trigger Design Wall Mode
        win.properties_dock.show()
        win.properties_dock.raise_()
        win.properties_panel.name_edit.setFocus()
        qapp.processEvents()
        QTest.keyClick(win.properties_panel.name_edit, Qt.Key.Key_Tab)
        qapp.processEvents()
        assert not win.design_wall_active

        # Tab inside spinbox must NOT trigger Design Wall Mode
        win.properties_panel.quilt_width_spin.setFocus()
        qapp.processEvents()
        QTest.keyClick(win.properties_panel.quilt_width_spin, Qt.Key.Key_Tab)
        qapp.processEvents()
        assert not win.design_wall_active

        # Tab on canvas toggles Design Wall Mode ON, Esc exits it
        win.canvas.setFocus()
        qapp.processEvents()
        QTest.keyClick(win.canvas, Qt.Key.Key_Tab)
        qapp.processEvents()
        assert win.design_wall_active
        QTest.keyClick(win.canvas, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert not win.design_wall_active
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_motif_designer_shortcuts_and_text_guard(qapp: QApplication) -> None:
    dlg = AppliqueMotifDesignerDialog()
    try:
        dlg.show()
        qapp.processEvents()
        dlg.canvas.setFocus()
        qapp.processEvents()

        piece = dlg.add_preset("circle")
        assert len(dlg._pieces) == 1

        # Tool & slot shortcuts work when not typing
        QTest.keyClick(dlg.canvas, Qt.Key.Key_N)
        qapp.processEvents()
        assert dlg.btn_node.isChecked()

        QTest.keyClick(dlg.canvas, Qt.Key.Key_D)
        qapp.processEvents()
        assert dlg.btn_draw.isChecked()

        QTest.keyClick(dlg.canvas, Qt.Key.Key_P)
        qapp.processEvents()
        assert dlg.btn_paint.isChecked()

        QTest.keyClick(dlg.canvas, Qt.Key.Key_2)
        qapp.processEvents()
        assert dlg._active_slot == 2
        assert dlg.inspector.slot_buttons[2].isChecked()

        QTest.keyClick(dlg.canvas, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert dlg.btn_select.isChecked()

        # Guarded while typing in name_edit
        dlg.inspector.name_edit.setFocus()
        qapp.processEvents()
        QTest.keyClick(dlg.inspector.name_edit, Qt.Key.Key_N)
        QTest.keyClick(dlg.inspector.name_edit, Qt.Key.Key_3)
        qapp.processEvents()
        assert dlg.btn_select.isChecked()
        assert dlg._active_slot == 2

        # Delete removes selected piece when canvas focused
        dlg.canvas.set_selected_ids({piece.id})
        dlg.canvas.setFocus()
        qapp.processEvents()
        QTest.keyClick(dlg.canvas, Qt.Key.Key_Delete)
        qapp.processEvents()
        assert len(dlg._pieces) == 0
    finally:
        dlg.close()


def test_preflight_jump_double_click_and_forwarding(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    doc = create_new_quilt_document()
    grid = next(ly for ly in doc.layers if isinstance(ly, GridLayer))

    pf = PreflightCheckDialog(doc, library_repo=repo)
    try:
        jumped: list[str] = []
        pf.jump_to_layer_requested.connect(jumped.append)
        # Find first row with a layer_id
        target_row = -1
        for r in range(pf.issues_table.rowCount()):
            item = pf.issues_table.item(r, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole):
                target_row = r
                break
        if target_row >= 0:
            pf.issues_table.selectRow(target_row)
            pf.issues_table.itemDoubleClicked.emit(pf.issues_table.item(target_row, 0))
            assert jumped == [grid.id] or len(jumped) == 1
        pf._on_copy()
        assert pf.copy_btn.text() == "Copied!"
    finally:
        pf.close()

    yd = YardageDialog(doc, library_repo=repo)
    ce = ExportCutterSheetsDialog(doc, library_repo=repo)
    try:
        assert hasattr(yd, "jump_to_layer_requested")
        assert hasattr(ce, "jump_to_layer_requested")
    finally:
        yd.close()
        ce.close()
        repo.close()


def test_rename_layer_undoable_and_descriptive_history_labels(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    win = MainWindow(library_repo=repo)
    try:
        base_layer = win.document.layers[0]
        orig_name = base_layer.name

        win.rename_layer(base_layer.id, "Center Medallion")
        assert win.document.get_layer(base_layer.id).name == "Center Medallion"
        assert win.history.entries[-1].label == "Rename Layer: Center Medallion"

        assert win.undo()
        assert win.document.get_layer(base_layer.id).name == orig_name

        # Core layer actions produce descriptive (non-"Edit") labels
        added = win.add_freeform_layer("Appliqué Overlay")
        assert win.history.entries[-1].label == "Add Freeform Layer: Appliqué Overlay"
        win.set_layer_visible(added.id, False)
        assert win.history.entries[-1].label == "Hide Appliqué Overlay"
        win.set_layer_locked(added.id, True)
        assert win.history.entries[-1].label == "Lock Appliqué Overlay"
        win.delete_layer(added.id)
        assert win.history.entries[-1].label == "Delete Layer: Appliqué Overlay"
    finally:
        win._is_modified = False
        win.close()
        repo.close()
