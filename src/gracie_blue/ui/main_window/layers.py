from __future__ import annotations

import copy
import math
from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog,
)

from gracie_blue.geometry import (
    add_stacked_border_layer,
    analyze_pieced_border_fit,
    document_content_bounds_in,
    grid_bounds_in,
    pieced_border_style_slot_count,
    shift_document_layers,
    sync_document_layout,
    sync_grid_bound_borders,
)
from gracie_blue.models import (
    BORDER_CORNERS,
    BORDER_EDGES,
    Block,
    BorderEdgeShape,
    BorderFillMode,
    BorderLayer,
    BorderSpec,
    BorderStripOrientation,
    BorderWidths,
    CanvasBackgroundSpec,
    CornerStyle,
    Fabric,
    FreeformLayer,
    GridLayer,
    GridSpec,
    Layer,
    RectBounds,
    ReferenceLayer,
    make_sketch_fabric,
)
from gracie_blue.operations.layer_relationships import (
    detect_layer_overlaps,
    prune_empty_groups,
)
from gracie_blue.storage.pdf_import import render_pdf_page_to_png
from gracie_blue.ui.dialogs import (
    REFERENCE_FILE_FILTER,
    AddBorderDialog,
    AddGridLayerDialog,
    PdfPagePickerDialog,
)
from gracie_blue.ui.fabric_color_picker import FabricColorPickerDialog
from gracie_blue.ui.textures import load_swatch_pixmap


