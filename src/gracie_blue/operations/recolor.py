from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from gracie_blue.geometry.borders import build_border_pieces
from gracie_blue.geometry.grid import wedding_ring_region_kind
from gracie_blue.models.document import QuiltDocument
from gracie_blue.models.layers import (
    BORDER_CORNERS,
    BORDER_EDGES,
    BackgroundLayer,
    BorderCorner,
    BorderEdge,
    BorderLayer,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Layer,
    border_patch_override_key,
)


class RecolorScope(StrEnum):
    PATCH = "patch"
    BLOCK = "block"
    LAYER = "layer"
    ALL_LAYERS = "all_layers"


@dataclass(frozen=True)
class GridPatchTarget:
    layer_id: str
    cell_key: str
    patch_index: int


@dataclass(frozen=True)
class BorderEdgeTarget:
    layer_id: str
    edge: BorderEdge

    def __post_init__(self) -> None:
        if self.edge not in BORDER_EDGES:
            raise ValueError(f"Invalid border edge: {self.edge!r}.")


@dataclass(frozen=True)
class BorderCornerstoneTarget:
    layer_id: str
    corner: BorderCorner

    def __post_init__(self) -> None:
        if self.corner not in BORDER_CORNERS:
            raise ValueError(f"Invalid border corner: {self.corner!r}.")


@dataclass(frozen=True)
class BorderPiecedPatchTarget:
    layer_id: str
    region_kind: Literal["edge", "cornerstone"]
    region_name: str
    patch_index: int
    unit_index: int | None = None
    color_slot: int | None = None

    def __post_init__(self) -> None:
        if self.region_kind == "cornerstone":
            if self.region_name not in BORDER_CORNERS:
                raise ValueError(f"Invalid border corner: {self.region_name!r}.")
        elif self.region_kind == "edge":
            if self.region_name not in BORDER_EDGES:
                raise ValueError(f"Invalid border edge: {self.region_name!r}.")
        else:
            raise ValueError(f"Invalid border region_kind: {self.region_kind!r}.")


@dataclass(frozen=True)
class FreeformPolygonTarget:
    layer_id: str
    item_id: str


@dataclass(frozen=True)
class FloatingBlockPatchTarget:
    layer_id: str
    item_id: str
    patch_index: int


@dataclass(frozen=True)
class FPPPieceTarget:
    layer_id: str
    section_id: str
    piece_number: int


@dataclass(frozen=True)
class GridSashingTarget:
    layer_id: str
    part: Literal["strip", "cornerstone"] = "strip"

    def __post_init__(self) -> None:
        if self.part not in ("strip", "cornerstone"):
            raise ValueError(f"Invalid sashing part: {self.part!r}.")


@dataclass(frozen=True)
class BackgroundTarget:
    layer_id: str


RecolorTarget = (
    GridPatchTarget
    | GridSashingTarget
    | BorderEdgeTarget
    | BorderCornerstoneTarget
    | BorderPiecedPatchTarget
    | FreeformPolygonTarget
    | FloatingBlockPatchTarget
    | FPPPieceTarget
    | BackgroundTarget
)


@dataclass
class RecolorResult:
    changed_count: int = 0
    affected_layer_ids: list[str] = field(default_factory=list)
    skipped_locked_layer_ids: list[str] = field(default_factory=list)


def resolve_patch_fabric(
    doc: QuiltDocument,
    layer: GridLayer,
    cell_key: str,
    patch_index: int,
    *,
    fallback_fabric_id: str | None = None,
) -> str | None:
    """Resolve a grid patch's fabric: override -> slot assignment -> fallback."""
    if cell_key not in layer.cells:
        raise KeyError(f"Cell {cell_key!r} has no placement on layer '{layer.id}'.")
    cell = layer.cells[cell_key]
    if cell.block_key not in doc.blocks:
        raise KeyError(f"Block {cell.block_key!r} not found in document '{doc.name}'.")
    block = doc.blocks[cell.block_key]
    patch = block.patch_by_index(patch_index)

    if patch_index in cell.patch_overrides:
        return cell.patch_overrides[patch_index]
    if patch.color_slot in cell.slot_fabrics:
        return cell.slot_fabrics[patch.color_slot]
    return fallback_fabric_id


