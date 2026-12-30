from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric, make_sketch_fabric
from gracie_blue.ui.icons import ALL_SLOT_COLORS, render_ui_icon
from gracie_blue.ui.theme import StudioPalette

DEFAULT_SLOT_NAMES: tuple[str, ...] = (
    "Indigo",
    "Snow",
    "Ochre",
    "Sage",
    "Terracotta",
    "Slate",
)
MAX_QUICK_SLOT_CHIPS: int = 10


def slot_default_color_hex(slot_num: int) -> str:
    """Return the default hex color for a 1-based color slot index."""
    idx = (max(1, int(slot_num)) - 1) % len(ALL_SLOT_COLORS)
    return ALL_SLOT_COLORS[idx]


def slot_default_name(slot_num: int) -> str:
    """Return the default human-readable name for a 1-based color slot index."""
    n = max(1, int(slot_num))
    if n <= len(DEFAULT_SLOT_NAMES):
        return DEFAULT_SLOT_NAMES[n - 1]
    return f"Slot {n}"


def make_default_slot_fabrics(slot_count: int) -> dict[int, Fabric]:
    """Build default sketch Fabric objects for color slots 1..slot_count."""
    count = max(1, int(slot_count))
    return {
        s_num: make_sketch_fabric(slot_default_color_hex(s_num), slot_default_name(s_num))
        for s_num in range(1, count + 1)
    }


def is_text_input_focused(dialog: QWidget) -> bool:
    """Return True when a text field or spinbox inside ``dialog`` currently holds focus."""
    focus_w = QApplication.focusWidget()
    if focus_w is None:
        focus_w = dialog.focusWidget()
    if focus_w is None:
        return False
    if focus_w is not dialog and not dialog.isAncestorOf(focus_w):
        return False
    return isinstance(focus_w, (QLineEdit, QAbstractSpinBox, QTextEdit, QPlainTextEdit))


def build_tool_rail(palette: StudioPalette) -> tuple[QWidget, QVBoxLayout]:
    """Create the shared 46px vertical icon-first left tool rail."""
    tool_rail = QWidget()
    tool_rail.setObjectName("StudioToolRail")
    tool_rail.setFixedWidth(46)
    tool_rail.setStyleSheet(
        f"#StudioToolRail {{ background-color: {palette.surface_bg}; "
        f"border-right: 1px solid {palette.border}; }}"
    )
    rail_layout = QVBoxLayout(tool_rail)
    rail_layout.setContentsMargins(6, 8, 6, 8)
    rail_layout.setSpacing(6)
    return tool_rail, rail_layout


def make_tool_rail_button(
    icon: QIcon,
    tooltip: str,
    group: QButtonGroup,
    on_click: Callable[[], None],
) -> QPushButton:
    """Create a checkable 34×32 icon-only tool rail button."""
    btn = QPushButton("")
    btn.setProperty("iconOnly", True)
    btn.setCheckable(True)
    btn.setIcon(icon)
    btn.setIconSize(QSize(18, 18))
    btn.setFixedSize(34, 32)
    btn.setToolTip(tooltip)
    btn.clicked.connect(lambda _c=False: on_click())
    group.addButton(btn)
    return btn


def make_icon_action_button(
    icon_name: str,
    tooltip: str,
    *,
    dark_mode: bool,
) -> QPushButton:
    """Create a compact 28×26 icon-only top-bar action button."""
    btn = QPushButton("")
    btn.setProperty("iconOnly", True)
    btn.setIcon(render_ui_icon(icon_name, size=16, dark_mode=dark_mode))
    btn.setIconSize(QSize(16, 16))
    btn.setFixedSize(28, 26)
    btn.setToolTip(tooltip)
    return btn


