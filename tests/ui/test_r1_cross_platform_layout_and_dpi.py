"""Regression tests for R1: Cross-platform layout, DPI scaling & 1280x720 fit."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSizeF, Qt
from PySide6.QtGui import QFont, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyleFactory,
    QTabBar,
    QWidget,
)

from gracie_blue.geometry.fpp import FPPDesignerState
from gracie_blue.models import QuiltDocument
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.block_designer.dialog import BlockDesignerDialog
from gracie_blue.ui.colorways_studio import ColorwaysDialog
from gracie_blue.ui.cutter_export_dialog import ExportCutterSheetsDialog
from gracie_blue.ui.designer_common import fit_dialog_to_screen
from gracie_blue.ui.dialogs.export_pdf import ExportPdfDialog
from gracie_blue.ui.dialogs.pdf_page_picker import PdfPagePickerDialog
from gracie_blue.ui.dialogs.sketch_matcher_dialog import SketchMatcherDialog
from gracie_blue.ui.dialogs.yardage import YardageDialog
from gracie_blue.ui.fabric_manager.dialog import FabricManagerDialog
from gracie_blue.ui.fpp_designer.dialog import FPPDesignerDialog
from gracie_blue.ui.fpp_designer.tools import FPPEditorTool
from gracie_blue.ui.main_window.window import MainWindow
from gracie_blue.ui.motif_designer.dialog import AppliqueMotifDesignerDialog
from gracie_blue.ui.palette_builder_dialog import PaletteBuilderDialog
from gracie_blue.ui.photo_quilt.dialog import PhotoToQuiltDialog
from gracie_blue.ui.preflight_dialog import PreflightCheckDialog
from gracie_blue.ui.start_screen import StartScreenDialog
from gracie_blue.ui.theme import build_studio_stylesheet


def _scaled_stylesheet(base: str, px_main: int, px_small: int) -> str:
    return base.replace("13px", f"{px_main}px").replace("12px", f"{px_small}px")


def _apply_widget_style(
    root: QWidget,
    style_name: str,
    font_px: int,
    sheet: str,
) -> QStyle | None:
    """Apply style, pixel font size, and stylesheet locally without mutating QApplication."""
    style = QStyleFactory.create(style_name)
    if style is not None:
        root.setStyle(style)
        for child in root.findChildren(QWidget):
            child.setStyle(style)
    f = QFont(root.font())
    f.setPixelSize(font_px)
    root.setFont(f)
    root.setStyleSheet(sheet)
    return style


def test_fit_dialog_to_screen_clamps_to_available_geometry(qapp: QApplication) -> None:
    dlg = QDialog()
    try:
        fit_dialog_to_screen(dlg, 1140, 680, available_size=(1280, 720))
        assert dlg.width() <= 1232 and dlg.height() <= 648
        fit_dialog_to_screen(dlg, 1140, 680, available_size=(1024, 768))
        assert dlg.width() <= 976 and dlg.height() <= 680
        fit_dialog_to_screen(dlg, 5000, 4000, available_size=(1280, 720))
        assert dlg.width() <= 1232 and dlg.height() <= 648
    finally:
        dlg.close()
        dlg.deleteLater()


def test_fpp_tool_switching_never_expands_dialog_width(qapp: QApplication) -> None:
    dlg = FPPDesignerDialog()
    dlg.show()
    qapp.processEvents()
    try:
        initial_w = dlg.width()
        for tool in (
            FPPEditorTool.PAINT_FABRIC,
            FPPEditorTool.ASSIGN_SECTION,
            FPPEditorTool.MERGE_PIECES,
            FPPEditorTool.EYEDROPPER,
            FPPEditorTool.EDIT_VERTICES,
            FPPEditorTool.SPLIT_LINE,
        ):
            dlg.set_tool(tool)
            qapp.processEvents()
            assert dlg.width() == initial_w, (
                f"Switching to {tool.name} expanded dialog width "
                f"from {initial_w} to {dlg.width()}"
            )
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_fpp_inspector_fits_under_scaled_font_and_windows_style(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    db = LibraryRepository(tmp_path / "lib.db")
    fabrics = db.list_fabrics()
    blocks = db.list_blocks()

    st = FPPDesignerState(name="Cross-Platform Layout Check", width_in=12.0, height_in=12.0)
    st.add_split_line((0.5, 0.0), (0.5, 1.0))
    st.add_split_line((0.0, 0.5), (1.0, 0.5))
    for idx, piece in enumerate(st.pieces):
        st.assign_section(piece.piece_id, ("A", "B", "C", "D")[idx])

    base_sheet = build_studio_stylesheet("light")
    modes: list[tuple[str, str, int]] = [
        ("Fusion", base_sheet, 13),
        ("Fusion", _scaled_stylesheet(base_sheet, 16, 15), 15),
    ]
    if "Windows" in QStyleFactory.keys():
        modes.append(("Windows", _scaled_stylesheet(base_sheet, 15, 14), 15))

    for style_name, sheet, px in modes:
        dlg = FPPDesignerDialog(
            initial_pattern=st.to_pattern(),
            fabrics=fabrics,
            blocks=blocks,
        )
        _keep_style = _apply_widget_style(dlg, style_name, px, sheet)
        dlg.show()
        qapp.processEvents()
        try:
            dlg.ref_section.set_expanded(True)
            dlg.template_section.set_expanded(True)
            asm_idx = dlg.step_mode_combo.findData("assembly")
            assert asm_idx >= 0
            dlg.step_mode_combo.setCurrentIndex(asm_idx)
            dlg.step_preview_check.setChecked(True)
            qapp.processEvents()

            vp_w = dlg.inspector_scroll.viewport().width()
            host_min_w = dlg.inspector_host.minimumSizeHint().width()
            assert host_min_w <= vp_w, (
                f"[{style_name} {px}px] Inspector min width {host_min_w} "
                f"exceeds viewport {vp_w}"
            )
        finally:
            dlg.close()
            dlg.deleteLater()
            qapp.processEvents()
            _keep_style = None


def test_all_studio_dialogs_fit_1280x720_without_inspector_cropping(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    db = LibraryRepository(tmp_path / "lib.db")
    fabrics = db.list_fabrics()
    blocks = db.list_blocks()
    doc = QuiltDocument()

    st = FPPDesignerState(name="Audit Block", width_in=12.0, height_in=12.0)
    st.add_split_line((0.5, 0.0), (0.5, 1.0))
    for idx, piece in enumerate(st.pieces):
        st.assign_section(piece.piece_id, ("A", "B")[idx])

    sample_pdf = tmp_path / "r1_sample.pdf"
    writer = QPdfWriter(str(sample_pdf))
    writer.setPageSize(QPageSize(QSizeF(8.5, 11.0), QPageSize.Unit.Inch))
    p = QPainter(writer)
    p.drawRect(36, 36, 200, 200)
    p.end()

    factories: list[tuple[str, Callable[[], QDialog]]] = [
        (
            "FPPDesignerDialog",
            lambda: FPPDesignerDialog(
                initial_pattern=st.to_pattern(), fabrics=fabrics, blocks=blocks
            ),
        ),
        ("BlockDesignerDialog", lambda: BlockDesignerDialog(fabrics=fabrics)),
        ("AppliqueMotifDesignerDialog", lambda: AppliqueMotifDesignerDialog()),
        (
            "PhotoToQuiltDialog",
            lambda: PhotoToQuiltDialog(library_fabrics=fabrics, library_repo=db),
        ),
        ("ExportCutterSheetsDialog", lambda: ExportCutterSheetsDialog(doc, library_repo=db)),
        ("YardageDialog", lambda: YardageDialog(doc, library_repo=db)),
        ("PreflightCheckDialog", lambda: PreflightCheckDialog(doc, library_repo=db)),
        ("StartScreenDialog", lambda: StartScreenDialog(recent_files=[])),
        ("FabricManagerDialog", lambda: FabricManagerDialog(db)),
        ("ColorwaysDialog", lambda: ColorwaysDialog(doc, library_repo=db)),
        ("PaletteBuilderDialog", lambda: PaletteBuilderDialog(db, document=doc)),
        ("ExportPdfDialog", lambda: ExportPdfDialog(doc)),
        ("SketchMatcherDialog", lambda: SketchMatcherDialog(doc, library_fabrics=fabrics)),
        ("PdfPagePickerDialog", lambda: PdfPagePickerDialog(sample_pdf)),
    ]

    base_sheet = build_studio_stylesheet("light")
    sheets = [
        ("13px", base_sheet),
        ("16px", _scaled_stylesheet(base_sheet, 16, 15)),
    ]
    for label, sheet in sheets:
        for name, make_dlg in factories:
            dlg = make_dlg()
            dlg.setStyleSheet(sheet)
            dlg.show()
            qapp.processEvents()
            try:
                if hasattr(dlg, "ref_section"):
                    dlg.ref_section.set_expanded(True)
                if hasattr(dlg, "step_preview_check"):
                    dlg.step_preview_check.setChecked(True)
                if hasattr(dlg, "template_section"):
                    dlg.template_section.set_expanded(True)
                qapp.processEvents()

                assert dlg.width() <= 1240 and dlg.height() <= 690, (
                    f"{name} [{label}] initial size {dlg.width()}x{dlg.height()} "
                    "exceeds 1280x720"
                )
                ms = dlg.minimumSizeHint()
                assert ms.width() <= 1240 and ms.height() <= 690, (
                    f"{name} [{label}] minHint {ms.width()}x{ms.height()} exceeds 1280x720"
                )
                for sa in dlg.findChildren(QScrollArea):
                    w = sa.widget()
                    if w is not None and sa.isVisible():
                        vp_w = sa.viewport().width()
                        min_w = w.minimumSizeHint().width()
                        assert min_w <= vp_w, (
                            f"{name} [{label}] scroll widget minW={min_w} "
                            f"exceeds viewport={vp_w}"
                        )
            finally:
                dlg.close()
                dlg.deleteLater()
                qapp.processEvents()


def test_main_window_docks_fit_1280x720_without_cropping(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    db = LibraryRepository(tmp_path / "lib.db")
    base_sheet = build_studio_stylesheet("light")
    sheets = [
        ("13px", base_sheet),
        ("16px", _scaled_stylesheet(base_sheet, 16, 15)),
    ]
    for label, sheet in sheets:
        win = MainWindow(library_repo=db)
        win.setStyleSheet(sheet)
        win.resize(1280, 720)
        win.show()
        qapp.processEvents()
        try:
            ms = win.minimumSizeHint()
            assert ms.width() <= 1240 and ms.height() <= 690, (
                f"MainWindow [{label}] minHint {ms.width()}x{ms.height()} exceeds 1280x720"
            )
            for dock in win.findChildren(QDockWidget):
                if not dock.isVisible():
                    continue
                for sa in dock.findChildren(QScrollArea):
                    w = sa.widget()
                    if w is not None and sa.isVisible():
                        vp_w = sa.viewport().width()
                        min_w = w.minimumSizeHint().width()
                        assert min_w <= vp_w, (
                            f"MainWindow [{label}] dock {dock.windowTitle()!r} "
                            f"minW={min_w} exceeds vpW={vp_w}"
                        )
        finally:
            win._is_modified = False
            win.close()
            win.deleteLater()
            qapp.processEvents()


def test_main_window_cleanups_no_example_expanding_combos_and_full_tabs(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    db = LibraryRepository(tmp_path / "lib.db")
    win = MainWindow(library_repo=db)
    win.setStyleSheet(build_studio_stylesheet("light"))
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    try:
        # 1. Bundled Example Quilt menu item removed (Start Screen archetypes replace it)
        assert not hasattr(win, "action_open_example")

        # 2. Properties panel combos expand cleanly as the dock widens
        combo = win.properties_panel.grid_type_combo
        assert combo.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding
        win.resizeDocks([win.properties_dock], [420], Qt.Orientation.Horizontal)
        qapp.processEvents()
        assert combo.width() > 260, f"Expected expanded combo width > 260, got {combo.width()}"

        # 3. MainWindow dock tab bars never elide and expand across dock headers
        tab_bars = [tb for tb in win.findChildren(QTabBar) if tb.parent() is win]
        assert tab_bars
        for tb in tab_bars:
            assert tb.elideMode() == Qt.TextElideMode.ElideNone
            assert tb.expanding() is True
            fm = tb.fontMetrics()
            for idx in range(tb.count()):
                txt = tb.tabText(idx)
                assert tb.tabRect(idx).width() >= fm.horizontalAdvance(txt) + 8, (
                    f"Tab {txt!r} width {tb.tabRect(idx).width()} too tight"
                )
    finally:
        win._is_modified = False
        win.close()
        win.deleteLater()
        qapp.processEvents()