def resolve_floating_patch_fabric(
    doc: QuiltDocument,
    layer: FreeformLayer | GridLayer,
    item_id: str,
    patch_index: int,
    *,
    fallback_fabric_id: str | None = None,
) -> str | None:
    """Resolve a floating/modular block patch's fabric: override -> slot -> fallback."""
    fb = (
        layer.get_block(item_id)
        if isinstance(layer, FreeformLayer)
        else layer.get_modular_block(item_id)
    )
    if fb.block_key not in doc.blocks:
        raise KeyError(f"Block {fb.block_key!r} not found in document '{doc.name}'.")
    block = doc.blocks[fb.block_key]
    patch = block.patch_by_index(patch_index)

    if patch_index in fb.patch_overrides:
        return fb.patch_overrides[patch_index]
    if patch.color_slot in fb.slot_fabrics:
        return fb.slot_fabrics[patch.color_slot]
    return fallback_fabric_id


def resolve_target_fabric(
    doc: QuiltDocument,
    target: RecolorTarget,
    *,
    fallback_fabric_id: str | None = None,
) -> str | None:
    """Resolve the effective fabric key for any supported recolor target."""
    layer = doc.get_layer(target.layer_id)

    if isinstance(target, GridPatchTarget):
        if not isinstance(layer, GridLayer):
            raise TypeError(f"Layer '{layer.id}' is not a GridLayer.")
        return resolve_patch_fabric(
            doc,
            layer,
            target.cell_key,
            target.patch_index,
            fallback_fabric_id=fallback_fabric_id,
        )

    if isinstance(target, GridSashingTarget):
        if not isinstance(layer, GridLayer):
            raise TypeError(f"Layer '{layer.id}' is not a GridLayer.")
        spec = layer.grid_spec
        if target.part == "cornerstone":
            fab = spec.sashing_cornerstone_fabric_id or spec.sashing_fabric_id
        else:
            fab = spec.sashing_fabric_id
        return fab if fab is not None else fallback_fabric_id

    if isinstance(target, BorderEdgeTarget):
        if not isinstance(layer, BorderLayer):
            raise TypeError(f"Layer '{layer.id}' is not a BorderLayer.")
        return layer.border_spec.edge_fabrics.get(target.edge, fallback_fabric_id)

    if isinstance(target, BorderCornerstoneTarget):
        if not isinstance(layer, BorderLayer):
            raise TypeError(f"Layer '{layer.id}' is not a BorderLayer.")
        return layer.border_spec.cornerstone_fabrics.get(target.corner, fallback_fabric_id)

    if isinstance(target, BorderPiecedPatchTarget):
        if not isinstance(layer, BorderLayer):
            raise TypeError(f"Layer '{layer.id}' is not a BorderLayer.")
        spec = layer.border_spec
        ov_key = border_patch_override_key(
            target.region_kind,
            target.region_name,
            target.unit_index,
            target.patch_index,
        )
        if ov_key in spec.pieced_patch_overrides:
            return spec.pieced_patch_overrides[ov_key]
        if target.color_slot is not None and target.color_slot in spec.pieced_slot_fabrics:
            return spec.pieced_slot_fabrics[target.color_slot]
        if target.region_kind == "cornerstone":
            return spec.cornerstone_fabrics.get(
                target.region_name,
                spec.edge_fabrics.get("top", fallback_fabric_id),
            )
        return spec.edge_fabrics.get(target.region_name, fallback_fabric_id)

    if isinstance(target, FreeformPolygonTarget):
        if not isinstance(layer, FreeformLayer):
            raise TypeError(f"Layer '{layer.id}' is not a FreeformLayer.")
        poly = layer.get_polygon(target.item_id)
        return poly.fabric_id if poly.fabric_id is not None else fallback_fabric_id

    if isinstance(target, FloatingBlockPatchTarget):
        if not isinstance(layer, (FreeformLayer, GridLayer)):
            raise TypeError(f"Layer '{layer.id}' cannot hold floating/modular blocks.")
        return resolve_floating_patch_fabric(
            doc,
            layer,
            target.item_id,
            target.patch_index,
            fallback_fabric_id=fallback_fabric_id,
        )

    if isinstance(target, FPPPieceTarget):
        if not isinstance(layer, FPPLayer):
            raise TypeError(f"Layer '{layer.id}' is not an FPPLayer.")
        section = layer.get_section(target.section_id)
        piece = section.get_piece(target.piece_number)
        return piece.fabric_id if piece.fabric_id is not None else fallback_fabric_id

    if isinstance(target, BackgroundTarget):
        if not isinstance(layer, BackgroundLayer):
            raise TypeError(f"Layer '{layer.id}' is not a BackgroundLayer.")
        return layer.fabric_id if layer.fabric_id is not None else fallback_fabric_id

    raise TypeError(f"Unsupported recolor target: {type(target).__name__}.")


