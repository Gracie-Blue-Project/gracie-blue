from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry import grid_bounds_in
from gracie_blue.models import (
    Block,
    BorderFillMode,
    BorderWidths,
    CornerStyle,
    Fabric,
    FPPLayer,
    GridLayer,
    GridSpec,
    ProjectSpecCard,
    QuiltDocument,
    cutting_strip_key,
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
    PdfPageSizeName,
    compute_tile_grid,
    export_pattern_summary_pdf,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.milestone12_dialogs import WofCuttingDiagramWidget
from gracie_blue.ui.textures import average_image_hex

IMAGE_FILE_FILTER = (
    "Fabric Swatch Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff);;All Files (*)"
)

GRID_TYPE_LABELS: tuple[tuple[str, str], ...] = (
    ("Square Grid", "square"),
    ("On-Point (45°)", "on_point"),
    ("Modular / Mixed-Size Blocks", "modular"),
    ("Hexagon (EPP)", "hex"),
    ("Diamond", "diamond"),
    ("Triangle (Pyramids)", "triangle"),
    ("Double Wedding Ring", "wedding_ring"),
)


def create_new_quilt_document(
    *,
    name: str = "Untitled Quilt",
    cols: int = 4,
    rows: int = 4,
    cell_width_in: float = 12.0,
    cell_height_in: float = 12.0,
    grid_type: str = "square",
) -> QuiltDocument:
    """Create a fresh QuiltDocument with a single GridLayer of the chosen GridGeometry."""
    width_in = max(1.0, cols * cell_width_in)
    height_in = max(1.0, rows * cell_height_in)
    is_non_square = grid_type != "square"
    spec = GridSpec(
        grid_type=grid_type,
        cols=cols,
        rows=rows,
        cell_width_in=cell_width_in,
        cell_height_in=cell_height_in,
        origin_x_in=0.0,
        origin_y_in=0.0,
        clip_width_in=width_in if is_non_square else None,
        clip_height_in=height_in if is_non_square else None,
    )
    bounds = grid_bounds_in(spec)
    grid_layer = GridLayer(
        id="layer_1",
        name="Main Grid",
        grid_spec=spec,
    )
    return QuiltDocument(
        name=name.strip() or "Untitled Quilt",
        width_in=max(1.0, bounds.width),
        height_in=max(1.0, bounds.height),
        display_units="in",
        seam_allowance_in=0.25,
        layers=[grid_layer],
    )


class NewQuiltDialog(QDialog):
    """Modal dialog for configuring a new quilt project with any supported GridGeometry."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("New Quilt")
        self.setMinimumWidth(360)

        self.name_edit = QLineEdit("Untitled Quilt")

        self.grid_type_combo = QComboBox()
        for label, gtype in GRID_TYPE_LABELS:
            self.grid_type_combo.addItem(label, gtype)

        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 50)
        self.cols_spin.setValue(4)

        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 50)
        self.rows_spin.setValue(4)

        self.cell_width_spin = QDoubleSpinBox()
        self.cell_width_spin.setRange(1.0, 48.0)
        self.cell_width_spin.setDecimals(2)
        self.cell_width_spin.setSingleStep(0.5)
        self.cell_width_spin.setSuffix(" in")
        self.cell_width_spin.setValue(12.0)

        self.cell_height_spin = QDoubleSpinBox()
        self.cell_height_spin.setRange(1.0, 48.0)
        self.cell_height_spin.setDecimals(2)
        self.cell_height_spin.setSingleStep(0.5)
        self.cell_height_spin.setSuffix(" in")
        self.cell_height_spin.setValue(12.0)

        self.size_preview = QLabel()

        form = QFormLayout()
        form.addRow("Quilt Name:", self.name_edit)
        self._form = form
        form.addRow("Grid Geometry:", self.grid_type_combo)
        form.addRow("Columns:", self.cols_spin)
        form.addRow("Rows:", self.rows_spin)
        form.addRow("Cell Width:", self.cell_width_spin)
        form.addRow("Cell Height:", self.cell_height_spin)
        form.addRow("Finished Size:", self.size_preview)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.grid_type_combo.currentIndexChanged.connect(self._update_size_preview)
        for spin in (
            self.cols_spin,
            self.rows_spin,
            self.cell_width_spin,
            self.cell_height_spin,
        ):
            spin.valueChanged.connect(self._update_size_preview)
        self._update_size_preview()

    def _update_size_preview(self) -> None:
        gtype = str(self.grid_type_combo.currentData())
        uses_height = gtype in ("square", "diamond", "triangle")
        self.cell_height_spin.setEnabled(uses_height)
        h_lbl = self._form.labelForField(self.cell_height_spin)
        if h_lbl is not None:
            h_lbl.setEnabled(uses_height)
        w = self.cols_spin.value() * self.cell_width_spin.value()
        h = self.rows_spin.value() * self.cell_height_spin.value()
        self.size_preview.setText(f'{w:.1f}" × {h:.1f}"')

    def build_document(self) -> QuiltDocument:
        return create_new_quilt_document(
            name=self.name_edit.text(),
            cols=self.cols_spin.value(),
            rows=self.rows_spin.value(),
            cell_width_in=self.cell_width_spin.value(),
            cell_height_in=self.cell_height_spin.value(),
            grid_type=str(self.grid_type_combo.currentData()),
        )


class AddFabricDialog(QDialog):
    """Modal dialog for adding a solid or image-textured fabric swatch to library.db."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Fabric Swatch")
        self.setMinimumWidth(420)

        self._color_hex: str = "#5A7EA6"

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. Liberty Floral Blue")

        self.manufacturer_edit = QLineEdit()
        self.manufacturer_edit.setPlaceholderText("Optional (e.g. Robert Kaufman, Moda)")

        # Color picker row
        self.color_preview = QLabel()
        self.color_preview.setFixedSize(28, 22)
        self.color_hex_label = QLabel(self._color_hex)
        self.color_pick_btn = QPushButton("Choose Color...")
        self.color_pick_btn.clicked.connect(self._on_pick_color)
        color_row = QHBoxLayout()
        color_row.addWidget(self.color_preview)
        color_row.addWidget(self.color_hex_label)
        color_row.addStretch(1)
        color_row.addWidget(self.color_pick_btn)

        # Swatch image picker row
        self.image_path_edit = QLineEdit()
        self.image_path_edit.setPlaceholderText("Optional image file for tiled texture")
        self.browse_image_btn = QPushButton("Browse...")
        self.browse_image_btn.clicked.connect(self._on_browse_image)
        self.clear_image_btn = QPushButton("Clear")
        self.clear_image_btn.clicked.connect(lambda: self.image_path_edit.clear())
        image_row = QHBoxLayout()
        image_row.addWidget(self.image_path_edit, 1)
        image_row.addWidget(self.browse_image_btn)
        image_row.addWidget(self.clear_image_btn)

        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.25, 48.0)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setSingleStep(0.5)
        self.scale_spin.setSuffix(" in")
        self.scale_spin.setValue(4.0)

        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(10.0, 120.0)
        self.width_spin.setDecimals(1)
        self.width_spin.setSuffix(" in")
        self.width_spin.setValue(42.0)

        form = QFormLayout()
        form.addRow("Fabric Name:", self.name_edit)
        form.addRow("Manufacturer:", self.manufacturer_edit)
        form.addRow("Fallback Color:", color_row)
        form.addRow("Swatch Image:", image_row)
        form.addRow("Repeat Scale:", self.scale_spin)
        form.addRow("Fabric Width (WOF):", self.width_spin)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.name_edit.textChanged.connect(self._update_ok_state)
        self._update_color_preview()
        self._update_ok_state()

    def set_color_hex(self, color_hex: str) -> None:
        if QColor(color_hex).isValid():
            self._color_hex = QColor(color_hex).name().upper()
            self._update_color_preview()

    def _update_color_preview(self) -> None:
        self.color_preview.setStyleSheet(
            f"background-color: {self._color_hex}; border: 1px solid #3A3D40; border-radius: 3px;"
        )
        self.color_hex_label.setText(self._color_hex)

    def _update_ok_state(self) -> None:
        if self._ok_btn is not None:
            self._ok_btn.setEnabled(bool(self.name_edit.text().strip()))

    def _on_pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._color_hex), self, "Select Fabric Color")
        if chosen.isValid():
            self.set_color_hex(chosen.name())

    def _on_browse_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Select Fabric Swatch Image",
            "",
            IMAGE_FILE_FILTER,
        )
        if not selected:
            return
        self.image_path_edit.setText(selected)
        if not self.name_edit.text().strip():
            self.name_edit.setText(Path(selected).stem.replace("_", " ").replace("-", " ").title())
        sampled = average_image_hex(selected)
        if sampled is not None:
            self.set_color_hex(sampled)

    def build_fabric(self) -> Fabric:
        image_text = self.image_path_edit.text().strip() or None
        manufacturer = self.manufacturer_edit.text().strip() or None
        return Fabric(
            name=self.name_edit.text().strip(),
            manufacturer=manufacturer,
            color_hex=self._color_hex,
            image_path=image_text,
            swatch_scale_in=self.scale_spin.value(),
            width_in=self.width_spin.value(),
        )


