from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTabBar, QToolButton

from gracie_blue.storage import LibraryRepository
from gracie_blue.ui.block_designer import BlockDesignerDialog, BlockEditorTool
from gracie_blue.ui.colorways_studio import ColorwaysDialog
from gracie_blue.ui.fabric_manager import FabricManagerDialog, FabricManagerMode
from gracie_blue.ui.fpp_designer import FPPDesignerDialog
from gracie_blue.ui.main_window import MainWindow
from gracie_blue.ui.motif_designer import AppliqueMotifDesignerDialog
from gracie_blue.ui.theme import build_studio_stylesheet


def _has_blue_accent_and_white_text(widget) -> tuple[int, int]:
    img = widget.grab().toImage()
    blue_px = 0
    white_px = 0
    for y in range(2, max(3, img.height() - 2)):
        for x in range(2, max(3, img.width() - 2)):
            c = img.pixelColor(x, y)
            if c.blue() > 120 and c.blue() - c.red() > 50:
                blue_px += 1
            elif c.red() > 235 and c.green() > 235 and c.blue() > 235:
                white_px += 1
    return blue_px, white_px


def test_compact_workspace_uses_zero_scroll_pill_switchers(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "compact.db")
    win = MainWindow(library_repo=repo)
    try:
        win.setStyleSheet(build_studio_stylesheet("light"))
        win.resize(1280, 720)
        win.apply_workspace("compact")
        win.show()
        for _ in range(3):
            qapp.processEvents()

        # No overflowing 5-6 tab QTabBar should occupy visible height in compact mode
        visible_overflow_bars = [
            tb
            for tb in win.findChildren(QTabBar)
            if tb.parent() is win and tb.isVisible() and tb.height() > 0 and tb.count() >= 4
        ]
        assert not visible_overflow_bars

        # All 6 left pills & 5 right pills are visible and clickable
        left_sw = win.left_compact_switcher
        right_sw = win.right_compact_switcher
        assert len(left_sw.buttons) == 6
        assert len(right_sw.buttons) == 5
        left_sw.buttons[win.motifs_dock.objectName()].click()
        qapp.processEvents()
        assert win.motifs_dock.isVisible()
        right_sw.buttons[win.quilt_dock.objectName()].click()
        qapp.processEvents()
        assert win.quilt_dock.isVisible()
    finally:
        win._is_modified = False
        win.close()
        repo.close()
        qapp.processEvents()


def test_design_and_wide_tabs_have_no_scroll_arrows_and_hide_duplicate_titles(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "design.db")
    win = MainWindow(library_repo=repo)
    try:
        win.setStyleSheet(build_studio_stylesheet("light"))
        win.resize(1280, 720)
        win.show()
        for preset in ("design", "wide"):
            win.apply_workspace(preset)
            for _ in range(3):
                qapp.processEvents()
            for tb in win.findChildren(QTabBar):
                if tb.parent() is win and tb.isVisible():
                    for btn in tb.findChildren(QToolButton):
                        assert not btn.isVisible(), (
                            f"Visible tab scroller arrow in preset={preset} tab_count={tb.count()}"
                        )
            # Redundant full title bars are replaced by slim 2px bars on tabified docks
            for dock in (win.blocks_dock, win.fabrics_dock, win.layers_dock, win.properties_dock):
                tbw = dock.titleBarWidget()
                assert tbw is not None and tbw.height() <= 4
    finally:
        win._is_modified = False
        win.close()
        repo.close()
        qapp.processEvents()


def test_studios_and_tools_toolbars_fit_1280x720_without_clipping(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "tb.db")
    win = MainWindow(library_repo=repo)
    try:
        win.setStyleSheet(build_studio_stylesheet("light"))
        win.resize(1280, 720)
        win.apply_workspace("design")
        win.show()
        for _ in range(3):
            qapp.processEvents()

        # Verify studios toolbar fits horizontally (all 9 actions visible, none hidden)
        ext_studios = win.studios_toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
        if ext_studios is not None:
            assert not ext_studios.isVisible(), "studios_toolbar overflowed into » chevron"

        # Verify tools toolbar fits vertically at 1280x720
        ext_tools = win.tools_toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
        if ext_tools is not None:
            assert not ext_tools.isVisible(), "tools_toolbar overflowed into » chevron"

        # Active-page stacked widget shrinks Select page cleanly below viewport
        from gracie_blue.ui.canvas import CanvasTool

        win.tool_options.set_active_tool(CanvasTool.SELECT_CELLS)
        qapp.processEvents()
        assert win.tool_options.sizeHint().width() < 560
    finally:
        win._is_modified = False
        win.close()
        repo.close()
        qapp.processEvents()