def build_options_bar(
    palette: StudioPalette,
    *,
    initial_title: str,
    badge_tooltip: str,
    dark_mode: bool,
) -> tuple[QWidget, QHBoxLayout, QLabel]:
    """Create the top contextual options bar with the studio tool badge."""
    options_bar = QWidget()
    options_bar.setObjectName("StudioOptionsBar")
    options_bar.setStyleSheet(
        f"#StudioOptionsBar {{ background-color: {palette.surface_bg}; "
        f"border-bottom: 1px solid {palette.border}; }}"
    )
    opt_layout = QHBoxLayout(options_bar)
    opt_layout.setContentsMargins(10, 5, 10, 5)
    opt_layout.setSpacing(6)

    tool_badge = QLabel(initial_title)
    tool_badge.setToolTip(badge_tooltip)
    badge_bg = "#323742" if dark_mode else "#E2E8F0"
    badge_fg = "#F3F4F6" if dark_mode else "#1E293B"
    tool_badge.setStyleSheet(
        f"font-weight: 600; padding: 3px 8px; border-radius: 4px; "
        f"background-color: {badge_bg}; color: {badge_fg}; "
        f"border: 1px solid {palette.border};"
    )
    opt_layout.addWidget(tool_badge)
    return options_bar, opt_layout, tool_badge


def build_inspector_scroll(
    palette: StudioPalette,
    *,
    min_width: int = 340,
) -> tuple[QScrollArea, QWidget, QVBoxLayout]:
    """Create the right scrollable inspector container with consistent studio styling."""
    inspector_scroll = QScrollArea()
    inspector_scroll.setObjectName("StudioInspectorScroll")
    inspector_scroll.setWidgetResizable(True)
    inspector_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    inspector_scroll.setMinimumWidth(min_width)
    inspector_scroll.setStyleSheet(
        f"#StudioInspectorScroll {{ background-color: {palette.surface_bg}; "
        f"border: 1px solid {palette.border}; border-radius: 6px; }}"
    )

    inspector_host = QWidget()
    inspector_host.setObjectName("StudioInspectorHost")
    inspector_host.setStyleSheet(
        f"#StudioInspectorHost {{ background-color: {palette.surface_bg}; }}"
    )
    right_layout = QVBoxLayout(inspector_host)
    right_layout.setContentsMargins(10, 8, 10, 10)
    right_layout.setSpacing(10)
    return inspector_scroll, inspector_host, right_layout