class AddGridLayerDialog(QDialog):
    """Modal dialog for adding a custom GridLayer (Square, On-Point, Hex, Diamond, Triangle)."""

    def __init__(self, *, default_name: str = "Custom Grid", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Custom Grid Layer")
        self.setMinimumWidth(340)

        self.name_edit = QLineEdit(default_name)

        self.grid_type_combo = QComboBox()
        for label, gtype in GRID_TYPE_LABELS:
            self.grid_type_combo.addItem(label, gtype)

        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 50)
        self.cols_spin.setValue(4)

        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 50)
        self.rows_spin.setValue(4)

        self.cell_width_spin = QDoubleSpinBox()
        self.cell_width_spin.setRange(1.0, 48.0)
        self.cell_width_spin.setDecimals(2)
        self.cell_width_spin.setSuffix(" in")
        self.cell_width_spin.setValue(6.0)

        self.cell_height_spin = QDoubleSpinBox()
        self.cell_height_spin.setRange(1.0, 48.0)
        self.cell_height_spin.setDecimals(2)
        self.cell_height_spin.setSuffix(" in")
        self.cell_height_spin.setValue(6.0)

        form = QFormLayout()
        self._grid_form = form
        form.addRow("Layer Name:", self.name_edit)
        self._form = form
        form.addRow("Grid Geometry:", self.grid_type_combo)
        form.addRow("Columns:", self.cols_spin)
        form.addRow("Rows:", self.rows_spin)
        form.addRow("Cell Width:", self.cell_width_spin)
        form.addRow("Cell Height:", self.cell_height_spin)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.grid_type_combo.currentIndexChanged.connect(self._sync_height_enabled)
        self._sync_height_enabled()

    def _sync_height_enabled(self) -> None:
        gtype = str(self.grid_type_combo.currentData())
        is_modular = gtype == "modular"
        uses_height = gtype in ("square", "diamond", "triangle")
        for field, enabled in (
            (self.cols_spin, not is_modular),
            (self.rows_spin, not is_modular),
            (self.cell_width_spin, not is_modular),
            (self.cell_height_spin, uses_height and not is_modular),
        ):
            field.setEnabled(enabled)
            lbl = self._grid_form.labelForField(field)
            if lbl is not None:
                lbl.setEnabled(enabled)

    def build_name_and_spec(self) -> tuple[str, GridSpec]:
        return (
            self.name_edit.text().strip() or "Custom Grid",
            GridSpec(
                grid_type=str(self.grid_type_combo.currentData()),
                cols=self.cols_spin.value(),
                rows=self.rows_spin.value(),
                cell_width_in=self.cell_width_spin.value(),
                cell_height_in=self.cell_height_spin.value(),
            ),
        )


