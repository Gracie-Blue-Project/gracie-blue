from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QGraphicsRectItem

from gracie_blue.models import Fabric
from gracie_blue.storage import LibraryRepository
from gracie_blue.ui import (
    DARK_STUDIO,
    LIGHT_STUDIO,
    ExportPdfDialog,
    HeroPaletteDialog,
    MainWindow,
    NewQuiltDialog,
    PhotoToQuiltDialog,
    SmartStashPlannerDialog,
    StashManagerDialog,
    SwatchImportDialog,
    YardageDialog,
    build_studio_stylesheet,
    resolve_parent_palette,
)
from gracie_blue.ui.fabric_manager import FabricManagerDialog


@pytest.fixture(scope="module")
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


def test_gracie_indigo_palette_scrollbars_and_roles(qapp: QApplication, window: MainWindow) -> None:
    assert LIGHT_STUDIO.accent == "#2B5B9E"
    assert DARK_STUDIO.accent == "#4F83CC"
    assert LIGHT_STUDIO.canvas_surround == "#D8DCE3"
    assert DARK_STUDIO.canvas_surround == "#383C44"

    assert resolve_parent_palette(None) == LIGHT_STUDIO
    assert resolve_parent_palette(window) == LIGHT_STUDIO
    window.apply_theme("dark", save=False)
    assert resolve_parent_palette(window) == DARK_STUDIO

    for theme in ("light", "dark"):
        qss = build_studio_stylesheet(theme)
        for selector in (
            'QPushButton[compact="true"]',
            'QPushButton[primary="true"]',
            'QPushButton[danger="true"]',
            'QLabel[role="muted"]',
            'QLabel[role="section"]',
            'QLabel[role="accent"]',
            'QLabel[role="numeric"]',
            "QScrollBar:vertical",
            "QScrollBar::handle:vertical",
            "QScrollBar:horizontal",
            "QScrollBar::handle:horizontal",
        ):
            assert selector in qss, f"Missing {selector!r} in {theme} stylesheet"


def test_compact_buttons_unclipped_and_primary_roles(
    qapp: QApplication, window: MainWindow
) -> None:
    fm = FabricManagerDialog(window._library_repo, swatch_store=window._swatch_store, parent=window)
    assert fm.btn_preview_zoom_reset.property("compact") is True
    assert fm.btn_preview_zoom_reset.minimumWidth() >= 54
    assert fm.btn_preview_zoom_out.property("compact") is True
    assert fm.btn_preview_zoom_in.property("compact") is True
    assert fm.save_btn.property("primary") is True
    fm.close()

    si = SwatchImportDialog(parent=window)
    assert si.btn_preview_zoom_reset.property("compact") is True
    assert si.btn_preview_zoom_reset.minimumWidth() >= 54
    assert si.reset_crop_btn.property("compact") is True
    assert si.reset_crop_btn.minimumWidth() >= 48
    assert si.dpi_status_label.property("role") == "accent"
    si.close()


def test_soft_three_layer_quilt_drop_shadow(window: MainWindow) -> None:
    shadow_items = [
        item
        for item in window.canvas.scene().items()
        if isinstance(item, QGraphicsRectItem) and item.zValue() in (-22.0, -21.0, -20.0)
    ]
    assert len(shadow_items) == 3
    alphas = sorted(item.brush().color().alpha() for item in shadow_items)
    assert alphas == [14, 22, 32]


def test_design_wall_mode_lifecycle_and_overlay_controls(
    qapp: QApplication, window: MainWindow, tmp_path: Path
) -> None:
    # Hide one dock ahead of time to verify Design Wall Mode restores exact prior visibility
    window.history_dock.setVisible(False)
    assert window.canvas_container.rulers_visible
    assert not window.canvas_container.design_wall_bar.isVisible()

    window.toggle_design_wall()
    qapp.processEvents()
    assert window.design_wall_active
    assert window.canvas_focus_active
    assert window.palette_dock.isHidden()
    assert window.layers_dock.isHidden()
    assert window.history_dock.isHidden()
    assert window.properties_dock.isHidden()
    assert window.tools_toolbar.isHidden()
    assert window.studios_toolbar.isHidden()
    assert window.options_toolbar.isHidden()
    assert not window.canvas_container.rulers_visible
    assert window.canvas_container.design_wall_bar.isVisible()

    # Floating overlay controls drive grayscale, grid, fit, step-back, and exit
    bar = window.canvas_container.design_wall_bar
    bar.grayscale_btn.click()
    assert window.canvas.grayscale_mode
    bar.grid_btn.click()
    assert not window.canvas.show_grid_lines

    bar.fit_btn.click()
    fit_zoom = window.canvas.current_zoom()
    bar.step_back_btn.click()
    assert window.canvas.current_zoom() < fit_zoom

    bar.exit_btn.click()
    qapp.processEvents()
    assert not window.design_wall_active
    assert not window.canvas_container.design_wall_bar.isVisible()
    assert window.canvas_container.rulers_visible
    assert not window.palette_dock.isHidden()
    assert not window.layers_dock.isHidden()
    assert window.history_dock.isHidden()
    assert not window.tools_toolbar.isHidden()
    assert not window.studios_toolbar.isHidden()
    assert not window.options_toolbar.isHidden()

    # Saving settings while in Design Wall Mode exits cleanly so panels are never saved hidden
    window._settings = QSettings(str(tmp_path / "dw_prefs.ini"), QSettings.Format.IniFormat)
    window.toggle_design_wall()
    assert window.design_wall_active
    window.save_studio_settings()
    assert not window.design_wall_active
    assert window.preferences.show_rulers is True


def test_legacy_dialogs_adapt_to_dark_studio_palette(
    qapp: QApplication, window: MainWindow
) -> None:
    window.apply_theme("dark", save=False)
    fabrics = window._library_repo.list_fabrics()
    hero = fabrics[0] if fabrics else Fabric(name="Indigo", color_hex="#2B4C7E")

    pq = PhotoToQuiltDialog(library_fabrics=fabrics, parent=window)
    assert pq.generate_btn.property("primary") is True
    assert pq.photo_path_label.property("role") == "muted"
    pq.close()

    yd = YardageDialog(window.document, parent=window, library_repo=window._library_repo)
    assert yd._palette == DARK_STUDIO
    yd.close()

    sp = SmartStashPlannerDialog(window.document, window._library_repo, parent=window)
    assert sp._palette == DARK_STUDIO
    sp.close()

    hp = HeroPaletteDialog(hero, fabrics, parent=window)
    assert hp._palette == DARK_STUDIO
    hp.close()

    sm = StashManagerDialog(window._library_repo, parent=window)
    assert sm._palette == DARK_STUDIO
    sm.close()

    ep = ExportPdfDialog(window.document, parent=window)
    assert ep.preview_label.property("role") == "accent"
    ep.close()

    nq = NewQuiltDialog(parent=window)
    assert nq._tess_hint_label.property("role") == "muted"
    nq.close()
