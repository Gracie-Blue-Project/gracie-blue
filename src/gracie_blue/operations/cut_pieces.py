from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from gracie_blue.geometry.block_builder import polygon_signed_area
from gracie_blue.geometry.borders import build_border_pieces
from gracie_blue.geometry.fpp import world_fpp_piece_polygons
from gracie_blue.geometry.grid import (
    build_sashing_pieces,
    cell_placement_polygon,
    create_grid_geometry,
    map_patch_to_cell,
)
from gracie_blue.models import (
    BackgroundLayer,
    BorderLayer,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Point,
    QuiltDocument,
    RectBounds,
    StripCutMode,
)
from gracie_blue.operations.recolor import (
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
)

CutPieceKind = Literal[
    "grid_patch",
    "strip",
    "sashing",
    "modular_patch",
    "border_solid",
    "border_pieced",
    "freeform_polygon",
    "freeform_block",
    "fpp_piece",
    "background",
]


def min_bounding_box_dimensions(points: list[Point]) -> tuple[float, float]:
    """Return (short_side, long_side) of the minimum-area bounding box for a polygon."""
    if len(points) < 3:
        return (0.0, 0.0)

    angles: set[float] = {0.0}
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        dx = x1 - x0
        dy = y1 - y0
        if math.hypot(dx, dy) > 1e-9:
            angles.add(round(math.atan2(dy, dx) % (math.pi / 2.0), 4))

    best_area = float("inf")
    best_dims = (0.0, 0.0)
    for angle in angles:
        cos_a = math.cos(-angle)
        sin_a = math.sin(-angle)
        xs = [px * cos_a - py * sin_a for px, py in points]
        ys = [px * sin_a + py * cos_a for px, py in points]
        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        area = w * h
        if area < best_area:
            best_area = area
            best_dims = (min(w, h), max(w, h))
    return best_dims


@dataclass(frozen=True)
class CollectedCutPiece:
    """Normalized finished cut-piece record collected uniformly across all quilt layers."""

    piece_id: str
    layer_id: str
    layer_name: str
    kind: CutPieceKind
    source_label: str
    fabric_id: str | None
    points_in: list[Point]
    holes_in: tuple[tuple[Point, ...], ...] = ()
    finished_area_sq_in: float = 0.0
    finished_short_in: float = 0.0
    finished_long_in: float = 0.0
    cut_mode: StripCutMode = "pieced_wof"
    label: str = ""
    block_name: str = ""
    grain_angle_deg: float = 0.0


@dataclass(frozen=True)
class CollectedQuiltPieces:
    """Unified piece collection bundle returned by collect_quilt_cut_pieces()."""

    pieces: list[CollectedCutPiece]
    size_warnings: list[str]
    on_point_layers: list[GridLayer]

    @property
    def total_count(self) -> int:
        return len(self.pieces)

    def by_fabric(self) -> dict[str | None, list[CollectedCutPiece]]:
        grouped: dict[str | None, list[CollectedCutPiece]] = {}
        for piece in self.pieces:
            grouped.setdefault(piece.fabric_id, []).append(piece)
        return grouped

    def unassigned_pieces(self, doc: QuiltDocument) -> list[CollectedCutPiece]:
        return [
            piece
            for piece in self.pieces
            if piece.fabric_id is None or piece.fabric_id not in doc.fabrics
        ]

    def assigned_pieces(self, doc: QuiltDocument) -> list[CollectedCutPiece]:
        return [
            piece
            for piece in self.pieces
            if piece.fabric_id is not None and piece.fabric_id in doc.fabrics
        ]


