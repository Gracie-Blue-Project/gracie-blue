from __future__ import annotations

import copy

from gracie_blue.geometry import (
    create_grid_geometry,
    map_patch_to_cell,
    world_fpp_piece_polygons,
)
from gracie_blue.models import (
    FPPLayer,
    FreeformLayer,
    FussyCutTransform,
    GridLayer,
    RectBounds,
)
from gracie_blue.operations import (
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
)
from gracie_blue.ui.canvas import CanvasTool
from gracie_blue.ui.fussy_cut_dialog import FussyCutApplyScope, FussyCutDialog


class MainWindowFussyCutMixin:
    """MainWindowFussyCutMixin for MainWindow."""

    def _on_activate_fussy_cut_mode(self, checked: bool = True) -> None:
        if checked or not self.tool_options.fussy_cut_mode_enabled():
            self.set_tool(CanvasTool.RECOLOR)
            self.tool_options.set_fussy_cut_mode(True)
            self._sync_fussy_cut_action_checked()
            self.statusBar().showMessage(
                "Fussy Cut Mode: Click any patch, appliqué shape, or FPP piece to position & align "
                "its fabric print.",
                4500,
            )
        else:
            self.tool_options.set_fussy_cut_mode(False)
            self._sync_fussy_cut_action_checked()
            self.statusBar().showMessage("Fussy Cut Mode disabled.", 2000)

    def _apply_fussy_cut_dialog_result(
        self,
        *,
        fabric_key: str,
        dlg: FussyCutDialog,
    ) -> None:
        """Apply optional newly loaded print image onto the document's fabric entry."""
        if dlg.fabric_image_changed and fabric_key in self._document.fabrics:
            self._document.fabrics[fabric_key] = dlg.updated_fabric

    def apply_fussy_cut_grid_patch(
        self,
        layer_id: str,
        cell_key: str,
        patch_index: int,
        transform: FussyCutTransform | None,
        *,
        scope: FussyCutApplyScope = FussyCutApplyScope.PATCH,
    ) -> int:
        """Apply (or clear if None) a FussyCutTransform on a grid patch with optional scope."""
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, GridLayer) or layer.locked or cell_key not in layer.cells:
            return 0
        placement = layer.cells[cell_key]
        target_fab_id = resolve_patch_fabric(self._document, layer, cell_key, patch_index)
        changed = 0

        if scope == FussyCutApplyScope.PATCH:
            targets = [(cell_key, patch_index)]
        elif scope == FussyCutApplyScope.SAME_BLOCK_PATCH:
            targets = [
                (ck, patch_index)
                for ck, pl in layer.cells.items()
                if pl.block_key == placement.block_key
            ]
        else:
            targets = []
            for ck, pl in layer.cells.items():
                blk = self._document.blocks.get(pl.block_key)
                if blk is None:
                    continue
                for p in blk.patches:
                    if (
                        resolve_patch_fabric(self._document, layer, ck, p.patch_index)
                        == target_fab_id
                    ):
                        targets.append((ck, p.patch_index))

        for ck, pidx in targets:
            pl = layer.cells[ck]
            if transform is None:
                if pidx in pl.fussy_cuts:
                    del pl.fussy_cuts[pidx]
                    changed += 1
            else:
                pl.fussy_cuts[pidx] = copy.deepcopy(transform)
                changed += 1

        if changed > 0:
            self._mark_modified_and_redraw("Fussy Cut Fabric")
        return changed

    def open_fussy_cut_for_grid_patch(
        self, layer_id: str, cell_key: str, patch_index: int
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, GridLayer):
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        placement = layer.cells.get(cell_key)
        if placement is None or placement.block_key not in self._document.blocks:
            return False
        fab_id = resolve_patch_fabric(self._document, layer, cell_key, patch_index)
        if fab_id is None or fab_id not in self._document.fabrics:
            self.statusBar().showMessage(
                "Assign a fabric to this patch before fussy cutting.", 2500
            )
            return False
        fabric = self._document.fabrics[fab_id]
        block = self._document.blocks[placement.block_key]
        patch = next((p for p in block.patches if p.patch_index == patch_index), None)
        if patch is None:
            return False

        canvas_bounds = RectBounds(0.0, 0.0, self._document.width_in, self._document.height_in)
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        cell_poly = geom.cell_polygon(cell_key)
        unclipped = (
            geom.unclipped_cell_polygon(cell_key)
            if hasattr(geom, "unclipped_cell_polygon")
            else cell_poly
        )
        clip_poly = geom.clip_polygon() if hasattr(geom, "clip_polygon") else None
        patch_pts = map_patch_to_cell(
            patch.points,
            unclipped,
            rotation_deg=placement.rotation_deg,
            flip_h=placement.flip_h,
            flip_v=placement.flip_v,
            clip_polygon=clip_poly,
            geometry_family=block.geometry_family,
        )
        if len(patch_pts) < 3:
            return False

        dlg = FussyCutDialog(
            fabric=fabric,
            patch_points_in=patch_pts,
            initial_transform=placement.fussy_cuts.get(patch_index),
            seam_allowance_in=self._document.seam_allowance_in,
            allow_block_scope=True,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FussyCutDialog.DialogCode.Accepted:
            return False
        self._apply_fussy_cut_dialog_result(fabric_key=fab_id, dlg=dlg)
        count = self.apply_fussy_cut_grid_patch(
            layer_id,
            cell_key,
            patch_index,
            dlg.result_transform(),
            scope=dlg.apply_scope,
        )
        if count == 0 and dlg.fabric_image_changed:
            self._mark_modified_and_redraw("Update Fabric Swatch")
        self.statusBar().showMessage(
            f"Updated fussy cut on {max(1, count)} patch(es).", 2500
        )
        return True

    def open_fussy_cut_for_floating_patch(
        self, layer_id: str, item_id: str, patch_index: int
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, (FreeformLayer, GridLayer)):
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        fb = (
            layer.get_block(item_id)
            if isinstance(layer, FreeformLayer)
            else layer.get_modular_block(item_id)
        )
        block = self._document.blocks.get(fb.block_key)
        if block is None:
            return False
        fab_id = resolve_floating_patch_fabric(self._document, layer, item_id, patch_index)
        if fab_id is None or fab_id not in self._document.fabrics:
            self.statusBar().showMessage(
                "Assign a fabric to this patch before fussy cutting.", 2500
            )
            return False
        patch = next((p for p in block.patches if p.patch_index == patch_index), None)
        if patch is None:
            return False
        patch_pts = map_patch_to_cell(
            patch.points,
            fb.cell_polygon(),
            flip_h=fb.flip_h,
            flip_v=fb.flip_v,
            geometry_family=block.geometry_family,
        )
        if len(patch_pts) < 3:
            return False

        dlg = FussyCutDialog(
            fabric=self._document.fabrics[fab_id],
            patch_points_in=patch_pts,
            initial_transform=fb.fussy_cuts.get(patch_index),
            seam_allowance_in=self._document.seam_allowance_in,
            allow_block_scope=True,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FussyCutDialog.DialogCode.Accepted:
            return False
        self._apply_fussy_cut_dialog_result(fabric_key=fab_id, dlg=dlg)
        res = dlg.result_transform()
        blocks_list = layer.blocks if isinstance(layer, FreeformLayer) else layer.modular_blocks
        scope = dlg.apply_scope
        if scope == FussyCutApplyScope.PATCH:
            target_pairs = [(fb, patch_index)]
        elif scope == FussyCutApplyScope.SAME_BLOCK_PATCH:
            target_pairs = [(b, patch_index) for b in blocks_list if b.block_key == fb.block_key]
        else:
            target_pairs = []
            for b in blocks_list:
                b_def = self._document.blocks.get(b.block_key)
                if b_def is None:
                    continue
                for p in b_def.patches:
                    if (
                        resolve_floating_patch_fabric(self._document, layer, b.id, p.patch_index)
                        == fab_id
                    ):
                        target_pairs.append((b, p.patch_index))
        for target_fb, pidx in target_pairs:
            if res is None:
                target_fb.fussy_cuts.pop(pidx, None)
            else:
                target_fb.fussy_cuts[pidx] = copy.deepcopy(res)
        self._mark_modified_and_redraw("Fussy Cut Fabric")
        return True

    def open_fussy_cut_for_freeform_polygon(self, layer_id: str, poly_id: str) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FreeformLayer):
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        poly = layer.get_polygon(poly_id)
        fab_id = poly.fabric_id
        if fab_id is None or fab_id not in self._document.fabrics:
            self.statusBar().showMessage(
                "Assign a fabric to this shape before fussy cutting.", 2500
            )
            return False
        dlg = FussyCutDialog(
            fabric=self._document.fabrics[fab_id],
            patch_points_in=poly.world_points(),
            initial_transform=poly.fussy_cut,
            seam_allowance_in=self._document.seam_allowance_in,
            allow_block_scope=False,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FussyCutDialog.DialogCode.Accepted:
            return False
        self._apply_fussy_cut_dialog_result(fabric_key=fab_id, dlg=dlg)
        res = dlg.result_transform()
        targets = (
            [p for p in layer.polygons if p.fabric_id == fab_id]
            if dlg.apply_scope == FussyCutApplyScope.FABRIC_LAYER
            else [poly]
        )
        for p in targets:
            p.fussy_cut = copy.deepcopy(res) if res is not None else None
        self._mark_modified_and_redraw("Fussy Cut Fabric")
        return True

    def open_fussy_cut_for_fpp_piece(
        self, layer_id: str, section_id: str, piece_number: int
    ) -> bool:
        layer = self._document.get_layer(layer_id)
        if not isinstance(layer, FPPLayer):
            return False
        if layer.locked:
            self.statusBar().showMessage("Target layer is locked.", 2000)
            return False
        sec = layer.get_section(section_id)
        piece = sec.get_piece(piece_number)
        fab_id = piece.fabric_id
        if fab_id is None or fab_id not in self._document.fabrics:
            self.statusBar().showMessage(
                "Assign a fabric to this FPP piece before fussy cutting.", 2500
            )
            return False
        pts_in = next(
            (pts for p, pts in world_fpp_piece_polygons(sec) if p.piece_number == piece_number),
            None,
        )
        if not pts_in or len(pts_in) < 3:
            return False
        dlg = FussyCutDialog(
            fabric=self._document.fabrics[fab_id],
            patch_points_in=pts_in,
            initial_transform=piece.fussy_cut,
            seam_allowance_in=self._document.seam_allowance_in,
            allow_block_scope=False,
            dark_mode=self.current_theme == "dark",
            parent=self,
        )
        if dlg.exec() != FussyCutDialog.DialogCode.Accepted:
            return False
        self._apply_fussy_cut_dialog_result(fabric_key=fab_id, dlg=dlg)
        res = dlg.result_transform()
        if dlg.apply_scope == FussyCutApplyScope.FABRIC_LAYER:
            for s in layer.sections:
                for p in s.pieces:
                    if p.fabric_id == fab_id:
                        p.fussy_cut = copy.deepcopy(res) if res is not None else None
        else:
            piece.fussy_cut = copy.deepcopy(res) if res is not None else None
        self._mark_modified_and_redraw("Fussy Cut Fabric")
        return True

    def _on_canvas_fussy_loupe_updated(
        self,
        target: dict[str, object],
        fc: FussyCutTransform,
        final_commit: bool,
    ) -> None:
        """Apply live on-canvas fussy-cut loupe pan/scale/rotate directly to the model item."""
        kind = str(target.get("kind") or "")
        layer_id = str(target.get("layer_id") or "")
        layer = self._document.get_layer(layer_id)
        if layer is None or layer.locked:
            return
        updated = False
        if kind == "grid" and isinstance(layer, GridLayer):
            ck = str(target.get("cell_key") or "")
            pidx = target.get("patch_index")
            if ck in layer.cells and isinstance(pidx, int):
                layer.cells[ck].fussy_cuts[pidx] = copy.deepcopy(fc)
                updated = True
        elif kind == "floating_block" and isinstance(layer, (FreeformLayer, GridLayer)):
            iid = str(target.get("item_id") or "")
            pidx = target.get("patch_index")
            if isinstance(pidx, int):
                try:
                    fb = (
                        layer.get_block(iid)
                        if isinstance(layer, FreeformLayer)
                        else layer.get_modular_block(iid)
                    )
                    fb.fussy_cuts[pidx] = copy.deepcopy(fc)
                    updated = True
                except KeyError:
                    return
        elif kind == "freeform_polygon" and isinstance(layer, FreeformLayer):
            iid = str(target.get("item_id") or "")
            try:
                poly = layer.get_polygon(iid)
                poly.fussy_cut = copy.deepcopy(fc)
                updated = True
            except KeyError:
                return
        elif kind == "fpp_piece" and isinstance(layer, FPPLayer):
            sid = str(target.get("section_id") or "")
            pnum = target.get("piece_number")
            if isinstance(pnum, int):
                try:
                    piece = layer.get_section(sid).get_piece(pnum)
                    piece.fussy_cut = copy.deepcopy(fc)
                    updated = True
                except KeyError:
                    return

        if not updated:
            return
        if final_commit:
            self._mark_modified_and_redraw("Fussy Cut Loupe")
        else:
            self.canvas.rebuild_scene()

    def _on_canvas_fussy_loupe_dialog_requested(self, target: dict[str, object]) -> None:
        """Open the full FussyCutDialog on click-without-drag or double-click in loupe mode."""
        kind = str(target.get("kind") or "")
        layer_id = str(target.get("layer_id") or "")
        if kind == "grid":
            pidx = target.get("patch_index")
            if isinstance(pidx, int):
                self.open_fussy_cut_for_grid_patch(
                    layer_id, str(target.get("cell_key") or ""), pidx
                )
        elif kind == "floating_block":
            pidx = target.get("patch_index")
            if isinstance(pidx, int):
                self.open_fussy_cut_for_floating_patch(
                    layer_id, str(target.get("item_id") or ""), pidx
                )
        elif kind == "freeform_polygon":
            self.open_fussy_cut_for_freeform_polygon(layer_id, str(target.get("item_id") or ""))
        elif kind == "fpp_piece":
            pnum = target.get("piece_number")
            if isinstance(pnum, int):
                self.open_fussy_cut_for_fpp_piece(
                    layer_id, str(target.get("section_id") or ""), pnum
                )
