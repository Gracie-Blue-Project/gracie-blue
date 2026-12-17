from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from gracie_blue.geometry.block_builder import polygon_signed_area
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import CellPlacement, GridSpec, RectBounds

GRID_TYPES: tuple[str, ...] = (
    "square",
    "on_point",
    "modular",
    "hex",
    "diamond",
    "triangle",
    "wedding_ring",
    "clamshell",
    "apple_core",
    "tumbler",
    "strip",
)

BLOCK_GRID_TYPES: frozenset[str] = frozenset({"square", "on_point", "modular"})
FABRIC_ONLY_GRID_TYPES: frozenset[str] = frozenset(
    {
        "hex",
        "diamond",
        "triangle",
        "wedding_ring",
        "clamshell",
        "apple_core",
        "tumbler",
        "strip",
    }
)
TEMPLATE_GRID_TYPES: frozenset[str] = frozenset(
    {"clamshell", "apple_core", "tumbler", "wedding_ring", "hex", "triangle", "diamond"}
)


def is_fabric_only_grid(grid_type: str) -> bool:
    """Return True for tessellation grids that paint fabrics directly instead of square blocks."""
    return grid_type in FABRIC_ONLY_GRID_TYPES


def is_modular_grid(grid_type: str) -> bool:
    """Return True for the Modular / Mixed-Size free-snapping block grid."""
    return grid_type == "modular"


def wedding_ring_region_kind(cell_key: str) -> str | None:
    """Classify a WeddingRingGrid cell key into center, cornerstone, melon, or arc."""
    if cell_key.startswith("c:"):
        return "center"
    if cell_key.startswith("x:"):
        return "cornerstone"
    if cell_key.startswith(("mh:", "mv:")):
        return "melon"
    if cell_key.startswith(("aht:", "ahb:", "avl:", "avr:")):
        return "arc"
    return None


@runtime_checkable
class GridGeometry(Protocol):
    """Pluggable geometry interface for tessellated quilt grid layers."""

    def cell_polygon(self, cell_key: str) -> list[Point]:
        """Return the ordered polygon vertices of a cell in quilt inches."""
        ...

    def cell_at_point(self, x: float, y: float) -> str | None:
        """Return the cell key containing quilt coordinate (x, y), or None if outside."""
        ...

    def all_cell_keys(self) -> list[str]:
        """Return all valid cell keys for this grid in deterministic order."""
        ...


def _parse_int_pair(cell_key: str, label: str) -> tuple[int, int]:
    parts = cell_key.split(",")
    if len(parts) != 2:
        raise KeyError(f"Invalid {label} cell key: {cell_key!r}.")
    try:
        return int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise KeyError(f"Invalid {label} cell key: {cell_key!r}.") from exc


def _parse_col_row_key(cell_key: str, cols: int, rows: int, label: str) -> tuple[int, int]:
    col, row = _parse_int_pair(cell_key, label)
    if not (0 <= col < cols and 0 <= row < rows):
        raise KeyError(
            f"Cell key {cell_key!r} out of bounds for {cols}x{rows} {label} grid."
        )
    return col, row


def _rect_to_polygon(bounds: RectBounds) -> list[Point]:
    x0, y0 = bounds.x, bounds.y
    x1, y1 = bounds.x + bounds.width, bounds.y + bounds.height
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _point_in_bounds(x: float, y: float, bounds: RectBounds) -> bool:
    return (
        bounds.x - 1e-9 <= x <= bounds.x + bounds.width + 1e-9
        and bounds.y - 1e-9 <= y <= bounds.y + bounds.height + 1e-9
    )


def _bounds_from_polygons(
    polygons: list[list[Point]],
    origin_x: float,
    origin_y: float,
) -> RectBounds:
    if not polygons:
        return RectBounds(x=origin_x, y=origin_y, width=0.0, height=0.0)
    xs = [pt[0] for poly in polygons for pt in poly]
    ys = [pt[1] for poly in polygons for pt in poly]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    return RectBounds(x=min_x, y=min_y, width=max_x - min_x, height=max_y - min_y)


def _resolve_clip_bounds(
    spec: GridSpec,
    canvas_bounds: RectBounds | None,
) -> RectBounds | None:
    if spec.clip_width_in is not None and spec.clip_height_in is not None:
        return RectBounds(
            x=spec.origin_x_in,
            y=spec.origin_y_in,
            width=spec.clip_width_in,
            height=spec.clip_height_in,
        )
    return canvas_bounds