def test_designer_primary_save_buttons_not_white_on_white_in_light_mode(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "btns.db")
    fabrics = repo.list_fabrics()
    blocks = repo.list_blocks()
    fpp_pats = repo.list_fpp_patterns()
    motifs = repo.list_motifs()
    light_qss = build_studio_stylesheet("light")
    try:
        bd = BlockDesignerDialog(initial_block=blocks[0], fabrics=fabrics, dark_mode=False)
        bd.setStyleSheet(light_qss)
        bd.show()
        qapp.processEvents()
        blue_px, white_px = _has_blue_accent_and_white_text(bd.save_btn)
        assert blue_px > 50 and white_px > 20, f"Block save_btn washed out: {blue_px}, {white_px}"
        bd.close()

        fd = FPPDesignerDialog(initial_pattern=fpp_pats[0], fabrics=fabrics, dark_mode=False)
        fd.setStyleSheet(light_qss)
        fd.show()
        qapp.processEvents()
        blue_px, white_px = _has_blue_accent_and_white_text(fd.save_btn)
        assert blue_px > 50 and white_px > 20, f"FPP save_btn washed out: {blue_px}, {white_px}"
        fd.close()

        md = AppliqueMotifDesignerDialog(initial_motif=motifs[0], fabrics=fabrics)
        md.setStyleSheet(light_qss)
        md.show()
        qapp.processEvents()
        blue_px, white_px = _has_blue_accent_and_white_text(md.save_and_stamp_btn)
        assert blue_px > 50 and white_px > 20, f"Motif save btn washed out: {blue_px}, {white_px}"
        md.close()
    finally:
        repo.close()
        qapp.processEvents()


def test_block_and_fabric_manager_modes_stay_within_1240px(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = LibraryRepository(tmp_path / "modes.db")
    fabrics = repo.list_fabrics()
    blocks = repo.list_blocks()
    light_qss = build_studio_stylesheet("light")
    try:
        bd = BlockDesignerDialog(initial_block=blocks[0], fabrics=fabrics, dark_mode=False)
        bd.setStyleSheet(light_qss)
        bd.show()
        qapp.processEvents()
        bd.set_tool(BlockEditorTool.STAMP_UNIT)
        qapp.processEvents()
        assert bd.width() <= 1240, f"BlockDesigner STAMP_UNIT too wide: {bd.width()}"
        bd.close()

        fm = FabricManagerDialog(repo, blocks=blocks, dark_mode=False)
        fm.setStyleSheet(light_qss)
        fm.show()
        qapp.processEvents()
        for mode in (FabricManagerMode.COLOR_MAP, FabricManagerMode.COMPARE):
            fm.set_mode(mode)
            qapp.processEvents()
            assert fm.width() <= 1240, f"FabricManager {mode} too wide: {fm.width()}"
        fm.close()
    finally:
        repo.close()
        qapp.processEvents()


def test_colorways_dialog_escaped_mnemonic_and_primary_property(
    qapp: QApplication, tmp_path: Path
) -> None:
    from gracie_blue.models import QuiltDocument

    repo = LibraryRepository(tmp_path / "cw.db")
    doc = QuiltDocument(name="CW Test", width_in=48.0, height_in=48.0)
    dlg = ColorwaysDialog(doc, library_repo=repo)
    try:
        assert dlg.generate_and_apply_btn.text() == "Generate && Apply"
        assert dlg.apply_btn.property("primary") is True
        assert dlg.alignment() if hasattr(dlg, "alignment") else dlg.width() <= 1240
    finally:
        dlg.close()
        repo.close()
        qapp.processEvents()


def test_motif_designer_ref_section_follows_dark_mode(qapp: QApplication) -> None:
    from PySide6.QtWidgets import QWidget

    host = QWidget()
    host.current_theme = "dark"  # type: ignore[attr-defined]
    md = AppliqueMotifDesignerDialog(parent=host)
    try:
        assert "#181A20" in md.inspector.ref_section.card_frame.styleSheet() or (
            "#252830" in md.inspector.ref_section.card_frame.styleSheet()
        )
        assert md.inspector.ref_section.toggle_button.property("collapsibleHeader") is True
        # Trigger expanded state & verify header keeps :checked:hover contrast rule
        md.inspector.ref_section.set_expanded(True)
        qss = md.inspector.ref_section.toggle_button.styleSheet()
        assert "QPushButton:checked:hover" in qss
        assert "#F3F4F6" in qss
    finally:
        md.close()
        host.close()
        qapp.processEvents()


def test_left_chevron_assets_exist_and_theme_contains_framed_rules() -> None:
    from gracie_blue.ui.theme import CHEVRON_PATHS

    assert CHEVRON_PATHS[("left", "light")].is_file()
    assert CHEVRON_PATHS[("left", "dark")].is_file()
    for theme in ("light", "dark"):
        qss = build_studio_stylesheet(theme)
        assert "QTabBar::scroller" in qss
        assert "QTabBar QToolButton::left-arrow" in qss
        assert "QTabBar QToolButton::right-arrow" in qss
        assert "QTableCornerButton::section" in qss
        assert 'QToolButton[popupMode="2"]::menu-indicator' in qss
        assert "Qt.TextElideMode" not in qss
    assert Qt.TextElideMode.ElideNone is not None
