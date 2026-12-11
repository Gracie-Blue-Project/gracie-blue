from __future__ import annotations

import math
from dataclasses import dataclass, field

from gracie_blue.geometry.block_builder import point_in_polygon, polygon_signed_area
from gracie_blue.geometry.grid.base import (
    _bounds_from_polygons,
    _parse_col_row_key,
    _parse_int_pair,
    _point_in_bounds,
    _rect_to_polygon,
    _resolve_clip_bounds,
    clip_polygon_to_convex,
)
from gracie_blue.geometry.grid.wedding_ring import _quad_bezier_pts
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import GridSpec, RectBounds


def _arc_points(
    cx: float,
    cy: float,
    radius: float,
    start_deg: float,
    end_deg: float,
    steps: int,
) -> list[Point]:
    """Sample a circular arc from start_deg to end_deg inclusive (Y-down screen coords)."""
    pts: list[Point] = []
    for i in range(steps + 1):
        t = i / float(steps)
        rad = math.radians(start_deg + (end_deg - start_deg) * t)
        pts.append((cx + radius * math.cos(rad), cy + radius * math.sin(rad)))
    return pts


@dataclass(frozen=True)
class ClamshellGrid:
    """Traditional interlocking curved Clamshell quilt tessellation (zero-gap, zero-overlap).

    Each clamshell has diameter ``cell_width_in = 2R`` and row repeat ``R = cell_width_in / 2``,
    with a semicircular convex top crest and two quarter-circle concave bottom cutouts so each
    tile has exact area ``2 R^2 = cell_width_in * (cell_width_in / 2)``.
    """

    cols: int
    rows: int
    cell_width_in: float
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    clip_bounds: RectBounds | None = None
    _clipped_cells: dict[str, list[Point]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("ClamshellGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0:
            raise ValueError("ClamshellGrid cell_width_in must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            w = self.cell_width_in
            r = self.radius_in
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
            row_min = math.floor((ry0 - self.origin_y_in - r) / r) - 2
            row_max = math.ceil((ry1 - self.origin_y_in) / r) + 2
            col_min = math.floor((rx0 - self.origin_x_in - w) / w) - 2
            col_max = math.ceil((rx1 - self.origin_x_in) / w) + 2
            cells: dict[str, list[Point]] = {}
            for row in range(row_min, row_max + 1):
                for col in range(col_min, col_max + 1):
                    clipped = clip_polygon_to_convex(self._raw_polygon(col, row), clip_poly)
                    if len(clipped) >= 3 and abs(polygon_signed_area(clipped)) > 1e-3:
                        cells[f"{col},{row}"] = clipped
            object.__setattr__(self, "_clipped_cells", cells)

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> ClamshellGrid:
        if spec.grid_type != "clamshell":
            raise ValueError(f"Expected grid_type='clamshell', got {spec.grid_type!r}.")
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            cell_width_in=spec.cell_width_in,
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            clip_bounds=_resolve_clip_bounds(spec, canvas_bounds),
        )

    @property
    def radius_in(self) -> float:
        return self.cell_width_in * 0.5

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self.clip_bounds) if self.clip_bounds is not None else None

    def _raw_polygon(self, col: int, row: int) -> list[Point]:
        w = self.cell_width_in
        r = self.radius_in
        cx = self.origin_x_in + r + col * w + (r if row % 2 != 0 else 0.0)
        cy = self.origin_y_in + r + row * r
        # Top convex semicircle: 180° (left tip) -> 270° (crest) -> 360° (right tip)
        top_arc = _arc_points(cx, cy, r, 180.0, 360.0, steps=20)
        # Bottom-right concave arc centered at (cx + r, cy + r): 270° -> 180°
        br_arc = _arc_points(cx + r, cy + r, r, 270.0, 180.0, steps=10)
        # Bottom-left concave arc centered at (cx - r, cy + r): 360° -> 270°
        bl_arc = _arc_points(cx - r, cy + r, r, 360.0, 270.0, steps=10)
        return top_arc + br_arc[1:] + bl_arc[1:-1]

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped clamshell grid.")
            col, row = _parse_int_pair(cell_key, "clamshell")
            return self._raw_polygon(col, row)
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "clamshell")
        return self._raw_polygon(col, row)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped clamshell grid.")
            return list(self._clipped_cells[cell_key])
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "clamshell")
        return self._raw_polygon(col, row)

    def cell_at_point(self, x: float, y: float) -> str | None:
        if self.clip_bounds is not None:
            if not _point_in_bounds(x, y, self.clip_bounds):
                return None
            for key, poly in self._clipped_cells.items():
                if point_in_polygon((x, y), poly):
                    return key
            return None
        for key in self.all_cell_keys():
            if point_in_polygon((x, y), self.cell_polygon(key)):
                return key
        return None

    def all_cell_keys(self) -> list[str]:
        if self.clip_bounds is not None:
            return list(self._clipped_cells.keys())
        return [f"{col},{row}" for row in range(self.rows) for col in range(self.cols)]

    def bounds_in(self) -> RectBounds:
        if self.clip_bounds is not None:
            return self.clip_bounds
        return _bounds_from_polygons(
            [self.cell_polygon(k) for k in self.all_cell_keys()],
            self.origin_x_in,
            self.origin_y_in,
        )


