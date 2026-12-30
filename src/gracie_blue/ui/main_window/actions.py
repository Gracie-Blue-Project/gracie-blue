from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence

from gracie_blue.models import (
    DisplayUnits,
)
from gracie_blue.operations import (
    RecolorScope,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.icons import render_tool_icon, render_ui_icon
from gracie_blue.ui.main_window.constants import (
    SCOPE_HINTS,
    TOOL_TOOLTIPS,
)


class MainWindowActionsMixin:
    """MainWindowActionsMixin for MainWindow."""

    # ------------------------------------------------------------------
    # Actions, menus, toolbar, status bar
    # ------------------------------------------------------------------

    @staticmethod
    def _set_action_help(action: QAction, tip: str) -> None:
        action.setToolTip(tip)
        action.setStatusTip(tip)

    def _create_actions(self) -> None:
        # File actions
        self.action_start_screen = QAction("&Welcome / Start Screen...", self)
        self._set_action_help(
            self.action_start_screen,
            "Open the Welcome screen to pick quilt presets or recent projects",
        )
        self.action_start_screen.triggered.connect(self.show_start_screen)

        self.action_new = QAction("&New...", self)
        self.action_new.setShortcut(QKeySequence.StandardKey.New)
        self._set_action_help(
            self.action_new, "New Quilt (Ctrl+N) — create a new quilt document with custom size"
        )
        self.action_new.triggered.connect(self._on_file_new)

        self.action_open = QAction("&Open...", self)
        self.action_open.setShortcut(QKeySequence.StandardKey.Open)
        self._set_action_help(
            self.action_open, "Open Quilt (Ctrl+O) — open an existing .gracie quilt file"
        )
        self.action_open.triggered.connect(self._on_file_open)

        self.action_save = QAction("&Save", self)
        self.action_save.setShortcut(QKeySequence.StandardKey.Save)
        self._set_action_help(
            self.action_save, "Save Quilt (Ctrl+S) — save changes to the current .gracie file"
        )
        self.action_save.triggered.connect(self._on_file_save)

        self.action_save_as = QAction("Save &As...", self)
        self.action_save_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self._set_action_help(
            self.action_save_as,
            "Save As (Ctrl+Shift+S) — save a copy of this quilt to a new file",
        )
        self.action_save_as.triggered.connect(self._on_file_save_as)

        self.action_project_spec = QAction("Project &Spec Card…", self)
        self._set_action_help(
            self.action_project_spec,
            "Edit quilt recipient, batting, thread, dates, and care/assembly notes "
            "(saved in .gracie & printed on Pattern Summary PDF)",
        )
        self.action_project_spec.triggered.connect(self._on_edit_project_spec)

        self.action_export_png = QAction("Export &PNG Image...", self)
        self._set_action_help(
            self.action_export_png,
            "Export a high-resolution PNG mockup image of the finished quilt",
        )
        self.action_export_png.triggered.connect(self._on_export_png)

        self.action_export_svg = QAction("Export &SVG Vector...", self)
        self._set_action_help(
            self.action_export_svg,
            "Export a resolution-independent SVG vector illustration of the quilt",
        )
        self.action_export_svg.triggered.connect(self._on_export_svg)

        self.action_export_pdf = QAction("Export 1:1 &Tiled Printable PDF...", self)
        self.action_export_pdf.setShortcut(QKeySequence("Ctrl+P"))
        self._set_action_help(
            self.action_export_pdf,
            "Tiled Printable PDF (Ctrl+P) — export true-scale 1:1 pages with registration marks",
        )
        self.action_export_pdf.triggered.connect(lambda: self._on_export_pdf(default_fpp=False))

        self.action_export_fpp_pdf = QAction("Export &Mirrored FPP Templates PDF...", self)
        self._set_action_help(
            self.action_export_fpp_pdf,
            "Export mirrored 1:1 Foundation Paper Piecing templates with 1/4 in seam allowances",
        )
        self.action_export_fpp_pdf.triggered.connect(lambda: self._on_export_pdf(default_fpp=True))

        self.action_export_applique_pdf = QAction("Export 1:1 &Appliqué Templates (PDF)...", self)
        self._set_action_help(
            self.action_export_applique_pdf,
            "Export 1:1 Appliqué templates (Fusible Mirrored or Needle-Turn) + Placement Key",
        )
        self.action_export_applique_pdf.triggered.connect(self._on_export_applique_pdf)

        self.action_export_specialty_pdf = QAction(
            "Export 1:1 &Curved && Shaped Grid Templates (PDF)...", self
        )
        self._set_action_help(
            self.action_export_specialty_pdf,
            "Export 1:1 cutting templates with seam allowances and registration notches for "
            "Clamshell, Apple Core, Tumbler, Hexagon, Triangle, Diamond, and Wedding Ring grids",
        )
        self.action_export_specialty_pdf.triggered.connect(self._on_export_specialty_templates_pdf)

        self.action_export_shaped_border_pdf = QAction(
            "Export 1:1 Shaped &Border Marking Templates (PDF)...", self
        )
        self._set_action_help(
            self.action_export_shaped_border_pdf,
            "Export 1:1 corner-turn and edge-repeat marking templates for Scalloped, Rounded, "
            "Wavy, or Sawtooth outer borders",
        )
        self.action_export_shaped_border_pdf.triggered.connect(
            self._on_export_shaped_border_templates_pdf
        )

        self.action_export_pattern_pdf = QAction(
            "Export Pattern &Summary && Cutting Guide PDF...", self
        )
        self._set_action_help(
            self.action_export_pattern_pdf,
            "Export a multi-page PDF with quilt overview, yardage table, and WOF cutting diagrams",
        )
        self.action_export_pattern_pdf.triggered.connect(self._on_export_pattern_summary_pdf)

        self.action_export_cutter_sheets = QAction(
            "Export Laser / Digital &Cutter Cut-Sheets (SVG / DXF)...", self
        )
        self._set_action_help(
            self.action_export_cutter_sheets,
            "Nest quilt pieces by fabric onto SVG / AutoCAD DXF cut sheets with seam allowances",
        )
        self.action_export_cutter_sheets.triggered.connect(self._on_export_cutter_sheets)

        self.action_export_portable = QAction(
            "Export Portable &Bundle (.gracie ZIP)...", self
        )
        self._set_action_help(
            self.action_export_portable,
            "Package the quilt and all referenced fabric swatch images into one shareable bundle",
        )
        self.action_export_portable.triggered.connect(self._on_export_portable_bundle)

        self.action_yardage = QAction("&Yardage && Cutting Estimator...", self)
        self.action_yardage.setIcon(render_tool_icon("yardage"))
        self.action_yardage.setIconText("Yardage")
        self.action_yardage.setShortcut(QKeySequence("Ctrl+Y"))
        self._set_action_help(
            self.action_yardage,
            "Yardage & Cutting Estimator (Ctrl+Y) — compute fabric totals, WOF cuts, and shopping",
        )
        self.action_yardage.triggered.connect(self._on_show_yardage)

        self.action_quit = QAction("&Quit", self)
        self.action_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self._set_action_help(self.action_quit, "Quit Gracie Blue (Ctrl+Q)")
        self.action_quit.triggered.connect(self.close)

        # Edit actions (Undo / Redo / Copy / Paste / Scrappy)
        self.action_undo = QAction("&Undo", self)
        self.action_undo.setIcon(render_ui_icon("undo", size=22))
        self.action_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.action_undo.setEnabled(False)
        self._set_action_help(self.action_undo, "Undo (Ctrl+Z) — revert the last canvas change")
        self.action_undo.triggered.connect(self.undo)

        self.action_redo = QAction("&Redo", self)
        self.action_redo.setIcon(render_ui_icon("redo", size=22))
        self.action_redo.setShortcut(QKeySequence("Ctrl+Shift+Z"))
        self.action_redo.setEnabled(False)
        self._set_action_help(
            self.action_redo, "Redo (Ctrl+Shift+Z) — re-apply the last undone change"
        )
        self.action_redo.triggered.connect(self.redo)

        self.action_save_snapshot = QAction("Save History &Snapshot…", self)
        self.action_save_snapshot.setIcon(render_ui_icon("snapshot", size=22))
        self.action_save_snapshot.setShortcut(QKeySequence("Ctrl+Alt+S"))
        self._set_action_help(
            self.action_save_snapshot,
            "Save Snapshot (Ctrl+Alt+S) — pin a named checkpoint in History",
        )
        self.action_save_snapshot.triggered.connect(self._on_save_snapshot_action)

        self.action_clear_history = QAction("Clear History", self)
        self.action_clear_history.setIcon(render_ui_icon("clear", size=22))
        self.action_clear_history.setEnabled(False)
        self._set_action_help(
            self.action_clear_history,
            "Clear History — keep the current state & snapshots and drop older undo steps",
        )
        self.action_clear_history.triggered.connect(self.clear_history)

        self.action_copy_cells = QAction("&Copy Selection", self)
        self.action_copy_cells.setShortcut(QKeySequence.StandardKey.Copy)
        self._set_action_help(
            self.action_copy_cells,
            "Copy (Ctrl+C) — copy selected grid cells, Modular blocks, or Freeform shapes",
        )
        self.action_copy_cells.triggered.connect(self.copy_selected_cells)

        self.action_paste_cells = QAction("&Paste", self)
        self.action_paste_cells.setShortcut(QKeySequence.StandardKey.Paste)
        self.action_paste_cells.setEnabled(False)
        self._set_action_help(
            self.action_paste_cells,
            "Paste (Ctrl+V) — paste copied blocks or shapes onto the active layer",
        )
        self.action_paste_cells.triggered.connect(self.paste_cells)

        self.action_duplicate_freeform = QAction("&Duplicate Selected Block / Shape", self)
        self.action_duplicate_freeform.setShortcut(QKeySequence("Ctrl+D"))
        self._set_action_help(
            self.action_duplicate_freeform,
            "Duplicate (Ctrl+D) — duplicate selected Modular block(s) or Appliqué shape(s)",
        )
        self.action_duplicate_freeform.triggered.connect(self._on_duplicate_selected_freeform)
        self.addAction(self.action_duplicate_freeform)

        self.action_modular_fill_quilt = QAction("Fill Quilt with Block (&Modular)...", self)
        self._set_action_help(
            self.action_modular_fill_quilt,
            "Fill the active Modular quilt layer with the selected block (quilt, brick, or run)",
        )
        self.action_modular_fill_quilt.triggered.connect(
            lambda: self._on_modular_fill_requested("options")
        )

        self.action_modular_fill_row = QAction("Fill &Horizontally (Row Run)", self)
        self._set_action_help(
            self.action_modular_fill_row,
            "Repeat the active or selected block horizontally across the row on a Modular layer",
        )
        self.action_modular_fill_row.triggered.connect(
            lambda: self._on_modular_fill_requested("row")
        )

        self.action_modular_fill_col = QAction("Fill &Vertically (Column Run)", self)
        self._set_action_help(
            self.action_modular_fill_col,
            "Repeat the active or selected block vertically down the column on a Modular layer",
        )
        self.action_modular_fill_col.triggered.connect(
            lambda: self._on_modular_fill_requested("column")
        )

        self.action_convert_to_modular = QAction(
            "&Convert Square Grid to Modular Layout", self
        )
        self._set_action_help(
            self.action_convert_to_modular,
            "Convert the active fixed grid layer to a Modular multi-size layout keeping all blocks",
        )
        self.action_convert_to_modular.triggered.connect(self.convert_active_grid_to_modular)

        self.action_scrappy_randomize = QAction("&Scrappy Randomize Fabrics...", self)
        self._set_action_help(
            self.action_scrappy_randomize,
            "Randomly assign fabrics from your palette, stash, or favorites across quilt cells",
        )
        self.action_scrappy_randomize.triggered.connect(self._on_scrappy_randomize)

        self.action_alternating_layout = QAction("&Alternating A/B Checkerboard Layout...", self)
        self._set_action_help(
            self.action_alternating_layout,
            "Fill the active square grid with alternating Block A and Block B checkerboard rows",
        )
        self.action_alternating_layout.triggered.connect(self._on_alternating_layout)

        self.action_pattern_layout = QAction("Layout &Pattern && Symmetry Studio...", self)
        self._set_action_help(
            self.action_pattern_layout,
            "Fill the grid or selected cells with A/B/C sequences, symmetry, and scrappy pools",
        )
        self.action_pattern_layout.triggered.connect(lambda: self.open_pattern_layout_dialog())

        self.action_sym_pinwheel = QAction("Pinwheel (4-Patch Clockwise Turn)", self)
        self.action_sym_pinwheel.triggered.connect(
            lambda: self.apply_symmetry_to_selection("pinwheel")
        )
        self.action_sym_mirror_h = QAction("Mirror Columns (Book-Fold H)", self)
        self.action_sym_mirror_h.triggered.connect(
            lambda: self.apply_symmetry_to_selection("mirror_h")
        )
        self.action_sym_mirror_v = QAction("Mirror Rows (Book-Fold V)", self)
        self.action_sym_mirror_v.triggered.connect(
            lambda: self.apply_symmetry_to_selection("mirror_v")
        )
        self.action_sym_mirror_4way = QAction("4-Way Pinwheel Mirror (2×2)", self)
        self.action_sym_mirror_4way.triggered.connect(
            lambda: self.apply_symmetry_to_selection("mirror_4way")
        )

        self.action_colorways = QAction("Saved &Colorways...", self)
        self.action_colorways.setIcon(render_tool_icon("colorways"))
        self.action_colorways.setIconText("Colorways")
        self._set_action_help(
            self.action_colorways,
            "Save, rename, duplicate, and compare alternate fabric colorways for this quilt",
        )
        self.action_colorways.triggered.connect(self._on_manage_colorways)

        self.action_compare_colorways = QAction("Compare Colorways &Side-by-Side...", self)
        self._set_action_help(
            self.action_compare_colorways,
            "View saved quilt colorways side-by-side with Grayscale Value Check",
        )
        self.action_compare_colorways.triggered.connect(self.open_colorway_comparison)

        self.action_new_palette = QAction("New Color &Palette...", self)
        self._set_action_help(
            self.action_new_palette,
            "Build a reusable Color Palette from library, stash, quilt, photo, or harmony rules",
        )
        self.action_new_palette.triggered.connect(lambda: self.open_palette_builder())

        self.action_save_quilt_palette = QAction("Save Quilt Colors as Palette...", self)
        self._set_action_help(
            self.action_save_quilt_palette,
            "Capture the active fabrics used on this quilt as a reusable Color Palette",
        )
        self.action_save_quilt_palette.triggered.connect(
            lambda: self.save_current_quilt_as_palette()
        )

        self.action_fussy_cut_mode = QAction("&Fussy Cut Fabric Mode", self)
        self.action_fussy_cut_mode.setIcon(render_tool_icon("fussy_cut"))
        self.action_fussy_cut_mode.setCheckable(True)
        self.action_fussy_cut_mode.setShortcut(QKeySequence("Shift+F"))
        self._set_action_help(
            self.action_fussy_cut_mode,
            "Fussy Cut Mode (Shift+F) — click any patch, appliqué shape, or FPP piece to "
            "position, rotate, mirror, and scale its fabric print",
        )
        self.action_fussy_cut_mode.triggered.connect(self._on_activate_fussy_cut_mode)

        self.action_toggle_colorway = QAction("A/B &Toggle Next Colorway", self)
        self.action_toggle_colorway.setShortcut(QKeySequence("Ctrl+Shift+C"))
        self._set_action_help(
            self.action_toggle_colorway,
            "Next Colorway (Ctrl+Shift+C) — cycle through saved fabric colorways for A/B preview",
        )
        self.action_toggle_colorway.triggered.connect(self.toggle_next_colorway)
        self.addAction(self.action_toggle_colorway)

        self.action_quilting_overlay = QAction("&Quilting / Stitching Preview...", self)
        self._set_action_help(
            self.action_quilting_overlay,
            "Preview matchstick, crosshatch, echo, or stipple quilting lines over your quilt top",
        )
        self.action_quilting_overlay.triggered.connect(self._on_quilting_overlay)

        # View actions
        self.action_zoom_in = QAction("Zoom &In", self)
        self.action_zoom_in.setIcon(render_ui_icon("zoom_in", size=22))
        self.action_zoom_in.setShortcut(QKeySequence.StandardKey.ZoomIn)
        self._set_action_help(
            self.action_zoom_in, "Zoom In (Ctrl++) — magnify the quilt canvas for detail work"
        )
        self.action_zoom_in.triggered.connect(self.canvas.zoom_in)

        self.action_zoom_out = QAction("Zoom &Out", self)
        self.action_zoom_out.setIcon(render_ui_icon("zoom_out", size=22))
        self.action_zoom_out.setShortcut(QKeySequence.StandardKey.ZoomOut)
        self._set_action_help(
            self.action_zoom_out, "Zoom Out (Ctrl+-) — step back to see more of the overall quilt"
        )
        self.action_zoom_out.triggered.connect(self.canvas.zoom_out)

        self.action_fit_view = QAction("&Fit to View", self)
        self.action_fit_view.setIcon(render_ui_icon("zoom_fit", size=22))
        self.action_fit_view.setShortcut(QKeySequence("Ctrl+0"))
        self._set_action_help(
            self.action_fit_view, "Fit Quilt to View (Ctrl+0) — center and scale the entire quilt"
        )
        self.action_fit_view.triggered.connect(self.canvas.fit_quilt_in_view)

        self.action_toggle_grid = QAction("Show &Grid Lines", self)
        self.action_toggle_grid.setCheckable(True)
        self.action_toggle_grid.setChecked(True)
        self._set_action_help(
            self.action_toggle_grid, "Show or hide empty cell guide lines on grid layers"
        )
        self.action_toggle_grid.toggled.connect(self.canvas.set_show_grid_lines)

        self.action_toggle_seams = QAction("Show &Seam Lines", self)
        self.action_toggle_seams.setIcon(render_tool_icon("seams"))
        self.action_toggle_seams.setCheckable(True)
        self.action_toggle_seams.setChecked(True)
        self._set_action_help(
            self.action_toggle_seams,
            "Toggle dark seam lines off for a soft finished-quilt preview",
        )
        self.action_toggle_seams.toggled.connect(self.canvas.set_show_seam_lines)

        self.action_toggle_fpp_numbers = QAction("Show &FPP Piece Numbers", self)
        self.action_toggle_fpp_numbers.setCheckable(True)
        self.action_toggle_fpp_numbers.setChecked(True)
        self._set_action_help(
            self.action_toggle_fpp_numbers,
            "Show or hide FPP section and piece sewing labels (A1, A2…) on the canvas",
        )
        self.action_toggle_fpp_numbers.toggled.connect(self.canvas.set_show_fpp_numbers)

        self.action_toggle_rulers = QAction("Show &Rulers", self)
        self.action_toggle_rulers.setCheckable(True)
        self.action_toggle_rulers.setChecked(True)
        self._set_action_help(
            self.action_toggle_rulers, "Show or hide the synchronized top and left canvas rulers"
        )
        self.action_toggle_rulers.toggled.connect(self.canvas_container.set_rulers_visible)

        self.action_toggle_grayscale = QAction("&Grayscale / Value Check", self)
        self.action_toggle_grayscale.setIcon(render_tool_icon("grayscale"))
        self.action_toggle_grayscale.setCheckable(True)
        self.action_toggle_grayscale.setChecked(False)
        self.action_toggle_grayscale.setShortcut(QKeySequence("Ctrl+Shift+G"))
        self._set_action_help(
            self.action_toggle_grayscale,
            "Grayscale Value Check (Ctrl+Shift+G) — inspect light/medium/dark fabric contrast",
        )
        self.action_toggle_grayscale.toggled.connect(self.canvas.set_grayscale_mode)

        self.action_toggle_realism = QAction("Fabric && Seam &Realism", self)
        self.action_toggle_realism.setCheckable(True)
        self.action_toggle_realism.setChecked(False)
        self.action_toggle_realism.setShortcut(QKeySequence("Ctrl+Shift+T"))
        self._set_action_help(
            self.action_toggle_realism,
            "Fabric & Seam Realism (Ctrl+Shift+T) — preview cotton weave texture, "
            "pressed-seam bevels, and stitch dimple shadows",
        )
        self.action_toggle_realism.toggled.connect(self.canvas.set_fabric_realism)

        self.units_action_group = QActionGroup(self)
        self.units_action_group.setExclusive(True)
        self.unit_actions: dict[DisplayUnits, QAction] = {}
        for u_label, u_code in (
            ("Inches (in)", "in"),
            ("Millimeters (mm)", "mm"),
            ("Centimeters (cm)", "cm"),
        ):
            u_act = QAction(u_label, self)
            u_act.setCheckable(True)
            u_act.setData(u_code)
            self._set_action_help(
                u_act, f"Display rulers and inspector measurements in {u_label}"
            )
            u_act.triggered.connect(lambda _c=False, code=u_code: self.set_display_units(code))
            self.units_action_group.addAction(u_act)
            self.unit_actions[u_code] = u_act  # type: ignore[index]
        self.unit_actions["in"].setChecked(True)

        # Layer & Library actions
        self.action_add_layer = QAction("New &Grid Layer", self)
        self.action_add_layer.setShortcut(QKeySequence("Ctrl+Shift+N"))
        self._set_action_help(
            self.action_add_layer,
            "New Grid Layer (Ctrl+Shift+N) — add a new square quilt block grid layer",
        )
        self.action_add_layer.triggered.connect(lambda: self.add_grid_layer())

        self.action_duplicate_layer = QAction("&Duplicate Layer", self)
        self.action_duplicate_layer.setShortcut(QKeySequence("Ctrl+J"))
        self._set_action_help(
            self.action_duplicate_layer,
            "Duplicate Layer (Ctrl+J) — create an independent copy of the active layer above it",
        )
        self.action_duplicate_layer.triggered.connect(self._on_duplicate_active_layer)

        self.action_add_custom_grid = QAction("Add &Custom Grid Layer...", self)
        self._set_action_help(
            self.action_add_custom_grid,
            "Add a custom Square, On-Point, Hexagon, Diamond, Triangle, or Wedding Ring grid",
        )
        self.action_add_custom_grid.triggered.connect(self._on_add_custom_grid_layer)

        self.action_add_border = QAction("Add &Border Layer...", self)
        self.action_add_border.setIcon(render_tool_icon("add_border"))
        self.action_add_border.setShortcut(QKeySequence("Ctrl+Shift+B"))
        self._set_action_help(
            self.action_add_border,
            "Add Border Layer (Ctrl+Shift+B) — frame your quilt with solid or pieced borders",
        )
        self.action_add_border.triggered.connect(self._on_add_border_layer)

        self.action_add_freeform = QAction("Add &Freeform Layer", self)
        self.action_add_freeform.setShortcut(QKeySequence("Ctrl+Shift+F"))
        self._set_action_help(
            self.action_add_freeform,
            "Add Freeform Layer (Ctrl+Shift+F) — layer for appliqué shapes and floating blocks",
        )
        self.action_add_freeform.triggered.connect(lambda: self.add_freeform_layer())

        self.action_add_reference = QAction("Add &Reference Tracing Image...", self)
        self.action_add_reference.setShortcut(QKeySequence("Ctrl+Shift+R"))
        self._set_action_help(
            self.action_add_reference,
            "Add Reference Image (Ctrl+Shift+R) — import a translucent image underlay to trace",
        )
        self.action_add_reference.triggered.connect(self._on_add_reference_layer)

        self.action_add_fpp = QAction("Add F&PP Section Layer...", self)
        self.action_add_fpp.setShortcut(QKeySequence("Ctrl+Shift+P"))
        self._set_action_help(
            self.action_add_fpp,
            "Add FPP Layer (Ctrl+Shift+P) — create a numbered Foundation Paper Piecing section",
        )
        self.action_add_fpp.triggered.connect(self._on_add_fpp_layer)

        self.action_import_svg_applique = QAction("Import &SVG as Appliqué...", self)
        self._set_action_help(
            self.action_import_svg_applique,
            "Import an SVG motif or silhouette onto the active Appliqué layer",
        )
        self.action_import_svg_applique.triggered.connect(self._on_import_svg_applique)

        self.action_add_text_applique = QAction("Add &Text / Monogram Appliqué...", self)
        self._set_action_help(
            self.action_add_text_applique,
            "Create fabric-filled text or monogram appliqué shapes in any installed font",
        )
        self.action_add_text_applique.triggered.connect(self._on_add_text_applique)

        self.action_add_fabric = QAction("Import / Add &Fabric Swatch...", self)
        self._set_action_help(
            self.action_add_fabric,
            "Add a new solid fabric or import and calibrate a fabric swatch image",
        )
        self.action_add_fabric.triggered.connect(self._on_add_fabric)

        self.action_fabric_manager = QAction("Fabric &Library Studio…", self)
        self.action_fabric_manager.setIcon(render_tool_icon("fabric_manager"))
        self.action_fabric_manager.setIconText("Fabrics")
        self.action_fabric_manager.setShortcut(QKeySequence("Ctrl+Shift+L"))
        self._set_action_help(
            self.action_fabric_manager,
            "Fabric Library Studio (Ctrl+Shift+L) — browse, edit, compare, clean up, "
            "and delete fabrics",
        )
        self.action_fabric_manager.triggered.connect(lambda: self.open_fabric_manager(None))

        self.action_batch_import_fabrics = QAction(
            "&Batch Import Fabrics (Folder / Solids CSV)...", self
        )
        self._set_action_help(
            self.action_batch_import_fabrics,
            "Bulk-import a folder of swatch photos or a CSV/JSON solids color card",
        )
        self.action_batch_import_fabrics.triggered.connect(self._on_batch_import_fabrics)

        self.action_design_block = QAction("&Design New Block...", self)
        self.action_design_block.setIcon(render_tool_icon("design_block"))
        self.action_design_block.setIconText("Blocks")
        self.action_design_block.setShortcut(QKeySequence("Ctrl+B"))
        self._set_action_help(
            self.action_design_block,
            "Design New Block (Ctrl+B) — open the Block Designer with straight & curved seams",
        )
        self.action_design_block.triggered.connect(self._on_design_new_block)

        self.action_fpp_designer = QAction("&FPP Designer Workshop…", self)
        self.action_fpp_designer.setIcon(render_tool_icon("fpp_designer"))
        self.action_fpp_designer.setIconText("FPP")
        self.action_fpp_designer.setShortcut(QKeySequence("Ctrl+Alt+F"))
        self._set_action_help(
            self.action_fpp_designer,
            "FPP Designer Workshop (Ctrl+Alt+F) — draft multi-section paper-pieced patterns",
        )
        self.action_fpp_designer.triggered.connect(self.open_fpp_designer)

        self.action_duplicate_fpp = QAction("&Duplicate Selected FPP Pattern", self)
        self._set_action_help(
            self.action_duplicate_fpp,
            "Create an editable copy of the currently selected FPP pattern in your FPP Library",
        )
        self.action_duplicate_fpp.triggered.connect(self._on_duplicate_selected_fpp_pattern)

        self.action_import_fpp_pack = QAction("Import FPP Pack (.graciefpp)…", self)
        self._set_action_help(
            self.action_import_fpp_pack,
            "Import shared Foundation Paper Piecing patterns into your FPP Library",
        )
        self.action_import_fpp_pack.triggered.connect(self._on_import_fpp_pack)

        self.action_export_fpp_pack = QAction("Export Custom FPP Patterns (.graciefpp)…", self)
        self._set_action_help(
            self.action_export_fpp_pack,
            "Export your custom FPP Library patterns into a shareable .graciefpp pack",
        )
        self.action_export_fpp_pack.triggered.connect(self._on_export_fpp_pack)

        self.action_edit_block = QAction("&Edit / Duplicate Selected Block...", self)
        self._set_action_help(
            self.action_edit_block,
            "Open the currently selected block in the Block Designer to modify or duplicate it",
        )
        self.action_edit_block.triggered.connect(self._on_edit_selected_block)

        self.action_save_selection_block = QAction("Save &Selection as Block...", self)
        self.action_save_selection_block.setEnabled(False)
        self._set_action_help(
            self.action_save_selection_block,
            "Combine the currently selected grid cells into a single reusable custom block",
        )
        self.action_save_selection_block.triggered.connect(self._on_save_selection_as_block)

        self.action_import_svg_block = QAction("Import Block from &SVG...", self)
        self._set_action_help(
            self.action_import_svg_block,
            "Import closed vector paths from an SVG file as a custom quilt block",
        )
        self.action_import_svg_block.triggered.connect(self._on_import_svg_block)

        self.action_import_block_pack = QAction("Import Block &Pack (.gracieblock)...", self)
        self._set_action_help(
            self.action_import_block_pack,
            "Import shared custom blocks from a .gracieblock pack into your library",
        )
        self.action_import_block_pack.triggered.connect(self._on_import_block_pack)

        self.action_import_quilt_blocks = QAction("Import Blocks from &Quilt (.gracie)...", self)
        self._set_action_help(
            self.action_import_quilt_blocks,
            "Extract custom blocks from another .gracie quilt file into your library",
        )
        self.action_import_quilt_blocks.triggered.connect(self._on_import_quilt_blocks)

        self.action_export_block_pack = QAction("E&xport Custom Blocks (.gracieblock)...", self)
        self._set_action_help(
            self.action_export_block_pack,
            "Export your custom library blocks to a shareable .gracieblock pack",
        )
        self.action_export_block_pack.triggered.connect(self._on_export_block_pack)

        self.action_motif_designer = QAction("Appliqué &Motif Designer...", self)
        self.action_motif_designer.setIcon(render_tool_icon("motif_designer"))
        self.action_motif_designer.setIconText("Motifs")
        self.action_motif_designer.setShortcut(QKeySequence("Ctrl+Alt+M"))
        self._set_action_help(
            self.action_motif_designer,
            "Appliqué Motif Designer Workshop (Ctrl+Alt+M) — craft layered Bezier motifs",
        )
        self.action_motif_designer.triggered.connect(lambda: self.open_motif_designer())

        self.action_import_motif_pack = QAction("Import Appliqué Motifs (.graciemotif)...", self)
        self._set_action_help(
            self.action_import_motif_pack,
            "Import reusable appliqué motifs from a .graciemotif pack into your library",
        )
        self.action_import_motif_pack.triggered.connect(self.import_motifs_pack_dialog)

        self.action_export_motif_pack = QAction("Export Appliqué Motifs (.graciemotif)...", self)
        self._set_action_help(
            self.action_export_motif_pack,
            "Export your appliqué motif library to a shareable .graciemotif pack",
        )
        self.action_export_motif_pack.triggered.connect(self.export_motifs_pack_dialog)

        self.action_manage_stash = QAction("Personal Fabric &Stash...", self)
        self._set_action_help(
            self.action_manage_stash,
            "Manage owned yardage, fat quarters, charm packs, jelly rolls, and remnants",
        )
        self.action_manage_stash.triggered.connect(lambda: self._on_manage_stash(None))

        self.action_check_fabric_inbox = QAction("Check Fabric &Inbox Folder...", self)
        self._set_action_help(
            self.action_check_fabric_inbox,
            "Open Batch Import pre-loaded with your watched phone/scanner fabric inbox folder",
        )
        self.action_check_fabric_inbox.triggered.connect(self._on_check_fabric_inbox)

        self.action_stash_planner = QAction("Smart Stash &Matcher && Planner...", self)
        self.action_stash_planner.setIcon(render_tool_icon("stash_planner"))
        self.action_stash_planner.setIconText("Stash")
        self.action_stash_planner.setShortcut(QKeySequence("Ctrl+Shift+M"))
        self._set_action_help(
            self.action_stash_planner,
            "Smart Stash Matcher (Ctrl+Shift+M) — find eligible stash fabrics, backing & precuts",
        )
        self.action_stash_planner.triggered.connect(lambda: self._on_open_stash_planner(0))

        self.action_auto_color_stash = QAction("&Auto-Color From My Stash...", self)
        self._set_action_help(
            self.action_auto_color_stash,
            "Generate feasible quilt colorways matched strictly to fabrics in your personal stash",
        )
        self.action_auto_color_stash.triggered.connect(lambda: self._on_open_stash_planner(1))

        self.action_precut_calculator = QAction('Precut "&What Can I Make?" Calculator...', self)
        self._set_action_help(
            self.action_precut_calculator,
            "Suggest buildable quilt layouts from Charm Packs, Layer Cakes, Jelly Rolls, and FQs",
        )
        self.action_precut_calculator.triggered.connect(lambda: self._on_open_stash_planner(3))

        self.action_preflight_check = QAction("Quilt Pre-&Flight Readiness Check...", self)
        self._set_action_help(
            self.action_preflight_check,
            "Run readiness check (unassigned fabrics, overlaps, borders, FPP, stash)",
        )
        self.action_preflight_check.triggered.connect(self.open_preflight_check)

        self.action_hero_palette = QAction("Extract Palette From &Hero Print...", self)
        self.action_hero_palette.setIcon(render_tool_icon("hero_palette"))
        self.action_hero_palette.setIconText("Hero")
        self._set_action_help(
            self.action_hero_palette,
            "Extract dominant colors from the selected fabric and suggest matching solids",
        )
        self.action_hero_palette.triggered.connect(
            lambda: self._on_extract_hero_palette(self.palette.selected_fabric())
        )

        self.action_match_sketch_colors = QAction("Match &Sketch Colors to Real Fabrics...", self)
        self._set_action_help(
            self.action_match_sketch_colors,
            "Find closest real library or stash fabrics for all sketch colors used on the quilt",
        )
        self.action_match_sketch_colors.triggered.connect(self._on_match_quilt_sketch_colors)

        self.action_photo_to_quilt = QAction("&Photo-to-Quilt Studio…", self)
        self.action_photo_to_quilt.setIcon(render_tool_icon("photo_quilt"))
        self.action_photo_to_quilt.setIconText("Photo")
        self._set_action_help(
            self.action_photo_to_quilt,
            "Photo-to-Quilt Studio — convert a photo into a Mosaic/HST Quilt or FPP pattern",
        )
        self.action_photo_to_quilt.triggered.connect(self.open_photo_to_quilt_studio)

        # Studio Theme, Workspace, Snap Guides & Help actions (Milestone 11)
        self.theme_action_group = QActionGroup(self)
        self.theme_action_group.setExclusive(True)
        self.action_theme_light = QAction("&Light Studio", self)
        self.action_theme_light.setCheckable(True)
        self.action_theme_light.setChecked(True)
        self._set_action_help(
            self.action_theme_light, "Switch to the neutral Light Studio interface theme"
        )
        self.action_theme_light.triggered.connect(lambda: self.apply_theme("light"))
        self.theme_action_group.addAction(self.action_theme_light)

        self.action_theme_dark = QAction("&Dark Studio", self)
        self.action_theme_dark.setCheckable(True)
        self._set_action_help(
            self.action_theme_dark, "Switch to the color-neutral Dark Studio interface theme"
        )
        self.action_theme_dark.triggered.connect(lambda: self.apply_theme("dark"))
        self.theme_action_group.addAction(self.action_theme_dark)

        self.action_ws_design = QAction("&Design (Default)", self)
        self._set_action_help(
            self.action_ws_design,
            "Restore standard 2-stack left and right tabbable studio panels",
        )
        self.action_ws_design.triggered.connect(lambda: self.apply_workspace("design"))

        self.action_ws_compact = QAction("&Compact (Single Rail)", self)
        self._set_action_help(
            self.action_ws_compact,
            "Stack all left panels and all right panels into one full-height tab rail per side",
        )
        self.action_ws_compact.triggered.connect(lambda: self.apply_workspace("compact"))

        self.action_ws_wide = QAction("&Wide / Dual Column", self)
        self._set_action_help(
            self.action_ws_wide,
            "Place Layers/History side-by-side next to Inspector/Transform on wide displays",
        )
        self.action_ws_wide.triggered.connect(lambda: self.apply_workspace("wide"))

        self.action_ws_color_value = QAction("Color && &Value Check", self)
        self._set_action_help(
            self.action_ws_color_value,
            "Enable grayscale mode and hide grid lines to evaluate fabric contrast",
        )
        self.action_ws_color_value.triggered.connect(lambda: self.apply_workspace("color_value"))

        self.action_ws_canvas_focus = QAction("&Design Wall Mode (Canvas Focus)", self)
        self.action_ws_canvas_focus.setCheckable(True)
        self.action_ws_canvas_focus.setShortcut(QKeySequence(Qt.Key.Key_Tab))
        self._set_action_help(
            self.action_ws_canvas_focus,
            "Design Wall Mode (Tab / Esc) — hide panels, toolbars & rulers for full-wall viewing",
        )
        self.action_ws_canvas_focus.triggered.connect(self.toggle_canvas_focus)
        self.addAction(self.action_ws_canvas_focus)

        self.action_ws_save_layout = QAction("&Save Current Layout…", self)
        self._set_action_help(
            self.action_ws_save_layout,
            "Save your current panel arrangement and view settings as a reusable workspace",
        )
        self.action_ws_save_layout.triggered.connect(self.prompt_save_workspace_layout)

        self.action_ws_manage_layouts = QAction("&Manage Saved Layouts…", self)
        self._set_action_help(
            self.action_ws_manage_layouts,
            "Load, overwrite, rename, or delete saved custom workspace layouts",
        )
        self.action_ws_manage_layouts.triggered.connect(self.open_manage_workspaces_dialog)

        self.action_ws_reset_layout = QAction("&Reset Layout to Default", self)
        self._set_action_help(
            self.action_ws_reset_layout,
            "Restore all studio panels to the default Design tab arrangement",
        )
        self.action_ws_reset_layout.triggered.connect(self.reset_workspace_layout)

        self.action_toggle_snap_guides = QAction("Alignment &Snap Guides", self)
        self.action_toggle_snap_guides.setCheckable(True)
        self.action_toggle_snap_guides.setChecked(True)
        self._set_action_help(
            self.action_toggle_snap_guides,
            "Show magnetic alignment guides when dragging freeform shapes and floating blocks",
        )
        self.action_toggle_snap_guides.toggled.connect(self.canvas.set_snap_guides_enabled)

        self.action_user_guide = QAction("&User Guide...", self)
        self.action_user_guide.setShortcut(QKeySequence("F1"))
        self._set_action_help(
            self.action_user_guide,
            "User Guide (F1) — open the searchable built-in Gracie Blue documentation",
        )
        self.action_user_guide.triggered.connect(self.show_user_guide)
        self.addAction(self.action_user_guide)

        self.action_shortcuts = QAction("&Keyboard Shortcuts...", self)
        self.action_shortcuts.setShortcut(QKeySequence("?"))
        self._set_action_help(
            self.action_shortcuts,
            "Keyboard Shortcuts (?) — open the searchable shortcut cheat-sheet",
        )
        self.action_shortcuts.triggered.connect(self.show_shortcuts)
        self.addAction(self.action_shortcuts)

        self.action_about = QAction("&About Gracie Blue...", self)
        self._set_action_help(
            self.action_about,
            "About Gracie Blue — view version and application information",
        )
        self.action_about.triggered.connect(self.show_about)

        # Settings menu actions
        self.action_settings = QAction("&Preferences && Settings...", self)
        self.action_settings.setShortcut(QKeySequence("Ctrl+,"))
        self._set_action_help(
            self.action_settings,
            "Preferences & Settings (Ctrl+,) — configure startup, canvas defaults, and autosave",
        )
        self.action_settings.triggered.connect(self.show_settings)
        self.addAction(self.action_settings)

        self.action_welcome_on_startup = QAction("Show &Welcome Screen on Startup", self)
        self.action_welcome_on_startup.setCheckable(True)
        self.action_welcome_on_startup.setChecked(True)
        self._set_action_help(
            self.action_welcome_on_startup,
            "Show the Welcome & Start Screen automatically when Gracie Blue launches",
        )
        self.action_welcome_on_startup.toggled.connect(self._on_welcome_startup_toggled)

        self.action_autosave_enabled = QAction("Enable Periodic &Autosave", self)
        self.action_autosave_enabled.setCheckable(True)
        self.action_autosave_enabled.setChecked(True)
        self._set_action_help(
            self.action_autosave_enabled,
            "Automatically save crash-recovery backups in the background",
        )
        self.action_autosave_enabled.toggled.connect(self._on_autosave_toggled)

        # Tool actions
        self.tool_action_group = QActionGroup(self)
        self.tool_action_group.setExclusive(True)

        self.action_tool_place = self._make_tool_action(
            "Place Block", CanvasTool.PLACE_BLOCK, "B"
        )
        self.action_tool_rotate = self._make_tool_action(
            "Rotate / Flip", CanvasTool.ROTATE, "R"
        )
        self.action_tool_recolor = self._make_tool_action(
            "Recolor", CanvasTool.RECOLOR, "G"
        )
        self.action_tool_eyedropper = self._make_tool_action(
            "Eyedropper", CanvasTool.EYEDROPPER, "I"
        )
        self.action_tool_clear = self._make_tool_action(
            "Clear Cell", CanvasTool.CLEAR_CELL, "E"
        )
        self.action_tool_select = self._make_tool_action(
            "Select / Move", CanvasTool.SELECT_CELLS, "V"
        )
        self.action_tool_freeform = self._make_tool_action(
            "Freeform / Appliqué", CanvasTool.DRAW_FREEFORM, "P"
        )
        self.action_tool_pan = self._make_tool_action("Hand / Pan", CanvasTool.PAN, "H")
        self.action_tool_measure = self._make_tool_action(
            "Tape Measure", CanvasTool.MEASURE, "M"
        )

        # Recolor scope actions (Patch / Block / Layer / All Layers)
        self.scope_action_group = QActionGroup(self)
        self.scope_action_group.setExclusive(True)

        self.action_scope_patch = self._make_scope_action("Patch", RecolorScope.PATCH, "1")
        self.action_scope_block = self._make_scope_action("Block", RecolorScope.BLOCK, "2")
        self.action_scope_layer = self._make_scope_action("Layer", RecolorScope.LAYER, "3")
        self.action_scope_all = self._make_scope_action(
            "All Layers", RecolorScope.ALL_LAYERS, "4"
        )

    def _make_tool_action(self, label: str, tool: CanvasTool, shortcut: str) -> QAction:
        action = QAction(render_tool_icon(tool.value), label, self)
        action.setCheckable(True)
        action.setShortcut(QKeySequence(shortcut))
        self._set_action_help(action, TOOL_TOOLTIPS.get(tool, f"{label} ({shortcut})"))
        action.setData(tool)
        action.triggered.connect(lambda _checked=False, t=tool: self.set_tool(t))
        self.tool_action_group.addAction(action)
        return action

    def _make_scope_action(self, label: str, scope: RecolorScope, shortcut: str) -> QAction:
        action = QAction(label, self)
        action.setCheckable(True)
        action.setShortcut(QKeySequence(shortcut))
        self._set_action_help(action, f"{SCOPE_HINTS[scope]} ({shortcut})")
        action.setData(scope)
        action.triggered.connect(lambda _checked=False, s=scope: self.set_recolor_scope(s))
        self.scope_action_group.addAction(action)
        self.addAction(action)
        return action
