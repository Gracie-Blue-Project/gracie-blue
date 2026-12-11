from __future__ import annotations

from datetime import date

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    ProjectSpecCard,
    QuiltDocument,
)


class ProjectSpecDialog(QDialog):
    """Compact Sewing Room Project Spec Card editor stored inside the .gracie project."""

    def __init__(self, document: QuiltDocument, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._document = document
        spec = document.project_spec
        self.setWindowTitle(f"Project Spec Card — {document.name}")
        self.setMinimumWidth(520)

        self.recipient_edit = QLineEdit(spec.recipient)
        self.recipient_edit.setPlaceholderText("e.g., Clara & Sam")
        self.occasion_edit = QLineEdit(spec.occasion)
        self.occasion_edit.setPlaceholderText("e.g., Wedding Gift, Baby Shower, Bed Quilt")
        self.maker_edit = QLineEdit(spec.maker)
        self.maker_edit.setPlaceholderText("e.g., Your name")

        self.batting_edit = QLineEdit(spec.batting)
        self.batting_edit.setPlaceholderText("e.g., Warm & Natural 100% Cotton / Quilters Dream")
        self.thread_edit = QLineEdit(spec.thread)
        self.thread_edit.setPlaceholderText("e.g., Aurifil 50wt #2021 (piecing), 40wt (quilting)")
        self.backing_notes_edit = QLineEdit(spec.backing_notes)
        self.backing_notes_edit.setPlaceholderText(
            'e.g., 108" Wideback Charcoal + flanged binding'
        )

        start_row = QHBoxLayout()
        self.start_date_edit = QLineEdit(spec.start_date)
        self.start_date_edit.setPlaceholderText("YYYY-MM-DD or Month Year")
        start_today_btn = QPushButton("Today")
        start_today_btn.setToolTip("Insert today's date")
        start_today_btn.clicked.connect(
            lambda: self.start_date_edit.setText(date.today().isoformat())
        )
        start_row.addWidget(self.start_date_edit, 1)
        start_row.addWidget(start_today_btn)

        finish_row = QHBoxLayout()
        self.finish_date_edit = QLineEdit(spec.finish_date)
        self.finish_date_edit.setPlaceholderText("Target or completion date")
        finish_today_btn = QPushButton("Today")
        finish_today_btn.setToolTip("Insert today's date")
        finish_today_btn.clicked.connect(
            lambda: self.finish_date_edit.setText(date.today().isoformat())
        )
        finish_row.addWidget(self.finish_date_edit, 1)
        finish_row.addWidget(finish_today_btn)

        self.care_notes_edit = QLineEdit(spec.care_notes)
        self.care_notes_edit.setPlaceholderText(
            "e.g., Machine wash cold with color catcher; tumble dry low"
        )

        self.assembly_notes_edit = QPlainTextEdit(spec.assembly_notes)
        self.assembly_notes_edit.setPlaceholderText(
            "Pressing directions, seam nesting reminders, quilting motif notes…"
        )
        self.assembly_notes_edit.setMaximumHeight(90)

        form = QFormLayout()
        form.addRow("Recipient:", self.recipient_edit)
        form.addRow("Occasion:", self.occasion_edit)
        form.addRow("Maker:", self.maker_edit)
        form.addRow("Batting:", self.batting_edit)
        form.addRow("Thread:", self.thread_edit)
        form.addRow("Backing / Binding:", self.backing_notes_edit)
        form.addRow("Start Date:", start_row)
        form.addRow("Finish / Target:", finish_row)
        form.addRow("Care Instructions:", self.care_notes_edit)
        form.addRow("Assembly Notes:", self.assembly_notes_edit)

        label_hdr = QHBoxLayout()
        label_hdr.addWidget(QLabel("<b>Quilt Label Preview</b> (also printed on Pattern PDF):"))
        label_hdr.addStretch(1)
        self.copy_label_button = QPushButton("Copy Label Text")
        self.copy_label_button.setToolTip("Copy formatted quilt label text to clipboard")
        self.copy_label_button.clicked.connect(self._on_copy_label)
        label_hdr.addWidget(self.copy_label_button)

        self.label_preview = QPlainTextEdit()
        self.label_preview.setReadOnly(True)
        self.label_preview.setMaximumHeight(82)

        for edit in (
            self.recipient_edit,
            self.occasion_edit,
            self.maker_edit,
            self.start_date_edit,
            self.finish_date_edit,
            self.care_notes_edit,
        ):
            edit.textChanged.connect(self._update_label_preview)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(label_hdr)
        layout.addWidget(self.label_preview)
        layout.addWidget(buttons)
        self._update_label_preview()

    def build_spec_card(self) -> ProjectSpecCard:
        return ProjectSpecCard(
            recipient=self.recipient_edit.text().strip(),
            occasion=self.occasion_edit.text().strip(),
            maker=self.maker_edit.text().strip(),
            batting=self.batting_edit.text().strip(),
            thread=self.thread_edit.text().strip(),
            backing_notes=self.backing_notes_edit.text().strip(),
            start_date=self.start_date_edit.text().strip(),
            finish_date=self.finish_date_edit.text().strip(),
            care_notes=self.care_notes_edit.text().strip(),
            assembly_notes=self.assembly_notes_edit.toPlainText().strip(),
        )

    def apply_to_document(self) -> bool:
        """Apply edited fields to the document's project_spec; returns True if changed."""
        updated = self.build_spec_card()
        if updated == self._document.project_spec:
            return False
        self._document.project_spec = updated
        return True

    def _update_label_preview(self) -> None:
        spec = self.build_spec_card()
        self.label_preview.setPlainText(
            spec.quilt_label_text(
                self._document.name,
                self._document.width_in,
                self._document.height_in,
            )
        )

    def _on_copy_label(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.label_preview.toPlainText())
