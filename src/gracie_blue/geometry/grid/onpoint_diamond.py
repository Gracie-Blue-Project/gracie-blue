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
class OnPointGrid:
    """Quilt blocks set on-point (squares of side cell_width_in rotated 45 degrees)."""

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
            raise ValueError("OnPointGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0:
            raise ValueError("OnPointGrid cell_width_in must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            diag = self.diagonal_in
            half_d = diag / 2.0
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
            row_min = math.floor((ry0 - self.origin_y_in) / half_d) - 2
            row_max = math.ceil((ry1 - self.origin_y_in) / half_d) + 1
            col_min = math.floor((rx0 - self.origin_x_in) / diag) - 2
            col_max = math.ceil((rx1 - self.origin_x_in) / diag) + 1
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
    ) -> OnPointGrid:
        if spec.grid_type != "on_point":
            raise ValueError(f"Expected grid_type='on_point', got {spec.grid_type!r}.")
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            cell_width_in=spec.cell_width_in,
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            clip_bounds=_resolve_clip_bounds(spec, canvas_bounds),
        )

    @property
    def diagonal_in(self) -> float:
        return self.cell_width_in * math.sqrt(2.0)

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self.clip_bounds) if self.clip_bounds is not None else None

    def _raw_polygon(self, col: int, row: int) -> list[Point]:
        diag = self.diagonal_in
        half_d = diag / 2.0
        cx = self.origin_x_in + half_d + col * diag + (half_d if row % 2 != 0 else 0.0)
        cy = self.origin_y_in + half_d + row * half_d
        return [
            (cx, cy - half_d),
            (cx + half_d, cy),
            (cx, cy + half_d),
            (cx - half_d, cy),
        ]

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped on_point grid.")
            col, row = _parse_int_pair(cell_key, "on_point")
            return self._raw_polygon(col, row)
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "on_point")
        return self._raw_polygon(col, row)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped on_point grid.")
            return list(self._clipped_cells[cell_key])
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "on_point")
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
class DiamondGrid:
    """Tessellated diamond grid with horizontal cell_width_in and vertical cell_height_in."""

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
            raise ValueError("DiamondGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0 or self.cell_height_in <= 0:
            raise ValueError("DiamondGrid cell dimensions must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            half_h = self.cell_height_in / 2.0
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
            row_min = math.floor((ry0 - self.origin_y_in) / half_h) - 2
            row_max = math.ceil((ry1 - self.origin_y_in) / half_h) + 1
            col_min = math.floor((rx0 - self.origin_x_in) / self.cell_width_in) - 2
            col_max = math.ceil((rx1 - self.origin_x_in) / self.cell_width_in) + 1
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
    ) -> DiamondGrid:
        if spec.grid_type != "diamond":
            raise ValueError(f"Expected grid_type='diamond', got {spec.grid_type!r}.")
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
        half_w = self.cell_width_in / 2.0
        half_h = self.cell_height_in / 2.0
        cx = (
            self.origin_x_in
            + half_w
            + col * self.cell_width_in
            + (half_w if row % 2 != 0 else 0.0)
        )
        cy = self.origin_y_in + half_h + row * half_h
        return [
            (cx, cy - half_h),
            (cx + half_w, cy),
            (cx, cy + half_h),
            (cx - half_w, cy),
        ]

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped diamond grid.")
            col, row = _parse_int_pair(cell_key, "diamond")
            return self._raw_polygon(col, row)
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "diamond")
        return self._raw_polygon(col, row)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped diamond grid.")
            return list(self._clipped_cells[cell_key])
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "diamond")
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
