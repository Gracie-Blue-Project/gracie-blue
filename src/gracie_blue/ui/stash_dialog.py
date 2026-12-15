from __future__ import annotations

from dataclasses import replace as dc_replace
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    STASH_CUT_KINDS,
    STASH_CUT_LABELS,
    STASH_CUT_PRESETS,
    Fabric,
    StashCutKind,
    StashItem,
    StashTransaction,
)
from gracie_blue.operations.stash_planner import (
    export_stash_csv,
    import_stash_csv,
    parse_stash_shorthand,
)
from gracie_blue.operations.yardage import format_yardage_fraction, round_up_eighth_yard
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import resolve_parent_palette

BUNDLE_PRESETS: tuple[tuple[str, StashCutKind, float, float, int, str], ...] = (
    ('Fat Quarter Bundle (18" × 22" each)', "fat_quarter", 22.0, 18.0, 1, "FQ Bundle"),
    ('Fat Eighth Bundle (9" × 22" each)', "fat_eighth", 22.0, 9.0, 1, "FE Bundle"),
    ('Half-Yard Bundle (18" × 44" each)', "half_yard", 44.0, 18.0, 1, "Half-Yard Bundle"),
    ('1-Yard Bundle (36" × 44" each)', "yardage", 44.0, 36.0, 1, "1-Yard Bundle"),
    ('Charm Squares (5" × 5" each)', "precut", 5.0, 5.0, 1, "Charm Pack"),
    ('Layer Cake Squares (10" × 10" each)', "precut", 10.0, 10.0, 1, "Layer Cake"),
    ('Jelly Roll Strips (2.5" × 42" each)', "precut", 42.0, 2.5, 1, "Jelly Roll"),
)

STASH_REASON_LABELS: dict[str, str] = {
    "added": "Added",
    "project_cut": "Project Cut",
    "adjustment": "Adjustment",
    "reverted": "Reverted",
}


def format_stash_reason(reason: str) -> str:
    """Return a human-readable label for a stash transaction reason."""
    return STASH_REASON_LABELS.get(reason, reason.replace("_", " ").title())


