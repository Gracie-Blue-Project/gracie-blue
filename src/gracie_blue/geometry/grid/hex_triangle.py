from __future__ import annotations

import math
from dataclasses import dataclass, field

from gracie_blue.geometry.block_builder import point_in_polygon
from gracie_blue.geometry.grid.base import (
    _bounds_from_polygons,
    _parse_col_row_key,
    _parse_int_pair,
    _point_in_bounds,
    _rect_to_polygon,
    _resolve_clip_bounds,
    clip_polygon_to_convex,
)
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import GridSpec, RectBounds


@dataclass(frozen=True)
class HexGrid:
    """Pointy-top or flat-top hexagon tessellation (cell_width_in = flat-to-flat span)."""

    cols: int
    rows: int
    cell_width_in: float
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    clip_bounds: RectBounds | None = None
    orientation: str = "pointy"
    _clipped_cells: dict[str, list[Point]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    @property
    def is_flat_top(self) -> bool:
        return self.orientation == "flat"

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("HexGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0:
            raise ValueError("HexGrid cell_width_in must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            w = self.cell_width_in
            r = self.radius_in
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
            if self.is_flat_top:
                col_step = 1.5 * r
                col_min = math.floor((rx0 - self.origin_x_in - r) / col_step) - 2
                col_max = math.ceil((rx1 - self.origin_x_in) / col_step) + 2
                row_min = math.floor((ry0 - self.origin_y_in) / w) - 2
                row_max = math.ceil((ry1 - self.origin_y_in) / w) + 2
            else:
                row_step = 1.5 * r
                row_min = math.floor((ry0 - self.origin_y_in - r) / row_step) - 2
                row_max = math.ceil((ry1 - self.origin_y_in) / row_step) + 2
                col_min = math.floor((rx0 - self.origin_x_in) / w) - 2
                col_max = math.ceil((rx1 - self.origin_x_in) / w) + 2
            cells: dict[str, list[Point]] = {}
            for row in range(row_min, row_max + 1):
                for col in range(col_min, col_max + 1):
                    clipped = clip_polygon_to_convex(self._raw_polygon(col, row), clip_poly)
                    if clipped:
                        cells[f"{col},{row}"] = clipped
            object.__setattr__(self, "_clipped_cells", cells)

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> HexGrid:
        if spec.grid_type != "hex":
            raise ValueError(f"Expected grid_type='hex', got {spec.grid_type!r}.")
        orient = "flat" if spec.orientation == "flat" else "pointy"
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            cell_width_in=spec.cell_width_in,
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            clip_bounds=_resolve_clip_bounds(spec, canvas_bounds),
            orientation=orient,
        )

    @property
    def radius_in(self) -> float:
        return self.cell_width_in / math.sqrt(3.0)

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self.clip_bounds) if self.clip_bounds is not None else None

    def _raw_polygon(self, col: int, row: int) -> list[Point]:
        w = self.cell_width_in
        r = self.radius_in
        if self.is_flat_top:
            cx = self.origin_x_in + r + col * (1.5 * r)
            cy = self.origin_y_in + w / 2.0 + row * w + (w / 2.0 if col % 2 != 0 else 0.0)
            return [
                (
                    cx + r * math.cos(math.radians(deg)),
                    cy + r * math.sin(math.radians(deg)),
                )
                for deg in (0, 60, 120, 180, 240, 300)
            ]
        cx = self.origin_x_in + w / 2.0 + col * w + (w / 2.0 if row % 2 != 0 else 0.0)
        cy = self.origin_y_in + r + row * (1.5 * r)
        return [
            (
                cx + r * math.cos(math.radians(deg)),
                cy + r * math.sin(math.radians(deg)),
            )
            for deg in (-90, -30, 30, 90, 150, 210)
        ]

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped hex grid.")
            col, row = _parse_int_pair(cell_key, "hex")
            return self._raw_polygon(col, row)
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "hex")
        return self._raw_polygon(col, row)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped hex grid.")
            return list(self._clipped_cells[cell_key])
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "hex")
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
class TriangleGrid:
    """Alternating triangle tessellation (horizontal Up/Down or vertical Left/Right)."""

    cols: int
    rows: int
    cell_width_in: float
    cell_height_in: float
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    clip_bounds: RectBounds | None = None
    orientation: str = "horizontal"
    _clipped_cells: dict[str, list[Point]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    @property
    def is_vertical(self) -> bool:
        return self.orientation == "vertical"

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("TriangleGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0 or self.cell_height_in <= 0:
            raise ValueError("TriangleGrid cell dimensions must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
            if self.is_vertical:
                half_base = self.cell_width_in / 2.0
                strip_w = self.cell_height_in
                col_min = math.floor((rx0 - self.origin_x_in) / strip_w) - 1
                col_max = math.ceil((rx1 - self.origin_x_in) / strip_w) + 1
                row_min = math.floor((ry0 - self.origin_y_in) / half_base) - 2
                row_max = math.ceil((ry1 - self.origin_y_in) / half_base) + 1
            else:
                half_w = self.cell_width_in / 2.0
                row_min = math.floor((ry0 - self.origin_y_in) / self.cell_height_in) - 1
                row_max = math.ceil((ry1 - self.origin_y_in) / self.cell_height_in) + 1
                col_min = math.floor((rx0 - self.origin_x_in) / half_w) - 2
                col_max = math.ceil((rx1 - self.origin_x_in) / half_w) + 1
            cells: dict[str, list[Point]] = {}
            for row in range(row_min, row_max + 1):
                for col in range(col_min, col_max + 1):
                    clipped = clip_polygon_to_convex(self._raw_polygon(col, row), clip_poly)
                    if clipped:
                        cells[f"{col},{row}"] = clipped
            object.__setattr__(self, "_clipped_cells", cells)

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> TriangleGrid:
        if spec.grid_type != "triangle":
            raise ValueError(f"Expected grid_type='triangle', got {spec.grid_type!r}.")
        orient = "vertical" if spec.orientation == "vertical" else "horizontal"
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            cell_width_in=spec.cell_width_in,
            cell_height_in=spec.cell_height_in,
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            clip_bounds=_resolve_clip_bounds(spec, canvas_bounds),
            orientation=orient,
        )

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self.clip_bounds) if self.clip_bounds is not None else None

    def _raw_polygon(self, col: int, row: int) -> list[Point]:
        if self.is_vertical:
            half_base = self.cell_width_in / 2.0
            x_left = self.origin_x_in + col * self.cell_height_in
            x_right = x_left + self.cell_height_in
            y_top = self.origin_y_in + row * half_base
            y_mid = y_top + half_base
            y_bot = y_top + self.cell_width_in
            if (col + row) % 2 == 0:
                return [(x_right, y_mid), (x_left, y_bot), (x_left, y_top)]
            return [(x_left, y_mid), (x_right, y_top), (x_right, y_bot)]
        half_w = self.cell_width_in / 2.0
        x_left = self.origin_x_in + col * half_w
        x_mid = x_left + half_w
        x_right = x_left + self.cell_width_in
        y_top = self.origin_y_in + row * self.cell_height_in
        y_bot = y_top + self.cell_height_in
        if (col + row) % 2 == 0:
            return [(x_mid, y_top), (x_right, y_bot), (x_left, y_bot)]
        return [(x_left, y_top), (x_right, y_top), (x_mid, y_bot)]

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped triangle grid.")
            col, row = _parse_int_pair(cell_key, "triangle")
            return self._raw_polygon(col, row)
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "triangle")
        return self._raw_polygon(col, row)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped triangle grid.")
            return list(self._clipped_cells[cell_key])
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "triangle")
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
