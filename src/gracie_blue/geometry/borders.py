from __future__ import annotations

import math
from dataclasses import dataclass

from gracie_blue.geometry.border_pieced import (
    BORDER_ROW_UNIT_STRIDE,
    BorderPiece,
    PiecedBorderFitAnalysis,
    PiecedEdgeFit,
    analyze_pieced_border_fit,
    build_corner_pieces,
    build_pieced_edge_pieces,
    builtin_pieced_border_unit_patches,
    cornerstone_polygons,
    decode_border_unit_index,
    encode_border_unit_index,
    pieced_border_style_slot_count,
    solid_edge_polygons,
    transform_pieced_unit_points,
)
from gracie_blue.geometry.grid import grid_bounds_in
from gracie_blue.models import (
    BORDER_EDGES,
    BackgroundLayer,
    BorderEdgeShape,
    BorderFillMode,
    BorderLayer,
    BorderSpec,
    BorderStripOrientation,
    BorderWidths,
    CornerStyle,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Point,
    QuiltDocument,
    RectBounds,
    StripCutMode,
)

_solid_edge_polygons = solid_edge_polygons
_cornerstone_polygons = cornerstone_polygons
_pieced_edge_pieces = build_pieced_edge_pieces
__all__ = [
    "BORDER_ROW_UNIT_STRIDE",
    "BorderPiece",
    "PiecedBorderFitAnalysis",
    "PiecedEdgeFit",
    "ShapedBorderInfo",
    "add_stacked_border_layer",
    "analyze_pieced_border_fit",
    "analyze_shaped_border",
    "build_border_pieces",
    "build_shaped_outer_silhouette",
    "builtin_pieced_border_unit_patches",
    "decode_border_unit_index",
    "document_content_bounds_in",
    "document_outer_silhouette_in",
    "encode_border_unit_index",
    "outer_silhouette_perimeter_in",
    "outermost_shaped_border_layer",
    "pieced_border_style_slot_count",
    "shift_document_layers",
    "sync_document_layout",
    "transform_pieced_unit_points",
]


def build_border_pieces(
    spec: BorderSpec,
    doc: QuiltDocument | None = None,
) -> list[BorderPiece]:
    """Generate all renderable polygon pieces for a BorderSpec."""
    pieces: list[BorderPiece] = []

    # 1. Edge strips (solid or pieced)
    edge_polys = solid_edge_polygons(spec)
    for edge in BORDER_EDGES:
        poly = edge_polys.get(edge)
        if poly is None:
            continue
        if spec.fill_mode == "pieced":
            pieces.extend(build_pieced_edge_pieces(spec, edge, poly, doc))
        else:
            pieces.append(
                BorderPiece(
                    region_kind="edge",
                    region_name=edge,
                    points=poly,
                    fabric_id=spec.edge_fabrics.get(edge),
                )
            )

    # 2. Cornerstones / continuous / dedicated corner units
    corner_polys = cornerstone_polygons(spec)
    pieces.extend(build_corner_pieces(spec, corner_polys, doc))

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
        elif isinstance(layer, BackgroundLayer) and not layer.fit_to_canvas:
            layer.x_in += dx_in
            layer.y_in += dy_in


def sync_document_layout(doc: QuiltDocument) -> RectBounds:
    """Keep constrained borders, grid layers, and grid-bound borders aligned.

    Canvas-constrained borders (``fit_to_canvas=True`` and ``target_layer_id is None``) stack
    inward from the quilt's max dimensions, and ``fit_to_canvas`` grids fill the inner body.
    Grid-bound borders (``target_layer_id`` set) then wrap outward around their target grid
    in bottom-to-top stacking order.
    """
    current_body = RectBounds(x=0.0, y=0.0, width=doc.width_in, height=doc.height_in)

    # Pass 1a: Walk canvas-constrained borders from outermost (top of layer stack) inward
    for layer in reversed(doc.layers):
        if (
            not isinstance(layer, BorderLayer)
            or not layer.border_spec.fit_to_canvas
            or layer.border_spec.target_layer_id is not None
        ):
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

    # Pass 1b: Reflow every constrained grid layer to fill the inner quilt body edge-to-edge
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

    sync_grid_bound_borders(doc)
    return current_body


