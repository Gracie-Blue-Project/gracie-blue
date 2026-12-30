from __future__ import annotations

import copy
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QMenu,
    QMessageBox,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.geometry.applique_motif import (
    apply_radial_symmetry,
    apply_underlap_bulk_trim,
    boolean_punch_hole,
    boolean_weld_pieces,
    build_preset_motif_piece,
)
from gracie_blue.geometry.applique_precision import (
    AlignAxisMode,
    align_motif_pieces,
    apply_mirror_symmetry,
    distribute_motif_pieces,
    duplicate_pieces,
    flip_piece,
    svg_shapes_to_motif_pieces,
)
from gracie_blue.models import (
    AppliqueMotif,
    Fabric,
    MotifPiece,
    is_sketch_fabric,
    make_sketch_fabric,
)
from gracie_blue.operations.slot_roles import (
    hydrate_slot_fabrics_from_specs,
    merge_slots_remap,
    plan_slot_reduction,
    resolve_or_create_slot_for_fabric,
    slot_specs_from_fabrics,
)
from gracie_blue.storage import import_applique_from_svg
from gracie_blue.storage.pdf_import import render_pdf_page_to_png
from gracie_blue.ui.designer_common import (
    bind_standard_studio_shortcuts,
    build_inspector_scroll,
    build_options_bar,
    build_studio_footer,
    build_studio_splitter,
    build_tool_rail,
    configure_compact_combo,
    fit_dialog_to_screen,
    is_text_input_focused,
    make_icon_action_button,
    make_tool_rail_button,
    slot_default_color_hex,
    slot_default_name,
)
from gracie_blue.ui.designer_common.precision_controls import (
    DraftingGridPicker,
    PrecisionHudLabel,
    SnapOptionsPopoverButton,
    prompt_add_ruler_guide,
)
from gracie_blue.ui.dialogs import REFERENCE_FILE_FILTER, prompt_pdf_reference
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog, MatchClosestFabricsDialog
from gracie_blue.ui.icons import render_tool_icon, render_ui_icon
from gracie_blue.ui.motif_designer.canvas import MotifDesignerCanvas
from gracie_blue.ui.motif_designer.inspector import MotifInspectorPanel
from gracie_blue.ui.theme import resolve_parent_palette

_PRESET_CHOICES: tuple[tuple[str, str], ...] = (
    ("Circle", "circle"),
    ("Petal", "petal"),
    ("Leaf", "leaf"),
    ("Heart", "heart"),
    ("Teardrop", "teardrop"),
    ("5-Point Star", "star"),
    ("Curved Stem", "stem"),
)


