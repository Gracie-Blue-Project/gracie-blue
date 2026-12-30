from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from gracie_blue.geometry.block_builder import polygon_signed_area
from gracie_blue.geometry.borders import build_border_pieces
from gracie_blue.geometry.fpp import world_fpp_piece_polygons
from gracie_blue.geometry.grid import (
    StripGrid,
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


def _is_axis_or_rot_rectangle(points: list[Point], area: float) -> bool:
    if len(points) != 4:
        return False
    short_s, long_s = min_bounding_box_dimensions(points)
    return short_s > 1e-6 and long_s > 1e-6 and abs((short_s * long_s) - area) <= max(
        1e-4, area * 1e-3
    )


def polygon_outward_offset_bbox(
    points: list[Point],
    seam_allowance_in: float,
    *,
    cache: dict[tuple[tuple[tuple[float, float], ...], float], tuple[float, float]] | None = None,
) -> tuple[float, float]:
    """Return exact (short_cut, long_cut) min-area bounding box after outward miter offset."""
    if len(points) < 3:
        return (0.0, 0.0)
    sa = max(0.0, float(seam_allowance_in))
    fin_short, fin_long = min_bounding_box_dimensions(points)
    if sa <= 1e-6:
        return (fin_short, fin_long)
    area = abs(polygon_signed_area(points))
    if _is_axis_or_rot_rectangle(points, area):
        return (fin_short + 2.0 * sa, fin_long + 2.0 * sa)

    ox = min(p[0] for p in points)
    oy = min(p[1] for p in points)
    key = (tuple((round(x - ox, 4), round(y - oy, 4)) for x, y in points), round(sa, 4))
    if cache is not None and key in cache:
        return cache[key]

    from shapely.geometry import Polygon as ShapelyPolygon
    from shapely.validation import make_valid

    poly = ShapelyPolygon([(x - ox, y - oy) for x, y in points])
    if not poly.is_valid:
        poly = make_valid(poly)
    buffered = poly.buffer(sa, join_style="mitre", mitre_limit=12.0)
    if hasattr(buffered, "geoms"):
        polys = [g for g in buffered.geoms if isinstance(g, ShapelyPolygon) and not g.is_empty]
        buffered = max(polys, key=lambda p: p.area) if polys else ShapelyPolygon()
    if buffered.is_empty or not isinstance(buffered, ShapelyPolygon):
        result = (fin_short + 2.0 * sa, fin_long + 2.0 * sa)
    else:
        coords = list(buffered.exterior.coords)
        if len(coords) > 1 and coords[0] == coords[-1]:
            coords = coords[:-1]
        result = min_bounding_box_dimensions([(float(x), float(y)) for x, y in coords])
    if cache is not None:
        cache[key] = result
    return result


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
    cut_short_in: float = 0.0
    cut_long_in: float = 0.0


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
    seam_allowance_in: float | None = None,
) -> CollectedQuiltPieces:
    """Collect every cut piece uniformly across Grid, Border, Freeform, FPP, and Background."""
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    eff_sa = (
        max(0.0, float(seam_allowance_in))
        if seam_allowance_in is not None
        else max(0.0, float(doc.seam_allowance_in))
    )
    offset_cache: dict[
        tuple[tuple[tuple[float, float], ...], float], tuple[float, float]
    ] = {}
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
        explicit_dims: tuple[float, float] | None = None,
    ) -> None:
        if len(pts) < 3:
            return
        outer_area = abs(polygon_signed_area(pts))
        if outer_area <= 1e-6:
            return
        hole_area = sum(abs(polygon_signed_area(list(h))) for h in holes if len(h) >= 3)
        net_area = max(1e-6, outer_area - hole_area) if hole_area > 0.0 else outer_area
        if explicit_dims is not None:
            short_fin, long_fin = explicit_dims
            cut_short, cut_long = short_fin + 2.0 * eff_sa, long_fin + 2.0 * eff_sa
        else:
            short_fin, long_fin = min_bounding_box_dimensions(pts)
            cut_short, cut_long = polygon_outward_offset_bbox(pts, eff_sa, cache=offset_cache)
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
                cut_short_in=cut_short,
                cut_long_in=cut_long,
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

    # Cache (patch_index, area, s_fin, l_fin, s_cut, l_cut, fpp_label) per shape key
    square_patch_metrics: dict[
        tuple[str, float, float, float, float],
        list[tuple[int, float, float, float, float, float, str]],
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
                if is_strip_grid and isinstance(geom, StripGrid):
                    strip_w, strip_l = geom.cell_dimensions_in(cell_key)
                    eff_w, eff_h = placement.effective_size_in(strip_w, strip_l)
                else:
                    eff_w, eff_h = placement.effective_size_in(cw_in, ch_in)
                _record_block_size_warning(
                    block,
                    eff_w,
                    eff_h,
                    rotation_deg=0.0 if has_custom_xf else placement.rotation_deg,
                )
                if is_fast_square and not has_custom_xf:
                    rot_key = (
                        float(placement.rotation_deg % 360)
                        if block.is_polygon_block
                        else (90.0 if (placement.rotation_deg % 180) == 90 else 0.0)
                    )
                    m_key = (placement.block_key, cw_in, ch_in, rot_key, eff_sa)
                    metrics = square_patch_metrics.get(m_key)
                    if metrics is None:
                        ref_rect: list[Point] = [
                            (0.0, 0.0),
                            (cw_in, 0.0),
                            (cw_in, ch_in),
                            (0.0, ch_in),
                        ]
                        metrics = []
                        for patch in block.patches:
                            pts = map_patch_to_cell(
                                patch.points,
                                ref_rect,
                                rotation_deg=int(round(rot_key)),
                                geometry_family=block.geometry_family,
                            )
                            if len(pts) < 3:
                                continue
                            area = abs(polygon_signed_area(pts))
                            if area <= 1e-6:
                                continue
                            s_fin, l_fin = min_bounding_box_dimensions(pts)
                            s_cut, l_cut = polygon_outward_offset_bbox(
                                pts, eff_sa, cache=offset_cache
                            )
                            lbl = patch.fpp_display_label() if block.is_fpp else ""
                            metrics.append(
                                (patch.patch_index, area, s_fin, l_fin, s_cut, l_cut, lbl)
                            )
                        square_patch_metrics[m_key] = metrics
                    for pidx, area, s_fin, l_fin, s_cut, l_cut, lbl in metrics:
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
                                cut_mode=strip_mode,
                                label=lbl,
                                block_name=block.name,
                                cut_short_in=s_cut,
                                cut_long_in=l_cut,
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
                explicit_strip_dims = (
                    geom.cell_dimensions_in(cell_key)
                    if (is_strip_grid and isinstance(geom, StripGrid) and not has_custom_xf)
                    else None
                )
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
                        explicit_dims=(
                            explicit_strip_dims if len(block.patches) == 1 else None
                        ),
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