def clip_polygon_to_convex(subject: list[Point], clip_poly: list[Point]) -> list[Point]:
    """Sutherland-Hodgman clip of subject polygon against a convex clockwise clip_poly (Y-down)."""
    if not subject or len(clip_poly) < 3:
        return []
    clip = list(clip_poly)
    if polygon_signed_area(clip) < 0:
        clip.reverse()

    output = list(subject)
    n_clip = len(clip)
    for i in range(n_clip):
        cp1 = clip[i]
        cp2 = clip[(i + 1) % n_clip]
        edge_dx = cp2[0] - cp1[0]
        edge_dy = cp2[1] - cp1[1]

        def inside(
            pt: Point,
            ax: float = cp1[0],
            ay: float = cp1[1],
            dx: float = edge_dx,
            dy: float = edge_dy,
        ) -> bool:
            return dx * (pt[1] - ay) - dy * (pt[0] - ax) >= -1e-9

        def intersect(
            s: Point,
            e: Point,
            ax: float = cp1[0],
            ay: float = cp1[1],
            dx: float = edge_dx,
            dy: float = edge_dy,
        ) -> Point:
            sdx = e[0] - s[0]
            sdy = e[1] - s[1]
            denom = sdx * dy - sdy * dx
            if abs(denom) <= 1e-12:
                return e
            t = ((ax - s[0]) * dy - (ay - s[1]) * dx) / denom
            return (s[0] + t * sdx, s[1] + t * sdy)

        input_list = output
        output = []
        if not input_list:
            break
        s = input_list[-1]
        for e in input_list:
            if inside(e):
                if not inside(s):
                    output.append(intersect(s, e))
                output.append(e)
            elif inside(s):
                output.append(intersect(s, e))
            s = e

    # Deduplicate consecutive near-identical vertices
    cleaned: list[Point] = []
    for pt in output:
        if not cleaned or math.hypot(pt[0] - cleaned[-1][0], pt[1] - cleaned[-1][1]) > 1e-6:
            cleaned.append(pt)
    if (
        len(cleaned) > 1
        and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 1e-6
    ):
        cleaned.pop()
    return cleaned if len(cleaned) >= 3 and abs(polygon_signed_area(cleaned)) > 1e-7 else []


def transform_normalized_point(
    point: Point,
    *,
    rotation_deg: int = 0,
    flip_h: bool = False,
    flip_v: bool = False,
) -> Point:
    """Apply flip and clockwise rotation around (0.5, 0.5) in normalized [0, 1] space."""
    x, y = point
    if flip_h:
        x = 1.0 - x
    if flip_v:
        y = 1.0 - y

    angle = rotation_deg % 360
    if angle == 0:
        return (x, y)
    if angle == 90:
        return (1.0 - y, x)
    if angle == 180:
        return (1.0 - x, 1.0 - y)
    if angle == 270:
        return (y, 1.0 - x)

    rad = math.radians(angle)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    dx = x - 0.5
    dy = y - 0.5
    return (0.5 + dx * cos_a - dy * sin_a, 0.5 + dx * sin_a + dy * cos_a)


def transform_normalized_polygon(
    points: list[Point],
    *,
    rotation_deg: int = 0,
    flip_h: bool = False,
    flip_v: bool = False,
) -> list[Point]:
    """Transform all normalized vertices of a patch polygon."""
    return [
        transform_normalized_point(
            pt,
            rotation_deg=rotation_deg,
            flip_h=flip_h,
            flip_v=flip_v,
        )
        for pt in points
    ]


def cell_placement_polygon(
    cell_poly: Sequence[Point],
    placement: CellPlacement,
) -> list[Point]:
    """Return the transformed 4-corner quad for a placed cell (custom size/offset/rotation)."""
    if not placement.has_custom_transform():
        return list(cell_poly)
    xs = [p[0] for p in cell_poly]
    ys = [p[1] for p in cell_poly]
    cell_w = max(1e-6, max(xs) - min(xs))
    cell_h = max(1e-6, max(ys) - min(ys))
    cx = (min(xs) + max(xs)) * 0.5 + placement.offset_x_in
    cy = (min(ys) + max(ys)) * 0.5 + placement.offset_y_in
    eff_w, eff_h = placement.effective_size_in(cell_w, cell_h)
    hw = eff_w * 0.5
    hh = eff_h * 0.5
    rad = math.radians(placement.effective_rotation_deg())
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    return [
        (cx + px * cos_a - py * sin_a, cy + px * sin_a + py * cos_a)
        for px, py in corners
    ]