class AppliqueMotifDesignerDialog(QDialog):
    """Dedicated precision workshop for layered Bezier, boolean & real-fabric appliqué motifs."""

    def __init__(
        self,
        initial_motif: AppliqueMotif | None = None,
        *,
        fabrics: Sequence[Fabric] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Appliqué Motif Designer")
        fit_dialog_to_screen(self, 1140, 680)
        pal = resolve_parent_palette(parent)
        dark_mode = pal.name == "dark"
        self.current_theme = pal.name

        self._initial_motif = initial_motif
        self._library_fabrics: list[Fabric] = list(fabrics)
        self._pieces: list[MotifPiece] = (
            [copy.deepcopy(p) for p in initial_motif.pieces] if initial_motif is not None else []
        )
        used_slots = [p.color_slot for p in self._pieces]
        init_specs = initial_motif.slot_specs if initial_motif is not None else {}
        if init_specs or any(s > 6 for s in used_slots):
            self._slot_fabrics, self._slot_labels, self._slot_count = (
                hydrate_slot_fabrics_from_specs(
                    init_specs,
                    used_slots,
                    self._library_fabrics,
                    min_slots=6,
                )
            )
        else:
            self._slot_count = 6
            self._slot_labels = {}
            self._slot_fabrics = {}
            for idx, fab in enumerate(self._library_fabrics[:6], start=1):
                self._slot_fabrics[idx] = fab
            for s_num in range(1, self._slot_count + 1):
                if s_num not in self._slot_fabrics:
                    self._slot_fabrics[s_num] = make_sketch_fabric(
                        slot_default_color_hex(s_num),
                        slot_default_name(s_num),
                    )

        self._result_motif: AppliqueMotif | None = None
        self.save_as_new: bool = False
        self.stamp_after_save: bool = False
        self._undo_stack: list[list[MotifPiece]] = []
        self._redo_stack: list[list[MotifPiece]] = []
        self._active_slot: int = 1

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 1. Contextual top options bar (compact for 1280×720)
        options_bar, opt_layout, self._tool_badge = build_options_bar(
            pal,
            initial_title="Tool: Select / Move",
            badge_tooltip="Current Appliqué Motif Designer tool",
            dark_mode=dark_mode,
        )
        self.preset_combo = QComboBox()
        configure_compact_combo(self.preset_combo, min_chars=7)
        for label, kind in _PRESET_CHOICES:
            self.preset_combo.addItem(label, kind)
        self.add_preset_btn = QPushButton("+ Shape")
        self.add_preset_btn.setProperty("compact", True)
        self.add_preset_btn.clicked.connect(
            lambda: self.add_preset(str(self.preset_combo.currentData()))
        )
        opt_layout.addWidget(self.preset_combo)
        opt_layout.addWidget(self.add_preset_btn)

        self.grid_picker = DraftingGridPicker(parent=options_bar)
        self.grid_picker.grid_spec_changed.connect(self.canvas_set_grid_spec_safe)
        opt_layout.addWidget(self.grid_picker)

        self.snap_button = SnapOptionsPopoverButton(parent=options_bar)
        self.snap_button.settings_changed.connect(self.canvas_set_snap_safe)
        opt_layout.addWidget(self.snap_button)

        self.draft_menu_btn = self._build_draft_menu_button(options_bar)
        opt_layout.addWidget(self.draft_menu_btn)
        opt_layout.addStretch(1)

        redo_key = QKeySequence(QKeySequence.StandardKey.Redo).toString(
            QKeySequence.SequenceFormat.NativeText
        )
        self.undo_btn = make_icon_action_button("undo", "Undo (Ctrl+Z)", dark_mode=dark_mode)
        self.redo_btn = make_icon_action_button("redo", f"Redo ({redo_key})", dark_mode=dark_mode)
        self.zoom_out_btn = make_icon_action_button("zoom_out", "Zoom Out", dark_mode=dark_mode)
        self.zoom_fit_btn = make_icon_action_button("zoom_fit", "Fit View", dark_mode=dark_mode)
        self.zoom_in_btn = make_icon_action_button("zoom_in", "Zoom In", dark_mode=dark_mode)
        self.undo_btn.clicked.connect(self.undo)
        self.redo_btn.clicked.connect(self.redo)
        for btn in (
            self.undo_btn,
            self.redo_btn,
            self.zoom_out_btn,
            self.zoom_fit_btn,
            self.zoom_in_btn,
        ):
            opt_layout.addWidget(btn)
        outer.addWidget(options_bar)

        # 2. Body: Left tool rail + Canvas | Inspector splitter
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        tool_rail, rail_layout = build_tool_rail(pal)
        self._tool_group = QButtonGroup(self)
        self.btn_select = make_tool_rail_button(
            render_tool_icon("select_cells", size=18, dark_mode=dark_mode),
            "Select / Move / Scale / Rotate (V) — Shift-click to multi-select",
            self._tool_group,
            lambda: self.set_tool("select"),
        )
        self.btn_select.setChecked(True)
        self.btn_node = make_tool_rail_button(
            render_ui_icon("edit_nodes", size=18, dark_mode=dark_mode),
            "Node Edit (N) — drag handles, double-click smooth/corner, Shift+Click insert",
            self._tool_group,
            lambda: self.set_tool("node_edit"),
        )
        self.btn_draw = make_tool_rail_button(
            render_ui_icon("draw_curve", size=18, dark_mode=dark_mode),
            "Draw Bezier Contour (D) — click or click-drag curve handles, right-click close",
            self._tool_group,
            lambda: self.set_tool("draw_bezier"),
        )
        self.btn_paint = make_tool_rail_button(
            render_ui_icon("paint_slot", size=18, dark_mode=dark_mode),
            "Paint Color Slot (P) — click a piece to assign active fabric slot",
            self._tool_group,
            lambda: self.set_tool("paint_slot"),
        )
        self.btn_eyedropper = make_tool_rail_button(
            render_tool_icon("eyedropper", size=18, dark_mode=dark_mode),
            "Eyedropper (I) — sample color slot from any motif piece (or Alt+Click)",
            self._tool_group,
            lambda: self.set_tool("eyedropper"),
        )
        self.btn_construction = make_tool_rail_button(
            render_tool_icon("measure", size=18, dark_mode=dark_mode),
            "Construction Line / Circle (G) — drag non-cutting guide (Shift = compass circle)",
            self._tool_group,
            lambda: self.set_tool("construction"),
        )
        for btn in (
            self.btn_select,
            self.btn_node,
            self.btn_draw,
            self.btn_paint,
            self.btn_eyedropper,
            self.btn_construction,
        ):
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)
        body.addWidget(tool_rail)

        self.canvas = MotifDesignerCanvas(self)
        self.canvas.set_slot_fabrics(self._slot_fabrics)
        inspector_scroll, _host, right_layout = build_inspector_scroll(pal, min_width=325)
        self.inspector = MotifInspectorPanel(self)
        self._refresh_slot_palette_ui()
        right_layout.addWidget(self.inspector)
        inspector_scroll.setWidget(_host)

        self.workspace_splitter = build_studio_splitter(self.canvas, inspector_scroll)
        body.addWidget(self.workspace_splitter, 1)
        outer.addLayout(body, 1)

        # 3. Footer with live PrecisionHudLabel & Save / Save As New / Save & Stamp
        footer, footer_layout, self._hint_label, self._zoom_label = build_studio_footer(
            pal,
            initial_hint="Space+drag pans. Draw Bezier (D) supports click-drag smooth handles.",
        )
        self.hud_label = PrecisionHudLabel(footer)
        first_row = footer_layout.itemAt(0).layout() if footer_layout.count() else None
        if first_row is not None:
            first_row.insertWidget(1, self.hud_label)  # type: ignore[union-attr]
        else:
            footer_layout.addWidget(self.hud_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.save_as_new_btn = QPushButton("Save As New")
        self.save_as_new_btn.setVisible(
            initial_motif is not None and not initial_motif.is_builtin
        )
        self.save_btn = QPushButton("Save")
        self.save_and_stamp_btn = QPushButton("Save && Stamp")
        self.save_and_stamp_btn.setProperty("primary", True)
        self.save_and_stamp_btn.setDefault(True)
        self.cancel_btn.clicked.connect(self.reject)
        self.save_as_new_btn.clicked.connect(self._on_save_as_new)
        self.save_btn.clicked.connect(self._on_save)
        self.save_and_stamp_btn.clicked.connect(self._on_save_and_stamp)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.save_as_new_btn)
        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.save_and_stamp_btn)
        footer_layout.addLayout(btn_row)
        outer.addWidget(footer)

        # Populate initial motif state
        if initial_motif is not None:
            self.inspector.name_edit.setText(initial_motif.name)
            self.inspector.width_spin.setValue(initial_motif.default_width_in)
            self.inspector.height_spin.setValue(initial_motif.default_height_in)
            sym_idx = self.inspector.symmetry_combo.findData(initial_motif.symmetry_mode)
            if sym_idx >= 0:
                self.inspector.symmetry_combo.setCurrentIndex(sym_idx)
            self.canvas.set_symmetry_mode(initial_motif.symmetry_mode)
        self.canvas.set_motif_size_in(
            float(self.inspector.width_spin.value()),
            float(self.inspector.height_spin.value()),
        )

        # Wire signals
        self.zoom_out_btn.clicked.connect(
            lambda: self.canvas.set_zoom(self.canvas.zoom_factor() / 1.15)
        )
        self.zoom_fit_btn.clicked.connect(self.canvas.fit_view)
        self.zoom_in_btn.clicked.connect(
            lambda: self.canvas.set_zoom(self.canvas.zoom_factor() * 1.15)
        )
        self.canvas.zoom_changed.connect(
            lambda z: self._zoom_label.setText(f"Zoom: {int(round(z * 100))}%")
        )
        self.canvas.cursor_hud_changed.connect(self._on_cursor_hud)
        self.canvas.slot_sampled.connect(self.set_active_slot)
        self.canvas.selection_changed.connect(self._sync_selection_from_canvas)
        self.canvas.pieces_edited.connect(self._on_canvas_pieces_edited)

        self.inspector.piece_selection_changed.connect(self._sync_selection_from_list)
        self.inspector.symmetry_changed.connect(self.canvas.set_symmetry_mode)
        self.inspector.motif_size_changed.connect(self.canvas.set_motif_size_in)
        self.inspector.slot_selected.connect(self.set_active_slot)
        self.inspector.pick_slot_fabric_requested.connect(self._on_pick_slot_fabric)
        pw = self.inspector.palette_widget
        pw.paint_any_fabric_requested.connect(self.paint_with_any_fabric)
        pw.add_role_requested.connect(lambda: self.add_color_slot())
        pw.rename_role_requested.connect(self.rename_color_slot)
        pw.match_closest_requested.connect(self._on_match_slot_fabric)
        pw.merge_slot_requested.connect(self.merge_color_slot)
        pw.reduce_slots_requested.connect(self.reduce_color_slots)
        pw.reset_slots_requested.connect(self._on_reset_slots)
        self.inspector.move_piece_up.connect(lambda: self._shift_z(1))
        self.inspector.move_piece_down.connect(lambda: self._shift_z(-1))
        self.inspector.delete_selected_requested.connect(self.delete_selected_pieces)
        self.inspector.duplicate_requested.connect(self.duplicate_selected)
        self.inspector.flip_h_requested.connect(lambda: self.flip_selected(vertical=False))
        self.inspector.flip_v_requested.connect(lambda: self.flip_selected(vertical=True))
        self.inspector.center_requested.connect(self._center_selected)
        self.inspector.weld_requested.connect(self.weld_selected)
        self.inspector.punch_hole_requested.connect(self.punch_hole_with_selected)
        self.inspector.mirror_h_requested.connect(
            lambda: self.apply_mirror_symmetry_to_selected("h")
        )
        self.inspector.mirror_v_requested.connect(
            lambda: self.apply_mirror_symmetry_to_selected("v")
        )
        self.inspector.radial_4_requested.connect(lambda: self.apply_radial_symmetry_to_selected(4))
        self.inspector.radial_8_requested.connect(lambda: self.apply_radial_symmetry_to_selected(8))
        self.inspector.trim_bulk_requested.connect(self.trim_underlap_bulk)
        self.inspector.load_ref_requested.connect(self._on_load_reference_image)
        self.inspector.clear_ref_requested.connect(self._on_clear_reference_image)
        self.inspector.ref_hidden_toggled.connect(self._on_toggle_ref_hidden)
        self.inspector.ref_opacity_changed.connect(
            lambda v: self.canvas.set_reference_opacity(v / 100.0)
        )
        self.inspector.ref_edges_toggled.connect(self.canvas.set_reference_edges_only)
        self.inspector.import_svg_requested.connect(self._on_import_svg)

        self._bind_shortcuts()
        self._sync_views()

    def _build_draft_menu_button(self, parent: QWidget) -> QToolButton:
        btn = QToolButton(parent)
        btn.setText("Draft")
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        btn.setToolTip("Transform, align, distribute, guides & turn-under allowance options")
        menu = QMenu(btn)
        menu.addAction("Duplicate Selected (Ctrl+D)", self.duplicate_selected)
        menu.addAction("Flip Horizontal", lambda: self.flip_selected(vertical=False))
        menu.addAction("Flip Vertical", lambda: self.flip_selected(vertical=True))
        menu.addSeparator()

        align_menu = menu.addMenu("Align && Distribute")
        for lbl, mode in (
            ("Align Left", "left"),
            ("Align Center H", "center_x"),
            ("Align Right", "right"),
            ("Align Top", "top"),
            ("Align Center V", "center_y"),
            ("Align Bottom", "bottom"),
        ):
            align_menu.addAction(lbl, lambda m=mode: self.align_selected(m))  # type: ignore[misc]
        align_menu.addSeparator()
        align_menu.addAction(
            "Distribute Horizontally", lambda: self.distribute_selected("horizontal")
        )
        align_menu.addAction("Distribute Vertically", lambda: self.distribute_selected("vertical"))

        menu.addAction("Toggle Node Smooth/Corner", self.canvas_toggle_node_smooth)
        menu.addSeparator()
        menu.addAction("Add Ruler Guide…", self._on_add_ruler_guide)
        menu.addAction("Clear Guides && Constructions", self._on_clear_guides)
        menu.addSeparator()

        self.turn_under_316_act = QAction('Turn-Under Preview (3/16")', menu)
        self.turn_under_316_act.setCheckable(True)
        self.turn_under_316_act.toggled.connect(
            lambda c: self._on_turn_under_action(c, 0.1875, self.turn_under_14_act)
        )
        self.turn_under_14_act = QAction('Turn-Under Preview (1/4")', menu)
        self.turn_under_14_act.setCheckable(True)
        self.turn_under_14_act.toggled.connect(
            lambda c: self._on_turn_under_action(c, 0.25, self.turn_under_316_act)
        )
        menu.addAction(self.turn_under_316_act)
        menu.addAction(self.turn_under_14_act)
        btn.setMenu(menu)
        return btn

    def _bind_shortcuts(self) -> None:
        self._shortcuts = bind_standard_studio_shortcuts(
            self,
            on_undo=self.undo,
            on_redo=self.redo,
            on_fit=self.canvas.fit_view,
            on_zoom_in=lambda: self.canvas.set_zoom(self.canvas.zoom_factor() * 1.15),
            on_zoom_out=lambda: self.canvas.set_zoom(self.canvas.zoom_factor() / 1.15),
        )
        pairs: list[tuple[str, object]] = [
            ("V", lambda: self._select_tool_btn(self.btn_select)),
            ("N", lambda: self._select_tool_btn(self.btn_node)),
            ("D", lambda: self._select_tool_btn(self.btn_draw)),
            ("P", lambda: self._select_tool_btn(self.btn_paint)),
            ("I", lambda: self._select_tool_btn(self.btn_eyedropper)),
            ("G", lambda: self._select_tool_btn(self.btn_construction)),
            ("H", self._shortcut_toggle_ref),
            ("Ctrl+D", self.duplicate_selected),
            ("Delete", self._shortcut_delete_selected),
            ("Backspace", self._shortcut_delete_selected),
            ("Escape", lambda: self._select_tool_btn(self.btn_select)),
            ("Left", lambda: self._shortcut_nudge(-1, 0, False)),
            ("Right", lambda: self._shortcut_nudge(1, 0, False)),
            ("Up", lambda: self._shortcut_nudge(0, -1, False)),
            ("Down", lambda: self._shortcut_nudge(0, 1, False)),
            ("Shift+Left", lambda: self._shortcut_nudge(-1, 0, True)),
            ("Shift+Right", lambda: self._shortcut_nudge(1, 0, True)),
            ("Shift+Up", lambda: self._shortcut_nudge(0, -1, True)),
            ("Shift+Down", lambda: self._shortcut_nudge(0, 1, True)),
        ]
        for s in range(1, 10):
            pairs.append((str(s), lambda sn=s: self._shortcut_select_slot(sn)))
        self._shortcuts.extend(
            QShortcut(QKeySequence(key), self, activated=cb) for key, cb in pairs
        )

    def canvas_set_grid_spec_safe(self, spec: object) -> None:
        self.canvas.set_grid_spec(spec)  # type: ignore[arg-type]

    def canvas_set_snap_safe(self, settings: object) -> None:
        self.canvas.set_snap_settings(settings)  # type: ignore[arg-type]

    def canvas_toggle_node_smooth(self) -> None:
        if self.canvas.toggle_active_anchor_smooth():
            self._hint_label.setText("Toggled Bezier anchor smooth / corner mode.")

    def _on_cursor_hud(self, pt_norm: object, snap_kind: str, anchor_norm: object) -> None:
        self.hud_label.update_readout(
            pt_norm,  # type: ignore[arg-type]
            width_in=float(self.inspector.width_spin.value()),
            height_in=float(self.inspector.height_spin.value()),
            snap_kind=snap_kind,
            anchor_norm=anchor_norm,  # type: ignore[arg-type]
        )

    def _select_tool_btn(self, btn: QPushButton) -> None:
        if is_text_input_focused(self):
            return
        btn.click()

    def _shortcut_select_slot(self, slot: int) -> None:
        if is_text_input_focused(self):
            return
        self.set_active_slot(slot)

    def _shortcut_delete_selected(self) -> None:
        if is_text_input_focused(self):
            return
        self.delete_selected_pieces()

    def _shortcut_toggle_ref(self) -> None:
        if is_text_input_focused(self) or not self.canvas.has_reference_image:
            return
        self.inspector.hide_ref_btn.toggle()

    def _shortcut_nudge(self, dx_dir: int, dy_dir: int, coarse: bool) -> None:
        if is_text_input_focused(self):
            return
        step = 0.25 if coarse else 0.0625
        self.canvas.nudge_selected(dx_dir * step, dy_dir * step)

    # ------------------------------------------------------------------
    # State & Undo/Redo
    # ------------------------------------------------------------------

    def _push_undo(self) -> None:
        self._undo_stack.append(copy.deepcopy(self._pieces))
        self._redo_stack.clear()

    def _slot_usage_counts(self) -> dict[int, int]:
        counts: dict[int, int] = {}
        for p in self._pieces:
            counts[p.color_slot] = counts.get(p.color_slot, 0) + 1
        return counts

    def _refresh_slot_palette_ui(self) -> None:
        self.inspector.update_slot_fabrics(
            self._slot_fabrics,
            self._active_slot,
            slot_count=self._slot_count,
            slot_labels=self._slot_labels,
            slot_usage=self._slot_usage_counts(),
            has_library=bool(self._library_fabrics),
        )

    def _sync_views(self) -> None:
        max_used = max((p.color_slot for p in self._pieces), default=0)
        if max_used > self._slot_count:
            self._slot_count = max_used
            for s_num in range(1, self._slot_count + 1):
                if s_num not in self._slot_fabrics:
                    self._slot_fabrics[s_num] = make_sketch_fabric(
                        slot_default_color_hex(s_num),
                        slot_default_name(s_num),
                    )
        self.canvas.blockSignals(True)
        self.canvas.set_pieces(copy.deepcopy(self._pieces))
        self.canvas.blockSignals(False)
        self.inspector.refresh_pieces_list(self._pieces, self.canvas.selected_ids())
        self._refresh_slot_palette_ui()
        self.undo_btn.setEnabled(bool(self._undo_stack))
        self.redo_btn.setEnabled(bool(self._redo_stack))

    def _sync_selection_from_canvas(self) -> None:
        self.inspector.refresh_pieces_list(self._pieces, self.canvas.selected_ids())

    def _sync_selection_from_list(self) -> None:
        self.canvas.set_selected_ids(self.inspector.list_selected_ids())

    def _on_canvas_pieces_edited(self) -> None:
        self._push_undo()
        self._pieces = copy.deepcopy(self.canvas.pieces())
        self._sync_views()

    def set_tool(self, tool: str) -> None:
        labels = {
            "select": "Tool: Select / Move",
            "node_edit": "Tool: Node Edit",
            "draw_bezier": "Tool: Draw Bezier",
            "paint_slot": "Tool: Paint Slot",
            "eyedropper": "Tool: Eyedropper",
            "construction": "Tool: Construction",
        }
        self._tool_badge.setText(labels.get(tool, "Tool: Select"))
        self.canvas.set_active_tool(tool)

    def add_color_slot(self, slot_num: int | None = None) -> int:
        target = max(1, int(slot_num)) if slot_num is not None else self._slot_count + 1
        if target > self._slot_count:
            self._slot_count = target
        for s_num in range(1, self._slot_count + 1):
            if s_num not in self._slot_fabrics:
                self._slot_fabrics[s_num] = make_sketch_fabric(
                    slot_default_color_hex(s_num),
                    slot_default_name(s_num),
                )
        self._active_slot = target
        self.canvas.set_slot_fabrics(self._slot_fabrics)
        self.canvas.set_active_slot(self._active_slot)
        self._refresh_slot_palette_ui()
        return target

    def set_active_slot(self, slot: int) -> None:
        s = max(1, int(slot))
        if s > self._slot_count:
            self.add_color_slot(s)
            return
        self._active_slot = s
        self.canvas.set_active_slot(self._active_slot)
        self._refresh_slot_palette_ui()

    def set_slot_fabric(self, slot: int, fabric: Fabric) -> None:
        s = max(1, int(slot))
        if s > self._slot_count:
            self._slot_count = s
        self._slot_fabrics[s] = fabric
        self.canvas.set_slot_fabrics(self._slot_fabrics)
        self._refresh_slot_palette_ui()

    def paint_with_any_fabric(self) -> int | None:
        current = self._slot_fabrics.get(self._active_slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._library_fabrics,
            current_fabric=current,
            current_color_hex=current.color_hex if current else "#2563EB",
            title="Paint Any Fabric or Color (Auto-Role)",
            parent=self,
        )
        if dlg.exec() != FabricColorPickerDialog.DialogCode.Accepted:
            return None
        picked = dlg.selected_fabric()
        if picked is None:
            return None
        slot_num, created = resolve_or_create_slot_for_fabric(self._slot_fabrics, picked)
        if slot_num > self._slot_count:
            self._slot_count = slot_num
        self._active_slot = slot_num
        self.canvas.set_slot_fabrics(self._slot_fabrics)
        self.canvas.set_active_slot(slot_num)
        self.set_tool("paint_slot")
        self._refresh_slot_palette_ui()
        status = "Created" if created else "Reused"
        self._hint_label.setText(f"{status} Slot {slot_num}: {picked.name}")
        return slot_num

    def rename_color_slot(self, slot: int, label: str) -> None:
        s = max(1, int(slot))
        cleaned = label.strip()
        if cleaned:
            self._slot_labels[s] = cleaned
        else:
            self._slot_labels.pop(s, None)
        self._refresh_slot_palette_ui()

    def merge_color_slot(self, source_slot: int, target_slot: int) -> bool:
        remap = merge_slots_remap([source_slot], target_slot)
        if not remap:
            return False
        changed = any(p.color_slot in remap for p in self._pieces)
        if changed:
            self._push_undo()
            for p in self._pieces:
                if p.color_slot in remap:
                    p.color_slot = remap[p.color_slot]
        self._active_slot = max(1, int(target_slot))
        self.canvas.set_active_slot(self._active_slot)
        self._sync_views()
        self._hint_label.setText(f"Merged Slot {source_slot} into Slot {target_slot}.")
        return changed

    def reduce_color_slots(self, target_count: int) -> dict[int, int]:
        used = sorted({p.color_slot for p in self._pieces})
        slot_hexes = {
            s: (
                self._slot_fabrics[s].color_hex
                if s in self._slot_fabrics
                else slot_default_color_hex(s)
            )
            for s in used
        }
        remap = plan_slot_reduction(used, slot_hexes, target_count)
        if not remap:
            return {}
        self._push_undo()
        for p in self._pieces:
            if p.color_slot in remap:
                p.color_slot = remap[p.color_slot]
        if self._active_slot in remap:
            self._active_slot = remap[self._active_slot]
            self.canvas.set_active_slot(self._active_slot)
        self._sync_views()
        self._hint_label.setText(
            f"Reduced {len(used)} color roles down to {len({p.color_slot for p in self._pieces})}."
        )
        return remap

    def _on_match_slot_fabric(self, slot: int) -> None:
        cur = self._slot_fabrics.get(slot)
        if cur is None or not self._library_fabrics:
            return
        dlg = MatchClosestFabricsDialog(
            target_color_hex=cur.color_hex,
            target_label=f"Slot {slot}: {cur.name}",
            library_fabrics=self._library_fabrics,
            exclude_name=None if is_sketch_fabric(cur) else cur.name,
            accept_button_text=f"Assign to Slot {slot}",
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            matched = dlg.selected_fabric()
            if matched is not None:
                self.set_slot_fabric(slot, matched)

    def _on_reset_slots(self) -> None:
        self._slot_labels.clear()
        for s_num in range(1, self._slot_count + 1):
            self._slot_fabrics[s_num] = make_sketch_fabric(
                slot_default_color_hex(s_num),
                slot_default_name(s_num),
            )
        self.canvas.set_slot_fabrics(self._slot_fabrics)
        self._refresh_slot_palette_ui()

    def _on_pick_slot_fabric(self, slot: int) -> None:
        current = self._slot_fabrics.get(slot)
        dlg = FabricColorPickerDialog(
            fabrics=self._library_fabrics,
            current_color_hex=current.color_hex if current else "#2563EB",
            parent=self,
        )
        if dlg.exec() == FabricColorPickerDialog.DialogCode.Accepted:
            picked = dlg.selected_fabric()
            if picked is not None:
                self.set_slot_fabric(slot, picked)

    # ------------------------------------------------------------------
    # Reference Tracing (Photo / PDF / Sobel) & SVG Import
    # ------------------------------------------------------------------

    def load_reference_image(
        self, path: Path | str, *, page_index: int = 0, dpi: int = 250
    ) -> bool:
        file_path = Path(path)
        if not file_path.is_file():
            return False
        if file_path.suffix.lower() == ".pdf":
            file_path, _, _ = render_pdf_page_to_png(file_path, page_index=page_index, dpi=dpi)
        ok = self.canvas.set_reference_image(
            file_path, opacity=self.inspector.ref_opacity_slider.value() / 100.0
        )
        if not ok:
            return False
        self.inspector.clear_ref_btn.setEnabled(True)
        self.inspector.hide_ref_btn.setEnabled(True)
        self.inspector.hide_ref_btn.setChecked(False)
        self.inspector.hide_ref_btn.setText("Hide (H)")
        self.inspector.ref_opacity_slider.setEnabled(True)
        self.inspector.ref_edges_check.setEnabled(True)
        self.inspector.ref_section.set_expanded(True)
        return True

    def _on_load_reference_image(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Tracing Reference Image or PDF", "", REFERENCE_FILE_FILTER
        )
        if not selected:
            return
        if Path(selected).suffix.lower() == ".pdf":
            res = prompt_pdf_reference(selected, show_true_scale_option=False, parent=self)
            if res is None:
                return
            self.load_reference_image(res[0])
            return
        self.load_reference_image(selected)

    def _on_clear_reference_image(self) -> None:
        self.canvas.set_reference_image(None)
        self.inspector.clear_ref_btn.setEnabled(False)
        self.inspector.hide_ref_btn.setEnabled(False)
        self.inspector.hide_ref_btn.setChecked(False)
        self.inspector.hide_ref_btn.setText("Hide (H)")
        self.inspector.ref_opacity_slider.setEnabled(False)
        self.inspector.ref_edges_check.setEnabled(False)
        self.inspector.ref_edges_check.setChecked(False)

    def _on_toggle_ref_hidden(self, checked: bool) -> None:
        self.canvas.set_reference_hidden(checked)
        self.inspector.hide_ref_btn.setText("Show (H)" if checked else "Hide (H)")

    def import_svg_file(self, path: Path | str) -> int:
        """Import SVG vector shapes as editable motif pieces; returns number imported."""
        shapes = import_applique_from_svg(
            path, target_size_in=max(self.inspector.width_spin.value(), 6.0)
        )
        start_z = max((p.z_order for p in self._pieces), default=-1) + 1
        new_pieces = svg_shapes_to_motif_pieces(shapes, start_z=start_z)
        if not new_pieces:
            return 0
        self._push_undo()
        self._pieces.extend(new_pieces)
        self.canvas.set_pieces(copy.deepcopy(self._pieces))
        self.canvas.set_selected_ids({p.id for p in new_pieces})
        self._sync_views()
        self._hint_label.setText(f"Imported {len(new_pieces)} SVG shape(s).")
        return len(new_pieces)

    def _on_import_svg(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import SVG Appliqué Shapes", "", "SVG Files (*.svg);;All Files (*)"
        )
        if not selected:
            return
        try:
            count = self.import_svg_file(selected)
        except Exception as exc:
            QMessageBox.warning(self, "SVG Import Failed", str(exc))
            return
        if count == 0:
            QMessageBox.information(self, "Empty SVG", "No closed vector shapes found.")

    # ------------------------------------------------------------------
    # Guides, Turn-Under Allowance & Workshop Operations
    # ------------------------------------------------------------------

    def _on_add_ruler_guide(self) -> None:
        guide = prompt_add_ruler_guide(
            self,
            width_in=float(self.inspector.width_spin.value()),
            height_in=float(self.inspector.height_spin.value()),
        )
        if guide is not None:
            self.canvas.add_ruler_guide(guide)

    def _on_clear_guides(self) -> None:
        self.canvas.clear_guides_and_constructions()
        self._hint_label.setText("Cleared ruler guides and construction geometry.")

    def _on_turn_under_action(self, checked: bool, allow_in: float, other: QAction) -> None:
        if checked:
            other.blockSignals(True)
            other.setChecked(False)
            other.blockSignals(False)
        self.toggle_turn_under_preview(checked, allowance_in=allow_in)

    def toggle_turn_under_preview(self, enabled: bool, allowance_in: float = 0.1875) -> None:
        self.canvas.set_turn_under_preview(enabled, allowance_in=allowance_in)
        msg = (
            f'Turn-under seam preview: {allowance_in:.4f}"'
            if enabled
            else "Turn-under preview off."
        )
        self._hint_label.setText(msg)

    def add_preset(self, kind: str) -> MotifPiece:
        self._push_undo()
        max_z = max((p.z_order for p in self._pieces), default=-1) + 1
        cy = 0.25 if len(self._pieces) > 0 and kind in ("petal", "heart", "teardrop") else 0.5
        piece = build_preset_motif_piece(
            kind,
            cx=0.5,
            cy=cy,
            rx=0.20,
            ry=0.20,
            color_slot=self._active_slot,
            z_order=max_z,
        )
        self._pieces.append(piece)
        self.canvas.set_pieces(copy.deepcopy(self._pieces))
        self.canvas.set_selected_ids({piece.id})
        self._sync_views()
        return piece

    def duplicate_selected(self) -> None:
        sel = self.canvas.selected_ids()
        if not sel:
            return
        self._push_undo()
        self._pieces, new_ids = duplicate_pieces(self._pieces, sel)
        self.canvas.set_pieces(copy.deepcopy(self._pieces))
        self.canvas.set_selected_ids(new_ids)
        self._sync_views()

    def flip_selected(self, *, vertical: bool = False) -> None:
        sel = self.canvas.selected_ids()
        if not sel:
            return
        self._push_undo()
        self._pieces = [
            flip_piece(p, vertical=vertical) if p.id in sel else p for p in self._pieces
        ]
        self._sync_views()

    def _center_selected(self) -> None:
        self.align_selected("center_x")
        self.align_selected("center_y")

    def align_selected(self, mode: AlignAxisMode) -> None:
        sel = self.canvas.selected_ids()
        if not sel:
            return
        self._push_undo()
        self._pieces = align_motif_pieces(self._pieces, sel, mode)
        self._sync_views()

    def distribute_selected(self, axis: Literal["horizontal", "vertical"]) -> None:
        sel = self.canvas.selected_ids()
        if len(sel) < 3:
            self._hint_label.setText("Select 3 or more pieces to distribute.")
            return
        self._push_undo()
        self._pieces = distribute_motif_pieces(self._pieces, sel, axis)
        self._sync_views()

    def apply_mirror_symmetry_to_selected(
        self, axis: Literal["h", "v", "both"] = "h"
    ) -> None:
        sel = self.canvas.selected_ids()
        if not sel:
            if not self._pieces:
                return
            sel = {self._pieces[-1].id}
        self._push_undo()
        self._pieces = apply_mirror_symmetry(self._pieces, sel, axis=axis)
        self._sync_views()
        self._hint_label.setText(f"Stamped mirror ({axis.upper()}) symmetry copy.")

    def weld_selected(self) -> None:
        sel = self.canvas.selected_ids()
        if len(sel) < 2:
            self._hint_label.setText("Select 2 or more pieces (Shift-click) to weld.")
            return
        self._push_undo()
        self._pieces = boolean_weld_pieces(self._pieces, sel)
        self._sync_views()
        self._hint_label.setText("Welded selected pieces into unified contour.")

    def punch_hole_with_selected(self) -> None:
        sel = self.canvas.selected_ids()
        if not sel:
            self._hint_label.setText("Select the top cutter shape to punch a hole below.")
            return
        selected_pieces = [p for p in self._pieces if p.id in sel]
        cutter = max(selected_pieces, key=lambda p: p.z_order)
        self._push_undo()
        self._pieces = boolean_punch_hole(self._pieces, cutter.id)
        self._sync_views()
        self._hint_label.setText(f"Punched hole using '{cutter.name}'.")

    def apply_radial_symmetry_to_selected(self, folds: int = 4) -> None:
        sel = self.canvas.selected_ids()
        if not sel:
            if not self._pieces:
                return
            sel = {self._pieces[-1].id}
        self._push_undo()
        self._pieces = apply_radial_symmetry(self._pieces, sel, folds=folds)
        self._sync_views()
        self._hint_label.setText(f"Stamped {folds}× radial symmetry copies.")

    def trim_underlap_bulk(self) -> None:
        if len(self._pieces) < 2:
            self._hint_label.setText("Add 2+ overlapping layers before trimming underlap bulk.")
            return
        self._push_undo()
        self._pieces = apply_underlap_bulk_trim(self._pieces)
        self._sync_views()
        self._hint_label.setText("Trimmed bulk behind upper appliqué layers with tuck margin.")

    def delete_selected_pieces(self) -> None:
        sel = self.canvas.selected_ids()
        if not sel:
            return
        self._push_undo()
        self._pieces = [p for p in self._pieces if p.id not in sel]
        self._sync_views()

    def _shift_z(self, delta: int) -> None:
        sel = self.canvas.selected_ids()
        if len(sel) != 1:
            return
        pid = next(iter(sel))
        ordered = sorted(self._pieces, key=lambda p: p.z_order)
        idx = next((i for i, p in enumerate(ordered) if p.id == pid), -1)
        target = idx + delta
        if idx < 0 or not (0 <= target < len(ordered)):
            return
        self._push_undo()
        ordered[idx], ordered[target] = ordered[target], ordered[idx]
        for i, p in enumerate(ordered):
            p.z_order = i
        self._pieces = ordered
        self._sync_views()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        self._redo_stack.append(copy.deepcopy(self._pieces))
        self._pieces = self._undo_stack.pop()
        self._sync_views()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        self._undo_stack.append(copy.deepcopy(self._pieces))
        self._pieces = self._redo_stack.pop()
        self._sync_views()

    def build_motif_snapshot(self) -> AppliqueMotif:
        name = self.inspector.name_edit.text().strip() or "Appliqué Motif"
        sym = str(self.inspector.symmetry_combo.currentData() or "none")
        used_slots = sorted({p.color_slot for p in self._pieces})
        specs = slot_specs_from_fabrics(used_slots, self._slot_fabrics, self._slot_labels)
        return AppliqueMotif(
            name=name,
            pieces=copy.deepcopy(self._pieces),
            default_width_in=float(self.inspector.width_spin.value()),
            default_height_in=float(self.inspector.height_spin.value()),
            symmetry_mode=sym,
            is_builtin=False,
            slot_specs=specs,
        )

    def _finalize_save(self, *, save_as_new: bool, stamp_after_save: bool) -> None:
        if not self._pieces:
            QMessageBox.information(
                self,
                "Empty Motif",
                "Add at least one shape before saving this motif.",
            )
            return
        self.save_as_new = save_as_new
        self.stamp_after_save = stamp_after_save
        self._result_motif = self.build_motif_snapshot()
        self.accept()

    def _on_save(self) -> None:
        self._finalize_save(save_as_new=False, stamp_after_save=False)

    def _on_save_as_new(self) -> None:
        self._finalize_save(save_as_new=True, stamp_after_save=False)

    def _on_save_and_stamp(self) -> None:
        self._finalize_save(save_as_new=False, stamp_after_save=True)

    def result_motif(self) -> AppliqueMotif | None:
        return copy.deepcopy(self._result_motif) if self._result_motif is not None else None