class MainWindowLayersMixin:
    """MainWindowLayersMixin for MainWindow."""

    # ------------------------------------------------------------------
    # Layer management
    # ------------------------------------------------------------------

    def _refresh_layers_panel(self) -> None:
        overlaps = detect_layer_overlaps(self._document)
        self.layers_panel.set_layers(
            self._document.layers,
            active_layer_id=self.canvas.active_layer_id,
            layer_groups=self._document.layer_groups,
            overlap_warnings=overlaps,
        )
        self._refresh_properties_panel()
        self._refresh_place_block_coloring_bar()

    def _refresh_properties_panel(self) -> None:
        layer_id = self.canvas.active_layer_id
        active_layer = None
        if layer_id is not None:
            try:
                active_layer = self._document.get_layer(layer_id)
            except KeyError:
                active_layer = None
        self.properties_panel.set_layer(active_layer, document=self._document)
        self._sync_grid_mode_ui()
        if hasattr(self, "_refresh_block_fpp_properties"):
            self._refresh_block_fpp_properties()

    def _next_layer_id_and_name(self) -> tuple[str, str]:
        existing_ids = {layer.id for layer in self._document.layers}
        idx = len(self._document.layers) + 1
        while f"layer_{idx}" in existing_ids:
            idx += 1
        return f"layer_{idx}", f"Grid Layer {idx}"

    def add_grid_layer(self, name: str | None = None) -> GridLayer:
        layer_id, default_name = self._next_layer_id_and_name()
        active_grid = self.canvas.active_grid_layer()
        if active_grid is not None:
            spec = copy.deepcopy(active_grid.grid_spec)
            spec.grid_line_color = None
        else:
            existing_grid = next(
                (layer for layer in self._document.layers if isinstance(layer, GridLayer)),
                None,
            )
            if existing_grid is not None:
                spec = copy.deepcopy(existing_grid.grid_spec)
                spec.grid_line_color = None
            else:
                spec = GridSpec(
                    grid_type="square",
                    cols=4,
                    rows=4,
                    cell_width_in=self._document.width_in / 4.0,
                    cell_height_in=self._document.height_in / 4.0,
                )

        new_layer = GridLayer(
            id=layer_id,
            name=(name.strip() if name and name.strip() else default_name),
            grid_spec=spec,
        )
        self._document.add_layer(new_layer)
        sync_document_layout(self._document)
        self.canvas.set_active_layer(new_layer.id)
        self._mark_modified_and_redraw(f"Add Grid Layer: {new_layer.name}")
        self._refresh_layers_panel()
        return new_layer

    def add_custom_grid_layer(self, name: str, grid_spec: GridSpec) -> GridLayer:
        """Add a GridLayer with an explicit GridSpec (square, on_point, hex, diamond, triangle)."""
        layer_id, default_name = self._next_layer_id_and_name()
        spec_copy = copy.deepcopy(grid_spec)
        new_layer = GridLayer(
            id=layer_id,
            name=(name.strip() if name.strip() else default_name),
            grid_spec=spec_copy,
        )
        self._document.add_layer(new_layer)
        if spec_copy.fit_to_canvas:
            sync_document_layout(self._document)
        else:
            canvas_bounds = RectBounds(
                0.0, 0.0, self._document.width_in, self._document.height_in
            )
            bounds = grid_bounds_in(new_layer.grid_spec, canvas_bounds=canvas_bounds)
            self._document.width_in = max(self._document.width_in, bounds.x + bounds.width)
            self._document.height_in = max(self._document.height_in, bounds.y + bounds.height)
        self.canvas.set_active_layer(new_layer.id)
        self._mark_modified_and_redraw(f"Add Grid Layer: {new_layer.name}")
        self._refresh_layers_panel()
        return new_layer

    def add_border_layer(
        self,
        *,
        name: str = "Outer Border",
        widths_in: BorderWidths | None = None,
        corner_style: CornerStyle = "butt",
        fill_mode: BorderFillMode = "solid",
        primary_fabric: Fabric | None = None,
        secondary_fabric: Fabric | None = None,
        pieced_block: Block | None = None,
        pieced_unit_length_in: float = 4.0,
        auto_expand_canvas: bool = False,
        edge_shape: BorderEdgeShape = "straight",
        edge_repeat_in: float = 6.0,
        edge_depth_in: float = 1.5,
        strip_orientation: BorderStripOrientation = "top_bottom_full",
        target_layer_id: str | None = None,
        strip_cut_mode: str = "pieced_wof",
    ) -> BorderLayer:
        """Stack a new solid or pieced BorderLayer (fits canvas or wraps target GridLayer)."""
        layer_id, _ = self._next_layer_id_and_name()
        primary = primary_fabric or self.palette.selected_fabric()
        secondary = secondary_fabric or self.palette.secondary_fabric() or primary

        edge_fabrics: dict[str, str] = {}
        cornerstone_fabrics: dict[str, str] = {}
        pieced_slot_fabrics: dict[int, str] = {}

        if primary is not None:
            primary_key = self._ensure_document_fabric_key(primary)
            edge_fabrics = {edge: primary_key for edge in BORDER_EDGES}
            pieced_slot_fabrics[1] = primary_key
        if secondary is not None:
            secondary_key = self._ensure_document_fabric_key(secondary)
            if corner_style == "cornerstone":
                cornerstone_fabrics = {corner: secondary_key for corner in BORDER_CORNERS}
            pieced_slot_fabrics[2] = secondary_key

        pieced_block_key: str | None = None
        if fill_mode == "pieced" and pieced_block is not None:
            pieced_block_key = self._ensure_document_block_key(pieced_block)
            pieced_slot_fabrics = self._default_slot_fabrics(pieced_block, pieced_slot_fabrics)

        border_layer = add_stacked_border_layer(
            self._document,
            layer_id=layer_id,
            name=name.strip() or "Border",
            widths_in=widths_in if widths_in is not None else BorderWidths.uniform(4.0),
            corner_style=corner_style,
            fill_mode=fill_mode,
            edge_fabrics=edge_fabrics,
            cornerstone_fabrics=cornerstone_fabrics,
            pieced_block_key=pieced_block_key,
            pieced_unit_length_in=pieced_unit_length_in,
            pieced_slot_fabrics=pieced_slot_fabrics if fill_mode == "pieced" else None,
            auto_expand_canvas=auto_expand_canvas,
            fit_to_canvas=(target_layer_id is None),
            edge_shape=edge_shape,
            edge_repeat_in=edge_repeat_in,
            edge_depth_in=edge_depth_in,
            strip_orientation=strip_orientation,
            target_layer_id=target_layer_id,
            strip_cut_mode=strip_cut_mode,  # type: ignore[arg-type]
        )
        self.canvas.set_active_layer(border_layer.id)
        self._mark_modified_and_redraw(f"Add Border Layer: {border_layer.name}")
        self._refresh_layers_panel()
        return border_layer

    def _on_add_custom_grid_layer(self) -> None:
        _, default_name = self._next_layer_id_and_name()
        dialog = AddGridLayerDialog(default_name=default_name, parent=self)
        if dialog.exec() == AddGridLayerDialog.DialogCode.Accepted:
            name, spec = dialog.build_name_and_spec()
            self.add_custom_grid_layer(name, spec)

    def _on_add_border_layer(self) -> None:
        border_count = sum(1 for layer in self._document.layers if isinstance(layer, BorderLayer))
        default_name = f"Border {border_count + 1}" if border_count > 0 else "Outer Border"
        grid_layers = [ly for ly in self._document.layers if isinstance(ly, GridLayer)]
        dialog = AddBorderDialog(
            fabrics=self.palette.all_fabrics(),
            blocks=self._library_repo.list_blocks(),
            default_name=default_name,
            initial_primary_fabric=self.palette.selected_fabric(),
            initial_secondary_fabric=self.palette.secondary_fabric(),
            stash_ids=self._library_repo.stash_fabric_ids(),
            dark_mode=self.current_theme == "dark",
            grid_layers=grid_layers,
            parent=self,
        )
        if dialog.exec() == AddBorderDialog.DialogCode.Accepted:
            cfg = dialog.build_config()
            self.add_border_layer(
                name=str(cfg["name"]),
                widths_in=cfg["widths_in"],  # type: ignore[arg-type]
                corner_style=cfg["corner_style"],  # type: ignore[arg-type]
                fill_mode=cfg["fill_mode"],  # type: ignore[arg-type]
                primary_fabric=cfg["primary_fabric"],  # type: ignore[arg-type]
                secondary_fabric=cfg["secondary_fabric"],  # type: ignore[arg-type]
                pieced_block=cfg["pieced_block"],  # type: ignore[arg-type]
                pieced_unit_length_in=float(cfg["pieced_unit_length_in"]),  # type: ignore[arg-type]
                auto_expand_canvas=bool(cfg["auto_expand_canvas"]),
                edge_shape=cfg.get("edge_shape", "straight"),  # type: ignore[arg-type]
                edge_repeat_in=float(cfg.get("edge_repeat_in", 6.0)),  # type: ignore[arg-type]
                edge_depth_in=float(cfg.get("edge_depth_in", 1.5)),  # type: ignore[arg-type]
                strip_orientation=cfg.get("strip_orientation", "top_bottom_full"),  # type: ignore[arg-type]
                target_layer_id=cfg.get("target_layer_id"),  # type: ignore[arg-type]
                strip_cut_mode=str(cfg.get("strip_cut_mode", "pieced_wof")),
            )

    def add_freeform_layer(self, name: str | None = None) -> FreeformLayer:
        """Add a FreeformLayer for appliqué shapes and floating blocks."""
        layer_id, _ = self._next_layer_id_and_name()
        count = sum(1 for layer in self._document.layers if isinstance(layer, FreeformLayer))
        default_name = f"Freeform {count + 1}" if count > 0 else "Freeform Appliqué"
        layer = FreeformLayer(
            id=layer_id,
            name=(name.strip() if name and name.strip() else default_name),
        )
        self._document.add_layer(layer)
        self.canvas.set_active_layer(layer.id)
        self._mark_modified_and_redraw(f"Add Freeform Layer: {layer.name}")
        self._refresh_layers_panel()
        return layer

    def set_canvas_background(self, spec: CanvasBackgroundSpec) -> None:
        """Update document-level Canvas Background (solid color or optional wholecloth fabric)."""
        fab_id = spec.fabric_id
        if spec.mode == "fabric" and not fab_id:
            chosen = self.palette.selected_fabric() or make_sketch_fabric(
                "#F7F7F4", "Snow White"
            )
            fab_id = self._ensure_document_fabric_key(chosen)
        updated = CanvasBackgroundSpec(
            mode=spec.mode,
            color_hex=spec.color_hex,
            fabric_id=fab_id,
            include_in_yardage=spec.include_in_yardage,
        )
        if updated == self._document.canvas_background:
            return
        self._document.canvas_background = updated
        self._mark_modified_and_redraw("Canvas Background")
        self._refresh_properties_panel()

    def _on_pick_canvas_background_fabric(self) -> None:
        bg = self._document.canvas_background
        cur_fab = self._document.fabrics.get(bg.fabric_id) if bg.fabric_id else None
        dlg = FabricColorPickerDialog(
            fabrics=self._library_repo.list_fabrics(),
            current_fabric=cur_fab,
            current_color_hex=cur_fab.color_hex if cur_fab is not None else bg.color_hex,
            stash_ids=self._library_repo.stash_fabric_ids(),
            title="Canvas Background — Choose Wholecloth Fabric / Color",
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FabricColorPickerDialog.DialogCode.Accepted:
            return
        chosen = dlg.selected_fabric()
        if chosen is None:
            return
        fab_key = self._ensure_document_fabric_key(chosen)
        self._document.canvas_background = CanvasBackgroundSpec(
            mode="fabric",
            color_hex=bg.color_hex,
            fabric_id=fab_key,
            include_in_yardage=bg.include_in_yardage,
        )
        self._mark_modified_and_redraw("Canvas Background Fabric")
        self._refresh_properties_panel()

    def add_reference_from_pdf(
        self,
        pdf_path: Path | str,
        *,
        page_index: int = 0,
        dpi: int = 250,
        true_scale: bool = True,
        name: str | None = None,
        opacity: float = 0.45,
        locked: bool = True,
    ) -> ReferenceLayer:
        """Render a PDF pattern page and add it as a ReferenceLayer (optionally 1:1 scale)."""
        src = Path(pdf_path)
        png_path, w_in, h_in = render_pdf_page_to_png(src, page_index=page_index, dpi=dpi)
        layer_name = (
            name.strip()
            if name and name.strip()
            else f"Reference — {src.stem} (p.{page_index + 1})"
        )
        if not true_scale:
            return self.add_reference_layer(
                png_path, name=layer_name, opacity=opacity, locked=locked
            )
        layer_id, _ = self._next_layer_id_and_name()
        x_in = max(0.0, (self._document.width_in - w_in) / 2.0)
        y_in = max(0.0, (self._document.height_in - h_in) / 2.0)
        layer = ReferenceLayer(
            id=layer_id,
            name=layer_name,
            locked=locked,
            opacity=opacity,
            image_path=str(png_path),
            x_in=x_in,
            y_in=y_in,
            width_in=max(0.5, w_in),
            height_in=max(0.5, h_in),
        )
        self._document.layers.insert(0, layer)
        self._mark_modified_and_redraw(f"Add Reference Layer: {layer.name}")
        self._refresh_layers_panel()
        return layer

    def add_reference_layer(
        self,
        image_path: Path | str,
        *,
        name: str | None = None,
        opacity: float = 0.45,
        locked: bool = True,
    ) -> ReferenceLayer:
        """Add a locked translucent ReferenceLayer fitted inside the quilt canvas for tracing."""
        path_obj = Path(image_path)
        if path_obj.suffix.lower() == ".pdf":
            return self.add_reference_from_pdf(
                path_obj, page_index=0, name=name, opacity=opacity, locked=locked
            )
        layer_id, _ = self._next_layer_id_and_name()
        w_in, h_in = self._document.width_in, self._document.height_in
        x_in, y_in = 0.0, 0.0

        pixmap = load_swatch_pixmap(path_obj)
        if pixmap is not None and pixmap.width() > 0 and pixmap.height() > 0:
            scale = min(w_in / float(pixmap.width()), h_in / float(pixmap.height()))
            w_in = pixmap.width() * scale
            h_in = pixmap.height() * scale
            x_in = (self._document.width_in - w_in) / 2.0
            y_in = (self._document.height_in - h_in) / 2.0

        layer = ReferenceLayer(
            id=layer_id,
            name=(name.strip() if name and name.strip() else f"Reference — {path_obj.stem}"),
            locked=locked,
            opacity=opacity,
            image_path=str(path_obj),
            x_in=x_in,
            y_in=y_in,
            width_in=max(1.0, w_in),
            height_in=max(1.0, h_in),
        )
        # Insert reference tracing layer at bottom of stack so designs sit cleanly above it
        self._document.layers.insert(0, layer)
        self._mark_modified_and_redraw(f"Add Reference Layer: {layer.name}")
        self._refresh_layers_panel()
        return layer

    def _on_add_reference_layer(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select Reference Tracing Image or PDF", "", REFERENCE_FILE_FILTER
        )
        if not selected:
            return
        if Path(selected).suffix.lower() == ".pdf":
            dlg = PdfPagePickerDialog(selected, show_true_scale_option=True, parent=self)
            if dlg.exec() == PdfPagePickerDialog.DialogCode.Accepted:
                self.add_reference_from_pdf(
                    selected,
                    page_index=dlg.selected_page_index,
                    dpi=dlg.selected_dpi,
                    true_scale=dlg.use_true_scale,
                )
            return
        self.add_reference_layer(selected)

    def update_reference_layer(
        self,
        layer_id: str,
        image_path: str,
        x_in: float,
        y_in: float,
        width_in: float,
        height_in: float,
        rotation_deg: float,
    ) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, ReferenceLayer):
            return
        layer.image_path = image_path
        layer.x_in = x_in
        layer.y_in = y_in
        layer.width_in = max(1.0, width_in)
        layer.height_in = max(1.0, height_in)
        layer.rotation_deg = rotation_deg % 360.0
        self._mark_modified_and_redraw(f"Update Reference Layer: {layer.name}")

    def fit_reference_layer_to_canvas(self, layer_id: str) -> None:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, ReferenceLayer):
            return
        w_in, h_in = self._document.width_in, self._document.height_in
        x_in, y_in = 0.0, 0.0
        pixmap = load_swatch_pixmap(layer.image_path)
        if pixmap is not None and pixmap.width() > 0 and pixmap.height() > 0:
            scale = min(w_in / float(pixmap.width()), h_in / float(pixmap.height()))
            w_in = pixmap.width() * scale
            h_in = pixmap.height() * scale
            x_in = (self._document.width_in - w_in) / 2.0
            y_in = (self._document.height_in - h_in) / 2.0
        layer.x_in = x_in
        layer.y_in = y_in
        layer.width_in = max(1.0, w_in)
        layer.height_in = max(1.0, h_in)
        layer.rotation_deg = 0.0
        self._mark_modified_and_redraw(f"Fit Reference Layer: {layer.name}")
        self._refresh_properties_panel()

    def duplicate_layer(self, layer_id: str) -> Layer | None:
        """Duplicate any layer with a unique ID and name directly above the source layer."""
        src_idx = next(
            (i for i, layer in enumerate(self._document.layers) if layer.id == layer_id),
            None,
        )
        if src_idx is None:
            return None
        src_layer = self._document.layers[src_idx]
        cloned = copy.deepcopy(src_layer)

        prefix_map = {
            "background": "bg",
            "grid": "layer",
            "border": "border",
            "freeform": "freeform",
            "reference": "ref",
            "fpp": "fpp",
        }
        prefix = prefix_map.get(src_layer.type, "layer")
        existing_ids = {lyr.id for lyr in self._document.layers}
        idx = len(self._document.layers) + 1
        while f"{prefix}_{idx}" in existing_ids:
            idx += 1
        cloned.id = f"{prefix}_{idx}"

        existing_names = {lyr.name for lyr in self._document.layers}
        base_name = f"{src_layer.name} Copy"
        new_name = base_name
        copy_num = 2
        while new_name in existing_names:
            new_name = f"{base_name} {copy_num}"
            copy_num += 1
        cloned.name = new_name

        self._document.layers.insert(src_idx + 1, cloned)
        self.canvas.set_active_layer(cloned.id)
        self._mark_modified_and_redraw(f"Duplicate {src_layer.name}")
        self._refresh_layers_panel()
        return cloned

    def _on_duplicate_active_layer(self) -> None:
        layer_id = self.canvas.active_layer_id
        if layer_id is not None:
            self.duplicate_layer(layer_id)

    def delete_layer(self, layer_id: str) -> bool:
        if len(self._document.layers) <= 1:
            return False
        target_index = next(
            (i for i, layer in enumerate(self._document.layers) if layer.id == layer_id),
            None,
        )
        if target_index is None:
            return False

        removed_name = self._document.layers[target_index].name
        self._document.layers.pop(target_index)
        for remaining in self._document.layers:
            if (
                isinstance(remaining, BorderLayer)
                and remaining.border_spec.target_layer_id == layer_id
            ):
                remaining.border_spec.target_layer_id = None
                remaining.border_spec.fit_to_canvas = False
        prune_empty_groups(self._document)
        sync_document_layout(self._document)
        if self.canvas.active_layer_id == layer_id:
            next_index = min(target_index, len(self._document.layers) - 1)
            self.canvas.set_active_layer(self._document.layers[next_index].id)

        self._mark_modified_and_redraw(f"Delete Layer: {removed_name}")
        self._refresh_layers_panel()
        return True

    def set_quilt_size(self, width_in: float, height_in: float) -> None:
        """Update the quilt's max dimensions and reflow all constrained borders and grids."""
        new_w = max(1.0, float(width_in))
        new_h = max(1.0, float(height_in))
        if (
            abs(self._document.width_in - new_w) < 1e-6
            and abs(self._document.height_in - new_h) < 1e-6
        ):
            return
        self._document.width_in = new_w
        self._document.height_in = new_h
        sync_document_layout(self._document)
        self._mark_modified_and_redraw("Resize Quilt")
        self._refresh_properties_panel()

    def select_active_layer(self, layer_id: str) -> None:
        self._document.get_layer(layer_id)  # validate existence
        self.canvas.set_active_layer(layer_id)
        if self.layers_panel.selected_layer_id() != layer_id:
            self.layers_panel.select_layer(layer_id)
        self._refresh_properties_panel()

    def set_layer_visible(self, layer_id: str, visible: bool) -> None:
        layer = self._document.get_layer(layer_id)
        if layer.visible == visible:
            return
        layer.visible = visible
        self._mark_modified_and_redraw(
            f"Show {layer.name}" if visible else f"Hide {layer.name}"
        )
        self._refresh_layers_panel()

    def set_layer_locked(self, layer_id: str, locked: bool) -> None:
        layer = self._document.get_layer(layer_id)
        if layer.locked == locked:
            return
        layer.locked = locked
        self._mark_modified_and_redraw(
            f"Lock {layer.name}" if locked else f"Unlock {layer.name}"
        )
        self._refresh_layers_panel()

    def solo_layer(self, layer_id: str) -> None:
        """Toggle solo visibility on layer_id (hide others, or restore all if already soloed)."""
        target = self._document.get_layer(layer_id)
        others = [ly for ly in self._document.layers if ly.id != layer_id]
        already_solo = target.visible and all(not ly.visible for ly in others)
        if already_solo:
            for ly in self._document.layers:
                ly.visible = True
            label = f"Show All Layers (Unsolo {target.name})"
        else:
            for ly in self._document.layers:
                ly.visible = ly.id == layer_id
            label = f"Solo Layer: {target.name}"
        self.canvas.set_active_layer(target.id)
        self._mark_modified_and_redraw(label)
        self._refresh_layers_panel()

    def show_all_layers(self) -> None:
        """Make every layer in the document visible."""
        if all(ly.visible for ly in self._document.layers):
            return
        for ly in self._document.layers:
            ly.visible = True
        self._mark_modified_and_redraw("Show All Layers")
        self._refresh_layers_panel()

    def unlock_all_layers(self) -> None:
        """Unlock every locked layer in the document."""
        if all(not ly.locked for ly in self._document.layers):
            return
        for ly in self._document.layers:
            ly.locked = False
        self._mark_modified_and_redraw("Unlock All Layers")
        self._refresh_layers_panel()

    def set_layer_opacity(self, layer_id: str, opacity: float) -> None:
        clamped = max(0.0, min(1.0, float(opacity)))
        layer = self._document.get_layer(layer_id)
        if abs(layer.opacity - clamped) < 1e-6:
            return
        layer.opacity = clamped
        self._mark_modified_and_redraw(f"Layer Opacity: {layer.name}")
        self._refresh_layers_panel()

    def update_grid_layer_spec(self, layer_id: str, spec: GridSpec) -> None:
        """Apply live GridSpec edits from the Properties pane."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, GridLayer):
            return
        if spec.sashing_width_in > 0.0 and spec.sashing_fabric_id is None:
            default_sash = self.palette.secondary_fabric() or self.palette.selected_fabric()
            if default_sash is not None:
                spec.sashing_fabric_id = self._ensure_document_fabric_key(default_sash)
        if spec.sashing_cornerstones and spec.sashing_cornerstone_fabric_id is None:
            default_cs = self.palette.selected_fabric() or self.palette.secondary_fabric()
            if default_cs is not None:
                spec.sashing_cornerstone_fabric_id = self._ensure_document_fabric_key(default_cs)
        if layer.grid_spec == spec:
            return
        layer.grid_spec = spec
        if spec.fit_to_canvas:
            sync_document_layout(self._document)
        else:
            sync_grid_bound_borders(self._document)
        self._mark_modified_and_redraw("Update Grid")
        self._refresh_layers_panel()
        self._refresh_properties_panel()

    def apply_sashing_fabric(self, layer_id: str, part: str, fabric: Fabric) -> None:
        """Apply a fabric to sashing strips or sashing cornerstones on a GridLayer."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, GridLayer) or layer.locked:
            return
        fab_key = self._ensure_document_fabric_key(fabric)
        spec = layer.grid_spec
        if part == "cornerstone":
            if spec.sashing_cornerstone_fabric_id == fab_key:
                return
            spec.sashing_cornerstone_fabric_id = fab_key
        else:
            if spec.sashing_fabric_id == fab_key:
                return
            spec.sashing_fabric_id = fab_key
        self._mark_modified_and_redraw("Recolor Sashing")
        self._refresh_properties_panel()

    def update_border_layer_spec(self, layer_id: str, spec: BorderSpec) -> None:
        """Apply live BorderSpec edits from the Properties pane."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return

        # Populate default cornerstone/pieced slot fabrics when switching modes live
        if spec.corner_style == "cornerstone" and not spec.cornerstone_fabrics:
            sec = self.palette.secondary_fabric() or self.palette.selected_fabric()
            if sec is not None:
                sec_key = self._ensure_document_fabric_key(sec)
                spec.cornerstone_fabrics = {c: sec_key for c in BORDER_CORNERS}
        if spec.fill_mode == "pieced":
            if 1 not in spec.pieced_slot_fabrics:
                edge_key = next(iter(spec.edge_fabrics.values()), None)
                if edge_key is not None:
                    spec.pieced_slot_fabrics[1] = edge_key
            if 2 not in spec.pieced_slot_fabrics:
                sec = self.palette.secondary_fabric() or self.palette.selected_fabric()
                if sec is not None:
                    spec.pieced_slot_fabrics[2] = self._ensure_document_fabric_key(sec)
            if (
                pieced_border_style_slot_count(spec.pieced_style) >= 3
                and 3 not in spec.pieced_slot_fabrics
            ):
                taken_keys = {
                    spec.pieced_slot_fabrics.get(1),
                    spec.pieced_slot_fabrics.get(2),
                }
                pool = self.palette.all_fabrics()
                third_key: str | None = None
                for fab in pool:
                    cand_key = self._ensure_document_fabric_key(fab)
                    if cand_key not in taken_keys:
                        third_key = cand_key
                        break
                if third_key is None and pool:
                    third_key = self._ensure_document_fabric_key(pool[0])
                if third_key is not None:
                    spec.pieced_slot_fabrics[3] = third_key

        prev_target_id = layer.border_spec.target_layer_id
        layer.border_spec = spec
        if spec.fit_to_canvas:
            sync_document_layout(self._document)
        elif spec.target_layer_id is not None or prev_target_id is not None:
            sync_grid_bound_borders(self._document)
        self._mark_modified_and_redraw("Update Border")
        self._refresh_layers_panel()
        self._refresh_properties_panel()

    def apply_border_fabric(self, layer_id: str, target_kind: str, fabric: Fabric) -> None:
        """Apply a fabric to all edges or cornerstones/alt-slots of a BorderLayer."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return
        fab_key = self._ensure_document_fabric_key(fabric)
        bspec = layer.border_spec
        if target_kind == "edge":
            bspec.edge_fabrics = {e: fab_key for e in BORDER_EDGES}
            if bspec.fill_mode == "pieced":
                bspec.pieced_slot_fabrics[1] = fab_key
        else:
            if bspec.corner_style == "cornerstone":
                bspec.cornerstone_fabrics = {c: fab_key for c in BORDER_CORNERS}
            if bspec.fill_mode == "pieced":
                bspec.pieced_slot_fabrics[2] = fab_key
        self._mark_modified_and_redraw("Apply Border Fabric")

    def set_border_pieced_block(self, layer_id: str, block: Block | None) -> None:
        """Change a pieced BorderLayer's repeating unit between Piano Keys and a Block."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return
        if block is None:
            layer.border_spec.pieced_block_key = None
        else:
            blk_key = self._ensure_document_block_key(block)
            layer.border_spec.pieced_style = "block"
            layer.border_spec.pieced_block_key = blk_key
            layer.border_spec.pieced_slot_fabrics = self._default_slot_fabrics(
                block, layer.border_spec.pieced_slot_fabrics
            )
        self._mark_modified_and_redraw("Set Pieced Border Block")
        self._refresh_properties_panel()

    def set_border_center_block(self, layer_id: str, block: Block | None) -> None:
        """Set or clear the optional center unit block used when an odd edge mirrors at center."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return
        if block is None:
            layer.border_spec.pieced_center_block_key = None
        else:
            blk_key = self._ensure_document_block_key(block)
            layer.border_spec.pieced_center_block_key = blk_key
            layer.border_spec.pieced_slot_fabrics = self._default_slot_fabrics(
                block, layer.border_spec.pieced_slot_fabrics
            )
        self._mark_modified_and_redraw("Set Border Center Block")

    def set_border_corner_block(self, layer_id: str, block: Block | None) -> None:
        """Set or clear the cornerstone / dedicated corner block on a BorderLayer."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, BorderLayer):
            return
        if block is None:
            layer.border_spec.cornerstone_block_key = None
        else:
            blk_key = self._ensure_document_block_key(block)
            layer.border_spec.cornerstone_block_key = blk_key
            layer.border_spec.pieced_slot_fabrics = self._default_slot_fabrics(
                block, layer.border_spec.pieced_slot_fabrics
            )
        self._mark_modified_and_redraw("Set Border Corner Block")

    def rotate_pieced_border_unit(
        self,
        layer_id: str,
        edge: str,
        unit_index: int,
        *,
        step_deg: int = 90,
        reset: bool = False,
    ) -> bool:
        """Apply or reset a per-unit rotation override on a pieced BorderLayer."""
        if edge not in BORDER_EDGES or unit_index < 0:
            return False
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return False
        if not isinstance(layer, BorderLayer) or layer.border_spec.fill_mode != "pieced":
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False

        overrides = layer.border_spec.pieced_unit_overrides
        edge_map = overrides.setdefault(edge, {})
        if reset:
            if unit_index not in edge_map:
                return False
            del edge_map[unit_index]
        else:
            new_rot = (edge_map.get(unit_index, 0) + step_deg) % 360
            if new_rot == 0:
                edge_map.pop(unit_index, None)
            else:
                edge_map[unit_index] = new_rot
        if not edge_map:
            overrides.pop(edge, None)

        self._mark_modified_and_redraw("Rotate Pieced Border Unit")
        self._refresh_properties_panel()
        return True

    def reset_pieced_border_unit_rotations(self, layer_id: str) -> bool:
        """Clear all per-unit rotation overrides on a pieced BorderLayer."""
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return False
        if not isinstance(layer, BorderLayer) or not layer.border_spec.pieced_unit_overrides:
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        layer.border_spec.pieced_unit_overrides.clear()
        self._mark_modified_and_redraw("Reset Pieced Border Unit Rotations")
        self._refresh_properties_panel()
        return True

    def reset_pieced_border_patch_colors(self, layer_id: str) -> bool:
        """Clear all per-patch color overrides on a pieced BorderLayer."""
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return False
        if not isinstance(layer, BorderLayer) or not layer.border_spec.pieced_patch_overrides:
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        layer.border_spec.pieced_patch_overrides.clear()
        self._mark_modified_and_redraw("Reset Pieced Border Patch Colors")
        self._refresh_properties_panel()
        return True

    def fit_pieced_border_whole_units(self, layer_id: str) -> bool:
        """Insert a spacer border (or snap unit length) so whole units fit evenly on all edges."""
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return False
        if not isinstance(layer, BorderLayer) or layer.locked:
            return False
        spec = layer.border_spec
        if spec.fill_mode != "pieced":
            return False

        analysis = analyze_pieced_border_fit(spec)
        if analysis.all_exact:
            spec.pieced_lock_unit_size = True
            self._mark_modified_and_redraw("Lock Pieced Border Unit Size")
            self._refresh_properties_panel()
            self.statusBar().showMessage(
                "Pieced border already fits whole units on all edges.", 4000
            )
            return True

        spacer_fab = next(iter(spec.edge_fabrics.values()), None) or spec.pieced_slot_fabrics.get(1)
        spacer_edges = {e: spacer_fab for e in BORDER_EDGES} if spacer_fab else {}
        spacer_id, _ = self._next_layer_id_and_name()
        idx = self._document.layers.index(layer)

        if spec.fit_to_canvas:
            lr, tb = analysis.spacer_lr_in, analysis.spacer_tb_in
            outer = spec.outer_bounds_in()
            rem_w = outer.width - spec.widths_in.left - spec.widths_in.right - 2.0 * lr
            rem_h = outer.height - spec.widths_in.top - spec.widths_in.bottom - 2.0 * tb
            if rem_w >= 4.0 and rem_h >= 4.0 and (lr > 0.0 or tb > 0.0):
                spacer = BorderLayer(
                    id=spacer_id,
                    name=f"{layer.name} Spacer",
                    border_spec=BorderSpec(
                        widths_in=BorderWidths(top=tb, right=lr, bottom=tb, left=lr),
                        corner_style="butt",
                        fill_mode="solid",
                        edge_fabrics=spacer_edges,
                        fit_to_canvas=True,
                    ),
                )
                self._document.layers.insert(idx + 1, spacer)
                spec.pieced_lock_unit_size = True
                sync_document_layout(self._document)
                msg = (
                    f'Added "{spacer.name}" ({lr:.2f}" L/R × {tb:.2f}" T/B) '
                    f'for whole {spec.pieced_unit_length_in:.2f}" pieced units'
                )
            else:
                spec.pieced_unit_length_in = analysis.suggested_unit_length_in
                spec.pieced_lock_unit_size = True
                msg = f'Adjusted unit length to {spec.pieced_unit_length_in:.2f}" for whole units'
        else:
            lr, tb = analysis.outward_spacer_lr_in, analysis.outward_spacer_tb_in
            ib = spec.inner_bounds_in
            spacer_spec = BorderSpec(
                inner_bounds_in=RectBounds(ib.x, ib.y, ib.width, ib.height),
                widths_in=BorderWidths(top=tb, right=lr, bottom=tb, left=lr),
                corner_style="butt",
                fill_mode="solid",
                edge_fabrics=spacer_edges,
                fit_to_canvas=False,
            )
            spacer = BorderLayer(id=spacer_id, name=f"{layer.name} Spacer", border_spec=spacer_spec)
            self._document.layers.insert(idx, spacer)
            spec.inner_bounds_in = spacer_spec.outer_bounds_in()
            spec.pieced_lock_unit_size = True
            outer = spec.outer_bounds_in()
            self._document.width_in = max(self._document.width_in, outer.x + outer.width)
            self._document.height_in = max(self._document.height_in, outer.y + outer.height)
            msg = f'Added outward "{spacer.name}" ({lr:.2f}" L/R × {tb:.2f}" T/B) for whole units'

        self._mark_modified_and_redraw("Fit Whole Pieced Border Units")
        self._refresh_layers_panel()
        self.statusBar().showMessage(msg, 5000)
        return True

    def fit_grid_units_to_inner_body(self, layer_id: str) -> bool:
        """Adjust cols/rows or piece size so whole units fit cleanly inside the inner body."""
        try:
            layer = self._document.get_layer(layer_id)
        except KeyError:
            return False
        if not isinstance(layer, GridLayer) or layer.locked:
            return False
        spec = layer.grid_spec
        if spec.grid_type == "modular":
            return False

        body = sync_document_layout(self._document)
        body_w = (
            body.width if spec.fit_to_canvas else (spec.clip_width_in or self._document.width_in)
        )
        body_h = (
            body.height if spec.fit_to_canvas else (spec.clip_height_in or self._document.height_in)
        )
        gtype = spec.grid_type

        if gtype == "square":
            target = max(1.0, (spec.cell_width_in + spec.cell_height_in) * 0.5)
            s = max(0.0, spec.sashing_width_in)
            best_pair: tuple[int, int] | None = None
            best_score = float("inf")
            base_cols = max(1, min(50, int(round(body_w / target))))
            for c in range(max(1, base_cols - 3), min(50, base_cols + 4)):
                v_gaps = (c + 1) if spec.sashing_outer_edges else max(0, c - 1)
                cw = (body_w - v_gaps * s) / c
                if cw < 0.5:
                    continue
                ideal_r = max(1, min(50, int(round(body_h / max(0.5, cw + s)))))
                for r in range(max(1, ideal_r - 2), min(50, ideal_r + 3)):
                    h_gaps = (r + 1) if spec.sashing_outer_edges else max(0, r - 1)
                    ch = (body_h - h_gaps * s) / r
                    if ch < 0.5:
                        continue
                    aspect_err = abs(cw - ch) / max(cw, ch)
                    size_drift = abs(cw - target) / target
                    score = aspect_err * 4.0 + size_drift * 0.35
                    if score < best_score:
                        best_score = score
                        best_pair = (c, r)
            if best_pair is None:
                return False
            spec.cols, spec.rows = best_pair
            if spec.fit_to_canvas:
                sync_document_layout(self._document)
            else:
                v_gaps = (spec.cols + 1) if spec.sashing_outer_edges else max(0, spec.cols - 1)
                h_gaps = (spec.rows + 1) if spec.sashing_outer_edges else max(0, spec.rows - 1)
                spec.cell_width_in = max(0.5, round((body_w - v_gaps * s) / spec.cols, 2))
                spec.cell_height_in = max(0.5, round((body_h - h_gaps * s) / spec.rows, 2))
            self._mark_modified_and_redraw("Fit Whole Square Units Inside Borders")
            self._refresh_properties_panel()
            self.statusBar().showMessage(
                f'Fitted {spec.cols} × {spec.rows} square-proportioned blocks '
                f'({spec.cell_width_in:.2f}" × {spec.cell_height_in:.2f}") inside quilt body',
                5000,
            )
            return True

        # Tessellation grids: snap cell_width_in so an exact integer count spans the primary axis
        primary_span = body_w
        if (gtype == "hex" and spec.orientation == "flat") or (
            gtype == "triangle" and spec.orientation == "vertical"
        ):
            primary_span = body_h
        count = max(1, int(round(primary_span / max(0.5, spec.cell_width_in))))
        new_w = max(0.5, min(48.0, round(primary_span / count, 2)))
        old_w = spec.cell_width_in
        spec.cell_width_in = new_w
        if gtype == "triangle":
            expected_old_h = old_w * math.sqrt(3.0) / 2.0
            if abs(spec.cell_height_in - expected_old_h) <= 0.15:
                spec.cell_height_in = max(0.5, min(48.0, round(new_w * math.sqrt(3.0) / 2.0, 2)))
            else:
                sec_span = body_w if spec.orientation == "vertical" else body_h
                sec_count = max(1, int(round(sec_span / max(0.5, spec.cell_height_in))))
                spec.cell_height_in = max(0.5, min(48.0, round(sec_span / sec_count, 2)))
        elif gtype == "diamond":
            expected_old_h = old_w * math.sqrt(3.0)
            if abs(spec.cell_height_in - expected_old_h) <= 0.15:
                spec.cell_height_in = max(0.5, min(48.0, round(new_w * math.sqrt(3.0), 2)))
            else:
                sec_count = max(1, int(round(body_h / max(0.5, spec.cell_height_in))))
                spec.cell_height_in = max(0.5, min(48.0, round(body_h / sec_count, 2)))
        elif gtype == "tumbler":
            sec_count = max(1, int(round(body_h / max(0.5, spec.cell_height_in))))
            spec.cell_height_in = max(0.5, min(48.0, round(body_h / sec_count, 2)))
        else:
            spec.cell_height_in = new_w

        if spec.fit_to_canvas:
            sync_document_layout(self._document)
        self._mark_modified_and_redraw("Fit Whole Units Inside Borders")
        self._refresh_properties_panel()
        self.statusBar().showMessage(
            f'Fitted {count} whole units across inner body (piece width {new_w:.2f}")',
            5000,
        )
        return True

    def fit_quilt_bounds_to_layers(self) -> None:
        """Shift all layers to origin (0, 0) and resize quilt canvas to fit all layers."""
        bounds = document_content_bounds_in(self._document)
        shift_document_layers(self._document, -bounds.x, -bounds.y)
        self._document.width_in = max(1.0, bounds.width)
        self._document.height_in = max(1.0, bounds.height)
        self._mark_modified_and_redraw("Fit Quilt Size to Layers")
        self._refresh_properties_panel()
        self.canvas.fit_quilt_in_view()

    def wrap_border_around_lower_layers(self, layer_id: str) -> None:
        """Recompute a BorderLayer's inner_bounds_in to wrap all layers beneath it."""
        target = self._document.get_layer(layer_id)
        if not isinstance(target, BorderLayer):
            return
        lower_bounds: list[RectBounds] = []
        for layer in self._document.layers:
            if layer.id == layer_id:
                break
            if isinstance(layer, GridLayer):
                lower_bounds.append(grid_bounds_in(layer.grid_spec))
            elif isinstance(layer, BorderLayer):
                lower_bounds.append(layer.border_spec.outer_bounds_in())
        if not lower_bounds:
            return
        min_x = min(b.x for b in lower_bounds)
        min_y = min(b.y for b in lower_bounds)
        max_x = max(b.x + b.width for b in lower_bounds)
        max_y = max(b.y + b.height for b in lower_bounds)
        target.border_spec.inner_bounds_in = RectBounds(
            x=min_x, y=min_y, width=max_x - min_x, height=max_y - min_y
        )
        self._mark_modified_and_redraw("Wrap Border Around Layers")
        self._refresh_properties_panel()

    def rename_layer(self, layer_id: str, new_name: str) -> None:
        cleaned = new_name.strip()
        if not cleaned:
            return
        layer = self._document.get_layer(layer_id)
        if layer.name == cleaned:
            return
        layer.name = cleaned
        self._mark_modified(f"Rename Layer: {cleaned}")
        self._refresh_layers_panel()
        self._refresh_properties_panel()

    def reorder_layers(self, ordered_layer_ids: list[str]) -> None:
        """Reorder document layers according to bottom-to-top layer IDs."""
        by_id = {layer.id: layer for layer in self._document.layers}
        if len(ordered_layer_ids) != len(by_id) or set(ordered_layer_ids) != set(by_id):
            return
        if [layer.id for layer in self._document.layers] == ordered_layer_ids:
            return
        self._document.layers = [by_id[layer_id] for layer_id in ordered_layer_ids]
        sync_document_layout(self._document)
        self._mark_modified_and_redraw("Reorder Layers")
        self._refresh_layers_panel()
