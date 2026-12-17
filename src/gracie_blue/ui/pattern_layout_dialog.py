from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QRectF, QSize
from PySide6.QtGui import QBrush, QColor, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry import map_patch_to_cell
from gracie_blue.models import Block, Fabric
from gracie_blue.operations.pattern_engine import (
    LAYOUT_SEQUENCE_LABELS,
    LAYOUT_SEQUENCE_MODES,
    LAYOUT_SYMMETRY_LABELS,
    LAYOUT_SYMMETRY_MODES,
    SCRAPPY_CYCLE_LABELS,
    SCRAPPY_CYCLE_MODES,
    LayoutPatternSpec,
    LayoutSequenceMode,
    LayoutSymmetryMode,
    ScrappyCycleMode,
    choose_scrappy_slot_fabrics,
    compute_pattern_transform,
    sequence_block_index,
)
from gracie_blue.ui.icons import render_block_icon
from gracie_blue.ui.theme import resolve_parent_palette

_PREVIEW_SLOT_COLORS: tuple[str, ...] = ("#2B5B9E", "#F7F7F4", "#C88A2B", "#7A9A7E")


class PatternPreviewWidget(QWidget):
    """Live 4x4 miniature quilt preview showing sequence, symmetry, and scrappy colors."""

    def __init__(self, *, cols: int = 4, rows: int = 4, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = resolve_parent_palette(parent)
        self._cols = max(2, int(cols))
        self._rows = max(2, int(rows))
        self._blocks: list[Block] = []
        self._spec = LayoutPatternSpec()
        self._scrappy_hexes: list[str] = []
        self.setMinimumSize(QSize(210, 210))

    def set_state(
        self,
        *,
        blocks: list[Block],
        pattern_spec: LayoutPatternSpec,
        scrappy_fabrics: list[Fabric] | None = None,
    ) -> None:
        self._blocks = list(blocks)
        self._spec = pattern_spec
        self._scrappy_hexes = [f.color_hex for f in (scrappy_fabrics or ())]
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            side = min(self.width(), self.height()) - 16.0
            if side <= 20.0:
                return
            ox = (self.width() - side) * 0.5
            oy = (self.height() - side) * 0.5
            painter.fillRect(self.rect(), QColor(self._palette.window_bg))

            cw = side / float(self._cols)
            ch = side / float(self._rows)
            spec = self._spec
            rng = random.Random(spec.scrappy_seed)
            scrappy_pool = list(self._scrappy_hexes)
            n_blks = max(1, len(self._blocks))

            for r in range(self._rows):
                for c in range(self._cols):
                    b_idx = sequence_block_index(
                        c, r, mode=spec.sequence_mode, num_blocks=n_blks
                    )
                    base_rot = spec.rotations[b_idx] if b_idx < len(spec.rotations) else 0
                    base_fh = spec.flips_h[b_idx] if b_idx < len(spec.flips_h) else False
                    base_fv = spec.flips_v[b_idx] if b_idx < len(spec.flips_v) else False
                    rot, fh, fv = compute_pattern_transform(
                        c,
                        r,
                        symmetry_mode=spec.symmetry_mode,
                        base_rotation_deg=base_rot,
                        base_flip_h=base_fh,
                        base_flip_v=base_fv,
                        cols=self._cols,
                        rows=self._rows,
                    )
                    x0 = ox + c * cw
                    y0 = oy + r * ch
                    cell_poly = [
                        (x0, y0),
                        (x0 + cw, y0),
                        (x0 + cw, y0 + ch),
                        (x0, y0 + ch),
                    ]
                    if not self._blocks:
                        painter.fillRect(QRectF(x0, y0, cw, ch), QColor("#CBD5E1"))
                        continue

                    blk = self._blocks[min(b_idx, len(self._blocks) - 1)]
                    slots = sorted({p.color_slot for p in blk.patches})
                    slot_colors: dict[int, str] = {}
                    if spec.scrappy_enabled and scrappy_pool and slots:
                        chosen = choose_scrappy_slot_fabrics(
                            slots,
                            scrappy_pool,
                            rng=rng,
                            cycle_mode=spec.scrappy_cycle_mode,
                            col=c,
                            row=r,
                            keep_background_slot=spec.keep_background_slot,
                            background_fabric_key=_PREVIEW_SLOT_COLORS[1],
                        )
                        slot_colors.update(chosen)

                    for patch in blk.patches:
                        pts = map_patch_to_cell(
                            patch.points,
                            cell_poly,
                            rotation_deg=rot,
                            flip_h=fh,
                            flip_v=fv,
                            geometry_family=blk.geometry_family,
                        )
                        if len(pts) < 3:
                            continue
                        default_hx = _PREVIEW_SLOT_COLORS[
                            (patch.color_slot - 1) % len(_PREVIEW_SLOT_COLORS)
                        ]
                        hx = slot_colors.get(patch.color_slot, default_hx)
                        painter.setBrush(QBrush(QColor(hx)))
                        painter.setPen(QPen(QColor("#1F2937"), 0.7))
                        painter.drawPolygon(QPolygonF([QPointF(px, py) for px, py in pts]))
        finally:
            painter.end()


class PatternLayoutDialog(QDialog):
    """Unified Studio for Grid/Selection sequences, symmetry modes, and seeded Scrappy fills."""

    def __init__(
        self,
        blocks: list[Block],
        *,
        source_pools: dict[str, tuple[str, list[Fabric]]],
        target_summary: str,
        has_selection: bool = False,
        default_block_a_name: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = resolve_parent_palette(parent)
        self._blocks = list(blocks)
        self._source_pools = source_pools
        self.setWindowTitle("Layout Pattern, Symmetry & Scrappy Studio")
        self.setMinimumSize(760, 520)

        header = QLabel(f"<b>{target_summary}</b>")

        # Pattern Controls (Left Column)
        left_col = QVBoxLayout()
        pattern_box = QGroupBox("Sequence & Symmetry")
        p_form = QFormLayout(pattern_box)

        self.scope_combo = QComboBox()
        if has_selection:
            self.scope_combo.addItem("Selected Cells Only", "selection")
            self.scope_combo.addItem("Whole Active Grid", "quilt")
        else:
            self.scope_combo.addItem("Whole Active Grid", "quilt")
        p_form.addRow("Target Scope:", self.scope_combo)

        self.sequence_combo = QComboBox()
        for seq_key in LAYOUT_SEQUENCE_MODES:
            self.sequence_combo.addItem(LAYOUT_SEQUENCE_LABELS[seq_key], seq_key)
        c_idx = self.sequence_combo.findData("checkerboard")
        self.sequence_combo.setCurrentIndex(c_idx if c_idx >= 0 else 0)
        p_form.addRow("Sequence:", self.sequence_combo)

        self.symmetry_combo = QComboBox()
        for sym_key in LAYOUT_SYMMETRY_MODES:
            self.symmetry_combo.addItem(LAYOUT_SYMMETRY_LABELS[sym_key], sym_key)
        p_form.addRow("Symmetry:", self.symmetry_combo)

        self.only_empty_check = QCheckBox("Only fill empty cells (preserve existing blocks)")
        p_form.addRow("", self.only_empty_check)
        left_col.addWidget(pattern_box)

        # Block Slots A / B / C
        blocks_box = QGroupBox("Pattern Blocks (A / B / C)")
        b_form = QFormLayout(blocks_box)
        self._block_rows: list[tuple[QComboBox, QComboBox, QCheckBox, QCheckBox, QWidget]] = []
        for _idx, slot_lbl in enumerate(("Block A:", "Block B:", "Block C:")):
            row_w = QWidget()
            row_l = QHBoxLayout(row_w)
            row_l.setContentsMargins(0, 0, 0, 0)
            row_l.setSpacing(4)
            b_combo = QComboBox()
            for blk in self._blocks:
                b_combo.addItem(render_block_icon(blk, 18), blk.name, blk)
            r_combo = QComboBox()
            for deg in (0, 90, 180, 270):
                r_combo.addItem(f"{deg}°", deg)
            fh_chk = QCheckBox("Flip H")
            fv_chk = QCheckBox("Flip V")
            row_l.addWidget(b_combo, 1)
            row_l.addWidget(r_combo)
            row_l.addWidget(fh_chk)
            row_l.addWidget(fv_chk)
            b_form.addRow(slot_lbl, row_w)
            self._block_rows.append((b_combo, r_combo, fh_chk, fv_chk, row_w))

        self.block_a_combo, self.rot_a_combo, self.flip_h_a_check, self.flip_v_a_check, _ = (
            self._block_rows[0]
        )
        self.block_b_combo, self.rot_b_combo, self.flip_h_b_check, self.flip_v_b_check, _ = (
            self._block_rows[1]
        )
        self.block_c_combo, self.rot_c_combo, self.flip_h_c_check, self.flip_v_c_check, _ = (
            self._block_rows[2]
        )
        if default_block_a_name is not None:
            idx_a = self.block_a_combo.findText(default_block_a_name)
            if idx_a >= 0:
                self.block_a_combo.setCurrentIndex(idx_a)
        if self.block_b_combo.count() > 1:
            self.block_b_combo.setCurrentIndex(1)
        if self.block_c_combo.count() > 2:
            self.block_c_combo.setCurrentIndex(2)
        left_col.addWidget(blocks_box)

        # Scrappy Options
        scrappy_box = QGroupBox("Palette-Powered Scrappy Coloring")
        s_form = QFormLayout(scrappy_box)
        self.scrappy_check = QCheckBox("Vary fabric colors per block using pool / saved palette")
        s_form.addRow("", self.scrappy_check)

        self.scrappy_pool_combo = QComboBox()
        for key, (label, fabs) in source_pools.items():
            self.scrappy_pool_combo.addItem(f"{label} ({len(fabs)} fabric(s))", key)
        s_form.addRow("Fabric Pool:", self.scrappy_pool_combo)

        self.scrappy_cycle_combo = QComboBox()
        for cmode in SCRAPPY_CYCLE_MODES:
            self.scrappy_cycle_combo.addItem(SCRAPPY_CYCLE_LABELS[cmode], cmode)
        s_form.addRow("Color Cycling:", self.scrappy_cycle_combo)

        seed_row = QHBoxLayout()
        seed_row.setContentsMargins(0, 0, 0, 0)
        self.scrappy_seed_spin = QSpinBox()
        self.scrappy_seed_spin.setRange(0, 99999)
        self.scrappy_seed_spin.setSpecialValueText("Auto (Random)")
        self.scrappy_seed_spin.setValue(42)
        self.shuffle_seed_btn = QPushButton("Shuffle Seed")
        self.shuffle_seed_btn.setProperty("compact", True)
        self.shuffle_seed_btn.clicked.connect(
            lambda: self.scrappy_seed_spin.setValue(random.randint(1, 99999))
        )
        seed_row.addWidget(self.scrappy_seed_spin, 1)
        seed_row.addWidget(self.shuffle_seed_btn)
        s_form.addRow("Pattern Seed:", seed_row)

        self.keep_bg_check = QCheckBox("Keep Slot 2 Background Consistent")
        self.keep_bg_check.setChecked(True)
        s_form.addRow("", self.keep_bg_check)
        left_col.addWidget(scrappy_box)

        # Live Preview Column
        preview_box = QGroupBox("Live 4×4 Pattern Preview")
        prev_layout = QVBoxLayout(preview_box)
        self.preview_widget = PatternPreviewWidget(parent=self)
        prev_layout.addWidget(self.preview_widget, 1)

        body = QHBoxLayout()
        body.addLayout(left_col, 3)
        body.addWidget(preview_box, 2)

        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = btn_box.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn is not None:
            ok_btn.setText("Apply Pattern")
            ok_btn.setProperty("role", "primary")
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)

        root = QVBoxLayout(self)
        root.addWidget(header)
        root.addLayout(body, 1)
        root.addWidget(btn_box)

        for sig in (
            self.sequence_combo.currentIndexChanged,
            self.symmetry_combo.currentIndexChanged,
            self.scrappy_pool_combo.currentIndexChanged,
            self.scrappy_cycle_combo.currentIndexChanged,
            self.scrappy_seed_spin.valueChanged,
        ):
            sig.connect(self._sync_and_preview)
        for chk in (self.scrappy_check.toggled, self.keep_bg_check.toggled):
            chk.connect(self._sync_and_preview)
        for bc, rc, fhc, fvc, _ in self._block_rows:
            bc.currentIndexChanged.connect(self._sync_and_preview)
            rc.currentIndexChanged.connect(self._sync_and_preview)
            fhc.toggled.connect(self._sync_and_preview)
            fvc.toggled.connect(self._sync_and_preview)

        self._sync_and_preview()

    def selected_scrappy_fabrics(self) -> list[Fabric]:
        key = str(self.scrappy_pool_combo.currentData() or "")
        entry = self._source_pools.get(key)
        return list(entry[1]) if entry is not None else []

    def _sync_and_preview(self) -> None:
        seq: LayoutSequenceMode = self.sequence_combo.currentData()
        needs_b = seq not in ("uniform",)
        needs_c = seq in ("abc", "diagonal", "brick")
        for idx, (_bc, _rc, _fh, _fv, row_w) in enumerate(self._block_rows):
            if idx == 1:
                row_w.setEnabled(needs_b)
            elif idx == 2:
                row_w.setEnabled(needs_c)

        scrappy_on = self.scrappy_check.isChecked()
        for w in (
            self.scrappy_pool_combo,
            self.scrappy_cycle_combo,
            self.scrappy_seed_spin,
            self.shuffle_seed_btn,
            self.keep_bg_check,
        ):
            w.setEnabled(scrappy_on)

        cfg = self.build_config()
        blocks = [
            b
            for b in (cfg["block_a"], cfg["block_b"], cfg["block_c"])
            if isinstance(b, Block)
        ]
        spec = cfg["pattern_spec"]
        assert isinstance(spec, LayoutPatternSpec)
        self.preview_widget.set_state(
            blocks=blocks,
            pattern_spec=spec,
            scrappy_fabrics=self.selected_scrappy_fabrics(),
        )

    def build_config(self) -> dict[str, object]:
        seq: LayoutSequenceMode = self.sequence_combo.currentData()
        sym: LayoutSymmetryMode = self.symmetry_combo.currentData()
        cycle: ScrappyCycleMode = self.scrappy_cycle_combo.currentData()
        raw_seed = self.scrappy_seed_spin.value()
        spec = LayoutPatternSpec(
            sequence_mode=seq,
            symmetry_mode=sym,
            rotations=(
                int(self.rot_a_combo.currentData() or 0),
                int(self.rot_b_combo.currentData() or 0),
                int(self.rot_c_combo.currentData() or 0),
            ),
            flips_h=(
                self.flip_h_a_check.isChecked(),
                self.flip_h_b_check.isChecked(),
                self.flip_h_c_check.isChecked(),
            ),
            flips_v=(
                self.flip_v_a_check.isChecked(),
                self.flip_v_b_check.isChecked(),
                self.flip_v_c_check.isChecked(),
            ),
            only_empty=self.only_empty_check.isChecked(),
            scrappy_enabled=self.scrappy_check.isChecked(),
            scrappy_cycle_mode=cycle,
            scrappy_seed=raw_seed if raw_seed > 0 else None,
            keep_background_slot=2 if self.keep_bg_check.isChecked() else None,
        )
        return {
            "scope": str(self.scope_combo.currentData() or "quilt"),
            "block_a": self.block_a_combo.currentData(),
            "block_b": self.block_b_combo.currentData(),
            "block_c": self.block_c_combo.currentData(),
            "pattern_spec": spec,
            "scrappy_fabrics": self.selected_scrappy_fabrics(),
        }
