from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    ColorPalette,
    ColorPaletteEntry,
    Fabric,
    QuiltDocument,
    normalize_hex_color,
)
from gracie_blue.operations import (
    HARMONY_RULE_LABELS,
    HARMONY_RULES,
    build_palette_from_document,
    build_palette_from_harmony,
    build_palette_from_image,
    build_palette_from_stash,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import resolve_parent_palette


def _entry_hex(item: Fabric | ColorPaletteEntry | str) -> str:
    if isinstance(item, str):
        return normalize_hex_color(item)
    return normalize_hex_color(item.color_hex)


def render_palette_strip_pixmap(
    items: Sequence[Fabric | ColorPaletteEntry | str],
    *,
    width: int = 280,
    height: int = 28,
) -> QPixmap:
    """Render an ordered horizontal swatch strip pixmap for palette previews and icons."""
    w = max(24, int(width))
    h = max(12, int(height))
    px = QPixmap(w, h)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        hexes = [_entry_hex(it) for it in items]
        if not hexes:
            painter.setBrush(QColor("#CBD5E1"))
            painter.setPen(QPen(QColor("#64748B"), 1.0))
            painter.drawRoundedRect(0, 0, w - 1, h - 1, 3.0, 3.0)
            return px
        n = len(hexes)
        seg_w = w / float(n)
        for idx, hx in enumerate(hexes):
            x0 = round(idx * seg_w)
            x1 = w if idx == n - 1 else round((idx + 1) * seg_w)
            painter.fillRect(x0, 0, max(1, x1 - x0), h, QColor(hx))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 75), 1.0))
        painter.drawRect(0, 0, w - 1, h - 1)
    finally:
        painter.end()
    return px


def render_palette_strip_icon(
    items: Sequence[Fabric | ColorPaletteEntry | str],
    *,
    width: int = 72,
    height: int = 22,
) -> QIcon:
    """Render a compact palette strip QIcon for list rows and combo dropdowns."""
    return QIcon(render_palette_strip_pixmap(items, width=width, height=height))