def sync_grid_bound_borders(doc: QuiltDocument) -> None:
    """Wrap grid-bound borders (``target_layer_id`` set) outward around their target grids."""
    doc_canvas = RectBounds(x=0.0, y=0.0, width=doc.width_in, height=doc.height_in)
    grid_layers_by_id = {
        layer.id: layer for layer in doc.layers if isinstance(layer, GridLayer)
    }
    current_target_bounds: dict[str, RectBounds] = {}
    for layer in doc.layers:
        if not isinstance(layer, BorderLayer):
            continue
        tid = layer.border_spec.target_layer_id
        if tid is None or tid not in grid_layers_by_id:
            continue
        layer.border_spec.fit_to_canvas = False
        if tid not in current_target_bounds:
            target_grid = grid_layers_by_id[tid]
            current_target_bounds[tid] = grid_bounds_in(
                target_grid.grid_spec, canvas_bounds=doc_canvas
            )
        tb = current_target_bounds[tid]
        layer.border_spec.inner_bounds_in = RectBounds(
            x=tb.x, y=tb.y, width=tb.width, height=tb.height
        )
        current_target_bounds[tid] = layer.border_spec.outer_bounds_in()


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
    strip_orientation: BorderStripOrientation = "top_bottom_full",
    target_layer_id: str | None = None,
    strip_cut_mode: StripCutMode = "pieced_wof",
) -> BorderLayer:
    """Create and stack a BorderLayer wrapping the quilt body or a specific target GridLayer."""
    if target_layer_id is not None:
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
            fit_to_canvas=False,
            edge_shape=edge_shape,
            edge_repeat_in=edge_repeat_in,
            edge_depth_in=edge_depth_in,
            strip_orientation=strip_orientation,
            target_layer_id=target_layer_id,
            strip_cut_mode=strip_cut_mode,
        )
        border_layer = BorderLayer(id=layer_id, name=name, border_spec=spec)
        insert_idx = len(doc.layers)
        for idx, existing in enumerate(doc.layers):
            if existing.id == target_layer_id or (
                isinstance(existing, BorderLayer)
                and existing.border_spec.target_layer_id == target_layer_id
            ):
                insert_idx = idx + 1
        doc.layers.insert(insert_idx, border_layer)
        sync_document_layout(doc)
        if auto_expand_canvas:
            outer = border_layer.border_spec.outer_bounds_in()
            if outer.x < 0.0 or outer.y < 0.0:
                for existing_layer in doc.layers:
                    if (
                        isinstance(existing_layer, GridLayer)
                        and existing_layer.grid_spec.fit_to_canvas
                    ):
                        if (
                            existing_layer.grid_spec.grid_type != "square"
                            and (
                                existing_layer.grid_spec.clip_width_in is None
                                or existing_layer.grid_spec.clip_height_in is None
                            )
                        ):
                            existing_layer.grid_spec.clip_width_in = doc.width_in
                            existing_layer.grid_spec.clip_height_in = doc.height_in
                        existing_layer.grid_spec.fit_to_canvas = False
                shift_document_layers(doc, max(0.0, -outer.x), max(0.0, -outer.y))
                sync_document_layout(doc)
                outer = border_layer.border_spec.outer_bounds_in()
            doc.width_in = max(doc.width_in, outer.x + outer.width)
            doc.height_in = max(doc.height_in, outer.y + outer.height)
        return border_layer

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
            strip_orientation=strip_orientation,
            strip_cut_mode=strip_cut_mode,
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
        strip_orientation=strip_orientation,
        strip_cut_mode=strip_cut_mode,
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


def outermost_shaped_border_layer(
    doc: QuiltDocument,
    *,
    include_hidden: bool = False,
) -> BorderLayer | None:
    """Return the outermost quilt-level BorderLayer if it has a non-straight outer edge shape."""
    for layer in reversed(doc.layers):
        if not isinstance(layer, BorderLayer):
            continue
        if not include_hidden and not layer.visible:
            continue
        if layer.border_spec.target_layer_id is not None:
            continue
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
