"""MainWindow mixin for reusable ColorPalette workflows and colorway comparison."""

from __future__ import annotations

from typing import Literal

from PySide6.QtWidgets import QInputDialog

from gracie_blue.models import ColorPalette, ColorwayVariation
from gracie_blue.operations.palettes import (
    PaletteApplicationResult,
    PaletteMappingMode,
    apply_palette_to_document,
    build_palette_from_document,
    create_colorway_from_palette,
)
from gracie_blue.ui.colorways_studio import ColorwaysDialog
from gracie_blue.ui.palette_builder_dialog import PaletteBuilderDialog


class MainWindowPalettesMixin:
    """Reusable ColorPalette management, 1-click recoloring, and Colorway Comparison handlers."""

    def refresh_saved_palettes(self) -> None:
        """Reload reusable ColorPalettes from SQLite into the sidebar Palettes tab."""
        palettes = self._library_repo.list_color_palettes()
        self.palette.set_color_palettes(palettes)

    def apply_saved_palette(
        self,
        palette_id: int,
        *,
        scope: Literal["quilt", "selection"] = "quilt",
        mapping_mode: PaletteMappingMode = "value_matched",
        save_as_colorway: bool = False,
    ) -> PaletteApplicationResult | None:
        """Apply a saved ColorPalette to the entire quilt or currently selected cells/items."""
        pal = self._library_repo.get_color_palette(palette_id)
        if pal is None:
            return None
        fabrics = self._library_repo.resolve_palette_fabrics(pal)
        if not fabrics:
            return None

        sel_cells = self.canvas.selected_cells if scope == "selection" else None
        sel_ff = self.canvas.selected_freeform_items if scope == "selection" else None
        if scope == "selection" and not sel_cells and not sel_ff:
            self.statusBar().showMessage(
                "Select one or more cells or freeform items first.", 2500
            )
            return None

        cw_name = pal.name if save_as_colorway else None
        result = apply_palette_to_document(
            self._document,
            fabrics,
            scope=scope,
            mapping_mode=mapping_mode,
            active_layer_id=self.canvas.active_layer_id,
            selected_cells=sel_cells,
            selected_freeform_items=sel_ff,
            save_as_colorway_name=cw_name,
        )
        if result.changed_count <= 0:
            self.statusBar().showMessage(f"Palette '{pal.name}' caused no changes.", 2500)
            return result

        label_scope = "Selection" if scope == "selection" else "Quilt"
        self._mark_modified_and_redraw(f"Apply Palette ({label_scope}): {pal.name}")
        self._refresh_properties_panel()
        self._refresh_palette()
        self.statusBar().showMessage(
            f"Applied palette '{pal.name}' to {label_scope.lower()} "
            f"({result.changed_count} slot(s) updated).",
            3000,
        )
        return result

    def create_colorway_from_saved_palette(
        self,
        palette_id: int,
        *,
        mapping_mode: PaletteMappingMode = "value_matched",
        apply_immediately: bool = True,
    ) -> ColorwayVariation | None:
        """Create (and optionally switch to) a saved ColorwayVariation from a ColorPalette."""
        pal = self._library_repo.get_color_palette(palette_id)
        if pal is None:
            return None
        fabrics = self._library_repo.resolve_palette_fabrics(pal)
        if not fabrics:
            return None
        cw = create_colorway_from_palette(
            self._document,
            pal,
            fabrics,
            mapping_mode=mapping_mode,
            apply_immediately=apply_immediately,
        )
        self._mark_modified_and_redraw(f"Colorway from Palette: {cw.name}")
        self._refresh_properties_panel()
        self._refresh_palette()
        self.statusBar().showMessage(f"Created colorway '{cw.name}' from '{pal.name}'.", 3000)
        return cw

    def save_current_quilt_as_palette(self, name: str | None = None) -> ColorPalette | None:
        """Capture the current quilt's active fabrics into SQLite as a reusable ColorPalette."""
        default_name = f"{self._document.name} Palette"
        if name is None:
            entered, ok = QInputDialog.getText(
                self,
                "Save Quilt Colors as Palette",
                "Palette name:",
                text=default_name,
            )
            if not ok:
                return None
            pal_name = entered.strip() or default_name
        else:
            pal_name = name.strip() or default_name
        pal = build_palette_from_document(self._document, name=pal_name)
        if not pal.entries:
            self.statusBar().showMessage("No active fabrics on this quilt yet.", 2500)
            return None
        saved = self._library_repo.add_color_palette(pal, unique_name=True)
        self.refresh_saved_palettes()
        self.palette.lower_tabs.setCurrentIndex(2)
        self.statusBar().showMessage(f"Saved palette '{saved.name}'.", 3000)
        return saved

    def open_palette_builder(self, palette_id: int | None = None) -> ColorPalette | None:
        """Open PaletteBuilderDialog to create or edit a reusable ColorPalette."""
        existing = (
            self._library_repo.get_color_palette(palette_id)
            if palette_id is not None
            else None
        )
        dlg = PaletteBuilderDialog(
            self._library_repo,
            palette=existing,
            document=self._document,
            parent=self,
        )
        if dlg.exec() != PaletteBuilderDialog.DialogCode.Accepted:
            return None
        saved = dlg.saved_palette()
        self.refresh_saved_palettes()
        if saved is not None:
            self.palette.lower_tabs.setCurrentIndex(2)
            self.statusBar().showMessage(f"Saved color palette '{saved.name}'.", 3000)
        return saved

    def duplicate_saved_palette(self, palette_id: int) -> ColorPalette | None:
        cloned = self._library_repo.duplicate_color_palette(palette_id)
        self.refresh_saved_palettes()
        self.statusBar().showMessage(f"Duplicated palette '{cloned.name}'.", 2500)
        return cloned

    def delete_saved_palette(self, palette_id: int) -> bool:
        deleted = self._library_repo.delete_color_palette(palette_id)
        if deleted:
            self.refresh_saved_palettes()
            self.statusBar().showMessage("Deleted saved color palette.", 2500)
        return deleted

    def open_colorway_comparison(self) -> None:
        """Open the Expanded Colorways Studio directly on Side-by-Side Compare."""
        dialog = ColorwaysDialog(
            self._document,
            library_repo=self._library_repo,
            initial_tab=1,
            parent=self,
        )
        dialog.colorways_changed.connect(self._on_colorways_updated)
        dialog.palettes_changed.connect(self.refresh_saved_palettes)
        dialog.exec()
