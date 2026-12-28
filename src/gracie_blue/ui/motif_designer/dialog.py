from __future__ import annotations

import copy

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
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
from gracie_blue.models import AppliqueMotif, MotifPiece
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
)
from gracie_blue.ui.icons import render_ui_icon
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
    """Dedicated Adobe-style Workshop for crafting layered Bezier & boolean appliqué motifs."""

    def __init__(
        self,
        initial_motif: AppliqueMotif | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Appliqué Motif Designer")
        fit_dialog_to_screen(self, 1100, 680)
        pal = resolve_parent_palette(parent)
        dark_mode = pal.name == "dark"

        self._result_motif: AppliqueMotif | None = None
        self._pieces: list[MotifPiece] = (
            [copy.deepcopy(p) for p in initial_motif.pieces] if initial_motif is not None else []
        )
        self._undo_stack: list[list[MotifPiece]] = []
        self._redo_stack: list[list[MotifPiece]] = []
        self._active_slot: int = 1

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 1. Contextual top options bar
        options_bar, opt_layout, self._tool_badge = build_options_bar(
            pal,
            initial_title="Tool: Select / Move",
            badge_tooltip="Current Appliqué Motif Designer tool",
            dark_mode=dark_mode,
        )
        self.preset_combo = QComboBox()
        configure_compact_combo(self.preset_combo, min_chars=8)
        for label, kind in _PRESET_CHOICES:
            self.preset_combo.addItem(label, kind)
        self.add_preset_btn = QPushButton("+ Add Shape")
        self.add_preset_btn.clicked.connect(
            lambda: self.add_preset(str(self.preset_combo.currentData()))
        )
        opt_layout.addWidget(self.preset_combo)
        opt_layout.addWidget(self.add_preset_btn)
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
        opt_layout.addWidget(self.undo_btn)
        opt_layout.addWidget(self.redo_btn)
        opt_layout.addWidget(self.zoom_out_btn)
        opt_layout.addWidget(self.zoom_fit_btn)
        opt_layout.addWidget(self.zoom_in_btn)
        outer.addWidget(options_bar)

        # 2. Body: Left tool rail + Canvas | Inspector splitter
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        tool_rail, rail_layout = build_tool_rail(pal)
        self._tool_group = QButtonGroup(self)
        self.btn_select = make_tool_rail_button(
            render_ui_icon("select", size=18, dark_mode=dark_mode),
            "Select / Move pieces (V) — Shift-click to multi-select",
            self._tool_group,
            lambda: self.set_tool("select"),
        )
        self.btn_select.setChecked(True)
        self.btn_node = make_tool_rail_button(
            render_ui_icon("grid", size=18, dark_mode=dark_mode),
            "Node Edit (N) — drag Bezier anchor points & handles",
            self._tool_group,
            lambda: self.set_tool("node_edit"),
        )
        self.btn_draw = make_tool_rail_button(
            render_ui_icon("edit", size=18, dark_mode=dark_mode),
            "Draw Bezier Contour (D) — click points, click 1st point or right-click to close",
            self._tool_group,
            lambda: self.set_tool("draw_bezier"),
        )
        self.btn_paint = make_tool_rail_button(
            render_ui_icon("palette", size=18, dark_mode=dark_mode),
            "Paint Color Slot (P) — click a piece to assign active fabric slot",
            self._tool_group,
            lambda: self.set_tool("paint_slot"),
        )
        for btn in (self.btn_select, self.btn_node, self.btn_draw, self.btn_paint):
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)
        body.addWidget(tool_rail)

        self.canvas = MotifDesignerCanvas(self)
        inspector_scroll, _host, right_layout = build_inspector_scroll(pal, min_width=340)
        self.inspector = MotifInspectorPanel(self)
        right_layout.addWidget(self.inspector)
        inspector_scroll.setWidget(_host)

        self.workspace_splitter = build_studio_splitter(self.canvas, inspector_scroll)
        body.addWidget(self.workspace_splitter, 1)
        outer.addLayout(body, 1)

        # 3. Footer
        footer, footer_layout, self._hint_label, self._zoom_label = build_studio_footer(
            pal,
            initial_hint="Add preset shapes or click Draw Bezier, then Weld, Punch Hole, or Save.",
        )
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.save_btn = QPushButton("Save Motif to Library")
        self.save_btn.setDefault(True)
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.save_btn)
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

        self.canvas.selection_changed.connect(self._sync_selection_from_canvas)
        self.canvas.pieces_edited.connect(self._on_canvas_pieces_edited)
        self.inspector.piece_selection_changed.connect(self._sync_selection_from_list)
        self.inspector.symmetry_changed.connect(self.canvas.set_symmetry_mode)
        self.inspector.slot_selected.connect(self.set_active_slot)
        self.inspector.move_piece_up.connect(lambda: self._shift_z(1))
        self.inspector.move_piece_down.connect(lambda: self._shift_z(-1))
        self.inspector.delete_selected_requested.connect(self.delete_selected_pieces)
        self.inspector.weld_requested.connect(self.weld_selected)
        self.inspector.punch_hole_requested.connect(self.punch_hole_with_selected)
        self.inspector.radial_4_requested.connect(lambda: self.apply_radial_symmetry_to_selected(4))
        self.inspector.radial_8_requested.connect(lambda: self.apply_radial_symmetry_to_selected(8))
        self.inspector.trim_bulk_requested.connect(self.trim_underlap_bulk)

        self._shortcuts = bind_standard_studio_shortcuts(
            self,
            on_undo=self.undo,
            on_redo=self.redo,
            on_fit=self.canvas.fit_view,
            on_zoom_in=lambda: self.canvas.set_zoom(self.canvas.zoom_factor() * 1.15),
            on_zoom_out=lambda: self.canvas.set_zoom(self.canvas.zoom_factor() / 1.15),
        )
        self._shortcuts.extend(
            [
                QShortcut(
                    QKeySequence("V"),
                    self,
                    activated=lambda: self._select_tool_btn(self.btn_select),
                ),
                QShortcut(
                    QKeySequence("N"),
                    self,
                    activated=lambda: self._select_tool_btn(self.btn_node),
                ),
                QShortcut(
                    QKeySequence("D"),
                    self,
                    activated=lambda: self._select_tool_btn(self.btn_draw),
                ),
                QShortcut(
                    QKeySequence("P"),
                    self,
                    activated=lambda: self._select_tool_btn(self.btn_paint),
                ),
                QShortcut(
                    QKeySequence("Delete"),
                    self,
                    activated=self._shortcut_delete_selected,
                ),
                QShortcut(
                    QKeySequence("Backspace"),
                    self,
                    activated=self._shortcut_delete_selected,
                ),
                QShortcut(
                    QKeySequence("Escape"),
                    self,
                    activated=lambda: self._select_tool_btn(self.btn_select),
                ),
                *[
                    QShortcut(
                        QKeySequence(str(slot_num)),
                        self,
                        activated=lambda s=slot_num: self._shortcut_select_slot(s),
                    )
                    for slot_num in range(1, 7)
                ],
            ]
        )

        self._sync_views()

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

    # ------------------------------------------------------------------
    # State & Undo/Redo
    # ------------------------------------------------------------------

    def _push_undo(self) -> None:
        self._undo_stack.append(copy.deepcopy(self._pieces))
        self._redo_stack.clear()

    def _sync_views(self) -> None:
        self.canvas.blockSignals(True)
        self.canvas.set_pieces(copy.deepcopy(self._pieces))
        self.canvas.blockSignals(False)
        self.inspector.refresh_pieces_list(self._pieces, self.canvas.selected_ids())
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
        }
        self._tool_badge.setText(labels.get(tool, "Tool: Select"))
        self.canvas.set_active_tool(tool)

    def set_active_slot(self, slot: int) -> None:
        self._active_slot = max(1, int(slot))
        self.canvas.set_active_slot(self._active_slot)
        btn = self.inspector.slot_buttons.get(self._active_slot)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)

    # ------------------------------------------------------------------
    # Workshop Operations
    # ------------------------------------------------------------------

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
        return AppliqueMotif(
            name=name,
            pieces=copy.deepcopy(self._pieces),
            default_width_in=float(self.inspector.width_spin.value()),
            default_height_in=float(self.inspector.height_spin.value()),
            symmetry_mode=sym,
            is_builtin=False,
        )

    def _on_save(self) -> None:
        if not self._pieces:
            QMessageBox.information(
                self,
                "Empty Motif",
                "Add at least one shape before saving this motif.",
            )
            return
        self._result_motif = self.build_motif_snapshot()
        self.accept()

    def result_motif(self) -> AppliqueMotif | None:
        return copy.deepcopy(self._result_motif) if self._result_motif is not None else None
