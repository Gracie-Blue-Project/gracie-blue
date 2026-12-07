from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import QApplication

from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.block_designer import BlockDesignerDialog, BlockEditorTool
from gracie_blue.ui.fpp_designer import FPPDesignerDialog, FPPEditorTool
from gracie_blue.ui.theme import get_studio_palette


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_block_designer_studio_layout_zoom_themes_and_collapsibles(qt_app: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    try:
        blocks = repo.list_blocks()
        for theme in ("light", "dark"):
            dark = theme == "dark"
            pal = get_studio_palette(theme)
            dlg = BlockDesignerDialog(library_blocks=blocks, dark_mode=dark)
            dlg.show()
            qt_app.processEvents()

            # Canvas surround matches studio theme palette
            bg_hex = dlg.canvas.backgroundBrush().color().name().lower()
            assert bg_hex == pal.canvas_surround.lower()

            # Collapsible sections present & ampersands safely escaped for Qt button labels
            assert dlg.details_section.is_expanded() is True
            assert dlg.preview_section.is_expanded() is True
            assert dlg.template_section.is_expanded() is False
            assert dlg.import_section.is_expanded() is False
            assert "&&" in dlg.import_section.toggle_button.text()

            # Contextual top options bar switches cleanly per tool
            dlg.set_tool(BlockEditorTool.DRAW_SEAM)
            assert dlg.tool_badge.text() == "Draw Seam"
            assert dlg.grid_combo.isVisible() is True
            assert dlg.subunit_combo.isVisible() is False
            assert dlg.slot_buttons[0].isVisible() is False

            dlg.set_tool(BlockEditorTool.STAMP_UNIT)
            assert dlg.tool_badge.text() == "Stamp Unit"
            assert dlg.subunit_combo.isVisible() is True
            assert dlg.slot_buttons[0].isVisible() is False

            dlg.set_tool(BlockEditorTool.PAINT_SLOT)
            assert dlg.tool_badge.text() == "Paint Slot"
            assert dlg.slot_buttons[0].isVisible() is True
            assert dlg.subunit_combo.isVisible() is False

            # Real canvas zoom in / out / fit updates zoom_percent & status label
            start_zoom = dlg.canvas.zoom_factor
            dlg.canvas.zoom_in()
            assert dlg.canvas.zoom_factor > start_zoom
            assert f"{dlg.canvas.zoom_percent}%" in dlg.zoom_label.text()
            dlg.canvas.zoom_out()
            dlg.canvas.fit_view()
            assert dlg.canvas.zoom_factor >= 0.4

            # Icon-only zoom buttons have valid icons & tooltips
            for btn in (dlg.btn_zoom_out, dlg.btn_zoom_fit, dlg.btn_zoom_in):
                assert btn.text() == ""
                assert btn.property("iconOnly") is True
                assert not btn.icon().isNull()
                assert len(btn.toolTip()) >= 12

            dlg.close()
    finally:
        repo.close()


def test_fpp_designer_studio_layout_chips_zoom_clear_and_themes(qt_app: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    try:
        blocks = repo.list_blocks()
        fabrics = repo.list_fabrics()
        pat = repo.list_fpp_patterns()[0]

        for theme in ("light", "dark"):
            dark = theme == "dark"
            pal = get_studio_palette(theme)
            dlg = FPPDesignerDialog(
                initial_pattern=pat, fabrics=fabrics, blocks=blocks, dark_mode=dark
            )
            dlg.show()
            qt_app.processEvents()

            # Canvas surround & dark-mode validation contrast
            bg_hex = dlg.canvas.backgroundBrush().color().name().lower()
            assert bg_hex == pal.canvas_surround.lower()
            if dark:
                assert "#14532D" in dlg.validation_label.styleSheet()
            else:
                assert "#DCFCE7" in dlg.validation_label.styleSheet()

            # Left icon rail & toolbar action buttons are icon-first with tooltips
            for btn in (
                dlg.btn_split,
                dlg.btn_section,
                dlg.btn_paint,
                dlg.btn_merge,
                dlg.btn_photo,
                dlg.undo_btn,
                dlg.redo_btn,
                dlg.clear_btn,
                dlg.btn_zoom_out,
                dlg.btn_zoom_fit,
                dlg.btn_zoom_in,
            ):
                assert btn.text() == ""
                assert btn.property("iconOnly") is True
                assert not btn.icon().isNull()
                assert len(btn.toolTip()) >= 12

            # Collapsible inspector sections escape ampersands cleanly
            assert "&&" in dlg.sections_section.toggle_button.text()
            assert dlg.ref_section.is_expanded() is False
            assert dlg.template_section.is_expanded() is False

            # Quick Section chips sync bidirectionally with section_combo
            dlg.set_tool(FPPEditorTool.ASSIGN_SECTION)
            assert dlg.tool_badge.text() == "Assign Section"
            assert dlg.section_chip_buttons["B"].isVisible() is True
            assert dlg.slot_chip_buttons[0].isVisible() is False
            dlg.section_chip_buttons["C"].click()
            assert dlg.section_combo.currentData() == "C"
            assert dlg.canvas._active_section == "C"

            # Quick Color Slot chips sync bidirectionally with slot_combo
            dlg.set_tool(FPPEditorTool.PAINT_FABRIC)
            assert dlg.tool_badge.text() == "Paint Fabric"
            assert dlg.slot_chip_buttons[2].isVisible() is True
            dlg.slot_chip_buttons[2].click()  # Slot 3
            assert dlg.slot_combo.currentData() == 3
            assert dlg.canvas._active_slot == 3

            # Show numbers toggle & zoom controls
            dlg.show_numbers_check.setChecked(False)
            assert dlg.canvas._show_numbers is False
            dlg.show_numbers_check.setChecked(True)
            assert dlg.canvas._show_numbers is True

            dlg.canvas.zoom_in()
            assert dlg.canvas.zoom_factor > 1.0
            assert f"{dlg.canvas.zoom_percent}%" in dlg.zoom_label.text()
            dlg.canvas.fit_view()

            # Clear canvas is undoable
            orig_count = len(dlg.designer_state.pieces)
            assert orig_count > 1
            dlg.clear_btn.click()
            assert len(dlg.designer_state.pieces) == 1
            assert dlg.undo_btn.isEnabled() is True
            dlg.undo_btn.click()
            assert len(dlg.designer_state.pieces) == orig_count

            # Guarded shortcuts never steal focus from text inputs
            dlg.set_tool(FPPEditorTool.SPLIT_LINE)
            dlg.name_edit.setFocus()
            qt_app.processEvents()
            dlg._guarded_tool(FPPEditorTool.PAINT_FABRIC)
            assert dlg.canvas._tool == FPPEditorTool.SPLIT_LINE

            dlg.close()
    finally:
        repo.close()


def test_fpp_click_drag_paint_and_section_single_undo(qt_app: QApplication) -> None:
    dlg = FPPDesignerDialog()
    dlg.show()
    qt_app.processEvents()

    # Create a 2x2 grid (4 pieces) via 2 split lines
    assert dlg.designer_state.add_split_line((0.5, 0.0), (0.5, 1.0)) == 1
    assert dlg.designer_state.add_split_line((0.0, 0.5), (1.0, 0.5)) == 2
    assert len(dlg.designer_state.pieces) == 4
    dlg.canvas.rebuild()

    def _vp_pt(u: float, v: float) -> QPointF:
        scene_pt = dlg.canvas._norm_to_scene((u, v))
        return QPointF(dlg.canvas.mapFromScene(scene_pt))

    def _drag_stroke(start: QPointF, end: QPointF) -> None:
        left = Qt.MouseButton.LeftButton
        none = Qt.MouseButton.NoButton
        mods = Qt.KeyboardModifier.NoModifier
        dlg.canvas.mousePressEvent(
            QMouseEvent(QMouseEvent.Type.MouseButtonPress, start, start, left, left, mods)
        )
        dlg.canvas.mouseMoveEvent(
            QMouseEvent(QMouseEvent.Type.MouseMove, end, end, none, left, mods)
        )
        dlg.canvas.mouseReleaseEvent(
            QMouseEvent(QMouseEvent.Type.MouseButtonRelease, end, end, left, none, mods)
        )

    # 1. Click-and-drag Paint across 2 pieces in a single stroke -> 1 Undo step!
    dlg.set_tool(FPPEditorTool.PAINT_FABRIC)
    dlg._select_slot_chip(4)
    p1 = _vp_pt(0.25, 0.25)
    p2 = _vp_pt(0.75, 0.25)
    _drag_stroke(p1, p2)
    painted_slots = [p.color_slot for p in dlg.designer_state.pieces if p.color_slot == 4]
    assert len(painted_slots) == 2

    # Single Undo reverts BOTH pieces painted during the drag!
    dlg._on_undo()
    assert all(p.color_slot == 1 for p in dlg.designer_state.pieces)

    # 2. Click-and-drag Assign Section across 2 pieces -> 1 Undo step!
    dlg.set_tool(FPPEditorTool.ASSIGN_SECTION)
    dlg._select_section_chip("B")
    _drag_stroke(p1, p2)
    assert len(dlg.designer_state.pieces_in_section("B")) == 2

    # Single Undo returns both pieces to Section A!
    dlg._on_undo()
    assert len(dlg.designer_state.pieces_in_section("B")) == 0
    assert len(dlg.designer_state.pieces_in_section("A")) == 4

    # Verify repeat preview dark-mode color token is valid
    assert QColor(get_studio_palette("dark").canvas_surround).isValid()
    dlg.close()
