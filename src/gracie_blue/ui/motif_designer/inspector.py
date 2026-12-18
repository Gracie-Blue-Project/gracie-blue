from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import MotifPiece
from gracie_blue.ui.designer_common import (
    configure_compact_combo,
    slot_default_color_hex,
    slot_default_name,
    style_slot_chip_button,
)
from gracie_blue.ui.theme import resolve_parent_palette


class MotifInspectorPanel(QWidget):
    """Right-hand inspector panel for AppliqueMotif metadata, pieces, slots, and booleans."""

    symmetry_changed = Signal(str)
    slot_selected = Signal(int)
    piece_selection_changed = Signal()
    move_piece_up = Signal()
    move_piece_down = Signal()
    delete_selected_requested = Signal()
    weld_requested = Signal()
    punch_hole_requested = Signal()
    radial_4_requested = Signal()
    radial_8_requested = Signal()
    trim_bulk_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        pal = resolve_parent_palette(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        # 1. Motif Properties
        meta_group = QGroupBox("Motif Settings")
        form = QFormLayout(meta_group)
        form.setSpacing(6)
        self.name_edit = QLineEdit("Custom Appliqué Motif")
        form.addRow("Name:", self.name_edit)

        size_row = QHBoxLayout()
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 60.0)
        self.width_spin.setSingleStep(0.5)
        self.width_spin.setValue(8.0)
        self.width_spin.setSuffix('"')
        self.width_spin.setMinimumWidth(0)
        self.width_spin.setMaximumWidth(90)
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(1.0, 60.0)
        self.height_spin.setSingleStep(0.5)
        self.height_spin.setValue(8.0)
        self.height_spin.setSuffix('"')
        self.height_spin.setMinimumWidth(0)
        self.height_spin.setMaximumWidth(90)
        size_row.addWidget(self.width_spin)
        size_row.addWidget(QLabel("×"))
        size_row.addWidget(self.height_spin)
        size_row.addStretch(1)
        form.addRow("Size:", size_row)

        self.symmetry_combo = QComboBox()
        configure_compact_combo(self.symmetry_combo, min_chars=10)
        self.symmetry_combo.addItem("None (Freeform)", "none")
        self.symmetry_combo.addItem("4× Radial Guide", "radial_4")
        self.symmetry_combo.addItem("8× Radial Guide", "radial_8")
        self.symmetry_combo.currentIndexChanged.connect(
            lambda: self.symmetry_changed.emit(str(self.symmetry_combo.currentData() or "none"))
        )
        form.addRow("Guide:", self.symmetry_combo)
        root.addWidget(meta_group)

        # 2. Color Slots
        slot_group = QGroupBox("Fabric Color Slots")
        slot_layout = QHBoxLayout(slot_group)
        slot_layout.setSpacing(6)
        self._slot_group = QButtonGroup(self)
        self.slot_buttons: dict[int, QPushButton] = {}
        for slot_num in range(1, 7):
            btn = QPushButton(str(slot_num))
            btn.setCheckable(True)
            btn.setFixedSize(32, 26)
            if slot_num == 1:
                btn.setChecked(True)
            style_slot_chip_button(
                btn,
                slot_num=slot_num,
                hex_col=slot_default_color_hex(slot_num),
                label=slot_default_name(slot_num),
                palette=pal,
            )
            btn.clicked.connect(lambda _c=False, s=slot_num: self.slot_selected.emit(s))
            self._slot_group.addButton(btn, slot_num)
            self.slot_buttons[slot_num] = btn
            slot_layout.addWidget(btn)
        slot_layout.addStretch(1)
        root.addWidget(slot_group)

        # 3. Pieces & Z-Order
        pieces_group = QGroupBox("Motif Pieces (Layered Z-Order)")
        pieces_layout = QVBoxLayout(pieces_group)
        pieces_layout.setSpacing(6)
        self.pieces_list = QListWidget()
        self.pieces_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.pieces_list.setMinimumHeight(140)
        self.pieces_list.itemSelectionChanged.connect(self.piece_selection_changed.emit)
        pieces_layout.addWidget(self.pieces_list)

        z_row = QHBoxLayout()
        z_row.setSpacing(4)
        self.up_btn = QPushButton("Forward")
        self.up_btn.setProperty("compact", True)
        self.up_btn.setToolTip("Bring selected motif piece forward in Z-order")
        self.down_btn = QPushButton("Back")
        self.down_btn.setProperty("compact", True)
        self.down_btn.setToolTip("Send selected motif piece backward in Z-order")
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setProperty("compact", True)
        self.up_btn.clicked.connect(self.move_piece_up.emit)
        self.down_btn.clicked.connect(self.move_piece_down.emit)
        self.delete_btn.clicked.connect(self.delete_selected_requested.emit)
        z_row.addWidget(self.up_btn)
        z_row.addWidget(self.down_btn)
        z_row.addWidget(self.delete_btn)
        pieces_layout.addLayout(z_row)
        root.addWidget(pieces_group)

        # 4. Shapely Boolean, Symmetry & Bulk Trimming Actions
        bool_group = QGroupBox("Shape Booleans && Quilting Prep")
        bool_layout = QVBoxLayout(bool_group)
        bool_layout.setSpacing(6)

        row_a = QHBoxLayout()
        self.weld_btn = QPushButton("Weld Selected")
        self.weld_btn.setToolTip("Union 2+ selected pieces into one silhouette")
        self.weld_btn.clicked.connect(self.weld_requested.emit)
        self.punch_btn = QPushButton("Punch Hole")
        self.punch_btn.setToolTip("Use top selected shape as a cutter to punch a real hole below")
        self.punch_btn.clicked.connect(self.punch_hole_requested.emit)
        row_a.addWidget(self.weld_btn)
        row_a.addWidget(self.punch_btn)
        bool_layout.addLayout(row_a)

        row_b = QHBoxLayout()
        self.rad4_btn = QPushButton("Radial 4× Stamp")
        self.rad4_btn.clicked.connect(self.radial_4_requested.emit)
        self.rad8_btn = QPushButton("Radial 8× Stamp")
        self.rad8_btn.clicked.connect(self.radial_8_requested.emit)
        row_b.addWidget(self.rad4_btn)
        row_b.addWidget(self.rad8_btn)
        bool_layout.addLayout(row_b)

        self.trim_bulk_btn = QPushButton("Trim Underlap Bulk (Layered Prep)")
        self.trim_bulk_btn.setToolTip(
            "Trim hidden fabric centers behind overlapping upper appliqué pieces while "
            "keeping a clean sewing overlap margin"
        )
        self.trim_bulk_btn.clicked.connect(self.trim_bulk_requested.emit)
        bool_layout.addWidget(self.trim_bulk_btn)
        root.addWidget(bool_group)
        root.addStretch(1)

    def refresh_pieces_list(self, pieces: list[MotifPiece], selected_ids: set[str]) -> None:
        self.pieces_list.blockSignals(True)
        self.pieces_list.clear()
        for piece in sorted(pieces, key=lambda p: p.z_order):
            hole_note = f" • {len(piece.holes)} hole" if piece.holes else ""
            item = QListWidgetItem(
                f"Z{piece.z_order}: {piece.name} [Slot {piece.color_slot}{hole_note}]"
            )
            item.setData(Qt.ItemDataRole.UserRole, piece.id)
            self.pieces_list.addItem(item)
            if piece.id in selected_ids:
                item.setSelected(True)
        self.pieces_list.blockSignals(False)

    def list_selected_ids(self) -> set[str]:
        return {
            str(item.data(Qt.ItemDataRole.UserRole))
            for item in self.pieces_list.selectedItems()
            if item.data(Qt.ItemDataRole.UserRole)
        }
