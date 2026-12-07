from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QListWidget

from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    USER_GUIDE_SECTIONS,
    AboutGracieBlueDialog,
    MainWindow,
    UserGuideDialog,
    build_studio_stylesheet,
)
from gracie_blue.ui.theme import CHEVRON_PATHS


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_standardized_chevron_svgs_and_qss_selectors() -> None:
    for (direction, theme), svg_path in CHEVRON_PATHS.items():
        assert svg_path.is_file(), f"Missing chevron SVG for {direction}/{theme}: {svg_path}"
        assert "<svg" in svg_path.read_text(encoding="utf-8")

    for theme in ("light", "dark"):
        qss = build_studio_stylesheet(theme)
        for selector in (
            "QSpinBox::up-arrow",
            "QSpinBox::down-arrow",
            "QDoubleSpinBox::up-arrow",
            "QDoubleSpinBox::down-arrow",
            "QComboBox::down-arrow",
            "QMenu::right-arrow",
            "QToolButton::menu-arrow",
            "QTreeView::branch:open",
            "QTreeView::branch:closed",
        ):
            assert selector in qss, f"Missing {selector!r} in {theme} stylesheet"
        assert f"chevron_up_{theme}.svg" in qss
        assert f"chevron_down_{theme}.svg" in qss
        assert f"chevron_right_{theme}.svg" in qss


