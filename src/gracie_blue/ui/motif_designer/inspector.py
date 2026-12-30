from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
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
    QSlider,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import Fabric, MotifPiece
from gracie_blue.ui.designer_common import (
    MAX_QUICK_SLOT_CHIPS,
    DesignerPaletteWidget,
    configure_compact_combo,
    slot_default_color_hex,
    slot_default_name,
    style_slot_chip_button,
)
from gracie_blue.ui.properties_panel.widgets import CollapsibleSection
from gracie_blue.ui.theme import resolve_parent_palette


class MotifInspectorPanel(QWidget):
    """Right-hand inspector panel for AppliqueMotif metadata, refs, pieces, slots & booleans."""

    symmetry_changed = Signal(str)
    motif_size_changed = Signal(float, float)
    slot_selected = Signal(int)
    pick_slot_fabric_requested = Signal(int)
    piece_selection_changed = Signal()
    move_piece_up = Signal()
    move_piece_down = Signal()
    delete_selected_requested = Signal()
    duplicate_requested = Signal()
    flip_h_requested = Signal()
    flip_v_requested = Signal()
    center_requested = Signal()
    weld_requested = Signal()
    punch_hole_requested = Signal()
    mirror_h_requested = Signal()
    mirror_v_requested = Signal()
    radial_4_requested = Signal()
    radial_8_requested = Signal()
    trim_bulk_requested = Signal()
    load_ref_requested = Signal()
    clear_ref_requested = Signal()
    ref_hidden_toggled = Signal(bool)
    ref_opacity_changed = Signal(int)
    ref_edges_toggled = Signal(bool)
    import_svg_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        pal = resolve_parent_palette(parent)
        self._palette = pal
        self._active_slot: int = 1
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # 1. Motif Properties
        meta_group = QGroupBox("Motif Settings")
        form = QFormLayout(meta_group)
        form.setSpacing(5)
        self.name_edit = QLineEdit("Custom Appliqué Motif")
        form.addRow("Name:", self.name_edit)

        size_row = QHBoxLayout()
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 60.0)
        self.width_spin.setSingleStep(0.5)
        self.width_spin.setValue(8.0)
        self.width_spin.setSuffix('"')
        self.width_spin.setMinimumWidth(0)
        self.width_spin.setMaximumWidth(86)
        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(1.0, 60.0)
        self.height_spin.setSingleStep(0.5)
        self.height_spin.setValue(8.0)
        self.height_spin.setSuffix('"')
        self.height_spin.setMinimumWidth(0)
        self.height_spin.setMaximumWidth(86)
        self.width_spin.valueChanged.connect(self._emit_size_changed)
        self.height_spin.valueChanged.connect(self._emit_size_changed)
        size_row.addWidget(self.width_spin)
        size_row.addWidget(QLabel("×"))
        size_row.addWidget(self.height_spin)
        size_row.addStretch(1)
        form.addRow("Size:", size_row)

        self.symmetry_combo = QComboBox()
        configure_compact_combo(self.symmetry_combo, min_chars=10)
        self.symmetry_combo.addItem("None (Freeform)", "none")
        self.symmetry_combo.addItem("Mirror H Guide", "mirror_h")
        self.symmetry_combo.addItem("Mirror V Guide", "mirror_v")
        self.symmetry_combo.addItem("4× Radial Guide", "radial_4")
        self.symmetry_combo.addItem("8× Radial Guide", "radial_8")
        self.symmetry_combo.currentIndexChanged.connect(
            lambda: self.symmetry_changed.emit(str(self.symmetry_combo.currentData() or "none"))
        )
        form.addRow("Guide:", self.symmetry_combo)
        root.addWidget(meta_group)

        # 2. Color Roles (dynamic 1..N with paint-first auto-slots & real fabric picker)
        slot_group = QGroupBox("Fabric Color Roles")
        slot_outer = QVBoxLayout(slot_group)
        slot_outer.setSpacing(4)
        self._slot_chips_host = QWidget()
        self._slot_layout = QHBoxLayout(self._slot_chips_host)
        self._slot_layout.setContentsMargins(0, 0, 0, 0)
        self._slot_layout.setSpacing(4)
        self._slot_group = QButtonGroup(self)
        self.slot_buttons: dict[int, QPushButton] = {}
        self._rebuild_chip_buttons(6)
        slot_outer.addWidget(self._slot_chips_host)

        self.palette_widget = DesignerPaletteWidget(dark_mode=(pal.name == "dark"), parent=self)
        self.palette_widget.slot_selected.connect(self._on_slot_btn_clicked)
        self.palette_widget.pick_slot_fabric_requested.connect(
            self.pick_slot_fabric_requested.emit
        )
        slot_outer.addWidget(self.palette_widget)

        fab_row = QHBoxLayout()
        self.slot_fabric_label = QLabel(slot_default_name(1))
        self.slot_fabric_label.setStyleSheet(f"color: {pal.text_secondary};")
        self.slot_fabric_label.setMinimumWidth(0)
        self.pick_fabric_btn = QPushButton("Pick Fabric…")
        self.pick_fabric_btn.setProperty("compact", True)
        self.pick_fabric_btn.clicked.connect(
            lambda: self.pick_slot_fabric_requested.emit(self._active_slot)
        )
        fab_row.addWidget(self.slot_fabric_label, 1)
        fab_row.addWidget(self.pick_fabric_btn)
        slot_outer.addLayout(fab_row)
        root.addWidget(slot_group)

        # 3. Pieces & Z-Order + Quick Transforms
        pieces_group = QGroupBox("Motif Pieces (Layered Z-Order)")
        pieces_layout = QVBoxLayout(pieces_group)
        pieces_layout.setSpacing(5)
        self.pieces_list = QListWidget()
        self.pieces_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.pieces_list.setMinimumHeight(115)
        self.pieces_list.itemSelectionChanged.connect(self.piece_selection_changed.emit)
        pieces_layout.addWidget(self.pieces_list)

        z_row = QHBoxLayout()
        z_row.setSpacing(4)
        self.up_btn = QPushButton("Forward")
        self.up_btn.setProperty("compact", True)
        self.down_btn = QPushButton("Back")
        self.down_btn.setProperty("compact", True)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setProperty("compact", True)
        self.up_btn.clicked.connect(self.move_piece_up.emit)
        self.down_btn.clicked.connect(self.move_piece_down.emit)
        self.delete_btn.clicked.connect(self.delete_selected_requested.emit)
        z_row.addWidget(self.up_btn)
        z_row.addWidget(self.down_btn)
        z_row.addWidget(self.delete_btn)
        pieces_layout.addLayout(z_row)

        xform_row = QHBoxLayout()
        xform_row.setSpacing(4)
        self.dup_btn = QPushButton("Dup")
        self.dup_btn.setProperty("compact", True)
        self.dup_btn.setToolTip("Duplicate selected piece(s) (Ctrl+D)")
        self.flip_h_btn = QPushButton("Flip H")
        self.flip_h_btn.setProperty("compact", True)
        self.flip_v_btn = QPushButton("Flip V")
        self.flip_v_btn.setProperty("compact", True)
        self.center_btn = QPushButton("Center")
        self.center_btn.setProperty("compact", True)
        self.dup_btn.clicked.connect(self.duplicate_requested.emit)
        self.flip_h_btn.clicked.connect(self.flip_h_requested.emit)
        self.flip_v_btn.clicked.connect(self.flip_v_requested.emit)
        self.center_btn.clicked.connect(self.center_requested.emit)
        for b in (self.dup_btn, self.flip_h_btn, self.flip_v_btn, self.center_btn):
            xform_row.addWidget(b)
        pieces_layout.addLayout(xform_row)
        root.addWidget(pieces_group)

        # 4. Shapely Boolean, Symmetry & Bulk Trimming Actions
        bool_group = QGroupBox("Shape Booleans && Quilting Prep")
        bool_layout = QVBoxLayout(bool_group)
        bool_layout.setSpacing(5)

        row_a = QHBoxLayout()
        row_a.setSpacing(4)
        self.weld_btn = QPushButton("Weld")
        self.weld_btn.setProperty("compact", True)
        self.weld_btn.setToolTip("Union 2+ selected pieces into one silhouette")
        self.weld_btn.clicked.connect(self.weld_requested.emit)
        self.punch_btn = QPushButton("Punch Hole")
        self.punch_btn.setProperty("compact", True)
        self.punch_btn.setToolTip("Use top selected shape to punch a real hole below")
        self.punch_btn.clicked.connect(self.punch_hole_requested.emit)
        row_a.addWidget(self.weld_btn)
        row_a.addWidget(self.punch_btn)
        bool_layout.addLayout(row_a)

        row_m = QHBoxLayout()
        row_m.setSpacing(4)
        self.mir_h_btn = QPushButton("Mirror H")
        self.mir_h_btn.setProperty("compact", True)
        self.mir_v_btn = QPushButton("Mirror V")
        self.mir_v_btn.setProperty("compact", True)
        self.rad4_btn = QPushButton("Rad 4×")
        self.rad4_btn.setProperty("compact", True)
        self.rad8_btn = QPushButton("Rad 8×")
        self.rad8_btn.setProperty("compact", True)
        self.mir_h_btn.clicked.connect(self.mirror_h_requested.emit)
        self.mir_v_btn.clicked.connect(self.mirror_v_requested.emit)
        self.rad4_btn.clicked.connect(self.radial_4_requested.emit)
        self.rad8_btn.clicked.connect(self.radial_8_requested.emit)
        for b in (self.mir_h_btn, self.mir_v_btn, self.rad4_btn, self.rad8_btn):
            row_m.addWidget(b)
        bool_layout.addLayout(row_m)

        self.trim_bulk_btn = QPushButton("Trim Underlap Bulk (Layered Prep)")
        self.trim_bulk_btn.setToolTip(
            "Trim hidden fabric centers behind overlapping upper appliqué pieces while "
            "keeping a clean sewing overlap margin"
        )
        self.trim_bulk_btn.clicked.connect(self.trim_bulk_requested.emit)
        bool_layout.addWidget(self.trim_bulk_btn)
        root.addWidget(bool_group)

        # 5. Collapsible Reference Tracing (Photo/PDF + Sobel Edges) & SVG Import
        self.ref_section = CollapsibleSection("Reference && SVG Import", expanded=False)
        self.ref_section.set_dark_mode(pal.name == "dark")
        ref_lay = QVBoxLayout(self.ref_section.body)
        ref_lay.setContentsMargins(6, 6, 6, 6)
        ref_lay.setSpacing(5)

        ref_btns = QHBoxLayout()
        ref_btns.setSpacing(4)
        self.load_ref_btn = QPushButton("Photo/PDF…")
        self.load_ref_btn.setProperty("compact", True)
        self.load_ref_btn.clicked.connect(self.load_ref_requested.emit)
        self.hide_ref_btn = QPushButton("Hide (H)")
        self.hide_ref_btn.setProperty("compact", True)
        self.hide_ref_btn.setCheckable(True)
        self.hide_ref_btn.setEnabled(False)
        self.hide_ref_btn.toggled.connect(self.ref_hidden_toggled.emit)
        self.clear_ref_btn = QPushButton("Clear")
        self.clear_ref_btn.setProperty("compact", True)
        self.clear_ref_btn.setEnabled(False)
        self.clear_ref_btn.clicked.connect(self.clear_ref_requested.emit)
        ref_btns.addWidget(self.load_ref_btn)
        ref_btns.addWidget(self.hide_ref_btn)
        ref_btns.addWidget(self.clear_ref_btn)
        ref_lay.addLayout(ref_btns)

        op_row = QHBoxLayout()
        op_row.addWidget(QLabel("Opacity:"))
        self.ref_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.ref_opacity_slider.setRange(5, 100)
        self.ref_opacity_slider.setValue(45)
        self.ref_opacity_slider.setEnabled(False)
        self.ref_opacity_slider.valueChanged.connect(self.ref_opacity_changed.emit)
        self.ref_edges_check = QCheckBox("Edges")
        self.ref_edges_check.setToolTip("Show Sobel edge-detected tracing lines")
        self.ref_edges_check.setEnabled(False)
        self.ref_edges_check.toggled.connect(self.ref_edges_toggled.emit)
        op_row.addWidget(self.ref_opacity_slider, 1)
        op_row.addWidget(self.ref_edges_check)
        ref_lay.addLayout(op_row)

        self.import_svg_btn = QPushButton("Import SVG Shapes…")
        self.import_svg_btn.clicked.connect(self.import_svg_requested.emit)
        ref_lay.addWidget(self.import_svg_btn)
        root.addWidget(self.ref_section)
        root.addStretch(1)

    def _emit_size_changed(self) -> None:
        self.motif_size_changed.emit(
            float(self.width_spin.value()), float(self.height_spin.value())
        )

    def _rebuild_chip_buttons(self, count: int) -> None:
        while self._slot_layout.count():
            item = self._slot_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                if isinstance(w, QPushButton):
                    self._slot_group.removeButton(w)
                w.deleteLater()
        self.slot_buttons.clear()
        chip_count = min(max(1, int(count)), MAX_QUICK_SLOT_CHIPS)
        for slot_num in range(1, chip_count + 1):
            btn = QPushButton(str(slot_num))
            btn.setCheckable(True)
            btn.setFixedSize(26, 24)
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(
                lambda _pos, s=slot_num: self.pick_slot_fabric_requested.emit(s)
            )
            btn.clicked.connect(lambda _c=False, s=slot_num: self._on_slot_btn_clicked(s))
            self._slot_group.addButton(btn, slot_num)
            self.slot_buttons[slot_num] = btn
            self._slot_layout.addWidget(btn)
        self._slot_layout.addStretch(1)

    def _on_slot_btn_clicked(self, slot_num: int) -> None:
        self._active_slot = slot_num
        self.slot_selected.emit(slot_num)

    def update_slot_fabrics(
        self,
        slot_fabrics: dict[int, Fabric],
        active_slot: int,
        *,
        slot_count: int | None = None,
        slot_labels: dict[int, str] | None = None,
        slot_usage: dict[int, int] | None = None,
        has_library: bool = True,
    ) -> None:
        total = max(
            int(slot_count) if slot_count is not None else 0,
            max(slot_fabrics, default=0),
            max(1, int(active_slot)),
            6,
        )
        desired_chips = min(total, MAX_QUICK_SLOT_CHIPS)
        if len(self.slot_buttons) != desired_chips:
            self._rebuild_chip_buttons(total)
        self._active_slot = active_slot
        labels = slot_labels or {}
        for slot_num, btn in self.slot_buttons.items():
            fab = slot_fabrics.get(slot_num)
            hex_col = fab.color_hex if fab is not None else slot_default_color_hex(slot_num)
            label = labels.get(slot_num) or (
                fab.name if fab is not None else slot_default_name(slot_num)
            )
            style_slot_chip_button(
                btn,
                slot_num=slot_num,
                hex_col=hex_col,
                label=label,
                palette=self._palette,
                shortcut_hint=f"Key {slot_num}" if slot_num <= 9 else None,
            )
            btn.setChecked(slot_num == active_slot)
        active_fab = slot_fabrics.get(active_slot)
        active_role = labels.get(active_slot, "").strip()
        base_name = active_fab.name if active_fab is not None else slot_default_name(active_slot)
        self.slot_fabric_label.setText(f"{active_role} ({base_name})" if active_role else base_name)
        self.palette_widget.refresh(
            total,
            active_slot,
            slot_fabrics,
            labels,
            slot_usage or {},
            has_library=has_library,
        )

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
