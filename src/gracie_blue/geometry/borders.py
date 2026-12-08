from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from gracie_blue.geometry.grid import (
    clip_polygon_to_convex,
    grid_bounds_in,
    map_patch_to_cell,
)
from gracie_blue.models import (
    BORDER_CORNERS,
    BORDER_EDGES,
    BorderEdgeShape,
    BorderFillMode,
    BorderLayer,
    BorderSpec,
    BorderWidths,
    CornerStyle,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Point,
    QuiltDocument,
    RectBounds,
)


@dataclass(frozen=True)
class BorderPiece:
    """A single renderable polygon piece belonging to a BorderLayer."""

    region_kind: Literal["edge", "cornerstone"]
    region_name: str  # "top" | "right" | "bottom" | "left" | "top_left" | ...
    points: list[Point]
    fabric_id: str | None
    color_slot: int | None = None


def _solid_edge_polygons(spec: BorderSpec) -> dict[str, list[Point]]:
    ib = spec.inner_bounds_in
    w = spec.widths_in
    ix0, iy0 = ib.x, ib.y
    ix1, iy1 = ib.x + ib.width, ib.y + ib.height
    ox0, oy0 = ix0 - w.left, iy0 - w.top
    ox1, oy1 = ix1 + w.right, iy1 + w.bottom

    polys: dict[str, list[Point]] = {}
    if spec.corner_style == "butt":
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


def _cornerstone_polygons(spec: BorderSpec) -> dict[str, list[Point]]:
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


def _pieced_edge_pieces(
    spec: BorderSpec,
    edge: str,
    clip_poly: list[Point],
    doc: QuiltDocument | None,
) -> list[BorderPiece]:
    """Subdivide a border edge into repeating pieced units (piano keys or repeating blocks)."""
    xs = [p[0] for p in clip_poly]
    ys = [p[1] for p in clip_poly]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)

    is_horizontal = edge in ("top", "bottom")
    span = (x1 - x0) if is_horizontal else (y1 - y0)
    if span <= 1e-6:
        return []

    unit_len = max(0.25, spec.pieced_unit_length_in)
    count = max(1, round(span / unit_len))
    step = span / count

    pieced_block = (
        doc.blocks.get(spec.pieced_block_key)
        if (doc is not None and spec.pieced_block_key is not None)
        else None
    )
    fallback_fab = spec.edge_fabrics.get(edge)
    slot1_fab = spec.pieced_slot_fabrics.get(1, fallback_fab)
    slot2_fab = spec.pieced_slot_fabrics.get(2, fallback_fab)

    edge_rotation = {"top": 0, "right": 90, "bottom": 180, "left": 270}[edge]
    pieces: list[BorderPiece] = []

    for i in range(count):
        if is_horizontal:
            ux0 = x0 + i * step
            ux1 = x0 + (i + 1) * step
            unit_rect = [(ux0, y0), (ux1, y0), (ux1, y1), (ux0, y1)]
        else:
            uy0 = y0 + i * step
            uy1 = y0 + (i + 1) * step
            unit_rect = [(x0, uy0), (x1, uy0), (x1, uy1), (x0, uy1)]

        if pieced_block is not None:
            for patch in pieced_block.patches:
                mapped = map_patch_to_cell(
                    patch.points,
                    unit_rect,
                    rotation_deg=edge_rotation,
                )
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
                slot = 1 if i % 2 == 0 else 2
                fab = slot1_fab if slot == 1 else slot2_fab
                pieces.append(
                    BorderPiece(
                        region_kind="edge",
                        region_name=edge,
                        points=clipped,
                        fabric_id=fab,
                        color_slot=slot,
                    )
                )
    return pieces


