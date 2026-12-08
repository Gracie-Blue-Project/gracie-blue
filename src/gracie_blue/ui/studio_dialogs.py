from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import DisplayUnits, Fabric, QuiltDocument
from gracie_blue.paths import asset_path, bundle_root
from gracie_blue.ui.dialogs import GRID_TYPE_LABELS, create_new_quilt_document
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.textures import load_swatch_pixmap


def _resolve_gracie_photo_path() -> Path | None:
    preferred = asset_path("Gracie Blue Herself.JPEG")
    if preferred.is_file():
        return preferred
    assets_dir = bundle_root() / "assets"
    if assets_dir.is_dir():
        for ext in ("*.jpeg", "*.JPEG", "*.jpg", "*.JPG", "*.png", "*.PNG", "*.webp"):
            matches = sorted(assets_dir.glob(ext))
            if matches:
                return matches[0]
    return None


def _build_rounded_portrait(
    image_path: Path,
    *,
    target_w: int = 224,
    target_h: int = 315,
    radius: float = 14.0,
) -> QPixmap | None:
    src = load_swatch_pixmap(str(image_path))
    if src is None or src.isNull():
        return None
    scaled = src.scaled(
        target_w,
        target_h,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    w, h = scaled.width(), scaled.height()
    canvas = QPixmap(w, h)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    clip = QPainterPath()
    clip.addRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), radius, radius)
    painter.save()
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, scaled)
    painter.restore()

    painter.setPen(QPen(QColor("#2B4C7E"), 2.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), radius, radius)
    painter.end()
    return canvas


@dataclass(frozen=True)
class QuiltSizePreset:
    """Standard quilt size preset for one-click project creation."""

    key: str
    name: str
    cols: int
    rows: int
    cell_width_in: float
    cell_height_in: float
    description: str

    @property
    def width_in(self) -> float:
        return self.cols * self.cell_width_in

    @property
    def height_in(self) -> float:
        return self.rows * self.cell_height_in


QUILT_SIZE_PRESETS: tuple[QuiltSizePreset, ...] = (
    QuiltSizePreset("baby", "Baby", 3, 4, 12.0, 12.0, '36" × 48" (3×4 of 12" blocks)'),
    QuiltSizePreset("crib", "Crib", 3, 4, 15.0, 15.0, '45" × 60" (3×4 of 15" blocks)'),
    QuiltSizePreset("throw", "Throw", 5, 6, 12.0, 12.0, '60" × 72" (5×6 of 12" blocks)'),
    QuiltSizePreset("twin", "Twin", 7, 9, 10.0, 10.0, '70" × 90" (7×9 of 10" blocks)'),
    QuiltSizePreset("queen", "Queen", 9, 10, 10.0, 10.0, '90" × 100" (9×10 of 10" blocks)'),
    QuiltSizePreset("king", "King", 9, 9, 12.0, 12.0, '108" × 108" (9×9 of 12" blocks)'),
)

KEYBOARD_SHORTCUTS: tuple[tuple[str, str, str], ...] = (
    ("Tools", "B", "Place Block / Paint Fabric (on tessellation grids)"),
    ("Tools", "R", "Rotate / Flip placed blocks"),
    ("Tools", "G", "Recolor / Paint Bucket"),
    ("Tools", "Shift + F", "Fussy Cut Fabric Mode (click patch to position print)"),
    ("Tools", "I", "Eyedropper (sample fabric & block)"),
    ("Tools", "Alt + Click", "Quick Eyedropper from any active tool"),
    ("Tools", "E", "Clear Cell"),
    ("Tools", "V", "Select Cells / Move Freeform Shapes"),
    ("Tools", "P", "Freeform / Appliqué Draw Tool"),
    ("Tools", "H", "Hand / Pan Tool (drag canvas to pan)"),
    ("Tools", "M", "Tape Measure Tool (drag to measure distance & angle; Shift snaps 45°)"),
    ("Recolor Scopes", "1", "Patch Scope (single patch or cell)"),
    ("Recolor Scopes", "2", "Block / Region Scope (color slot or Wedding Ring region)"),
    ("Recolor Scopes", "3", "Layer Scope (swap fabric across active layer)"),
    ("Recolor Scopes", "4", "All Layers Scope (global fabric swap)"),
    ("Navigation", "Space + Drag", "Pan quilt canvas smoothly"),
    ("Navigation", "Middle Drag", "Pan quilt canvas smoothly"),
    ("Navigation", "Mouse Wheel", "Zoom in / out under cursor"),
    ("Navigation", "Ctrl + + / -", "Zoom in / Zoom out"),
    ("Navigation", "Ctrl + 0", "Fit quilt to view"),
    ("Workspaces", "Tab", "Toggle Canvas Focus mode (hide/restore side panels)"),
    ("Editing", "Ctrl + Z", "Undo"),
    ("Editing", "Ctrl + Shift + Z", "Redo"),
    ("Editing", "Ctrl + C / Ctrl + V", "Copy / Paste selected grid cells"),
    ("Editing", "Ctrl + D", "Duplicate selected appliqué shape or floating block"),
    ("Editing", "Arrows / Shift+Arrows", 'Nudge selected freeform shape (0.25" / 1.0")'),
    ("Editing", "Delete / Backspace", "Delete selected freeform shape"),
    ("File & Help", "Ctrl + N / Ctrl + O", "New Quilt / Open Project"),
    ("File & Help", "Ctrl + S / Ctrl + Shift + S", "Save / Save As"),
    ("File & Help", "Ctrl + B", "Open Block Designer Studio"),
    ("File & Help", "F1", "Open Gracie Blue User Guide"),
    ("File & Help", "?", "Show Keyboard Shortcuts Cheat-Sheet"),
)


