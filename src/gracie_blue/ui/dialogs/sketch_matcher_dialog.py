"""1-Click Sketch Colors → Real Fabrics / Stash / Solid Cards matcher dialog."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric, QuiltDocument
from gracie_blue.operations.sketch_matcher import (
    SketchColorMatchRow,
    apply_sketch_fabric_replacements,
    build_sketch_match_plan,
    format_fabric_shopping_list,
)
from gracie_blue.storage.solid_color_cards import (
    SolidCardSwatch,
    format_delta_e_badge,
    load_solid_color_card_file,
)
from gracie_blue.ui.designer_common import fit_dialog_to_screen
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import resolve_parent_palette


class SketchMatcherDialog(QDialog):
    """Match all Sketch Colors in a quilt to Stash, Library, or Solid Color Cards."""

    def __init__(
        self,
        document: QuiltDocument,
        *,
        library_fabrics: Sequence[Fabric] = (),
        stash_yards_by_lib_id: dict[int, float] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._library_fabrics = list(library_fabrics)
        self._stash_map = dict(stash_yards_by_lib_id or {})
        self._custom_cards: list[SolidCardSwatch] = []
        self._rows: list[SketchColorMatchRow] = []
        self._combos: list[QComboBox] = []
        self._checks: list[QCheckBox] = []
        self.replacements_applied: int = 0
        self.matched_solids_to_save: list[Fabric] = []

        self.setWindowTitle("Match Sketch Colors to Real Fabrics")
        fit_dialog_to_screen(self, 860, 540)
        pal = resolve_parent_palette(parent)

        top = QHBoxLayout()
        self.stash_check = QCheckBox("My Stash")
        self.stash_check.setChecked(True)
        self.library_check = QCheckBox("My Library")
        self.library_check.setChecked(True)
        self.cards_check = QCheckBox("Solid Color Cards")
        self.cards_check.setChecked(True)
        self.enough_stash_check = QCheckBox("Enough Stash Only")
        self.enough_stash_check.setToolTip("Only show stash fabrics with enough yardage on hand")
        for chk in (
            self.stash_check,
            self.library_check,
            self.cards_check,
            self.enough_stash_check,
        ):
            chk.toggled.connect(self._recompute)
            top.addWidget(chk)
        top.addStretch(1)
        self.import_card_btn = QPushButton("Import Card (CSV/JSON)…")
        self.import_card_btn.clicked.connect(self._on_import_card)
        top.addWidget(self.import_card_btn)

        self.summary_label = QLabel("")
        self.summary_label.setStyleSheet(f"color: {pal.text_secondary};")

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Apply", "Sketch Color", "Needed", "Closest Real Fabric (OKLab ΔE)"]
        )
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        footer = QHBoxLayout()
        self.save_to_lib_check = QCheckBox("Save Matched Solids to Library")
        self.save_to_lib_check.setChecked(False)
        self.copy_list_btn = QPushButton("Copy Shopping List")
        self.copy_list_btn.clicked.connect(self._on_copy_shopping_list)
        self.apply_btn = QPushButton("Replace in Quilt")
        self.apply_btn.setProperty("primary", True)
        self.apply_btn.clicked.connect(self._on_apply)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        footer.addWidget(self.save_to_lib_check)
        footer.addStretch(1)
        footer.addWidget(self.copy_list_btn)
        footer.addWidget(self.apply_btn)
        footer.addWidget(self.close_btn)

        root = QVBoxLayout(self)
        root.addLayout(top)
        root.addWidget(self.summary_label)
        root.addWidget(self.table, 1)
        root.addLayout(footer)

        self._recompute()

    def _recompute(self) -> None:
        self._rows = build_sketch_match_plan(
            self._document,
            library_fabrics=self._library_fabrics,
            stash_yards_by_lib_id=self._stash_map,
            include_library=self.library_check.isChecked(),
            include_stash=self.stash_check.isChecked(),
            include_solid_cards=self.cards_check.isChecked(),
            custom_solid_cards=self._custom_cards,
            require_sufficient_stash=self.enough_stash_check.isChecked(),
        )
        self._combos.clear()
        self._checks.clear()
        self.table.setRowCount(len(self._rows))
        if not self._rows:
            self.summary_label.setText(
                "No placeholder Sketch Colors are currently used in this quilt."
            )
            self.apply_btn.setEnabled(False)
            self.copy_list_btn.setEnabled(False)
            return

        self.summary_label.setText(
            f"Found {len(self._rows)} Sketch Color(s). Pick real matches below:"
        )
        self.apply_btn.setEnabled(True)
        self.copy_list_btn.setEnabled(True)

        for r_idx, row in enumerate(self._rows):
            chk = QCheckBox()
            chk.setChecked(bool(row.candidates))
            chk.setEnabled(bool(row.candidates))
            self._checks.append(chk)
            self.table.setCellWidget(r_idx, 0, chk)

            sk_item = QTableWidgetItem(
                f"{row.sketch_fabric.name} ({row.sketch_fabric.color_hex.upper()})"
            )
            c = QColor(row.sketch_fabric.color_hex)
            if c.isValid():
                sk_item.setBackground(c)
                lum = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
                sk_item.setForeground(QColor("#111827" if lum > 140 else "#FFFFFF"))
            self.table.setItem(r_idx, 1, sk_item)

            need_item = QTableWidgetItem(f"{row.required_yards:.2f} yd")
            need_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(r_idx, 2, need_item)

            combo = QComboBox()
            for cand_fab, d_e in row.candidates:
                mfr = f" — {cand_fab.manufacturer}" if cand_fab.manufacturer else ""
                combo.addItem(
                    render_fabric_icon(cand_fab, 16),
                    f"{cand_fab.name}{mfr}  [{format_delta_e_badge(d_e)}]",
                    cand_fab,
                )
            if not row.candidates:
                combo.addItem("No matching fabrics in selected sources", None)
                combo.setEnabled(False)
            self._combos.append(combo)
            self.table.setCellWidget(r_idx, 3, combo)

    def _selected_replacements(self) -> dict[str, Fabric]:
        out: dict[str, Fabric] = {}
        for row, chk, combo in zip(self._rows, self._checks, self._combos, strict=False):
            if not chk.isChecked():
                continue
            fab = combo.currentData()
            if isinstance(fab, Fabric):
                out[row.fabric_key] = fab
        return out

    def _on_import_card(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Import Solid Color Card (CSV or JSON)",
            "",
            "Color Cards (*.csv *.json);;All Files (*)",
        )
        if not selected:
            return
        try:
            cards = load_solid_color_card_file(selected)
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))
            return
        if not cards:
            QMessageBox.information(self, "Empty Card", "No valid swatches found in file.")
            return
        self._custom_cards = cards
        self.cards_check.setChecked(True)
        self._recompute()

    def _on_copy_shopping_list(self) -> None:
        chosen = self._selected_replacements()
        text = format_fabric_shopping_list(
            self._rows, chosen, quilt_name=self._document.name
        )
        clip = QGuiApplication.clipboard()
        if clip is not None:
            clip.setText(text)
        if self.isVisible():
            QMessageBox.information(self, "Copied", "Shopping list copied to clipboard.")

    def _on_apply(self) -> None:
        chosen = self._selected_replacements()
        if not chosen:
            return
        self.replacements_applied = apply_sketch_fabric_replacements(self._document, chosen)
        if self.save_to_lib_check.isChecked():
            self.matched_solids_to_save = [
                f for f in chosen.values() if f.source_library_id is None
            ]
        self.accept()
