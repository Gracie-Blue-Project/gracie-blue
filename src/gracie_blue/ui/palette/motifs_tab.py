from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import AppliqueMotif
from gracie_blue.ui.icons import render_motif_icon


class MotifsTabWidget(QWidget):
    """Independent palette panel for browsing, designing, and stamping Appliqué Motifs."""

    new_motif_requested = Signal()
    edit_motif_requested = Signal(int)
    stamp_motif_requested = Signal(int)
    delete_motif_requested = Signal(int)
    import_pack_requested = Signal()
    export_pack_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._motifs: list[AppliqueMotif] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(4)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(4)
        self.header_label = QLabel("Motifs")
        self.header_label.setMinimumWidth(0)
        self.header_label.setStyleSheet("font-weight: 600;")

        self.design_btn = QPushButton("+ Design…")
        self.design_btn.setProperty("compact", True)
        self.design_btn.setToolTip("Open the Appliqué Motif Designer Workshop")
        self.design_btn.clicked.connect(self.new_motif_requested.emit)

        self.stamp_btn = QPushButton("Stamp")
        self.stamp_btn.setProperty("compact", True)
        self.stamp_btn.setToolTip("Stamp selected motif onto active quilt canvas")
        self.stamp_btn.clicked.connect(self._on_stamp_clicked)

        header_row.addWidget(self.header_label)
        header_row.addStretch(1)
        header_row.addWidget(self.stamp_btn)
        header_row.addWidget(self.design_btn)
        root.addLayout(header_row)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search motifs…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._refresh_list)
        root.addWidget(self.search_edit)

        self.motif_list = QListWidget()
        self.motif_list.setIconSize(QSize(44, 44))
        self.motif_list.setSpacing(2)
        self.motif_list.setUniformItemSizes(True)
        self.motif_list.itemDoubleClicked.connect(lambda _item: self._on_stamp_clicked())
        root.addWidget(self.motif_list, 1)

        footer_grid = QGridLayout()
        footer_grid.setContentsMargins(0, 0, 0, 0)
        footer_grid.setHorizontalSpacing(4)
        footer_grid.setVerticalSpacing(4)
        self.edit_btn = QPushButton("Edit")
        self.edit_btn.setProperty("compact", True)
        self.edit_btn.setMinimumWidth(0)
        self.edit_btn.clicked.connect(self._on_edit_clicked)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setToolTip("Delete selected motif")
        self.delete_btn.setProperty("compact", True)
        self.delete_btn.setMinimumWidth(0)
        self.delete_btn.clicked.connect(self._on_delete_clicked)
        self.import_btn = QPushButton("Import")
        self.import_btn.setProperty("compact", True)
        self.import_btn.setMinimumWidth(0)
        self.import_btn.clicked.connect(self.import_pack_requested.emit)
        self.export_btn = QPushButton("Export")
        self.export_btn.setProperty("compact", True)
        self.export_btn.setMinimumWidth(0)
        self.export_btn.clicked.connect(self.export_pack_requested.emit)
        footer_grid.addWidget(self.edit_btn, 0, 0)
        footer_grid.addWidget(self.delete_btn, 0, 1)
        footer_grid.addWidget(self.import_btn, 1, 0)
        footer_grid.addWidget(self.export_btn, 1, 1)
        root.addLayout(footer_grid)

    def set_motifs(self, motifs: list[AppliqueMotif]) -> None:
        self._motifs = list(motifs)
        self._refresh_list()

    def selected_motif(self) -> AppliqueMotif | None:
        item = self.motif_list.currentItem()
        if item is None:
            return None
        val = item.data(Qt.ItemDataRole.UserRole)
        return val if isinstance(val, AppliqueMotif) else None

    def select_motif_by_name(self, name: str) -> bool:
        target = name.strip().lower()
        for row in range(self.motif_list.count()):
            item = self.motif_list.item(row)
            val = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(val, AppliqueMotif) and val.name.lower() == target:
                self.motif_list.setCurrentRow(row)
                return True
        return False

    def _refresh_list(self) -> None:
        cur_name = cur.name if (cur := self.selected_motif()) is not None else None
        query = self.search_edit.text().strip().lower()
        self.motif_list.blockSignals(True)
        self.motif_list.clear()
        sel_row = 0
        for motif in self._motifs:
            if query and query not in motif.name.lower():
                continue
            item = QListWidgetItem(render_motif_icon(motif, size=44), motif.name)
            item.setData(Qt.ItemDataRole.UserRole, motif)
            item.setToolTip(
                f'{motif.name} — {len(motif.pieces)} pieces, '
                f'{motif.default_width_in:.1f}" × {motif.default_height_in:.1f}"'
            )
            self.motif_list.addItem(item)
            if cur_name and motif.name == cur_name:
                sel_row = self.motif_list.count() - 1
        if self.motif_list.count() > 0:
            self.motif_list.setCurrentRow(sel_row)
        self.header_label.setText(f"Appliqué Motifs ({len(self._motifs)})")
        self.motif_list.blockSignals(False)

    def _on_stamp_clicked(self) -> None:
        motif = self.selected_motif()
        if motif is not None and motif.source_library_id is not None:
            self.stamp_motif_requested.emit(motif.source_library_id)

    def _on_edit_clicked(self) -> None:
        motif = self.selected_motif()
        if motif is not None and motif.source_library_id is not None:
            self.edit_motif_requested.emit(motif.source_library_id)

    def _on_delete_clicked(self) -> None:
        motif = self.selected_motif()
        if motif is not None and motif.source_library_id is not None:
            self.delete_motif_requested.emit(motif.source_library_id)
