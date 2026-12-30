from __future__ import annotations

import copy

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import ColorPalette, ColorwayVariation, QuiltDocument
from gracie_blue.operations.colorways import (
    apply_colorway,
    cycle_next_colorway,
    delete_colorway,
    save_colorway,
)
from gracie_blue.operations.palettes import (
    PaletteMappingMode,
    build_palette_from_fabrics,
    create_colorway_from_palette,
)
from gracie_blue.storage.export.image import render_colorway_thumbnail
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.palette_builder_dialog import (
    render_palette_strip_icon,
    render_palette_strip_pixmap,
)
from gracie_blue.ui.theme import resolve_parent_palette


def _colorway_hexes(cw: ColorwayVariation) -> list[str]:
    return [fab.color_hex for fab in list(cw.fabrics.values())[:8]]


class ColorwayCompareCard(QFrame):
    """Visual comparison card showing a rendered colorway thumbnail, swatch strip, and Apply."""

    apply_requested = Signal(str)  # colorway_id

    def __init__(
        self,
        doc: QuiltDocument,
        colorway: ColorwayVariation | None,
        *,
        is_active: bool = False,
        grayscale: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = resolve_parent_palette(parent)
        self.colorway_id: str | None = colorway.id if colorway is not None else None

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            f"ColorwayCompareCard {{ background-color: {self._palette.surface_bg}; "
            f"border: 2px solid "
            f"{self._palette.accent if is_active else self._palette.border}; "
            f"border-radius: 6px; padding: 8px; }}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        hdr_row = QHBoxLayout()
        title_str = colorway.name if colorway is not None else "Current Quilt"
        if is_active:
            title_str = f"● {title_str} (Active)"
        self.title_label = QLabel(f"<b>{title_str}</b>")
        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setProperty("compact", True)
        if colorway is None:
            self.apply_btn.setVisible(False)
        else:
            self.apply_btn.setEnabled(not is_active)
            self.apply_btn.clicked.connect(
                lambda: self.apply_requested.emit(colorway.id)
            )
        hdr_row.addWidget(self.title_label, 1)
        hdr_row.addWidget(self.apply_btn)

        qimg = render_colorway_thumbnail(doc, self.colorway_id, max_px=240, grayscale=grayscale)
        self.thumb_label = QLabel()
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setMinimumSize(180, 150)
        self.thumb_label.setPixmap(
            QPixmap.fromImage(qimg).scaled(
                220,
                190,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

        fabrics = (
            list(colorway.fabrics.values())[:8]
            if colorway is not None
            else list(doc.fabrics.values())[:8]
        )
        self.strip_label = QLabel()
        self.strip_label.setFixedHeight(18)
        self.strip_label.setScaledContents(True)
        self.strip_label.setPixmap(
            render_palette_strip_pixmap(fabrics, width=220, height=18)
        )

        fab_count = len(colorway.fabrics) if colorway is not None else len(doc.fabrics)
        self.meta_label = QLabel(f"{fab_count} fabrics")
        self.meta_label.setProperty("role", "muted")

        root.addLayout(hdr_row)
        root.addWidget(self.thumb_label, 1)
        root.addWidget(self.strip_label)
        root.addWidget(self.meta_label)


class ColorwayComparisonWidget(QWidget):
    """Side-by-side grid comparing quilt colorways with optional Grayscale Value Check."""

    apply_colorway_requested = Signal(str)  # colorway_id

    def __init__(self, document: QuiltDocument, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._doc = document
        self._cards: list[ColorwayCompareCard] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)
        self.summary_label = QLabel("")
        self.grayscale_check = QCheckBox("Grayscale Value Check")
        self.grayscale_check.setToolTip(
            "Compare value contrast side-by-side across all colorways in grayscale"
        )
        self.grayscale_check.toggled.connect(lambda _c: self.refresh())

        self.include_current_check = QCheckBox("Include Current Live State")
        self.include_current_check.setChecked(True)
        self.include_current_check.toggled.connect(lambda _c: self.refresh())

        ctrl_row.addWidget(self.summary_label, 1)
        ctrl_row.addWidget(self.include_current_check)
        ctrl_row.addWidget(self.grayscale_check)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setProperty("framedTray", True)
        self._grid_container = QWidget()
        self._grid_layout = QGridLayout(self._grid_container)
        self._grid_layout.setContentsMargins(4, 4, 4, 4)
        self._grid_layout.setSpacing(10)
        self.scroll.setWidget(self._grid_container)

        root.addLayout(ctrl_row)
        root.addWidget(self.scroll, 1)
        self.refresh()

    def set_document(self, document: QuiltDocument) -> None:
        self._doc = document
        self.refresh()

    def compare_cards(self) -> list[ColorwayCompareCard]:
        return list(self._cards)

    def refresh(self) -> None:
        while self._grid_layout.count() > 0:
            item = self._grid_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._cards.clear()

        grayscale = self.grayscale_check.isChecked()
        show_current = self.include_current_check.isChecked() and (
            self._doc.active_colorway_id is None or len(self._doc.colorways) < 1
        )
        entries: list[tuple[ColorwayVariation | None, bool]] = []
        if show_current or self.include_current_check.isChecked():
            entries.append((None, self._doc.active_colorway_id is None))
        for cw in self._doc.colorways:
            entries.append((cw, cw.id == self._doc.active_colorway_id))

        self.summary_label.setText(
            f"Comparing {len(entries)} view(s) ({len(self._doc.colorways)} saved colorway(s))"
        )
        cols = 2 if len(entries) > 1 else 1
        for idx, (cw, is_act) in enumerate(entries):
            card = ColorwayCompareCard(
                self._doc,
                cw,
                is_active=is_act,
                grayscale=grayscale,
                parent=self,
            )
            card.apply_requested.connect(self.apply_colorway_requested.emit)
            self._cards.append(card)
            self._grid_layout.addWidget(card, idx // cols, idx % cols)


class ColorwaysDialog(QDialog):
    """Expanded Colorways Studio: manage, generate from palettes, and compare side-by-side."""

    colorways_changed = Signal()
    palettes_changed = Signal()

    def __init__(
        self,
        document: QuiltDocument,
        *,
        library_repo: LibraryRepository | None = None,
        initial_tab: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = resolve_parent_palette(parent)
        self._doc = document
        self._repo = library_repo
        self._saved_palettes: list[ColorPalette] = (
            library_repo.list_color_palettes() if library_repo is not None else []
        )

        self.setWindowTitle(f"Colorways Studio — {document.name}")
        from gracie_blue.ui.designer_common import fit_dialog_to_screen

        fit_dialog_to_screen(self, 920, 620)
        self.setMinimumSize(780, 540)

        self.tabs = QTabWidget()

        # ------------------------------------------------------------------
        # Tab 0: Manage & Generate
        # ------------------------------------------------------------------
        manage_tab = QWidget()
        manage_root = QVBoxLayout(manage_tab)
        manage_root.setSpacing(8)

        info = QLabel(
            "Save, rename, duplicate, and A/B-toggle fabric colorways, or generate new "
            "colorways directly from saved Color Palettes without altering layout geometry."
        )
        info.setWordWrap(True)

        self.list_widget = QListWidget()
        self.list_widget.setIconSize(QSize(56, 18))
        self.list_widget.itemDoubleClicked.connect(self._on_apply_selected)
        self.list_widget.currentItemChanged.connect(lambda _c, _p: self._refresh_preview_pane())

        # Save new / rename controls (preserving public API names from M12)
        name_row = QHBoxLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. Autumn Warmth, Indigo & Snow…")
        self.save_new_btn = QPushButton("Save Current")
        self.save_new_btn.clicked.connect(self.save_new_colorway)
        self.rename_btn = QPushButton("Rename")
        self.rename_btn.clicked.connect(self.rename_selected)
        self.duplicate_btn = QPushButton("Duplicate")
        self.duplicate_btn.clicked.connect(self.duplicate_selected)
        name_row.addWidget(self.name_edit, 1)
        name_row.addWidget(self.save_new_btn)
        name_row.addWidget(self.rename_btn)
        name_row.addWidget(self.duplicate_btn)

        action_row = QHBoxLayout()
        self.apply_btn = QPushButton("Apply Selected")
        self.apply_btn.setProperty("primary", True)
        self.apply_btn.clicked.connect(self._on_apply_selected)
        self.toggle_btn = QPushButton("A/B Toggle Next")
        self.toggle_btn.clicked.connect(self.toggle_next)
        self.update_btn = QPushButton("Overwrite Selected")
        self.update_btn.clicked.connect(self.overwrite_selected)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self.delete_selected)

        action_row.addWidget(self.apply_btn)
        action_row.addWidget(self.toggle_btn)
        action_row.addWidget(self.update_btn)
        action_row.addWidget(self.delete_btn)

        # Left column holds list + actions
        left_widget = QWidget()
        left_col = QVBoxLayout(left_widget)
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.addWidget(self.list_widget, 1)
        left_col.addLayout(name_row)
        left_col.addLayout(action_row)

        # Right column holds selected colorway preview + palette generator
        right_widget = QWidget()
        right_col = QVBoxLayout(right_widget)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(8)

        preview_box = QGroupBox("Selected Colorway Preview")
        preview_layout = QVBoxLayout(preview_box)
        self.preview_thumb_label = QLabel()
        self.preview_thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_thumb_label.setMinimumSize(220, 180)
        self.preview_strip_label = QLabel()
        self.preview_strip_label.setFixedHeight(20)
        self.preview_strip_label.setScaledContents(True)
        self.save_as_palette_btn = QPushButton("Save Colorway as Reusable Palette…")
        self.save_as_palette_btn.clicked.connect(self.save_selected_as_palette)
        preview_layout.addWidget(self.preview_thumb_label, 1)
        preview_layout.addWidget(self.preview_strip_label)
        preview_layout.addWidget(self.save_as_palette_btn)

        gen_box = QGroupBox("Generate Colorway from Saved Palette")
        gen_layout = QVBoxLayout(gen_box)
        self.palette_combo = QComboBox()
        self.mapping_combo = QComboBox()
        self.mapping_combo.addItem("Value-Matched (Preserve Contrast)", "value_matched")
        self.mapping_combo.addItem("Slot / Appearance Order", "slot_order")
        self.mapping_combo.addItem("Frequency (Dominant First)", "frequency")
        gen_btns = QHBoxLayout()
        self.generate_from_palette_btn = QPushButton("Generate Colorway")
        self.generate_from_palette_btn.clicked.connect(
            lambda: self.generate_colorway_from_selected_palette(apply_immediately=False)
        )
        self.generate_and_apply_btn = QPushButton("Generate && Apply")
        self.generate_and_apply_btn.clicked.connect(
            lambda: self.generate_colorway_from_selected_palette(apply_immediately=True)
        )
        gen_btns.addWidget(self.generate_from_palette_btn)
        gen_btns.addWidget(self.generate_and_apply_btn)
        gen_layout.addWidget(self.palette_combo)
        gen_layout.addWidget(self.mapping_combo)
        gen_layout.addLayout(gen_btns)

        has_repo = self._repo is not None
        gen_box.setEnabled(has_repo and bool(self._saved_palettes))
        self.save_as_palette_btn.setEnabled(has_repo)

        right_col.addWidget(preview_box, 1)
        right_col.addWidget(gen_box)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)

        manage_root.addWidget(info)
        manage_root.addWidget(splitter, 1)

        # ------------------------------------------------------------------
        # Tab 1: Side-by-Side Compare
        # ------------------------------------------------------------------
        self.compare_widget = ColorwayComparisonWidget(self._doc, parent=self)
        self.compare_widget.apply_colorway_requested.connect(self._on_apply_colorway_id)

        self.tabs.addTab(manage_tab, "Manage && Generate")
        self.tabs.addTab(self.compare_widget, "Side-by-Side Compare")
        self.tabs.currentChanged.connect(self._on_tab_changed)

        close_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_box.rejected.connect(self.reject)
        close_box.accepted.connect(self.accept)

        root = QVBoxLayout(self)
        root.addWidget(self.tabs, 1)
        root.addWidget(close_box)

        self._populate_palette_combo()
        self.refresh()
        if 0 <= initial_tab < self.tabs.count():
            self.tabs.setCurrentIndex(initial_tab)

    def _populate_palette_combo(self) -> None:
        self.palette_combo.clear()
        for pal in self._saved_palettes:
            icon = render_palette_strip_icon(pal.entries, width=48, height=14)
            self.palette_combo.addItem(icon, f"{pal.name} ({len(pal.entries)})", pal)

    def _on_tab_changed(self, index: int) -> None:
        if index == 1:
            self.compare_widget.refresh()

    def refresh(self) -> None:
        self.list_widget.clear()
        for cw in self._doc.colorways:
            marker = "● " if cw.id == self._doc.active_colorway_id else "   "
            icon = render_palette_strip_icon(_colorway_hexes(cw), width=56, height=18)
            item = QListWidgetItem(icon, f"{marker}{cw.name} ({len(cw.fabrics)} fabrics)")
            item.setData(Qt.ItemDataRole.UserRole, cw.id)
            self.list_widget.addItem(item)
            if cw.id == self._doc.active_colorway_id:
                self.list_widget.setCurrentItem(item)
        if self.list_widget.currentItem() is None and self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
        has_any = len(self._doc.colorways) > 0
        self.apply_btn.setEnabled(has_any)
        self.toggle_btn.setEnabled(len(self._doc.colorways) >= 2)
        self.update_btn.setEnabled(has_any)
        self.rename_btn.setEnabled(has_any)
        self.duplicate_btn.setEnabled(has_any)
        self.delete_btn.setEnabled(has_any)
        self._refresh_preview_pane()
        self.compare_widget.refresh()

    def _refresh_preview_pane(self) -> None:
        cw_id = self._selected_id()
        qimg = render_colorway_thumbnail(self._doc, cw_id, max_px=240)
        self.preview_thumb_label.setPixmap(
            QPixmap.fromImage(qimg).scaled(
                220,
                180,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        if cw_id is not None:
            cw = next((c for c in self._doc.colorways if c.id == cw_id), None)
            fabrics = list(cw.fabrics.values())[:8] if cw is not None else []
        else:
            fabrics = list(self._doc.fabrics.values())[:8]
        self.preview_strip_label.setPixmap(
            render_palette_strip_pixmap(fabrics, width=220, height=20)
        )

    def _selected_id(self) -> str | None:
        item = self.list_widget.currentItem()
        if item is None:
            return None
        val = item.data(Qt.ItemDataRole.UserRole)
        return str(val) if val is not None else None

    def _on_apply_colorway_id(self, cw_id: str) -> None:
        apply_colorway(self._doc, cw_id)
        self.refresh()
        self.colorways_changed.emit()

    def save_new_colorway(self) -> str | None:
        name = self.name_edit.text().strip() or f"Colorway {len(self._doc.colorways) + 1}"
        cw = save_colorway(self._doc, name)
        self.name_edit.clear()
        self.refresh()
        self.colorways_changed.emit()
        return cw.id

    def _on_apply_selected(self) -> None:
        cw_id = self._selected_id()
        if cw_id is not None:
            self._on_apply_colorway_id(cw_id)

    def toggle_next(self) -> None:
        if cycle_next_colorway(self._doc) is not None:
            self.refresh()
            self.colorways_changed.emit()

    def overwrite_selected(self) -> None:
        cw_id = self._selected_id()
        if cw_id is None:
            return
        existing = next((c for c in self._doc.colorways if c.id == cw_id), None)
        if existing is None:
            return
        new_name = self.name_edit.text().strip() or existing.name
        save_colorway(self._doc, new_name, update_existing_id=cw_id)
        self.name_edit.clear()
        self.refresh()
        self.colorways_changed.emit()

    def rename_selected(self) -> None:
        cw_id = self._selected_id()
        if cw_id is None:
            return
        cw = next((c for c in self._doc.colorways if c.id == cw_id), None)
        if cw is None:
            return
        new_name, ok = QInputDialog.getText(
            self, "Rename Colorway", "Colorway name:", text=cw.name
        )
        if ok and new_name.strip() and new_name.strip() != cw.name:
            cw.name = new_name.strip()
            self.refresh()
            self.colorways_changed.emit()

    def duplicate_selected(self) -> str | None:
        cw_id = self._selected_id()
        if cw_id is None:
            return None
        src = next((c for c in self._doc.colorways if c.id == cw_id), None)
        if src is None:
            return None
        taken = {c.id for c in self._doc.colorways}
        idx = len(self._doc.colorways) + 1
        while f"cw_{idx}" in taken:
            idx += 1
        clone = ColorwayVariation(
            id=f"cw_{idx}",
            name=f"{src.name} Copy",
            fabrics=copy.deepcopy(src.fabrics),
            layer_fabric_state=copy.deepcopy(src.layer_fabric_state),
        )
        self._doc.colorways.append(clone)
        self.refresh()
        self.colorways_changed.emit()
        return clone.id

    def delete_selected(self) -> None:
        cw_id = self._selected_id()
        if cw_id is not None and delete_colorway(self._doc, cw_id):
            self.refresh()
            self.colorways_changed.emit()

    def generate_colorway_from_selected_palette(
        self,
        *,
        apply_immediately: bool = False,
    ) -> ColorwayVariation | None:
        if self._repo is None:
            return None
        pal = self.palette_combo.currentData()
        if not isinstance(pal, ColorPalette):
            return None
        mode: PaletteMappingMode = str(
            self.mapping_combo.currentData() or "value_matched"
        )  # type: ignore[assignment]
        fabrics = self._repo.resolve_palette_fabrics(pal)
        cw = create_colorway_from_palette(
            self._doc,
            pal,
            fabrics,
            mapping_mode=mode,
            apply_immediately=apply_immediately,
        )
        self.refresh()
        self.colorways_changed.emit()
        return cw

    def save_selected_as_palette(self, name: str | None = None) -> ColorPalette | None:
        if self._repo is None:
            return None
        cw_id = self._selected_id()
        cw = next((c for c in self._doc.colorways if c.id == cw_id), None) if cw_id else None
        if cw is not None:
            fabrics = list(cw.fabrics.values())
            default_name = f"{cw.name} Palette"
            notes = f"Captured from colorway '{cw.name}' of '{self._doc.name}'."
        else:
            fabrics = list(self._doc.fabrics.values())
            default_name = f"{self._doc.name} Palette"
            notes = f"Captured from '{self._doc.name}'."
        if not fabrics:
            return None
        pal_name = (name or "").strip() or default_name
        saved = self._repo.add_color_palette(
            build_palette_from_fabrics(pal_name, fabrics, source="quilt", notes=notes),
            unique_name=True,
        )
        self._saved_palettes = self._repo.list_color_palettes()
        self._populate_palette_combo()
        self.palettes_changed.emit()
        return saved