@dataclass(frozen=True)
class AppleCoreGrid:
    """Traditional interlocking curved Apple Core tessellation (congruent 90°-alternating tiles).

    Every tile is the exact same Apple Core template (alternating upright and rotated 90°),
    with symmetric outward/inward curved seams and exact finished area ``cell_width_in^2``.
    """

    cols: int
    rows: int
    cell_width_in: float
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    clip_bounds: RectBounds | None = None
    _clipped_cells: dict[str, list[Point]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("AppleCoreGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0:
            raise ValueError("AppleCoreGrid cell_width_in must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            s = self.cell_width_in
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
            col_min = math.floor((rx0 - self.origin_x_in) / s) - 1
            col_max = math.ceil((rx1 - self.origin_x_in) / s) + 1
            row_min = math.floor((ry0 - self.origin_y_in) / s) - 1
            row_max = math.ceil((ry1 - self.origin_y_in) / s) + 1
            cells: dict[str, list[Point]] = {}
            for row in range(row_min, row_max + 1):
                for col in range(col_min, col_max + 1):
                    clipped = clip_polygon_to_convex(self._raw_polygon(col, row), clip_poly)
                    if len(clipped) >= 3 and abs(polygon_signed_area(clipped)) > 1e-3:
                        cells[f"{col},{row}"] = clipped
            object.__setattr__(self, "_clipped_cells", cells)

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> AppleCoreGrid:
        if spec.grid_type != "apple_core":
            raise ValueError(f"Expected grid_type='apple_core', got {spec.grid_type!r}.")
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            cell_width_in=spec.cell_width_in,
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            clip_bounds=_resolve_clip_bounds(spec, canvas_bounds),
        )

    @property
    def bulge_in(self) -> float:
        return self.cell_width_in * 0.16

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self.clip_bounds) if self.clip_bounds is not None else None

    def _raw_polygon(self, col: int, row: int) -> list[Point]:
        s = self.cell_width_in
        ctrl_off = 2.0 * self.bulge_in  # midpoint deflection = bulge_in
        x0 = self.origin_x_in + col * s
        x1 = x0 + s
        xm = x0 + s * 0.5
        y0 = self.origin_y_in + row * s
        y1 = y0 + s
        ym = y0 + s * 0.5
        steps = 10
        if (col + row) % 2 == 0:
            # Upright Apple Core: convex top/bottom, concave left/right
            top = _quad_bezier_pts((x0, y0), (xm, y0 - ctrl_off), (x1, y0), steps=steps)
            right = _quad_bezier_pts((x1, y0), (x1 - ctrl_off, ym), (x1, y1), steps=steps)
            bottom = _quad_bezier_pts((x1, y1), (xm, y1 + ctrl_off), (x0, y1), steps=steps)
            left = _quad_bezier_pts((x0, y1), (x0 + ctrl_off, ym), (x0, y0), steps=steps)
        else:
            # Sideways Apple Core (90° rotated): concave top/bottom, convex left/right
            top = _quad_bezier_pts((x0, y0), (xm, y0 + ctrl_off), (x1, y0), steps=steps)
            right = _quad_bezier_pts((x1, y0), (x1 + ctrl_off, ym), (x1, y1), steps=steps)
            bottom = _quad_bezier_pts((x1, y1), (xm, y1 - ctrl_off), (x0, y1), steps=steps)
            left = _quad_bezier_pts((x0, y1), (x0 - ctrl_off, ym), (x0, y0), steps=steps)
        return top + right[1:] + bottom[1:] + left[1:-1]

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped apple_core grid.")
            col, row = _parse_int_pair(cell_key, "apple_core")
            return self._raw_polygon(col, row)
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "apple_core")
        return self._raw_polygon(col, row)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped apple_core grid.")
            return list(self._clipped_cells[cell_key])
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "apple_core")
        return self._raw_polygon(col, row)

    def cell_at_point(self, x: float, y: float) -> str | None:
        if self.clip_bounds is not None:
            if not _point_in_bounds(x, y, self.clip_bounds):
                return None
            for key, poly in self._clipped_cells.items():
                if point_in_polygon((x, y), poly):
                    return key
            return None
        for key in self.all_cell_keys():
            if point_in_polygon((x, y), self.cell_polygon(key)):
                return key
        return None

    def all_cell_keys(self) -> list[str]:
        if self.clip_bounds is not None:
            return list(self._clipped_cells.keys())
        return [f"{col},{row}" for row in range(self.rows) for col in range(self.cols)]

    def bounds_in(self) -> RectBounds:
        if self.clip_bounds is not None:
            return self.clip_bounds
        return _bounds_from_polygons(
            [self.cell_polygon(k) for k in self.all_cell_keys()],
            self.origin_x_in,
            self.origin_y_in,
        )


