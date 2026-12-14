from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSplitter

from gracie_blue.models import Block, Patch
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.block_designer import BlockDesignerDialog, BlockEditorTool
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.fpp_designer import FPPDesignerDialog, FPPEditorTool
from gracie_blue.ui.icons import slot_preview_color
from gracie_blue.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_designers_share_studio_chrome_and_splitter(qt_app: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    try:
        blocks = repo.list_blocks()
        fabrics = repo.list_fabrics()
        pat = repo.list_fpp_patterns()[0]

        for dark in (False, True):
            bd = BlockDesignerDialog(library_blocks=blocks, fabrics=fabrics, dark_mode=dark)
            fpp = FPPDesignerDialog(
                initial_pattern=pat, fabrics=fabrics, blocks=blocks, dark_mode=dark
            )
            try:
                for dlg in (bd, fpp):
                    assert isinstance(dlg.workspace_splitter, QSplitter)
                    assert dlg.workspace_splitter.childrenCollapsible() is False
                    for attr in (
                        "tool_badge",
                        "hint_label",
                        "zoom_label",
                        "btn_eyedropper",
                        "save_btn",
                        "save_as_new_btn",
                        "cancel_btn",
                    ):
                        assert hasattr(dlg, attr), f"Missing {attr} on {type(dlg).__name__}"
                    assert dlg.save_as_new_btn.isVisible() is False
                    assert dlg.cancel_btn.text() == "Close"
            finally:
                bd.close()
                fpp.close()
    finally:
        repo.close()


def test_block_designer_eyedropper_alt_click_and_dynamic_slots(qt_app: QApplication) -> None:
    blk = Block(
        name="Two-Slot Block",
        patches=[
            Patch(0, [(0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0)], color_slot=3),
            Patch(1, [(0.5, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5, 1.0)], color_slot=8),
        ],
    )
    dlg = BlockDesignerDialog(initial_block=blk, edit_in_place=False)
    dlg.show()
    qt_app.processEvents()
    try:
        # Initial slot count expanded automatically to 8 (> 6)
        assert dlg._slot_count == 8
        assert len(dlg.slot_buttons) == 8
        assert len(dlg._slot_row_buttons) == 8
        assert slot_preview_color(8).name() != slot_preview_color(2).name()

        # Grow past MAX_QUICK_SLOT_CHIPS (10) -> quick_slot_combo appears in Paint mode
        dlg.add_color_slot(12, switch_tool=True)
        assert dlg._slot_count == 12
        assert len(dlg.slot_buttons) == 10
        assert len(dlg._slot_row_buttons) == 12
        assert dlg.quick_slot_combo.isVisible() is True

        # Eyedropper tool samples patch 0 (slot 3) and switches to PAINT_SLOT
        dlg.set_tool(BlockEditorTool.EYEDROPPER)
        assert dlg.btn_eyedropper.isChecked() is True
        p0_scene = dlg.canvas._norm_to_scene((0.25, 0.5))
        p0_vp = dlg.canvas.mapFromScene(p0_scene)
        QTest.mouseClick(dlg.canvas.viewport(), Qt.MouseButton.LeftButton, pos=p0_vp)
        assert dlg.canvas.active_color_slot == 3
        assert dlg.canvas.tool == BlockEditorTool.PAINT_SLOT
        assert "Sampled Slot 3" in dlg.hint_label.text()

        # Alt+Click in Paint mode samples patch 1 (slot 8)
        p1_scene = dlg.canvas._norm_to_scene((0.75, 0.5))
        p1_vp = dlg.canvas.mapFromScene(p1_scene)
        QTest.mouseClick(
            dlg.canvas.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.AltModifier,
            p1_vp,
        )
        assert dlg.canvas.active_color_slot == 8
        assert "Sampled Slot 8" in dlg.hint_label.text()

        # Round-trip build_block keeps slot 8 and reopens with >= 8 slots
        built = dlg.build_block()
        assert {p.color_slot for p in built.patches} == {3, 8}
        dlg2 = BlockDesignerDialog(initial_block=built)
        try:
            assert dlg2._slot_count == 8
        finally:
            dlg2.close()
    finally:
        dlg.close()


def test_block_designer_reference_hide_show_toggle(tmp_path: Path, qt_app: QApplication) -> None:
    ref_path = tmp_path / "trace.png"
    Image.new("RGB", (64, 64), (180, 120, 90)).save(ref_path)

    dlg = BlockDesignerDialog()
    dlg.show()
    qt_app.processEvents()
    try:
        assert dlg.hide_ref_btn.isEnabled() is False
        assert dlg.load_reference_image(ref_path) is True
        assert dlg.canvas.has_reference_image is True
        assert dlg.canvas.reference_hidden is False
        assert dlg.hide_ref_btn.isEnabled() is True
        assert dlg.hide_ref_btn.text() == "Hide (H)"

        dlg.hide_ref_btn.click()
        assert dlg.canvas.reference_hidden is True
        assert dlg.hide_ref_btn.text() == "Show (H)"
        assert dlg.canvas.has_reference_image is True

        dlg.hide_ref_btn.click()
        assert dlg.canvas.reference_hidden is False
        assert dlg.hide_ref_btn.text() == "Hide (H)"

        dlg._on_clear_reference_image()
        assert dlg.canvas.has_reference_image is False
        assert dlg.hide_ref_btn.isEnabled() is False
    finally:
        dlg.close()


def test_block_designer_save_as_new_save_and_use_and_spinbox_guard(
    tmp_path: Path, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = LibraryRepository(db_path=tmp_path / "m28_save.db")
    win = MainWindow(library_repo=repo)
    try:
        custom = win.save_block_to_library(
            Block(
                name="Original Custom",
                patches=[Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=1)],
            )
        )
        assert custom.source_library_id is not None

        # 1. Edit in place: Save Changes keeps source_library_id; Save As New clears it
        dlg_edit = BlockDesignerDialog(initial_block=custom, edit_in_place=True, parent=win)
        dlg_edit.show()
        qt_app.processEvents()
        try:
            assert dlg_edit.save_btn.text() == "Save Changes"
            assert dlg_edit.save_as_new_btn.isVisible() is True
            assert dlg_edit.save_as_new_btn.isEnabled() is True

            dlg_edit._on_save_as_new()
            assert dlg_edit.save_as_new is True
            assert dlg_edit.use_after_save is False
            copied = dlg_edit.build_block()
            assert copied.source_library_id is None

            dlg_edit._on_save_only()
            assert dlg_edit.save_as_new is False
            updated = dlg_edit.build_block()
            assert updated.source_library_id == custom.source_library_id
        finally:
            dlg_edit.close()

        # 2. Save & Use on Quilt selects block and switches MainWindow to PLACE_BLOCK
        win.set_tool(CanvasTool.SELECT_CELLS)

        def _fake_exec(self: BlockDesignerDialog) -> int:
            self.name_edit.setText("Studio Place Block")
            self._on_save_and_use()
            return int(BlockDesignerDialog.DialogCode.Accepted)

        monkeypatch.setattr(BlockDesignerDialog, "exec", _fake_exec)
        win._on_design_new_block()
        assert win.canvas.active_tool == CanvasTool.PLACE_BLOCK
        selected = win.palette.selected_block()
        assert selected is not None and selected.name == "Studio Place Block"

        # 3. Spinbox focus blocks single-key shortcuts in both Block & FPP Designers
        bd_guard = BlockDesignerDialog(parent=win)
        bd_guard.show()
        bd_guard.set_tool(BlockEditorTool.DRAW_SEAM)
        bd_guard.grid_cols_spin.setFocus()
        qt_app.processEvents()
        bd_guard._select_tool_btn(bd_guard.btn_eyedropper)
        assert bd_guard.canvas.tool == BlockEditorTool.DRAW_SEAM
        bd_guard.close()

        fpp_guard = FPPDesignerDialog(parent=win)
        fpp_guard.show()
        fpp_guard.set_tool(FPPEditorTool.SPLIT_LINE)
        fpp_guard.width_spin.setFocus()
        qt_app.processEvents()
        fpp_guard._guarded_tool(FPPEditorTool.EYEDROPPER)
        assert fpp_guard.canvas._tool == FPPEditorTool.SPLIT_LINE
        fpp_guard.close()
    finally:
        win._is_modified = False
        win.close()
        repo.close()
