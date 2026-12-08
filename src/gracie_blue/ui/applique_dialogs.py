"""Dialogs & helpers for Text/Monogram Appliqué and 1:1 Appliqué Template PDF export."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry import polygon_signed_area
from gracie_blue.models import Fabric, Point
from gracie_blue.storage.export import AppliqueTemplateMode, PdfPageSizeName
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog
from gracie_blue.ui.icons import render_fabric_icon
from gracie_blue.ui.theme import get_studio_palette


@dataclass(frozen=True)
class TextAppliqueShape:
    """Single closed vector polygon extracted from rendered typography in quilt inches."""

    name: str
    local_points: list[Point]  # centered around (0, 0) in inches
    offset_x_in: float  # center offset relative to overall text block center
    offset_y_in: float


def text_to_applique_shapes(
    text: str,
    *,
    font_family: str = "Sans Serif",
    height_in: float = 4.0,
    bold: bool = True,
    italic: bool = False,
) -> list[TextAppliqueShape]:
    """Convert text or a monogram into simple non-self-intersecting appliqué polygons.

    Uses ``QPainterPath.toFillPolygons()`` so characters with interior holes (such as
    ``O``, ``A``, ``B``, ``R``) decompose cleanly into solid renderable polygons without
    self-intersection artifacts across canvas, SVG, and PDF exports.
    """
    cleaned = text.strip()
    if not cleaned:
        return []

    font = QFont(font_family)
    font.setPointSizeF(72.0)
    font.setBold(bold)
    font.setItalic(italic)

    metrics = QFontMetricsF(font)

    # Extract each character independently so holes stay local to their own letter
    # (never bridging between adjacent letters) and each letter can be recolored separately.
    full_path = QPainterPath()
    full_path.addText(0.0, 0.0, font, cleaned)
    bounds = full_path.boundingRect()
    if bounds.height() <= 1e-6 or bounds.width() <= 1e-6:
        return []

    scale = max(0.5, float(height_in)) / bounds.height()
    cx_all = bounds.center().x()
    cy_all = bounds.center().y()

    results: list[TextAppliqueShape] = []
    for idx, ch in enumerate(cleaned):
        if ch.isspace():
            continue
        x_cursor = metrics.horizontalAdvance(cleaned[:idx])
        ch_path = QPainterPath()
        ch_path.addText(x_cursor, 0.0, font, ch)
        raw_polys = ch_path.toFillPolygons()
        sub_idx = 0
        for qpoly in raw_polys:
            pts: list[Point] = []
            for i in range(qpoly.count()):
                pt = qpoly.at(i)
                x_in = (pt.x() - cx_all) * scale
                y_in = (pt.y() - cy_all) * scale
                if not pts or abs(x_in - pts[-1][0]) > 1e-4 or abs(y_in - pts[-1][1]) > 1e-4:
                    pts.append((x_in, y_in))
            if (
                len(pts) > 1
                and abs(pts[0][0] - pts[-1][0]) <= 1e-4
                and abs(pts[0][1] - pts[-1][1]) <= 1e-4
            ):
                pts.pop()
            if len(pts) < 3 or abs(polygon_signed_area(pts)) < 1e-4:
                continue
            if polygon_signed_area(pts) < 0:
                pts.reverse()
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            pcx = (min(xs) + max(xs)) * 0.5
            pcy = (min(ys) + max(ys)) * 0.5
            local = [(x - pcx, y - pcy) for x, y in pts]
            sub_idx += 1
            label = f'Letter "{ch}"' if len(raw_polys) == 1 else f'Letter "{ch}" ({sub_idx})'
            results.append(
                TextAppliqueShape(
                    name=label,
                    local_points=local,
                    offset_x_in=pcx,
                    offset_y_in=pcy,
                )
            )
    return results


class _TextPreviewCanvas(QWidget):
    """Live fabric-colored preview of text/monogram appliqué polygons."""

    def __init__(self, *, dark_mode: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._shapes: list[TextAppliqueShape] = []
        self._color_hex: str = "#2B4C7E"
        self._dark_mode = dark_mode
        self.setMinimumHeight(110)

    def set_preview(self, shapes: list[TextAppliqueShape], color_hex: str) -> None:
        self._shapes = shapes
        self._color_hex = color_hex
        self.update()

    def paintEvent(self, _event: object) -> None:
        pal = get_studio_palette("dark" if self._dark_mode else "light")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(pal.canvas_surround))
        painter.setPen(QPen(QColor(pal.border), 1.0))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        if not self._shapes:
            painter.setPen(QColor(pal.text_secondary))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Type text to preview")
            painter.end()
            return

        all_pts = [
            (s.offset_x_in + x, s.offset_y_in + y)
            for s in self._shapes
            for x, y in s.local_points
        ]
        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        w = max(0.1, max_x - min_x)
        h = max(0.1, max_y - min_y)

        pad = 14.0
        scale = min((self.width() - 2 * pad) / w, (self.height() - 2 * pad) / h)
        ox = self.width() * 0.5 - (min_x + max_x) * 0.5 * scale
        oy = self.height() * 0.5 - (min_y + max_y) * 0.5 * scale

        col = QColor(self._color_hex)
        painter.setBrush(QBrush(col if col.isValid() else QColor("#2B4C7E")))
        painter.setPen(QPen(QColor("#111827"), 1.0))
        for shape in self._shapes:
            poly = QPolygonF(
                [
                    QPointF(
                        ox + (shape.offset_x_in + x) * scale,
                        oy + (shape.offset_y_in + y) * scale,
                    )
                    for x, y in shape.local_points
                ]
            )
            painter.drawPolygon(poly)
        painter.end()


class AddTextAppliqueDialog(QDialog):
    """Dialog to create fabric-filled Text / Monogram appliqué shapes."""

    def __init__(
        self,
        *,
        fabrics: list[Fabric],
        initial_fabric: Fabric | None = None,
        stash_ids: set[int] | None = None,
        dark_mode: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Text / Monogram Appliqué")
        self.setMinimumWidth(460)
        self._all_fabrics = list(fabrics)
        self._stash_ids = set(stash_ids or ())
        self._dark_mode = bool(dark_mode)

        self.text_edit = QLineEdit("QUILT")
        self.text_edit.setPlaceholderText("Enter name, initials, or phrase…")

        self.font_combo = QFontComboBox()
        self.bold_check = QCheckBox("Bold")
        self.bold_check.setChecked(True)
        self.italic_check = QCheckBox("Italic")

        self.height_spin = QDoubleSpinBox()
        self.height_spin.setRange(0.75, 36.0)
        self.height_spin.setDecimals(2)
        self.height_spin.setSingleStep(0.5)
        self.height_spin.setSuffix(" in")
        self.height_spin.setValue(4.0)

        self.fabric_combo = QComboBox()
        for fab in fabrics:
            self.fabric_combo.addItem(render_fabric_icon(fab, 16), fab.name, fab)
        if initial_fabric is not None:
            self.set_selected_fabric(initial_fabric)

        self.color_btn = QPushButton("Color…")
        self.color_btn.setToolTip("Choose a Sketch Color (or search all fabrics)")
        self.color_btn.clicked.connect(self._pick_color)

        fab_row_w = QWidget()
        fab_row = QHBoxLayout(fab_row_w)
        fab_row.setContentsMargins(0, 0, 0, 0)
        fab_row.setSpacing(6)
        fab_row.addWidget(self.fabric_combo, 1)
        fab_row.addWidget(self.color_btn)

        style_row = QHBoxLayout()
        style_row.addWidget(self.bold_check)
        style_row.addWidget(self.italic_check)
        style_row.addStretch(1)

        self.preview_canvas = _TextPreviewCanvas(dark_mode=self._dark_mode)

        form = QFormLayout()
        form.addRow("Text / Monogram:", self.text_edit)
        form.addRow("Font:", self.font_combo)
        form.addRow("Style:", style_row)
        form.addRow("Letter Height:", self.height_spin)
        form.addRow("Fabric / Color:", fab_row_w)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Add to Quilt")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.preview_canvas)
        layout.addWidget(buttons)

        self.text_edit.textChanged.connect(self._update_preview)
        self.font_combo.currentFontChanged.connect(lambda _f: self._update_preview())
        self.bold_check.toggled.connect(lambda _c: self._update_preview())
        self.italic_check.toggled.connect(lambda _c: self._update_preview())
        self.height_spin.valueChanged.connect(lambda _v: self._update_preview())
        self.fabric_combo.currentIndexChanged.connect(lambda _i: self._update_preview())
        self._update_preview()

    def set_selected_fabric(self, fabric: Fabric) -> None:
        for idx in range(self.fabric_combo.count()):
            existing = self.fabric_combo.itemData(idx)
            if isinstance(existing, Fabric) and (
                (
                    fabric.source_library_id is not None
                    and existing.source_library_id == fabric.source_library_id
                )
                or (
                    existing.name == fabric.name
                    and existing.color_hex.upper() == fabric.color_hex.upper()
                    and existing.fabric_type == fabric.fabric_type
                )
            ):
                self.fabric_combo.setCurrentIndex(idx)
                return
        self.fabric_combo.insertItem(0, render_fabric_icon(fabric, 16), fabric.name, fabric)
        self.fabric_combo.setCurrentIndex(0)

    def _pick_color(self) -> None:
        cur = self.fabric_combo.currentData()
        cur_fab = cur if isinstance(cur, Fabric) else None
        dlg = FabricColorPickerDialog(
            fabrics=self._all_fabrics,
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else None,
            stash_ids=self._stash_ids,
            title="Choose Text Appliqué Fabric or Color",
            initial_tab="colors",
            dark_mode=self._dark_mode,
            parent=self,
        )
        if dlg.exec() == FabricColorPickerDialog.DialogCode.Accepted:
            chosen = dlg.selected_fabric()
            if chosen is not None:
                self.set_selected_fabric(chosen)
                self._update_preview()

    def _update_preview(self) -> None:
        shapes = text_to_applique_shapes(
            self.text_edit.text(),
            font_family=self.font_combo.currentFont().family(),
            height_in=self.height_spin.value(),
            bold=self.bold_check.isChecked(),
            italic=self.italic_check.isChecked(),
        )
        fab = self.fabric_combo.currentData()
        color_hex = fab.color_hex if isinstance(fab, Fabric) else "#2B4C7E"
        self.preview_canvas.set_preview(shapes, color_hex)

    def build_config(self) -> dict[str, object]:
        return {
            "text": self.text_edit.text().strip(),
            "font_family": self.font_combo.currentFont().family(),
            "height_in": self.height_spin.value(),
            "bold": self.bold_check.isChecked(),
            "italic": self.italic_check.isChecked(),
            "fabric": self.fabric_combo.currentData(),
        }


class ExportAppliquePdfDialog(QDialog):
    """Configure 1:1 Appliqué Template PDF export (Fusible Mirrored vs Needle-Turn)."""

    def __init__(
        self,
        *,
        piece_count: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export 1:1 Appliqué Templates (PDF)")
        self.setMinimumWidth(440)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem('Raw-Edge Fusible (Mirrored, 0" allowance)', "fusible")
        self.mode_combo.addItem("Needle-Turn (Right-side-up + turn-under cut line)", "needle_turn")

        self.turn_under_spin = QDoubleSpinBox()
        self.turn_under_spin.setRange(0.0625, 0.5)
        self.turn_under_spin.setDecimals(4)
        self.turn_under_spin.setSingleStep(0.0625)
        self.turn_under_spin.setSuffix(" in")
        self.turn_under_spin.setValue(0.1875)
        self.turn_under_spin.setToolTip(
            'Standard needle-turn allowance is 3/16" (0.1875") or 1/4" (0.25")'
        )

        self.page_size_combo = QComboBox()
        self.page_size_combo.addItem('US Letter (8.5" × 11")', "letter")
        self.page_size_combo.addItem("A4 (210 × 297 mm)", "a4")

        self.placement_key_check = QCheckBox(
            f"Include Page 1 Placement & Layering Key ({piece_count} piece(s))"
        )
        self.placement_key_check.setChecked(True)

        self.color_fills_check = QCheckBox("Include soft fabric color tints on templates")
        self.color_fills_check.setChecked(True)

        self.mode_hint = QLabel("")
        self.mode_hint.setWordWrap(True)

        form = QFormLayout()
        self._form = form
        form.addRow("Appliqué Method:", self.mode_combo)
        form.addRow("Turn-Under Allowance:", self.turn_under_spin)
        form.addRow("Paper Size:", self.page_size_combo)
        form.addRow("", self.placement_key_check)
        form.addRow("", self.color_fills_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Export PDF…")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.mode_hint)
        layout.addWidget(buttons)

        self.mode_combo.currentIndexChanged.connect(self._sync_mode)
        self._sync_mode()

    def _sync_mode(self) -> None:
        is_needle = self.mode_combo.currentData() == "needle_turn"
        self.turn_under_spin.setEnabled(is_needle)
        lbl = self._form.labelForField(self.turn_under_spin)
        if lbl is not None:
            lbl.setEnabled(is_needle)
        if is_needle:
            self.mode_hint.setText(
                "Templates print right-side-up with a solid finished fold line and a dashed "
                "outer cut line. Oversized shapes automatically tile across multiple 1:1 sheets."
            )
        else:
            self.mode_hint.setText(
                "Templates are automatically mirrored horizontally with zero seam allowance — "
                "trace directly onto the paper backing of fusible web (Steam-A-Seam, HeatnBond)."
            )

    def build_config(self) -> dict[str, object]:
        mode: AppliqueTemplateMode = self.mode_combo.currentData()
        page_size: PdfPageSizeName = self.page_size_combo.currentData()
        return {
            "mode": mode,
            "turn_under_in": self.turn_under_spin.value(),
            "page_size": page_size,
            "include_placement_key": self.placement_key_check.isChecked(),
            "include_color_fills": self.color_fills_check.isChecked(),
        }