class StartScreenDialog(QDialog):
    """Studio Start Screen with standard quilt size presets and Recent Projects."""

    settings_requested = Signal()

    def __init__(
        self,
        recent_files: list[Path] | None = None,
        *,
        show_on_startup: bool = True,
        default_seam_allowance_in: float = 0.25,
        default_display_units: DisplayUnits = "in",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Welcome to Gracie Blue")
        self.setMinimumSize(900, 470)

        self.selected_document: QuiltDocument | None = None
        self.selected_open_path: Path | None = None
        self.request_custom_new: bool = False
        self.selected_grid_type: str = "modular"
        self._default_seam_allowance_in = default_seam_allowance_in
        self._default_display_units = default_display_units
        self._recent_files: list[Path] = list(recent_files or [])
        self.preset_buttons: dict[str, QPushButton] = {}

        # Left splash hero card featuring Gracie Blue herself
        hero_box = QVBoxLayout()
        hero_box.setSpacing(6)
        self.mascot_label = QLabel()
        self.mascot_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        photo_path = _resolve_gracie_photo_path()
        portrait = _build_rounded_portrait(photo_path) if photo_path is not None else None
        if portrait is not None:
            self.mascot_label.setPixmap(portrait)
            hero_box.addWidget(self.mascot_label)

        title = QLabel("Gracie Blue")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 20px; font-weight: 700;")
        subtitle = QLabel("Quilt Design Studio")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet("color: #6B7280; font-size: 12px;")
        hero_box.addWidget(title)
        hero_box.addWidget(subtitle)
        hero_box.addStretch(1)

        # Middle pane: Quilt Size Presets
        left_box = QVBoxLayout()
        left_header = QLabel("Quick Start — Standard Quilt Sizes")
        left_header.setStyleSheet("font-weight: 600; font-size: 13px;")

        grid_row = QHBoxLayout()
        grid_row.addWidget(QLabel("Layout Mode:"))
        self.grid_type_combo = QComboBox()
        self.grid_type_combo.addItem("Modular / Multi-Size Blocks (Recommended)", "modular")
        for label, gtype in GRID_TYPE_LABELS:
            if gtype == "modular":
                continue
            display = "Square Grid (Classic Sashing)" if gtype == "square" else label
            self.grid_type_combo.addItem(display, gtype)
        self.grid_type_combo.setToolTip(
            "Modular lets you mix squares & rectangles of any size with seam-to-seam snapping "
            "and 1-click Fill Quilt / Row / Column. Classic Square Grid adds live sashing."
        )
        grid_row.addWidget(self.grid_type_combo, 1)

        preset_grid = QGridLayout()
        preset_grid.setSpacing(8)
        for idx, preset in enumerate(QUILT_SIZE_PRESETS):
            btn = QPushButton(f"{preset.name}\n{preset.description}")
            btn.setMinimumHeight(54)
            btn.clicked.connect(lambda _c=False, p=preset: self.choose_preset(p))
            self.preset_buttons[preset.key] = btn
            preset_grid.addWidget(btn, idx // 2, idx % 2)

        self.custom_new_button = QPushButton("Custom Dimensions && Grid…")
        self.custom_new_button.clicked.connect(self._on_custom_new)

        left_box.addWidget(left_header)
        left_box.addLayout(grid_row)
        left_box.addLayout(preset_grid)
        left_box.addWidget(self.custom_new_button)
        left_box.addStretch(1)

        # Right pane: Recent Projects
        right_box = QVBoxLayout()
        right_header = QLabel("Recent Projects")
        right_header.setStyleSheet("font-weight: 600; font-size: 13px;")

        self.recent_list = QListWidget()
        self.recent_list.itemDoubleClicked.connect(self._on_open_selected_recent)
        for p in self._recent_files:
            item = QListWidgetItem(f"{p.name}\n{p.parent}")
            item.setData(Qt.ItemDataRole.UserRole, p)
            self.recent_list.addItem(item)

        self.empty_recent_label = QLabel(
            "No recent projects yet.\nPick a quilt preset on the left or open a .gracie file."
        )
        self.empty_recent_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_recent_label.setWordWrap(True)
        self.empty_recent_label.setStyleSheet("color: #6B7280; padding: 16px;")
        self.empty_recent_label.setVisible(len(self._recent_files) == 0)
        self.recent_list.setVisible(len(self._recent_files) > 0)

        recent_btn_row = QHBoxLayout()
        self.open_recent_button = QPushButton("Open Selected")
        self.open_recent_button.setEnabled(len(self._recent_files) > 0)
        self.open_recent_button.clicked.connect(self._on_open_selected_recent)
        self.browse_button = QPushButton("Browse .gracie…")
        self.browse_button.clicked.connect(self._on_browse)
        recent_btn_row.addWidget(self.open_recent_button)
        recent_btn_row.addWidget(self.browse_button)

        right_box.addWidget(right_header)
        right_box.addWidget(self.recent_list, 1)
        right_box.addWidget(self.empty_recent_label, 1)
        right_box.addLayout(recent_btn_row)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        columns.addLayout(hero_box, 0)
        columns.addLayout(left_box, 3)
        columns.addLayout(right_box, 2)

        footer_row = QHBoxLayout()
        self.show_on_startup_check = QCheckBox("Show Welcome Screen on startup")
        self.show_on_startup_check.setChecked(show_on_startup)
        self.settings_button = QPushButton("Settings…")
        self.settings_button.clicked.connect(self.settings_requested.emit)
        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(self.reject)
        footer_row.addWidget(self.show_on_startup_check)
        footer_row.addStretch(1)
        footer_row.addWidget(self.settings_button)
        footer_row.addWidget(close_box)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.addLayout(columns, 1)
        root.addLayout(footer_row)

    def choose_preset(self, preset: QuiltSizePreset) -> QuiltDocument:
        grid_type = str(self.grid_type_combo.currentData() or "square")
        doc = create_new_quilt_document(
            name=f"{preset.name} Quilt",
            cols=preset.cols,
            rows=preset.rows,
            cell_width_in=preset.cell_width_in,
            cell_height_in=preset.cell_height_in,
            grid_type=grid_type,
        )
        doc.seam_allowance_in = self._default_seam_allowance_in
        doc.display_units = self._default_display_units
        self.selected_document = doc
        self.selected_open_path = None
        self.accept()
        return doc

    def _on_custom_new(self) -> None:
        self.selected_grid_type = str(self.grid_type_combo.currentData() or "modular")
        self.request_custom_new = True
        self.accept()

    def _on_open_selected_recent(self) -> None:
        item = self.recent_list.currentItem()
        if item is None:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(path, Path):
            self.selected_open_path = path
            self.selected_document = None
            self.accept()

    def _on_browse(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Open Quilt Project",
            "",
            "Gracie Blue Quilts (*.gracie);;All Files (*)",
        )
        if selected:
            self.selected_open_path = Path(selected)
            self.selected_document = None
            self.accept()


class ShortcutsDialog(QDialog):
    """Interactive searchable keyboard shortcuts cheat-sheet (opened via '?')."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts — Gracie Blue")
        self.setMinimumSize(580, 440)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter shortcuts (e.g. zoom, undo, recolor, tab)…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._populate)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Category", "Shortcut", "Action"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)

        layout = QVBoxLayout(self)
        layout.addWidget(self.search_edit)
        layout.addWidget(self.table, 1)
        layout.addWidget(buttons)

        self._populate()

    def _populate(self) -> None:
        query = self.search_edit.text().strip().lower()
        rows = [
            entry
            for entry in KEYBOARD_SHORTCUTS
            if not query or query in " ".join(entry).lower()
        ]
        self.table.setRowCount(len(rows))
        for r, (cat, key, desc) in enumerate(rows):
            self.table.setItem(r, 0, QTableWidgetItem(cat))
            key_item = QTableWidgetItem(key)
            key_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            font = key_item.font()
            font.setBold(True)
            key_item.setFont(font)
            self.table.setItem(r, 1, key_item)
            self.table.setItem(r, 2, QTableWidgetItem(desc))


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

        self.warning_label = QLabel()
        self.warning_label.setStyleSheet("color: #B91C1C;")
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