def configure_compact_combo(
    combo: QComboBox,
    *,
    min_chars: int = 10,
    max_width: int | None = None,
    expand: bool | None = None,
) -> QComboBox:
    """Prevent long combo items from inflating min width while letting form combos expand."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(max(4, int(min_chars)))
    if max_width is not None:
        combo.setMaximumWidth(int(max_width))
    should_expand = (max_width is None) if expand is None else bool(expand)
    if should_expand:
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    view = combo.view()
    if view is not None:
        view.setTextElideMode(Qt.TextElideMode.ElideNone)
    return combo


def configure_wrapping_label(label: QLabel) -> QLabel:
    """Allow wrapped labels to shrink cleanly without pushing parent layouts wider."""
    label.setWordWrap(True)
    label.setMinimumWidth(0)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


def apply_visibility_map(pairs: Sequence[tuple[QWidget, bool]]) -> None:
    """Hide outgoing widgets before showing incoming ones so bars never stretch."""
    for widget, visible in pairs:
        if not visible:
            widget.setVisible(False)
    for widget, visible in pairs:
        if visible:
            widget.setVisible(True)


def fit_dialog_to_screen(
    dialog: QWidget,
    preferred_w: int,
    preferred_h: int,
    *,
    min_w: int = 640,
    min_h: int = 480,
    margin_x: int = 48,
    margin_y: int = 72,
    available_size: tuple[int, int] | None = None,
) -> None:
    """Resize ``dialog`` to fit cleanly within the active screen at low-res or high DPI."""
    target_w = int(preferred_w)
    target_h = int(preferred_h)
    if available_size is not None:
        avail_w, avail_h = int(available_size[0]), int(available_size[1])
        if avail_w >= min_w and avail_h >= min_h:
            target_w = min(target_w, max(min_w, avail_w - int(margin_x)))
            target_h = min(target_h, max(min_h, avail_h - int(margin_y)))
    else:
        screen = dialog.screen() or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            # Skip synthetic 800x800 offscreen test screens; clamp real desktop/HiDPI displays.
            if avail.width() >= 1024 and avail.height() >= 600:
                target_w = min(target_w, max(min_w, avail.width() - int(margin_x)))
                target_h = min(target_h, max(min_h, avail.height() - int(margin_y)))
    dialog.resize(target_w, target_h)


def build_studio_splitter(
    canvas: QWidget,
    inspector_scroll: QWidget,
    *,
    initial_sizes: tuple[int, int] = (700, 380),
) -> QSplitter:
    """Create the horizontal resizable Canvas | Inspector splitter."""
    splitter = QSplitter(Qt.Orientation.Horizontal)
    splitter.setChildrenCollapsible(False)
    splitter.addWidget(canvas)
    splitter.addWidget(inspector_scroll)
    splitter.setStretchFactor(0, 1)
    splitter.setStretchFactor(1, 0)
    splitter.setSizes(list(initial_sizes))
    return splitter


def build_studio_footer(
    palette: StudioPalette,
    *,
    initial_hint: str,
) -> tuple[QWidget, QVBoxLayout, QLabel, QLabel]:
    """Create the shared studio footer containing status hint, zoom readout, and action row."""
    footer = QWidget()
    footer.setObjectName("StudioFooter")
    footer.setStyleSheet(
        f"#StudioFooter {{ background-color: {palette.surface_bg}; "
        f"border-top: 1px solid {palette.border}; }}"
    )
    footer_layout = QVBoxLayout(footer)
    footer_layout.setContentsMargins(10, 6, 10, 8)
    footer_layout.setSpacing(6)

    status_row = QHBoxLayout()
    status_row.setContentsMargins(0, 0, 0, 0)
    hint_label = QLabel(initial_hint)
    hint_label.setMinimumWidth(0)
    hint_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    hint_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
    zoom_label = QLabel("Zoom: 100%")
    zoom_label.setStyleSheet(f"color: {palette.text_secondary}; border: none;")
    status_row.addWidget(hint_label, 1)
    status_row.addWidget(zoom_label)
    footer_layout.addLayout(status_row)
    return footer, footer_layout, hint_label, zoom_label


def style_slot_chip_button(
    btn: QPushButton,
    *,
    slot_num: int,
    hex_col: str,
    label: str,
    palette: StudioPalette,
    shortcut_hint: str | None = None,
) -> None:
    """Apply consistent swatch chip styling and tooltip to a quick slot button."""
    text_color = "#111827" if QColor(hex_col).lightness() > 150 else "#FFFFFF"
    btn.setStyleSheet(
        f"QPushButton {{ background-color: {hex_col}; color: {text_color}; "
        f"padding: 0px; border: 1px solid {palette.border_strong}; "
        "border-radius: 3px; font-weight: 600; } "
        f"QPushButton:hover {{ background-color: {hex_col}; color: {text_color}; "
        f"border: 1.5px solid {palette.accent}; }} "
        f"QPushButton:pressed, QPushButton:checked, QPushButton:checked:hover {{ "
        f"background-color: {hex_col}; color: {text_color}; "
        f"border: 2.5px solid {palette.accent}; }}"
    )
    prefix = f"{shortcut_hint} — " if shortcut_hint else ""
    btn.setToolTip(f"Slot {slot_num}: {label} ({prefix}right-click to pick fabric/color)")


def bind_standard_studio_shortcuts(
    dialog: QWidget,
    *,
    on_undo: Callable[[], None],
    on_redo: Callable[[], None],
    on_fit: Callable[[], None],
    on_zoom_in: Callable[[], None],
    on_zoom_out: Callable[[], None],
) -> list[QShortcut]:
    """Bind Undo, Redo, Fit, Zoom In, and Zoom Out shortcuts consistently."""
    return [
        QShortcut(QKeySequence.StandardKey.Undo, dialog, activated=on_undo),
        QShortcut(QKeySequence.StandardKey.Redo, dialog, activated=on_redo),
        QShortcut(QKeySequence("Ctrl+0"), dialog, activated=on_fit),
        QShortcut(QKeySequence("Ctrl++"), dialog, activated=on_zoom_in),
        QShortcut(QKeySequence("Ctrl+="), dialog, activated=on_zoom_in),
        QShortcut(QKeySequence("Ctrl+-"), dialog, activated=on_zoom_out),
    ]