def swap_fabric_in_layer(
    layer: Layer,
    old_fabric_id: str,
    new_fabric_id: str,
    *,
    respect_locks: bool = True,
) -> RecolorResult:
    """Swap all occurrences of old_fabric_id -> new_fabric_id within a single layer."""
    result = RecolorResult()
    if respect_locks and layer.locked:
        result.skipped_locked_layer_ids.append(layer.id)
        return result
    if old_fabric_id == new_fabric_id:
        return result

    changed = 0
    if isinstance(layer, GridLayer):
        spec = layer.grid_spec
        if spec.sashing_fabric_id == old_fabric_id:
            spec.sashing_fabric_id = new_fabric_id
            changed += 1
        if spec.sashing_cornerstone_fabric_id == old_fabric_id:
            spec.sashing_cornerstone_fabric_id = new_fabric_id
            changed += 1
        for cell in layer.cells.values():
            for slot, fab_id in list(cell.slot_fabrics.items()):
                if fab_id == old_fabric_id:
                    cell.slot_fabrics[slot] = new_fabric_id
                    changed += 1
            for patch_idx, fab_id in list(cell.patch_overrides.items()):
                if fab_id == old_fabric_id:
                    cell.patch_overrides[patch_idx] = new_fabric_id
                    changed += 1
        for fb in layer.modular_blocks:
            for slot, fab_id in list(fb.slot_fabrics.items()):
                if fab_id == old_fabric_id:
                    fb.slot_fabrics[slot] = new_fabric_id
                    changed += 1
            for patch_idx, fab_id in list(fb.patch_overrides.items()):
                if fab_id == old_fabric_id:
                    fb.patch_overrides[patch_idx] = new_fabric_id
                    changed += 1
    elif isinstance(layer, BorderLayer):
        spec = layer.border_spec
        for edge, fab_id in list(spec.edge_fabrics.items()):
            if fab_id == old_fabric_id:
                spec.edge_fabrics[edge] = new_fabric_id
                changed += 1
        for corner, fab_id in list(spec.cornerstone_fabrics.items()):
            if fab_id == old_fabric_id:
                spec.cornerstone_fabrics[corner] = new_fabric_id
                changed += 1
        for slot, fab_id in list(spec.pieced_slot_fabrics.items()):
            if fab_id == old_fabric_id:
                spec.pieced_slot_fabrics[slot] = new_fabric_id
                changed += 1
        for ov_key, fab_id in list(spec.pieced_patch_overrides.items()):
            if fab_id == old_fabric_id:
                spec.pieced_patch_overrides[ov_key] = new_fabric_id
                changed += 1
    elif isinstance(layer, FreeformLayer):
        for poly in layer.polygons:
            if poly.fabric_id == old_fabric_id:
                poly.fabric_id = new_fabric_id
                changed += 1
        for fb in layer.blocks:
            for slot, fab_id in list(fb.slot_fabrics.items()):
                if fab_id == old_fabric_id:
                    fb.slot_fabrics[slot] = new_fabric_id
                    changed += 1
            for patch_idx, fab_id in list(fb.patch_overrides.items()):
                if fab_id == old_fabric_id:
                    fb.patch_overrides[patch_idx] = new_fabric_id
                    changed += 1
    elif isinstance(layer, FPPLayer):
        for section in layer.sections:
            for piece in section.pieces:
                if piece.fabric_id == old_fabric_id:
                    piece.fabric_id = new_fabric_id
                    changed += 1
    elif isinstance(layer, BackgroundLayer):
        if layer.fabric_id == old_fabric_id:
            layer.fabric_id = new_fabric_id
            changed += 1

    if changed > 0:
        result.changed_count = changed
        result.affected_layer_ids.append(layer.id)
    return result


