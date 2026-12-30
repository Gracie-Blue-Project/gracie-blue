from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)

from gracie_blue.models import (
    FreeformLayer,
    GridLayer,
)
from gracie_blue.operations import (
    CutSheetConfig,
    NestedCutPlan,
    PreflightReport,
    QuiltYardageReport,
    estimate_yardage,
)
from gracie_blue.storage import (
    PdfPageSizeName,
    export_applique_templates_pdf,
    export_cutter_sheets,
    export_pattern_summary_pdf,
    export_quilt_png,
    export_quilt_svg,
    export_shaped_border_templates_pdf,
    export_specialty_templates_pdf,
    export_tiled_pdf,
    save_portable_project,
)
from gracie_blue.ui.applique_dialogs import (
    ExportAppliquePdfDialog,
)
from gracie_blue.ui.block_designer import SVG_FILE_FILTER
from gracie_blue.ui.cutter_export_dialog import (
    ExportCutterSheetsDialog,
)
from gracie_blue.ui.dialogs import (
    ExportPdfDialog,
    ProjectSpecDialog,
    YardageDialog,
)
from gracie_blue.ui.main_window.constants import (
    GRACIE_FILE_FILTER,
)
from gracie_blue.ui.preflight_dialog import PreflightCheckDialog


class MainWindowExportMixin:
    """MainWindowExportMixin for MainWindow."""

    def _on_export_applique_pdf(self) -> None:
        piece_count = sum(
            len(layer.polygons)
            for layer in self._document.layers
            if layer.visible and isinstance(layer, FreeformLayer)
        )
        if piece_count == 0:
            QMessageBox.information(
                self,
                "No Appliqué Shapes",
                "Add one or more appliqué shapes (Stamp, Draw, SVG, or Text) on a visible "
                "Freeform Appliqué layer before exporting 1:1 Appliqué templates.",
            )
            return
        dlg = ExportAppliquePdfDialog(piece_count=piece_count, parent=self)
        if dlg.exec() != ExportAppliquePdfDialog.DialogCode.Accepted:
            return
        cfg = dlg.build_config()
        default_name = f"{self._document.name}_applique_templates.pdf"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export 1:1 Appliqué Templates (PDF)",
            default_name,
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        target = Path(selected)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        try:
            pages = export_applique_templates_pdf(
                self._document,
                target,
                mode=cfg["mode"],  # type: ignore[arg-type]
                turn_under_in=float(cfg["turn_under_in"]),  # type: ignore[arg-type]
                page_size=cfg["page_size"],  # type: ignore[arg-type]
                include_placement_key=bool(cfg["include_placement_key"]),
                include_color_fills=bool(cfg["include_color_fills"]),
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Export Failed",
                f"Could not export Appliqué templates PDF:\n{exc}",
            )
            return
        self.statusBar().showMessage(
            f"Exported 1:1 Appliqué templates ({pages} page(s)) to {target.name}",
            4000,
        )

    def _on_export_specialty_templates_pdf(self) -> None:
        from gracie_blue.geometry import TEMPLATE_GRID_TYPES

        has_template_grid = any(
            layer.visible
            and isinstance(layer, GridLayer)
            and layer.grid_spec.grid_type in TEMPLATE_GRID_TYPES
            for layer in self._document.layers
        )
        if not has_template_grid:
            QMessageBox.information(
                self,
                "No Curved or Shaped Grid Layers",
                "Add or show a Clamshell, Apple Core, Tumbler, Hexagon, Triangle, Diamond, or "
                "Double Wedding Ring grid layer before exporting 1:1 cutting templates.",
            )
            return
        default_name = f"{self._document.name}_cutting_templates.pdf"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export 1:1 Curved & Shaped Grid Templates (PDF)",
            default_name,
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        target = Path(selected)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        try:
            pages = export_specialty_templates_pdf(self._document, target)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Export Failed",
                f"Could not export cutting templates PDF:\n{exc}",
            )
            return
        self.statusBar().showMessage(
            f"Exported 1:1 curved & shaped grid templates ({pages} page(s)) to {target.name}",
            4000,
        )

    def _on_export_shaped_border_templates_pdf(self) -> None:
        from gracie_blue.geometry import outermost_shaped_border_layer

        if outermost_shaped_border_layer(self._document) is None:
            QMessageBox.information(
                self,
                "No Shaped Outer Border",
                "Set the outermost Border layer's Outer Edge to Scalloped, Rounded Corners, "
                "Wavy / Swag, or Sawtooth / Prairie-Point before exporting 1:1 border templates.",
            )
            return
        default_name = f"{self._document.name}_border_templates.pdf"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export 1:1 Shaped Border Marking Templates (PDF)",
            default_name,
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        target = Path(selected)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        try:
            pages = export_shaped_border_templates_pdf(self._document, target)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Export Failed",
                f"Could not export shaped border templates PDF:\n{exc}",
            )
            return
        self.statusBar().showMessage(
            f"Exported 1:1 shaped border marking templates ({pages} page(s)) to {target.name}",
            4000,
        )

    def export_pattern_summary(
        self,
        path: Path | str,
        *,
        page_size: PdfPageSizeName = "letter",
        waste_factor: float = 1.15,
    ) -> int:
        pages = export_pattern_summary_pdf(
            self._document,
            path,
            page_size=page_size,
            waste_factor=waste_factor,
        )
        self.statusBar().showMessage(
            f"Exported Pattern Summary PDF ({pages} page(s)) to {Path(path).name}", 3500
        )
        return pages

    def _on_export_pattern_summary_pdf(self) -> None:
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
        try:
            self.export_pattern_summary(
                selected,
                page_size=self.preferences.default_pdf_page_size,
                waste_factor=1.0 + self.preferences.default_waste_buffer_pct / 100.0,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Pattern PDF Export Failed", str(exc))

    def estimate_current_yardage(
        self,
        *,
        waste_factor: float = 1.15,
        include_hidden: bool = False,
    ) -> QuiltYardageReport:
        return estimate_yardage(
            self._document,
            waste_factor=waste_factor,
            include_hidden=include_hidden,
        )

    def _jump_to_layer_from_dialog(self, layer_id: str) -> None:
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return
        self.select_active_layer(layer_id)
        if hasattr(self, "properties_dock"):
            self.properties_dock.show()
            self.properties_dock.raise_()
        self.statusBar().showMessage(f"Selected layer: {layer.name}", 2500)

    def open_preflight_check(self) -> PreflightReport:
        """Open the non-blocking Quilt Pre-Flight Readiness Check dialog."""
        dialog = PreflightCheckDialog(
            self._document,
            library_repo=self._library_repo,
            parent=self,
        )

        def _jump_and_close(layer_id: str) -> None:
            self._jump_to_layer_from_dialog(layer_id)
            dialog.accept()

        dialog.jump_to_layer_requested.connect(_jump_and_close)
        dialog.exec()
        return dialog.report()

    def export_cutter_cut_sheets(
        self,
        output_dir: Path | str,
        *,
        config: CutSheetConfig | None = None,
        formats: tuple[str, ...] = ("svg", "dxf"),
    ) -> tuple[NestedCutPlan, list[Path]]:
        """Generate nested 2D SVG/DXF cut sheets in ``output_dir`` for laser/digital cutters."""
        plan, files = export_cutter_sheets(
            self._document,
            output_dir,
            config=config,
            formats=formats,
        )
        self.statusBar().showMessage(
            f"Exported {len(files)} cutter file(s) across {len(plan.sheets)} sheet(s)", 4000
        )
        return (plan, files)

    def _on_export_cutter_sheets(self) -> None:
        dlg = ExportCutterSheetsDialog(
            self._document,
            library_repo=self._library_repo,
            parent=self,
        )

        def _jump_and_close(layer_id: str) -> None:
            self._jump_to_layer_from_dialog(layer_id)
            dlg.reject()

        dlg.jump_to_layer_requested.connect(_jump_and_close)
        if dlg.exec() != ExportCutterSheetsDialog.DialogCode.Accepted:
            return
        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Output Folder for Cutter SVG / DXF Sheets",
            str(Path.home()),
        )
        if not folder:
            return
        try:
            self.export_cutter_cut_sheets(
                folder,
                config=dlg.build_config(),
                formats=dlg.selected_formats(),
            )
        except Exception as exc:
            QMessageBox.critical(self, "Cutter Export Failed", str(exc))

    def _on_edit_project_spec(self) -> None:
        dialog = ProjectSpecDialog(self._document, parent=self)
        if dialog.exec() == ProjectSpecDialog.DialogCode.Accepted:
            if dialog.apply_to_document():
                self._mark_modified("Update Project Spec Card")
                self.statusBar().showMessage("Updated Project Spec Card.", 2500)

    def _on_show_yardage(self) -> None:
        dialog = YardageDialog(
            self._document,
            parent=self,
            library_repo=self._library_repo,
        )
        dialog.waste_spin.setValue(self.preferences.default_waste_buffer_pct)
        dialog.stash_changed.connect(self.refresh_stash_indicators)
        dialog.checklist_changed.connect(
            lambda: self._mark_modified("Update Cutting Checklist", record_history=False)
        )
        dialog.spec_card_changed.connect(
            lambda: self._mark_modified("Update Project Spec Card")
        )
        dialog.fabrics_matched.connect(
            lambda: self._mark_modified_and_redraw("Match Sketch Colors to Fabrics")
        )

        def _jump_and_close(layer_id: str) -> None:
            self._jump_to_layer_from_dialog(layer_id)
            dialog.reject()

        dialog.jump_to_layer_requested.connect(_jump_and_close)
        dialog.exec()
        self.refresh_stash_indicators()

    def export_png(self, path: Path | str, *, dpi: int = 100) -> tuple[int, int]:
        dims = export_quilt_png(
            self._document,
            path,
            dpi=dpi,
            show_grid_lines=False,
            show_fpp_numbers=True,
            fabric_realism=bool(getattr(self.canvas, "fabric_realism", False)),
        )
        self.statusBar().showMessage(
            f"Exported PNG ({dims[0]}×{dims[1]} px) to {Path(path).name}", 3500
        )
        return dims

    def export_svg(self, path: Path | str) -> str:
        svg = export_quilt_svg(self._document, path, show_fpp_numbers=True)
        self.statusBar().showMessage(f"Exported SVG to {Path(path).name}", 3500)
        return svg

    def export_pdf(
        self,
        path: Path | str,
        *,
        page_size: PdfPageSizeName = "letter",
        margin_in: float = 0.5,
        overlap_in: float = 0.25,
        fpp_mode: bool = False,
        mirror_fpp: bool = True,
        fpp_layer_id: str | None = None,
        fpp_section_id: str | None = None,
        include_color_fills: bool = True,
        include_assembly_guide: bool = False,
    ) -> int:
        pages = export_tiled_pdf(
            self._document,
            path,
            page_size=page_size,
            margin_in=margin_in,
            overlap_in=overlap_in,
            fpp_mode=fpp_mode,
            mirror_fpp=mirror_fpp,
            fpp_layer_id=fpp_layer_id,
            fpp_section_id=fpp_section_id,
            include_color_fills=include_color_fills,
            include_assembly_guide=include_assembly_guide,
        )
        kind = "FPP PDF" if fpp_mode else "Tiled PDF"
        self.statusBar().showMessage(
            f"Exported {kind} ({pages} page(s)) to {Path(path).name}", 3500
        )
        return pages

    def _on_export_png(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Quilt as PNG",
            f"{self._document.name}.png",
            "PNG Images (*.png);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".png"):
            selected += ".png"
        try:
            self.export_png(selected, dpi=150)
        except Exception as exc:
            QMessageBox.critical(self, "PNG Export Failed", str(exc))

    def _on_export_svg(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Quilt as SVG",
            f"{self._document.name}.svg",
            SVG_FILE_FILTER,
        )
        if not selected:
            return
        if not selected.lower().endswith(".svg"):
            selected += ".svg"
        try:
            self.export_svg(selected)
        except Exception as exc:
            QMessageBox.critical(self, "SVG Export Failed", str(exc))

    def _on_export_pdf(
        self,
        *,
        default_fpp: bool = False,
        fpp_layer_id: str | None = None,
        fpp_section_id: str | None = None,
    ) -> None:
        dialog = ExportPdfDialog(
            self._document,
            default_fpp_mode=default_fpp,
            parent=self,
        )
        if dialog.exec() != ExportPdfDialog.DialogCode.Accepted:
            return
        cfg = dialog.build_config()
        suffix = "_fpp_templates.pdf" if cfg["fpp_mode"] else "_pattern_1to1.pdf"
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export 1:1 Tiled Printable PDF",
            f"{self._document.name}{suffix}",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        try:
            self.export_pdf(
                selected,
                page_size=cfg["page_size"],  # type: ignore[arg-type]
                margin_in=float(cfg["margin_in"]),  # type: ignore[arg-type]
                overlap_in=float(cfg["overlap_in"]),  # type: ignore[arg-type]
                fpp_mode=bool(cfg["fpp_mode"]),
                mirror_fpp=bool(cfg["mirror_fpp"]),
                fpp_layer_id=fpp_layer_id if cfg["fpp_mode"] else None,
                fpp_section_id=fpp_section_id if cfg["fpp_mode"] else None,
                include_color_fills=bool(cfg["include_color_fills"]),
                include_assembly_guide=bool(cfg.get("include_assembly_guide", True)),
            )
        except Exception as exc:
            QMessageBox.critical(self, "PDF Export Failed", str(exc))

    def export_portable_bundle(self, path: Path | str) -> Path:
        out = save_portable_project(self._document, path)
        self.statusBar().showMessage(f"Exported portable bundle to {out.name}", 3500)
        return out

    def _on_export_portable_bundle(self) -> None:
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export Portable Quilt Bundle (.gracie ZIP)",
            f"{self._document.name}_portable.gracie",
            GRACIE_FILE_FILTER,
        )
        if not selected:
            return
        if not selected.lower().endswith(".gracie"):
            selected += ".gracie"
        try:
            self.export_portable_bundle(selected)
        except Exception as exc:
            QMessageBox.critical(self, "Bundle Export Failed", str(exc))

    def _on_export_fpp_section_pdf(self, layer_id: str, section_id: str) -> None:
        self._on_export_pdf(
            default_fpp=True,
            fpp_layer_id=layer_id,
            fpp_section_id=section_id,
        )