def build_border_pieces(
    spec: BorderSpec,
    doc: QuiltDocument | None = None,
) -> list[BorderPiece]:
    """Generate all renderable polygon pieces for a BorderSpec."""
    pieces: list[BorderPiece] = []

    # 1. Edge strips (solid or pieced)
    edge_polys = _solid_edge_polygons(spec)
    for edge in BORDER_EDGES:
        poly = edge_polys.get(edge)
        if poly is None:
            continue
        if spec.fill_mode == "pieced":
            pieces.extend(_pieced_edge_pieces(spec, edge, poly, doc))
        else:
            pieces.append(
                BorderPiece(
                    region_kind="edge",
                    region_name=edge,
                    points=poly,
                    fabric_id=spec.edge_fabrics.get(edge),
                )
            )

    # 2. Cornerstones (solid or block-filled)
    corner_polys = _cornerstone_polygons(spec)
    corner_block = (
        doc.blocks.get(spec.cornerstone_block_key)
        if (doc is not None and spec.cornerstone_block_key is not None)
        else None
    )
    for corner in BORDER_CORNERS:
        poly = corner_polys.get(corner)
        if poly is None:
            continue
        if corner_block is not None:
            fallback_corner = spec.cornerstone_fabrics.get(corner)
            for patch in corner_block.patches:
                mapped = map_patch_to_cell(patch.points, poly)
                fab = spec.pieced_slot_fabrics.get(patch.color_slot, fallback_corner)
                pieces.append(
                    BorderPiece(
                        region_kind="cornerstone",
                        region_name=corner,
                        points=mapped,
                        fabric_id=fab,
                        color_slot=patch.color_slot,
                    )
                )
        else:
            pieces.append(
                BorderPiece(
                    region_kind="cornerstone",
                    region_name=corner,
                    points=poly,
                    fabric_id=spec.cornerstone_fabrics.get(corner),
                )
            )

    return pieces


def document_content_bounds_in(doc: QuiltDocument) -> RectBounds:
    """Return the bounding rectangle enclosing all GridLayer and BorderLayer geometries."""
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)
    bounds_list: list[RectBounds] = []
    for layer in doc.layers:
        if isinstance(layer, GridLayer):
            bounds_list.append(grid_bounds_in(layer.grid_spec, canvas_bounds=canvas_bounds))
        elif isinstance(layer, BorderLayer):
            bounds_list.append(layer.border_spec.outer_bounds_in())

    if not bounds_list:
        return RectBounds(x=0.0, y=0.0, width=doc.width_in, height=doc.height_in)

    min_x = min(b.x for b in bounds_list)
    min_y = min(b.y for b in bounds_list)
    max_x = max(b.x + b.width for b in bounds_list)
    max_y = max(b.y + b.height for b in bounds_list)
    return RectBounds(x=min_x, y=min_y, width=max_x - min_x, height=max_y - min_y)


def shift_document_layers(doc: QuiltDocument, dx_in: float, dy_in: float) -> None:
    """Translate all Grid, Border, Freeform, and FPP layers by (dx_in, dy_in)."""
    if abs(dx_in) <= 1e-9 and abs(dy_in) <= 1e-9:
        return
    for layer in doc.layers:
        if isinstance(layer, GridLayer):
            layer.grid_spec.origin_x_in += dx_in
            layer.grid_spec.origin_y_in += dy_in
            for fb in layer.modular_blocks:
                fb.x_in += dx_in
                fb.y_in += dy_in
        elif isinstance(layer, BorderLayer):
            layer.border_spec.inner_bounds_in.x += dx_in
            layer.border_spec.inner_bounds_in.y += dy_in
        elif isinstance(layer, FPPLayer):
            for sec in layer.sections:
                sec.x_in += dx_in
                sec.y_in += dy_in
        elif isinstance(layer, FreeformLayer):
            for poly in layer.polygons:
                poly.x_in += dx_in
                poly.y_in += dy_in
            for fb in layer.blocks:
                fb.x_in += dx_in
                fb.y_in += dy_in


