from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    DisplayUnits,
)
from gracie_blue.operations.units import display_to_inches, inches_to_display, unit_suffix
from gracie_blue.ui.theme import get_studio_palette


def configure_compact_form(form: QFormLayout) -> None:
    """Apply consistent studio form margins, spacing, and alignment."""
    form.setContentsMargins(6, 5, 6, 5)
    form.setHorizontalSpacing(8)
    form.setVerticalSpacing(5)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

PAGE_EMPTY = 0
PAGE_GRID = 1
PAGE_BORDER = 2
PAGE_FREEFORM = 3
PAGE_REFERENCE = 4
PAGE_FPP = 5


class AutoHeightStackedWidget(QStackedWidget):
    """QStackedWidget whose sizeHint tracks only the currently active page."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.currentChanged.connect(self._sync_page_policies)

    def addWidget(self, widget: QWidget) -> int:
        idx = super().addWidget(widget)
        self._sync_page_policies()
        return idx

    def _sync_page_policies(self) -> None:
        cur = self.currentWidget()
        for idx in range(self.count()):
            page = self.widget(idx)
            if page is cur:
                page.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            else:
                page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        if cur is not None:
            cur.adjustSize()
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        cur = self.currentWidget()
        if cur is not None:
            return cur.sizeHint()
        return super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        cur = self.currentWidget()
        if cur is not None:
            return cur.minimumSizeHint()
        return super().minimumSizeHint()


def sync_form_row_enabled(
    form: QFormLayout,
    field: QWidget,
    enabled: bool,
    *,
    disabled_reason: str = "",
    hide_when_disabled: bool = False,
) -> None:
    """Enable/disable (and optionally hide) a form row together with its label & tooltip."""
    field.setEnabled(enabled)
    label = form.labelForField(field)
    if label is not None:
        label.setEnabled(enabled)
    form.setRowVisible(field, enabled or not hide_when_disabled)
    if disabled_reason:
        if field.property("_origToolTip") is None:
            field.setProperty("_origToolTip", field.toolTip())
        orig = str(field.property("_origToolTip") or "")
        tip = orig if enabled else disabled_reason
        field.setToolTip(tip)
        if label is not None:
            label.setToolTip("" if enabled else disabled_reason)


class CollapsibleSection(QWidget):
    """Collapsible 4-sided framed card section with clickable ▾/▸ disclosure header."""

    def __init__(
        self,
        title: str,
        *,
        expanded: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._expanded = expanded
        self._summary = ""

        self.card_frame = QFrame(self)
        self.card_frame.setObjectName("CollapsibleCard")
        self.card_frame.setProperty("collapsibleCard", True)

        self.toggle_button = QPushButton()
        self.toggle_button.setObjectName("CollapsibleHeader")
        self.toggle_button.setProperty("collapsibleHeader", True)
        self.toggle_button.setProperty("expanded", expanded)
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(expanded)
        self.toggle_button.setFlat(True)
        self.toggle_button.setMinimumWidth(0)
        self.toggle_button.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.toggle_button.toggled.connect(self.set_expanded)

        self.body = QWidget()
        self.body.setVisible(expanded)

        card_layout = QVBoxLayout(self.card_frame)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)
        card_layout.addWidget(self.toggle_button)
        card_layout.addWidget(self.body)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 4)
        outer.setSpacing(0)
        outer.addWidget(self.card_frame)
        self.set_dark_mode(False)
        self._refresh_header()

    def set_dark_mode(self, dark_mode: bool) -> None:
        pal = get_studio_palette("dark" if dark_mode else "light")
        self._dark_mode = bool(dark_mode)
        self.card_frame.setStyleSheet(
            f"#CollapsibleCard {{ background-color: {pal.surface_bg}; "
            f"border: 1px solid {pal.border}; border-radius: 6px; }}"
        )
        self._apply_header_style()

    def _apply_header_style(self) -> None:
        pal = get_studio_palette("dark" if getattr(self, "_dark_mode", False) else "light")
        if self._expanded:
            bottom_rule = (
                f"border-bottom: 1px solid {pal.border}; "
                "border-bottom-left-radius: 0px; border-bottom-right-radius: 0px;"
            )
        else:
            bottom_rule = "border-bottom: none;"
        self.toggle_button.setStyleSheet(
            "QPushButton, QPushButton:checked, QPushButton:pressed { "
            "text-align: left; font-weight: 600; padding: 5px 8px; "
            f"background-color: {pal.window_bg}; color: {pal.text_primary}; "
            f"border: none; border-radius: 5px; {bottom_rule} }} "
            "QPushButton:hover, QPushButton:checked:hover { "
            f"background-color: {pal.accent_soft}; color: {pal.text_primary}; }}"
        )

    def set_summary(self, summary: str) -> None:
        """Set optional right-side metadata shown inline in the section header."""
        cleaned = summary.strip()
        if cleaned != self._summary:
            self._summary = cleaned
            self._refresh_header()

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.body.setVisible(self._expanded)
        self.toggle_button.setProperty("expanded", self._expanded)
        self.toggle_button.blockSignals(True)
        self.toggle_button.setChecked(self._expanded)
        self.toggle_button.blockSignals(False)
        self._apply_header_style()
        self._refresh_header()
        self.updateGeometry()
        parent = self.parentWidget()
        while parent is not None:
            parent.updateGeometry()
            if isinstance(parent, AutoHeightStackedWidget):
                if parent.parentWidget() is not None:
                    parent.parentWidget().updateGeometry()
                break
            parent = parent.parentWidget()

    def _refresh_header(self) -> None:
        arrow = "▾" if self._expanded else "▸"
        safe_title = self._title.replace("&", "&&")
        if self._summary:
            safe_summary = self._summary.replace("&", "&&")
            self.toggle_button.setText(f"{arrow}  {safe_title}   ·   {safe_summary}")
        else:
            self.toggle_button.setText(f"{arrow}  {safe_title}")


class _LengthSpinBox(QDoubleSpinBox):
    """Spinbox storing internal limits in inches while displaying in in / mm / cm."""

    def __init__(self, min_in: float, max_in: float, default_in: float) -> None:
        super().__init__()
        self._min_in = min_in
        self._max_in = max_in
        self._units: DisplayUnits = "in"
        self._apply_unit_config("in", default_in)

    def inches(self) -> float:
        return display_to_inches(self.value(), self._units)

    def set_inches(self, value_in: float) -> None:
        self.setValue(inches_to_display(value_in, self._units))

    def set_display_units(self, units: DisplayUnits) -> None:
        if self._units == units:
            return
        cur_in = self.inches()
        self._apply_unit_config(units, cur_in)

    def _apply_unit_config(self, units: DisplayUnits, value_in: float) -> None:
        self._units = units
        self.setRange(
            inches_to_display(self._min_in, units),
            inches_to_display(self._max_in, units),
        )
        self.setDecimals(1 if units == "mm" else 2)
        self.setSingleStep(5.0 if units == "mm" else (1.0 if units == "cm" else 0.5))
        self.setSuffix(" in" if units == "in" else unit_suffix(units))
        self.setValue(inches_to_display(value_in, units))