def swap_fabric_in_document(
    doc: QuiltDocument,
    old_fabric_id: str,
    new_fabric_id: str,
    *,
    respect_locks: bool = True,
) -> RecolorResult:
    """Swap all occurrences of old_fabric_id -> new_fabric_id across all layers in a document."""
    if new_fabric_id not in doc.fabrics:
        raise KeyError(f"Fabric {new_fabric_id!r} not found in document '{doc.name}'.")

    combined = RecolorResult()
    if old_fabric_id == new_fabric_id:
        return combined

    for layer in doc.layers:
        layer_result = swap_fabric_in_layer(
            layer,
            old_fabric_id,
            new_fabric_id,
            respect_locks=respect_locks,
        )
        combined.changed_count += layer_result.changed_count
        combined.affected_layer_ids.extend(layer_result.affected_layer_ids)
        combined.skipped_locked_layer_ids.extend(layer_result.skipped_locked_layer_ids)
    return combined


def recolor(
    doc: QuiltDocument,
    target: RecolorTarget,
    new_fabric_id: str,
    scope: RecolorScope,
    *,
    respect_locks: bool = True,
) -> RecolorResult:
    """Apply a 4-scope recolor operation (patch, block, layer, all_layers) to a QuiltDocument."""
    if new_fabric_id not in doc.fabrics:
        raise KeyError(f"Fabric {new_fabric_id!r} not found in document '{doc.name}'.")

    # Validate target & resolve current fabric upfront so bad targets always raise cleanly.
    old_fabric_id = resolve_target_fabric(doc, target, fallback_fabric_id=None)
    layer = doc.get_layer(target.layer_id)

    if scope == RecolorScope.ALL_LAYERS:
        if old_fabric_id is None:
            if isinstance(target, BackgroundTarget):
                if respect_locks and layer.locked:
                    return RecolorResult(skipped_locked_layer_ids=[layer.id])
                return _recolor_patch(layer, target, new_fabric_id)
            return RecolorResult()
        return swap_fabric_in_document(
            doc,
            old_fabric_id,
            new_fabric_id,
            respect_locks=respect_locks,
        )

    if respect_locks and layer.locked:
        return RecolorResult(skipped_locked_layer_ids=[layer.id])

    if scope == RecolorScope.LAYER:
        if old_fabric_id is None:
            if isinstance(target, BackgroundTarget):
                return _recolor_patch(layer, target, new_fabric_id)
            return RecolorResult()
        return swap_fabric_in_layer(
            layer,
            old_fabric_id,
            new_fabric_id,
            respect_locks=respect_locks,
        )

    if scope == RecolorScope.PATCH:
        return _recolor_patch(layer, target, new_fabric_id)

    if scope == RecolorScope.BLOCK:
        return _recolor_block(doc, layer, target, new_fabric_id)

    raise ValueError(f"Unsupported RecolorScope: {scope!r}.")


