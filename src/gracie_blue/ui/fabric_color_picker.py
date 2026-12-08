"""Shared Fabrics | Colors picker and CIELAB Closest-Fabric matcher dialogs."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import (
    Fabric,
    QuiltDocument,
    is_sketch_fabric,
    make_sketch_fabric,
    normalize_hex_color,
)
from gracie_blue.operations.color_harmony import (
    SKETCH_COLOR_PALETTE,
    ClosestFabricMatch,
    cielab_distance,
    find_closest_fabrics,
    find_sketch_fabrics_in_document,
)
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import get_studio_palette


def _make_color_tile_icon(color_hex: str, size: int = 24, *, dashed: bool = False) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    col = QColor(normalize_hex_color(color_hex))
    painter.setBrush(col)
    pen = QPen(QColor("#3A3D40"), 1.2)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.drawRoundedRect(2, 2, size - 4, size - 4, 4, 4)
    painter.end()
    return QIcon(pix)


def _contrast_text_hex(bg_hex: str) -> str:
    col = QColor(normalize_hex_color(bg_hex))
    lum = 0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()
    return "#111827" if lum >= 150.0 else "#F9FAFB"


class _SmoothGridListWidget(QListWidget):
    """QListWidget with responsive mouse-wheel scrolling in IconMode."""

    def wheelEvent(self, event) -> None:  # type: ignore[override]
        if self.viewMode() == QListWidget.ViewMode.IconMode:
            sb = self.verticalScrollBar()
            if sb is not None:
                delta_y = event.angleDelta().y()
                if delta_y != 0:
                    step = max(72, int(round(abs(delta_y) / 120.0 * 84.0)))
                    sb.setValue(sb.value() - step if delta_y > 0 else sb.value() + step)
                    event.accept()
                    return
        super().wheelEvent(event)


class MatchClosestFabricsDialog(QDialog):
    """Find and pick the closest real library or stash fabrics for any target color."""

    def __init__(
        self,
        *,
        target_color_hex: str,
        target_label: str = "",
        library_fabrics: Sequence[Fabric],
        stash_ids: set[int] | None = None,
        exclude_name: str | None = None,
        accept_button_text: str = "Use Selected Fabric",
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._target_hex = normalize_hex_color(target_color_hex)
        self._target_label = target_label.strip() or f"Color {self._target_hex}"
        self._library_fabrics = [f for f in library_fabrics if not is_sketch_fabric(f)]
        self._stash_ids = set(stash_ids or ())
        self._exclude_name = exclude_name
        self._matches: list[ClosestFabricMatch] = []
        self._chosen: Fabric | None = None
        palette = get_studio_palette("dark" if dark_mode else "light")

        self.setWindowTitle("Find Closest Real Fabrics")
        self.resize(560, 500)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        # Target banner
        banner = QHBoxLayout()
        swatch = QLabel()
        swatch.setFixedSize(44, 44)
        swatch.setStyleSheet(
            f"background-color: {self._target_hex}; border: 1px solid {palette.border_strong}; "
            "border-radius: 6px;"
        )
        banner.addWidget(swatch)
        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        title_lbl = QLabel(f"Matching: <b>{self._target_label}</b> ({self._target_hex})")
        hint_lbl = QLabel(
            "Ranked by perceptual CIE L*a*b* color closeness (ΔE). "
            "Filter by brand, solids, or your personal stash."
        )
        hint_lbl.setWordWrap(True)
        hint_lbl.setStyleSheet(f"color: {palette.text_secondary}; font-size: 11px;")
        info_col.addWidget(title_lbl)
        info_col.addWidget(hint_lbl)
        banner.addLayout(info_col, 1)
        root.addLayout(banner)

        # Filters row
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.brand_combo = QComboBox()
        self.brand_combo.addItem("All Brands", "")
        brands = sorted(
            {(f.manufacturer or "").strip() for f in self._library_fabrics if f.manufacturer}
        )
        for brand in brands:
            self.brand_combo.addItem(brand, brand)
        self.brand_combo.currentIndexChanged.connect(self._refresh_matches)

        self.solids_check = QCheckBox("Solids && Blenders Only")
        self.solids_check.toggled.connect(self._refresh_matches)

        self.stash_check = QCheckBox("In My Stash Only")
        self.stash_check.setEnabled(bool(self._stash_ids))
        if not self._stash_ids:
            self.stash_check.setToolTip("Add fabrics to Personal Fabric Stash to filter by stash")
        self.stash_check.toggled.connect(self._refresh_matches)

        filter_row.addWidget(QLabel("Brand:"))
        filter_row.addWidget(self.brand_combo, 1)
        filter_row.addWidget(self.solids_check)
        filter_row.addWidget(self.stash_check)
        root.addLayout(filter_row)

        # Ranked matches list
        self.match_list = QListWidget()
        self.match_list.setIconSize(QSize(36, 36))
        self.match_list.setSpacing(2)
        self.match_list.itemDoubleClicked.connect(self._on_accept)
        root.addWidget(self.match_list, 1)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"color: {palette.text_secondary}; font-size: 11px;")
        root.addWidget(self.status_label)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = btns.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText(accept_button_text)
        self._ok_btn = ok_btn
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        self._refresh_matches()

    def _refresh_matches(self) -> None:
        brand = str(self.brand_combo.currentData() or "")
        self._matches = find_closest_fabrics(
            self._target_hex,
            self._library_fabrics,
            limit=18,
            stash_ids=self._stash_ids,
            manufacturer=brand or None,
            solids_only=self.solids_check.isChecked(),
            stash_only=self.stash_check.isChecked(),
            exclude_name=self._exclude_name,
        )
        self.match_list.clear()
        for m in self._matches:
            mfr = f" • {m.fabric.manufacturer}" if m.fabric.manufacturer else ""
            stash_tag = "  ★ In Stash" if m.in_stash else ""
            text = (
                f"{m.fabric.name}{mfr}\n"
                f"{m.similarity_pct}% match ({m.match_label}, ΔE {m.delta_e:.1f})  "
                f"•  {m.fabric.color_hex}{stash_tag}"
            )
            item = QListWidgetItem(render_fabric_icon(m.fabric, 36), text)
            item.setData(Qt.ItemDataRole.UserRole, m.fabric)
            self.match_list.addItem(item)

        if self._matches:
            self.match_list.setCurrentRow(0)
            self.status_label.setText(
                f"Showing top {len(self._matches)} closest fabrics (double-click to choose)."
            )
            if self._ok_btn is not None:
                self._ok_btn.setEnabled(True)
        else:
            self.status_label.setText(
                "No real fabrics matched these filters — try clearing Brand or Stash Only."
            )
            if self._ok_btn is not None:
                self._ok_btn.setEnabled(False)

    def _on_accept(self) -> None:
        item = self.match_list.currentItem()
        if item is None:
            return
        fab = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(fab, Fabric):
            self._chosen = fab
            self.accept()

    def selected_fabric(self) -> Fabric | None:
        return self._chosen


class QuiltSketchMatchDialog(QDialog):
    """Batch-match all Sketch Colors used on the active quilt to real library/stash fabrics."""

    def __init__(
        self,
        *,
        doc: QuiltDocument,
        library_fabrics: Sequence[Fabric],
        stash_ids: set[int] | None = None,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._doc = doc
        self._library_fabrics = [f for f in library_fabrics if not is_sketch_fabric(f)]
        self._stash_ids = set(stash_ids or ())
        self._sketch_rows = find_sketch_fabrics_in_document(doc)
        self._row_combos: list[tuple[str, QCheckBox, QComboBox]] = []
        palette = get_studio_palette("dark" if dark_mode else "light")

        self.setWindowTitle("Match Sketch Colors to Real Fabrics")
        self.resize(680, 440)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        intro = QLabel(
            "Replace ideal <b>Sketch Colors</b> used on your quilt with the closest matching "
            "real fabrics from your library or personal stash (single-step Undo)."
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        # Filters
        filter_row = QHBoxLayout()
        self.brand_combo = QComboBox()
        self.brand_combo.addItem("All Brands", "")
        for brand in sorted(
            {(f.manufacturer or "").strip() for f in self._library_fabrics if f.manufacturer}
        ):
            self.brand_combo.addItem(brand, brand)
        self.brand_combo.currentIndexChanged.connect(self._repopulate_table)

        self.solids_check = QCheckBox("Solids && Blenders Only")
        self.solids_check.toggled.connect(self._repopulate_table)

        self.stash_check = QCheckBox("In My Stash Only")
        self.stash_check.setEnabled(bool(self._stash_ids))
        self.stash_check.toggled.connect(self._repopulate_table)

        filter_row.addWidget(QLabel("Brand:"))
        filter_row.addWidget(self.brand_combo, 1)
        filter_row.addWidget(self.solids_check)
        filter_row.addWidget(self.stash_check)
        root.addLayout(filter_row)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Apply", "Sketch Color Used", "Closest Real Fabric"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 1)

        self.empty_label = QLabel(
            "This quilt has no unmatched Sketch Colors right now — all patches already use "
            "real library fabrics!"
        )
        self.empty_label.setWordWrap(True)
        self.empty_label.setStyleSheet(f"color: {palette.text_secondary}; padding: 8px;")
        self.empty_label.setVisible(not self._sketch_rows)
        self.table.setVisible(bool(self._sketch_rows))
        root.addWidget(self.empty_label)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = btns.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Swap Selected Fabrics")
            ok_btn.setEnabled(bool(self._sketch_rows))
        self._ok_btn = ok_btn
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        self._repopulate_table()

    def _repopulate_table(self) -> None:
        self._row_combos.clear()
        self.table.setRowCount(len(self._sketch_rows))
        brand = str(self.brand_combo.currentData() or "")
        any_candidate = False

        for row_idx, (fid, sketch_fab) in enumerate(self._sketch_rows):
            self.table.setRowHeight(row_idx, 38)
            chk = QCheckBox()
            chk.setChecked(True)
            chk_wrap = QWidget()
            chk_lay = QHBoxLayout(chk_wrap)
            chk_lay.setContentsMargins(8, 0, 8, 0)
            chk_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_lay.addWidget(chk)
            self.table.setCellWidget(row_idx, 0, chk_wrap)

            src_item = QTableWidgetItem(
                render_fabric_icon(sketch_fab, 24),
                f"{sketch_fab.name} ({sketch_fab.color_hex})",
            )
            src_item.setFlags(src_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row_idx, 1, src_item)

            combo = QComboBox()
            combo.setIconSize(QSize(20, 20))
            matches = find_closest_fabrics(
                sketch_fab.color_hex,
                self._library_fabrics,
                limit=6,
                stash_ids=self._stash_ids,
                manufacturer=brand or None,
                solids_only=self.solids_check.isChecked(),
                stash_only=self.stash_check.isChecked(),
            )
            for m in matches:
                stash_s = " ★" if m.in_stash else ""
                mfr_s = f" [{m.fabric.manufacturer}]" if m.fabric.manufacturer else ""
                combo.addItem(
                    render_fabric_icon(m.fabric, 20),
                    f"{m.fabric.name}{mfr_s} — {m.similarity_pct}% ({m.match_label}){stash_s}",
                    m.fabric,
                )
            if not matches:
                combo.addItem("(No matching fabrics for current filters)", None)
                chk.setChecked(False)
                chk.setEnabled(False)
            else:
                any_candidate = True
            self.table.setCellWidget(row_idx, 2, combo)
            self._row_combos.append((fid, chk, combo))

        if self._ok_btn is not None:
            self._ok_btn.setEnabled(bool(self._sketch_rows) and any_candidate)

    def chosen_replacements(self) -> dict[str, Fabric]:
        """Return ``{old_sketch_fabric_id: chosen_real_fabric}`` for checked rows."""
        out: dict[str, Fabric] = {}
        for fid, chk, combo in self._row_combos:
            if not chk.isChecked():
                continue
            fab = combo.currentData()
            if isinstance(fab, Fabric):
                out[fid] = fab
        return out


class FabricColorPickerDialog(QDialog):
    """Unified Fabrics | Colors picker shared by Block Designer and FPP Designer."""

    def __init__(
        self,
        *,
        fabrics: Sequence[Fabric],
        current_fabric: Fabric | None = None,
        current_color_hex: str | None = None,
        stash_ids: set[int] | None = None,
        title: str = "Choose Fabric or Sketch Color",
        initial_tab: str | None = None,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._all_fabrics = [f for f in fabrics if not is_sketch_fabric(f)]
        self._stash_ids = set(stash_ids or ())
        self._dark_mode = bool(dark_mode)
        self._selected_fabric: Fabric | None = current_fabric
        init_hex = (
            current_fabric.color_hex
            if current_fabric is not None
            else (current_color_hex or "#2B4C7E")
        )
        self._sketch_hex = normalize_hex_color(init_hex)
        self._sketch_name = (
            current_fabric.name
            if (current_fabric is not None and is_sketch_fabric(current_fabric))
            else ""
        )
        self._palette_ui = get_studio_palette("dark" if self._dark_mode else "light")

        self.setWindowTitle(title)
        self.resize(620, 520)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        # --- Tab 1: Library Fabrics ---
        fab_tab = QWidget()
        fab_lay = QVBoxLayout(fab_tab)
        fab_lay.setContentsMargins(4, 8, 4, 4)
        fab_lay.setSpacing(6)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search fabrics by name, brand, or color…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._refresh_fabric_list)
        search_row.addWidget(self.search_edit, 1)
        fab_lay.addLayout(search_row)

        filt_row = QHBoxLayout()
        self.brand_combo = QComboBox()
        self.brand_combo.addItem("All Brands", "")
        for brand in sorted(
            {(f.manufacturer or "").strip() for f in self._all_fabrics if f.manufacturer}
        ):
            self.brand_combo.addItem(brand, brand)
        self.brand_combo.currentIndexChanged.connect(self._refresh_fabric_list)

        self.type_combo = QComboBox()
        self.type_combo.addItem("All Types", "all")
        self.type_combo.addItem("Solids", "solid")
        self.type_combo.addItem("Prints", "print")
        self.type_combo.addItem("Batiks", "batik")
        self.type_combo.addItem("Blenders", "blender")
        self.type_combo.currentIndexChanged.connect(self._refresh_fabric_list)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Sort: Default", "default")
        self.sort_combo.addItem("Sort: Closest to Current Color", "closest")
        self.sort_combo.addItem("Sort: Name", "name")
        self.sort_combo.addItem("Sort: Hue", "hue")
        self.sort_combo.addItem("Sort: Light → Dark", "value_desc")
        self.sort_combo.currentIndexChanged.connect(self._refresh_fabric_list)

        self.stash_only_check = QCheckBox("Stash")
        self.stash_only_check.setToolTip("Show only fabrics currently in your Personal Stash")
        self.stash_only_check.setEnabled(bool(self._stash_ids))
        self.stash_only_check.toggled.connect(self._refresh_fabric_list)

        filt_row.addWidget(self.brand_combo, 1)
        filt_row.addWidget(self.type_combo, 1)
        filt_row.addWidget(self.sort_combo, 1)
        filt_row.addWidget(self.stash_only_check)
        fab_lay.addLayout(filt_row)

        self.fabric_grid = _SmoothGridListWidget()
        self.fabric_grid.setViewMode(QListWidget.ViewMode.IconMode)
        self.fabric_grid.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.fabric_grid.setMovement(QListWidget.Movement.Static)
        self.fabric_grid.setWrapping(True)
        self.fabric_grid.setUniformItemSizes(True)
        self.fabric_grid.setIconSize(QSize(48, 48))
        self.fabric_grid.setGridSize(QSize(88, 76))
        self.fabric_grid.setSpacing(4)
        self.fabric_grid.currentItemChanged.connect(self._on_fabric_item_selected)
        self.fabric_grid.itemDoubleClicked.connect(self._on_fabric_double_clicked)
        fab_lay.addWidget(self.fabric_grid, 1)

        self.fabric_count_label = QLabel("")
        self.fabric_count_label.setStyleSheet(
            f"color: {self._palette_ui.text_secondary}; font-size: 11px;"
        )
        fab_lay.addWidget(self.fabric_count_label)
        self.tabs.addTab(fab_tab, "Fabrics")

        # --- Tab 2: Sketch Colors Palette ---
        col_tab = QWidget()
        col_lay = QVBoxLayout(col_tab)
        col_lay.setContentsMargins(6, 8, 6, 4)
        col_lay.setSpacing(8)

        col_intro = QLabel(
            "Pick an ideal <b>Sketch Color</b> for rapid concept design — you can find the "
            "closest matching real library or stash fabric anytime."
        )
        col_intro.setWordWrap(True)
        col_intro.setStyleSheet(f"color: {self._palette_ui.text_secondary}; font-size: 11px;")
        col_lay.addWidget(col_intro)

        grid_box = QGridLayout()
        grid_box.setSpacing(5)
        self._swatch_buttons: list[tuple[str, str, QPushButton]] = []
        for idx, (cname, chex) in enumerate(SKETCH_COLOR_PALETTE):
            btn = QPushButton()
            btn.setFixedHeight(28)
            btn.setToolTip(f"{cname} ({chex})")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {chex}; border: 1px solid #3A3D40; "
                "border-radius: 4px; } "
                "QPushButton:hover { border: 2px solid #2563EB; }"
            )
            btn.clicked.connect(
                lambda _checked=False, h=chex, n=cname: self._set_sketch_color(h, n)
            )
            grid_box.addWidget(btn, idx // 8, idx % 8)
            self._swatch_buttons.append((cname, chex, btn))
        col_lay.addLayout(grid_box)

        # Custom color controls
        custom_row = QHBoxLayout()
        custom_row.setSpacing(6)
        self.color_preview = QLabel()
        self.color_preview.setFixedSize(46, 30)
        self.color_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.hex_edit = QLineEdit(self._sketch_hex)
        self.hex_edit.setFixedWidth(92)
        self.hex_edit.setPlaceholderText("#RRGGBB")
        self.hex_edit.editingFinished.connect(self._on_hex_edited)

        self.sketch_name_edit = QLineEdit(self._sketch_name)
        self.sketch_name_edit.setPlaceholderText("Optional label (e.g. Warm Mustard)")

        wheel_btn = QPushButton("Color Wheel…")
        wheel_btn.clicked.connect(self._on_open_color_wheel)

        match_btn = QPushButton("Find Closest Fabric…")
        match_btn.setToolTip(
            "Find the closest real library or stash fabric matching this ideal color"
        )
        match_btn.setEnabled(bool(self._all_fabrics))
        match_btn.clicked.connect(self._on_match_closest_from_sketch)

        custom_row.addWidget(self.color_preview)
        custom_row.addWidget(self.hex_edit)
        custom_row.addWidget(self.sketch_name_edit, 1)
        custom_row.addWidget(wheel_btn)
        col_lay.addLayout(custom_row)

        match_row = QHBoxLayout()
        match_row.addStretch(1)
        match_row.addWidget(match_btn)
        col_lay.addLayout(match_row)
        col_lay.addStretch(1)

        self.tabs.addTab(col_tab, "Colors (Sketch)")
        root.addWidget(self.tabs, 1)

        # Footer buttons
        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = btns.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Use Selected")
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

        self._update_sketch_preview()
        self._refresh_fabric_list()

        # Default to Colors tab if requested, if current selection is a sketch color,
        # or if no real fabrics exist.
        if initial_tab == "colors":
            self.tabs.setCurrentIndex(1)
        elif initial_tab == "fabrics":
            self.tabs.setCurrentIndex(0)
        elif not self._all_fabrics or (
            current_fabric is not None and is_sketch_fabric(current_fabric)
        ):
            self.tabs.setCurrentIndex(1)

    def _refresh_fabric_list(self) -> None:
        query = self.search_edit.text().strip().lower()
        brand = str(self.brand_combo.currentData() or "").lower()
        ftype = str(self.type_combo.currentData() or "all")
        sort_mode = str(self.sort_combo.currentData() or "default")
        stash_only = self.stash_only_check.isChecked()

        filtered: list[Fabric] = []
        for fab in self._all_fabrics:
            if brand and (fab.manufacturer or "").strip().lower() != brand:
                continue
            if ftype != "all" and fab.fabric_type != ftype:
                continue
            if stash_only and (
                fab.source_library_id is None or fab.source_library_id not in self._stash_ids
            ):
                continue
            if query:
                hay = f"{fab.name} {fab.manufacturer or ''} {fab.collection or ''} {fab.color_hex}"
                if query not in hay.lower():
                    continue
            filtered.append(fab)

        if sort_mode == "closest":
            filtered.sort(key=lambda f: cielab_distance(self._sketch_hex, f.color_hex))
        elif sort_mode == "name":
            filtered.sort(key=lambda f: f.name.lower())
        elif sort_mode == "hue":
            filtered.sort(key=lambda f: (f.color_hue or 0.0, -(f.color_value or 50.0)))
        elif sort_mode == "value_desc":
            filtered.sort(key=lambda f: -(f.color_value or 50.0))

        self.fabric_grid.blockSignals(True)
        self.fabric_grid.clear()
        sel_row = -1
        target_name = (
            self._selected_fabric.name
            if (self._selected_fabric is not None and not is_sketch_fabric(self._selected_fabric))
            else None
        )
        for idx, fab in enumerate(filtered):
            item = QListWidgetItem(render_fabric_icon(fab, 48), fab.name)
            mfr = f" ({fab.manufacturer})" if fab.manufacturer else ""
            stash_s = " • In Stash" if fab.source_library_id in self._stash_ids else ""
            item.setToolTip(f"{fab.name}{mfr} — {fab.color_hex}{stash_s}")
            item.setData(Qt.ItemDataRole.UserRole, fab)
            self.fabric_grid.addItem(item)
            if target_name is not None and fab.name == target_name:
                sel_row = idx
        self.fabric_grid.blockSignals(False)
        if sel_row >= 0:
            self.fabric_grid.setCurrentRow(sel_row)
        elif filtered:
            self.fabric_grid.setCurrentRow(0)
        self.fabric_count_label.setText(f"{len(filtered)} fabric(s) shown")

    def _on_fabric_item_selected(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        fab = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(fab, Fabric):
            self._selected_fabric = fab

    def _on_fabric_double_clicked(self, item: QListWidgetItem) -> None:
        fab = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(fab, Fabric):
            self._selected_fabric = fab
            self.tabs.setCurrentIndex(0)
            self.accept()

    def _set_sketch_color(self, color_hex: str, label: str = "") -> None:
        self._sketch_hex = normalize_hex_color(color_hex)
        if label:
            self._sketch_name = label
            self.sketch_name_edit.setText(label)
        self.hex_edit.setText(self._sketch_hex)
        self._update_sketch_preview()

    def _on_hex_edited(self) -> None:
        self._sketch_hex = normalize_hex_color(self.hex_edit.text())
        self.hex_edit.setText(self._sketch_hex)
        self._update_sketch_preview()

    def _on_open_color_wheel(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._sketch_hex), self, "Pick Sketch Color")
        if chosen.isValid():
            self._sketch_hex = normalize_hex_color(chosen.name())
            self.hex_edit.setText(self._sketch_hex)
            self._update_sketch_preview()

    def _update_sketch_preview(self) -> None:
        fg = _contrast_text_hex(self._sketch_hex)
        self.color_preview.setText(self._sketch_hex[1:])
        self.color_preview.setStyleSheet(
            f"background-color: {self._sketch_hex}; color: {fg}; "
            f"border: 1px solid {self._palette_ui.border_strong}; "
            "border-radius: 4px; font-size: 10px; font-weight: 600;"
        )

    def _on_match_closest_from_sketch(self) -> None:
        dlg = MatchClosestFabricsDialog(
            target_color_hex=self._sketch_hex,
            target_label=self.sketch_name_edit.text().strip() or f"Sketch {self._sketch_hex}",
            library_fabrics=self._all_fabrics,
            stash_ids=self._stash_ids,
            accept_button_text="Choose This Fabric",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            matched = dlg.selected_fabric()
            if matched is not None:
                self._selected_fabric = matched
                self.tabs.setCurrentIndex(0)
                self.accept()

    def _on_accept(self) -> None:
        if self.tabs.currentIndex() == 1:
            self._sketch_hex = normalize_hex_color(self.hex_edit.text())
            name = self.sketch_name_edit.text().strip() or None
            self._selected_fabric = make_sketch_fabric(self._sketch_hex, name)
            self.accept()
            return
        cur = self.fabric_grid.currentItem()
        if cur is not None:
            fab = cur.data(Qt.ItemDataRole.UserRole)
            if isinstance(fab, Fabric):
                self._selected_fabric = fab
                self.accept()
                return
        # Fallback if Fabrics tab is empty
        self._selected_fabric = make_sketch_fabric(self._sketch_hex)
        self.accept()

    def selected_fabric(self) -> Fabric | None:
        return self._selected_fabric