def sync_document_layout(doc: QuiltDocument) -> RectBounds:
    """Keep all fit_to_canvas borders and grid layers aligned to the quilt canvas size.

    Constrained borders stack inward from the quilt's max dimensions (width_in x height_in),
    outermost to innermost, and every constrained grid layer fills the resulting inner quilt body.
    Unconstrained layers (fit_to_canvas=False) are left untouched.
    """
    current_body = RectBounds(x=0.0, y=0.0, width=doc.width_in, height=doc.height_in)

    # Walk constrained borders from outermost (top of layer stack) inward
    for layer in reversed(doc.layers):
        if not isinstance(layer, BorderLayer) or not layer.border_spec.fit_to_canvas:
            continue
        w = layer.border_spec.widths_in
        inner_w = max(1.0, current_body.width - w.left - w.right)
        inner_h = max(1.0, current_body.height - w.top - w.bottom)
        inner = RectBounds(
            x=current_body.x + w.left,
            y=current_body.y + w.top,
            width=inner_w,
            height=inner_h,
        )
        layer.border_spec.inner_bounds_in = inner
        current_body = inner

    # Reflow every constrained grid layer to fill the inner quilt body edge-to-edge
    for layer in doc.layers:
        if not isinstance(layer, GridLayer) or not layer.grid_spec.fit_to_canvas:
            continue
        spec = layer.grid_spec
        spec.origin_x_in = current_body.x
        spec.origin_y_in = current_body.y
        if spec.grid_type == "square":
            s = max(0.0, spec.sashing_width_in)
            v_gaps = (spec.cols + 1) if spec.sashing_outer_edges else max(0, spec.cols - 1)
            h_gaps = (spec.rows + 1) if spec.sashing_outer_edges else max(0, spec.rows - 1)
            avail_w = max(0.25 * spec.cols, current_body.width - v_gaps * s)
            avail_h = max(0.25 * spec.rows, current_body.height - h_gaps * s)
            spec.cell_width_in = max(0.25, avail_w / spec.cols)
            spec.cell_height_in = max(0.25, avail_h / spec.rows)
            spec.clip_width_in = None
            spec.clip_height_in = None
        else:
            spec.clip_width_in = current_body.width
            spec.clip_height_in = current_body.height

    return current_body


def add_stacked_border_layer(
    doc: QuiltDocument,
    *,
    layer_id: str,
    name: str,
    widths_in: BorderWidths,
    corner_style: CornerStyle = "butt",
    fill_mode: BorderFillMode = "solid",
    edge_fabrics: dict[str, str] | None = None,
    cornerstone_fabrics: dict[str, str] | None = None,
    pieced_block_key: str | None = None,
    pieced_unit_length_in: float = 4.0,
    pieced_slot_fabrics: dict[int, str] | None = None,
    cornerstone_block_key: str | None = None,
    auto_expand_canvas: bool = True,
    fit_to_canvas: bool = True,
    edge_shape: BorderEdgeShape = "straight",
    edge_repeat_in: float = 6.0,
    edge_depth_in: float = 1.5,
) -> BorderLayer:
    """Create and stack a BorderLayer wrapping the quilt body (inside or expanding canvas)."""
    if not auto_expand_canvas:
        spec = BorderSpec(
            inner_bounds_in=RectBounds(x=0.0, y=0.0, width=doc.width_in, height=doc.height_in),
            widths_in=widths_in,
            corner_style=corner_style,
            fill_mode=fill_mode,
            edge_fabrics=dict(edge_fabrics) if edge_fabrics else {},
            cornerstone_fabrics=dict(cornerstone_fabrics) if cornerstone_fabrics else {},
            pieced_block_key=pieced_block_key,
            pieced_unit_length_in=pieced_unit_length_in,
            pieced_slot_fabrics=dict(pieced_slot_fabrics) if pieced_slot_fabrics else {},
            cornerstone_block_key=cornerstone_block_key,
            fit_to_canvas=fit_to_canvas,
            edge_shape=edge_shape,
            edge_repeat_in=edge_repeat_in,
            edge_depth_in=edge_depth_in,
        )
        border_layer = BorderLayer(id=layer_id, name=name, border_spec=spec)
        doc.add_layer(border_layer)
        sync_document_layout(doc)
        return border_layer

    inner = document_content_bounds_in(doc)
    # Lock in current canvas fill bounds for non-square grids before expanding for border
    for existing_layer in doc.layers:
        if (
            isinstance(existing_layer, GridLayer)
            and existing_layer.grid_spec.grid_type != "square"
            and (
                existing_layer.grid_spec.clip_width_in is None
                or existing_layer.grid_spec.clip_height_in is None
            )
        ):
            existing_layer.grid_spec.clip_width_in = doc.width_in
            existing_layer.grid_spec.clip_height_in = doc.height_in
    # Shift existing layers right/down so the new outer border starts cleanly at (0, 0)
    shift_x = max(0.0, widths_in.left - inner.x)
    shift_y = max(0.0, widths_in.top - inner.y)
    shift_document_layers(doc, shift_x, shift_y)
    inner = RectBounds(
        x=inner.x + shift_x,
        y=inner.y + shift_y,
        width=inner.width,
        height=inner.height,
    )

    spec = BorderSpec(
        inner_bounds_in=inner,
        widths_in=widths_in,
        corner_style=corner_style,
        fill_mode=fill_mode,
        edge_fabrics=dict(edge_fabrics) if edge_fabrics else {},
        cornerstone_fabrics=dict(cornerstone_fabrics) if cornerstone_fabrics else {},
        pieced_block_key=pieced_block_key,
        pieced_unit_length_in=pieced_unit_length_in,
        pieced_slot_fabrics=dict(pieced_slot_fabrics) if pieced_slot_fabrics else {},
        cornerstone_block_key=cornerstone_block_key,
        fit_to_canvas=fit_to_canvas,
        edge_shape=edge_shape,
        edge_repeat_in=edge_repeat_in,
        edge_depth_in=edge_depth_in,
    )
    border_layer = BorderLayer(id=layer_id, name=name, border_spec=spec)
    doc.add_layer(border_layer)

    outer = spec.outer_bounds_in()
    doc.width_in = max(doc.width_in, outer.x + outer.width)
    doc.height_in = max(doc.height_in, outer.y + outer.height)
    return border_layer