class StashManagerDialog(QDialog):
    """Dedicated Personal Fabric Stash & Inventory Manager backed by library.db."""

    stash_changed = Signal()

    def __init__(
        self,
        library_repo: LibraryRepository,
        *,
        initial_fabric_id: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo = library_repo
        self._palette = resolve_parent_palette(parent)
        self._fabrics_by_id: dict[int, Fabric] = {}
        self._visible_items: list[StashItem] = []
        self._visible_transactions: list[StashTransaction] = []
        self._selected_item_id: int | None = None
        self._last_location: str = ""
        self._last_wof_in: float = 42.0
        self._last_prewashed: bool = False

        self.setWindowTitle("Personal Fabric Stash Manager")
        self.setMinimumSize(880, 620)

        # Header summary + search
        header_row = QHBoxLayout()
        self.summary_label = QLabel()
        self.summary_label.setStyleSheet(
            f"font-weight: 600; padding: 6px 10px; border-radius: 4px; "
            f"background: {self._palette.accent_soft}; color: {self._palette.text_primary}; "
            f"border: 1px solid {self._palette.border};"
        )
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter stash by fabric, bin/location, or cut…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(240)
        self.search_edit.textChanged.connect(self._populate_inventory_table)

        header_row.addWidget(self.summary_label, 1)
        header_row.addWidget(self.search_edit)

        self.tabs = QTabWidget(self)
        self._build_inventory_tab()
        self._build_bulk_entry_tab()
        self._build_bundle_tab()
        self._build_history_tab()

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(self.reject)
        close_box.accepted.connect(self.accept)

        root = QVBoxLayout(self)
        root.addLayout(header_row)
        root.addWidget(self.tabs, 1)
        root.addWidget(close_box)

        self.refresh(select_fabric_id=initial_fabric_id)

    # ------------------------------------------------------------------
    # Tab builders
    # ------------------------------------------------------------------

    def _build_inventory_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        # One-line shorthand quick-add bar
        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        self.shorthand_edit = QLineEdit()
        self.shorthand_edit.setPlaceholderText(
            'Quick-add shorthand: e.g. "3 fq Kona Indigo Bin B prewashed" or "Kona Snow 2.5yd"'
        )
        self.shorthand_edit.setToolTip(
            "Type a natural shorthand cut and press Enter to add it directly to your stash"
        )
        self.shorthand_edit.returnPressed.connect(self.add_cut_from_shorthand)
        self.shorthand_add_button = QPushButton("Quick Add")
        self.shorthand_add_button.setToolTip("Parse the shorthand line and add to stash")
        self.shorthand_add_button.clicked.connect(self.add_cut_from_shorthand)
        self.shorthand_feedback_label = QLabel("")
        self.shorthand_feedback_label.setProperty("role", "muted")
        self.shorthand_feedback_label.setStyleSheet(f"color: {self._palette.text_secondary};")
        quick_row.addWidget(QLabel("Quick Add:"))
        quick_row.addWidget(self.shorthand_edit, 1)
        quick_row.addWidget(self.shorthand_add_button)
        layout.addLayout(quick_row)
        layout.addWidget(self.shorthand_feedback_label)

        self.inventory_table = QTableWidget(0, 8)
        self.inventory_table.setHorizontalHeaderLabels(
            [
                "Fabric",
                "Cut Type",
                "Dimensions",
                "Qty",
                "Equiv. Yards",
                "Location / Bin",
                "Pre-Washed",
                "Notes",
            ]
        )
        self.inventory_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.inventory_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.inventory_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.inventory_table.verticalHeader().setVisible(False)
        hdr = self.inventory_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.inventory_table.itemSelectionChanged.connect(self._on_inventory_row_selected)

        # Quick-add / edit form
        form_group = QGroupBox("Add or Edit Stash Cut")
        grid = QGridLayout(form_group)
        grid.setSpacing(6)

        self.fabric_combo = QComboBox()
        self.fabric_combo.setMinimumWidth(200)

        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Choose a cut preset…", None)
        for label, kind, width_in, length_in in STASH_CUT_PRESETS:
            self.preset_combo.addItem(label, (kind, width_in, length_in))
        self.preset_combo.currentIndexChanged.connect(self._on_preset_selected)

        self.cut_kind_combo = QComboBox()
        for kind in STASH_CUT_KINDS:
            self.cut_kind_combo.addItem(STASH_CUT_LABELS[kind], kind)

        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 144.0)
        self.width_spin.setDecimals(2)
        self.width_spin.setSuffix('"')
        self.width_spin.setValue(42.0)

        self.length_spin = QDoubleSpinBox()
        self.length_spin.setRange(0.5, 1080.0)
        self.length_spin.setDecimals(2)
        self.length_spin.setSingleStep(9.0)
        self.length_spin.setSuffix('"')
        self.length_spin.setValue(36.0)
        self.length_spin.valueChanged.connect(self._update_length_yard_preview)

        self.qty_spin = QSpinBox()
        self.qty_spin.setRange(1, 999)
        self.qty_spin.setValue(1)
        self.qty_spin.valueChanged.connect(self._update_length_yard_preview)

        self.length_yard_label = QLabel("= 1.00 yd")
        self.length_yard_label.setProperty("role", "muted")
        self.length_yard_label.setStyleSheet(f"color: {self._palette.text_secondary};")

        self.location_edit = QLineEdit()
        self.location_edit.setPlaceholderText("e.g. Bin B / Solids Shelf")

        self.prewashed_check = QCheckBox("Pre-washed")

        self.notes_edit = QLineEdit()
        self.notes_edit.setPlaceholderText("Optional notes (lot #, store, etc.)")

        grid.addWidget(QLabel("Fabric:"), 0, 0)
        grid.addWidget(self.fabric_combo, 0, 1, 1, 2)
        grid.addWidget(QLabel("Quick Preset:"), 0, 3)
        grid.addWidget(self.preset_combo, 0, 4, 1, 2)

        grid.addWidget(QLabel("Cut Type:"), 1, 0)
        grid.addWidget(self.cut_kind_combo, 1, 1)
        grid.addWidget(QLabel("Width (WOF):"), 1, 2)
        grid.addWidget(self.width_spin, 1, 3)
        grid.addWidget(QLabel("Length:"), 1, 4)
        len_box = QHBoxLayout()
        len_box.setContentsMargins(0, 0, 0, 0)
        len_box.addWidget(self.length_spin)
        len_box.addWidget(self.length_yard_label)
        grid.addLayout(len_box, 1, 5)

        grid.addWidget(QLabel("Quantity:"), 2, 0)
        grid.addWidget(self.qty_spin, 2, 1)
        grid.addWidget(QLabel("Location / Bin:"), 2, 2)
        grid.addWidget(self.location_edit, 2, 3)
        grid.addWidget(self.prewashed_check, 2, 4)
        grid.addWidget(self.notes_edit, 2, 5)

        btn_row = QHBoxLayout()
        self.add_cut_button = QPushButton("+ Add Cut to Stash")
        self.add_cut_button.setToolTip("Add a new fabric cut using the values above")
        self.add_cut_button.clicked.connect(self.add_cut_from_form)
        self.update_cut_button = QPushButton("Update Selected Cut")
        self.update_cut_button.setEnabled(False)
        self.update_cut_button.clicked.connect(self.update_selected_cut)
        self.delete_cut_button = QPushButton("Delete Selected Cut")
        self.delete_cut_button.setEnabled(False)
        self.delete_cut_button.clicked.connect(self.delete_selected_cut)

        # Inline quick steppers for selected cut + CSV import/export
        self.step_minus_qyd_btn = QPushButton("−¼ yd")
        self.step_minus_qyd_btn.setEnabled(False)
        self.step_minus_qyd_btn.setToolTip('Decrease selected cut length by 9" (¼ yard)')
        self.step_minus_qyd_btn.clicked.connect(lambda: self.step_selected_length(-9.0))

        self.step_plus_qyd_btn = QPushButton("+¼ yd")
        self.step_plus_qyd_btn.setEnabled(False)
        self.step_plus_qyd_btn.setToolTip('Increase selected cut length by 9" (¼ yard)')
        self.step_plus_qyd_btn.clicked.connect(lambda: self.step_selected_length(9.0))

        self.step_minus_qty_btn = QPushButton("−1 qty")
        self.step_minus_qty_btn.setEnabled(False)
        self.step_minus_qty_btn.setToolTip("Decrease selected cut quantity by 1")
        self.step_minus_qty_btn.clicked.connect(lambda: self.step_selected_qty(-1))

        self.step_plus_qty_btn = QPushButton("+1 qty")
        self.step_plus_qty_btn.setEnabled(False)
        self.step_plus_qty_btn.setToolTip("Increase selected cut quantity by 1")
        self.step_plus_qty_btn.clicked.connect(lambda: self.step_selected_qty(1))

        self.import_csv_button = QPushButton("Import CSV…")
        self.import_csv_button.setToolTip("Import stash inventory rows from a CSV file")
        self.import_csv_button.clicked.connect(self._on_import_csv)

        self.export_csv_button = QPushButton("Export CSV…")
        self.export_csv_button.setToolTip("Export your current stash inventory to a CSV file")
        self.export_csv_button.clicked.connect(self._on_export_csv)

        btn_row.addWidget(self.add_cut_button)
        btn_row.addWidget(self.update_cut_button)
        btn_row.addWidget(self.delete_cut_button)
        btn_row.addStretch(1)
        btn_row.addWidget(self.step_minus_qyd_btn)
        btn_row.addWidget(self.step_plus_qyd_btn)
        btn_row.addWidget(self.step_minus_qty_btn)
        btn_row.addWidget(self.step_plus_qty_btn)
        btn_row.addWidget(self.import_csv_button)
        btn_row.addWidget(self.export_csv_button)
        grid.addLayout(btn_row, 3, 0, 1, 6)

        layout.addWidget(self.inventory_table, 1)
        layout.addWidget(form_group)
        self.tabs.addTab(tab, "My Stash Inventory")

    def _build_bulk_entry_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(6)

        top_row = QHBoxLayout()
        self.bulk_search_edit = QLineEdit()
        self.bulk_search_edit.setPlaceholderText("Filter fabrics by name, brand, or collection…")
        self.bulk_search_edit.setClearButtonEnabled(True)
        self.bulk_search_edit.textChanged.connect(self._populate_bulk_table)

        self.bulk_brand_combo = QComboBox()
        self.bulk_brand_combo.addItem("All Brands", "")
        self.bulk_brand_combo.currentIndexChanged.connect(self._populate_bulk_table)

        self.bulk_default_bin_edit = QLineEdit()
        self.bulk_default_bin_edit.setPlaceholderText("Default Bin / Shelf")
        self.bulk_default_prewashed = QCheckBox("Default Pre-Washed")

        top_row.addWidget(self.bulk_search_edit, 2)
        top_row.addWidget(self.bulk_brand_combo, 1)
        top_row.addWidget(self.bulk_default_bin_edit, 1)
        top_row.addWidget(self.bulk_default_prewashed)
        layout.addLayout(top_row)

        self.bulk_table = QTableWidget(0, 6)
        self.bulk_table.setHorizontalHeaderLabels(
            ["Fabric", "Brand", "Add Yards", "Add Fat Qtrs", "Bin / Location", "Pre-Washed"]
        )
        self.bulk_table.verticalHeader().setVisible(False)
        bhdr = self.bulk_table.horizontalHeader()
        bhdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        bhdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        bhdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        bhdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        bhdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        bhdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.bulk_table, 1)

        bottom_row = QHBoxLayout()
        self.bulk_status_label = QLabel(
            "Tab down entering Yards or Fat Quarters for any fabrics you own, then click Commit."
        )
        self.bulk_commit_button = QPushButton("Commit Bulk Entries to Stash")
        self.bulk_commit_button.setToolTip(
            "Save every row with a positive Yardage or Fat Quarter count into your stash"
        )
        self.bulk_commit_button.clicked.connect(self.commit_bulk_entries)
        bottom_row.addWidget(self.bulk_status_label, 1)
        bottom_row.addWidget(self.bulk_commit_button)
        layout.addLayout(bottom_row)

        self.tabs.addTab(tab, "Rapid Bulk Entry")

    def _build_bundle_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        ctrl_row = QHBoxLayout()
        self.bundle_search_edit = QLineEdit()
        self.bundle_search_edit.setPlaceholderText("Filter fabrics to include in bundle…")
        self.bundle_search_edit.setClearButtonEnabled(True)
        self.bundle_search_edit.textChanged.connect(self._populate_bundle_list)

        self.bundle_type_combo = QComboBox()
        for label, kind, w, length, qty, note in BUNDLE_PRESETS:
            self.bundle_type_combo.addItem(label, (kind, w, length, qty, note))

        self.bundle_qty_spin = QSpinBox()
        self.bundle_qty_spin.setRange(1, 50)
        self.bundle_qty_spin.setValue(1)
        self.bundle_qty_spin.setToolTip("Number of pieces per selected fabric")

        self.bundle_bin_edit = QLineEdit()
        self.bundle_bin_edit.setPlaceholderText("Shared Bin / Location")
        self.bundle_prewashed_check = QCheckBox("Pre-washed")

        ctrl_row.addWidget(self.bundle_search_edit, 1)
        ctrl_row.addWidget(self.bundle_type_combo, 1)
        ctrl_row.addWidget(QLabel("Qty/Fabric:"))
        ctrl_row.addWidget(self.bundle_qty_spin)
        ctrl_row.addWidget(self.bundle_bin_edit)
        ctrl_row.addWidget(self.bundle_prewashed_check)
        layout.addLayout(ctrl_row)

        self.bundle_fabric_list = QListWidget()
        self.bundle_fabric_list.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        layout.addWidget(self.bundle_fabric_list, 1)

        footer = QHBoxLayout()
        self.bundle_select_all_btn = QPushButton("Select Visible")
        self.bundle_select_all_btn.clicked.connect(self.bundle_fabric_list.selectAll)
        self.bundle_clear_sel_btn = QPushButton("Clear Selection")
        self.bundle_clear_sel_btn.clicked.connect(self.bundle_fabric_list.clearSelection)
        self.bundle_add_button = QPushButton("Add Bundle to Stash")
        self.bundle_add_button.setToolTip(
            "Add the chosen cut type to your stash for every highlighted fabric"
        )
        self.bundle_add_button.clicked.connect(self.add_selected_bundle)
        footer.addWidget(self.bundle_select_all_btn)
        footer.addWidget(self.bundle_clear_sel_btn)
        footer.addStretch(1)
        footer.addWidget(self.bundle_add_button)
        layout.addLayout(footer)

        self.tabs.addTab(tab, "Bundle / Pre-Cut Adder")

    def _build_history_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(6)

        self.tx_table = QTableWidget(0, 7)
        self.tx_table.setHorizontalHeaderLabels(
            ["Date", "Fabric", "Reason", "Change", "Project", "Batch", "Status / Notes"]
        )
        self.tx_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tx_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tx_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tx_table.verticalHeader().setVisible(False)
        hdr = self.tx_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.tx_table.itemSelectionChanged.connect(self._sync_revert_button)

        tx_btn_row = QHBoxLayout()
        self.revert_batch_button = QPushButton("Revert Selected Project Deduction")
        self.revert_batch_button.setEnabled(False)
        self.revert_batch_button.clicked.connect(self.revert_selected_batch)
        tx_btn_row.addWidget(self.revert_batch_button)
        tx_btn_row.addStretch(1)

        layout.addWidget(self.tx_table, 1)
        layout.addLayout(tx_btn_row)
        self.tabs.addTab(tab, "Stash Transactions")

    # ------------------------------------------------------------------
    # Refresh & population
    # ------------------------------------------------------------------

    def refresh(self, *, select_fabric_id: int | None = None) -> None:
        prev_fab_id = select_fabric_id
        if prev_fab_id is None:
            cur_data = self.fabric_combo.currentData()
            if isinstance(cur_data, int):
                prev_fab_id = cur_data

        fabrics = self._repo.list_fabrics()
        self._fabrics_by_id = {
            f.source_library_id: f for f in fabrics if f.source_library_id is not None
        }

        self.fabric_combo.blockSignals(True)
        self.fabric_combo.clear()
        for fab in fabrics:
            if fab.source_library_id is not None:
                self.fabric_combo.addItem(
                    render_fabric_icon(fab, 18), fab.name, fab.source_library_id
                )
        if prev_fab_id is not None:
            idx = self.fabric_combo.findData(prev_fab_id)
            if idx >= 0:
                self.fabric_combo.setCurrentIndex(idx)
        self.fabric_combo.blockSignals(False)

        self._populate_inventory_table()
        self._populate_transactions_table()
        self._populate_bulk_brands()
        self._populate_bulk_table()
        self._populate_bundle_list()
        self._update_length_yard_preview()

    def _populate_inventory_table(self) -> None:
        all_items = self._repo.list_stash_items(include_empty=False)
        query = self.search_edit.text().strip().lower()

        filtered: list[StashItem] = []
        total_yards = 0.0
        owned_fabric_ids: set[int] = set()
        for item in all_items:
            fab = self._fabrics_by_id.get(item.fabric_id)
            ref_wof = fab.width_in if fab is not None else item.width_in
            total_yards += item.equivalent_yards(ref_wof)
            owned_fabric_ids.add(item.fabric_id)
            if query:
                hay = " ".join(
                    [
                        fab.name if fab else "",
                        STASH_CUT_LABELS.get(item.cut_kind, item.cut_kind),
                        item.location,
                        item.notes,
                    ]
                ).lower()
                if query not in hay:
                    continue
            filtered.append(item)

        self._visible_items = filtered
        self.summary_label.setText(
            f"Stash Total: {len(owned_fabric_ids)} fabric(s)  |  "
            f"{len(all_items)} cut(s)  |  "
            f"{format_yardage_fraction(round_up_eighth_yard(total_yards))} "
            f"({total_yards:.2f} yd)"
        )

        self.inventory_table.setRowCount(len(filtered))
        for row, item in enumerate(filtered):
            fab = self._fabrics_by_id.get(item.fabric_id)
            fab_name = fab.name if fab is not None else f"Fabric #{item.fabric_id}"
            name_cell = QTableWidgetItem(fab_name)
            name_cell.setData(Qt.ItemDataRole.UserRole, item.id)
            if fab is not None:
                col = QColor(fab.color_hex)
                if col.isValid():
                    name_cell.setBackground(col)
                    lum = 0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()
                    name_cell.setForeground(QColor("#111827" if lum > 140 else "#FFFFFF"))

            ref_wof = fab.width_in if fab is not None else item.width_in
            eq_yds = item.equivalent_yards(ref_wof)

            self.inventory_table.setItem(row, 0, name_cell)
            self.inventory_table.setItem(
                row, 1, QTableWidgetItem(STASH_CUT_LABELS.get(item.cut_kind, item.cut_kind))
            )
            self.inventory_table.setItem(
                row, 2, QTableWidgetItem(f'{item.length_in:.1f}" × {item.width_in:.1f}"')
            )
            qty_cell = QTableWidgetItem(str(item.quantity))
            qty_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.inventory_table.setItem(row, 3, qty_cell)

            yds_cell = QTableWidgetItem(f"{eq_yds:.2f} yd")
            yds_cell.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.inventory_table.setItem(row, 4, yds_cell)
            self.inventory_table.setItem(row, 5, QTableWidgetItem(item.location))

            pw_cell = QTableWidgetItem("Yes" if item.prewashed else "No")
            pw_cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.inventory_table.setItem(row, 6, pw_cell)
            self.inventory_table.setItem(row, 7, QTableWidgetItem(item.notes))

        self._selected_item_id = None
        self._sync_selection_buttons(enabled=False)

    def _sync_selection_buttons(self, *, enabled: bool) -> None:
        for btn in (
            self.update_cut_button,
            self.delete_cut_button,
            self.step_minus_qyd_btn,
            self.step_plus_qyd_btn,
            self.step_minus_qty_btn,
            self.step_plus_qty_btn,
        ):
            btn.setEnabled(enabled)

    def _populate_transactions_table(self) -> None:
        txs = self._repo.list_stash_transactions(limit=200)
        self._visible_transactions = txs
        self.tx_table.setRowCount(len(txs))
        for row, tx in enumerate(txs):
            fab = self._fabrics_by_id.get(tx.fabric_id)
            fab_name = fab.name if fab is not None else f"Fabric #{tx.fabric_id}"
            date_item = QTableWidgetItem(tx.created_at or "")
            date_item.setData(Qt.ItemDataRole.UserRole, tx.batch_id)
            delta_yd = tx.delta_length_in / 36.0
            sign = "+" if delta_yd >= 0 else ""
            change_item = QTableWidgetItem(f"{sign}{delta_yd:.2f} yd")
            change_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            status_text = tx.notes
            if tx.reason == "project_cut" and tx.reverted:
                status_text = f"[Reverted] {status_text}"

            self.tx_table.setItem(row, 0, date_item)
            self.tx_table.setItem(row, 1, QTableWidgetItem(fab_name))
            self.tx_table.setItem(row, 2, QTableWidgetItem(format_stash_reason(tx.reason)))
            self.tx_table.setItem(row, 3, change_item)
            self.tx_table.setItem(row, 4, QTableWidgetItem(tx.project_name))
            self.tx_table.setItem(row, 5, QTableWidgetItem(tx.batch_id or ""))
            self.tx_table.setItem(row, 6, QTableWidgetItem(status_text))

        self._sync_revert_button()

    # ------------------------------------------------------------------
    # Form actions
    # ------------------------------------------------------------------

    def _on_preset_selected(self) -> None:
        data = self.preset_combo.currentData()
        if not isinstance(data, tuple) or len(data) != 3:
            return
        kind, width_in, length_in = data
        idx = self.cut_kind_combo.findData(kind)
        if idx >= 0:
            self.cut_kind_combo.setCurrentIndex(idx)
        self.width_spin.setValue(float(width_in))
        self.length_spin.setValue(float(length_in))

    def _update_length_yard_preview(self) -> None:
        total_yd = (self.length_spin.value() * self.qty_spin.value()) / 36.0
        self.length_yard_label.setText(f"= {total_yd:.2f} yd")

    def _on_inventory_row_selected(self) -> None:
        row = self.inventory_table.currentRow()
        if not (0 <= row < len(self._visible_items)):
            self._selected_item_id = None
            self._sync_selection_buttons(enabled=False)
            return
        item = self._visible_items[row]
        self._selected_item_id = item.id
        f_idx = self.fabric_combo.findData(item.fabric_id)
        if f_idx >= 0:
            self.fabric_combo.setCurrentIndex(f_idx)
        k_idx = self.cut_kind_combo.findData(item.cut_kind)
        if k_idx >= 0:
            self.cut_kind_combo.setCurrentIndex(k_idx)
        self.width_spin.setValue(item.width_in)
        self.length_spin.setValue(item.length_in)
        self.qty_spin.setValue(max(1, item.quantity))
        self.location_edit.setText(item.location)
        self.prewashed_check.setChecked(item.prewashed)
        self.notes_edit.setText(item.notes)
        self._sync_selection_buttons(enabled=True)

    def _build_item_from_form(self, *, item_id: int | None = None) -> StashItem | None:
        fab_id = self.fabric_combo.currentData()
        if not isinstance(fab_id, int):
            return None
        cut_kind: StashCutKind = str(self.cut_kind_combo.currentData() or "yardage")  # type: ignore[assignment]
        return StashItem(
            id=item_id,
            fabric_id=fab_id,
            cut_kind=cut_kind,
            width_in=self.width_spin.value(),
            length_in=self.length_spin.value(),
            quantity=self.qty_spin.value(),
            location=self.location_edit.text().strip(),
            prewashed=self.prewashed_check.isChecked(),
            notes=self.notes_edit.text().strip(),
        )

    def add_cut_from_form(self) -> StashItem | None:
        item = self._build_item_from_form()
        if item is None:
            return None
        saved = self._repo.add_stash_item(item)
        # Remember last bin / WOF / pre-washed for effortless consecutive entries
        self._last_location = item.location
        self._last_wof_in = item.width_in
        self._last_prewashed = item.prewashed
        self.notes_edit.clear()
        self.refresh(select_fabric_id=saved.fabric_id)
        self.location_edit.setText(self._last_location)
        self.width_spin.setValue(self._last_wof_in)
        self.prewashed_check.setChecked(self._last_prewashed)
        self.stash_changed.emit()
        return saved

    def add_cut_from_shorthand(self) -> StashItem | None:
        text = self.shorthand_edit.text().strip()
        if not text:
            return None
        fabrics = list(self._fabrics_by_id.values())
        try:
            parsed = parse_stash_shorthand(
                text,
                fabrics,
                default_location=self._last_location or self.location_edit.text().strip(),
                default_wof_in=self._last_wof_in,
                default_prewashed=self._last_prewashed,
            )
            saved = self._repo.add_stash_item(parsed.to_stash_item())
        except ValueError as exc:
            self.shorthand_feedback_label.setText(f"Could not parse: {exc}")
            return None
        if parsed.location:
            self._last_location = parsed.location
        self._last_prewashed = parsed.prewashed
        self.shorthand_edit.clear()
        self.shorthand_feedback_label.setText(
            f"Added: {parsed.fabric.name} — {saved.display_summary()}"
        )
        self.refresh(select_fabric_id=saved.fabric_id)
        self.stash_changed.emit()
        return saved

    def step_selected_length(self, delta_in: float) -> StashItem | None:
        if self._selected_item_id is None:
            return None
        existing = self._repo.get_stash_item(self._selected_item_id)
        if existing is None:
            return None
        new_len = max(1.0, existing.length_in + delta_in)
        updated = self._repo.update_stash_item(
            dc_replace(existing, length_in=round(new_len, 2))
        )
        self.refresh(select_fabric_id=updated.fabric_id)
        self.stash_changed.emit()
        return updated

    def step_selected_qty(self, delta_qty: int) -> StashItem | None:
        if self._selected_item_id is None:
            return None
        existing = self._repo.get_stash_item(self._selected_item_id)
        if existing is None:
            return None
        new_qty = max(1, existing.quantity + delta_qty)
        updated = self._repo.update_stash_item(dc_replace(existing, quantity=new_qty))
        self.refresh(select_fabric_id=updated.fabric_id)
        self.stash_changed.emit()
        return updated

    def _populate_bulk_brands(self) -> None:
        prev = self.bulk_brand_combo.currentData() or ""
        self.bulk_brand_combo.blockSignals(True)
        self.bulk_brand_combo.clear()
        self.bulk_brand_combo.addItem("All Brands", "")
        for m in self._repo.list_manufacturers():
            self.bulk_brand_combo.addItem(m, m)
        idx = self.bulk_brand_combo.findData(prev)
        self.bulk_brand_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.bulk_brand_combo.blockSignals(False)

    def _populate_bulk_table(self) -> None:
        query = self.bulk_search_edit.text().strip().lower()
        brand = str(self.bulk_brand_combo.currentData() or "")
        fabrics = [
            f
            for f in self._fabrics_by_id.values()
            if (not brand or f.manufacturer == brand)
            and (
                not query
                or query in f.name.lower()
                or query in (f.manufacturer or "").lower()
                or query in (f.collection or "").lower()
            )
        ][:200]
        self.bulk_table.setRowCount(len(fabrics))
        for row, fab in enumerate(fabrics):
            name_item = QTableWidgetItem(render_fabric_icon(fab, 18), fab.name)
            name_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            name_item.setData(Qt.ItemDataRole.UserRole, fab.source_library_id)
            brand_item = QTableWidgetItem(fab.manufacturer or "")
            brand_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            yds_item = QTableWidgetItem("")
            fq_item = QTableWidgetItem("")
            bin_item = QTableWidgetItem(self.bulk_default_bin_edit.text().strip())
            pw_item = QTableWidgetItem("")
            pw_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            pw_item.setCheckState(
                Qt.CheckState.Checked
                if self.bulk_default_prewashed.isChecked()
                else Qt.CheckState.Unchecked
            )
            self.bulk_table.setItem(row, 0, name_item)
            self.bulk_table.setItem(row, 1, brand_item)
            self.bulk_table.setItem(row, 2, yds_item)
            self.bulk_table.setItem(row, 3, fq_item)
            self.bulk_table.setItem(row, 4, bin_item)
            self.bulk_table.setItem(row, 5, pw_item)

    def _cell_text(self, row: int, col: int) -> str:
        cell = self.bulk_table.item(row, col)
        return cell.text().strip() if cell is not None else ""

    def commit_bulk_entries(self) -> int:
        added = 0
        default_bin = self.bulk_default_bin_edit.text().strip()
        for row in range(self.bulk_table.rowCount()):
            name_item = self.bulk_table.item(row, 0)
            if name_item is None:
                continue
            fab_id = name_item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(fab_id, int):
                continue
            fab = self._fabrics_by_id.get(fab_id)
            wof = fab.width_in if fab is not None else 44.0

            yds_text = self._cell_text(row, 2)
            fq_text = self._cell_text(row, 3)
            loc_text = self._cell_text(row, 4) or default_bin
            pw_item = self.bulk_table.item(row, 5)
            prewashed = pw_item is not None and pw_item.checkState() == Qt.CheckState.Checked

            if yds_text:
                try:
                    yds = float(yds_text)
                except ValueError:
                    yds = 0.0
                if yds > 0:
                    kind: StashCutKind = "half_yard" if abs(yds - 0.5) < 1e-6 else "yardage"
                    self._repo.add_stash_item(
                        StashItem(
                            fabric_id=fab_id,
                            cut_kind=kind,
                            width_in=wof,
                            length_in=round(yds * 36.0, 2),
                            quantity=1,
                            location=loc_text,
                            prewashed=prewashed,
                        )
                    )
                    added += 1

            if fq_text:
                try:
                    fqs = int(float(fq_text))
                except ValueError:
                    fqs = 0
                if fqs > 0:
                    self._repo.add_stash_item(
                        StashItem(
                            fabric_id=fab_id,
                            cut_kind="fat_quarter",
                            width_in=22.0,
                            length_in=18.0,
                            quantity=fqs,
                            location=loc_text,
                            prewashed=prewashed,
                        )
                    )
                    added += 1

        if added > 0:
            self.bulk_status_label.setText(f"Committed {added} stash entry(ies).")
            self.refresh()
            self.stash_changed.emit()
        else:
            self.bulk_status_label.setText("No positive yardage or FQ values entered.")
        return added

    def _populate_bundle_list(self) -> None:
        query = self.bundle_search_edit.text().strip().lower()
        self.bundle_fabric_list.clear()
        for fab in self._fabrics_by_id.values():
            hay = f"{fab.name} {fab.manufacturer or ''} {fab.collection or ''}".lower()
            if query and query not in hay:
                continue
            item = QListWidgetItem(render_fabric_icon(fab, 20), fab.name)
            item.setData(Qt.ItemDataRole.UserRole, fab.source_library_id)
            self.bundle_fabric_list.addItem(item)

    def add_selected_bundle(self) -> int:
        selected = self.bundle_fabric_list.selectedItems()
        if not selected:
            return 0
        preset = self.bundle_type_combo.currentData()
        if not isinstance(preset, tuple) or len(preset) != 5:
            return 0
        cut_kind, width_in, length_in, base_qty, note_tag = preset
        qty = max(1, int(base_qty) * self.bundle_qty_spin.value())
        location = self.bundle_bin_edit.text().strip() or self._last_location
        prewashed = self.bundle_prewashed_check.isChecked()

        added = 0
        for lw_item in selected:
            fab_id = lw_item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(fab_id, int):
                continue
            self._repo.add_stash_item(
                StashItem(
                    fabric_id=fab_id,
                    cut_kind=cut_kind,
                    width_in=float(width_in),
                    length_in=float(length_in),
                    quantity=qty,
                    location=location,
                    prewashed=prewashed,
                    notes=str(note_tag),
                )
            )
            added += 1

        if added > 0:
            if location:
                self._last_location = location
            self.refresh()
            self.stash_changed.emit()
        return added

    def _on_export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Stash CSV", "gracie-blue-stash.csv", "CSV Files (*.csv);;All Files (*)"
        )
        if not path:
            return
        Path(path).write_text(export_stash_csv(self._repo), encoding="utf-8")

    def _on_import_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Stash CSV", "", "CSV Files (*.csv);;All Files (*)"
        )
        if not path:
            return
        csv_text = Path(path).read_text(encoding="utf-8")
        added, skipped = import_stash_csv(csv_text, self._repo)
        self.refresh()
        if added > 0:
            self.stash_changed.emit()
        msg = f"Imported {added} stash cut(s)."
        if skipped:
            msg += f" Skipped {len(skipped)} unknown fabric(s): {', '.join(skipped[:5])}"
        self.shorthand_feedback_label.setText(msg)

    def update_selected_cut(self) -> StashItem | None:
        if self._selected_item_id is None:
            return None
        item = self._build_item_from_form(item_id=self._selected_item_id)
        if item is None:
            return None
        updated = self._repo.update_stash_item(item)
        self.refresh(select_fabric_id=updated.fabric_id)
        self.stash_changed.emit()
        return updated

    def delete_selected_cut(self) -> bool:
        if self._selected_item_id is None:
            return False
        deleted = self._repo.delete_stash_item(self._selected_item_id)
        if deleted:
            self.refresh()
            self.stash_changed.emit()
        return deleted

    def _sync_revert_button(self) -> None:
        row = self.tx_table.currentRow()
        can_revert = False
        if 0 <= row < len(self._visible_transactions):
            tx = self._visible_transactions[row]
            can_revert = tx.reason == "project_cut" and not tx.reverted and bool(tx.batch_id)
        self.revert_batch_button.setEnabled(can_revert)

    def revert_selected_batch(self) -> int:
        row = self.tx_table.currentRow()
        if not (0 <= row < len(self._visible_transactions)):
            return 0
        tx = self._visible_transactions[row]
        if tx.reason != "project_cut" or tx.reverted or not tx.batch_id:
            return 0
        count = self._repo.revert_stash_batch(tx.batch_id)
        if count > 0:
            self.refresh()
            self.stash_changed.emit()
            if self.isVisible():
                QMessageBox.information(
                    self,
                    "Deduction Reverted",
                    f"Restored stash cuts for {count} fabric(s) from batch {tx.batch_id}.",
                )
        return count
