from __future__ import annotations

import random

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric
from gracie_blue.operations.pattern_engine import (
    SCRAPPY_CYCLE_LABELS,
    SCRAPPY_CYCLE_MODES,
    ScrappyCycleMode,
)
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import resolve_parent_palette


class ScrappyRandomizeDialog(QDialog):
    """Options dialog for Scrappy Randomize (fabric pool source + consistent background)."""

    def __init__(
        self,
        *,
        source_pools: dict[str, tuple[str, list[Fabric]]],
        all_fabrics: list[Fabric],
        target_summary: str,
        default_bg_fabric_name: str | None = None,
        is_wedding_ring: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Scrappy Randomize Fabrics")
        self.setMinimumWidth(440)
        self._source_pools = source_pools

        target_label = QLabel(target_summary)
        target_label.setStyleSheet("font-weight: 600;")

        # Fabric Pool Source
        pool_group = QGroupBox("Fabric Pool")
        pool_form = QFormLayout(pool_group)
        self.source_combo = QComboBox()
        for key, (label, fabs) in source_pools.items():
            self.source_combo.addItem(f"{label} ({len(fabs)} fabric(s))", key)
        self.source_combo.currentIndexChanged.connect(self._sync_controls)
        pool_form.addRow("Draw Fabrics From:", self.source_combo)

        self.cycle_mode_combo = QComboBox()
        for cmode in SCRAPPY_CYCLE_MODES:
            self.cycle_mode_combo.addItem(SCRAPPY_CYCLE_LABELS[cmode], cmode)
        pool_form.addRow("Color Cycling:", self.cycle_mode_combo)

        seed_row = QHBoxLayout()
        seed_row.setContentsMargins(0, 0, 0, 0)
        self.seed_spin = QSpinBox()
        self.seed_spin.setRange(0, 99999)
        self.seed_spin.setSpecialValueText("Auto (Random)")
        self.seed_spin.setValue(0)
        self.shuffle_seed_btn = QPushButton("Shuffle")
        self.shuffle_seed_btn.setProperty("compact", True)
        self.shuffle_seed_btn.clicked.connect(
            lambda: self.seed_spin.setValue(random.randint(1, 99999))
        )
        seed_row.addWidget(self.seed_spin, 1)
        seed_row.addWidget(self.shuffle_seed_btn)
        pool_form.addRow("Seed:", seed_row)

        # Consistent Background option
        bg_group = QGroupBox("Background Handling")
        bg_layout = QVBoxLayout(bg_group)
        bg_label = (
            "Keep Wedding Ring centers & melons consistent (randomize arcs & cornerstones)"
            if is_wedding_ring
            else "Keep a consistent background fabric (randomize foreground pieces only)"
        )
        self.keep_bg_check = QCheckBox(bg_label)
        self.keep_bg_check.setChecked(True)
        self.keep_bg_check.toggled.connect(self._sync_controls)

        bg_form = QFormLayout()
        self.bg_slot_combo = QComboBox()
        self.bg_slot_combo.addItem("Slot 2 (Default Secondary / Background)", 2)
        self.bg_slot_combo.addItem("Slot 1 (Primary)", 1)
        self.bg_slot_combo.addItem("Slot 3", 3)
        self.bg_slot_combo.addItem("Slot 4", 4)
        self.bg_slot_combo.setVisible(not is_wedding_ring)

        self.bg_fabric_combo = QComboBox()
        self.bg_fabric_combo.addItem("Keep each block's current background fabric", None)
        for fab in all_fabrics[:100]:
            self.bg_fabric_combo.addItem(render_fabric_icon(fab, 16), fab.name, fab)
        if default_bg_fabric_name is not None:
            for i in range(1, self.bg_fabric_combo.count()):
                f_obj = self.bg_fabric_combo.itemData(i)
                if isinstance(f_obj, Fabric) and f_obj.name == default_bg_fabric_name:
                    self.bg_fabric_combo.setCurrentIndex(i)
                    break

        if not is_wedding_ring:
            bg_form.addRow("Background Slot:", self.bg_slot_combo)
        bg_form.addRow("Background Fabric:", self.bg_fabric_combo)

        bg_layout.addWidget(self.keep_bg_check)
        bg_layout.addLayout(bg_form)

        pal = resolve_parent_palette(parent)
        self.warning_label = QLabel()
        self.warning_label.setStyleSheet(f"color: {pal.danger};")
        self.warning_label.setVisible(False)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Randomize!")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(target_label)
        root.addWidget(pool_group)
        root.addWidget(bg_group)
        root.addWidget(self.warning_label)
        root.addWidget(self.buttons)
        self._sync_controls()

    def _sync_controls(self) -> None:
        keep_bg = self.keep_bg_check.isChecked()
        self.bg_slot_combo.setEnabled(keep_bg)
        self.bg_fabric_combo.setEnabled(keep_bg)

        pool = self.selected_fabrics()
        ok_btn = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        has_fabrics = len(pool) > 0
        if ok_btn is not None:
            ok_btn.setEnabled(has_fabrics)
        self.warning_label.setVisible(not has_fabrics)
        if not has_fabrics:
            self.warning_label.setText(
                "Selected fabric pool is empty — choose another source above."
            )

    def selected_fabrics(self) -> list[Fabric]:
        key = str(self.source_combo.currentData() or "")
        entry = self._source_pools.get(key)
        return list(entry[1]) if entry is not None else []

    def keep_background_slot(self) -> int | None:
        if not self.keep_bg_check.isChecked():
            return None
        return int(self.bg_slot_combo.currentData() or 2)

    def background_fabric(self) -> Fabric | None:
        if not self.keep_bg_check.isChecked():
            return None
        data = self.bg_fabric_combo.currentData()
        return data if isinstance(data, Fabric) else None

    def cycle_mode(self) -> ScrappyCycleMode:
        return self.cycle_mode_combo.currentData() or "random"

    def seed(self) -> int | None:
        val = self.seed_spin.value()
        return val if val > 0 else None


class ModularFillDialog(QDialog):
    """Compact options dialog for Smart Modular Quilt / Row / Column fills."""

    def __init__(
        self,
        *,
        block_name: str,
        width_in: float,
        height_in: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Smart Modular Fill")
        self.setMinimumWidth(380)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        summary = QLabel(f'Fill with <b>{block_name}</b> ({width_in:g}" × {height_in:g}")')
        summary.setWordWrap(True)
        root.addWidget(summary)

        form = QFormLayout()
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Whole Quilt", "quilt")
        self.mode_combo.addItem("Horizontal Row Run", "row")
        self.mode_combo.addItem("Vertical Column Run", "column")
        self.mode_combo.currentIndexChanged.connect(self._sync_mode)

        self.gutter_spin = QDoubleSpinBox()
        self.gutter_spin.setRange(0.0, 6.0)
        self.gutter_spin.setDecimals(2)
        self.gutter_spin.setSingleStep(0.5)
        self.gutter_spin.setSuffix('"')
        self.gutter_spin.setValue(0.0)
        self.gutter_spin.setToolTip(
            "Optional sashing gap between filled blocks (0\" = flush seam-to-seam)"
        )

        self.brick_check = QCheckBox("Brick / Half-Drop Offset (odd rows shifted 50%)")
        self.alt_rotate_check = QCheckBox("Alternating Rotation (90° squares / 180° rectangles)")
        self.skip_occupied_check = QCheckBox("Skip Existing Blocks (keep placed focal blocks)")
        self.skip_occupied_check.setChecked(True)

        form.addRow("Fill Region:", self.mode_combo)
        form.addRow("Gutter / Sashing:", self.gutter_spin)
        form.addRow("", self.brick_check)
        form.addRow("", self.alt_rotate_check)
        form.addRow("", self.skip_occupied_check)
        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Fill")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._sync_mode()

    def _sync_mode(self) -> None:
        is_quilt = str(self.mode_combo.currentData() or "quilt") == "quilt"
        self.brick_check.setEnabled(is_quilt)
        if not is_quilt:
            self.brick_check.setChecked(False)

    def fill_mode(self) -> str:
        return str(self.mode_combo.currentData() or "quilt")

    def gutter_in(self) -> float:
        return float(self.gutter_spin.value())

    def brick_offset(self) -> bool:
        return self.brick_check.isChecked()

    def alternating_rotate(self) -> bool:
        return self.alt_rotate_check.isChecked()

    def skip_occupied(self) -> bool:
        return self.skip_occupied_check.isChecked()