def collect_quilt_cut_pieces(
    doc: QuiltDocument,
    *,
    include_hidden: bool = False,
    need_polygons: bool = True,
) -> CollectedQuiltPieces:
    """Collect every cut piece uniformly across Grid, Border, Freeform, FPP, and Background."""
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    pieces: list[CollectedCutPiece] = []
    size_warnings: list[str] = []
    seen_size_warnings: set[tuple[str, float, float]] = set()
    on_point_layers: list[GridLayer] = []
    seq = 0

    def _next_id() -> str:
        nonlocal seq
        seq += 1
        return f"P{seq:04d}"

    def _emit_polygon(
        *,
        layer_id: str,
        layer_name: str,
        kind: CutPieceKind,
        source_label: str,
        fabric_id: str | None,
        pts: list[Point],
        holes: tuple[tuple[Point, ...], ...] = (),
        cut_mode: StripCutMode = "pieced_wof",
        label: str = "",
        block_name: str = "",
        grain_angle_deg: float = 0.0,
    ) -> None:
        if len(pts) < 3:
            return
        outer_area = abs(polygon_signed_area(pts))
        if outer_area <= 1e-6:
            return
        hole_area = sum(abs(polygon_signed_area(list(h))) for h in holes if len(h) >= 3)
        net_area = max(1e-6, outer_area - hole_area) if hole_area > 0.0 else outer_area
        short_fin, long_fin = min_bounding_box_dimensions(pts)
        pieces.append(
            CollectedCutPiece(
                piece_id=_next_id(),
                layer_id=layer_id,
                layer_name=layer_name,
                kind=kind,
                source_label=source_label,
                fabric_id=fabric_id,
                points_in=list(pts),
                holes_in=holes,
                finished_area_sq_in=net_area,
                finished_short_in=short_fin,
                finished_long_in=long_fin,
                cut_mode=cut_mode,
                label=label,
                block_name=block_name,
                grain_angle_deg=grain_angle_deg,
            )
        )

    def _record_block_size_warning(
        block_obj: object,
        w_in: float,
        h_in: float,
        *,
        rotation_deg: float = 0.0,
    ) -> None:
        eff_min = (
            block_obj.effective_min_size_in()  # type: ignore[attr-defined]
            if hasattr(block_obj, "effective_min_size_in")
            else None
        )
        if eff_min is None:
            min_s = getattr(block_obj, "min_size_in", None)
            if min_s is None:
                return
            min_w = min_h = float(min_s)
        else:
            min_w, min_h = eff_min
        rot_swapped = round(rotation_deg / 90.0) % 2 == 1
        eff_w, eff_h = (h_in, w_in) if rot_swapped else (w_in, h_in)
        if eff_w + 1e-4 >= min_w and eff_h + 1e-4 >= min_h:
            return
        name = str(getattr(block_obj, "name", "Block"))
        sig = (name, round(w_in, 2), round(h_in, 2))
        if sig in seen_size_warnings:
            return
        seen_size_warnings.add(sig)
        smallest = (
            block_obj.smallest_piece_at_rect_in(eff_w, eff_h)  # type: ignore[attr-defined]
            if hasattr(block_obj, "smallest_piece_at_rect_in")
            else block_obj.smallest_piece_at_size_in(min(eff_w, eff_h))  # type: ignore[attr-defined]
        )
        min_lbl = f'{min_w:g}"' if abs(min_w - min_h) < 1e-4 else f'{min_w:g}" × {min_h:g}"'
        size_warnings.append(
            f'{name} placed at {w_in:.1f}" × {h_in:.1f}" '
            f'(below {min_lbl} recommended min; smallest piece ≈ {smallest:.2f}")'
        )

    # Cache (patch_index, area, short_fin, long_fin) per (block_key, cw, ch, quarter_turn)
    square_patch_metrics: dict[
        tuple[str, float, float, bool], list[tuple[int, float, float, float]]
    ] = {}

    for layer in doc.layers:
        if not include_hidden and not layer.visible:
            continue

        if isinstance(layer, GridLayer):
            if layer.grid_spec.grid_type == "on_point":
                on_point_layers.append(layer)
            for sp in build_sashing_pieces(layer.grid_spec):
                _emit_polygon(
                    layer_id=layer.id,
                    layer_name=layer.name,
                    kind="sashing",
                    source_label="Sashing",
                    fabric_id=sp.fabric_id,
                    pts=sp.points,
                    cut_mode="pieced_wof",
                )

            geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
            clip_poly = geom.clip_polygon() if hasattr(geom, "clip_polygon") else None
            is_fast_square = (
                not need_polygons
                and layer.grid_spec.grid_type == "square"
                and clip_poly is None
            )
            cw_in = layer.grid_spec.cell_width_in
            ch_in = layer.grid_spec.cell_height_in
            is_strip_grid = layer.grid_spec.grid_type == "strip"
            strip_mode: StripCutMode = (
                layer.grid_spec.strip_cut_mode if is_strip_grid else "pieced_wof"
            )
            grid_kind: CutPieceKind = "strip" if is_strip_grid else "grid_patch"
            grid_src = "Strip" if is_strip_grid else "Grid"

            for cell_key in geom.all_cell_keys():
                placement = layer.cells.get(cell_key)
                if placement is None or placement.block_key not in doc.blocks:
                    continue
                block = doc.blocks[placement.block_key]
                has_custom_xf = placement.has_custom_transform()
                eff_w, eff_h = placement.effective_size_in(cw_in, ch_in)
                _record_block_size_warning(
                    block, eff_w, eff_h, rotation_deg=placement.rotation_deg
                )
                if is_fast_square and not has_custom_xf:
                    is_quarter = (placement.rotation_deg % 180) == 90
                    m_key = (placement.block_key, cw_in, ch_in, is_quarter)
                    metrics = square_patch_metrics.get(m_key)
                    if metrics is None:
                        ref_rect: list[Point] = [
                            (0.0, 0.0),
                            (cw_in, 0.0),
                            (cw_in, ch_in),
                            (0.0, ch_in),
                        ]
                        ref_rot = 90 if is_quarter else 0
                        metrics = []
                        for patch in block.patches:
                            pts = map_patch_to_cell(
                                patch.points,
                                ref_rect,
                                rotation_deg=ref_rot,
                                geometry_family=block.geometry_family,
                            )
                            if len(pts) < 3:
                                continue
                            area = abs(polygon_signed_area(pts))
                            if area <= 1e-6:
                                continue
                            s_fin, l_fin = min_bounding_box_dimensions(pts)
                            metrics.append((patch.patch_index, area, s_fin, l_fin))
                        square_patch_metrics[m_key] = metrics
                    for pidx, area, s_fin, l_fin in metrics:
                        fab_id = resolve_patch_fabric(doc, layer, cell_key, pidx)
                        pieces.append(
                            CollectedCutPiece(
                                piece_id=_next_id(),
                                layer_id=layer.id,
                                layer_name=layer.name,
                                kind=grid_kind,
                                source_label=grid_src,
                                fabric_id=fab_id,
                                points_in=[],
                                finished_area_sq_in=area,
                                finished_short_in=s_fin,
                                finished_long_in=l_fin,
                                cut_mode="pieced_wof",
                                block_name=block.name,
                            )
                        )
                    continue

                unclipped = (
                    geom.unclipped_cell_polygon(cell_key)
                    if hasattr(geom, "unclipped_cell_polygon")
                    else geom.cell_polygon(cell_key)
                )
                target_poly = (
                    cell_placement_polygon(unclipped, placement) if has_custom_xf else unclipped
                )
                patch_rot = 0 if has_custom_xf else placement.rotation_deg
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        target_poly,
                        rotation_deg=patch_rot,
                        flip_h=placement.flip_h,
                        flip_v=placement.flip_v,
                        clip_polygon=clip_poly,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_patch_fabric(doc, layer, cell_key, patch.patch_index)
                    _emit_polygon(
                        layer_id=layer.id,
                        layer_name=layer.name,
                        kind=grid_kind,
                        source_label=grid_src,
                        fabric_id=fab_id,
                        pts=pts,
                        cut_mode=strip_mode,
                        label=patch.fpp_display_label() if block.is_fpp else "",
                        block_name=block.name,
                    )

            for fb in layer.modular_blocks:
                block = doc.blocks.get(fb.block_key)
                if block is None:
                    continue
                _record_block_size_warning(
                    block, fb.width_in * fb.scale, fb.height_in * fb.scale
                )
                cell_poly = fb.cell_polygon()
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        cell_poly,
                        flip_h=fb.flip_h,
                        flip_v=fb.flip_v,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_floating_patch_fabric(doc, layer, fb.id, patch.patch_index)
                    _emit_polygon(
                        layer_id=layer.id,
                        layer_name=layer.name,
                        kind="modular_patch",
                        source_label="Modular",
                        fabric_id=fab_id,
                        pts=pts,
                        cut_mode="pieced_wof",
                        label=patch.fpp_display_label() if block.is_fpp else "",
                        block_name=block.name,
                    )

        elif isinstance(layer, BorderLayer):
            is_solid = layer.border_spec.fill_mode == "solid"
            b_cut_mode: StripCutMode = (
                layer.border_spec.strip_cut_mode if is_solid else "pieced_wof"
            )
            b_kind: CutPieceKind = "border_solid" if is_solid else "border_pieced"
            b_src = "Border" if is_solid else "Border Pieced"
            for piece in build_border_pieces(layer.border_spec, doc):
                _emit_polygon(
                    layer_id=layer.id,
                    layer_name=layer.name,
                    kind=b_kind,
                    source_label=b_src,
                    fabric_id=piece.fabric_id,
                    pts=piece.points,
                    cut_mode=b_cut_mode,
                    label=piece.fpp_label or piece.region_name,
                )

        elif isinstance(layer, FreeformLayer):
            for poly in layer.polygons:
                pts = poly.world_points()
                holes = tuple(tuple(h) for h in poly.world_holes() if len(h) >= 3)
                _emit_polygon(
                    layer_id=layer.id,
                    layer_name=layer.name,
                    kind="freeform_polygon",
                    source_label="Freeform",
                    fabric_id=poly.fabric_id,
                    pts=pts,
                    holes=holes,
                    cut_mode="pieced_wof",
                    label=poly.name,
                )
            for fb in layer.blocks:
                block = doc.blocks.get(fb.block_key)
                if block is None:
                    continue
                _record_block_size_warning(
                    block, fb.width_in * fb.scale, fb.height_in * fb.scale
                )
                cell_poly = fb.cell_polygon()
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        cell_poly,
                        flip_h=fb.flip_h,
                        flip_v=fb.flip_v,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_floating_patch_fabric(doc, layer, fb.id, patch.patch_index)
                    _emit_polygon(
                        layer_id=layer.id,
                        layer_name=layer.name,
                        kind="freeform_block",
                        source_label="Freeform",
                        fabric_id=fab_id,
                        pts=pts,
                        cut_mode="pieced_wof",
                        label=patch.fpp_display_label() if block.is_fpp else "",
                        block_name=block.name,
                    )

        elif isinstance(layer, FPPLayer):
            for section in layer.sections:
                for piece, pts in world_fpp_piece_polygons(section):
                    _emit_polygon(
                        layer_id=layer.id,
                        layer_name=layer.name,
                        kind="fpp_piece",
                        source_label="FPP",
                        fabric_id=piece.fabric_id,
                        pts=pts,
                        cut_mode="pieced_wof",
                        label=f"{section.label}{piece.piece_number}",
                    )

        elif isinstance(layer, BackgroundLayer):
            if layer.yardage_mode == "whole_piece":
                b = layer.effective_bounds_in(doc.width_in, doc.height_in)
                pts = [
                    (b.x, b.y),
                    (b.x + b.width, b.y),
                    (b.x + b.width, b.y + b.height),
                    (b.x, b.y + b.height),
                ]
                _emit_polygon(
                    layer_id=layer.id,
                    layer_name=layer.name,
                    kind="background",
                    source_label="Background",
                    fabric_id=layer.fabric_id,
                    pts=pts,
                    cut_mode="pieced_wof",
                    label=layer.name,
                )

    return CollectedQuiltPieces(
        pieces=pieces,
        size_warnings=size_warnings,
        on_point_layers=on_point_layers,
    )
