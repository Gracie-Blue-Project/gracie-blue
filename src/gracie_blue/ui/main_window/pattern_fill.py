"""MainWindow mixin for shared Layout Pattern, Symmetry & Scrappy Pieced Borders."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QSpinBox,
    QVBoxLayout,
)

from gracie_blue.geometry import (
    block_from_fpp_pattern,
    create_grid_geometry,
    is_fabric_only_grid,
)
from gracie_blue.models import Block, BorderLayer, Fabric, GridLayer, RectBounds
from gracie_blue.operations.pattern_engine import (
    STRIP_FILL_MODE_LABELS,
    STRIP_FILL_MODES,
    LayoutPatternSpec,
    LayoutSymmetryMode,
    ScrappyCycleMode,
    StripFillMode,
    apply_layout_pattern_to_grid,
    apply_scrappy_to_pieced_border,
    apply_symmetry_to_cells,
    fill_strip_grid_from_palette,
)
from gracie_blue.ui.fill_dialogs import ScrappyRandomizeDialog
from gracie_blue.ui.pattern_layout_dialog import PatternLayoutDialog


class MainWindowPatternFillMixin:
    """Undoable Pattern Layout, Selection Symmetry, and Scrappy Border actions."""

    def apply_layout_pattern(
        self,
        block_a: Block,
        block_b: Block | None = None,
        block_c: Block | None = None,
        *,
        pattern_spec: LayoutPatternSpec,
        scope: Literal["auto", "quilt", "selection"] = "auto",
        scrappy_fabrics: Sequence[Fabric] | None = None,
    ) -> int:
        """Apply a multi-block sequence, symmetry mode, and optional scrappy palette."""
        layer = self.canvas.active_grid_layer()
        if layer is None or layer.locked or not layer.visible:
            return 0
        if is_fabric_only_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage(
                "Layout patterns apply to Square and On-Point block grids.", 2500
            )
            return 0

        blocks = [blk for blk in (block_a, block_b, block_c) if blk is not None]
        if not blocks:
            return 0
        block_keys = [self._ensure_document_block_key(b) for b in blocks]
        default_slots = [self._default_slot_fabrics(b) for b in blocks]

        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        all_keys = geom.all_cell_keys()

        selected = [k for k in self.canvas.selected_cells if k in set(all_keys)]
        if scope == "selection":
            target_cells = selected
        elif scope == "auto":
            target_cells = selected if selected else None
        else:
            target_cells = None

        if scope == "selection" and not target_cells:
            self.statusBar().showMessage("Select grid cells first.", 2000)
            return 0

        scrappy_keys: list[str] | None = None
        if pattern_spec.scrappy_enabled:
            pool = (
                list(scrappy_fabrics)
                if scrappy_fabrics
                else (self.palette.visible_fabrics() or self._library_repo.list_fabrics())
            )
            scrappy_keys = [self._ensure_document_fabric_key(f) for f in pool]

        placed = apply_layout_pattern_to_grid(
            self._document,
            layer,
            block_keys=block_keys,
            default_slots_per_block=default_slots,
            pattern_spec=pattern_spec,
            all_cell_keys=all_keys,
            cell_keys=target_cells,
            scrappy_fabric_keys=scrappy_keys,
        )
        if placed > 0:
            self._mark_modified_and_redraw(
                f"Pattern Layout ({pattern_spec.sequence_mode})"
            )
            self._refresh_properties_panel()
            self.statusBar().showMessage(f"Applied pattern layout to {placed} cell(s)", 2500)
        return placed

    def apply_symmetry_to_selection(self, symmetry_mode: LayoutSymmetryMode) -> int:
        """Apply Pinwheel or Mirror symmetry in-place across selected cells or active grid."""
        layer = self.canvas.active_grid_layer()
        if layer is None or layer.locked:
            return 0
        sel = [k for k in self.canvas.selected_cells if k in layer.cells] or None
        updated = apply_symmetry_to_cells(layer, symmetry_mode, cell_keys=sel)
        if updated > 0:
            self._mark_modified_and_redraw(f"Symmetry ({symmetry_mode})")
            self.statusBar().showMessage(
                f"Applied '{symmetry_mode}' symmetry to {updated} cell(s)", 2500
            )
        return updated

    def open_pattern_layout_dialog(self) -> int:
        """Open the unified Pattern Layout, Symmetry & Scrappy Studio."""
        layer = self.canvas.active_grid_layer()
        if layer is None or is_fabric_only_grid(layer.grid_spec.grid_type):
            self.statusBar().showMessage(
                "Select a Square or On-Point grid layer for Pattern Layout Studio.", 2500
            )
            return 0
        sel_block = self.palette.active_placeable_block()
        all_blocks = self._library_repo.list_blocks() + [
            block_from_fpp_pattern(pat) for pat in self._library_repo.list_fpp_patterns()
        ]
        sel_cells = list(self.canvas.selected_cells)
        has_sel = len(sel_cells) > 0
        summary = (
            f"Target: {len(sel_cells)} selected cell(s) on '{layer.name}'"
            if has_sel
            else f"Target: Active Grid '{layer.name}'"
        )
        dlg = PatternLayoutDialog(
            all_blocks,
            source_pools=self._scrappy_fabric_pools(),
            target_summary=summary,
            has_selection=has_sel,
            default_block_a_name=sel_block.name if sel_block is not None else None,
            parent=self,
        )
        if dlg.exec() != PatternLayoutDialog.DialogCode.Accepted:
            return 0
        cfg = dlg.build_config()
        blk_a = cfg["block_a"]
        blk_b = cfg["block_b"]
        blk_c = cfg["block_c"]
        spec = cfg["pattern_spec"]
        scrappy_fabs = cfg["scrappy_fabrics"]
        if isinstance(blk_a, Block) and isinstance(spec, LayoutPatternSpec):
            return self.apply_layout_pattern(
                blk_a,
                blk_b if isinstance(blk_b, Block) else None,
                blk_c if isinstance(blk_c, Block) else None,
                pattern_spec=spec,
                scope=str(cfg["scope"]),  # type: ignore[arg-type]
                scrappy_fabrics=scrappy_fabs if isinstance(scrappy_fabs, list) else None,
            )
        return 0

    def scrappy_randomize_border_layer(
        self,
        layer_id: str,
        *,
        fabrics: Sequence[Fabric] | None = None,
        seed: int | None = None,
        cycle_mode: ScrappyCycleMode = "random",
        keep_background_slot: int | None = None,
        background_fabric: Fabric | None = None,
    ) -> int:
        """Apply seeded scrappy fabrics across all units & rows of a pieced BorderLayer."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer) or layer.locked:
            return 0
        if layer.border_spec.fill_mode != "pieced":
            self.statusBar().showMessage("Switch Border Fill Mode to Pieced Border first.", 2500)
            return 0
        chosen_pool = (
            list(fabrics)
            if fabrics is not None
            else (self.palette.visible_fabrics() or self._library_repo.list_fabrics())
        )
        fabric_keys = [self._ensure_document_fabric_key(f) for f in chosen_pool]
        if not fabric_keys:
            fabric_keys = list(self._document.fabrics.keys())
        bg_key = (
            self._ensure_document_fabric_key(background_fabric)
            if background_fabric is not None
            else None
        )
        updated = apply_scrappy_to_pieced_border(
            self._document,
            layer,
            fabric_keys,
            seed=seed,
            cycle_mode=cycle_mode,
            keep_background_slot=keep_background_slot,
            background_fabric_key=bg_key,
        )
        if updated > 0:
            self._mark_modified_and_redraw(f"Scrappy Border: {layer.name}")
            self._refresh_properties_panel()
            self.statusBar().showMessage(
                f"Randomized fabrics across {updated} pieced border unit(s)", 2500
            )
        return updated

    def open_scrappy_border_dialog(self, layer_id: str | None = None) -> int:
        """Prompt Scrappy options and randomize fabrics on a pieced BorderLayer."""
        target_id = layer_id or self.canvas.active_layer_id
        if target_id is None:
            return 0
        layer = self._document.get_layer(target_id)
        if not isinstance(layer, BorderLayer) or layer.locked:
            return 0
        if layer.border_spec.fill_mode != "pieced":
            self.statusBar().showMessage("Switch Border Fill Mode to Pieced Border first.", 2500)
            return 0
        dlg = ScrappyRandomizeDialog(
            source_pools=self._scrappy_fabric_pools(),
            all_fabrics=self.palette.all_fabrics(),
            target_summary=(
                f"Target: All units & rows ({layer.border_spec.pieced_rows} row(s)) "
                f"on border '{layer.name}'"
            ),
            parent=self,
        )
        if dlg.exec() != ScrappyRandomizeDialog.DialogCode.Accepted:
            return 0
        return self.scrappy_randomize_border_layer(
            layer.id,
            fabrics=dlg.selected_fabrics(),
            seed=dlg.seed(),
            cycle_mode=dlg.cycle_mode(),
            keep_background_slot=dlg.keep_background_slot(),
            background_fabric=dlg.background_fabric(),
        )

    def fill_strip_layer_from_palette(
        self,
        fabric_keys: Sequence[str],
        *,
        mode: StripFillMode = "bargello_wave",
        seed: int | None = None,
        selection_only: bool = False,
        layer_id: str | None = None,
    ) -> int:
        """Fill a StripGrid layer using an ordered fabric palette (e.g. M32 saved palette)."""
        target_id = layer_id or self.canvas.active_layer_id
        layer = (
            self._document.get_layer(target_id)
            if target_id is not None
            else self.canvas.active_grid_layer()
        )
        if not isinstance(layer, GridLayer) or layer.grid_spec.grid_type != "strip":
            self.statusBar().showMessage("Select a Strip Quilt grid layer first.", 2500)
            return 0
        if layer.locked or not layer.visible:
            self.statusBar().showMessage("Strip grid layer is locked or hidden.", 2500)
            return 0
        valid_keys = [k for k in fabric_keys if k in self._document.fabrics]
        if not valid_keys:
            self.statusBar().showMessage("Choose at least one fabric or palette.", 2500)
            return 0
        targets = (
            list(self.canvas.selected_cells)
            if selection_only and self.canvas.selected_cells
            else None
        )
        filled = fill_strip_grid_from_palette(
            self._document,
            layer,
            valid_keys,
            mode=mode,
            seed=seed,
            cell_keys=targets,
        )
        if filled > 0:
            lbl = STRIP_FILL_MODE_LABELS.get(mode, mode)
            self._mark_modified_and_redraw(f"Fill Strip Quilt ({lbl})")
            self._refresh_properties_panel()
            self.statusBar().showMessage(
                f"Filled {filled} strip segment(s) with {lbl}", 2500
            )
        return filled

    def open_fill_strip_palette_dialog(self, layer_id: str | None = None) -> int:
        """Prompt user for a fabric pool/M32 palette & strip sequence to fill a StripGrid."""
        target_id = layer_id or self.canvas.active_layer_id
        layer = (
            self._document.get_layer(target_id)
            if target_id is not None
            else self.canvas.active_grid_layer()
        )
        if not isinstance(layer, GridLayer) or layer.grid_spec.grid_type != "strip":
            self.statusBar().showMessage("Select a Strip Quilt grid layer first.", 2500)
            return 0
        if layer.locked or not layer.visible:
            self.statusBar().showMessage("Strip grid layer is locked or hidden.", 2500)
            return 0

        pools = self._scrappy_fabric_pools()
        if not pools:
            self.statusBar().showMessage("Add fabrics or save a Color Palette first.", 2500)
            return 0

        dlg = QDialog(self)
        dlg.setWindowTitle("Fill Strip Quilt from Palette")
        dlg.setMinimumWidth(360)
        form = QFormLayout()

        pool_combo = QComboBox()
        for key, (label, fabs) in pools.items():
            if fabs:
                pool_combo.addItem(f"{label} ({len(fabs)} fabrics)", key)
        if pool_combo.count() == 0:
            self.statusBar().showMessage("No non-empty fabric pools available.", 2500)
            return 0

        mode_combo = QComboBox()
        for m in STRIP_FILL_MODES:
            mode_combo.addItem(STRIP_FILL_MODE_LABELS[m], m)

        seed_spin = QSpinBox()
        seed_spin.setRange(0, 999999)
        seed_spin.setValue(42)

        sel_check = QCheckBox("Selected strip segments only")
        has_sel = len(self.canvas.selected_cells) > 0
        sel_check.setEnabled(has_sel)
        sel_check.setChecked(has_sel)

        form.addRow("Palette / Pool:", pool_combo)
        form.addRow("Strip Sequence:", mode_combo)
        form.addRow("Random Seed:", seed_spin)
        form.addRow("", sel_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)

        lay = QVBoxLayout(dlg)
        lay.addLayout(form)
        lay.addWidget(buttons)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return 0

        chosen_key = str(pool_combo.currentData())
        _, chosen_fabs = pools[chosen_key]
        fab_keys = [self._ensure_document_fabric_key(f) for f in chosen_fabs]
        chosen_mode: StripFillMode = str(
            mode_combo.currentData() or "bargello_wave"
        )  # type: ignore[assignment]
        return self.fill_strip_layer_from_palette(
            fab_keys,
            mode=chosen_mode,
            seed=seed_spin.value(),
            selection_only=sel_check.isChecked(),
            layer_id=layer.id,
        )
