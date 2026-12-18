"""Unified Photo-to-Quilt Studio v2 dialog with QSplitter workspace and background worker."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QEventLoop, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from gracie_blue.models import ColorPalette, Fabric
from gracie_blue.operations.palettes import build_palette_from_fabrics
from gracie_blue.operations.photo_quilt import (
    FPPSectionMode,
    MosaicCellStyle,
    PhotoAdjustments,
    PhotoFitMode,
    PhotoFPPResult,
    PhotoMosaicResult,
    apply_fpp_piece_override,
    apply_mosaic_region_override,
    generate_photo_fpp_pattern,
    generate_photo_mosaic_quilt,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.ui.designer_common import fit_dialog_to_screen
from gracie_blue.ui.dialogs import IMAGE_FILE_FILTER
from gracie_blue.ui.photo_quilt.controls_panel import (
    build_action_buttons,
    build_controls_scroll_area,
    build_preview_toolbar,
)
from gracie_blue.ui.photo_quilt.crop_canvas import PhotoCropFocusCanvas
from gracie_blue.ui.photo_quilt.palette_strip import FabricSwapPickerDialog, PaletteStripWidget
from gracie_blue.ui.photo_quilt.preview_canvas import PhotoResultPreviewCanvas
from gracie_blue.ui.photo_quilt.worker import PhotoGenerationWorker
from gracie_blue.ui.theme import resolve_parent_palette


class PhotoToQuiltDialog(QDialog):
    """Photo-to-Quilt Studio v2: OKLab Mosaic (5 styles) & Prefix-Sum Zero-Y-Seam BSP FPP."""

    palette_saved = Signal(object)  # ColorPalette

    def __init__(
        self,
        *,
        library_fabrics: list[Fabric],
        stash_ids: set[int] | None = None,
        library_repo: LibraryRepository | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._library_fabrics = list(library_fabrics)
        self._stash_ids = set(stash_ids or ())
        self._repo = library_repo
        self._photo_path: str = ""
        self._mosaic_result: PhotoMosaicResult | None = None
        self._fpp_result: PhotoFPPResult | None = None
        self._action_choice: str = ""

        # Palette curation & per-region overrides
        self._locked_fabrics: set[str] = set()
        self._excluded_fabrics: set[str] = set()
        self._fabric_swaps: dict[str, str] = {}
        self._mosaic_region_overrides: dict[str, str] = {}
        self._fpp_piece_overrides: dict[tuple[str, int], str] = {}
        self._highlighted_fabric: str | None = None

        # Background worker tracking
        self._worker: PhotoGenerationWorker | None = None
        self._job_id: int = 0

        pal = resolve_parent_palette(parent)
        self._palette = pal
        self.setWindowTitle("Photo-to-Quilt Studio v2 — Mosaic & Geometric FPP")
        fit_dialog_to_screen(self, 1140, 680)

        # ---- Top Photo Picker Row ----
        top_row = QHBoxLayout()
        self.load_photo_btn = QPushButton("Load Photo…")
        self.load_photo_btn.setToolTip("Select a photograph or artwork to convert")
        self.load_photo_btn.clicked.connect(self._on_browse_photo)
        self.photo_path_label = QLabel("No photo selected")
        self.photo_path_label.setMinimumWidth(0)
        self.photo_path_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.photo_path_label.setProperty("role", "muted")
        self.photo_path_label.setStyleSheet(f"color: {pal.text_secondary};")
        self.generate_btn = QPushButton("Generate Preview")
        self.generate_btn.setProperty("primary", True)
        self.generate_btn.setEnabled(False)
        self.generate_btn.setToolTip("Recompute mosaic quilt or geometric FPP preview")
        self.generate_btn.clicked.connect(lambda: self.generate_preview())
        top_row.addWidget(self.load_photo_btn)
        top_row.addWidget(self.photo_path_label, 1)
        top_row.addWidget(self.generate_btn)

        # ---- Left Scrollable Controls Column ----
        left_scroll = build_controls_scroll_area(self, pal)

        # ---- Right Studio Workspace ----
        preview_area = QWidget()
        prev_layout = QVBoxLayout(preview_area)
        prev_layout.setContentsMargins(6, 0, 0, 0)
        prev_layout.setSpacing(6)

        # Interactive Preview Toolbar
        bar_row = build_preview_toolbar(self)
        prev_layout.addLayout(bar_row)

        # Side-by-side resizable QSplitter for Crop/Focus & Textured Result Preview
        self.crop_canvas = PhotoCropFocusCanvas(self)
        self.result_canvas = PhotoResultPreviewCanvas(self)
        self.crop_canvas.crop_changed.connect(self._on_crop_or_focus_edited)
        self.crop_canvas.focus_changed.connect(self._on_crop_or_focus_edited)
        self.result_canvas.region_clicked.connect(self._on_region_clicked)

        orig_box = QGroupBox("Source Photo (Crop && Focus)")
        orig_l = QVBoxLayout(orig_box)
        orig_l.setContentsMargins(6, 6, 6, 6)
        orig_l.addWidget(self.crop_canvas)

        out_box = QGroupBox("Textured Quilt / FPP Preview (Click Piece to Reassign)")
        out_l = QVBoxLayout(out_box)
        out_l.setContentsMargins(6, 6, 6, 6)
        out_l.addWidget(self.result_canvas)

        self.preview_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.preview_splitter.addWidget(orig_box)
        self.preview_splitter.addWidget(out_box)
        self.preview_splitter.setStretchFactor(0, 1)
        self.preview_splitter.setStretchFactor(1, 1)
        prev_layout.addWidget(self.preview_splitter, 1)

        # Interactive Selected-Fabric Palette Strip
        self.palette_strip = PaletteStripWidget(self)
        self.palette_strip.fabric_selected.connect(self._on_palette_fabric_selected)
        self.palette_strip.lock_toggled.connect(self._on_lock_toggled)
        self.palette_strip.swap_requested.connect(self._on_swap_requested)
        self.palette_strip.exclude_requested.connect(self._on_exclude_requested)
        self.palette_strip.reset_excluded_requested.connect(self._on_reset_excluded)
        prev_layout.addWidget(self.palette_strip)

        # Inline Progress Bar + Cancel
        prog_row = QHBoxLayout()
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setFixedHeight(16)
        self.progress_bar.setVisible(False)
        self.cancel_gen_btn = QPushButton("Cancel")
        self.cancel_gen_btn.setProperty("compact", True)
        self.cancel_gen_btn.setVisible(False)
        self.cancel_gen_btn.clicked.connect(self._cancel_active_worker)
        prog_row.addWidget(self.progress_bar, 1)
        prog_row.addWidget(self.cancel_gen_btn)
        prev_layout.addLayout(prog_row)

        self.summary_label = QLabel("Choose a photo and click Generate Preview.")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            f"background: {pal.surface_bg}; color: {pal.text_primary}; "
            f"border: 1px solid {pal.border}; padding: 8px; border-radius: 4px;"
        )
        prev_layout.addWidget(self.summary_label)

        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.addWidget(left_scroll)
        self.main_splitter.addWidget(preview_area)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setSizes([355, 780])

        # ---- Bottom Action Buttons ----
        btn_row = build_action_buttons(self)

        root = QVBoxLayout(self)
        root.addLayout(top_row)
        root.addWidget(self.main_splitter, 1)
        root.addLayout(btn_row)

        # Wire live adjustment preview updates
        self.brightness_slider.valueChanged.connect(self._on_adjustments_changed)
        self.contrast_slider.valueChanged.connect(self._on_adjustments_changed)
        self.saturation_slider.valueChanged.connect(self._on_adjustments_changed)
        self.smooth_slider.valueChanged.connect(self._on_adjustments_changed)
        self.focus_weight_spin.valueChanged.connect(
            lambda val: self.crop_canvas.set_focus_weight(val)
        )
        self.mode_tabs.currentChanged.connect(self._on_mode_changed)
        self._sync_mode_buttons()
        self._sync_framing_overlay()

    @property
    def photo_path(self) -> str:
        return self._photo_path

    @property
    def mosaic_result(self) -> PhotoMosaicResult | None:
        return self._mosaic_result

    @property
    def fpp_result(self) -> PhotoFPPResult | None:
        return self._fpp_result

    @property
    def action_choice(self) -> str:
        return self._action_choice

    def is_fpp_mode(self) -> bool:
        return self.mode_tabs.currentIndex() == 1

    def is_generating(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def current_adjustments(self) -> PhotoAdjustments:
        crop = self.crop_canvas.crop_norm()
        crop_arg = (
            None
            if (
                abs(crop[0]) <= 1e-3
                and abs(crop[1]) <= 1e-3
                and abs(crop[2] - 1.0) <= 1e-3
                and abs(crop[3] - 1.0) <= 1e-3
            )
            else crop
        )
        return PhotoAdjustments(
            crop_norm=crop_arg,
            brightness=self.brightness_slider.value() / 100.0,
            contrast=self.contrast_slider.value() / 100.0,
            saturation=self.saturation_slider.value() / 100.0,
            pre_smooth=self.smooth_slider.value() / 10.0,
        )

    def _resolved_fabric_pool(self) -> list[Fabric]:
        mode = str(self.pool_combo.currentData() or "solids")
        if mode == "stash":
            owned = [
                f
                for f in self._library_fabrics
                if f.source_library_id is not None and f.source_library_id in self._stash_ids
            ]
            if owned:
                return owned
        elif mode == "solids":
            solids = [f for f in self._library_fabrics if f.fabric_type in ("solid", "blender")]
            if solids:
                return solids
        return list(self._library_fabrics)

    def _on_browse_photo(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Source Photo", "", IMAGE_FILE_FILTER
        )
        if selected:
            self.load_photo(selected)

    def load_photo(self, path: str) -> bool:
        p = Path(path)
        if not p.is_file():
            return False
        self._photo_path = str(p)
        self.photo_path_label.setText(p.name)
        if self.name_edit.text().strip() in ("", "Photo Quilt"):
            self.name_edit.setText(p.stem.replace("_", " ").replace("-", " ").title())
        self._locked_fabrics.clear()
        self._excluded_fabrics.clear()
        self._fabric_swaps.clear()
        self._mosaic_region_overrides.clear()
        self._fpp_piece_overrides.clear()
        self._highlighted_fabric = None
        self.result_canvas.set_highlighted_fabric(None)

        self.crop_canvas.set_source_photo(p)
        self.crop_canvas.set_adjustments(self.current_adjustments())
        self._sync_framing_overlay()
        self.generate_btn.setEnabled(True)
        self.generate_preview()
        return True

    def _set_canvas_mode(self, mode: str) -> None:
        self.crop_canvas.set_interaction_mode(mode)  # type: ignore[arg-type]
        self.brush_size_slider.setVisible(mode == "focus_brush")

    def _on_reset_crop(self) -> None:
        self.crop_canvas.reset_crop()

    def _on_clear_focus(self) -> None:
        self.crop_canvas.clear_focus()

    def _on_adjustments_changed(self) -> None:
        self.crop_canvas.set_adjustments(self.current_adjustments())

    def _on_reset_adjustments(self) -> None:
        self.brightness_slider.setValue(100)
        self.contrast_slider.setValue(100)
        self.saturation_slider.setValue(100)
        self.smooth_slider.setValue(0)
        self.focus_weight_spin.setValue(4.0)
        self.crop_canvas.reset_crop()
        self.crop_canvas.clear_focus()
        if self._photo_path:
            self.generate_preview()

    def _on_crop_or_focus_edited(self, *_args: object) -> None:
        if self._photo_path and self.isVisible():
            self.generate_preview()

    def _sync_framing_overlay(self) -> None:
        fit_mode: PhotoFitMode = self.fit_mode_combo.currentData()
        if self.is_fpp_mode():
            aspect = self.fpp_width_spin.value() / max(0.1, self.fpp_height_spin.value())
        else:
            style: MosaicCellStyle = self.mosaic_style_combo.currentData()
            c = max(4, self.mosaic_cols_spin.value())
            r = max(4, self.mosaic_rows_spin.value())
            if style == "brick":
                aspect = (c * 2.0) / r
            elif style == "hex":
                aspect = c / ((r * 1.5 + 0.5) / 1.7320508)
            else:
                aspect = c / r
        self.crop_canvas.set_framing(fit_mode, aspect)

    def _on_mode_changed(self) -> None:
        self._sync_mode_buttons()
        self._sync_framing_overlay()
        if self._photo_path:
            self.generate_preview()

    def _sync_fpp_section_mode_ui(self) -> None:
        is_organic = self.fpp_section_mode_combo.currentData() == "organic"
        self._fpp_form.setRowVisible(self.fpp_target_sections_spin, is_organic)
        self._fpp_form.setRowVisible(self.fpp_layout_combo, not is_organic)
        self._fpp_form.setRowVisible(self._fpp_grid_widget, not is_organic)

    def _on_fpp_preset_changed(self) -> None:
        dims = self.fpp_layout_combo.currentData()
        if isinstance(dims, tuple) and len(dims) == 2:
            self.fpp_sec_cols_spin.setValue(int(dims[0]))
            self.fpp_sec_rows_spin.setValue(int(dims[1]))

    def _sync_mosaic_style_ui(self) -> None:
        is_squares = self.mosaic_style_combo.currentData() == "square"
        self.mosaic_dither_check.setEnabled(is_squares)
        self.mosaic_dither_check.setToolTip(
            "Blend transitions across limited fabric palettes using Floyd-Steinberg dithering"
            if is_squares
            else "Error-diffusion dithering only applies to Solid Squares piece style"
        )
        self._sync_framing_overlay()

    def _on_fpp_auto_toggled(self, checked: bool) -> None:
        self.fpp_pieces_spin.setEnabled(not checked)
        lbl = self._fpp_form.labelForField(self.fpp_pieces_spin)
        if lbl is not None:
            lbl.setEnabled(not checked)

    def _sync_mode_buttons(self) -> None:
        fpp_mode = self.is_fpp_mode()
        self.create_quilt_btn.setVisible(not fpp_mode)
        self.export_fpp_pdf_btn.setVisible(fpp_mode)
        self.open_fpp_designer_btn.setVisible(fpp_mode)
        self.save_fpp_btn.setVisible(fpp_mode)
        self.place_fpp_btn.setVisible(fpp_mode)
        self.create_quilt_btn.setEnabled((not fpp_mode) and self._mosaic_result is not None)
        has_fpp = fpp_mode and self._fpp_result is not None
        self.export_fpp_pdf_btn.setEnabled(has_fpp)
        self.open_fpp_designer_btn.setEnabled(has_fpp)
        self.save_fpp_btn.setEnabled(has_fpp)
        self.place_fpp_btn.setEnabled(has_fpp)
        has_result = (self._fpp_result is not None) if fpp_mode else (
            self._mosaic_result is not None
        )
        self.save_palette_btn.setVisible(self._repo is not None)
        self.save_palette_btn.setEnabled(self._repo is not None and has_result)

    def _cancel_active_worker(self) -> None:
        self._job_id += 1
        worker = self._worker
        if worker is not None:
            if worker.isRunning():
                worker.request_cancel()
                worker.wait(2500)
            self._worker = None
        self.progress_bar.setVisible(False)
        self.cancel_gen_btn.setVisible(False)

    def wait_for_generation(self, timeout_ms: int = 8000) -> bool:
        """Block cleanly (processing Qt events) until any async worker completes."""
        worker = self._worker
        if worker is None or not worker.isRunning():
            return True
        loop = QEventLoop(self)
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        worker.finished.connect(loop.quit)
        timer.start(timeout_ms)
        loop.exec()
        return not (self._worker is not None and self._worker.isRunning())

    def generate_preview(self, *, async_run: bool | None = None) -> bool:
        if not self._photo_path:
            return False
        pool = self._resolved_fabric_pool()
        if not pool:
            QMessageBox.warning(self, "No Fabrics Available", "Add fabrics to your library first.")
            return False

        self._cancel_active_worker()
        job_id = self._job_id

        fit_mode: PhotoFitMode = self.fit_mode_combo.currentData()
        max_fabs = self.max_fabrics_spin.value()
        by_val = self.match_value_check.isChecked()
        title = self.name_edit.text().strip() or "Photo Quilt"
        adjustments = self.current_adjustments()
        focus = self.crop_canvas.focus_region()

        is_fpp = self.is_fpp_mode()
        if not is_fpp:
            style: MosaicCellStyle = self.mosaic_style_combo.currentData()
            params: dict[str, Any] = {
                "name": title,
                "cols": self.mosaic_cols_spin.value(),
                "rows": self.mosaic_rows_spin.value(),
                "cell_size_in": self.mosaic_cell_spin.value(),
                "max_fabrics": max_fabs,
                "cell_style": style,
                "dither": self.mosaic_dither_check.isChecked(),
                "match_by_value": by_val,
                "fit_mode": fit_mode,
                "adjustments": adjustments,
                "focus_region": focus,
                "locked_fabrics": tuple(sorted(self._locked_fabrics)),
                "excluded_fabrics": tuple(sorted(self._excluded_fabrics)),
                "fabric_swaps": dict(self._fabric_swaps),
                "region_fabric_overrides": dict(self._mosaic_region_overrides),
            }
        else:
            sec_mode: FPPSectionMode = self.fpp_section_mode_combo.currentData()
            pcs_cap = (
                None if self.fpp_auto_pieces_check.isChecked() else self.fpp_pieces_spin.value()
            )
            params = {
                "name": title,
                "width_in": self.fpp_width_spin.value(),
                "height_in": self.fpp_height_spin.value(),
                "section_mode": sec_mode,
                "target_sections": self.fpp_target_sections_spin.value(),
                "section_cols": self.fpp_sec_cols_spin.value(),
                "section_rows": self.fpp_sec_rows_spin.value(),
                "pieces_per_section": pcs_cap,
                "min_piece_in": self.fpp_min_piece_spin.value(),
                "max_fabrics": max_fabs,
                "match_by_value": by_val,
                "fit_mode": fit_mode,
                "adjustments": adjustments,
                "focus_region": focus,
                "locked_fabrics": tuple(sorted(self._locked_fabrics)),
                "excluded_fabrics": tuple(sorted(self._excluded_fabrics)),
                "fabric_swaps": dict(self._fabric_swaps),
                "piece_fabric_overrides": dict(self._fpp_piece_overrides),
            }

        use_async = self.isVisible() if async_run is None else bool(async_run)
        if not use_async:
            if not is_fpp:
                res = generate_photo_mosaic_quilt(self._photo_path, pool, **params)
                self._apply_mosaic_result(job_id, res)
            else:
                res_fpp = generate_photo_fpp_pattern(self._photo_path, pool, **params)
                self._apply_fpp_result(job_id, res_fpp)
            return True

        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Generating… %p%")
        self.progress_bar.setVisible(True)
        self.cancel_gen_btn.setVisible(True)

        worker = PhotoGenerationWorker(
            job_id=job_id,
            mode="fpp" if is_fpp else "mosaic",
            source=self._photo_path,
            fabric_pool=pool,
            params=params,
            parent=self,
        )
        worker.progress.connect(self._on_worker_progress)
        worker.finished_mosaic.connect(self._apply_mosaic_result)
        worker.finished_fpp.connect(self._apply_fpp_result)
        worker.cancelled.connect(self._on_worker_cancelled)
        worker.failed.connect(self._on_worker_failed)
        self._worker = worker
        worker.start()
        return True

    def _stash_note(self) -> str:
        stash_fallback = self.pool_combo.currentData() == "stash" and not self._stash_ids
        return " (Stash empty — using library)" if stash_fallback else ""

    def _on_worker_progress(self, job_id: int, pct: int, msg: str) -> None:
        if job_id != self._job_id:
            return
        self.progress_bar.setValue(pct)
        self.progress_bar.setFormat(f"{msg} (%p%)")

    def _on_worker_cancelled(self, job_id: int) -> None:
        if job_id != self._job_id:
            return
        self._worker = None
        self.progress_bar.setVisible(False)
        self.cancel_gen_btn.setVisible(False)
        self.summary_label.setText("Generation cancelled.")

    def _on_worker_failed(self, job_id: int, err: str) -> None:
        if job_id != self._job_id:
            return
        self._worker = None
        self.progress_bar.setVisible(False)
        self.cancel_gen_btn.setVisible(False)
        self.summary_label.setText(f"Generation failed: {err}")

    def _apply_mosaic_result(self, job_id: int, res: PhotoMosaicResult) -> None:
        if job_id != self._job_id:
            return
        self._worker = None
        self.progress_bar.setVisible(False)
        self.cancel_gen_btn.setVisible(False)
        self._mosaic_result = res
        self.result_canvas.set_mosaic_result(res)
        self.palette_strip.set_palette(
            res.selected_fabrics,
            res.fabric_counts,
            locked=self._locked_fabrics,
            excluded=self._excluded_fabrics,
            highlighted=self._highlighted_fabric,
        )
        style = res.cell_style
        if style == "hst":
            detail = f" ({res.hst_cell_count} HSTs, {res.square_cell_count} squares)"
        elif style == "qst":
            detail = (
                f" ({res.qst_cell_count} QSTs, {res.hst_cell_count} HSTs, "
                f"{res.square_cell_count} squares)"
            )
        elif style == "brick":
            detail = f" ({res.brick_cell_count} bricks)"
        elif style == "hex":
            detail = f" ({res.hex_cell_count} hexagons)"
        else:
            detail = ""
        self.summary_label.setText(
            f'<b>Mosaic Quilt Ready:</b> {res.cols}×{res.rows} cells{detail}  |  '
            f'Finished {res.document.width_in:g}" × {res.document.height_in:g}"  |  '
            f"{len(res.selected_fabrics)} fabric(s){self._stash_note()}"
        )
        self._sync_mode_buttons()

    def _apply_fpp_result(self, job_id: int, res_fpp: PhotoFPPResult) -> None:
        if job_id != self._job_id:
            return
        self._worker = None
        self.progress_bar.setVisible(False)
        self.cancel_gen_btn.setVisible(False)
        self._fpp_result = res_fpp
        self.result_canvas.set_fpp_result(res_fpp)
        self.palette_strip.set_palette(
            res_fpp.selected_fabrics,
            res_fpp.fabric_counts,
            locked=self._locked_fabrics,
            excluded=self._excluded_fabrics,
            highlighted=self._highlighted_fabric,
        )
        pat = res_fpp.pattern
        labels = pat.section_labels
        sec_str = ", ".join(labels) if len(labels) <= 8 else f"{labels[0]}–{labels[-1]}"
        valid_badge = "✓ Zero Y-seams" if res_fpp.all_sections_valid else "⚠ Check sections"
        self.summary_label.setText(
            f"<b>Geometric FPP Ready ({valid_badge}):</b> {len(pat.sections)} section(s) "
            f"[{sec_str}], {pat.total_piece_count} piece(s)  |  "
            f'{pat.width_in:g}" × {pat.height_in:g}"  |  '
            f"{len(res_fpp.selected_fabrics)} fabric(s){self._stash_note()}"
        )
        self._sync_mode_buttons()

    def _on_palette_fabric_selected(self, fabric_name: str) -> None:
        self._highlighted_fabric = (
            None if self._highlighted_fabric == fabric_name else fabric_name
        )
        self.result_canvas.set_highlighted_fabric(self._highlighted_fabric)
        res = self._fpp_result if self.is_fpp_mode() else self._mosaic_result
        if res is not None:
            self.palette_strip.set_palette(
                res.selected_fabrics,
                res.fabric_counts,
                locked=self._locked_fabrics,
                excluded=self._excluded_fabrics,
                highlighted=self._highlighted_fabric,
            )

    def _on_lock_toggled(self, fabric_name: str, locked: bool) -> None:
        if locked:
            self._locked_fabrics.add(fabric_name)
            self._excluded_fabrics.discard(fabric_name)
        else:
            self._locked_fabrics.discard(fabric_name)

    def _on_swap_requested(self, fabric_name: str) -> None:
        pool = self._resolved_fabric_pool()
        cur_fab = next((f for f in pool if f.name == fabric_name), None)
        picker = FabricSwapPickerDialog(
            target_label=f"Swap '{fabric_name}'",
            current_fabric=cur_fab,
            fabric_pool=[f for f in pool if f.name != fabric_name],
            parent=self,
        )
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        chosen = picker.chosen_fabric()
        if chosen is None:
            return
        self._fabric_swaps[fabric_name] = chosen.name
        for k, v in list(self._fabric_swaps.items()):
            if v == fabric_name:
                self._fabric_swaps[k] = chosen.name
        if fabric_name in self._locked_fabrics:
            self._locked_fabrics.discard(fabric_name)
            self._locked_fabrics.add(chosen.name)
        self.generate_preview()

    def _on_exclude_requested(self, fabric_name: str) -> None:
        self._excluded_fabrics.add(fabric_name)
        self._locked_fabrics.discard(fabric_name)
        if self._highlighted_fabric == fabric_name:
            self._highlighted_fabric = None
            self.result_canvas.set_highlighted_fabric(None)
        self.generate_preview()

    def _on_reset_excluded(self) -> None:
        self._excluded_fabrics.clear()
        self.generate_preview()

    def reassign_region(self, region_key: str, fabric: Fabric) -> bool:
        """Immediately reassign a single mosaic cell/patch/brick or FPP piece to ``fabric``."""
        pool = self._resolved_fabric_pool()
        if self.is_fpp_mode():
            if self._fpp_result is None or ":" not in region_key:
                return False
            sec_label, _, pnum_s = region_key.partition(":")
            if not pnum_s.isdigit():
                return False
            self._fpp_piece_overrides[(sec_label, int(pnum_s))] = fabric.name
            updated_fpp = apply_fpp_piece_override(
                self._fpp_result,
                sec_label,
                int(pnum_s),
                fabric,
                fabric_pool=pool,
            )
            self._apply_fpp_result(self._job_id, updated_fpp)
            return True

        if self._mosaic_result is None:
            return False
        self._mosaic_region_overrides[region_key] = fabric.name
        updated_mos = apply_mosaic_region_override(self._mosaic_result, region_key, fabric)
        self._apply_mosaic_result(self._job_id, updated_mos)
        return True

    def _on_region_clicked(self, region_key: str, fabric_name: str, label: str) -> None:
        pool = self._resolved_fabric_pool()
        active_res = self._fpp_result if self.is_fpp_mode() else self._mosaic_result
        preferred = [f.name for f in active_res.selected_fabrics] if active_res else []
        cur_fab = next((f for f in pool if f.name == fabric_name), None)
        picker = FabricSwapPickerDialog(
            target_label=label,
            current_fabric=cur_fab,
            fabric_pool=pool,
            preferred_names=preferred,
            parent=self,
        )
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        chosen = picker.chosen_fabric()
        if chosen is not None:
            self.reassign_region(region_key, chosen)

    def _on_export_fpp_pdf(self) -> None:
        from gracie_blue.storage.export import export_fpp_pattern_pdf

        if self._fpp_result is None:
            return
        pat = self._fpp_result.pattern
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Export FPP Assembly Key, Instructions & Tiled Templates PDF",
            f"{pat.name}_fpp.pdf",
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not selected:
            return
        if not selected.lower().endswith(".pdf"):
            selected += ".pdf"
        fab_map = {f.name: f for f in self._library_fabrics}
        pages = export_fpp_pattern_pdf(pat, selected, fabrics_by_name=fab_map)
        if self.isVisible():
            QMessageBox.information(
                self,
                "FPP Pattern PDF Exported",
                f"Exported {pages}-page FPP packet (Assembly Key, Joining Instructions & "
                f"1:1 Tiled Mirrored Templates) to {Path(selected).name}.",
            )

    def save_current_palette_to_library(self, name: str | None = None) -> ColorPalette | None:
        if self._repo is None:
            return None
        res = self._fpp_result if self.is_fpp_mode() else self._mosaic_result
        if res is None or not res.selected_fabrics:
            return None
        stem = Path(self._photo_path).stem if self._photo_path else "Photo Quilt"
        pal_name = (name or "").strip() or f"{stem} Palette"
        saved = self._repo.add_color_palette(
            build_palette_from_fabrics(
                pal_name,
                res.selected_fabrics,
                source="photo",
                notes=f"Extracted in Photo-to-Quilt Studio from '{stem}'.",
            ),
            unique_name=True,
        )
        self.palette_saved.emit(saved)
        return saved

    def _finish_with(self, action: str) -> None:
        self._cancel_active_worker()
        self._action_choice = action
        self.accept()

    def done(self, result: int) -> None:
        self._cancel_active_worker()
        super().done(result)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._cancel_active_worker()
        super().closeEvent(event)