def _recolor_patch(
    layer: Layer,
    target: RecolorTarget,
    new_fabric_id: str,
) -> RecolorResult:
    if isinstance(target, GridPatchTarget):
        assert isinstance(layer, GridLayer)
        cell = layer.cells[target.cell_key]
        if cell.patch_overrides.get(target.patch_index) == new_fabric_id:
            return RecolorResult()
        cell.patch_overrides[target.patch_index] = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, GridSashingTarget):
        assert isinstance(layer, GridLayer)
        spec = layer.grid_spec
        if target.part == "cornerstone":
            if spec.sashing_cornerstone_fabric_id == new_fabric_id:
                return RecolorResult()
            spec.sashing_cornerstone_fabric_id = new_fabric_id
        else:
            if spec.sashing_fabric_id == new_fabric_id:
                return RecolorResult()
            spec.sashing_fabric_id = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, BorderEdgeTarget):
        assert isinstance(layer, BorderLayer)
        if layer.border_spec.edge_fabrics.get(target.edge) == new_fabric_id:
            return RecolorResult()
        layer.border_spec.edge_fabrics[target.edge] = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, BorderCornerstoneTarget):
        assert isinstance(layer, BorderLayer)
        if layer.border_spec.cornerstone_fabrics.get(target.corner) == new_fabric_id:
            return RecolorResult()
        layer.border_spec.cornerstone_fabrics[target.corner] = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, BorderPiecedPatchTarget):
        assert isinstance(layer, BorderLayer)
        ov_key = border_patch_override_key(
            target.region_kind,
            target.region_name,
            target.unit_index,
            target.patch_index,
        )
        if layer.border_spec.pieced_patch_overrides.get(ov_key) == new_fabric_id:
            return RecolorResult()
        layer.border_spec.pieced_patch_overrides[ov_key] = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, FreeformPolygonTarget):
        assert isinstance(layer, FreeformLayer)
        poly = layer.get_polygon(target.item_id)
        if poly.fabric_id == new_fabric_id:
            return RecolorResult()
        poly.fabric_id = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, FloatingBlockPatchTarget):
        assert isinstance(layer, (FreeformLayer, GridLayer))
        fb = (
            layer.get_block(target.item_id)
            if isinstance(layer, FreeformLayer)
            else layer.get_modular_block(target.item_id)
        )
        if fb.patch_overrides.get(target.patch_index) == new_fabric_id:
            return RecolorResult()
        fb.patch_overrides[target.patch_index] = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, FPPPieceTarget):
        assert isinstance(layer, FPPLayer)
        section = layer.get_section(target.section_id)
        piece = section.get_piece(target.piece_number)
        if piece.fabric_id == new_fabric_id:
            return RecolorResult()
        piece.fabric_id = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, BackgroundTarget):
        assert isinstance(layer, BackgroundLayer)
        if layer.fabric_id == new_fabric_id:
            return RecolorResult()
        layer.fabric_id = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    raise TypeError(f"Unsupported recolor target: {type(target).__name__}.")