def test_block_and_fpp_palette_grid_view_filter_and_sort(
    tmp_path: Path, qt_app: QApplication
) -> None:
    repo = LibraryRepository(tmp_path / "pal.db")
    win = MainWindow(library_repo=repo)
    try:
        pal = win.palette

        # 1. Block Grid View toggle + icon-first button properties
        assert pal.block_grid_mode_button.text() == ""
        assert pal.block_grid_mode_button.property("iconOnly") is True
        assert not pal.block_grid_mode_button.icon().isNull()
        pal.set_block_grid_mode(True)
        assert pal.block_list.viewMode() == QListWidget.ViewMode.IconMode
        assert pal.block_list.iconSize().width() == 52
        pal.set_block_grid_mode(False)
        assert pal.block_list.viewMode() == QListWidget.ViewMode.ListMode

        # 2. Block Sort (A-Z and Complexity) & Filter (Stars, Curved, Simple)
        total_blocks = pal.block_list.count()
        assert total_blocks >= 30

        pal.block_sort_combo.setCurrentIndex(pal.block_sort_combo.findData("name"))
        names = [pal.block_list.item(i).text().lower() for i in range(pal.block_list.count())]
        assert names == sorted(names)

        pal.block_sort_combo.setCurrentIndex(pal.block_sort_combo.findData("patches_asc"))
        counts = [
            len(pal.block_list.item(i).data(0x0100).patches)  # Qt.ItemDataRole.UserRole
            for i in range(pal.block_list.count())
        ]
        assert counts == sorted(counts)

        pal.block_filter_combo.setCurrentIndex(pal.block_filter_combo.findData("stars"))
        assert 1 <= pal.block_list.count() < total_blocks
        pal.block_filter_combo.setCurrentIndex(pal.block_filter_combo.findData("curved"))
        assert 1 <= pal.block_list.count() < total_blocks
        pal.block_filter_combo.setCurrentIndex(pal.block_filter_combo.findData("all"))
        assert pal.block_list.count() == total_blocks

        # 3. FPP Grid View toggle + Filter + Sort
        assert pal.fpp_grid_mode_button.text() == ""
        assert pal.fpp_grid_mode_button.property("iconOnly") is True
        assert not pal.fpp_grid_mode_button.icon().isNull()
        pal.set_fpp_grid_mode(True)
        assert pal.fpp_list.viewMode() == QListWidget.ViewMode.IconMode
        pal.set_fpp_grid_mode(False)
        assert pal.fpp_list.viewMode() == QListWidget.ViewMode.ListMode

        total_fpp = pal.fpp_list.count()
        assert total_fpp >= 4
        pal.fpp_sort_combo.setCurrentIndex(pal.fpp_sort_combo.findData("pieces_desc"))
        piece_counts = [
            pal.fpp_list.item(i).data(0x0100).total_piece_count
            for i in range(pal.fpp_list.count())
        ]
        assert piece_counts == sorted(piece_counts, reverse=True)

        pal.fpp_filter_combo.setCurrentIndex(pal.fpp_filter_combo.findData("multi_section"))
        assert 1 <= pal.fpp_list.count() < total_fpp
        pal.fpp_filter_combo.setCurrentIndex(pal.fpp_filter_combo.findData("single_section"))
        assert 1 <= pal.fpp_list.count() < total_fpp
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_grouped_main_window_menus_are_clean_and_have_submenus(
    tmp_path: Path, qt_app: QApplication
) -> None:
    repo = LibraryRepository(tmp_path / "menus.db")
    win = MainWindow(library_repo=repo)
    try:
        top_menus = {
            act.text().replace("&", ""): act.menu()
            for act in win.menuBar().actions()
            if act.menu() is not None
        }
        assert {"File", "Edit", "Layer", "Pattern", "Library", "View", "Settings", "Help"} <= set(
            top_menus
        )

        def _clean(title: str) -> str:
            return title.replace("&&", "\0").replace("&", "").replace("\0", "&")

        # Pattern menu is cleanly grouped (no 13-item flat wall!)
        pattern_submenus = {
            _clean(a.text())
            for a in top_menus["Pattern"].actions()
            if a.menu() is not None
        }
        assert "Color & Fabric Tools" in pattern_submenus
        assert "Planning & Calculators" in pattern_submenus
        assert "Print & Pattern PDFs" in pattern_submenus
        non_sep_pattern = [a for a in top_menus["Pattern"].actions() if not a.isSeparator()]
        assert len(non_sep_pattern) <= 6

        # Library menu groups Blocks, FPP Patterns, and Fabrics & Swatches cleanly
        lib_submenus = {
            _clean(a.text())
            for a in top_menus["Library"].actions()
            if a.menu() is not None
        }
        assert {"Blocks", "FPP Patterns", "Fabrics & Swatches"} <= lib_submenus
        non_sep_lib = [a for a in top_menus["Library"].actions() if not a.isSeparator()]
        assert len(non_sep_lib) <= 7

        # View menu groups Guides & Overlays cleanly
        view_submenus = {
            _clean(a.text())
            for a in top_menus["View"].actions()
            if a.menu() is not None
        }
        assert "Guides & Overlays" in view_submenus
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_grid_view_mousewheel_scrolls_smoothly_by_row(
    tmp_path: Path, qt_app: QApplication
) -> None:
    repo = LibraryRepository(tmp_path / "wheel.db")
    win = MainWindow(library_repo=repo)
    try:
        win.resize(1100, 700)
        pal = win.palette
        pal.set_block_grid_mode(True)
        pal.grid_mode_button.setChecked(True)
        win.show()
        qt_app.processEvents()

        def _send_wheel_down(view: object) -> int:
            vbar = view.verticalScrollBar()  # type: ignore[attr-defined]
            vbar.setValue(0)
            ev = QWheelEvent(
                QPointF(60.0, 60.0),
                QPointF(60.0, 60.0),
                QPoint(0, 0),
                QPoint(0, -120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            view.wheelEvent(ev)  # type: ignore[attr-defined]
            return int(vbar.value())

        # Each standard notch scrolls roughly one tile row (~84px) instead of Qt's tiny 3px!
        assert _send_wheel_down(pal.block_list) >= 60
        assert _send_wheel_down(pal.fabric_list) >= 60
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_help_menu_user_guide_about_and_markdown_doc(
    tmp_path: Path, qt_app: QApplication
) -> None:
    repo = LibraryRepository(tmp_path / "help.db")
    win = MainWindow(library_repo=repo)
    try:
        help_menu = next(
            act.menu()
            for act in win.menuBar().actions()
            if act.menu() is not None and act.text().replace("&", "") == "Help"
        )
        assert help_menu is not None
        labels = [
            a.text().replace("&", "") for a in help_menu.actions() if not a.isSeparator()
        ]
        assert "User Guide..." in labels
        assert "Keyboard Shortcuts..." in labels
        assert "About Gracie Blue..." in labels
        assert win.action_user_guide.shortcut().toString() == "F1"
        assert len(win.action_user_guide.toolTip()) >= 12
        assert len(win.action_about.toolTip()) >= 12

        # UserGuideDialog navigation, search filtering & Light/Dark rendering
        for dark in (False, True):
            guide = UserGuideDialog(dark_mode=dark, on_open_shortcuts=lambda: None)
            assert guide.topic_list.count() == len(USER_GUIDE_SECTIONS)
            assert guide.prev_btn.isEnabled() is False
            assert guide.next_btn.isEnabled() is True

            guide.next_btn.click()
            assert guide.topic_list.currentRow() == 1
            assert guide.prev_btn.isEnabled() is True

            guide.search_edit.setText("fussy cut")
            assert 1 <= guide.topic_list.count() < len(USER_GUIDE_SECTIONS)
            assert "Fussy" in guide.viewer.toPlainText()

            guide.search_edit.setText("zzzz_no_such_topic_xyz")
            assert guide.topic_list.count() == 0
            assert "No User Guide topics matched" in guide.viewer.toPlainText()
            guide.close()

            about = AboutGracieBlueDialog(dark_mode=dark)
            about.close()

        # Standalone docs/USER_GUIDE.md stays in sync with USER_GUIDE_SECTIONS
        doc_path = Path(__file__).resolve().parent.parent / "docs" / "USER_GUIDE.md"
        assert doc_path.is_file()
        md_text = doc_path.read_text(encoding="utf-8")
        for sec in USER_GUIDE_SECTIONS:
            assert sec.title in md_text
    finally:
        win._is_modified = False
        win.close()
        repo.close()


def test_no_unescaped_ampersands_in_any_dialog_or_widget(qt_app, tmp_path) -> None:
    """Prevent single '&' mnemonic underscores on buttons, checkboxes, tabs, and group boxes."""
    import re

    from PySide6.QtWidgets import (
        QCheckBox,
        QGroupBox,
        QPushButton,
        QRadioButton,
        QTabWidget,
        QToolButton,
        QWidget,
    )

    from gracie_blue.ui import (
        BatchImportFabricsDialog,
        BlockDesignerDialog,
        FabricColorPickerDialog,
        FPPDesignerDialog,
        HeroPaletteDialog,
        MatchClosestFabricsDialog,
        PhotoToQuiltDialog,
        QuiltSketchMatchDialog,
        SettingsDialog,
        SmartStashPlannerDialog,
        StartScreenDialog,
        StudioPreferences,
        SwatchImportDialog,
        YardageDialog,
    )

    _ = qt_app
    repo = LibraryRepository(db_path=tmp_path / "lib.db")
    fabrics = repo.list_fabrics()
    blocks = repo.list_blocks()
    win = MainWindow(library_repo=repo)
    bad_pat = re.compile(r"(?<!&)&(?!&)")

    def _check_widget_tree(name: str, root: QWidget) -> list[str]:
        found: list[str] = []
        for w in [root, *root.findChildren(QWidget)]:
            if isinstance(w, (QPushButton, QCheckBox, QRadioButton, QToolButton)):
                if bad_pat.search(w.text()):
                    found.append(f"{name}.{type(w).__name__}: {w.text()!r}")
            elif isinstance(w, QGroupBox):
                if bad_pat.search(w.title()):
                    found.append(f"{name}.QGroupBox: {w.title()!r}")
            elif isinstance(w, QTabWidget):
                for idx in range(w.count()):
                    tab_t = w.tabText(idx)
                    if bad_pat.search(tab_t):
                        found.append(f"{name}.QTabWidget[{idx}]: {tab_t!r}")
        return found

    try:
        offenders: list[str] = _check_widget_tree("MainWindow", win)
        dialogs = [
            ("BlockDesignerDialog", BlockDesignerDialog(library_blocks=blocks, fabrics=fabrics)),
            ("FPPDesignerDialog", FPPDesignerDialog(fabrics=fabrics, blocks=blocks)),
            ("SettingsDialog", SettingsDialog(StudioPreferences(), parent=win)),
            ("YardageDialog", YardageDialog(win.document, parent=win)),
            ("PhotoToQuiltDialog", PhotoToQuiltDialog(library_fabrics=fabrics, parent=win)),
            ("SmartStashPlannerDialog", SmartStashPlannerDialog(win.document, repo, parent=win)),
            ("StartScreenDialog", StartScreenDialog(parent=win)),
            ("SwatchImportDialog", SwatchImportDialog(parent=win)),
            ("BatchImportFabricsDialog", BatchImportFabricsDialog(parent=win)),
            ("HeroPaletteDialog", HeroPaletteDialog(fabrics[0], fabrics, parent=win)),
            ("FabricColorPickerDialog", FabricColorPickerDialog(fabrics=fabrics, parent=win)),
            (
                "MatchClosestFabricsDialog",
                MatchClosestFabricsDialog(
                    target_color_hex="#2B4C7E", library_fabrics=fabrics, parent=win
                ),
            ),
            (
                "QuiltSketchMatchDialog",
                QuiltSketchMatchDialog(doc=win.document, library_fabrics=fabrics, parent=win),
            ),
        ]
        for dname, dlg in dialogs:
            offenders.extend(_check_widget_tree(dname, dlg))
            dlg.close()
        assert offenders == [], f"Found unescaped Qt '&' labels: {offenders}"
    finally:
        win._is_modified = False
        win.close()
        repo.close()
