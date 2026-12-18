from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from gracie_blue.geometry.applique_motif import stamp_motif_to_freeform_polygons
from gracie_blue.models import AppliqueMotif, Fabric, FreeformPolygon
from gracie_blue.storage import export_motif_pack, import_motif_pack
from gracie_blue.ui.motif_designer import AppliqueMotifDesignerDialog


class MainWindowMotifsMixin:
    """MainWindow mixin for Appliqué Motif Designer, Motif library, and canvas stamping."""

    def refresh_applique_motifs(self) -> None:
        """Reload AppliqueMotif library entries into the Motifs dock."""
        motifs = self._library_repo.list_motifs()
        self.palette.set_applique_motifs(motifs)

    def open_motif_designer(self, motif_id: int | None = None) -> AppliqueMotif | None:
        """Open the dedicated Appliqué Motif Designer Workshop dialog."""
        existing = self._library_repo.get_motif(motif_id) if motif_id is not None else None
        dlg = AppliqueMotifDesignerDialog(initial_motif=existing, parent=self)
        if dlg.exec() != dlg.DialogCode.Accepted:
            return None
        draft = dlg.result_motif()
        if draft is None:
            return None

        if (
            existing is not None
            and not existing.is_builtin
            and existing.source_library_id is not None
        ):
            saved = self._library_repo.update_motif(existing.source_library_id, draft)
        else:
            saved = self._library_repo.add_motif(draft, rename_if_exists=True)
        self.refresh_applique_motifs()
        self.palette.motifs_tab.select_motif_by_name(saved.name)
        self.statusBar().showMessage(f"Saved appliqué motif '{saved.name}'", 3000)
        return saved

    def _default_motif_slot_fabrics(self, motif: AppliqueMotif) -> dict[int, str]:
        slots = motif.color_slots()
        if not slots:
            return {}
        candidates: list[Fabric] = []
        sel_fab = self.palette.selected_fabric()
        if sel_fab is not None:
            candidates.append(sel_fab)
        for fab in self._document.fabrics.values():
            if all(fab.color_hex != c.color_hex for c in candidates):
                candidates.append(fab)
        if len(candidates) < max(slots):
            for lib_fab in self._library_repo.list_fabrics()[:20]:
                if all(lib_fab.name != c.name for c in candidates):
                    candidates.append(lib_fab)
                if len(candidates) >= max(slots):
                    break
        mapping: dict[int, str] = {}
        for idx, slot in enumerate(slots):
            if candidates:
                fab = candidates[idx % len(candidates)]
                mapping[slot] = self._ensure_document_fabric_key(fab)
        return mapping

    def stamp_motif_to_active_canvas(
        self,
        motif_id: int | None = None,
        *,
        x_in: float | None = None,
        y_in: float | None = None,
    ) -> list[FreeformPolygon]:
        """Stamp an AppliqueMotif onto the active or new FreeformLayer."""
        motif = (
            self._library_repo.get_motif(motif_id)
            if motif_id is not None
            else self.palette.selected_applique_motif()
        )
        if motif is None:
            return []

        layer = self._ensure_editable_freeform_layer()
        cx = x_in if x_in is not None else self._document.width_in * 0.5
        cy = y_in if y_in is not None else self._document.height_in * 0.5
        slot_fabrics = self._default_motif_slot_fabrics(motif)
        stamped = stamp_motif_to_freeform_polygons(
            motif,
            x_in=cx,
            y_in=cy,
            slot_fabrics=slot_fabrics,
        )
        if not stamped:
            return []

        taken_ids = {p.id for p in layer.polygons} | {b.id for b in layer.blocks}
        for poly in stamped:
            if poly.id in taken_ids:
                poly.id = self._next_freeform_item_id(layer, "ffp")
            taken_ids.add(poly.id)
            layer.polygons.append(poly)

        self.select_active_layer(layer.id)
        self._mark_modified_and_redraw(f"Stamp Motif: {motif.name}")
        self._refresh_layers_panel()
        self._refresh_properties_panel()
        self.statusBar().showMessage(
            f"Stamped '{motif.name}' ({len(stamped)} appliqué pieces)", 3000
        )
        return stamped

    def delete_applique_motif(self, motif_id: int) -> bool:
        """Delete a user motif from the SQLite library."""
        motif = self._library_repo.get_motif(motif_id)
        if motif is None:
            return False
        if motif.is_builtin:
            QMessageBox.information(
                self,
                "Built-In Motif",
                f"'{motif.name}' is a curated starter motif and cannot be deleted.",
            )
            return False
        ok = self._library_repo.delete_motif(motif_id)
        if ok:
            self.refresh_applique_motifs()
        return ok

    def export_motifs_pack_dialog(self) -> Path | None:
        """Export motifs in the library to a portable .graciemotif pack file."""
        motifs = self._library_repo.list_motifs()
        if not motifs:
            return None
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export Appliqué Motif Pack",
            str(Path.home() / "applique_motifs.graciemotif"),
            "Gracie Blue Motif Pack (*.graciemotif);;JSON Files (*.json)",
        )
        if not path_str:
            return None
        out = export_motif_pack(motifs, Path(path_str))
        self.statusBar().showMessage(f"Exported {len(motifs)} motifs to {out.name}", 3000)
        return out

    def import_motifs_pack_dialog(self) -> int:
        """Import Appliqué Motifs from a .graciemotif pack into library.db."""
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Import Appliqué Motif Pack",
            str(Path.home()),
            "Gracie Blue Motif Pack (*.graciemotif *.json)",
        )
        if not path_str:
            return 0
        imported = import_motif_pack(Path(path_str))
        for motif in imported:
            self._library_repo.add_motif(motif, rename_if_exists=True)
        if imported:
            self.refresh_applique_motifs()
        self.statusBar().showMessage(f"Imported {len(imported)} appliqué motifs", 3000)
        return len(imported)
