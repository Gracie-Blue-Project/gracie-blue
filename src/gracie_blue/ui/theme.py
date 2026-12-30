from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from gracie_blue.paths import ui_asset_path

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

ThemeName = Literal["light", "dark"]
CHECKMARK_SVG_PATH = ui_asset_path("checkmark.svg")
CHEVRON_PATHS: dict[tuple[str, ThemeName], Path] = {
    ("up", "light"): ui_asset_path("chevron_up_light.svg"),
    ("down", "light"): ui_asset_path("chevron_down_light.svg"),
    ("left", "light"): ui_asset_path("chevron_left_light.svg"),
    ("right", "light"): ui_asset_path("chevron_right_light.svg"),
    ("up", "dark"): ui_asset_path("chevron_up_dark.svg"),
    ("down", "dark"): ui_asset_path("chevron_down_dark.svg"),
    ("left", "dark"): ui_asset_path("chevron_left_dark.svg"),
    ("right", "dark"): ui_asset_path("chevron_right_dark.svg"),
}


@dataclass(frozen=True)
class StudioPalette:
    """Neutral, color-accurate UI palette tokens for Gracie Blue Studio themes."""

    name: ThemeName
    window_bg: str
    surface_bg: str
    input_bg: str
    border: str
    border_strong: str
    text_primary: str
    text_secondary: str
    accent: str
    accent_hover: str
    accent_soft: str
    canvas_surround: str
    ruler_bg: str
    ruler_border: str
    ruler_tick: str
    ruler_minor: str
    ruler_corner_bg: str
    ruler_corner_hover: str
    danger: str = "#B91C1C"
    danger_soft: str = "#FEE2E2"
    warning: str = "#B45309"
    success: str = "#15803D"
    scrollbar_handle: str = "#C1BEB8"
    scrollbar_handle_hover: str = "#9E9B94"
    gold_highlight: str = "#C8952A"


LIGHT_STUDIO = StudioPalette(
    name="light",
    window_bg="#F4F3F0",
    surface_bg="#FFFFFF",
    input_bg="#FFFFFF",
    border="#D6D3CD",
    border_strong="#A39F96",
    text_primary="#181A1F",
    text_secondary="#525760",
    accent="#2B5B9E",
    accent_hover="#1F467D",
    accent_soft="#DCE7F6",
    canvas_surround="#D8DCE3",
    ruler_bg="#F2F1EE",
    ruler_border="#CECBC4",
    ruler_tick="#475569",
    ruler_minor="#94A3B8",
    ruler_corner_bg="#E5E3DD",
    ruler_corner_hover="#D6D3CD",
    danger="#B91C1C",
    danger_soft="#FEE2E2",
    warning="#B45309",
    success="#15803D",
    scrollbar_handle="#C1BEB8",
    scrollbar_handle_hover="#9E9B94",
    gold_highlight="#C8952A",
)

DARK_STUDIO = StudioPalette(
    name="dark",
    window_bg="#1C1E24",
    surface_bg="#252830",
    input_bg="#181A20",
    border="#373C48",
    border_strong="#505666",
    text_primary="#F3F4F6",
    text_secondary="#A1A8B5",
    accent="#4F83CC",
    accent_hover="#6B9CE0",
    accent_soft="#203554",
    canvas_surround="#383C44",
    ruler_bg="#22252C",
    ruler_border="#373C48",
    ruler_tick="#CBD5E1",
    ruler_minor="#64748B",
    ruler_corner_bg="#2C303A",
    ruler_corner_hover="#3A404E",
    danger="#F87171",
    danger_soft="#451A1A",
    warning="#FBBF24",
    success="#4ADE80",
    scrollbar_handle="#4A5060",
    scrollbar_handle_hover="#636B7E",
    gold_highlight="#E0AE42",
)


def get_studio_palette(theme: ThemeName) -> StudioPalette:
    return DARK_STUDIO if theme == "dark" else LIGHT_STUDIO


def resolve_parent_palette(parent: QWidget | None = None) -> StudioPalette:
    """Resolve the active Light or Dark StudioPalette from an optional parent widget."""
    if parent is not None:
        theme = getattr(parent, "current_theme", None)
        if theme not in ("light", "dark"):
            win = parent.window()
            theme = getattr(win, "current_theme", None) if win is not None else None
        if theme in ("light", "dark"):
            return get_studio_palette(theme)
        win_col = parent.palette().window().color()
        if win_col.isValid() and win_col.lightness() < 128:
            return DARK_STUDIO
    return LIGHT_STUDIO