@dataclass(frozen=True)
class ShapedBorderInfo:
    """Resolved geometric summary for a shaped outer border silhouette."""

    edge_shape: BorderEdgeShape
    depth_in: float
    corner_inset_in: float
    horiz_count: int
    vert_count: int
    horiz_repeat_in: float
    vert_repeat_in: float
    perimeter_in: float
    needs_bias_binding: bool


def outer_silhouette_perimeter_in(points: list[Point]) -> float:
    """Return total closed perimeter length in inches for a silhouette polygon."""
    if len(points) < 2:
        return 0.0
    total = 0.0
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        total += math.hypot(x1 - x0, y1 - y0)
    return total


def _circular_corner_scallop(
    corner_x: float,
    corner_y: float,
    sx: float,
    sy: float,
    d: float,
    c: float,
    steps: int = 12,
    *,
    reverse: bool = False,
) -> list[Point]:
    """Build a true round circular-arc corner scallop inside the corner quadrant.

    ``(sx, sy)`` is the inward sign pair: (+1,+1) for top-left, (-1,+1) for top-right,
    (-1,-1) for bottom-right, (+1,-1) for bottom-left.
    """
    m = max(0.08 * c, min(d * 0.42, 0.35 * c))
    denom = 2.0 * (d + c - 2.0 * m)
    u = (d * d + c * c - 2.0 * m * m) / denom if abs(denom) > 1e-6 else (c + d) * 0.5
    cx = corner_x + sx * u
    cy = corner_y + sy * u
    p_a = (corner_x + sx * d, corner_y + sy * c)
    p_b = (corner_x + sx * c, corner_y + sy * d)
    p_mid = (corner_x + sx * m, corner_y + sy * m)
    r = math.hypot(p_a[0] - cx, p_a[1] - cy)

    a0 = math.atan2(p_a[1] - cy, p_a[0] - cx)
    a1 = math.atan2(p_b[1] - cy, p_b[0] - cx)
    am = math.atan2(p_mid[1] - cy, p_mid[0] - cx)

    def _norm_pos(angle: float) -> float:
        return angle % (2.0 * math.pi)

    cw_span = _norm_pos(a1 - a0)
    cw_mid = _norm_pos(am - a0)
    sweep = cw_span if cw_mid <= cw_span else (cw_span - 2.0 * math.pi)

    pts = [
        (
            cx + r * math.cos(a0 + sweep * (k / float(steps))),
            cy + r * math.sin(a0 + sweep * (k / float(steps))),
        )
        for k in range(steps + 1)
    ]
    if reverse:
        pts.reverse()
    return pts


def _append_unique(out: list[Point], pts: list[Point]) -> None:
    for pt in pts:
        if not out or math.hypot(pt[0] - out[-1][0], pt[1] - out[-1][1]) > 1e-6:
            out.append(pt)


