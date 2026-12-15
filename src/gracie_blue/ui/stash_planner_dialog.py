from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric, QuiltDocument
from gracie_blue.operations.stash import compare_yardage_with_stash
from gracie_blue.operations.stash_planner import (
    BackingStashCandidate,
    EligibleStashCandidate,
    PrecutQuiltPlan,
    StashColorwayProposal,
    find_backing_stash_candidates,
    find_eligible_stash_fabrics,
    generate_stash_colorways,
    suggest_precut_quilt_plans,
)
from gracie_blue.operations.yardage import (
    QuiltYardageReport,
    estimate_yardage,
    format_yardage_fraction,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import resolve_parent_palette


class SmartStashPlannerDialog(QDialog):
    """Unified Smart Stash Matcher, Auto-Color, Backing Finder & Precut Planner dialog."""

    swap_fabric_requested = Signal(str, object)  # old_doc_fabric_id, new_library_fabric
    apply_stash_colorway_requested = Signal(object)  # StashColorwayProposal
    save_all_stash_colorways_requested = Signal(list)  # list[StashColorwayProposal]
    create_precut_quilt_requested = Signal(object)  # PrecutQuiltPlan

    def __init__(
        self,
        document: QuiltDocument,
        library_repo: LibraryRepository,
        *,
        initial_tab: int = 0,
        waste_factor: float = 1.15,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = resolve_parent_palette(parent)
        self._document = document
        self._repo = library_repo
        self._waste_factor = waste_factor
        self._report: QuiltYardageReport = estimate_yardage(document, waste_factor=waste_factor)
        self._candidates: list[EligibleStashCandidate] = []
        self._proposals: list[StashColorwayProposal] = []
        self._backing_candidates: list[BackingStashCandidate] = []
        self._precut_plans: list[PrecutQuiltPlan] = []

        self.setWindowTitle("Smart Stash Matcher & Design Planner")
        self.setMinimumSize(820, 560)

        self.tabs = QTabWidget(self)
        self._build_matcher_tab()
        self._build_autocolor_tab()
        self._build_backing_tab()
        self._build_precut_tab()

        if 0 <= initial_tab < self.tabs.count():
            self.tabs.setCurrentIndex(initial_tab)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)

        root = QVBoxLayout(self)
        root.addWidget(self.tabs, 1)
        root.addWidget(buttons)

        self.refresh_all()

    # ------------------------------------------------------------------
    # Tab 1: Eligible Stash Fabric Matcher
    # ------------------------------------------------------------------

    def _build_matcher_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.role_combo = QComboBox()
        self.role_combo.setMinimumWidth(260)
        self.role_combo.currentIndexChanged.connect(self._populate_eligible_table)
        self.matcher_show_short_check = QCheckBox("Also show short / insufficient stash fabrics")
        self.matcher_show_short_check.toggled.connect(self._populate_eligible_table)
        top.addWidget(QLabel("Quilt Fabric Role:"))
        top.addWidget(self.role_combo, 1)
        top.addWidget(self.matcher_show_short_check)
        layout.addLayout(top)

        self.eligible_table = QTableWidget(0, 5)
        self.eligible_table.setHorizontalHeaderLabels(
            ["Stash Fabric", "On Hand", "Color Closeness", "Cut Feasibility & Status", "Cuts Owned"]
        )
        self.eligible_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.eligible_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.eligible_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.eligible_table.verticalHeader().setVisible(False)
        hdr = self.eligible_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.eligible_table.itemSelectionChanged.connect(self._sync_swap_button)
        layout.addWidget(self.eligible_table, 1)

        btn_row = QHBoxLayout()
        self.matcher_status_label = QLabel("")
        self.swap_into_quilt_btn = QPushButton("Swap Selected Stash Fabric Into Quilt")
        self.swap_into_quilt_btn.setEnabled(False)
        self.swap_into_quilt_btn.setToolTip(
            "Replace the selected quilt fabric role across your quilt with this owned stash fabric"
        )
        self.swap_into_quilt_btn.clicked.connect(self._on_swap_clicked)
        btn_row.addWidget(self.matcher_status_label, 1)
        btn_row.addWidget(self.swap_into_quilt_btn)
        layout.addLayout(btn_row)

        self.tabs.addTab(tab, "Eligible Stash Matcher")

    # ------------------------------------------------------------------
    # Tab 2: Auto-Color From My Stash
    # ------------------------------------------------------------------

    def _build_autocolor_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        intro = QLabel(
            "Generate feasible quilt colorways matched exclusively to fabrics currently in your "
            "personal stash, respecting yardage sufficiency and light/medium/dark contrast."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.autocolor_list = QListWidget()
        self.autocolor_list.currentRowChanged.connect(self._sync_autocolor_buttons)
        layout.addWidget(self.autocolor_list, 1)

        btn_row = QHBoxLayout()
        self.regenerate_btn = QPushButton("Shuffle Suggestions")
        self.regenerate_btn.clicked.connect(self._on_regenerate_autocolor)
        self.apply_colorway_btn = QPushButton("Apply Selected Colorway")
        self.apply_colorway_btn.setEnabled(False)
        self.apply_colorway_btn.clicked.connect(self._on_apply_colorway_clicked)
        self.save_all_colorways_btn = QPushButton("Save All to Colorways")
        self.save_all_colorways_btn.setEnabled(False)
        self.save_all_colorways_btn.clicked.connect(self._on_save_all_colorways_clicked)
        btn_row.addWidget(self.regenerate_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.apply_colorway_btn)
        btn_row.addWidget(self.save_all_colorways_btn)
        layout.addLayout(btn_row)

        self._autocolor_seed = 14
        self.tabs.addTab(tab, "Auto-Color From Stash")

    # ------------------------------------------------------------------
    # Tab 3: Backing & Wideback Stash Finder
    # ------------------------------------------------------------------

    def _build_backing_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        top = QHBoxLayout()
        self.backing_overage_spin = QDoubleSpinBox()
        self.backing_overage_spin.setRange(1.0, 12.0)
        self.backing_overage_spin.setDecimals(1)
        self.backing_overage_spin.setSuffix('" per side')
        self.backing_overage_spin.setValue(4.0)
        self.backing_overage_spin.valueChanged.connect(self._populate_backing_table)

        self.backing_show_short_check = QCheckBox("Show short yardage candidates too")
        self.backing_show_short_check.toggled.connect(self._populate_backing_table)

        self.backing_dims_label = QLabel()
        top.addWidget(QLabel("Quilting Overage:"))
        top.addWidget(self.backing_overage_spin)
        top.addWidget(self.backing_dims_label, 1)
        top.addWidget(self.backing_show_short_check)
        layout.addLayout(top)

        self.backing_table = QTableWidget(0, 5)
        self.backing_table.setHorizontalHeaderLabels(
            ["Stash Fabric", "Backing Style", "Needed", "On Hand", "Details"]
        )
        self.backing_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.backing_table.verticalHeader().setVisible(False)
        bhdr = self.backing_table.horizontalHeader()
        bhdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        bhdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        bhdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        bhdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        bhdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.backing_table, 1)

        self.tabs.addTab(tab, "Backing && Wideback Finder")

    # ------------------------------------------------------------------
    # Tab 4: Precut "What Can I Make?" Calculator
    # ------------------------------------------------------------------

    def _build_precut_tab(self) -> None:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(8)

        intro = QLabel(
            "Automatically analyzes Fat Quarters, Charm Packs (5\"), Layer Cakes (10\"), "
            "and Jelly Rolls (2.5\" × 42\") in your personal stash to suggest buildable quilts."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.precut_list = QListWidget()
        self.precut_list.currentRowChanged.connect(self._sync_precut_button)
        layout.addWidget(self.precut_list, 1)

        footer = QHBoxLayout()
        self.precut_status_label = QLabel("")
        self.create_precut_quilt_btn = QPushButton("Create Starter Quilt From Selected Precut")
        self.create_precut_quilt_btn.setEnabled(False)
        self.create_precut_quilt_btn.clicked.connect(self._on_create_precut_quilt_clicked)
        footer.addWidget(self.precut_status_label, 1)
        footer.addWidget(self.create_precut_quilt_btn)
        layout.addLayout(footer)

        self.tabs.addTab(tab, 'Precut "What Can I Make?"')

    # ------------------------------------------------------------------
    # Refresh & Population
    # ------------------------------------------------------------------

    def refresh_all(self) -> None:
        self._report = estimate_yardage(self._document, waste_factor=self._waste_factor)
        self._populate_roles()
        self._populate_eligible_table()
        self._populate_autocolor_proposals()
        self._populate_backing_table()
        self._populate_precut_plans()

    def _populate_roles(self) -> None:
        prev_role = self.role_combo.currentData()
        self.role_combo.blockSignals(True)
        self.role_combo.clear()
        cross = compare_yardage_with_stash(self._document, self._report, self._repo)
        for comp in cross.items:
            fab = self._document.fabrics.get(comp.fabric_id)
            icon = render_fabric_icon(fab, 18) if fab is not None else None
            need_str = format_yardage_fraction(comp.needed_yards)
            label = f"{comp.fabric_name} — Need {need_str} ({comp.on_hand_yards:.2f} yd owned)"
            if icon is not None:
                self.role_combo.addItem(icon, label, comp.fabric_id)
            else:
                self.role_combo.addItem(label, comp.fabric_id)
        if prev_role is not None:
            idx = self.role_combo.findData(prev_role)
            if idx >= 0:
                self.role_combo.setCurrentIndex(idx)
        self.role_combo.blockSignals(False)

    def _populate_eligible_table(self) -> None:
        role_id = self.role_combo.currentData()
        if not isinstance(role_id, str) or not role_id:
            self._candidates = []
            self.eligible_table.setRowCount(0)
            self.matcher_status_label.setText("Place blocks or fill fabrics on your quilt first.")
            self.swap_into_quilt_btn.setEnabled(False)
            return

        self._candidates = find_eligible_stash_fabrics(
            self._document,
            self._report,
            role_id,
            self._repo,
            include_insufficient=self.matcher_show_short_check.isChecked(),
        )
        self.eligible_table.setRowCount(len(self._candidates))
        for row, cand in enumerate(self._candidates):
            fab = cand.fabric
            name_item = QTableWidgetItem(render_fabric_icon(fab, 18), fab.name)
            name_item.setData(Qt.ItemDataRole.UserRole, fab)
            on_hand_item = QTableWidgetItem(f"{cand.on_hand_yards:.2f} yd")
            on_hand_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            closeness = max(0, round(100.0 - (cand.color_distance / 7.65)))
            match_item = QTableWidgetItem(f"{closeness}% match")
            match_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            status_item = QTableWidgetItem(cand.feasibility_note)
            if not cand.has_enough_yardage:
                status_item.setForeground(QColor(self._palette.danger))
            elif not cand.cut_size_feasible:
                status_item.setForeground(QColor(self._palette.warning))
            else:
                status_item.setForeground(QColor(self._palette.success))

            cuts_item = QTableWidgetItem(cand.cuts_summary)

            self.eligible_table.setItem(row, 0, name_item)
            self.eligible_table.setItem(row, 1, on_hand_item)
            self.eligible_table.setItem(row, 2, match_item)
            self.eligible_table.setItem(row, 3, status_item)
            self.eligible_table.setItem(row, 4, cuts_item)

        eligible_cnt = sum(1 for c in self._candidates if c.has_enough_yardage)
        self.matcher_status_label.setText(
            f"Found {eligible_cnt} eligible stash fabric(s) with sufficient yardage."
        )
        self._sync_swap_button()

    def _populate_autocolor_proposals(self) -> None:
        self._proposals = generate_stash_colorways(
            self._document,
            self._report,
            self._repo,
            count=4,
            seed=self._autocolor_seed,
        )
        self.autocolor_list.clear()
        for prop in self._proposals:
            badge = "All Covered" if prop.all_roles_covered else "Partial Stash"
            fab_names = ", ".join(f.name for f in prop.role_to_fabric.values())
            text = f"{prop.name} [{badge}]\n  {prop.description}\n  Fabrics: {fab_names}"
            item = QListWidgetItem(text)
            self.autocolor_list.addItem(item)
        if self._proposals:
            self.autocolor_list.setCurrentRow(0)
        self.save_all_colorways_btn.setEnabled(bool(self._proposals))
        self._sync_autocolor_buttons()

    def _populate_backing_table(self) -> None:
        ov = self.backing_overage_spin.value()
        bw = self._document.width_in + 2.0 * ov
        bh = self._document.height_in + 2.0 * ov
        self.backing_dims_label.setText(f'Target Backing: {bw:.1f}" × {bh:.1f}"')

        self._backing_candidates = find_backing_stash_candidates(
            self._document.width_in,
            self._document.height_in,
            self._repo,
            overage_per_side_in=ov,
            include_insufficient=self.backing_show_short_check.isChecked(),
        )
        self.backing_table.setRowCount(len(self._backing_candidates))
        for row, bc in enumerate(self._backing_candidates):
            fab_item = QTableWidgetItem(render_fabric_icon(bc.fabric, 18), bc.fabric.name)
            mode_item = QTableWidgetItem(bc.mode)
            if bc.is_seamless:
                mode_item.setForeground(QColor(self._palette.success))
            need_item = QTableWidgetItem(f"{bc.required_yards:.2f} yd")
            have_item = QTableWidgetItem(f"{bc.on_hand_yards:.2f} yd")
            if not bc.is_sufficient:
                have_item.setForeground(QColor(self._palette.danger))
            det_item = QTableWidgetItem(bc.detail)
            self.backing_table.setItem(row, 0, fab_item)
            self.backing_table.setItem(row, 1, mode_item)
            self.backing_table.setItem(row, 2, need_item)
            self.backing_table.setItem(row, 3, have_item)
            self.backing_table.setItem(row, 4, det_item)

    def _populate_precut_plans(self) -> None:
        self._precut_plans = suggest_precut_quilt_plans(self._repo)
        self.precut_list.clear()
        for plan in self._precut_plans:
            text = f"{plan.title} — {plan.precut_label}\n  {plan.summary}"
            self.precut_list.addItem(QListWidgetItem(text))
        if self._precut_plans:
            self.precut_list.setCurrentRow(0)
            self.precut_status_label.setText(
                f"{len(self._precut_plans)} precut project plan(s) ready from your stash."
            )
        else:
            self.precut_status_label.setText(
                "Add Fat Quarters, Charm Packs, Layer Cakes, or Jelly Rolls to your stash."
            )
        self._sync_precut_button()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _sync_swap_button(self) -> None:
        row = self.eligible_table.currentRow()
        self.swap_into_quilt_btn.setEnabled(0 <= row < len(self._candidates))

    def _on_swap_clicked(self) -> None:
        role_id = self.role_combo.currentData()
        row = self.eligible_table.currentRow()
        if not isinstance(role_id, str) or not (0 <= row < len(self._candidates)):
            return
        chosen_fab: Fabric = self._candidates[row].fabric
        self.swap_fabric_requested.emit(role_id, chosen_fab)
        self.refresh_all()

    def _sync_autocolor_buttons(self) -> None:
        row = self.autocolor_list.currentRow()
        self.apply_colorway_btn.setEnabled(0 <= row < len(self._proposals))

    def _on_regenerate_autocolor(self) -> None:
        self._autocolor_seed += 7
        self._populate_autocolor_proposals()

    def _on_apply_colorway_clicked(self) -> None:
        row = self.autocolor_list.currentRow()
        if 0 <= row < len(self._proposals):
            self.apply_stash_colorway_requested.emit(self._proposals[row])
            self.refresh_all()

    def _on_save_all_colorways_clicked(self) -> None:
        if self._proposals:
            self.save_all_stash_colorways_requested.emit(list(self._proposals))
            self.refresh_all()

    def _sync_precut_button(self) -> None:
        row = self.precut_list.currentRow()
        self.create_precut_quilt_btn.setEnabled(0 <= row < len(self._precut_plans))

    def _on_create_precut_quilt_clicked(self) -> None:
        row = self.precut_list.currentRow()
        if 0 <= row < len(self._precut_plans):
            self.create_precut_quilt_requested.emit(self._precut_plans[row])
            self.accept()