def build_studio_stylesheet(theme: ThemeName) -> str:
    """Return cohesive Light Studio or Dark Studio Qt StyleSheet (QSS)."""
    p = get_studio_palette(theme)
    checkbox_border = "#9CA3AF" if theme == "dark" else "#4B5563"
    checkbox_disabled_fill = "#20232A" if theme == "dark" else "#E5E7EB"
    disabled_bg = "#20232A" if theme == "dark" else "#EAECEF"
    disabled_text = "#5C6370" if theme == "dark" else "#9CA3AF"
    disabled_border = "#2C303A" if theme == "dark" else "#D5DAE0"
    checkmark_url = CHECKMARK_SVG_PATH.as_posix()
    chev_up_url = CHEVRON_PATHS[("up", theme)].as_posix()
    chev_down_url = CHEVRON_PATHS[("down", theme)].as_posix()
    chev_left_url = CHEVRON_PATHS[("left", theme)].as_posix()
    chev_right_url = CHEVRON_PATHS[("right", theme)].as_posix()
    chev_right_white_url = CHEVRON_PATHS[("right", "dark")].as_posix()
    spin_btn_bg = "#2E323B" if theme == "dark" else "#F3F4F6"
    return f"""
QMainWindow, QDialog, QWidget {{
    background-color: {p.window_bg};
    color: {p.text_primary};
    font-size: 12px;
}}

QMenuBar {{
    background-color: {p.window_bg};
    color: {p.text_primary};
    border-bottom: 1px solid {p.border};
    padding: 2px 4px;
}}
QMenuBar::item {{
    padding: 4px 8px;
    border-radius: 4px;
}}
QMenuBar::item:selected {{
    background-color: {p.accent_soft};
    color: {p.text_primary};
}}
QMenu {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    padding: 4px;
}}
QMenu::item {{
    padding: 5px 22px 5px 12px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {p.accent};
    color: #FFFFFF;
}}
QMenu::item:disabled {{
    color: {disabled_text};
    background-color: transparent;
}}
QMenu::right-arrow {{
    image: url("{chev_right_url}");
    width: 10px;
    height: 10px;
    right: 6px;
}}
QMenu::right-arrow:selected {{
    image: url("{chev_right_white_url}");
}}
QMenu::separator {{
    height: 1px;
    background: {p.border};
    margin: 4px 8px;
}}

QToolBar {{
    background-color: {p.window_bg};
    border: 1px solid {p.border};
    spacing: 3px;
    padding: 3px;
}}
QToolBar::separator {{
    background-color: {p.border};
    width: 1px;
    height: 1px;
    margin: 4px;
}}
#CanvasStudiosToolBar {{
    spacing: 1px;
    padding: 2px 2px;
}}
#CanvasStudiosToolBar::separator {{
    margin: 3px 2px;
}}
#CanvasStudiosToolBar QToolButton {{
    padding: 2px 3px;
    font-size: 11px;
}}
QToolButton {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 5px;
    padding: 3px 6px;
}}
QToolButton[popupMode="1"] {{
    padding-right: 18px;
    background-color: {p.surface_bg};
    border: 1px solid {p.border};
}}
QToolButton[popupMode="2"] {{
    padding: 3px 20px 3px 8px;
    background-color: {p.surface_bg};
    border: 1px solid {p.border};
}}
QToolButton[popupMode="2"]::menu-indicator {{
    image: url("{chev_down_url}");
    width: 9px;
    height: 9px;
    subcontrol-origin: padding;
    subcontrol-position: right center;
    right: 5px;
}}
QToolButton::menu-button {{
    border: none;
    border-left: 1px solid {p.border};
    width: 18px;
    border-top-right-radius: 4px;
    border-bottom-right-radius: 4px;
}}
QToolButton::menu-arrow {{
    image: url("{chev_down_url}");
    width: 10px;
    height: 10px;
}}
QToolButton:hover {{
    background-color: {p.accent_soft};
    color: {p.text_primary};
    border-color: {p.accent};
}}
QToolButton:checked, QToolButton:checked:hover {{
    background-color: {p.accent_soft};
    color: {p.text_primary};
    border-color: {p.accent};
}}
QToolButton[iconOnly="true"] {{
    padding: 2px;
    min-width: 24px;
    min-height: 24px;
}}
QToolButton[compactBar="true"] {{
    padding: 2px 16px 2px 5px;
    min-height: 0px;
    max-height: 28px;
}}

QMainWindow::separator {{
    width: 4px;
    height: 4px;
    background-color: {p.window_bg};
}}
QMainWindow::separator:hover {{
    background-color: {p.accent_soft};
}}
QDockWidget {{
    color: {p.text_primary};
    titlebar-close-icon: none;
    titlebar-normal-icon: none;
}}
QDockWidget::title {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    padding: 4px 8px;
    border: 1px solid {p.border};
    border-radius: 4px;
    font-size: 12px;
    font-weight: 600;
}}
QFrame[dockCard="true"] {{
    background-color: {p.surface_bg};
    border: 1px solid {p.border};
    border-radius: 6px;
}}
QFrame[compactPillTrack="true"] {{
    background-color: {p.window_bg};
    border: 1px solid {p.border};
    border-radius: 6px;
}}
QPushButton[segPill="true"] {{
    background-color: transparent;
    color: {p.text_secondary};
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 3px 4px;
    min-height: 18px;
    font-size: 11px;
    font-weight: 500;
}}
QPushButton[segPill="true"]:hover {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
}}
QPushButton[segPill="true"]:checked, QPushButton[segPill="true"]:checked:hover {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    border: 1.5px solid {p.accent};
    font-weight: 600;
}}
QMainWindow > QTabBar::tab {{
    background-color: {p.window_bg};
    color: {p.text_secondary};
    padding: 5px 10px;
    font-size: 12px;
    min-height: 19px;
    border: 1px solid {p.border};
    border-radius: 5px;
    margin: 2px 3px 3px 0px;
}}
QMainWindow > QTabBar::tab:hover {{
    color: {p.text_primary};
    background-color: {p.surface_bg};
    border-color: {p.border_strong};
}}
QMainWindow > QTabBar::tab:selected {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    font-weight: 600;
    border: 1.5px solid {p.accent};
}}

QTabWidget::pane {{
    border: 1px solid {p.border_strong};
    background-color: {p.surface_bg};
    border-radius: 6px;
    margin-top: 2px;
}}
QTabWidget > QStackedWidget > QWidget {{
    background-color: {p.surface_bg};
}}
QTabBar::tab {{
    background-color: {p.window_bg};
    color: {p.text_secondary};
    padding: 5px 12px;
    font-size: 12px;
    min-height: 19px;
    border: 1px solid {p.border};
    border-radius: 5px;
    margin: 2px 3px 3px 0px;
}}
QTabBar::tab:hover {{
    color: {p.text_primary};
    background-color: {p.surface_bg};
    border-color: {p.border_strong};
}}
QTabBar::tab:selected {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    font-weight: 600;
    border: 1.5px solid {p.accent};
}}
QTabBar::scroller {{
    width: 44px;
}}
QTabBar QToolButton {{
    background-color: {p.surface_bg};
    border: 1px solid {p.border_strong};
    border-radius: 4px;
    margin: 2px 1px;
    padding: 0px;
}}
QTabBar QToolButton:hover {{
    background-color: {p.accent_soft};
    border-color: {p.accent};
}}
QTabBar QToolButton::left-arrow {{
    image: url("{chev_left_url}");
    width: 10px;
    height: 10px;
}}
QTabBar QToolButton::right-arrow {{
    image: url("{chev_right_url}");
    width: 10px;
    height: 10px;
}}

QPushButton {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 4px;
    padding: 4px 10px;
    min-height: 20px;
}}
QPushButton[iconOnly="true"] {{
    padding: 2px;
    min-width: 0px;
    min-height: 0px;
}}
QPushButton[compact="true"] {{
    padding: 2px 5px;
    min-height: 18px;
}}
QPushButton[compactBar="true"] {{
    padding: 2px 6px;
    min-height: 0px;
    max-height: 28px;
}}
QPushButton[primary="true"] {{
    background-color: {p.accent};
    color: #FFFFFF;
    border-color: {p.accent};
    font-weight: 600;
}}
QPushButton[primary="true"]:hover {{
    background-color: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QPushButton[primary="true"]:disabled {{
    background-color: {disabled_bg};
    color: {disabled_text};
    border-color: {disabled_border};
}}
QPushButton[danger="true"] {{
    color: {p.danger};
    border-color: {p.danger};
}}
QPushButton[danger="true"]:hover {{
    background-color: {p.danger_soft};
    border-color: {p.danger};
}}
QPushButton[danger="true"]:pressed {{
    background-color: {p.danger};
    color: #FFFFFF;
}}
QPushButton:hover {{
    border-color: {p.accent};
    background-color: {p.accent_soft};
}}
QPushButton:pressed, QPushButton:checked {{
    background-color: {p.accent};
    color: #FFFFFF;
    border-color: {p.accent};
}}
QPushButton:checked:hover {{
    background-color: {p.accent_hover};
    color: #FFFFFF;
    border-color: {p.accent_hover};
}}
QPushButton[iconOnly="true"]:checked {{
    background-color: {p.accent_soft};
    color: {p.text_primary};
    border-color: {p.accent};
}}
QPushButton:disabled {{
    color: {disabled_text};
    border-color: {disabled_border};
    background-color: {disabled_bg};
}}
QLabel[role="muted"] {{
    color: {p.text_secondary};
    font-size: 11px;
}}
QLabel[role="section"] {{
    color: {p.text_primary};
    font-size: 13px;
    font-weight: 600;
}}
QLabel[role="accent"] {{
    color: {p.accent};
    font-weight: 600;
}}
QLabel[role="numeric"] {{
    font-family: "DejaVu Sans Mono", "Consolas", "SF Mono", monospace;
}}
QLabel:disabled, QCheckBox:disabled, QRadioButton:disabled {{
    color: {disabled_text};
}}
QToolTip {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    padding: 5px 8px;
    border-radius: 4px;
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {p.input_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 4px;
    padding: 3px 6px;
    min-height: 20px;
}}
QComboBox {{
    padding-right: 22px;
    combobox-popup: 0;
}}
QSpinBox, QDoubleSpinBox {{
    padding-right: 22px;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 18px;
    border-left: 1px solid {p.border};
    border-bottom: 1px solid {p.border};
    border-top-right-radius: 3px;
    background-color: {spin_btn_bg};
}}
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 18px;
    border-left: 1px solid {p.border};
    border-bottom-right-radius: 3px;
    background-color: {spin_btn_bg};
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: {p.accent_soft};
}}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url("{chev_up_url}");
    width: 9px;
    height: 9px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url("{chev_down_url}");
    width: 9px;
    height: 9px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {p.accent};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: {disabled_bg};
    color: {disabled_text};
    border-color: {disabled_border};
}}
QSpinBox::up-button:disabled, QDoubleSpinBox::up-button:disabled,
QSpinBox::down-button:disabled, QDoubleSpinBox::down-button:disabled,
QComboBox::drop-down:disabled {{
    background-color: {disabled_bg};
    border-color: {disabled_border};
}}
QCheckBox {{
    spacing: 6px;
}}
QCheckBox::indicator, QTreeWidget::indicator, QListWidget::indicator {{
    width: 15px;
    height: 15px;
    border: 1.5px solid {checkbox_border};
    border-radius: 3px;
    background-color: {p.input_bg};
}}
QCheckBox::indicator:hover, QTreeWidget::indicator:hover, QListWidget::indicator:hover {{
    border-color: {p.accent};
    background-color: {p.accent_soft};
}}
QCheckBox::indicator:checked, QTreeWidget::indicator:checked, QListWidget::indicator:checked {{
    background-color: {p.accent};
    border: 1.5px solid {p.accent};
    image: url("{checkmark_url}");
}}
QCheckBox::indicator:checked:hover,
QTreeWidget::indicator:checked:hover,
QListWidget::indicator:checked:hover {{
    background-color: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QCheckBox::indicator:disabled,
QTreeWidget::indicator:disabled,
QListWidget::indicator:disabled {{
    border-color: {p.border};
    background-color: {checkbox_disabled_fill};
}}
QCheckBox::indicator:checked:disabled,
QTreeWidget::indicator:checked:disabled,
QListWidget::indicator:checked:disabled {{
    background-color: {p.border_strong};
    border-color: {p.border_strong};
    image: url("{checkmark_url}");
}}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 20px;
    border: none;
    border-left: 1px solid {p.border};
    border-top-right-radius: 3px;
    border-bottom-right-radius: 3px;
    background-color: {spin_btn_bg};
}}
QComboBox::drop-down:hover {{
    background-color: {p.accent_soft};
}}
QComboBox::down-arrow {{
    image: url("{chev_down_url}");
    width: 10px;
    height: 10px;
}}
QTreeView::branch:has-children:!has-siblings:closed,
QTreeView::branch:closed:has-children:has-siblings {{
    image: url("{chev_right_url}");
}}
QTreeView::branch:open:has-children:!has-siblings,
QTreeView::branch:open:has-children:has-siblings {{
    image: url("{chev_down_url}");
}}
QComboBox QAbstractItemView {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    selection-background-color: {p.accent};
    selection-color: #FFFFFF;
    border: 1px solid {p.border};
    outline: 0px;
}}

QTreeWidget, QListWidget, QListView, QTableWidget {{
    background-color: {p.surface_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 4px;
    alternate-background-color: {p.window_bg};
}}
QTreeWidget::item:selected, QListWidget::item:selected,
QListView::item:selected, QTableWidget::item:selected {{
    background-color: {p.accent_soft};
    color: {p.text_primary};
}}
QHeaderView::section {{
    background-color: {p.window_bg};
    color: {p.text_secondary};
    padding: 4px 6px;
    border: none;
    border-right: 1px solid {p.border};
    border-bottom: 1px solid {p.border};
    font-weight: 600;
}}
QHeaderView::section:last {{
    border-right: none;
}}
QTableCornerButton::section {{
    background-color: {p.window_bg};
    border: none;
    border-right: 1px solid {p.border};
    border-bottom: 1px solid {p.border};
}}
QFrame[collapsibleCard="true"] {{
    background-color: {p.surface_bg};
    border: 1px solid {p.border};
    border-radius: 6px;
}}
QPushButton[collapsibleHeader="true"],
QPushButton[collapsibleHeader="true"]:checked,
QPushButton[collapsibleHeader="true"]:pressed {{
    text-align: left;
    font-weight: 600;
    padding: 5px 8px;
    background-color: {p.window_bg};
    color: {p.text_primary};
    border: none;
    border-radius: 5px;
}}
QPushButton[collapsibleHeader="true"][expanded="true"],
QPushButton[collapsibleHeader="true"][expanded="true"]:checked,
QPushButton[collapsibleHeader="true"][expanded="true"]:pressed {{
    border-bottom: 1px solid {p.border};
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
}}
QPushButton[collapsibleHeader="true"]:hover,
QPushButton[collapsibleHeader="true"]:checked:hover {{
    background-color: {p.accent_soft};
    color: {p.text_primary};
}}

QGroupBox {{
    border: 1px solid {p.border};
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 10px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
    color: {p.text_secondary};
}}
QGroupBox:disabled {{
    border-color: {disabled_border};
}}
QGroupBox::title:disabled {{
    color: {disabled_text};
}}

QSlider::groove:horizontal {{
    height: 4px;
    background: {p.border};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {p.accent};
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}}
QSlider::handle:horizontal:disabled {{
    background: {disabled_text};
}}
QSlider::sub-page:horizontal {{
    background: {p.accent};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal:disabled {{
    background: {disabled_border};
}}

QSplitter::handle {{
    background-color: {p.window_bg};
}}
QSplitter::handle:horizontal {{
    width: 4px;
}}
QSplitter::handle:vertical {{
    height: 4px;
}}
QSplitter::handle:hover {{
    background-color: {p.accent_soft};
}}

QStatusBar {{
    background-color: {p.surface_bg};
    color: {p.text_secondary};
    border-top: 1px solid {p.border};
}}
QStatusBar::item {{
    border: none;
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}
QScrollArea[framedTray="true"] {{
    border: 1px solid {p.border};
    border-radius: 6px;
    background-color: {p.surface_bg};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p.scrollbar_handle};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.scrollbar_handle_hover};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {p.scrollbar_handle};
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {p.scrollbar_handle_hover};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
}}
"""