def _clamp_border_depth(spec: BorderSpec, outer: RectBounds) -> float:
    bw = spec.widths_in
    positive_ws = [val for val in (bw.top, bw.right, bw.bottom, bw.left) if val > 0.0]
    min_bw = min(positive_ws) if positive_ws else 2.0
    if spec.edge_shape == "rounded":
        return max(0.25, min(spec.edge_depth_in, outer.width * 0.45, outer.height * 0.45))
    return max(
        0.25,
        min(spec.edge_depth_in, max(0.25, min_bw * 0.88), outer.width * 0.22, outer.height * 0.22),
    )


def build_shaped_outer_silhouette(spec: BorderSpec) -> list[Point]:
    """Build the exact clockwise Y-down outer silhouette polygon in quilt inches."""
    outer = spec.outer_bounds_in()
    ox0, oy0 = outer.x, outer.y
    ox1, oy1 = outer.x + outer.width, outer.y + outer.height
    w, h = outer.width, outer.height
    if w <= 1e-6 or h <= 1e-6 or spec.edge_shape == "straight":
        return [(ox0, oy0), (ox1, oy0), (ox1, oy1), (ox0, oy1)]

    shape = spec.edge_shape
    d = _clamp_border_depth(spec, outer)
    target_rep = max(1.0, float(spec.edge_repeat_in))
    pts: list[Point] = []

    if shape == "rounded":
        r = d
        steps = 12

        def _arc(cx: float, cy: float, a0: float, a1: float) -> list[Point]:
            return [
                (
                    cx + r * math.cos(math.radians(a0 + (a1 - a0) * (k / steps))),
                    cy + r * math.sin(math.radians(a0 + (a1 - a0) * (k / steps))),
                )
                for k in range(steps + 1)
            ]

        _append_unique(pts, _arc(ox1 - r, oy0 + r, -90.0, 0.0))
        _append_unique(pts, _arc(ox1 - r, oy1 - r, 0.0, 90.0))
        _append_unique(pts, _arc(ox0 + r, oy1 - r, 90.0, 180.0))
        _append_unique(pts, _arc(ox0 + r, oy0 + r, 180.0, 270.0))
        return pts

    if shape == "scalloped":
        c = max(d * 1.45, min(target_rep * 0.52, min(w, h) * 0.22))
        span_h = max(0.5, w - 2.0 * c)
        span_v = max(0.5, h - 2.0 * c)
        n_h = max(1, int(round(span_h / target_rep)))
        n_v = max(1, int(round(span_v / target_rep)))
        step_h = span_h / n_h
        step_v = span_v / n_v
        sub = 10

        for i in range(n_h):
            x_a = ox0 + c + i * step_h
            seg = [
                (x_a + (k / sub) * step_h, oy0 + d * (1.0 - math.sin(math.pi * k / sub)))
                for k in range(sub + 1)
            ]
            _append_unique(pts, seg)
        _append_unique(
            pts, _circular_corner_scallop(ox1, oy0, -1.0, 1.0, d, c, sub, reverse=True)
        )
        for i in range(n_v):
            y_a = oy0 + c + i * step_v
            seg = [
                (ox1 - d * (1.0 - math.sin(math.pi * k / sub)), y_a + (k / sub) * step_v)
                for k in range(sub + 1)
            ]
            _append_unique(pts, seg)
        _append_unique(
            pts, _circular_corner_scallop(ox1, oy1, -1.0, -1.0, d, c, sub, reverse=False)
        )
        for i in range(n_h):
            x_a = ox1 - c - i * step_h
            seg = [
                (x_a - (k / sub) * step_h, oy1 - d * (1.0 - math.sin(math.pi * k / sub)))
                for k in range(sub + 1)
            ]
            _append_unique(pts, seg)
        _append_unique(
            pts, _circular_corner_scallop(ox0, oy1, 1.0, -1.0, d, c, sub, reverse=True)
        )
        for i in range(n_v):
            y_a = oy1 - c - i * step_v
            seg = [
                (ox0 + d * (1.0 - math.sin(math.pi * k / sub)), y_a - (k / sub) * step_v)
                for k in range(sub + 1)
            ]
            _append_unique(pts, seg)
        _append_unique(
            pts, _circular_corner_scallop(ox0, oy0, 1.0, 1.0, d, c, sub, reverse=False)
        )
        return pts

    if shape == "wavy":
        r = max(0.35, min(d * 1.1, min(w, h) * 0.2))
        span_h = max(0.5, w - 2.0 * r)
        span_v = max(0.5, h - 2.0 * r)
        n_h = max(1, int(round(span_h / target_rep)))
        n_v = max(1, int(round(span_v / target_rep)))
        step_h = span_h / n_h
        step_v = span_v / n_v
        sub = 12

        def _corner_arc(cx: float, cy: float, a0: float, a1: float) -> list[Point]:
            return [
                (
                    cx + r * math.cos(math.radians(a0 + (a1 - a0) * (k / 8))),
                    cy + r * math.sin(math.radians(a0 + (a1 - a0) * (k / 8))),
                )
                for k in range(9)
            ]

        for i in range(n_h):
            x_a = ox0 + r + i * step_h
            seg = [
                (
                    x_a + (k / sub) * step_h,
                    oy0 + 0.5 * d * (1.0 - math.cos(2.0 * math.pi * k / sub)),
                )
                for k in range(sub + 1)
            ]
            _append_unique(pts, seg)
        _append_unique(pts, _corner_arc(ox1 - r, oy0 + r, -90.0, 0.0))
        for i in range(n_v):
            y_a = oy0 + r + i * step_v
            seg = [
                (
                    ox1 - 0.5 * d * (1.0 - math.cos(2.0 * math.pi * k / sub)),
                    y_a + (k / sub) * step_v,
                )
                for k in range(sub + 1)
            ]
            _append_unique(pts, seg)
        _append_unique(pts, _corner_arc(ox1 - r, oy1 - r, 0.0, 90.0))
        for i in range(n_h):
            x_a = ox1 - r - i * step_h
            seg = [
                (
                    x_a - (k / sub) * step_h,
                    oy1 - 0.5 * d * (1.0 - math.cos(2.0 * math.pi * k / sub)),
                )
                for k in range(sub + 1)
            ]
            _append_unique(pts, seg)
        _append_unique(pts, _corner_arc(ox0 + r, oy1 - r, 90.0, 180.0))
        for i in range(n_v):
            y_a = oy1 - r - i * step_v
            seg = [
                (
                    ox0 + 0.5 * d * (1.0 - math.cos(2.0 * math.pi * k / sub)),
                    y_a - (k / sub) * step_v,
                )
                for k in range(sub + 1)
            ]
            _append_unique(pts, seg)
        _append_unique(pts, _corner_arc(ox0 + r, oy0 + r, 180.0, 270.0))
        return pts

    if shape == "sawtooth":
        # Non-degenerate prairie-point teeth with full-width 45° corner points
        c = max(d * 1.65, min(target_rep * 0.75, min(w, h) * 0.2))
        tip = d * 0.28
        span_h = max(0.5, w - 2.0 * c)
        span_v = max(0.5, h - 2.0 * c)
        n_h = max(1, int(round(span_h / target_rep)))
        n_v = max(1, int(round(span_v / target_rep)))
        step_h = span_h / n_h
        step_v = span_v / n_v
        for i in range(n_h):
            x_a = ox0 + c + i * step_h
            _append_unique(
                pts, [(x_a, oy0 + d), (x_a + step_h * 0.5, oy0), (x_a + step_h, oy0 + d)]
            )
        _append_unique(pts, [(ox1 - tip, oy0 + tip), (ox1 - d, oy0 + c)])
        for i in range(n_v):
            y_a = oy0 + c + i * step_v
            _append_unique(
                pts, [(ox1 - d, y_a), (ox1, y_a + step_v * 0.5), (ox1 - d, y_a + step_v)]
            )
        _append_unique(pts, [(ox1 - tip, oy1 - tip), (ox1 - c, oy1 - d)])
        for i in range(n_h):
            x_a = ox1 - c - i * step_h
            _append_unique(
                pts, [(x_a, oy1 - d), (x_a - step_h * 0.5, oy1), (x_a - step_h, oy1 - d)]
            )
        _append_unique(pts, [(ox0 + tip, oy1 - tip), (ox0 + d, oy1 - c)])
        for i in range(n_v):
            y_a = oy1 - c - i * step_v
            _append_unique(
                pts, [(ox0 + d, y_a), (ox0, y_a - step_v * 0.5), (ox0 + d, y_a - step_v)]
            )
        _append_unique(pts, [(ox0 + tip, oy0 + tip), (ox0 + c, oy0 + d)])
        return pts

    return [(ox0, oy0), (ox1, oy0), (ox1, oy1), (ox0, oy1)]