@dataclass(frozen=True)
class TumblerGrid:
    """Traditional alternating upright/inverted trapezoid Tumbler quilt tessellation.

    Each tumbler has average width ``cell_width_in`` (narrow base ``0.65 * W``, wide base
    ``1.35 * W``) and height ``cell_height_in``, giving exact area ``W * H``
    with zero gaps and one single congruent cutting template.
    """

    cols: int
    rows: int
    cell_width_in: float
    cell_height_in: float
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    clip_bounds: RectBounds | None = None
    _clipped_cells: dict[str, list[Point]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("TumblerGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0 or self.cell_height_in <= 0:
            raise ValueError("TumblerGrid cell dimensions must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            w = self.cell_width_in
            h = self.cell_height_in
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
            col_min = math.floor((rx0 - self.origin_x_in) / w) - 1
            col_max = math.ceil((rx1 - self.origin_x_in) / w) + 1
            row_min = math.floor((ry0 - self.origin_y_in) / h) - 1
            row_max = math.ceil((ry1 - self.origin_y_in) / h) + 1
            cells: dict[str, list[Point]] = {}
            for row in range(row_min, row_max + 1):
                for col in range(col_min, col_max + 1):
                    clipped = clip_polygon_to_convex(self._raw_polygon(col, row), clip_poly)
                    if len(clipped) >= 3 and abs(polygon_signed_area(clipped)) > 1e-3:
                        cells[f"{col},{row}"] = clipped
            object.__setattr__(self, "_clipped_cells", cells)

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> TumblerGrid:
        if spec.grid_type != "tumbler":
            raise ValueError(f"Expected grid_type='tumbler', got {spec.grid_type!r}.")
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            cell_width_in=spec.cell_width_in,
            cell_height_in=spec.cell_height_in,
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            clip_bounds=_resolve_clip_bounds(spec, canvas_bounds),
        )

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self.clip_bounds) if self.clip_bounds is not None else None

    def _raw_polygon(self, col: int, row: int) -> list[Point]:
        w = self.cell_width_in
        h = self.cell_height_in
        half_w = w * 0.5
        delta = w * 0.175  # narrow base = 0.65*w, wide base = 1.35*w
        xc = self.origin_x_in + (col + 0.5) * w
        y_top = self.origin_y_in + row * h
        y_bot = y_top + h
        if (col + row) % 2 == 0:
            # Upright tumbler (narrow top, wide bottom)
            return [
                (xc - half_w + delta, y_top),
                (xc + half_w - delta, y_top),
                (xc + half_w + delta, y_bot),
                (xc - half_w - delta, y_bot),
            ]
        # Inverted tumbler (wide top, narrow bottom)
        return [
            (xc - half_w - delta, y_top),
            (xc + half_w + delta, y_top),
            (xc + half_w - delta, y_bot),
            (xc - half_w + delta, y_bot),
        ]

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped tumbler grid.")
            col, row = _parse_int_pair(cell_key, "tumbler")
            return self._raw_polygon(col, row)
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "tumbler")
        return self._raw_polygon(col, row)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped tumbler grid.")
            return list(self._clipped_cells[cell_key])
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "tumbler")
        return self._raw_polygon(col, row)

    def cell_at_point(self, x: float, y: float) -> str | None:
        if self.clip_bounds is not None:
            if not _point_in_bounds(x, y, self.clip_bounds):
                return None
            for key, poly in self._clipped_cells.items():
                if point_in_polygon((x, y), poly):
                    return key
            return None
        for key in self.all_cell_keys():
            if point_in_polygon((x, y), self.cell_polygon(key)):
                return key
        return None

    def all_cell_keys(self) -> list[str]:
        if self.clip_bounds is not None:
            return list(self._clipped_cells.keys())
        return [f"{col},{row}" for row in range(self.rows) for col in range(self.cols)]

    def bounds_in(self) -> RectBounds:
        if self.clip_bounds is not None:
            return self.clip_bounds
        return _bounds_from_polygons(
            [self.cell_polygon(k) for k in self.all_cell_keys()],
            self.origin_x_in,
            self.origin_y_in,
        )