def _recolor_block(
    doc: QuiltDocument,
    layer: Layer,
    target: RecolorTarget,
    new_fabric_id: str,
) -> RecolorResult:
    if isinstance(target, GridPatchTarget):
        assert isinstance(layer, GridLayer)
        if layer.grid_spec.grid_type == "wedding_ring":
            region_kind = wedding_ring_region_kind(target.cell_key)
            if region_kind is not None:
                changed = 0
                for cell_key, other_cell in layer.cells.items():
                    if wedding_ring_region_kind(cell_key) != region_kind:
                        continue
                    other_block = doc.blocks.get(other_cell.block_key)
                    slots = (
                        {patch.color_slot for patch in other_block.patches}
                        if other_block is not None and other_block.patches
                        else {1}
                    )
                    for slot in slots:
                        if other_cell.slot_fabrics.get(slot) != new_fabric_id:
                            other_cell.slot_fabrics[slot] = new_fabric_id
                            changed += 1
                    if other_cell.patch_overrides:
                        other_cell.patch_overrides.clear()
                        changed += 1
                if changed > 0:
                    return RecolorResult(changed_count=changed, affected_layer_ids=[layer.id])
                return RecolorResult()

        cell = layer.cells[target.cell_key]
        block = doc.blocks[cell.block_key]
        clicked_patch = block.patch_by_index(target.patch_index)
        target_slot = clicked_patch.color_slot

        changed = 0
        if cell.slot_fabrics.get(target_slot) != new_fabric_id:
            cell.slot_fabrics[target_slot] = new_fabric_id
            changed += 1

        for patch in block.patches:
            if patch.color_slot == target_slot and patch.patch_index in cell.patch_overrides:
                del cell.patch_overrides[patch.patch_index]
                changed += 1

        if changed > 0:
            return RecolorResult(changed_count=changed, affected_layer_ids=[layer.id])
        return RecolorResult()

    if isinstance(target, GridSashingTarget):
        assert isinstance(layer, GridLayer)
        spec = layer.grid_spec
        if target.part == "cornerstone":
            if spec.sashing_cornerstone_fabric_id == new_fabric_id:
                return RecolorResult()
            spec.sashing_cornerstone_fabric_id = new_fabric_id
        else:
            if spec.sashing_fabric_id == new_fabric_id:
                return RecolorResult()
            spec.sashing_fabric_id = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, BorderEdgeTarget):
        assert isinstance(layer, BorderLayer)
        changed = 0
        for edge in BORDER_EDGES:
            if layer.border_spec.edge_fabrics.get(edge) != new_fabric_id:
                layer.border_spec.edge_fabrics[edge] = new_fabric_id
                changed += 1
        if changed > 0:
            return RecolorResult(changed_count=changed, affected_layer_ids=[layer.id])
        return RecolorResult()

    if isinstance(target, BorderCornerstoneTarget):
        assert isinstance(layer, BorderLayer)
        changed = 0
        for corner in BORDER_CORNERS:
            if layer.border_spec.cornerstone_fabrics.get(corner) != new_fabric_id:
                layer.border_spec.cornerstone_fabrics[corner] = new_fabric_id
                changed += 1
        if changed > 0:
            return RecolorResult(changed_count=changed, affected_layer_ids=[layer.id])
        return RecolorResult()

    if isinstance(target, BorderPiecedPatchTarget):
        assert isinstance(layer, BorderLayer)
        spec = layer.border_spec
        if target.color_slot is None:
            ov_key = border_patch_override_key(
                target.region_kind,
                target.region_name,
                target.unit_index,
                target.patch_index,
            )
            if spec.pieced_patch_overrides.get(ov_key) == new_fabric_id:
                return RecolorResult()
            spec.pieced_patch_overrides[ov_key] = new_fabric_id
            return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

        changed = 0
        if spec.pieced_slot_fabrics.get(target.color_slot) != new_fabric_id:
            spec.pieced_slot_fabrics[target.color_slot] = new_fabric_id
            changed += 1
        for piece in build_border_pieces(spec, doc):
            if piece.color_slot == target.color_slot and piece.patch_index is not None:
                ov_key = border_patch_override_key(
                    piece.region_kind,
                    piece.region_name,
                    piece.unit_index,
                    piece.patch_index,
                )
                if ov_key in spec.pieced_patch_overrides:
                    del spec.pieced_patch_overrides[ov_key]
                    changed += 1
        if changed > 0:
            return RecolorResult(changed_count=changed, affected_layer_ids=[layer.id])
        return RecolorResult()

    if isinstance(target, FreeformPolygonTarget):
        assert isinstance(layer, FreeformLayer)
        poly = layer.get_polygon(target.item_id)
        if poly.fabric_id == new_fabric_id:
            return RecolorResult()
        poly.fabric_id = new_fabric_id
        return RecolorResult(changed_count=1, affected_layer_ids=[layer.id])

    if isinstance(target, FloatingBlockPatchTarget):
        assert isinstance(layer, (FreeformLayer, GridLayer))
        fb = (
            layer.get_block(target.item_id)
            if isinstance(layer, FreeformLayer)
            else layer.get_modular_block(target.item_id)
        )
        block = doc.blocks[fb.block_key]
        clicked_patch = block.patch_by_index(target.patch_index)
        target_slot = clicked_patch.color_slot

        changed = 0
        if fb.slot_fabrics.get(target_slot) != new_fabric_id:
            fb.slot_fabrics[target_slot] = new_fabric_id
            changed += 1
        for patch in block.patches:
            if patch.color_slot == target_slot and patch.patch_index in fb.patch_overrides:
                del fb.patch_overrides[patch.patch_index]
                changed += 1
        if changed > 0:
            return RecolorResult(changed_count=changed, affected_layer_ids=[layer.id])
        return RecolorResult()

    if isinstance(target, FPPPieceTarget):
        assert isinstance(layer, FPPLayer)
        section = layer.get_section(target.section_id)
        clicked_piece = section.get_piece(target.piece_number)
        target_slot = clicked_piece.color_slot
        changed = 0
        for piece in section.pieces:
            if piece.color_slot == target_slot and piece.fabric_id != new_fabric_id:
                piece.fabric_id = new_fabric_id
                changed += 1
        if changed > 0:
            return RecolorResult(changed_count=changed, affected_layer_ids=[layer.id])
        return RecolorResult()

    if isinstance(target, BackgroundTarget):
        return _recolor_patch(layer, target, new_fabric_id)

    raise TypeError(f"Unsupported recolor target: {type(target).__name__}.")
