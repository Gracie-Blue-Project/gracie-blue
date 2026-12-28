from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import QuiltDocument
from gracie_blue.operations.preflight import PreflightReport, run_quilt_preflight
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.designer_common import fit_dialog_to_screen
from gracie_blue.ui.theme import resolve_parent_palette


class PreflightCheckDialog(QDialog):
    """Non-blocking Quilt Pre-Flight Readiness Check summarizing sewability & stash checks."""

    jump_to_layer_requested = Signal(str)

    def __init__(
        self,
        document: QuiltDocument,
        *,
        library_repo: LibraryRepository | None = None,
        show_continue_export: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._library_repo = library_repo
        self._report = run_quilt_preflight(document, library_repo=library_repo)
        self.setWindowTitle(f"Quilt Pre-Flight Readiness Check — {document.name}")
        fit_dialog_to_screen(self, 840, 480)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # Summary banner
        top_row = QHBoxLayout()
        self.status_badge = QLabel()
        self.status_badge.setStyleSheet("padding: 6px 10px; border-radius: 4px; font-weight: 600;")
        self.summary_label = QLabel()
        self.summary_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top_row.addWidget(self.status_badge)
        top_row.addWidget(self.summary_label, 1)
        root.addLayout(top_row)

        # Filter bar
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Category:"))
        self.category_combo = QComboBox()
        for label, key in (
            ("All Checks", "all"),
            ("Fabrics", "fabrics"),
            ("Layers & Overlaps", "layers"),
            ("Borders", "borders"),
            ("FPP Pieces", "fpp"),
            ("Block Sizing", "blocks"),
            ("Personal Stash", "stash"),
            ("General", "general"),
        ):
            self.category_combo.addItem(label, key)
        self.category_combo.currentIndexChanged.connect(self._populate_table)
        filter_row.addWidget(self.category_combo)
        filter_row.addStretch(1)
        root.addLayout(filter_row)

        # Issues table
        self.issues_table = QTableWidget(0, 4)
        self.issues_table.setHorizontalHeaderLabels(
            ["Severity", "Category", "Issue", "Details & Recommendation"]
        )
        self.issues_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.issues_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.issues_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.issues_table.verticalHeader().setVisible(False)
        hdr = self.issues_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        hdr.resizeSection(2, 230)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.issues_table.itemSelectionChanged.connect(self._update_jump_button)
        self.issues_table.itemDoubleClicked.connect(lambda _item: self._on_jump_clicked())
        root.addWidget(self.issues_table, 1)

        # Footer action buttons
        footer = QHBoxLayout()
        self.jump_btn = QPushButton("Jump to Layer")
        self.jump_btn.setToolTip(
            "Select the affected layer in the studio (or double-click an issue row)"
        )
        self.jump_btn.setEnabled(False)
        self.jump_btn.clicked.connect(self._on_jump_clicked)
        self.refresh_btn = QPushButton("Refresh Checks")
        self.refresh_btn.clicked.connect(self.refresh_report)
        self.copy_btn = QPushButton("Copy Report")
        self.copy_btn.clicked.connect(self._on_copy)

        footer.addWidget(self.jump_btn)
        footer.addWidget(self.refresh_btn)
        footer.addWidget(self.copy_btn)
        footer.addStretch(1)

        if show_continue_export:
            self.continue_btn = QPushButton("Continue to Export")
            self.continue_btn.setDefault(True)
            self.continue_btn.clicked.connect(self.accept)
            footer.addWidget(self.continue_btn)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        footer.addWidget(self.close_btn)
        root.addLayout(footer)

        self._apply_report_to_ui()

    def report(self) -> PreflightReport:
        return self._report

    def refresh_report(self) -> PreflightReport:
        self._report = run_quilt_preflight(self._document, library_repo=self._library_repo)
        self._apply_report_to_ui()
        return self._report

    def _apply_report_to_ui(self) -> None:
        pal = resolve_parent_palette(self)
        self.copy_btn.setText("Copy Report")
        is_dark = pal.name == "dark"
        if self._report.is_ready:
            self.status_badge.setText("Ready to Sew / Export")
            bg = "#14532D" if is_dark else "#DCFCE7"
            fg = "#DCFCE7" if is_dark else "#166534"
            self.status_badge.setStyleSheet(
                f"padding: 6px 10px; border-radius: 4px; font-weight: 600; "
                f"background-color: {bg}; color: {fg}; border: 1px solid {pal.success};"
            )
        else:
            self.status_badge.setText(
                f"{self._report.warning_count} Warning(s) • {self._report.info_count} Note(s)"
            )
            bg = "#451A03" if is_dark else "#FEF3C7"
            fg = "#FEF3C7" if is_dark else "#92400E"
            self.status_badge.setStyleSheet(
                f"padding: 6px 10px; border-radius: 4px; font-weight: 600; "
                f"background-color: {bg}; color: {fg}; border: 1px solid {pal.warning};"
            )
        self.summary_label.setText(
            f"{self._report.total_pieces} cut piece(s) | "
            f"Est. fabric: {self._report.yardage_report.total_recommended_yards:.3g} yd"
        )
        self._populate_table()

    def _populate_table(self) -> None:
        filt = str(self.category_combo.currentData() or "all")
        rows = [
            item
            for item in self._report.issues
            if filt == "all" or item.category == filt
        ]
        self.issues_table.setRowCount(len(rows))
        for r_idx, issue in enumerate(rows):
            sev_item = QTableWidgetItem(issue.severity.upper())
            sev_item.setData(Qt.ItemDataRole.UserRole, issue.layer_id)
            if issue.severity == "warning":
                sev_item.setForeground(QColor("#B45309"))
            elif issue.severity == "error":
                sev_item.setForeground(QColor("#B91C1C"))
            else:
                sev_item.setForeground(QColor("#1D4ED8"))
            cat_item = QTableWidgetItem(issue.category.capitalize())
            title_item = QTableWidgetItem(issue.title)
            detail_txt = issue.detail
            if issue.suggestion:
                detail_txt = f"{detail_txt} Suggestion: {issue.suggestion}"
            detail_item = QTableWidgetItem(detail_txt)

            self.issues_table.setItem(r_idx, 0, sev_item)
            self.issues_table.setItem(r_idx, 1, cat_item)
            self.issues_table.setItem(r_idx, 2, title_item)
            self.issues_table.setItem(r_idx, 3, detail_item)
        self._update_jump_button()

    def _update_jump_button(self) -> None:
        row = self.issues_table.currentRow()
        if row < 0:
            self.jump_btn.setEnabled(False)
            return
        item = self.issues_table.item(row, 0)
        layer_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self.jump_btn.setEnabled(bool(layer_id))

    def _on_jump_clicked(self) -> None:
        row = self.issues_table.currentRow()
        if row < 0:
            return
        item = self.issues_table.item(row, 0)
        layer_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if isinstance(layer_id, str) and layer_id:
            self.jump_to_layer_requested.emit(layer_id)

    def _on_copy(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(self._report.format_text_report())
            self.copy_btn.setText("Copied!")
            QTimer.singleShot(1500, self._reset_copy_button_text)

    def _reset_copy_button_text(self) -> None:
        self.copy_btn.setText("Copy Report")
