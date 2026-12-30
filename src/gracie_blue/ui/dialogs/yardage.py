from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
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
    QuiltDocument,
    cutting_strip_key,
    is_sketch_fabric,
)
from gracie_blue.operations.rotary_subcuts import (
    RotarySubcutRecommendation,
    analyze_rotary_subcuts,
    format_rotary_subcuts_text,
)
from gracie_blue.operations.stash import (
    STASH_STATUS_LABELS,
    StashCrossCheckReport,
    compare_yardage_with_stash,
    deduct_quilt_from_stash,
)
from gracie_blue.operations.yardage import (
    FabricCuttingDiagram,
    QuiltYardageReport,
    build_wof_cutting_diagram,
    estimate_yardage,
    format_yardage_fraction,
)
from gracie_blue.storage.export import (
    export_pattern_summary_pdf,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.designer_common import (
    configure_wrapping_label,
    fit_dialog_to_screen,
)
from gracie_blue.ui.dialogs.project_spec import ProjectSpecDialog
from gracie_blue.ui.dialogs.sketch_matcher_dialog import SketchMatcherDialog
from gracie_blue.ui.preflight_dialog import PreflightCheckDialog
from gracie_blue.ui.theme import resolve_parent_palette
from gracie_blue.ui.workflow_dialogs import WofCuttingDiagramWidget


class YardageDialog(QDialog):
    """Fabric Yardage & Cutting Estimator dialog with optional Personal Stash cross-check."""

    stash_changed = Signal()
    checklist_changed = Signal()
    spec_card_changed = Signal()
    fabrics_matched = Signal()
    jump_to_layer_requested = Signal(str)

    def __init__(
        self,
        document: QuiltDocument,
        parent: QWidget | None = None,
        *,
        library_repo: LibraryRepository | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._library_repo = library_repo
        self._report: QuiltYardageReport = estimate_yardage(document)
        self._stash_report: StashCrossCheckReport | None = (
            compare_yardage_with_stash(document, self._report, library_repo)
            if library_repo is not None
            else None
        )
        self._last_deduction_batch_id: str | None = None
        self.setWindowTitle(f"Yardage & Cutting Estimator — {document.name}")
        fit_dialog_to_screen(self, 1000 if library_repo is not None else 780, 600)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Waste Buffer:"))
        self.waste_spin = QSpinBox()
        self.waste_spin.setRange(0, 50)
        self.waste_spin.setValue(15)
        self.waste_spin.setSuffix("%")
        self.waste_spin.valueChanged.connect(self._recompute)
        controls.addWidget(self.waste_spin)

        self.include_hidden_check = QCheckBox("Include Hidden Layers")
        self.include_hidden_check.toggled.connect(self._recompute)
        controls.addWidget(self.include_hidden_check)
        self.preflight_button = QPushButton("Pre-Flight Check…")
        self.preflight_button.setToolTip("Inspect readiness diagnostics before sewing or exporting")
        self.preflight_button.clicked.connect(self._on_open_preflight)
        controls.addWidget(self.preflight_button)
        controls.addStretch(1)

        pal = resolve_parent_palette(parent)
        self._palette = pal
        self.meta_label = QLabel()
        self.meta_label.setStyleSheet(f"color: {pal.text_secondary};")
        controls.addWidget(self.meta_label)

        has_stash = library_repo is not None
        cols = 9 if has_stash else 6
        self.table = QTableWidget(0, cols)
        headers = ["Fabric", "WOF", "Pieces", "Key Cut Sizes", "Exact Yd", "Needed (1/8 yd)"]
        if has_stash:
            headers.extend(["On Hand", "Shortfall", "Stash Status"])
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        if has_stash:
            header.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(8, QHeaderView.ResizeMode.ResizeToContents)

        self.summary_label = QLabel()
        configure_wrapping_label(self.summary_label)
        self.summary_label.setStyleSheet(
            f"background: {pal.surface_bg}; color: {pal.text_primary}; "
            f"border: 1px solid {pal.border}; padding: 8px; border-radius: 4px;"
        )

        btn_footer = QVBoxLayout()
        btn_footer.setContentsMargins(0, 0, 0, 0)
        btn_footer.setSpacing(6)

        btn_row_top = QHBoxLayout()
        self.copy_button = QPushButton("Copy Text Report")
        self.copy_button.clicked.connect(self._on_copy_report)
        btn_row_top.addWidget(self.copy_button)

        self.export_pattern_pdf_button = QPushButton("Pattern Guide PDF…")
        self.export_pattern_pdf_button.setToolTip(
            "Export printable Pattern Summary & Visual WOF Cutting Guide PDF"
        )
        self.export_pattern_pdf_button.clicked.connect(self._on_export_pattern_pdf)
        btn_row_top.addWidget(self.export_pattern_pdf_button)

        self.project_spec_button = QPushButton("Project Spec Card…")
        self.project_spec_button.setToolTip(
            "Edit quilt recipient, batting, thread, dates, and assembly notes for the Pattern PDF"
        )
        self.project_spec_button.clicked.connect(self._on_edit_project_spec)
        btn_row_top.addWidget(self.project_spec_button)

        self.match_sketch_button = QPushButton("Match Sketch Colors…")
        self.match_sketch_button.setToolTip(
            "Replace sketch colors with closest real stash, library, or solid cotton card fabrics"
        )
        self.match_sketch_button.clicked.connect(self._on_match_sketch_colors)
        btn_row_top.addWidget(self.match_sketch_button)
        btn_row_top.addStretch(1)

        self.copy_shopping_button = QPushButton("Copy Shopping List")
        self.copy_shopping_button.clicked.connect(self._on_copy_shopping_list)
        self.export_shopping_button = QPushButton("Export Shopping List…")
        self.export_shopping_button.clicked.connect(self._on_export_shopping_list)
        self.deduct_stash_button = QPushButton("Deduct from Stash")
        self.deduct_stash_button.clicked.connect(self.deduct_from_stash)
        self.revert_deduction_button = QPushButton("Undo Last Deduction")
        self.revert_deduction_button.setEnabled(False)
        self.revert_deduction_button.clicked.connect(self.revert_last_deduction)

        close_btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_btns.rejected.connect(self.reject)
        close_btns.accepted.connect(self.accept)

        btn_footer.addLayout(btn_row_top)
        if has_stash:
            btn_row_stash = QHBoxLayout()
            btn_row_stash.addWidget(self.copy_shopping_button)
            btn_row_stash.addWidget(self.export_shopping_button)
            btn_row_stash.addWidget(self.deduct_stash_button)
            btn_row_stash.addWidget(self.revert_deduction_button)
            btn_row_stash.addStretch(1)
            btn_row_stash.addWidget(close_btns)
            btn_footer.addLayout(btn_row_stash)
        else:
            btn_row_top.addWidget(close_btns)

        # Tabs: 1) Yardage & Stash Table, 2) Visual WOF Strip-Cutting Diagrams
        self.tabs = QTabWidget(self)
        table_tab = QWidget()
        table_layout = QVBoxLayout(table_tab)
        table_layout.setContentsMargins(0, 4, 0, 0)
        self.strip_cut_box = QGroupBox("Strip Quilt WOF Cutting Plan")
        strip_cut_lay = QVBoxLayout(self.strip_cut_box)
        self.strip_cut_label = QLabel()
        configure_wrapping_label(self.strip_cut_label)
        self.strip_cut_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        strip_cut_lay.addWidget(self.strip_cut_label)
        self.strip_cut_box.setVisible(False)

        table_layout.addWidget(self.table, 1)
        table_layout.addWidget(self.strip_cut_box)
        table_layout.addWidget(self.summary_label)
        self.tabs.addTab(table_tab, "Yardage && Stash Summary")

        diag_tab = QWidget()
        diag_layout = QVBoxLayout(diag_tab)
        diag_row = QHBoxLayout()
        diag_row.addWidget(QLabel("Fabric Cutting Diagram:"))
        self.diagram_fabric_combo = QComboBox()
        self.diagram_fabric_combo.currentIndexChanged.connect(self._sync_cutting_diagram)
        diag_row.addWidget(self.diagram_fabric_combo, 1)
        self.diagram_widget = WofCuttingDiagramWidget(self)

        checklist_bar = QHBoxLayout()
        self.checklist_progress_label = QLabel("Cut Progress: 0 / 0 strips")
        self.checklist_progress_label.setToolTip(
            "Check off WOF strips below as you cut them (saved inside this .gracie project)"
        )
        self.mark_fabric_done_button = QPushButton("Check All (Fabric)")
        self.mark_fabric_done_button.setToolTip("Mark all strips for the selected fabric as cut")
        self.mark_fabric_done_button.clicked.connect(self._on_mark_fabric_cut)
        self.reset_checklist_button = QPushButton("Reset Checklist")
        self.reset_checklist_button.setToolTip(
            "Clear all checked cutting-mat strips for this quilt"
        )
        self.reset_checklist_button.clicked.connect(self._on_reset_checklist)
        checklist_bar.addWidget(self.checklist_progress_label, 1)
        checklist_bar.addWidget(self.mark_fabric_done_button)
        checklist_bar.addWidget(self.reset_checklist_button)

        self.strip_list_widget = QListWidget()
        self.strip_list_widget.setMaximumHeight(145)
        self.strip_list_widget.setToolTip(
            "Interactive Cutting Mat Checklist — check off WOF strips as you cut them"
        )
        self.strip_list_widget.itemChanged.connect(self._on_strip_item_changed)
        diag_layout.addLayout(diag_row)
        diag_layout.addWidget(self.diagram_widget, 1)
        diag_layout.addLayout(checklist_bar)
        diag_layout.addWidget(self.strip_list_widget)
        self.tabs.addTab(diag_tab, "WOF Cutting Diagrams && Checklist")
        self._cutting_diagrams: dict[str, FabricCuttingDiagram] = {}
        self._syncing_checklist: bool = False

        # Smart Rotary Sub-Cuts tab
        subcut_tab = QWidget()
        subcut_layout = QVBoxLayout(subcut_tab)
        self.subcut_hint_label = QLabel(
            "Detected speed-piecing rotary shortcuts (2-at-a-time HST, Magic 8, "
            "4-at-a-time Flying Geese, Hourglass QST, and WOF Strip-Sets):"
        )
        configure_wrapping_label(self.subcut_hint_label)
        self.subcut_hint_label.setStyleSheet(f"color: {pal.text_secondary};")
        self.subcut_table = QTableWidget(0, 4)
        self.subcut_table.setHorizontalHeaderLabels(
            ["Unit / Method", "Need (Makes)", "Cut Squares / Strips", "Trim & Instructions"]
        )
        self.subcut_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.subcut_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.subcut_table.setWordWrap(True)
        sh = self.subcut_table.horizontalHeader()
        sh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        sh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        sh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        sh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        subcut_layout.addWidget(self.subcut_hint_label)
        subcut_layout.addWidget(self.subcut_table, 1)
        self.tabs.addTab(subcut_tab, "Rotary Sub-Cuts")
        self._rotary_subcuts: list[RotarySubcutRecommendation] = []

        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(btn_footer)

        self._populate()
        self._populate_rotary_subcuts()
        has_sketch = any(is_sketch_fabric(f) for f in self._document.fabrics.values())
        self.match_sketch_button.setEnabled(has_sketch)

    @property
    def report(self) -> QuiltYardageReport:
        return self._report

    @property
    def stash_report(self) -> StashCrossCheckReport | None:
        return self._stash_report

    @property
    def last_deduction_batch_id(self) -> str | None:
        return self._last_deduction_batch_id

    def _recompute(self) -> None:
        self._report = estimate_yardage(
            self._document,
            waste_factor=1.0 + self.waste_spin.value() / 100.0,
            include_hidden=self.include_hidden_check.isChecked(),
        )
        if self._library_repo is not None:
            self._stash_report = compare_yardage_with_stash(
                self._document, self._report, self._library_repo
            )
        else:
            self._stash_report = None
        self._populate()
        self._populate_rotary_subcuts()
        has_sketch = any(is_sketch_fabric(f) for f in self._document.fabrics.values())
        self.match_sketch_button.setEnabled(has_sketch)

    def _on_match_sketch_colors(self) -> None:
        lib_fabrics = self._library_repo.list_fabrics() if self._library_repo is not None else ()
        stash_map = (
            self._library_repo.stash_summary_by_fabric()
            if self._library_repo is not None
            else None
        )
        dlg = SketchMatcherDialog(
            self._document,
            library_fabrics=lib_fabrics,
            stash_yards_by_lib_id=stash_map,
            parent=self,
        )
        if dlg.exec() == SketchMatcherDialog.DialogCode.Accepted and dlg.replacements_applied > 0:
            self._recompute()
            self.fabrics_matched.emit()

    def _populate_rotary_subcuts(self) -> None:
        recs = analyze_rotary_subcuts(
            self._document, include_hidden=self.include_hidden_check.isChecked()
        )
        self._rotary_subcuts = recs
        self.subcut_table.setRowCount(len(recs))
        if not recs:
            self.subcut_hint_label.setText(
                "No multi-unit HST, Flying Geese, Hourglass QST, or strip-set shortcuts "
                "detected in the current quilt layout."
            )
            self.tabs.setTabText(2, "Rotary Sub-Cuts")
            return
        self.subcut_hint_label.setText(
            f"{len(recs)} speed-piecing rotary shortcut(s) detected across your quilt:"
        )
        self.tabs.setTabText(2, f"Rotary Sub-Cuts ({len(recs)})")
        for row, rec in enumerate(recs):
            self.subcut_table.setItem(row, 0, QTableWidgetItem(rec.title))
            self.subcut_table.setItem(
                row, 1, QTableWidgetItem(f"{rec.yield_count} (makes {rec.total_yield})")
            )
            cuts_txt = "; ".join(
                f"{cnt}× {fn} @ {sz}" for _fid, fn, _hx, cnt, sz in rec.fabric_cuts
            )
            self.subcut_table.setItem(row, 2, QTableWidgetItem(cuts_txt))
            instr = rec.instruction
            if rec.magic_8_note:
                instr = f"{instr}\n{rec.magic_8_note}"
            self.subcut_table.setItem(row, 3, QTableWidgetItem(instr))
        self.subcut_table.resizeRowsToContents()

    def _populate(self) -> None:
        r = self._report
        sr = self._stash_report
        self.meta_label.setText(
            f'Quilt: {r.quilt_width_in:.1f}" × {r.quilt_height_in:.1f}"  |  '
            f'SA: {r.seam_allowance_in:.2f}"'
        )
        self.table.setRowCount(len(r.entries))
        status_palette = (
            {
                "sufficient": ("#14532D", "#86EFAC"),
                "short": ("#451A03", "#FCD34D"),
                "not_owned": ("#450A0A", "#FCA5A5"),
                "unlinked": ("#2E323B", "#A1A8B5"),
            }
            if self._palette.name == "dark"
            else {
                "sufficient": ("#DCFCE7", "#166534"),
                "short": ("#FEF3C7", "#92400E"),
                "not_owned": ("#FEE2E2", "#991B1B"),
                "unlinked": ("#F3F4F6", "#4B5563"),
            }
        )
        for row, entry in enumerate(r.entries):
            name_item = QTableWidgetItem(entry.fabric_name)
            swatch_col = QColor(entry.color_hex)
            if swatch_col.isValid():
                name_item.setBackground(swatch_col)
                lum = (
                    0.299 * swatch_col.red()
                    + 0.587 * swatch_col.green()
                    + 0.114 * swatch_col.blue()
                )
                name_item.setForeground(QColor("#111827" if lum > 140 else "#FFFFFF"))
            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, QTableWidgetItem(f'{entry.width_in:.0f}"'))
            pcs_item = QTableWidgetItem(str(entry.piece_count))
            pcs_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 2, pcs_item)

            cut_preview = "; ".join(g.label for g in entry.cutting_groups[:3])
            if len(entry.cutting_groups) > 3:
                cut_preview += f" (+{len(entry.cutting_groups) - 3} more)"
            self.table.setItem(row, 3, QTableWidgetItem(cut_preview))

            exact_item = QTableWidgetItem(f"{entry.exact_yards:.2f} yd")
            exact_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(row, 4, exact_item)

            buy_item = QTableWidgetItem(format_yardage_fraction(entry.recommended_yards))
            buy_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            self.table.setItem(row, 5, buy_item)

            if sr is not None:
                comp = sr.item_by_fabric_id(entry.fabric_id)
                on_hand_item = QTableWidgetItem(f"{comp.on_hand_yards:.2f} yd")
                on_hand_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                if comp.cuts_summary:
                    on_hand_item.setToolTip(comp.cuts_summary)
                self.table.setItem(row, 6, on_hand_item)

                short_text = (
                    format_yardage_fraction(comp.shortfall_yards)
                    if comp.shortfall_yards > 1e-6
                    else "—"
                )
                short_item = QTableWidgetItem(short_text)
                short_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self.table.setItem(row, 7, short_item)

                status_item = QTableWidgetItem(STASH_STATUS_LABELS[comp.status])
                status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                bg_hex, fg_hex = status_palette[comp.status]
                status_item.setBackground(QColor(bg_hex))
                status_item.setForeground(QColor(fg_hex))
                self.table.setItem(row, 8, status_item)

        unassigned_note = (
            f"  |  Unassigned pieces: {r.unassigned_piece_count}"
            if r.unassigned_piece_count > 0
            else ""
        )
        stash_line = ""
        if sr is not None:
            to_buy = sr.shopping_items()
            self.deduct_stash_button.setEnabled(bool(sr.deductible_yards_by_library_id()))
            stash_line = (
                f"<br><b>Personal Stash:</b> {sr.total_on_hand_used_yards:.2f} yd covered on hand"
                f"  |  <b>Shopping List Shortfall:</b> "
                f"{format_yardage_fraction(sr.total_shortfall_yards)} "
                f"({len(to_buy)} fabric(s) to buy)"
            )

        on_point_line = ""
        if r.setting_triangle_specs:
            parts = "<br>".join(f"• {st.summary_line}" for st in r.setting_triangle_specs)
            on_point_line = f"<br><b>On-Point Setting &amp; Corner Triangles:</b><br>{parts}"

        size_warn_line = ""
        if r.size_warnings:
            joined_warns = "; ".join(r.size_warnings[:3])
            if len(r.size_warnings) > 3:
                joined_warns += f" (+{len(r.size_warnings) - 3} more)"
            size_warn_line = (
                f'<br><span style="color: {self._palette.warning};">'
                f"<b>Size Advisory:</b> {joined_warns}</span>"
            )

        if r.strip_cut_plans:
            plan_lines: list[str] = []
            for plan in r.strip_cut_plans:
                grp_parts: list[str] = []
                for grp in plan.groups:
                    jr = (
                        f" (~{grp.jelly_roll_strips_equiv} Jelly Roll)"
                        if grp.jelly_roll_strips_equiv > 0
                        else ""
                    )
                    grp_parts.append(
                        f'{grp.cut_width_in:g}" × {grp.wof_strips_needed} WOF '
                        f"({grp.piece_count} pcs){jr}"
                    )
                plan_lines.append(
                    f"<b>{plan.fabric_name}:</b> {plan.total_wof_strips} WOF strip(s) "
                    f"({format_yardage_fraction(plan.total_yardage_yd)}) — "
                    + "; ".join(grp_parts)
                )
            self.strip_cut_label.setText("<br>".join(plan_lines))
            self.strip_cut_box.setVisible(True)
        else:
            self.strip_cut_label.clear()
            self.strip_cut_box.setVisible(False)

        self.summary_label.setText(
            f"<b>Quilt Top Total:</b> {format_yardage_fraction(r.total_recommended_yards)} "
            f"({r.total_piece_count} pieces{unassigned_note})<br>"
            f'<b>Backing (+8" overage, 42" WOF):</b> {format_yardage_fraction(r.backing_yards)} '
            f'({r.backing_width_in:.1f}" × {r.backing_height_in:.1f}")<br>'
            f'<b>Binding ({r.binding_strips} × {r.binding_strip_width_in:.1f}" WOF strips):</b> '
            f"{format_yardage_fraction(r.binding_yards)}"
            f"{on_point_line}"
            f"{stash_line}"
            f"{size_warn_line}"
        )

        # Populate WOF Cutting Diagrams tab
        self._cutting_diagrams = {
            e.fabric_id: build_wof_cutting_diagram(e) for e in r.entries
        }
        prev_id = self.diagram_fabric_combo.currentData()
        self.diagram_fabric_combo.blockSignals(True)
        self.diagram_fabric_combo.clear()
        for e in r.entries:
            self.diagram_fabric_combo.addItem(
                f"{e.fabric_name} ({format_yardage_fraction(e.recommended_yards)})",
                e.fabric_id,
            )
        if prev_id is not None:
            idx = self.diagram_fabric_combo.findData(prev_id)
            if idx >= 0:
                self.diagram_fabric_combo.setCurrentIndex(idx)
        self.diagram_fabric_combo.blockSignals(False)
        self._sync_cutting_diagram()

    def _apply_strip_item_style(self, item: QListWidgetItem, checked: bool) -> None:
        font = item.font()
        font.setStrikeOut(checked)
        item.setFont(font)
        if checked:
            item.setForeground(QColor(self._palette.text_secondary))
        else:
            item.setData(Qt.ItemDataRole.ForegroundRole, None)

    def cutting_checklist_progress(self) -> tuple[int, int]:
        """Return (completed_strips, total_strips) across all fabrics in the current report."""
        total = 0
        done = 0
        for diag in self._cutting_diagrams.values():
            for strip in diag.strips:
                total += 1
                key = cutting_strip_key(diag.fabric_id, strip.strip_index, strip.strip_label)
                if self._document.is_cut_completed(key):
                    done += 1
        return (done, total)

    def _update_checklist_progress_label(self) -> None:
        done, total = self.cutting_checklist_progress()
        pct = round((done / total) * 100) if total > 0 else 0
        fab_id = self.diagram_fabric_combo.currentData()
        diag = self._cutting_diagrams.get(str(fab_id)) if fab_id is not None else None
        fab_part = ""
        if diag is not None and diag.strips:
            fab_done = sum(
                1
                for s in diag.strips
                if self._document.is_cut_completed(
                    cutting_strip_key(diag.fabric_id, s.strip_index, s.strip_label)
                )
            )
            fab_part = f"  |  This fabric: {fab_done} / {len(diag.strips)}"
            self.mark_fabric_done_button.setEnabled(fab_done < len(diag.strips))
        else:
            self.mark_fabric_done_button.setEnabled(False)
        self.reset_checklist_button.setEnabled(done > 0)
        self.checklist_progress_label.setText(
            f"Cut Progress: {done} / {total} strips ({pct}%){fab_part}"
        )

    def _sync_cutting_diagram(self) -> None:
        fab_id = self.diagram_fabric_combo.currentData()
        diag = self._cutting_diagrams.get(str(fab_id)) if fab_id is not None else None
        self.diagram_widget.set_diagram(diag)
        self._syncing_checklist = True
        try:
            self.strip_list_widget.clear()
            if diag is not None:
                for strip in diag.strips:
                    key = cutting_strip_key(
                        diag.fabric_id, strip.strip_index, strip.strip_label
                    )
                    item = QListWidgetItem(strip.strip_label)
                    item.setFlags(
                        Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable
                        | Qt.ItemFlag.ItemIsUserCheckable
                    )
                    checked = self._document.is_cut_completed(key)
                    item.setData(Qt.ItemDataRole.UserRole, key)
                    item.setCheckState(
                        Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
                    )
                    self._apply_strip_item_style(item, checked)
                    self.strip_list_widget.addItem(item)
        finally:
            self._syncing_checklist = False
        self._update_checklist_progress_label()

    def _on_strip_item_changed(self, item: QListWidgetItem) -> None:
        if self._syncing_checklist:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(key, str) or not key:
            return
        checked = item.checkState() == Qt.CheckState.Checked
        changed = self._document.set_cut_completed(key, checked)
        self._apply_strip_item_style(item, checked)
        self._update_checklist_progress_label()
        if changed:
            self.checklist_changed.emit()

    def _on_mark_fabric_cut(self) -> None:
        fab_id = self.diagram_fabric_combo.currentData()
        diag = self._cutting_diagrams.get(str(fab_id)) if fab_id is not None else None
        if diag is None or not diag.strips:
            return
        any_changed = False
        for strip in diag.strips:
            key = cutting_strip_key(diag.fabric_id, strip.strip_index, strip.strip_label)
            if self._document.set_cut_completed(key, True):
                any_changed = True
        self._sync_cutting_diagram()
        if any_changed:
            self.checklist_changed.emit()

    def _on_reset_checklist(self) -> None:
        cleared = self._document.reset_cutting_checklist()
        self._sync_cutting_diagram()
        if cleared > 0:
            self.checklist_changed.emit()

    def _on_edit_project_spec(self) -> None:
        dlg = ProjectSpecDialog(self._document, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            if dlg.apply_to_document():
                self.spec_card_changed.emit()

    def _on_export_pattern_pdf(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Pattern Summary & Cutting Guide PDF",
            f"{self._document.name}_pattern_guide.pdf",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        pages = export_pattern_summary_pdf(
            self._document,
            selected,
            waste_factor=1.0 + self.waste_spin.value() / 100.0,
        )
        if self.isVisible():
            QMessageBox.information(
                self,
                "Pattern Guide Exported",
                f"Saved {pages}-page Pattern Summary & Cutting Guide to {Path(selected).name}.",
            )

    def _on_copy_report(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            txt = self._report.format_text_report()
            sub_txt = format_rotary_subcuts_text(self._rotary_subcuts)
            if sub_txt:
                txt = f"{txt}\n{sub_txt}"
            clipboard.setText(txt)

    def _on_copy_shopping_list(self) -> None:
        if self._stash_report is None:
            return
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._stash_report.format_shopping_list_text())

    def export_shopping_list(self, path: Path | str) -> Path:
        """Write the current shortfall-only Shopping List to a UTF-8 text file."""
        out_path = Path(path)
        text = (
            self._stash_report.format_shopping_list_text()
            if self._stash_report is not None
            else self._report.format_text_report()
        )
        out_path.write_text(text + "\n", encoding="utf-8")
        return out_path

    def _on_export_shopping_list(self) -> None:
        if self._stash_report is None:
            return
        default_name = f"{self._document.name}_shopping_list.txt"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Shopping List",
            default_name,
            "Text Files (*.txt);;All Files (*)",
        )
        if selected:
            self.export_shopping_list(selected)

    def deduct_from_stash(self) -> str:
        """Deduct available quilt fabrics from personal stash in one reversible batch."""
        if self._library_repo is None:
            return ""
        batch_id, txs = deduct_quilt_from_stash(self._document, self._report, self._library_repo)
        if not txs:
            return ""
        self._last_deduction_batch_id = batch_id
        self.revert_deduction_button.setEnabled(True)
        self._recompute()
        self.stash_changed.emit()
        if self.isVisible():
            QMessageBox.information(
                self,
                "Deducted from Stash",
                f"Deducted {len(txs)} fabric(s) from your personal stash (batch {batch_id}).\n"
                "You can click 'Undo Last Deduction' or revert it anytime in the Stash Manager.",
            )
        return batch_id

    def revert_last_deduction(self) -> int:
        """Revert the most recent deduction batch triggered from this dialog."""
        if self._library_repo is None or not self._last_deduction_batch_id:
            return 0
        count = self._library_repo.revert_stash_batch(self._last_deduction_batch_id)
        if count > 0:
            self._last_deduction_batch_id = None
            self.revert_deduction_button.setEnabled(False)
            self._recompute()
            self.stash_changed.emit()
        return count

    def _on_open_preflight(self) -> None:
        dlg = PreflightCheckDialog(
            self._document,
            library_repo=self._library_repo,
            parent=self,
        )

        def _forward_jump(layer_id: str) -> None:
            self.jump_to_layer_requested.emit(layer_id)
            dlg.reject()

        dlg.jump_to_layer_requested.connect(_forward_jump)
        dlg.exec()
