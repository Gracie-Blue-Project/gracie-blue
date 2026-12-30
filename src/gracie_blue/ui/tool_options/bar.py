from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QStackedWidget,
    QWidget,
)

from gracie_blue.geometry import AppliqueShapeKind
from gracie_blue.models import Block, DisplayUnits, Fabric, FPPPattern
from gracie_blue.operations import QuiltBlockVariant, RecolorScope
from gracie_blue.operations.units import format_length
from gracie_blue.ui.canvas import CanvasMeasurement, CanvasTool
from gracie_blue.ui.icons import (
    render_block_icon,
    render_fabric_icon,
    render_fpp_pattern_icon,
    render_ui_icon,
)
from gracie_blue.ui.theme import ThemeName, get_studio_palette
from gracie_blue.ui.tool_options.common import (
    TOOL_TITLES,
    FreeformDrawMode,
    RotateClickAction,
)
from gracie_blue.ui.tool_options.pages import ToolOptionsPagesMixin


class _ActivePageStackedWidget(QStackedWidget):
    """QStackedWidget whose sizeHint tracks only the currently active tool page."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.currentChanged.connect(lambda _idx: self.updateGeometry())

    def sizeHint(self) -> QSize:
        cur = self.currentWidget()
        return cur.sizeHint() if cur is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        cur = self.currentWidget()
        return cur.minimumSizeHint() if cur is not None else super().minimumSizeHint()


class ToolOptionsBar(ToolOptionsPagesMixin, QWidget):
    """Context-sensitive options strip displaying controls relevant to the active tool."""

    block_selected_by_name = Signal(str)
    fpp_selected_by_name = Signal(str)
    fabric_selected_by_name = Signal(str)
    place_slot_pick_requested = Signal(int)  # color_slot (1..N)
    place_cycle_slots_requested = Signal()
    place_variant_selected = Signal(object)  # dict[int, Fabric]
    recolor_scope_selected = Signal(object)  # RecolorScope
    fill_empty_cells_requested = Signal()
    clear_layer_cells_requested = Signal()
    save_selection_requested = Signal()
    copy_selection_requested = Signal()
    paste_selection_requested = Signal()
    scrappy_randomize_requested = Signal()
    clear_selection_requested = Signal()
    delete_freeform_requested = Signal()
    edit_freeform_nodes_toggled = Signal(bool)
    duplicate_freeform_requested = Signal()
    flip_freeform_requested = Signal(str)  # "h" | "v"
    reorder_freeform_requested = Signal(str)  # "forward" | "backward"
    center_freeform_requested = Signal()
    freeform_mode_changed = Signal(object)  # FreeformDrawMode
    freeform_smooth_curve_changed = Signal(bool)
    import_svg_applique_requested = Signal()
    add_text_applique_requested = Signal()
    modular_snap_changed = Signal(bool, float)  # snap_blocks_together, snap_increment_in
    modular_fill_requested = Signal(str)  # quilt_uniform|quilt_brick|quilt_alt_rotate|row|col|opt
    align_items_requested = Signal(str)  # AlignMode | "distribute_h" | "distribute_v"
    fussy_cut_mode_toggled = Signal(bool)
    fit_view_requested = Signal()
    clear_measurement_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._syncing: bool = False
        self._active_tool: CanvasTool = CanvasTool.PLACE_BLOCK
        self._fabric_grid_mode: bool = False
        self._modular_grid_mode: bool = False
        self._active_grid_type: str = "square"
        self._active_place_slot_count: int = 0
        self._active_place_variant_count: int = 0
        self._active_fpp_suggested_size: tuple[float, float] | None = None
        self._fpp_fit_cell_mode: bool = False
        self._tool_pages: dict[CanvasTool, int] = {}
        self._dark_mode: bool = False

        root = QHBoxLayout(self)
        root.setContentsMargins(6, 2, 6, 2)
        root.setSpacing(8)

        self.tool_badge = QLabel("Place Block")
        self.tool_badge.setToolTip("Active tool — switch tools from the left toolbar or shortcuts")
        self._apply_badge_style()
        root.addWidget(self.tool_badge)

        self.stack = _ActivePageStackedWidget(self)
        root.addWidget(self.stack, 1)

        self._build_place_page()
        self._build_rotate_page()
        self._build_recolor_page()
        self._build_clear_page()
        self._build_select_page()
        self._build_freeform_page()
        self._build_eyedropper_page()
        self._build_pan_page()
        self._build_measure_page()
        self._refresh_icons()

        self.set_active_tool(CanvasTool.PLACE_BLOCK)

    @staticmethod
    def _make_icon_button(tooltip: str) -> QPushButton:
        btn = QPushButton("")
        btn.setProperty("iconOnly", True)
        btn.setToolTip(tooltip)
        btn.setIconSize(QSize(16, 16))
        btn.setFixedSize(28, 26)
        return btn

    def set_theme(self, theme: ThemeName) -> None:
        """Refresh badge styling and vector icons for Light or Dark Studio theme."""
        self._dark_mode = theme == "dark"
        self._apply_badge_style()
        self._refresh_icons()

    def _apply_badge_style(self) -> None:
        pal = get_studio_palette("dark" if self._dark_mode else "light")
        badge_bg = "#323742" if self._dark_mode else "#E2E8F0"
        self.tool_badge.setStyleSheet(
            f"font-weight: 600; padding: 3px 8px; border-radius: 4px; "
            f"background-color: {badge_bg}; color: {pal.text_primary}; "
            f"border: 1px solid {pal.border};"
        )

    def _refresh_icons(self) -> None:
        dm = self._dark_mode
        self.place_cycle_slots_button.setIcon(render_ui_icon("rotate_cw", size=14, dark_mode=dm))
        self.scrappy_randomize_button.setIcon(render_ui_icon("randomize", size=16, dark_mode=dm))
        self.clear_all_cells_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self.save_selection_button.setIcon(render_ui_icon("save_block", size=16, dark_mode=dm))
        self.copy_selection_button.setIcon(render_ui_icon("copy", size=16, dark_mode=dm))
        self.paste_selection_button.setIcon(render_ui_icon("paste", size=16, dark_mode=dm))
        self.clear_selection_button.setIcon(render_ui_icon("clear", size=16, dark_mode=dm))
        self.delete_freeform_button.setIcon(render_ui_icon("trash", size=16, dark_mode=dm))
        self.duplicate_freeform_button.setIcon(render_ui_icon("copy", size=16, dark_mode=dm))
        self.flip_h_freeform_button.setIcon(render_ui_icon("flip_h", size=16, dark_mode=dm))
        self.flip_v_freeform_button.setIcon(render_ui_icon("flip_v", size=16, dark_mode=dm))
        self.forward_freeform_button.setIcon(render_ui_icon("arrow_up", size=16, dark_mode=dm))
        self.backward_freeform_button.setIcon(render_ui_icon("arrow_down", size=16, dark_mode=dm))

    def set_measurement(
        self,
        measurement: CanvasMeasurement | None,
        units: DisplayUnits = "in",
    ) -> None:
        if measurement is None:
            self.measure_readout_label.setText(
                "Drag between any two points to measure (hold Shift for 45° snap)"
            )
            self.measure_clear_button.setEnabled(False)
            return
        dist = format_length(measurement.distance_in, units)
        dx = format_length(measurement.dx_in, units)
        dy = format_length(measurement.dy_in, units)
        self.measure_readout_label.setText(
            f"Distance: {dist}   |   ΔX: {dx}   ΔY: {dy}   |   Angle: {measurement.angle_deg:.1f}°"
        )
        self.measure_clear_button.setEnabled(True)

    def _sync_freeform_controls(self) -> None:
        mode = self.freeform_draw_mode()
        self.freeform_shape_combo.setEnabled(mode == FreeformDrawMode.STAMP_APPLIQUE)
        self.freeform_smooth_curve_check.setEnabled(mode == FreeformDrawMode.DRAW_POLYGON)
        self.freeform_size_spin.setEnabled(mode != FreeformDrawMode.DRAW_POLYGON)
        self.freeform_rotation_spin.setEnabled(mode != FreeformDrawMode.DRAW_POLYGON)

    def freeform_smooth_curve_enabled(self) -> bool:
        return self.freeform_smooth_curve_check.isChecked()

    def _on_freeform_mode_changed(self) -> None:
        self._sync_freeform_controls()
        self.freeform_mode_changed.emit(self.freeform_draw_mode())

    def freeform_draw_mode(self) -> FreeformDrawMode:
        data = self.freeform_mode_combo.currentData()
        if isinstance(data, FreeformDrawMode):
            return data
        if isinstance(data, str):
            try:
                return FreeformDrawMode(data)
            except ValueError:
                pass
        return FreeformDrawMode.STAMP_APPLIQUE

    def freeform_applique_shape(self) -> AppliqueShapeKind:
        data = self.freeform_shape_combo.currentData()
        if isinstance(data, AppliqueShapeKind):
            return data
        if isinstance(data, str):
            try:
                return AppliqueShapeKind(data)
            except ValueError:
                pass
        return AppliqueShapeKind.STAR

    def freeform_size_in(self) -> float:
        return self.freeform_size_spin.value()

    def freeform_rotation_deg(self) -> float:
        return self.freeform_rotation_spin.value()

    # ------------------------------------------------------------------
    # Public state sync API
    # ------------------------------------------------------------------

    @property
    def fabric_grid_mode(self) -> bool:
        return self._fabric_grid_mode

    @property
    def modular_grid_mode(self) -> bool:
        return self._modular_grid_mode

    def _refresh_tool_badge(self) -> None:
        if self._active_tool == CanvasTool.PLACE_BLOCK and self._fabric_grid_mode:
            self.tool_badge.setText("Paint Fabric")
        else:
            self.tool_badge.setText(TOOL_TITLES[self._active_tool])

    def set_fabric_grid_mode(
        self,
        enabled: bool,
        grid_type: str = "square",
        *,
        modular_snap_together: bool = True,
        modular_snap_increment_in: float = 1.0,
    ) -> None:
        """Switch Place options between square-block, modular mixed-size, and fabric-paint modes."""
        self._fabric_grid_mode = enabled
        self._modular_grid_mode = (not enabled) and (grid_type == "modular")
        self._active_grid_type = grid_type

        for widget in (
            self.place_block_label,
            self.place_block_combo,
            self.place_rot_label,
            self.place_rotation_combo,
            self.place_flip_h_check,
            self.place_flip_v_check,
        ):
            widget.setVisible(not enabled)
        self.place_symmetry_check.setVisible((not enabled) and (not self._modular_grid_mode))
        self._sync_place_coloring_visibility()
        self._sync_fpp_size_controls_visibility()

        for mw in (
            self.modular_size_label,
            self.modular_preset_combo,
            self.modular_width_spin,
            self.modular_x_label,
            self.modular_height_spin,
            self.modular_snap_check,
            self.modular_inc_label,
            self.modular_inc_combo,
            self.modular_fill_button,
        ):
            mw.setVisible(self._modular_grid_mode)

        if self._modular_grid_mode:
            self._syncing = True
            try:
                self.modular_snap_check.setChecked(modular_snap_together)
                self.modular_inc_combo.setEnabled(modular_snap_together)
                idx = self.modular_inc_combo.findData(modular_snap_increment_in)
                if idx >= 0:
                    self.modular_inc_combo.setCurrentIndex(idx)
            finally:
                self._syncing = False

        self.fill_empty_button.setVisible(not self._modular_grid_mode)
        self.place_fabric_label.setVisible(enabled)
        self.place_fabric_combo.setVisible(enabled)
        self.place_fabric_tip.setVisible(enabled)

        if enabled and grid_type == "wedding_ring":
            self.fill_empty_button.setText("Auto-Color Rings")
            self.fill_empty_button.setToolTip(
                "Auto-fill empty Double Wedding Ring centers, melons, cornerstones, and arcs"
            )
        elif enabled and grid_type == "clamshell":
            self.fill_empty_button.setText("Fill Alternate Rows")
            self.fill_empty_button.setToolTip(
                "Fill empty Clamshell rows with contrasting alternating fabrics"
            )
        elif enabled and grid_type in ("apple_core", "tumbler"):
            self.fill_empty_button.setText("Fill Alternating")
            self.fill_empty_button.setToolTip(
                "Fill empty interlocking cells with alternating contrasting fabrics"
            )
        elif enabled:
            self.fill_empty_button.setText("Fill Empty Cells")
            self.fill_empty_button.setToolTip(
                "Paint every empty cell on the active grid layer with the selected fabric"
            )
        else:
            self.fill_empty_button.setText("Fill Empty Cells")
            self.fill_empty_button.setToolTip(
                "Place the selected block into every empty cell on the active grid layer"
            )

        block_scope_btn = self.scope_buttons.get(RecolorScope.BLOCK)
        if block_scope_btn is not None:
            if grid_type == "wedding_ring":
                block_scope_btn.setText("Region")
                block_scope_btn.setToolTip(
                    "Recolor Scope: Region (2) — all centers, cornerstones, melons, or arcs"
                )
            else:
                block_scope_btn.setText("Block")
                block_scope_btn.setToolTip("Recolor Scope: Block (2)")

        self._refresh_tool_badge()

    def set_place_block_coloring(
        self,
        block: Block | None,
        slot_fabrics: dict[int, Fabric],
        variants: list[QuiltBlockVariant],
    ) -> None:
        """Update Place Block slot chips, overflow menu, Cycle button, and Quilt Variants."""
        all_slots = block.color_slots() if block is not None else []
        inline_limit = len(self.place_slot_buttons)
        inline_slots = all_slots[:inline_limit]
        overflow_slots = all_slots[inline_limit:]
        self._active_place_slot_count = len(all_slots)
        self._active_place_variant_count = len(variants)
        specs = block.slot_specs if block is not None else {}

        for idx, sbtn in enumerate(self.place_slot_buttons):
            if idx < len(inline_slots):
                slot_num = inline_slots[idx]
                sbtn.setProperty("colorSlot", slot_num)
                spec = specs.get(slot_num)
                role_prefix = f"{spec.label} — " if (spec is not None and spec.label) else ""
                fab = slot_fabrics.get(slot_num)
                if fab is not None:
                    sbtn.setIcon(render_fabric_icon(fab, 18))
                    sbtn.setToolTip(
                        f"Slot {slot_num}: {role_prefix}{fab.name} ({fab.color_hex}) — click to "
                        "pick any Library Fabric or Sketch Color"
                    )
                else:
                    sbtn.setToolTip(
                        f"Slot {slot_num}: {role_prefix}click to pick fabric or sketch color"
                    )
            else:
                sbtn.setProperty("colorSlot", None)

        if overflow_slots:
            menu = QMenu(self.place_more_slots_button)
            for slot_num in overflow_slots:
                spec = specs.get(slot_num)
                role_lbl = spec.label if (spec is not None and spec.label) else ""
                fab = slot_fabrics.get(slot_num)
                fab_lbl = fab.name if fab is not None else "Unassigned"
                title = (
                    f"Slot {slot_num} · {role_lbl}: {fab_lbl}"
                    if role_lbl
                    else f"Slot {slot_num}: {fab_lbl}"
                ).replace("&", "&&")
                act = menu.addAction(title)
                if fab is not None:
                    act.setIcon(render_fabric_icon(fab, 16))
                act.triggered.connect(
                    lambda _c=False, s=slot_num: self.place_slot_pick_requested.emit(s)
                )
            self.place_more_slots_button.setText(f"+{len(overflow_slots)} ▾")
            self.place_more_slots_button.setMenu(menu)
        else:
            self.place_more_slots_button.setMenu(None)

        self._syncing = True
        try:
            self.place_variants_combo.clear()
            if block is not None and variants:
                self.place_variants_combo.addItem(f"Quilt Variants ({len(variants)})", None)
                active_sig = tuple(
                    (s, slot_fabrics[s].name, slot_fabrics[s].color_hex.upper())
                    for s in all_slots
                    if s in slot_fabrics
                )
                matched_idx = 0
                for v_idx, variant in enumerate(variants, start=1):
                    ico = render_block_icon(block, 20, slot_fabrics=variant.slot_fabrics)
                    self.place_variants_combo.addItem(ico, variant.label, variant.slot_fabrics)
                    v_sig = tuple(
                        (s, variant.slot_fabrics[s].name, variant.slot_fabrics[s].color_hex.upper())
                        for s in all_slots
                        if s in variant.slot_fabrics
                    )
                    if v_sig == active_sig and matched_idx == 0:
                        matched_idx = v_idx
                self.place_variants_combo.setCurrentIndex(matched_idx)
        finally:
            self._syncing = False
        self._sync_place_coloring_visibility()

    def _sync_place_coloring_visibility(self) -> None:
        show_block_colors = (not self._fabric_grid_mode) and self._active_place_slot_count > 0
        inline_limit = len(self.place_slot_buttons)
        self.place_colors_label.setVisible(show_block_colors)
        for idx, sbtn in enumerate(self.place_slot_buttons):
            sbtn.setVisible(show_block_colors and idx < self._active_place_slot_count)
        self.place_more_slots_button.setVisible(
            show_block_colors and self._active_place_slot_count > inline_limit
        )
        self.place_cycle_slots_button.setVisible(
            show_block_colors and self._active_place_slot_count >= 2
        )
        self.place_variants_combo.setVisible(
            show_block_colors and self._active_place_variant_count > 0
        )

    def _on_place_slot_button_clicked(self, button: QPushButton) -> None:
        slot = button.property("colorSlot")
        if isinstance(slot, int):
            self.place_slot_pick_requested.emit(slot)

    def _on_place_variant_combo_changed(self, _index: int) -> None:
        if self._syncing:
            return
        data = self.place_variants_combo.currentData()
        if isinstance(data, dict) and data:
            self.place_variant_selected.emit(dict(data))

    def set_active_tool(self, tool: CanvasTool) -> None:
        self._active_tool = tool
        self._refresh_tool_badge()
        page_idx = self._tool_pages.get(tool, 0)
        self.stack.setCurrentIndex(page_idx)

    def current_tool_page_index(self) -> int:
        return self.stack.currentIndex()

    def fussy_cut_mode_enabled(self) -> bool:
        return self.fussy_cut_mode_check.isChecked()

    def set_fussy_cut_mode(self, enabled: bool) -> None:
        self.fussy_cut_mode_check.setChecked(bool(enabled))

    def set_recolor_scope(self, scope: RecolorScope) -> None:
        btn = self.scope_buttons.get(scope)
        if btn is not None:
            btn.setChecked(True)

    def set_assets(
        self,
        blocks: list[Block],
        fabrics: list[Fabric],
        *,
        fpp_patterns: list[FPPPattern] | None = None,
        selected_block_name: str | None = None,
        selected_fabric_name: str | None = None,
        selected_fpp_name: str | None = None,
    ) -> None:
        self._syncing = True
        try:
            self.place_block_combo.clear()
            for block in blocks:
                self.place_block_combo.addItem(render_block_icon(block, 20), block.name, block.name)
            for pat in fpp_patterns or ():
                self.place_block_combo.addItem(
                    render_fpp_pattern_icon(pat, 20),
                    f"{pat.name} [FPP]",
                    f"fpp::{pat.name}",
                )
            if selected_fpp_name is not None:
                idx = self.place_block_combo.findData(f"fpp::{selected_fpp_name}")
                if idx >= 0:
                    self.place_block_combo.setCurrentIndex(idx)
            elif selected_block_name is not None:
                idx = self.place_block_combo.findData(selected_block_name)
                if idx >= 0:
                    self.place_block_combo.setCurrentIndex(idx)

            self.recolor_fabric_combo.clear()
            self.place_fabric_combo.clear()
            # Cap dropdown population for instant refresh on 5,000+ fabric libraries
            capped_fabrics = list(fabrics[:100])
            if selected_fabric_name is not None and not any(
                f.name == selected_fabric_name for f in capped_fabrics
            ):
                match = next((f for f in fabrics if f.name == selected_fabric_name), None)
                if match is not None:
                    capped_fabrics.insert(0, match)
            for fabric in capped_fabrics:
                icon = render_fabric_icon(fabric, 18)
                self.recolor_fabric_combo.addItem(icon, fabric.name, fabric.name)
                self.place_fabric_combo.addItem(icon, fabric.name, fabric.name)
            if selected_fabric_name is not None:
                idx = self.recolor_fabric_combo.findData(selected_fabric_name)
                if idx >= 0:
                    self.recolor_fabric_combo.setCurrentIndex(idx)
                    self.place_fabric_combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def set_selected_block_name(self, name: str) -> None:
        self._syncing = True
        try:
            idx = self.place_block_combo.findData(name)
            if idx >= 0:
                self.place_block_combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def set_selected_fpp_name(self, name: str) -> None:
        self._syncing = True
        try:
            idx = self.place_block_combo.findData(f"fpp::{name}")
            if idx >= 0:
                self.place_block_combo.setCurrentIndex(idx)
        finally:
            self._syncing = False

    def set_selected_fabric_name(self, name: str) -> None:
        self._syncing = True
        try:
            idx = self.recolor_fabric_combo.findData(name)
            if idx >= 0:
                self.recolor_fabric_combo.setCurrentIndex(idx)
            p_idx = self.place_fabric_combo.findData(name)
            if p_idx >= 0:
                self.place_fabric_combo.setCurrentIndex(p_idx)
        finally:
            self._syncing = False

    def set_selection_count(self, count: int) -> None:
        self._selected_freeform_name = None
        suffix = "cell" if count == 1 else "cells"
        self.selection_count_label.setText(f"{count} {suffix} selected")
        self.save_selection_button.setVisible(True)
        self.save_selection_button.setEnabled(count > 0)
        self.copy_selection_button.setVisible(True)
        self.copy_selection_button.setEnabled(count > 0)
        self.paste_selection_button.setVisible(True)
        for btn in (
            self.edit_freeform_nodes_button,
            self.duplicate_freeform_button,
            self.flip_h_freeform_button,
            self.flip_v_freeform_button,
            self.forward_freeform_button,
            self.backward_freeform_button,
            self.center_freeform_button,
            self.fill_row_selection_button,
            self.fill_col_selection_button,
            self.align_items_button,
            self.delete_freeform_button,
        ):
            btn.setVisible(False)
        self.set_freeform_node_edit_checked(False)
        self.clear_selection_button.setEnabled(count > 0)

    def set_clipboard_available(self, available: bool) -> None:
        self.paste_selection_button.setEnabled(available)

    def _on_edit_nodes_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self._refresh_selected_freeform_prompt(checked)
        self.edit_freeform_nodes_toggled.emit(checked)

    def _refresh_selected_freeform_prompt(self, node_edit: bool) -> None:
        name = self._selected_freeform_name
        if not name:
            return
        if node_edit:
            self.selection_count_label.setText(
                f"Edit Points: {name} (drag points • dbl-click edge to add • right-click to delete)"
            )
        else:
            self.selection_count_label.setText(f"Selected: {name}")

    def set_freeform_node_edit_checked(self, checked: bool) -> None:
        self._syncing = True
        try:
            self.edit_freeform_nodes_button.setChecked(bool(checked))
        finally:
            self._syncing = False
        self._refresh_selected_freeform_prompt(bool(checked))

    def set_selected_freeform_label(
        self,
        label: str | None,
        *,
        item_kind: str = "",
        is_freeform_layer: bool = False,
        is_modular_layer: bool = False,
        count: int = 1,
    ) -> None:
        if label:
            self._selected_freeform_name = label
            self._refresh_selected_freeform_prompt(self.edit_freeform_nodes_button.isChecked())
            self.save_selection_button.setVisible(False)
            self.copy_selection_button.setVisible(is_freeform_layer or is_modular_layer)
            self.copy_selection_button.setEnabled(is_freeform_layer or is_modular_layer)
            self.paste_selection_button.setVisible(is_freeform_layer or is_modular_layer)
            can_node_edit = is_freeform_layer and item_kind == "polygon" and count == 1
            self.edit_freeform_nodes_button.setVisible(can_node_edit)
            if not can_node_edit:
                self.set_freeform_node_edit_checked(False)
            self.duplicate_freeform_button.setVisible(is_freeform_layer or is_modular_layer)
            for btn in (
                self.flip_h_freeform_button,
                self.flip_v_freeform_button,
                self.forward_freeform_button,
                self.backward_freeform_button,
            ):
                btn.setVisible(is_freeform_layer and count == 1)
            self.center_freeform_button.setVisible(is_freeform_layer and count == 1)
            self.fill_row_selection_button.setVisible(is_modular_layer and count == 1)
            self.fill_col_selection_button.setVisible(is_modular_layer and count == 1)
            self.align_items_button.setVisible(
                (is_freeform_layer or is_modular_layer) and count >= 1
            )
            self.align_items_button.setText("Align" if count >= 2 else "Align ▾")
            self.delete_freeform_button.setVisible(True)
            self.clear_selection_button.setEnabled(True)
        else:
            self.set_selection_count(0)

    def symmetry_paint_enabled(self) -> bool:
        return self.place_symmetry_check.isChecked()

    def eyedropper_samples_block(self) -> bool:
        return self.eyedropper_sample_block_check.isChecked()

    def placement_rotation_deg(self) -> int:
        return int(self.place_rotation_combo.currentData() or 0)

    def placement_flip_h(self) -> bool:
        return self.place_flip_h_check.isChecked()

    def placement_flip_v(self) -> bool:
        return self.place_flip_v_check.isChecked()

    def rotate_click_action(self) -> RotateClickAction:
        data = self.rotate_action_combo.currentData()
        if isinstance(data, RotateClickAction):
            return data
        if isinstance(data, str):
            try:
                return RotateClickAction(data)
            except ValueError:
                pass
        return RotateClickAction.ROTATE_CW

    # ------------------------------------------------------------------
    # Internal slots
    # ------------------------------------------------------------------

    def _on_place_block_combo_changed(self) -> None:
        if self._syncing:
            return
        name = self.place_block_combo.currentData()
        if isinstance(name, str):
            if name.startswith("fpp::"):
                self.fpp_selected_by_name.emit(name[5:])
            else:
                self.block_selected_by_name.emit(name)

    def _on_place_fabric_combo_changed(self) -> None:
        if self._syncing:
            return
        name = self.place_fabric_combo.currentData()
        if isinstance(name, str):
            self.fabric_selected_by_name.emit(name)

    def _on_recolor_fabric_changed(self) -> None:
        if self._syncing:
            return
        name = self.recolor_fabric_combo.currentData()
        if isinstance(name, str):
            self.fabric_selected_by_name.emit(name)

    def modular_block_size_in(self) -> tuple[float, float]:
        return (self.modular_width_spin.value(), self.modular_height_spin.value())

    def modular_snap_enabled(self) -> bool:
        return self.modular_snap_check.isChecked()

    def modular_snap_increment_in(self) -> float:
        data = self.modular_inc_combo.currentData()
        return float(data) if isinstance(data, (int, float)) else 1.0

    def _sync_fpp_size_controls_visibility(self) -> None:
        has_fpp = self._active_fpp_suggested_size is not None and (not self._fabric_grid_mode)
        self.place_fpp_use_suggested_check.setVisible(has_fpp)
        show_fixed_overrides = has_fpp and (not self._modular_grid_mode)
        for widget in (
            self.place_fpp_w_spin,
            self.place_fpp_x_label,
            self.place_fpp_h_spin,
            self.place_fpp_fit_cell_btn,
        ):
            widget.setVisible(show_fixed_overrides)

    def set_active_fpp_suggested_size(
        self,
        size_in: tuple[float, float] | None,
        *,
        reset_to_suggested: bool = True,
    ) -> None:
        """Show/sync FPP suggested dimensions and override controls for Place Block."""
        self._active_fpp_suggested_size = (
            (max(1.0, float(size_in[0])), max(1.0, float(size_in[1])))
            if size_in is not None
            else None
        )
        if self._active_fpp_suggested_size is not None and reset_to_suggested:
            w_in, h_in = self._active_fpp_suggested_size
            self._fpp_fit_cell_mode = False
            self._syncing = True
            try:
                self.place_fpp_use_suggested_check.setChecked(True)
                self.place_fpp_w_spin.setValue(w_in)
                self.place_fpp_h_spin.setValue(h_in)
                self.modular_width_spin.setValue(w_in)
                self.modular_height_spin.setValue(h_in)
            finally:
                self._syncing = False
        else:
            self._fpp_fit_cell_mode = False
        self._sync_fpp_size_controls_visibility()

    def fpp_use_suggested_size(self) -> bool:
        return (
            self._active_fpp_suggested_size is not None
            and self.place_fpp_use_suggested_check.isChecked()
            and not self._fpp_fit_cell_mode
        )

    def fpp_fit_cell_mode(self) -> bool:
        return self._active_fpp_suggested_size is not None and self._fpp_fit_cell_mode

    def fpp_placement_override_size_in(self) -> tuple[float, float] | None:
        """Return target (w, h) in inches for placing an FPP block, or None for cell fit."""
        if self._active_fpp_suggested_size is None:
            return None
        if self._fpp_fit_cell_mode:
            return None
        if self.place_fpp_use_suggested_check.isChecked():
            return self._active_fpp_suggested_size
        if self._modular_grid_mode:
            return (
                max(1.0, self.modular_width_spin.value()),
                max(1.0, self.modular_height_spin.value()),
            )
        return (
            max(1.0, self.place_fpp_w_spin.value()),
            max(1.0, self.place_fpp_h_spin.value()),
        )

    def _on_fpp_use_suggested_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        if checked and self._active_fpp_suggested_size is not None:
            self._fpp_fit_cell_mode = False
            w_in, h_in = self._active_fpp_suggested_size
            self._syncing = True
            try:
                self.place_fpp_w_spin.setValue(w_in)
                self.place_fpp_h_spin.setValue(h_in)
                self.modular_width_spin.setValue(w_in)
                self.modular_height_spin.setValue(h_in)
            finally:
                self._syncing = False

    def _on_fpp_override_spin_changed(self) -> None:
        if self._syncing:
            return
        self._fpp_fit_cell_mode = False
        self._syncing = True
        try:
            self.place_fpp_use_suggested_check.setChecked(False)
            self.modular_width_spin.setValue(self.place_fpp_w_spin.value())
            self.modular_height_spin.setValue(self.place_fpp_h_spin.value())
        finally:
            self._syncing = False

    def _on_modular_size_spin_changed(self) -> None:
        if self._syncing or self._active_fpp_suggested_size is None:
            return
        self._fpp_fit_cell_mode = False
        self._syncing = True
        try:
            self.place_fpp_use_suggested_check.setChecked(False)
            self.place_fpp_w_spin.setValue(self.modular_width_spin.value())
            self.place_fpp_h_spin.setValue(self.modular_height_spin.value())
        finally:
            self._syncing = False

    def _on_fpp_fit_cell_clicked(self) -> None:
        self._fpp_fit_cell_mode = True
        self._syncing = True
        try:
            self.place_fpp_use_suggested_check.setChecked(False)
        finally:
            self._syncing = False

    def _on_modular_preset_changed(self) -> None:
        sz = self.modular_preset_combo.currentData()
        if isinstance(sz, (int, float)):
            self.modular_width_spin.setValue(float(sz))
            self.modular_height_spin.setValue(float(sz))

    def _on_modular_snap_ui_changed(self) -> None:
        enabled = self.modular_snap_check.isChecked()
        self.modular_inc_combo.setEnabled(enabled)
        if not self._syncing:
            self.modular_snap_changed.emit(enabled, self.modular_snap_increment_in())

    def _on_scope_btn_clicked(self, scope: RecolorScope) -> None:
        if not self._syncing:
            self.recolor_scope_selected.emit(scope)
