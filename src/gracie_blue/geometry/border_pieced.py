"""Pieced border unit fitting, rotation, symmetry, and corner-turn geometry."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from gracie_blue.geometry.grid import (
    clip_polygon_to_convex,
    map_patch_to_cell,
    transform_normalized_polygon,
)
from gracie_blue.models import (
    BORDER_CORNERS,
    BorderSpec,
    Point,
    QuiltDocument,
)


@dataclass(frozen=True)
class BorderPiece:
    """A single renderable polygon piece belonging to a BorderLayer."""

    region_kind: Literal["edge", "cornerstone"]
    region_name: str  # "top" | "right" | "bottom" | "left" | "top_left" | ...
    points: list[Point]
    fabric_id: str | None
    color_slot: int | None = None
    unit_index: int | None = None
    fpp_label: str = ""


@dataclass(frozen=True)
class PiecedEdgeFit:
    """Whole-unit fit metrics for one edge of a pieced BorderSpec."""

    edge: str
    span_in: float
    whole_units: int
    nearest_units: int
    remainder_in: float
    stretched_unit_len_in: float
    is_exact: bool


@dataclass(frozen=True)
class PiecedBorderFitAnalysis:
    """Whole-unit fit analysis and spacer math across all active edges of a BorderSpec."""

    unit_length_in: float
    edges: dict[str, PiecedEdgeFit]
    all_exact: bool
    spacer_lr_in: float
    spacer_tb_in: float
    outward_spacer_lr_in: float
    outward_spacer_tb_in: float
    suggested_unit_length_in: float
    status_message: str


def solid_edge_polygons(spec: BorderSpec) -> dict[str, list[Point]]:
    """Return non-overlapping solid/strip polygons for each active border edge."""
    ib = spec.inner_bounds_in
    w = spec.widths_in
    ix0, iy0 = ib.x, ib.y
    ix1, iy1 = ib.x + ib.width, ib.y + ib.height
    ox0, oy0 = ix0 - w.left, iy0 - w.top
    ox1, oy1 = ix1 + w.right, iy1 + w.bottom

    polys: dict[str, list[Point]] = {}
    if spec.corner_style == "butt":
        orient = spec.strip_orientation
        if orient == "sides_full":
            if w.top > 0:
                polys["top"] = [(ix0, oy0), (ix1, oy0), (ix1, iy0), (ix0, iy0)]
            if w.bottom > 0:
                polys["bottom"] = [(ix0, iy1), (ix1, iy1), (ix1, oy1), (ix0, oy1)]
            if w.left > 0:
                polys["left"] = [(ox0, oy0), (ix0, oy0), (ix0, oy1), (ox0, oy1)]
            if w.right > 0:
                polys["right"] = [(ix1, oy0), (ox1, oy0), (ox1, oy1), (ix1, oy1)]
        elif orient == "pinwheel_cw":
            if w.top > 0:
                polys["top"] = [(ox0, oy0), (ix1, oy0), (ix1, iy0), (ox0, iy0)]
            if w.right > 0:
                polys["right"] = [(ix1, oy0), (ox1, oy0), (ox1, iy1), (ix1, iy1)]
            if w.bottom > 0:
                polys["bottom"] = [(ix0, iy1), (ox1, iy1), (ox1, oy1), (ix0, oy1)]
            if w.left > 0:
                polys["left"] = [(ox0, iy0), (ix0, iy0), (ix0, oy1), (ox0, oy1)]
        elif orient == "pinwheel_ccw":
            if w.top > 0:
                polys["top"] = [(ix0, oy0), (ox1, oy0), (ox1, iy0), (ix0, iy0)]
            if w.left > 0:
                polys["left"] = [(ox0, oy0), (ix0, oy0), (ix0, iy1), (ox0, iy1)]
            if w.bottom > 0:
                polys["bottom"] = [(ox0, iy1), (ix1, iy1), (ix1, oy1), (ox0, oy1)]
            if w.right > 0:
                polys["right"] = [(ix1, iy0), (ox1, iy0), (ox1, oy1), (ix1, oy1)]
        else:  # "top_bottom_full"
            if w.top > 0:
                polys["top"] = [(ox0, oy0), (ox1, oy0), (ox1, iy0), (ox0, iy0)]
            if w.bottom > 0:
                polys["bottom"] = [(ox0, iy1), (ox1, iy1), (ox1, oy1), (ox0, oy1)]
            if w.left > 0:
                polys["left"] = [(ox0, iy0), (ix0, iy0), (ix0, iy1), (ox0, iy1)]
            if w.right > 0:
                polys["right"] = [(ix1, iy0), (ox1, iy0), (ox1, iy1), (ix1, iy1)]
    elif spec.corner_style == "mitered":
        if w.top > 0:
            polys["top"] = [(ox0, oy0), (ox1, oy0), (ix1, iy0), (ix0, iy0)]
        if w.right > 0:
            polys["right"] = [(ix1, iy0), (ox1, oy0), (ox1, oy1), (ix1, iy1)]
        if w.bottom > 0:
            polys["bottom"] = [(ix0, iy1), (ix1, iy1), (ox1, oy1), (ox0, oy1)]
        if w.left > 0:
            polys["left"] = [(ox0, oy0), (ix0, iy0), (ix0, iy1), (ox0, oy1)]
    elif spec.corner_style == "cornerstone":
        if w.top > 0:
            polys["top"] = [(ix0, oy0), (ix1, oy0), (ix1, iy0), (ix0, iy0)]
        if w.right > 0:
            polys["right"] = [(ix1, iy0), (ox1, iy0), (ox1, iy1), (ix1, iy1)]
        if w.bottom > 0:
            polys["bottom"] = [(ix0, iy1), (ix1, iy1), (ix1, oy1), (ix0, oy1)]
        if w.left > 0:
            polys["left"] = [(ox0, iy0), (ix0, iy0), (ix0, iy1), (ox0, iy1)]
    return polys


def cornerstone_polygons(spec: BorderSpec) -> dict[str, list[Point]]:
    """Return corner square polygons when corner_style == 'cornerstone'."""
    if spec.corner_style != "cornerstone":
        return {}
    ib = spec.inner_bounds_in
    w = spec.widths_in
    ix0, iy0 = ib.x, ib.y
    ix1, iy1 = ib.x + ib.width, ib.y + ib.height
    ox0, oy0 = ix0 - w.left, iy0 - w.top
    ox1, oy1 = ix1 + w.right, iy1 + w.bottom

    corners: dict[str, list[Point]] = {}
    if w.top > 0 and w.left > 0:
        corners["top_left"] = [(ox0, oy0), (ix0, oy0), (ix0, iy0), (ox0, iy0)]
    if w.top > 0 and w.right > 0:
        corners["top_right"] = [(ix1, oy0), (ox1, oy0), (ox1, iy0), (ix1, iy0)]
    if w.bottom > 0 and w.right > 0:
        corners["bottom_right"] = [(ix1, iy1), (ox1, iy1), (ox1, oy1), (ix1, oy1)]
    if w.bottom > 0 and w.left > 0:
        corners["bottom_left"] = [(ox0, iy1), (ix0, iy1), (ix0, oy1), (ox0, oy1)]
    return corners


def _edge_span(edge: str, poly: list[Point]) -> float:
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (max(xs) - min(xs)) if edge in ("top", "bottom") else (max(ys) - min(ys))


def analyze_pieced_border_fit(spec: BorderSpec) -> PiecedBorderFitAnalysis:
    """Inspect whether pieced units divide each active border edge evenly and compute spacers."""
    unit_len = max(0.25, spec.pieced_unit_length_in)
    edge_polys = solid_edge_polygons(spec)
    edges: dict[str, PiecedEdgeFit] = {}

    for edge, poly in edge_polys.items():
        span = _edge_span(edge, poly)
        if span <= 1e-6:
            continue
        whole_units = max(1, int(math.floor((span + 1e-6) / unit_len)))
        nearest_units = max(1, round(span / unit_len))
        remainder = max(0.0, span - whole_units * unit_len)
        stretched = span / nearest_units
        is_exact = abs(span - nearest_units * unit_len) <= 0.02
        edges[edge] = PiecedEdgeFit(
            edge=edge,
            span_in=span,
            whole_units=whole_units,
            nearest_units=nearest_units,
            remainder_in=remainder,
            stretched_unit_len_in=stretched,
            is_exact=is_exact,
        )

    h_spans = [edges[e].span_in for e in ("top", "bottom") if e in edges]
    v_spans = [edges[e].span_in for e in ("left", "right") if e in edges]
    h_rem = max((edges[e].remainder_in for e in ("top", "bottom") if e in edges), default=0.0)
    v_rem = max((edges[e].remainder_in for e in ("left", "right") if e in edges), default=0.0)
    spacer_lr = round(h_rem * 0.5, 4) if h_rem > 0.02 else 0.0
    spacer_tb = round(v_rem * 0.5, 4) if v_rem > 0.02 else 0.0

    def _outward_rem(spans: list[float]) -> float:
        if not spans:
            return 0.0
        sp = max(spans)
        if abs(sp - round(sp / unit_len) * unit_len) <= 0.02:
            return 0.0
        ceil_units = max(1, int(math.ceil((sp - 1e-6) / unit_len)))
        return max(0.0, ceil_units * unit_len - sp)

    out_lr = round(_outward_rem(h_spans) * 0.5, 4)
    out_tb = round(_outward_rem(v_spans) * 0.5, 4)

    all_exact = bool(edges) and all(fit.is_exact for fit in edges.values())

    # Suggest nearest unit length cleanly dividing both axes if possible
    best_unit = unit_len
    ref_h = max(h_spans, default=0.0)
    ref_v = max(v_spans, default=0.0)
    if ref_h > 0 or ref_v > 0:
        best_score = float("inf")
        base_h = max(1, round(ref_h / unit_len)) if ref_h > 0 else 1
        for nh in range(max(1, base_h - 4), base_h + 5):
            cand = (ref_h / nh) if ref_h > 0 else unit_len
            if cand < 0.5 or cand > 24.0:
                continue
            cand_q = round(cand * 8.0) / 8.0
            err_h = abs(ref_h - round(ref_h / cand_q) * cand_q) if ref_h > 0 else 0.0
            err_v = abs(ref_v - round(ref_v / cand_q) * cand_q) if ref_v > 0 else 0.0
            score = (err_h + err_v) * 10.0 + abs(cand_q - unit_len)
            if score < best_score:
                best_score = score
                best_unit = cand_q

    if not edges:
        status = "No active border edges"
    elif all_exact:
        h_n = edges.get("top", edges.get("bottom"))
        v_n = edges.get("left", edges.get("right"))
        h_cnt = h_n.nearest_units if h_n else 0
        v_cnt = v_n.nearest_units if v_n else 0
        status = f'Exact fit: {h_cnt} × {v_cnt} units ({unit_len:.2f}" each)'
    else:
        parts: list[str] = []
        if h_spans:
            hf = edges.get("top") or edges["bottom"]
            if hf.is_exact:
                parts.append("Top/Bottom exact")
            else:
                frac = hf.remainder_in / unit_len
                parts.append(f'Top/Bottom off by {hf.remainder_in:.2f}" ({frac:.2f} unit)')
        if v_spans:
            vf = edges.get("left") or edges["right"]
            if vf.is_exact:
                parts.append("Sides exact")
            else:
                frac = vf.remainder_in / unit_len
                parts.append(f'Sides off by {vf.remainder_in:.2f}" ({frac:.2f} unit)')
        spacer_parts: list[str] = []
        if spacer_lr > 0:
            spacer_parts.append(f'{spacer_lr:.2f}" L/R')
        if spacer_tb > 0:
            spacer_parts.append(f'{spacer_tb:.2f}" T/B')
        spacer_txt = f" — spacer: {', '.join(spacer_parts)}" if spacer_parts else ""
        status = " · ".join(parts) + spacer_txt

    return PiecedBorderFitAnalysis(
        unit_length_in=unit_len,
        edges=edges,
        all_exact=all_exact,
        spacer_lr_in=spacer_lr,
        spacer_tb_in=spacer_tb,
        outward_spacer_lr_in=out_lr,
        outward_spacer_tb_in=out_tb,
        suggested_unit_length_in=best_unit,
        status_message=status,
    )


def _edge_travel_index(
    edge: str,
    unit_index: int,
    unit_count: int,
    quilt_symmetry: str,
) -> int:
    if quilt_symmetry == "rotational" and edge in ("bottom", "left"):
        return (unit_count - 1) - unit_index
    return unit_index


def transform_pieced_unit_points(
    points: list[Point],
    *,
    edge: str,
    unit_index: int,
    unit_count: int,
    spec: BorderSpec,
) -> list[Point]:
    """Apply base/alternate rotation, edge symmetry, quilt symmetry, and unit override."""
    edge_pos = _edge_travel_index(edge, unit_index, unit_count, spec.pieced_quilt_symmetry)
    if spec.pieced_edge_symmetry != "none":
        alt_pos = min(edge_pos, (unit_count - 1) - edge_pos)
    else:
        alt_pos = edge_pos
    is_center = (
        spec.pieced_edge_symmetry != "none"
        and unit_count % 2 == 1
        and edge_pos == unit_count // 2
    )

    local_rot = (
        spec.pieced_base_rotation_deg
        if is_center
        else (
            spec.pieced_base_rotation_deg
            + (spec.pieced_alternate_rotation_deg if (alt_pos % 2 == 1) else 0)
        )
        % 360
    )
    pts = transform_normalized_polygon(points, rotation_deg=local_rot)

    # Edge mirror along the travel axis (top-edge canonical coordinates)
    if not is_center:
        if spec.pieced_edge_symmetry == "mirror_inward" and edge_pos >= (unit_count + 1) // 2:
            pts = [(1.0 - x, y) for x, y in pts]
        elif spec.pieced_edge_symmetry == "mirror_outward" and edge_pos < unit_count // 2:
            pts = [(1.0 - x, y) for x, y in pts]

    # Around-quilt orientation
    if spec.pieced_quilt_symmetry == "rotational":
        edge_rot = {"top": 0, "right": 90, "bottom": 180, "left": 270}[edge]
        pts = transform_normalized_polygon(pts, rotation_deg=edge_rot)
    else:  # "mirror"
        if edge == "bottom":
            pts = [(x, 1.0 - y) for x, y in pts]
        elif edge == "right":
            pts = [(1.0 - y, x) for x, y in pts]
        elif edge == "left":
            pts = [(y, x) for x, y in pts]

    # Per-unit click-to-rotate override
    override_deg = spec.pieced_unit_overrides.get(edge, {}).get(unit_index, 0)
    if override_deg:
        pts = transform_normalized_polygon(pts, rotation_deg=override_deg)

    return pts


def build_pieced_edge_pieces(
    spec: BorderSpec,
    edge: str,
    clip_poly: list[Point],
    doc: QuiltDocument | None,
) -> list[BorderPiece]:
    """Subdivide a border edge into repeating pieced units with rotation, symmetry & spacers."""
    xs = [p[0] for p in clip_poly]
    ys = [p[1] for p in clip_poly]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)

    is_horizontal = edge in ("top", "bottom")
    span = (x1 - x0) if is_horizontal else (y1 - y0)
    if span <= 1e-6:
        return []

    unit_len = max(0.25, spec.pieced_unit_length_in)
    if spec.pieced_lock_unit_size:
        if span >= unit_len - 1e-6:
            count = max(1, int(math.floor((span + 1e-6) / unit_len)))
            step = unit_len
            remainder = max(0.0, span - count * step)
            offset = remainder * 0.5
        else:
            count = 1
            step = span
            offset = 0.0
    else:
        count = max(1, round(span / unit_len))
        step = span / count
        offset = 0.0

    pieced_block = (
        doc.blocks.get(spec.pieced_block_key)
        if (doc is not None and spec.pieced_block_key is not None)
        else None
    )
    center_block = (
        doc.blocks.get(spec.pieced_center_block_key)
        if (doc is not None and spec.pieced_center_block_key is not None)
        else None
    )
    fallback_fab = spec.edge_fabrics.get(edge)
    slot1_fab = spec.pieced_slot_fabrics.get(1, fallback_fab)
    slot2_fab = spec.pieced_slot_fabrics.get(2, fallback_fab)

    pieces: list[BorderPiece] = []

    def _emit_spacer(s_start: float, s_end: float) -> None:
        if s_end - s_start <= 1e-4:
            return
        if is_horizontal:
            rect = [(x0 + s_start, y0), (x0 + s_end, y0), (x0 + s_end, y1), (x0 + s_start, y1)]
        else:
            rect = [(x0, y0 + s_start), (x1, y0 + s_start), (x1, y0 + s_end), (x0, y0 + s_end)]
        clipped = (
            clip_polygon_to_convex(rect, clip_poly) if spec.corner_style == "mitered" else rect
        )
        if len(clipped) >= 3:
            pieces.append(
                BorderPiece(
                    region_kind="edge",
                    region_name=edge,
                    points=clipped,
                    fabric_id=fallback_fab,
                    color_slot=None,
                    unit_index=None,
                )
            )

    if offset > 1e-4:
        _emit_spacer(0.0, offset)

    for i in range(count):
        u0 = offset + i * step
        u1 = offset + (i + 1) * step
        if is_horizontal:
            unit_rect = [(x0 + u0, y0), (x0 + u1, y0), (x0 + u1, y1), (x0 + u0, y1)]
        else:
            unit_rect = [(x0, y0 + u0), (x1, y0 + u0), (x1, y0 + u1), (x0, y0 + u1)]

        edge_pos = _edge_travel_index(edge, i, count, spec.pieced_quilt_symmetry)
        alt_pos = (
            min(edge_pos, (count - 1) - edge_pos)
            if spec.pieced_edge_symmetry != "none"
            else edge_pos
        )
        is_center = (
            spec.pieced_edge_symmetry != "none" and count % 2 == 1 and edge_pos == count // 2
        )
        unit_block = center_block if (is_center and center_block is not None) else pieced_block

        if unit_block is not None:
            for patch in unit_block.patches:
                transformed = transform_pieced_unit_points(
                    patch.points,
                    edge=edge,
                    unit_index=i,
                    unit_count=count,
                    spec=spec,
                )
                mapped = map_patch_to_cell(transformed, unit_rect, rotation_deg=0)
                clipped = (
                    clip_polygon_to_convex(mapped, clip_poly)
                    if spec.corner_style == "mitered"
                    else mapped
                )
                if len(clipped) >= 3:
                    fab = spec.pieced_slot_fabrics.get(patch.color_slot, fallback_fab)
                    pieces.append(
                        BorderPiece(
                            region_kind="edge",
                            region_name=edge,
                            points=clipped,
                            fabric_id=fab,
                            color_slot=patch.color_slot,
                            unit_index=i,
                            fpp_label=patch.fpp_display_label(),
                        )
                    )
        else:
            # Classic Piano Keys / alternating strip units
            clipped = (
                clip_polygon_to_convex(unit_rect, clip_poly)
                if spec.corner_style == "mitered"
                else unit_rect
            )
            if len(clipped) >= 3:
                slot = 1 if alt_pos % 2 == 0 else 2
                fab = slot1_fab if slot == 1 else slot2_fab
                pieces.append(
                    BorderPiece(
                        region_kind="edge",
                        region_name=edge,
                        points=clipped,
                        fabric_id=fab,
                        color_slot=slot,
                        unit_index=i,
                    )
                )

    if offset > 1e-4:
        _emit_spacer(offset + count * step, span)

    return pieces


def build_corner_pieces(
    spec: BorderSpec,
    corner_polys: dict[str, list[Point]],
    doc: QuiltDocument | None,
) -> list[BorderPiece]:
    """Generate cornerstone, continuous corner-turn, or dedicated corner unit pieces."""
    pieces: list[BorderPiece] = []
    if not corner_polys:
        return pieces

    is_pieced = spec.fill_mode == "pieced"
    mode = spec.pieced_corner_mode if is_pieced else "cornerstone"

    if doc is None:
        corner_block = None
    elif mode == "continuous":
        corner_block = (
            doc.blocks.get(spec.pieced_block_key) if spec.pieced_block_key is not None else None
        )
    elif mode == "dedicated_corner":
        corner_block = (
            doc.blocks.get(spec.cornerstone_block_key)
            if spec.cornerstone_block_key is not None
            else None
        ) or (doc.blocks.get(spec.pieced_block_key) if spec.pieced_block_key is not None else None)
    else:
        corner_block = (
            doc.blocks.get(spec.cornerstone_block_key)
            if spec.cornerstone_block_key is not None
            else None
        )

    corner_rots = {"top_left": 0, "top_right": 90, "bottom_right": 180, "bottom_left": 270}
    default_fab = spec.pieced_slot_fabrics.get(1) or next(iter(spec.edge_fabrics.values()), None)

    for corner in BORDER_CORNERS:
        poly = corner_polys.get(corner)
        if poly is None:
            continue
        fallback_corner = spec.cornerstone_fabrics.get(corner)
        if fallback_corner is None and mode in ("continuous", "dedicated_corner"):
            fallback_corner = default_fab

        if corner_block is not None:
            for patch in corner_block.patches:
                pts = list(patch.points)
                if mode in ("continuous", "dedicated_corner"):
                    if mode == "continuous" and spec.pieced_base_rotation_deg:
                        pts = transform_normalized_polygon(
                            pts, rotation_deg=spec.pieced_base_rotation_deg
                        )
                    if spec.pieced_quilt_symmetry == "rotational":
                        pts = transform_normalized_polygon(pts, rotation_deg=corner_rots[corner])
                    else:
                        if corner == "top_right":
                            pts = [(1.0 - x, y) for x, y in pts]
                        elif corner == "bottom_right":
                            pts = [(1.0 - x, 1.0 - y) for x, y in pts]
                        elif corner == "bottom_left":
                            pts = [(x, 1.0 - y) for x, y in pts]
                mapped = map_patch_to_cell(pts, poly)
                fab = spec.pieced_slot_fabrics.get(patch.color_slot, fallback_corner)
                pieces.append(
                    BorderPiece(
                        region_kind="cornerstone",
                        region_name=corner,
                        points=mapped,
                        fabric_id=fab,
                        color_slot=patch.color_slot,
                        fpp_label=patch.fpp_display_label(),
                    )
                )
        else:
            pieces.append(
                BorderPiece(
                    region_kind="cornerstone",
                    region_name=corner,
                    points=poly,
                    fabric_id=fallback_corner,
                )
            )

    return pieces