class PaletteBuilderDialog(QDialog):
    """Create or edit a reusable ColorPalette from library/stash, quilt, photo, or harmony."""

    def __init__(
        self,
        library_repo: LibraryRepository,
        *,
        palette: ColorPalette | None = None,
        document: QuiltDocument | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette_theme = resolve_parent_palette(parent)
        self._repo = library_repo
        self._document = document
        self._editing_palette = palette
        self._saved_palette: ColorPalette | None = None
        self._entries: list[ColorPaletteEntry] = (
            [
                ColorPaletteEntry(
                    fabric_library_id=e.fabric_library_id,
                    color_hex=e.color_hex,
                    name=e.name,
                    role=e.role,
                )
                for e in palette.entries
            ]
            if palette is not None
            else []
        )
        self._source: str = palette.source if palette is not None else "custom"
        self._tags: list[str] = list(palette.tags) if palette is not None else []
        self._all_fabrics = self._repo.list_fabrics()
        self._stash_ids = self._repo.stash_fabric_ids()

        title = f"Edit Color Palette — {palette.name}" if palette else "New Color Palette"
        self.setWindowTitle(title)
        self.setMinimumSize(740, 520)

        # Metadata row
        meta_form = QFormLayout()
        meta_form.setContentsMargins(0, 0, 0, 0)
        self.name_edit = QLineEdit(palette.name if palette is not None else "My Color Palette")
        self.name_edit.setPlaceholderText("e.g. Autumn Hearth, Seaside Denim…")
        self.notes_edit = QLineEdit(palette.notes if palette is not None else "")
        self.notes_edit.setPlaceholderText("Optional palette notes or project inspiration…")
        meta_form.addRow("Palette Name:", self.name_edit)
        meta_form.addRow("Notes:", self.notes_edit)

        # Quick-generate card
        gen_box = QGroupBox("Quick-Generate Palette")
        gen_row = QHBoxLayout(gen_box)
        gen_row.setSpacing(6)
        self.harmony_rule_combo = QComboBox()
        for rule_key in HARMONY_RULES:
            self.harmony_rule_combo.addItem(HARMONY_RULE_LABELS[rule_key], rule_key)
        self.gen_count_spin = QSpinBox()
        self.gen_count_spin.setRange(3, 8)
        self.gen_count_spin.setValue(5)
        self.btn_gen_harmony = QPushButton("From Harmony")
        self.btn_gen_harmony.setToolTip(
            "Generate a coordinated palette using the selected harmony rule and library fabric"
        )
        self.btn_gen_harmony.clicked.connect(self.generate_from_harmony)

        self.btn_gen_quilt = QPushButton("From Quilt")
        self.btn_gen_quilt.setEnabled(document is not None)
        self.btn_gen_quilt.clicked.connect(self.generate_from_document)

        self.btn_gen_stash = QPushButton("From Stash")
        self.btn_gen_stash.clicked.connect(self.generate_from_stash)

        self.btn_gen_photo = QPushButton("From Photo…")
        self.btn_gen_photo.clicked.connect(self._on_generate_from_photo_clicked)

        gen_row.addWidget(QLabel("Rule:"))
        gen_row.addWidget(self.harmony_rule_combo)
        gen_row.addWidget(QLabel("Colors:"))
        gen_row.addWidget(self.gen_count_spin)
        gen_row.addWidget(self.btn_gen_harmony)
        gen_row.addWidget(self.btn_gen_quilt)
        gen_row.addWidget(self.btn_gen_stash)
        gen_row.addWidget(self.btn_gen_photo)

        # Left pane: Library fabrics
        lib_group = QGroupBox("Fabric Library")
        lib_layout = QVBoxLayout(lib_group)
        filter_row = QHBoxLayout()
        self.fabric_search_edit = QLineEdit()
        self.fabric_search_edit.setPlaceholderText("Search fabrics…")
        self.fabric_search_edit.setClearButtonEnabled(True)
        self.fabric_search_edit.textChanged.connect(self._refresh_library_list)
        self.stash_only_check = QCheckBox("Stash only")
        self.stash_only_check.toggled.connect(self._refresh_library_list)
        filter_row.addWidget(self.fabric_search_edit, 1)
        filter_row.addWidget(self.stash_only_check)

        self.library_list = QListWidget()
        self.library_list.setIconSize(QSize(24, 24))
        self.library_list.itemDoubleClicked.connect(lambda _it: self._on_add_selected_fabric())

        lib_btns = QHBoxLayout()
        self.add_lib_fabric_btn = QPushButton("Add Fabric →")
        self.add_lib_fabric_btn.clicked.connect(self._on_add_selected_fabric)
        self.add_hex_btn = QPushButton("+ Sketch Color…")
        self.add_hex_btn.clicked.connect(self._on_add_custom_hex)
        lib_btns.addWidget(self.add_lib_fabric_btn)
        lib_btns.addWidget(self.add_hex_btn)

        lib_layout.addLayout(filter_row)
        lib_layout.addWidget(self.library_list, 1)
        lib_layout.addLayout(lib_btns)

        # Right pane: Palette Swatches
        pal_group = QGroupBox("Palette Swatches")
        pal_layout = QVBoxLayout(pal_group)
        self.entries_list = QListWidget()
        self.entries_list.setIconSize(QSize(24, 24))

        entry_btns = QHBoxLayout()
        self.move_up_btn = QPushButton("↑ Up")
        self.move_up_btn.clicked.connect(lambda: self._move_entry(-1))
        self.move_down_btn = QPushButton("↓ Down")
        self.move_down_btn.clicked.connect(lambda: self._move_entry(1))
        self.remove_entry_btn = QPushButton("Remove")
        self.remove_entry_btn.clicked.connect(self._on_remove_entry)
        entry_btns.addWidget(self.move_up_btn)
        entry_btns.addWidget(self.move_down_btn)
        entry_btns.addStretch(1)
        entry_btns.addWidget(self.remove_entry_btn)

        self.preview_strip_label = QLabel()
        self.preview_strip_label.setFixedHeight(28)
        self.preview_strip_label.setScaledContents(True)
        self.value_summary_label = QLabel("0 swatches")
        self.value_summary_label.setProperty("role", "muted")

        pal_layout.addWidget(self.entries_list, 1)
        pal_layout.addLayout(entry_btns)
        pal_layout.addWidget(self.preview_strip_label)
        pal_layout.addWidget(self.value_summary_label)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(lib_group)
        splitter.addWidget(pal_group)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.accepted.connect(self._on_save_accepted)
        btn_box.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addLayout(meta_form)
        root.addWidget(gen_box)
        root.addWidget(splitter, 1)
        root.addWidget(btn_box)

        self._refresh_library_list()
        self._refresh_entries_list()

    def saved_palette(self) -> ColorPalette | None:
        return self._saved_palette

    def _selected_library_fabric(self) -> Fabric | None:
        item = self.library_list.currentItem()
        if item is None:
            return None
        val = item.data(Qt.ItemDataRole.UserRole)
        return val if isinstance(val, Fabric) else None

    def _refresh_library_list(self) -> None:
        q = self.fabric_search_edit.text().strip().lower()
        stash_only = self.stash_only_check.isChecked()
        self.library_list.clear()
        for fab in self._all_fabrics:
            if stash_only and fab.source_library_id not in self._stash_ids:
                continue
            if q and q not in fab.name.lower() and q not in fab.manufacturer.lower():
                continue
            it = QListWidgetItem(render_fabric_icon(fab, 22), f"{fab.name} ({fab.color_hex})")
            it.setData(Qt.ItemDataRole.UserRole, fab)
            self.library_list.addItem(it)
        if self.library_list.count() > 0:
            self.library_list.setCurrentRow(0)

    def _refresh_entries_list(self, *, select_row: int | None = None) -> None:
        self.entries_list.clear()
        for entry in self._entries:
            px = QPixmap(22, 22)
            px.fill(QColor(entry.color_hex))
            lbl = entry.name or entry.color_hex
            if entry.role:
                lbl = f"{lbl} — {entry.role}"
            it = QListWidgetItem(QIcon(px), lbl)
            self.entries_list.addItem(it)
        if self._entries:
            target = (
                max(0, min(len(self._entries) - 1, select_row))
                if select_row is not None
                else 0
            )
            self.entries_list.setCurrentRow(target)

        strip = render_palette_strip_pixmap(self._entries, width=320, height=28)
        self.preview_strip_label.setPixmap(strip)
        hexes = [e.color_hex for e in self._entries]
        if hexes:
            self.value_summary_label.setText(f"{len(hexes)} swatches: {' · '.join(hexes[:6])}")
        else:
            self.value_summary_label.setText("0 swatches — add fabrics from the library")

    def _on_add_selected_fabric(self) -> None:
        fab = self._selected_library_fabric()
        if fab is None:
            return
        self._entries.append(
            ColorPaletteEntry(
                fabric_library_id=fab.source_library_id,
                color_hex=fab.color_hex,
                name=fab.name,
            )
        )
        self._refresh_entries_list(select_row=len(self._entries) - 1)

    def _on_add_custom_hex(self) -> None:
        chosen = QColorDialog.getColor(QColor("#2B5B9E"), self, "Pick Palette Color")
        if not chosen.isValid():
            return
        hx = normalize_hex_color(chosen.name())
        self._entries.append(ColorPaletteEntry(color_hex=hx, name=f"Sketch {hx}"))
        self._refresh_entries_list(select_row=len(self._entries) - 1)

    def _move_entry(self, delta: int) -> None:
        row = self.entries_list.currentRow()
        new_row = row + delta
        if not (0 <= row < len(self._entries) and 0 <= new_row < len(self._entries)):
            return
        item = self._entries.pop(row)
        self._entries.insert(new_row, item)
        self._refresh_entries_list(select_row=new_row)

    def _on_remove_entry(self) -> None:
        row = self.entries_list.currentRow()
        if 0 <= row < len(self._entries):
            self._entries.pop(row)
            self._refresh_entries_list(select_row=min(row, len(self._entries) - 1))

    def _apply_generated_palette(self, generated: ColorPalette) -> None:
        self._entries = list(generated.entries)
        self._source = generated.source
        if not self.name_edit.text().strip() or self.name_edit.text() == "My Color Palette":
            self.name_edit.setText(generated.name)
        if not self.notes_edit.text().strip():
            self.notes_edit.setText(generated.notes)
        self._refresh_entries_list(select_row=0)

    def generate_from_harmony(self) -> ColorPalette | None:
        base = self._selected_library_fabric() or (
            self._all_fabrics[0] if self._all_fabrics else None
        )
        if base is None:
            return None
        rule = str(self.harmony_rule_combo.currentData() or "analogous")
        gen = build_palette_from_harmony(
            base,
            self._all_fabrics,
            rule=rule,
            count=self.gen_count_spin.value(),
            stash_ids=self._stash_ids if self.stash_only_check.isChecked() else None,
        )
        self._apply_generated_palette(gen)
        return gen

    def generate_from_document(self) -> ColorPalette | None:
        if self._document is None:
            return None
        gen = build_palette_from_document(self._document)
        self._apply_generated_palette(gen)
        return gen

    def generate_from_stash(self) -> ColorPalette:
        rule = str(self.harmony_rule_combo.currentData() or "analogous")
        gen = build_palette_from_stash(
            self._all_fabrics,
            self._stash_ids,
            max_colors=self.gen_count_spin.value(),
            rule=rule,
        )
        self._apply_generated_palette(gen)
        return gen

    def generate_from_image(self, path: str | Path) -> ColorPalette:
        gen = build_palette_from_image(
            path,
            self._all_fabrics,
            count=self.gen_count_spin.value(),
            stash_ids=self._stash_ids if self.stash_only_check.isChecked() else None,
        )
        self._apply_generated_palette(gen)
        return gen

    def _on_generate_from_photo_clicked(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Inspiration Photo",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path_str:
            self.generate_from_image(path_str)

    def build_palette(self) -> ColorPalette:
        name = self.name_edit.text().strip() or "Color Palette"
        return ColorPalette(
            name=name,
            entries=list(self._entries),
            source=self._source,
            notes=self.notes_edit.text().strip(),
            tags=list(self._tags),
            is_builtin=(
                bool(self._editing_palette.is_builtin)
                if self._editing_palette is not None
                else False
            ),
            source_library_id=(
                self._editing_palette.source_library_id
                if self._editing_palette is not None
                else None
            ),
        )

    def _on_save_accepted(self) -> None:
        pal = self.build_palette()
        if pal.source_library_id is not None:
            self._saved_palette = self._repo.update_color_palette(pal)
        else:
            self._saved_palette = self._repo.add_color_palette(pal, unique_name=True)
        self.accept()
