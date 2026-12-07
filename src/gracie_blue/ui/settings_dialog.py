from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import DisplayUnits
from gracie_blue.storage.export import PdfPageSizeName
from gracie_blue.ui.theme import ThemeName


def _as_bool(value: object, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("true", "1", "yes", "on"):
        return True
    if text in ("false", "0", "no", "off"):
        return False
    return default


@dataclass
class StudioPreferences:
    """User-configurable Gracie Blue application preferences persisted via QSettings."""

    theme: ThemeName = "light"
    show_welcome_on_startup: bool = True
    default_display_units: DisplayUnits = "in"
    show_rulers: bool = True
    show_grid_lines: bool = True
    show_seam_lines: bool = True
    snap_guides_enabled: bool = True

    default_seam_allowance_in: float = 0.25
    default_fabric_wof_in: float = 42.0
    default_waste_buffer_pct: int = 15
    default_pdf_page_size: PdfPageSizeName = "letter"

    autosave_enabled: bool = True
    autosave_interval_sec: int = 60
    undo_history_max_steps: int = 100
    swatch_inbox_dir: str = ""

    @classmethod
    def load_from_qsettings(cls, settings: QSettings) -> StudioPreferences:
        raw_theme = str(settings.value("ui/theme", "light") or "light")
        theme: ThemeName = "dark" if raw_theme == "dark" else "light"

        raw_units = str(settings.value("defaults/display_units", "in") or "in")
        units: DisplayUnits = raw_units if raw_units in ("in", "mm", "cm") else "in"  # type: ignore[assignment]

        raw_page = str(settings.value("defaults/pdf_page_size", "letter") or "letter")
        page_size: PdfPageSizeName = "a4" if raw_page == "a4" else "letter"

        def _float(key: str, default: float, lo: float, hi: float) -> float:
            try:
                val = float(settings.value(key, default))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                val = default
            return max(lo, min(hi, val))

        def _int(key: str, default: int, lo: int, hi: int) -> int:
            try:
                val = int(settings.value(key, default))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                val = default
            return max(lo, min(hi, val))

        return cls(
            theme=theme,
            show_welcome_on_startup=_as_bool(
                settings.value("ui/show_welcome_on_startup", True), True
            ),
            default_display_units=units,
            show_rulers=_as_bool(settings.value("ui/show_rulers", True), True),
            show_grid_lines=_as_bool(settings.value("ui/show_grid_lines", True), True),
            show_seam_lines=_as_bool(settings.value("ui/show_seam_lines", True), True),
            snap_guides_enabled=_as_bool(settings.value("ui/snap_guides", True), True),
            default_seam_allowance_in=_float("defaults/seam_allowance_in", 0.25, 0.125, 1.0),
            default_fabric_wof_in=_float("defaults/fabric_wof_in", 42.0, 20.0, 120.0),
            default_waste_buffer_pct=_int("defaults/waste_buffer_pct", 15, 0, 50),
            default_pdf_page_size=page_size,
            autosave_enabled=_as_bool(settings.value("autosave/enabled", True), True),
            autosave_interval_sec=_int("autosave/interval_sec", 60, 15, 600),
            undo_history_max_steps=_int("history/max_steps", 100, 20, 500),
            swatch_inbox_dir=str(settings.value("swatches/inbox_dir", "") or "").strip(),
        )

    def save_to_qsettings(self, settings: QSettings) -> None:
        settings.setValue("ui/theme", self.theme)
        settings.setValue("ui/show_welcome_on_startup", self.show_welcome_on_startup)
        settings.setValue("defaults/display_units", self.default_display_units)
        settings.setValue("ui/show_rulers", self.show_rulers)
        settings.setValue("ui/show_grid_lines", self.show_grid_lines)
        settings.setValue("ui/show_seam_lines", self.show_seam_lines)
        settings.setValue("ui/snap_guides", self.snap_guides_enabled)
        settings.setValue("defaults/seam_allowance_in", self.default_seam_allowance_in)
        settings.setValue("defaults/fabric_wof_in", self.default_fabric_wof_in)
        settings.setValue("defaults/waste_buffer_pct", self.default_waste_buffer_pct)
        settings.setValue("defaults/pdf_page_size", self.default_pdf_page_size)
        settings.setValue("autosave/enabled", self.autosave_enabled)
        settings.setValue("autosave/interval_sec", self.autosave_interval_sec)
        settings.setValue("history/max_steps", self.undo_history_max_steps)
        settings.setValue("swatches/inbox_dir", self.swatch_inbox_dir)
        settings.sync()


class SettingsDialog(QDialog):
    """Application Settings / Preferences dialog organized into General, Quilting & Storage tabs."""

    preferences_applied = Signal(object)  # StudioPreferences

    def __init__(
        self,
        preferences: StudioPreferences,
        *,
        library_path: Path | str = "",
        swatch_dir: Path | str = "",
        autosave_dir: Path | str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings — Gracie Blue")
        self.setMinimumSize(520, 420)

        self.tabs = QTabWidget(self)
        self._build_general_tab()
        self._build_quilting_tab()
        self._build_storage_tab(library_path, swatch_dir, autosave_dir)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Apply
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        self.buttons.accepted.connect(self._on_ok)
        self.buttons.rejected.connect(self.reject)
        apply_btn = self.buttons.button(QDialogButtonBox.StandardButton.Apply)
        if apply_btn is not None:
            apply_btn.clicked.connect(self._on_apply)
        restore_btn = self.buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        if restore_btn is not None:
            restore_btn.clicked.connect(self._on_restore_defaults)

        root = QVBoxLayout(self)
        root.addWidget(self.tabs, 1)
        root.addWidget(self.buttons)

        self._load_values(preferences)

    # ------------------------------------------------------------------
    # Tabs
    # ------------------------------------------------------------------

    def _build_general_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        appear_group = QGroupBox("Appearance && Startup")
        appear_form = QFormLayout(appear_group)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Light Studio", "light")
        self.theme_combo.addItem("Dark Studio", "dark")

        self.units_combo = QComboBox()
        self.units_combo.addItem("Inches (in)", "in")
        self.units_combo.addItem("Millimeters (mm)", "mm")
        self.units_combo.addItem("Centimeters (cm)", "cm")

        self.show_welcome_check = QCheckBox(
            "Show Welcome / Start Screen on launch"
        )

        appear_form.addRow("Studio Theme:", self.theme_combo)
        appear_form.addRow("Default Display Units:", self.units_combo)
        appear_form.addRow("", self.show_welcome_check)

        canvas_group = QGroupBox("Canvas Display Aids")
        canvas_layout = QVBoxLayout(canvas_group)
        self.show_rulers_check = QCheckBox("Show synchronized edge rulers")
        self.show_grid_check = QCheckBox("Show grid guide lines")
        self.show_seams_check = QCheckBox("Show patch seam lines")
        self.snap_guides_check = QCheckBox("Enable alignment snap guides for freeform items")
        for chk in (
            self.show_rulers_check,
            self.show_grid_check,
            self.show_seams_check,
            self.snap_guides_check,
        ):
            canvas_layout.addWidget(chk)

        layout.addWidget(appear_group)
        layout.addWidget(canvas_group)
        layout.addStretch(1)
        self.tabs.addTab(tab, "General && Appearance")

    def _build_quilting_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        defaults_group = QGroupBox("New Quilt && Cutting Defaults")
        form = QFormLayout(defaults_group)

        self.seam_allowance_spin = QDoubleSpinBox()
        self.seam_allowance_spin.setRange(0.125, 1.0)
        self.seam_allowance_spin.setDecimals(3)
        self.seam_allowance_spin.setSingleStep(0.0625)
        self.seam_allowance_spin.setSuffix('"')

        self.wof_spin = QDoubleSpinBox()
        self.wof_spin.setRange(20.0, 120.0)
        self.wof_spin.setDecimals(1)
        self.wof_spin.setSingleStep(2.0)
        self.wof_spin.setSuffix('"')

        self.waste_buffer_spin = QSpinBox()
        self.waste_buffer_spin.setRange(0, 50)
        self.waste_buffer_spin.setSuffix("%")

        self.pdf_page_size_combo = QComboBox()
        self.pdf_page_size_combo.addItem('US Letter (8.5" × 11")', "letter")
        self.pdf_page_size_combo.addItem("A4 (210mm × 297mm)", "a4")

        form.addRow("Default Seam Allowance:", self.seam_allowance_spin)
        form.addRow("Default Fabric Width (WOF):", self.wof_spin)
        form.addRow("Default Yardage Waste Buffer:", self.waste_buffer_spin)
        form.addRow("Default Printable PDF Paper:", self.pdf_page_size_combo)

        layout.addWidget(defaults_group)
        layout.addStretch(1)
        self.tabs.addTab(tab, "Quilting && Printing")

    def _build_storage_tab(
        self,
        library_path: Path | str,
        swatch_dir: Path | str,
        autosave_dir: Path | str,
    ) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        perf_group = QGroupBox("Autosave && History")
        form = QFormLayout(perf_group)

        self.autosave_enabled_check = QCheckBox("Enable periodic crash-recovery autosave")
        self.autosave_interval_spin = QSpinBox()
        self.autosave_interval_spin.setRange(15, 600)
        self.autosave_interval_spin.setSingleStep(15)
        self.autosave_interval_spin.setSuffix(" sec")
        self._perf_form = form
        self.autosave_enabled_check.toggled.connect(self._sync_autosave_enabled)

        self.undo_steps_spin = QSpinBox()
        self.undo_steps_spin.setRange(20, 500)
        self.undo_steps_spin.setSingleStep(20)
        self.undo_steps_spin.setSuffix(" steps")

        form.addRow("", self.autosave_enabled_check)
        form.addRow("Autosave Interval:", self.autosave_interval_spin)
        form.addRow("Undo History Limit:", self.undo_steps_spin)

        paths_group = QGroupBox("Data Locations && Fabric Inbox")
        paths_form = QFormLayout(paths_group)
        inbox_row = QHBoxLayout()
        self.swatch_inbox_edit = QLineEdit()
        self.swatch_inbox_edit.setPlaceholderText(
            "Optional watched folder for phone/scanner photos (KDE Connect / Syncthing)"
        )
        inbox_browse = QPushButton("Browse…")
        inbox_browse.clicked.connect(self._on_browse_inbox)
        inbox_row.addWidget(self.swatch_inbox_edit, 1)
        inbox_row.addWidget(inbox_browse)
        paths_form.addRow("Fabric Inbox Folder:", inbox_row)
        for label, value in (
            ("Central Library DB:", str(library_path or "—")),
            ("Managed Swatches:", str(swatch_dir or "—")),
            ("Autosave Folder:", str(autosave_dir or "—")),
        ):
            lbl = QLabel(value)
            lbl.setWordWrap(True)
            paths_form.addRow(label, lbl)

        layout.addWidget(perf_group)
        layout.addWidget(paths_group)
        layout.addStretch(1)
        self.tabs.addTab(tab, "Autosave && Storage")

    # ------------------------------------------------------------------
    # State sync
    # ------------------------------------------------------------------

    def _load_values(self, prefs: StudioPreferences) -> None:
        idx = self.theme_combo.findData(prefs.theme)
        self.theme_combo.setCurrentIndex(idx if idx >= 0 else 0)
        u_idx = self.units_combo.findData(prefs.default_display_units)
        self.units_combo.setCurrentIndex(u_idx if u_idx >= 0 else 0)
        self.show_welcome_check.setChecked(prefs.show_welcome_on_startup)
        self.show_rulers_check.setChecked(prefs.show_rulers)
        self.show_grid_check.setChecked(prefs.show_grid_lines)
        self.show_seams_check.setChecked(prefs.show_seam_lines)
        self.snap_guides_check.setChecked(prefs.snap_guides_enabled)

        self.seam_allowance_spin.setValue(prefs.default_seam_allowance_in)
        self.wof_spin.setValue(prefs.default_fabric_wof_in)
        self.waste_buffer_spin.setValue(prefs.default_waste_buffer_pct)
        p_idx = self.pdf_page_size_combo.findData(prefs.default_pdf_page_size)
        self.pdf_page_size_combo.setCurrentIndex(p_idx if p_idx >= 0 else 0)

        self.autosave_enabled_check.setChecked(prefs.autosave_enabled)
        self.autosave_interval_spin.setValue(prefs.autosave_interval_sec)
        self._sync_autosave_enabled(prefs.autosave_enabled)
        self.undo_steps_spin.setValue(prefs.undo_history_max_steps)
        self.swatch_inbox_edit.setText(prefs.swatch_inbox_dir)

    def _sync_autosave_enabled(self, enabled: bool) -> None:
        self.autosave_interval_spin.setEnabled(enabled)
        lbl = self._perf_form.labelForField(self.autosave_interval_spin)
        if lbl is not None:
            lbl.setEnabled(enabled)

    def _on_browse_inbox(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Select Watched Fabric Inbox Folder", self.swatch_inbox_edit.text().strip()
        )
        if chosen:
            self.swatch_inbox_edit.setText(chosen)

    def build_preferences(self) -> StudioPreferences:
        theme: ThemeName = "dark" if self.theme_combo.currentData() == "dark" else "light"
        units: DisplayUnits = str(self.units_combo.currentData() or "in")  # type: ignore[assignment]
        page_size: PdfPageSizeName = (
            "a4" if self.pdf_page_size_combo.currentData() == "a4" else "letter"
        )
        return StudioPreferences(
            theme=theme,
            show_welcome_on_startup=self.show_welcome_check.isChecked(),
            default_display_units=units,
            show_rulers=self.show_rulers_check.isChecked(),
            show_grid_lines=self.show_grid_check.isChecked(),
            show_seam_lines=self.show_seams_check.isChecked(),
            snap_guides_enabled=self.snap_guides_check.isChecked(),
            default_seam_allowance_in=self.seam_allowance_spin.value(),
            default_fabric_wof_in=self.wof_spin.value(),
            default_waste_buffer_pct=self.waste_buffer_spin.value(),
            default_pdf_page_size=page_size,
            autosave_enabled=self.autosave_enabled_check.isChecked(),
            autosave_interval_sec=self.autosave_interval_spin.value(),
            undo_history_max_steps=self.undo_steps_spin.value(),
            swatch_inbox_dir=self.swatch_inbox_edit.text().strip(),
        )

    def _on_apply(self) -> None:
        self.preferences_applied.emit(self.build_preferences())

    def _on_ok(self) -> None:
        self.preferences_applied.emit(self.build_preferences())
        self.accept()

    def _on_restore_defaults(self) -> None:
        self._load_values(StudioPreferences())
        apply_btn = self.buttons.button(QDialogButtonBox.StandardButton.Apply)
        if isinstance(apply_btn, QPushButton):
            apply_btn.setFocus()