class AddBorderDialog(QDialog):
    """Modal dialog for adding a stackable solid or pieced BorderLayer."""

    def __init__(
        self,
        *,
        fabrics: list[Fabric],
        blocks: list[Block],
        default_name: str = "Outer Border",
        initial_primary_fabric: Fabric | None = None,
        initial_secondary_fabric: Fabric | None = None,
        stash_ids: set[int] | None = None,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Border Layer")
        self.setMinimumWidth(450)
        self._syncing_widths = False
        self._all_fabrics = list(fabrics)
        self._stash_ids = set(stash_ids or ())
        self._dark_mode = bool(dark_mode)

        self.name_edit = QLineEdit(default_name)

        self.keep_quilt_size_check = QCheckBox("Keep Quilt Size (fit border inside canvas)")
        self.keep_quilt_size_check.setChecked(True)
        self.keep_quilt_size_check.setToolTip(
            "When checked, the quilt stays at its max dimensions and inner grids reflow inside "
            "the border. Uncheck to expand the quilt dimensions outward."
        )

        self.link_widths_check = QCheckBox("Link all 4 edge widths")
        self.link_widths_check.setChecked(True)

        self.top_spin = self._make_width_spin(4.0)
        self.right_spin = self._make_width_spin(4.0)
        self.bottom_spin = self._make_width_spin(4.0)
        self.left_spin = self._make_width_spin(4.0)

        widths_row = QHBoxLayout()
        for lbl, spin in (
            ("T:", self.top_spin),
            ("R:", self.right_spin),
            ("B:", self.bottom_spin),
            ("L:", self.left_spin),
        ):
            widths_row.addWidget(QLabel(lbl))
            widths_row.addWidget(spin)

        self.corner_style_combo = QComboBox()
        self.corner_style_combo.addItem("Butt (Straight Strips)", "butt")
        self.corner_style_combo.addItem("Mitered (45° Corners)", "mitered")
        self.corner_style_combo.addItem("Cornerstone (Corner Squares)", "cornerstone")

        self.fill_mode_combo = QComboBox()
        self.fill_mode_combo.addItem("Solid Strips", "solid")
        self.fill_mode_combo.addItem("Pieced Border", "pieced")

        self.pieced_block_combo = QComboBox()
        self.pieced_block_combo.addItem("Piano Keys (Alternating Strips)", None)
        for blk in blocks:
            self.pieced_block_combo.addItem(blk.name, blk)

        self.pieced_unit_spin = QDoubleSpinBox()
        self.pieced_unit_spin.setRange(0.5, 24.0)
        self.pieced_unit_spin.setDecimals(2)
        self.pieced_unit_spin.setSingleStep(0.5)
        self.pieced_unit_spin.setSuffix(" in")
        self.pieced_unit_spin.setValue(4.0)

        self.primary_fabric_combo = QComboBox()
        self.secondary_fabric_combo = QComboBox()
        for fab in fabrics:
            icon = render_fabric_icon(fab, 16)
            self.primary_fabric_combo.addItem(icon, fab.name, fab)
            self.secondary_fabric_combo.addItem(icon, fab.name, fab)
        if len(fabrics) > 2:
            self.secondary_fabric_combo.setCurrentIndex(2)
        elif len(fabrics) > 1:
            self.secondary_fabric_combo.setCurrentIndex(1)

        if initial_primary_fabric is not None:
            self.set_primary_fabric(initial_primary_fabric)
        if initial_secondary_fabric is not None:
            self.set_secondary_fabric(initial_secondary_fabric)

        self.primary_color_btn = QPushButton("Color…")
        self.primary_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for the border edges"
        )
        self.primary_color_btn.clicked.connect(lambda: self._pick_border_color("primary"))

        self.secondary_color_btn = QPushButton("Color…")
        self.secondary_color_btn.setToolTip(
            "Choose a Sketch Color (or search all fabrics) for cornerstones or pieced accents"
        )
        self.secondary_color_btn.clicked.connect(lambda: self._pick_border_color("secondary"))

        self._primary_fabric_row = QWidget()
        p_row = QHBoxLayout(self._primary_fabric_row)
        p_row.setContentsMargins(0, 0, 0, 0)
        p_row.setSpacing(6)
        p_row.addWidget(self.primary_fabric_combo, 1)
        p_row.addWidget(self.primary_color_btn)

        self._secondary_fabric_row = QWidget()
        s_row = QHBoxLayout(self._secondary_fabric_row)
        s_row.setContentsMargins(0, 0, 0, 0)
        s_row.setSpacing(6)
        s_row.addWidget(self.secondary_fabric_combo, 1)
        s_row.addWidget(self.secondary_color_btn)

        form = QFormLayout()
        self._border_form = form
        form.addRow("Border Name:", self.name_edit)
        form.addRow("", self.keep_quilt_size_check)
        form.addRow("", self.link_widths_check)
        form.addRow("Edge Widths:", widths_row)
        form.addRow("Corner Style:", self.corner_style_combo)
        form.addRow("Fill Mode:", self.fill_mode_combo)
        form.addRow("Pieced Unit:", self.pieced_block_combo)
        form.addRow("Unit Length:", self.pieced_unit_spin)
        form.addRow("Edge Fabric / Color:", self._primary_fabric_row)
        form.addRow("Cornerstone / Alt:", self._secondary_fabric_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        for spin in (self.top_spin, self.right_spin, self.bottom_spin, self.left_spin):
            spin.valueChanged.connect(self._on_width_changed)
        self.fill_mode_combo.currentIndexChanged.connect(self._sync_mode_fields)
        self.corner_style_combo.currentIndexChanged.connect(self._sync_mode_fields)
        self._sync_mode_fields()

    @staticmethod
    def _select_or_insert_fabric(combo: QComboBox, fabric: Fabric) -> None:
        for idx in range(combo.count()):
            existing = combo.itemData(idx)
            if isinstance(existing, Fabric):
                if (
                    fabric.source_library_id is not None
                    and existing.source_library_id == fabric.source_library_id
                ) or (
                    existing.name == fabric.name
                    and existing.color_hex.upper() == fabric.color_hex.upper()
                    and existing.fabric_type == fabric.fabric_type
                ):
                    combo.setCurrentIndex(idx)
                    return
        combo.insertItem(0, render_fabric_icon(fabric, 16), fabric.name, fabric)
        combo.setCurrentIndex(0)

    def set_primary_fabric(self, fabric: Fabric) -> None:
        self._select_or_insert_fabric(self.primary_fabric_combo, fabric)

    def set_secondary_fabric(self, fabric: Fabric) -> None:
        self._select_or_insert_fabric(self.secondary_fabric_combo, fabric)

    def _pick_border_color(self, target: str) -> None:
        combo = (
            self.primary_fabric_combo if target == "primary" else self.secondary_fabric_combo
        )
        cur = combo.currentData()
        cur_fab = cur if isinstance(cur, Fabric) else None
        title = (
            "Choose Border Edge Fabric or Color"
            if target == "primary"
            else "Choose Cornerstone / Alt Fabric or Color"
        )
        dlg = FabricColorPickerDialog(
            fabrics=self._all_fabrics,
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            stash_ids=self._stash_ids,
            title=title,
            initial_tab="colors",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == FabricColorPickerDialog.DialogCode.Accepted:
            chosen = dlg.selected_fabric()
            if chosen is not None:
                self._select_or_insert_fabric(combo, chosen)

    @staticmethod
    def _make_width_spin(default: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 24.0)
        spin.setDecimals(2)
        spin.setSingleStep(0.5)
        spin.setSuffix('"')
        spin.setValue(default)
        return spin

    def _on_width_changed(self, value: float) -> None:
        if self._syncing_widths or not self.link_widths_check.isChecked():
            return
        self._syncing_widths = True
        try:
            for spin in (self.top_spin, self.right_spin, self.bottom_spin, self.left_spin):
                spin.setValue(value)
        finally:
            self._syncing_widths = False

    def _sync_mode_fields(self) -> None:
        is_pieced = self.fill_mode_combo.currentData() == "pieced"
        is_cornerstone = self.corner_style_combo.currentData() == "cornerstone"
        for field, enabled in (
            (self.pieced_block_combo, is_pieced),
            (self.pieced_unit_spin, is_pieced),
            (self._secondary_fabric_row, is_pieced or is_cornerstone),
        ):
            field.setEnabled(enabled)
            lbl = self._border_form.labelForField(field)
            if lbl is not None:
                lbl.setEnabled(enabled)

    def build_config(self) -> dict[str, object]:
        corner_style: CornerStyle = self.corner_style_combo.currentData()
        fill_mode: BorderFillMode = self.fill_mode_combo.currentData()
        return {
            "name": self.name_edit.text().strip() or "Border",
            "widths_in": BorderWidths(
                top=self.top_spin.value(),
                right=self.right_spin.value(),
                bottom=self.bottom_spin.value(),
                left=self.left_spin.value(),
            ),
            "corner_style": corner_style,
            "fill_mode": fill_mode,
            "primary_fabric": self.primary_fabric_combo.currentData(),
            "secondary_fabric": self.secondary_fabric_combo.currentData(),
            "pieced_block": self.pieced_block_combo.currentData(),
            "pieced_unit_length_in": self.pieced_unit_spin.value(),
            "auto_expand_canvas": not self.keep_quilt_size_check.isChecked(),
        }


class AddFPPSectionDialog(QDialog):
    """Dialog for creating a Foundation Paper Piecing layer/section from any Block."""

    def __init__(
        self,
        *,
        blocks: list[Block],
        default_name: str = "FPP Template",
        default_label: str = "A",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add FPP Section Layer")
        self.setMinimumWidth(360)

        self.name_edit = QLineEdit(default_name)
        self.block_combo = QComboBox()
        for blk in blocks:
            self.block_combo.addItem(f"{blk.name} ({len(blk.patches)} pcs)", blk)

        self.label_edit = QLineEdit(default_label)
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1.0, 96.0)
        self.width_spin.setDecimals(2)
        self.width_spin.setSingleStep(1.0)
        self.width_spin.setSuffix('"')
        self.width_spin.setValue(12.0)

        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(1.0, 96.0)
        self.height_spin.setDecimals(2)
        self.height_spin.setSingleStep(1.0)
        self.height_spin.setSuffix('"')
        self.height_spin.setValue(12.0)

        form = QFormLayout()
        self._grid_form = form
        form.addRow("Layer Name:", self.name_edit)
        form.addRow("Source Block:", self.block_combo)
        form.addRow("Section Label:", self.label_edit)
        form.addRow("Finished Width:", self.width_spin)
        form.addRow("Finished Height:", self.height_spin)

        hint = QLabel(
            "Pieces are auto-numbered from center outward for Foundation Paper Piecing. "
            "You can adjust sewing order in the Properties pane and export mirrored 1:1 PDFs."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #4B5563;")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(hint)
        layout.addWidget(buttons)

    def build_config(self) -> dict[str, object]:
        return {
            "name": self.name_edit.text().strip() or "FPP Template",
            "block": self.block_combo.currentData(),
            "label": self.label_edit.text().strip() or "A",
            "width_in": self.width_spin.value(),
            "height_in": self.height_spin.value(),
        }


class YardageDialog(QDialog):
    """Fabric Yardage & Cutting Estimator dialog with optional Personal Stash cross-check."""

    stash_changed = Signal()
    checklist_changed = Signal()
    spec_card_changed = Signal()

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
        self.resize(980 if library_repo is not None else 780, 520)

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
        controls.addStretch(1)

        dark_mode = getattr(parent, "current_theme", "light") == "dark"
        from gracie_blue.ui.theme import get_studio_palette

        pal = get_studio_palette("dark" if dark_mode else "light")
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
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            f"background: {pal.surface_bg}; color: {pal.text_primary}; "
            f"border: 1px solid {pal.border}; padding: 8px; border-radius: 4px;"
        )

        btn_row = QHBoxLayout()
        self.copy_button = QPushButton("Copy Text Report")
        self.copy_button.clicked.connect(self._on_copy_report)
        btn_row.addWidget(self.copy_button)

        self.export_pattern_pdf_button = QPushButton("Pattern Guide PDF…")
        self.export_pattern_pdf_button.setToolTip(
            "Export printable Pattern Summary & Visual WOF Cutting Guide PDF"
        )
        self.export_pattern_pdf_button.clicked.connect(self._on_export_pattern_pdf)
        btn_row.addWidget(self.export_pattern_pdf_button)

        self.project_spec_button = QPushButton("Project Spec Card…")
        self.project_spec_button.setToolTip(
            "Edit quilt recipient, batting, thread, dates, and assembly notes for the Pattern PDF"
        )
        self.project_spec_button.clicked.connect(self._on_edit_project_spec)
        btn_row.addWidget(self.project_spec_button)

        self.copy_shopping_button = QPushButton("Copy Shopping List")
        self.copy_shopping_button.clicked.connect(self._on_copy_shopping_list)
        self.export_shopping_button = QPushButton("Export Shopping List…")
        self.export_shopping_button.clicked.connect(self._on_export_shopping_list)
        self.deduct_stash_button = QPushButton("Deduct from Stash")
        self.deduct_stash_button.clicked.connect(self.deduct_from_stash)
        self.revert_deduction_button = QPushButton("Undo Last Deduction")
        self.revert_deduction_button.setEnabled(False)
        self.revert_deduction_button.clicked.connect(self.revert_last_deduction)

        if has_stash:
            btn_row.addWidget(self.copy_shopping_button)
            btn_row.addWidget(self.export_shopping_button)
            btn_row.addWidget(self.deduct_stash_button)
            btn_row.addWidget(self.revert_deduction_button)

        btn_row.addStretch(1)
        close_btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_btns.rejected.connect(self.reject)
        close_btns.accepted.connect(self.accept)
        btn_row.addWidget(close_btns)

        # Tabs: 1) Yardage & Stash Table, 2) Visual WOF Strip-Cutting Diagrams
        self.tabs = QTabWidget(self)
        table_tab = QWidget()
        table_layout = QVBoxLayout(table_tab)
        table_layout.setContentsMargins(0, 4, 0, 0)
        table_layout.addWidget(self.table, 1)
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

        layout = QVBoxLayout(self)
        layout.addLayout(controls)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(btn_row)

        self._populate()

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

    def _populate(self) -> None:
        r = self._report
        sr = self._stash_report
        self.meta_label.setText(
            f'Quilt: {r.quilt_width_in:.1f}" × {r.quilt_height_in:.1f}"  |  '
            f'SA: {r.seam_allowance_in:.2f}"'
        )
        self.table.setRowCount(len(r.entries))
        status_palette = {
            "sufficient": ("#DCFCE7", "#166534"),
            "short": ("#FEF3C7", "#92400E"),
            "not_owned": ("#FEE2E2", "#991B1B"),
            "unlinked": ("#F3F4F6", "#4B5563"),
        }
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
                f'<br><span style="color: #B45309;"><b>Size Advisory:</b> {joined_warns}</span>'
            )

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
            item.setForeground(QColor("#6B7280"))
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
            clipboard.setText(self._report.format_text_report())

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


class ExportPdfDialog(QDialog):
    """Configuration dialog for 1:1 Tiled Printable PDF export (Full Quilt or FPP)."""

    def __init__(
        self,
        document: QuiltDocument,
        *,
        default_fpp_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self.setWindowTitle("Export 1:1 Tiled Printable PDF")
        self.setMinimumWidth(400)

        has_fpp = any(
            isinstance(layer, FPPLayer) and len(layer.sections) > 0
            for layer in document.layers
        )

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Full Quilt Pattern (1:1 Actual Size)", False)
        self.mode_combo.addItem("FPP Paper-Piecing Templates (1:1 Actual Size)", True)
        if default_fpp_mode and has_fpp:
            self.mode_combo.setCurrentIndex(1)
        if not has_fpp:
            self.mode_combo.model().item(1).setEnabled(False)  # type: ignore[union-attr]

        self.page_size_combo = QComboBox()
        self.page_size_combo.addItem('US Letter (8.5" × 11")', "letter")
        self.page_size_combo.addItem("A4 (210mm × 297mm)", "a4")

        self.mirror_fpp_check = QCheckBox("Mirror FPP templates (standard paper piecing)")
        self.mirror_fpp_check.setChecked(True)

        self.tint_fills_check = QCheckBox("Include light fabric color tints on FPP sheets")
        self.tint_fills_check.setChecked(True)

        self.assembly_guide_check = QCheckBox(
            "Include FPP Assembly Key && Step-by-Step Joining Instructions"
        )
        self.assembly_guide_check.setChecked(True)
        self.assembly_guide_check.setToolTip(
            "Prepend an unmirrored Assembly Key diagram and row-by-row joining instructions"
        )

        self.margin_spin = QDoubleSpinBox()
        self.margin_spin.setRange(0.25, 1.5)
        self.margin_spin.setDecimals(2)
        self.margin_spin.setSingleStep(0.125)
        self.margin_spin.setSuffix('"')
        self.margin_spin.setValue(0.5)

        self.overlap_spin = QDoubleSpinBox()
        self.overlap_spin.setRange(0.0, 1.0)
        self.overlap_spin.setDecimals(2)
        self.overlap_spin.setSingleStep(0.125)
        self.overlap_spin.setSuffix('"')
        self.overlap_spin.setValue(0.25)

        self.preview_label = QLabel()
        self.preview_label.setStyleSheet("color: #1D4ED8; font-weight: bold;")

        form = QFormLayout()
        form.addRow("Export Mode:", self.mode_combo)
        form.addRow("Paper Size:", self.page_size_combo)
        form.addRow("Page Margin:", self.margin_spin)
        form.addRow("Tile Overlap:", self.overlap_spin)
        form.addRow("", self.mirror_fpp_check)
        form.addRow("", self.tint_fills_check)
        form.addRow("", self.assembly_guide_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.preview_label)
        layout.addWidget(buttons)

        self.mode_combo.currentIndexChanged.connect(self._update_preview)
        self.page_size_combo.currentIndexChanged.connect(self._update_preview)
        self.margin_spin.valueChanged.connect(self._update_preview)
        self.overlap_spin.valueChanged.connect(self._update_preview)
        self._update_preview()

    def _update_preview(self) -> None:
        is_fpp = bool(self.mode_combo.currentData())
        self.mirror_fpp_check.setEnabled(is_fpp)
        self.tint_fills_check.setEnabled(is_fpp)
        self.assembly_guide_check.setEnabled(is_fpp)
        page_size: PdfPageSizeName = self.page_size_combo.currentData()
        margin = self.margin_spin.value()
        overlap = self.overlap_spin.value()

        if is_fpp:
            total = 0
            sa = self._document.seam_allowance_in
            for layer in self._document.layers:
                if isinstance(layer, FPPLayer) and layer.visible:
                    for sec in layer.sections:
                        cols, rows, *_ = compute_tile_grid(
                            sec.width_in + 2.0 * sa,
                            sec.height_in + 2.0 * sa,
                            page_size=page_size,
                            margin_in=margin,
                            overlap_in=overlap,
                        )
                        total += cols * rows
            self.preview_label.setText(f"Estimated output: {total} FPP template page(s)")
        else:
            cols, rows, *_ = compute_tile_grid(
                self._document.width_in,
                self._document.height_in,
                page_size=page_size,
                margin_in=margin,
                overlap_in=overlap,
            )
            self.preview_label.setText(
                f"Estimated output: {cols * rows} tiled page(s) ({cols} cols × {rows} rows)"
            )

    def build_config(self) -> dict[str, object]:
        return {
            "fpp_mode": bool(self.mode_combo.currentData()),
            "page_size": self.page_size_combo.currentData(),
            "margin_in": self.margin_spin.value(),
            "overlap_in": self.overlap_spin.value(),
            "mirror_fpp": self.mirror_fpp_check.isChecked(),
            "include_color_fills": self.tint_fills_check.isChecked(),
            "include_assembly_guide": self.assembly_guide_check.isChecked(),
        }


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