def analyze_shaped_border(spec: BorderSpec) -> ShapedBorderInfo:
    """Compute repeat counts, effective depth, perimeter, and bias-binding requirement."""
    outer = spec.outer_bounds_in()
    w, h = outer.width, outer.height
    shape = spec.edge_shape
    sil = build_shaped_outer_silhouette(spec)
    perim = outer_silhouette_perimeter_in(sil)
    d = _clamp_border_depth(spec, outer) if shape != "straight" else 0.0
    target_rep = max(1.0, float(spec.edge_repeat_in))

    if shape == "scalloped":
        c = max(d * 1.45, min(target_rep * 0.52, min(w, h) * 0.22))
        span_h = max(0.5, w - 2.0 * c)
        span_v = max(0.5, h - 2.0 * c)
        n_h = max(1, int(round(span_h / target_rep)))
        n_v = max(1, int(round(span_v / target_rep)))
        return ShapedBorderInfo(
            edge_shape=shape,
            depth_in=round(d, 3),
            corner_inset_in=round(c, 3),
            horiz_count=n_h,
            vert_count=n_v,
            horiz_repeat_in=round(span_h / n_h, 3),
            vert_repeat_in=round(span_v / n_v, 3),
            perimeter_in=round(perim, 2),
            needs_bias_binding=True,
        )
    if shape == "wavy":
        r = max(0.35, min(d * 1.1, min(w, h) * 0.2))
        span_h = max(0.5, w - 2.0 * r)
        span_v = max(0.5, h - 2.0 * r)
        n_h = max(1, int(round(span_h / target_rep)))
        n_v = max(1, int(round(span_v / target_rep)))
        return ShapedBorderInfo(
            edge_shape=shape,
            depth_in=round(d, 3),
            corner_inset_in=round(r, 3),
            horiz_count=n_h,
            vert_count=n_v,
            horiz_repeat_in=round(span_h / n_h, 3),
            vert_repeat_in=round(span_v / n_v, 3),
            perimeter_in=round(perim, 2),
            needs_bias_binding=True,
        )
    if shape == "rounded":
        return ShapedBorderInfo(
            edge_shape=shape,
            depth_in=round(d, 3),
            corner_inset_in=round(d, 3),
            horiz_count=1,
            vert_count=1,
            horiz_repeat_in=round(w, 3),
            vert_repeat_in=round(h, 3),
            perimeter_in=round(perim, 2),
            needs_bias_binding=True,
        )
    if shape == "sawtooth":
        c = max(d * 1.65, min(target_rep * 0.75, min(w, h) * 0.2))
        span_h = max(0.5, w - 2.0 * c)
        span_v = max(0.5, h - 2.0 * c)
        n_h = max(1, int(round(span_h / target_rep)))
        n_v = max(1, int(round(span_v / target_rep)))
        return ShapedBorderInfo(
            edge_shape=shape,
            depth_in=round(d, 3),
            corner_inset_in=round(c, 3),
            horiz_count=n_h,
            vert_count=n_v,
            horiz_repeat_in=round(span_h / n_h, 3),
            vert_repeat_in=round(span_v / n_v, 3),
            perimeter_in=round(perim, 2),
            needs_bias_binding=False,
        )
    return ShapedBorderInfo(
        edge_shape="straight",
        depth_in=0.0,
        corner_inset_in=0.0,
        horiz_count=0,
        vert_count=0,
        horiz_repeat_in=0.0,
        vert_repeat_in=0.0,
        perimeter_in=round(2.0 * (w + h), 2),
        needs_bias_binding=False,
    )


def outermost_shaped_border_layer(doc: QuiltDocument) -> BorderLayer | None:
    """Return the outermost visible BorderLayer if it has a non-straight outer edge shape."""
    for layer in reversed(doc.layers):
        if isinstance(layer, BorderLayer) and layer.visible:
            if layer.border_spec.edge_shape != "straight":
                return layer
            return None
    return None


def document_outer_silhouette_in(doc: QuiltDocument) -> list[Point] | None:
    """Return the quilt's shaped outer silhouette polygon in inches, or None if straight."""
    layer = outermost_shaped_border_layer(doc)
    if layer is None:
        return None
    return build_shaped_outer_silhouette(layer.border_spec)
