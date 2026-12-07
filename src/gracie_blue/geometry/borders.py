from __future__ import annotations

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
    )
    border_layer = BorderLayer(id=layer_id, name=name, border_spec=spec)
    doc.add_layer(border_layer)

    outer = spec.outer_bounds_in()
    doc.width_in = max(doc.width_in, outer.x + outer.width)
    doc.height_in = max(doc.height_in, outer.y + outer.height)
    return border_layer
