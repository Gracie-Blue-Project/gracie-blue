from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from gracie_blue.geometry.block_builder import point_in_polygon, polygon_signed_area
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import FloatingBlock, GridSpec, RectBounds

GRID_TYPES: tuple[str, ...] = (
    "square",
    "on_point",
    "modular",
    "hex",
    "diamond",
    "triangle",
    "wedding_ring",
)

BLOCK_GRID_TYPES: frozenset[str] = frozenset({"square", "on_point", "modular"})
FABRIC_ONLY_GRID_TYPES: frozenset[str] = frozenset(
    {"hex", "diamond", "triangle", "wedding_ring"}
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


@dataclass(frozen=True)
class SashingPiece:
    """Single non-overlapping sashing strip or cornerstone polygon on a SquareGrid."""

    part: Literal["strip", "cornerstone"]
    points: list[Point]
    fabric_id: str | None


@dataclass(frozen=True)
class SquareGrid:
    """Rectangular/square tessellated grid using 'col,row' cell keys (with optional sashing)."""

    cols: int
    rows: int
    cell_width_in: float
    cell_height_in: float
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    sashing_width_in: float = 0.0
    sashing_outer_edges: bool = False

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("SquareGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0 or self.cell_height_in <= 0:
            raise ValueError("SquareGrid cell dimensions must be positive.")
        if self.sashing_width_in < 0:
            raise ValueError("SquareGrid sashing_width_in must be non-negative.")

    @classmethod
    def from_spec(cls, spec: GridSpec) -> SquareGrid:
        if spec.grid_type != "square":
            raise ValueError(f"Expected grid_type='square', got {spec.grid_type!r}.")
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            cell_width_in=spec.cell_width_in,
            cell_height_in=spec.cell_height_in,
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            sashing_width_in=spec.sashing_width_in,
            sashing_outer_edges=spec.sashing_outer_edges,
        )

    def clip_polygon(self) -> list[Point] | None:
        return None

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        return self.cell_polygon(cell_key)

    def cell_polygon(self, cell_key: str) -> list[Point]:
        col, row = _parse_col_row_key(cell_key, self.cols, self.rows, "square")
        s = self.sashing_width_in
        outer = s if self.sashing_outer_edges else 0.0
        x0 = self.origin_x_in + outer + col * (self.cell_width_in + s)
        y0 = self.origin_y_in + outer + row * (self.cell_height_in + s)
        x1 = x0 + self.cell_width_in
        y1 = y0 + self.cell_height_in
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    def cell_at_point(self, x: float, y: float) -> str | None:
        s = self.sashing_width_in
        outer = s if self.sashing_outer_edges else 0.0
        dx = x - (self.origin_x_in + outer)
        dy = y - (self.origin_y_in + outer)
        if dx < 0.0 or dy < 0.0:
            return None
        stride_x = self.cell_width_in + s
        stride_y = self.cell_height_in + s
        col = math.floor(dx / stride_x)
        row = math.floor(dy / stride_y)
        if not (0 <= col < self.cols and 0 <= row < self.rows):
            return None
        # Exclude clicks that fall inside a sashing gap between cells
        local_x = dx - col * stride_x
        local_y = dy - row * stride_y
        if local_x > self.cell_width_in + 1e-9 or local_y > self.cell_height_in + 1e-9:
            return None
        return f"{col},{row}"

    def all_cell_keys(self) -> list[str]:
        return [f"{col},{row}" for row in range(self.rows) for col in range(self.cols)]

    def bounds_in(self) -> RectBounds:
        s = self.sashing_width_in
        v_count = (self.cols + 1) if self.sashing_outer_edges else max(0, self.cols - 1)
        h_count = (self.rows + 1) if self.sashing_outer_edges else max(0, self.rows - 1)
        return RectBounds(
            x=self.origin_x_in,
            y=self.origin_y_in,
            width=self.cols * self.cell_width_in + v_count * s,
            height=self.rows * self.cell_height_in + h_count * s,
        )


def build_sashing_pieces(spec: GridSpec) -> list[SashingPiece]:
    """Generate non-overlapping sashing strips and cornerstones for a SquareGrid."""
    if spec.grid_type != "square" or spec.sashing_width_in <= 1e-9:
        return []

    s = spec.sashing_width_in
    cw = spec.cell_width_in
    ch = spec.cell_height_in
    ox = spec.origin_x_in
    oy = spec.origin_y_in
    outer = s if spec.sashing_outer_edges else 0.0

    # Column cell x-ranges and row cell y-ranges
    cell_xs = [
        (ox + outer + c * (cw + s), ox + outer + c * (cw + s) + cw)
        for c in range(spec.cols)
    ]
    cell_ys = [
        (oy + outer + r * (ch + s), oy + outer + r * (ch + s) + ch)
        for r in range(spec.rows)
    ]

    # Vertical sashing x-ranges & horizontal sashing y-ranges
    v_gaps: list[tuple[float, float]] = []
    if spec.sashing_outer_edges:
        v_gaps.append((ox, ox + s))
    for c in range(spec.cols - 1):
        gx0 = cell_xs[c][1]
        v_gaps.append((gx0, gx0 + s))
    if spec.sashing_outer_edges:
        gx0 = cell_xs[-1][1]
        v_gaps.append((gx0, gx0 + s))

    h_gaps: list[tuple[float, float]] = []
    if spec.sashing_outer_edges:
        h_gaps.append((oy, oy + s))
    for r in range(spec.rows - 1):
        gy0 = cell_ys[r][1]
        h_gaps.append((gy0, gy0 + s))
    if spec.sashing_outer_edges:
        gy0 = cell_ys[-1][1]
        h_gaps.append((gy0, gy0 + s))

    strip_fab = spec.sashing_fabric_id
    corner_fab = spec.sashing_cornerstone_fabric_id or strip_fab
    pieces: list[SashingPiece] = []

    if spec.sashing_cornerstones:
        # Vertical strips alongside each cell row
        for vx0, vx1 in v_gaps:
            for cy0, cy1 in cell_ys:
                pieces.append(
                    SashingPiece(
                        part="strip",
                        points=[(vx0, cy0), (vx1, cy0), (vx1, cy1), (vx0, cy1)],
                        fabric_id=strip_fab,
                    )
                )
        # Horizontal strips alongside each cell col
        for hy0, hy1 in h_gaps:
            for cx0, cx1 in cell_xs:
                pieces.append(
                    SashingPiece(
                        part="strip",
                        points=[(cx0, hy0), (cx1, hy0), (cx1, hy1), (cx0, hy1)],
                        fabric_id=strip_fab,
                    )
                )
        # Distinct cornerstone squares at every (v_gap, h_gap) intersection
        for vx0, vx1 in v_gaps:
            for hy0, hy1 in h_gaps:
                pieces.append(
                    SashingPiece(
                        part="cornerstone",
                        points=[(vx0, hy0), (vx1, hy0), (vx1, hy1), (vx0, hy1)],
                        fabric_id=corner_fab,
                    )
                )
    else:
        # Full-width horizontal sashing rows + segmented vertical strips between rows (zero overlap)
        total_w = SquareGrid.from_spec(spec).bounds_in().width
        for hy0, hy1 in h_gaps:
            pieces.append(
                SashingPiece(
                    part="strip",
                    points=[(ox, hy0), (ox + total_w, hy0), (ox + total_w, hy1), (ox, hy1)],
                    fabric_id=strip_fab,
                )
            )
        for vx0, vx1 in v_gaps:
            for cy0, cy1 in cell_ys:
                pieces.append(
                    SashingPiece(
                        part="strip",
                        points=[(vx0, cy0), (vx1, cy0), (vx1, cy1), (vx0, cy1)],
                        fabric_id=strip_fab,
                    )
                )

    return pieces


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


@dataclass(frozen=True)
class HexGrid:
    """Pointy-top hexagon tessellation where cell_width_in is the flat-to-flat width."""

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
            raise ValueError("HexGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0:
            raise ValueError("HexGrid cell_width_in must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            w = self.cell_width_in
            r = self.radius_in
            row_step = 1.5 * r
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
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
        return self.cell_width_in / math.sqrt(3.0)

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self.clip_bounds) if self.clip_bounds is not None else None

    def _raw_polygon(self, col: int, row: int) -> list[Point]:
        w = self.cell_width_in
        r = self.radius_in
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
    """Alternating upright/inverted triangle tessellation (Thousand Pyramids style)."""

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
            raise ValueError("TriangleGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0 or self.cell_height_in <= 0:
            raise ValueError("TriangleGrid cell dimensions must be positive.")
        if self.clip_bounds is not None:
            clip_poly = _rect_to_polygon(self.clip_bounds)
            half_w = self.cell_width_in / 2.0
            rx0, ry0 = self.clip_bounds.x, self.clip_bounds.y
            rx1, ry1 = rx0 + self.clip_bounds.width, ry0 + self.clip_bounds.height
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


def _quad_bezier_pts(
    p0: Point,
    ctrl: Point,
    p1: Point,
    t0: float = 0.0,
    t1: float = 1.0,
    steps: int = 6,
) -> list[Point]:
    """Sample a quadratic Bezier curve cleanly from t0 to t1 inclusive."""
    pts: list[Point] = []
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * (i / steps)
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2.0 * mt * t * ctrl[0] + t * t * p1[0]
        y = mt * mt * p0[1] + 2.0 * mt * t * ctrl[1] + t * t * p1[1]
        pts.append((x, y))
    return pts


@dataclass(frozen=True)
class WeddingRingGrid:
    """Double Wedding Ring tessellation: interlocking pieced arcs, cornerstones, melons & centers.

    Each periodic ring unit has spacing cell_width_in and cleanly partitions the quilt plane
    with zero gaps and zero overlaps into:
      - Cornerstones ('x:c,r')
      - Horizontal/Vertical Melons ('mh:c,r', 'mv:c,r')
      - 3-wedge Pieced Ring Arcs ('aht:c,r:w', 'ahb:c,r:w', 'avl:c,r:w', 'avr:c,r:w')
      - Curved Pillow Centers ('c:c,r')
    """

    cols: int
    rows: int
    cell_width_in: float
    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    clip_bounds: RectBounds | None = None
    _raw_cells: dict[str, list[Point]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _clipped_cells: dict[str, list[Point]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if self.cols < 1 or self.rows < 1:
            raise ValueError("WeddingRingGrid cols and rows must be >= 1.")
        if self.cell_width_in <= 0:
            raise ValueError("WeddingRingGrid cell_width_in must be positive.")

        s = self.cell_width_in
        ox = self.origin_x_in
        oy = self.origin_y_in
        k = 0.11 * s  # Cornerstone half-size (0.22*S square)
        bulge_in = 0.085 * s  # Melon inner half-bulge
        bulge_out = 0.125 * s  # Extra outer arc bow beyond k
        wedges = 3
        sub = 4  # Curve segments per wedge

        if self.clip_bounds is not None:
            b = self.clip_bounds
            c_min = math.floor((b.x - ox) / s) - 1
            c_max = math.ceil((b.x + b.width - ox) / s)
            r_min = math.floor((b.y - oy) / s) - 1
            r_max = math.ceil((b.y + b.height - oy) / s)
            clip_rect = _rect_to_polygon(b)
        else:
            c_min, c_max = 0, self.cols - 1
            r_min, r_max = 0, self.rows - 1
            clip_rect = None

        raw_map: dict[str, list[Point]] = {}
        clipped_map: dict[str, list[Point]] = {}

        def _register(key: str, poly: list[Point]) -> None:
            if len(poly) < 3 or abs(polygon_signed_area(poly)) <= 1e-6:
                return
            if polygon_signed_area(poly) < 0:
                poly = list(reversed(poly))
            if clip_rect is not None:
                clipped = clip_polygon_to_convex(poly, clip_rect)
                if len(clipped) >= 3 and abs(polygon_signed_area(clipped)) > 1e-4:
                    raw_map[key] = poly
                    clipped_map[key] = clipped
            else:
                raw_map[key] = poly

        def _h_arcs(c: int, r: int) -> tuple[
            tuple[Point, Point, Point],
            tuple[Point, Point, Point],
            tuple[Point, Point, Point],
            tuple[Point, Point, Point],
        ]:
            x0 = ox + c * s + k
            x1 = ox + (c + 1) * s - k
            xm = 0.5 * (x0 + x1)
            y = oy + r * s
            in_top = ((x0, y), (xm, y - 2.0 * bulge_in), (x1, y))
            in_bot = ((x0, y), (xm, y + 2.0 * bulge_in), (x1, y))
            out_top = ((x0, y - k), (xm, y - k - 2.0 * bulge_out), (x1, y - k))
            out_bot = ((x0, y + k), (xm, y + k + 2.0 * bulge_out), (x1, y + k))
            return (in_top, in_bot, out_top, out_bot)

        def _v_arcs(c: int, r: int) -> tuple[
            tuple[Point, Point, Point],
            tuple[Point, Point, Point],
            tuple[Point, Point, Point],
            tuple[Point, Point, Point],
        ]:
            y0 = oy + r * s + k
            y1 = oy + (r + 1) * s - k
            ym = 0.5 * (y0 + y1)
            x = ox + c * s
            in_left = ((x, y0), (x - 2.0 * bulge_in, ym), (x, y1))
            in_right = ((x, y0), (x + 2.0 * bulge_in, ym), (x, y1))
            out_left = ((x - k, y0), (x - k - 2.0 * bulge_out, ym), (x - k, y1))
            out_right = ((x + k, y0), (x + k + 2.0 * bulge_out, ym), (x + k, y1))
            return (in_left, in_right, out_left, out_right)

        # 1. Cornerstones at every lattice vertex
        for r in range(r_min, r_max + 2):
            for c in range(c_min, c_max + 2):
                vx = ox + c * s
                vy = oy + r * s
                _register(
                    f"x:{c},{r}",
                    [(vx - k, vy - k), (vx + k, vy - k), (vx + k, vy + k), (vx - k, vy + k)],
                )

        # 2. Horizontal melons + upper/lower pieced arc wedges along horizontal lattice edges
        for r in range(r_min, r_max + 2):
            for c in range(c_min, c_max + 1):
                in_top, in_bot, out_top, out_bot = _h_arcs(c, r)
                top_pts = _quad_bezier_pts(*in_top, 0.0, 1.0, wedges * sub)
                bot_pts = _quad_bezier_pts(*in_bot, 0.0, 1.0, wedges * sub)
                _register(f"mh:{c},{r}", [*top_pts, *reversed(bot_pts[1:-1])])

                for w in range(wedges):
                    t0, t1 = w / wedges, (w + 1) / wedges
                    ot = _quad_bezier_pts(*out_top, t0, t1, sub)
                    it = _quad_bezier_pts(*in_top, t0, t1, sub)
                    _register(f"aht:{c},{r}:{w}", [*ot, *reversed(it)])

                    ib = _quad_bezier_pts(*in_bot, t0, t1, sub)
                    ob = _quad_bezier_pts(*out_bot, t0, t1, sub)
                    _register(f"ahb:{c},{r}:{w}", [*ib, *reversed(ob)])

        # 3. Vertical melons + left/right pieced arc wedges along vertical lattice edges
        for r in range(r_min, r_max + 1):
            for c in range(c_min, c_max + 2):
                in_left, in_right, out_left, out_right = _v_arcs(c, r)
                left_pts = _quad_bezier_pts(*in_left, 0.0, 1.0, wedges * sub)
                right_pts = _quad_bezier_pts(*in_right, 0.0, 1.0, wedges * sub)
                _register(f"mv:{c},{r}", [*right_pts, *reversed(left_pts[1:-1])])

                for w in range(wedges):
                    t0, t1 = w / wedges, (w + 1) / wedges
                    il = _quad_bezier_pts(*in_left, t0, t1, sub)
                    ol = _quad_bezier_pts(*out_left, t0, t1, sub)
                    _register(f"avl:{c},{r}:{w}", [*il, *reversed(ol)])

                    or_pts = _quad_bezier_pts(*out_right, t0, t1, sub)
                    ir_pts = _quad_bezier_pts(*in_right, t0, t1, sub)
                    _register(f"avr:{c},{r}:{w}", [*or_pts, *reversed(ir_pts)])

        # 4. Curved 4-sided pillow Centers inside each lattice square (c, r)
        full_steps = wedges * sub
        for r in range(r_min, r_max + 1):
            for c in range(c_min, c_max + 1):
                _, _, _, top_edge = _h_arcs(c, r)
                _, _, bot_edge, _ = _h_arcs(c, r + 1)
                _, _, _, left_edge = _v_arcs(c, r)
                _, _, right_edge, _ = _v_arcs(c + 1, r)

                top_pts = _quad_bezier_pts(*top_edge, 0.0, 1.0, full_steps)
                right_pts = _quad_bezier_pts(*right_edge, 0.0, 1.0, full_steps)
                bot_pts = _quad_bezier_pts(*bot_edge, 0.0, 1.0, full_steps)
                left_pts = _quad_bezier_pts(*left_edge, 0.0, 1.0, full_steps)

                center_poly = [
                    *top_pts,
                    *right_pts[1:],
                    *list(reversed(bot_pts))[1:],
                    *list(reversed(left_pts))[1:-1],
                ]
                _register(f"c:{c},{r}", center_poly)

        object.__setattr__(self, "_raw_cells", raw_map)
        object.__setattr__(self, "_clipped_cells", clipped_map)

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> WeddingRingGrid:
        if spec.grid_type != "wedding_ring":
            raise ValueError(f"Expected grid_type='wedding_ring', got {spec.grid_type!r}.")
        return cls(
            cols=spec.cols,
            rows=spec.rows,
            cell_width_in=spec.cell_width_in,
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            clip_bounds=_resolve_clip_bounds(spec, canvas_bounds),
        )

    def clip_polygon(self) -> list[Point] | None:
        return _rect_to_polygon(self.clip_bounds) if self.clip_bounds is not None else None

    def unclipped_cell_polygon(self, cell_key: str) -> list[Point]:
        if cell_key not in self._raw_cells:
            raise KeyError(f"Cell key {cell_key!r} not found in wedding_ring grid.")
        return list(self._raw_cells[cell_key])

    def cell_polygon(self, cell_key: str) -> list[Point]:
        if self.clip_bounds is not None:
            if cell_key not in self._clipped_cells:
                raise KeyError(f"Cell key {cell_key!r} is outside clipped wedding_ring grid.")
            return list(self._clipped_cells[cell_key])
        return self.unclipped_cell_polygon(cell_key)

    def cell_at_point(self, x: float, y: float) -> str | None:
        if self.clip_bounds is not None:
            if not _point_in_bounds(x, y, self.clip_bounds):
                return None
            for key, poly in self._clipped_cells.items():
                if point_in_polygon((x, y), poly):
                    return key
            return None
        for key, poly in self._raw_cells.items():
            if point_in_polygon((x, y), poly):
                return key
        return None

    def all_cell_keys(self) -> list[str]:
        if self.clip_bounds is not None:
            return list(self._clipped_cells.keys())
        return list(self._raw_cells.keys())

    def bounds_in(self) -> RectBounds:
        if self.clip_bounds is not None:
            return self.clip_bounds
        return _bounds_from_polygons(
            list(self._raw_cells.values()),
            self.origin_x_in,
            self.origin_y_in,
        )


@dataclass(frozen=True)
class ModularSnapGuide:
    """Visual magnetic snap guide line (vertical or horizontal) in quilt inches."""

    orientation: Literal["v", "h"]
    pos_in: float


@dataclass
class ModularGrid:
    """Open quilt design wall holding individually sized blocks with magnetic seam snapping."""

    origin_x_in: float = 0.0
    origin_y_in: float = 0.0
    width_in: float = 48.0
    height_in: float = 48.0
    snap_blocks_together: bool = True
    snap_increment_in: float = 1.0

    @classmethod
    def from_spec(
        cls,
        spec: GridSpec,
        *,
        canvas_bounds: RectBounds | None = None,
    ) -> ModularGrid:
        clip = _resolve_clip_bounds(spec, canvas_bounds)
        if clip is not None and clip.width > 0 and clip.height > 0:
            return cls(
                origin_x_in=clip.x,
                origin_y_in=clip.y,
                width_in=clip.width,
                height_in=clip.height,
                snap_blocks_together=spec.snap_blocks_together,
                snap_increment_in=spec.snap_increment_in,
            )
        return cls(
            origin_x_in=spec.origin_x_in,
            origin_y_in=spec.origin_y_in,
            width_in=spec.cols * spec.cell_width_in,
            height_in=spec.rows * spec.cell_height_in,
            snap_blocks_together=spec.snap_blocks_together,
            snap_increment_in=spec.snap_increment_in,
        )

    def bounds_in(self) -> RectBounds:
        return RectBounds(
            x=self.origin_x_in,
            y=self.origin_y_in,
            width=self.width_in,
            height=self.height_in,
        )

    def cell_polygon(self, cell_key: str) -> list[Point]:
        raise KeyError(f"ModularGrid uses modular_blocks instead of fixed cell {cell_key!r}.")

    def cell_at_point(self, x: float, y: float) -> str | None:
        return None

    def all_cell_keys(self) -> list[str]:
        return []


def snap_modular_block_size(
    width_in: float,
    height_in: float,
    *,
    snap_enabled: bool = True,
    snap_increment_in: float = 1.0,
    min_size_in: float = 1.0,
) -> tuple[float, float]:
    """Snap a modular block's finished width and height to clean inch increments when enabled."""
    if not snap_enabled or snap_increment_in <= 0:
        return (max(min_size_in, round(width_in, 3)), max(min_size_in, round(height_in, 3)))
    inc = float(snap_increment_in)
    sw = max(min_size_in, round(round(width_in / inc) * inc, 3))
    sh = max(min_size_in, round(round(height_in / inc) * inc, 3))
    return (sw, sh)


def snap_modular_block_position(
    center_x_in: float,
    center_y_in: float,
    width_in: float,
    height_in: float,
    existing_blocks: Sequence[FloatingBlock],
    *,
    bounds: RectBounds | None = None,
    snap_enabled: bool = True,
    snap_increment_in: float = 1.0,
    tolerance_in: float = 0.85,
    ignore_block_id: str | None = None,
) -> tuple[float, float, list[ModularSnapGuide]]:
    """Snap a modular block's center so its edges align seam-flush with neighbors or grid.

    When ``snap_enabled`` is False, returns the exact raw coordinates with no snap guides.
    """
    if not snap_enabled:
        return (center_x_in, center_y_in, [])

    hw = width_in / 2.0
    hh = height_in / 2.0
    left = center_x_in - hw
    right = center_x_in + hw
    top = center_y_in - hh
    bottom = center_y_in + hh

    x_targets: list[float] = []
    y_targets: list[float] = []

    if bounds is not None and bounds.width > 0 and bounds.height > 0:
        x_targets.extend(
            [bounds.x, bounds.x + bounds.width / 2.0, bounds.x + bounds.width]
        )
        y_targets.extend(
            [bounds.y, bounds.y + bounds.height / 2.0, bounds.y + bounds.height]
        )

    for other in existing_blocks:
        if ignore_block_id is not None and other.id == ignore_block_id:
            continue
        ow, oh = other.footprint_size_in()
        ohw = ow / 2.0
        ohh = oh / 2.0
        x_targets.extend([other.x_in - ohw, other.x_in, other.x_in + ohw])
        y_targets.extend([other.y_in - ohh, other.y_in, other.y_in + ohh])

    # Find closest vertical (X) edge/center snap within tolerance
    best_dx: float | None = None
    best_x_guide: float | None = None
    for edge_val in (left, center_x_in, right):
        for target in x_targets:
            delta = target - edge_val
            if abs(delta) <= tolerance_in:
                if best_dx is None or abs(delta) < abs(best_dx):
                    best_dx = delta
                    best_x_guide = target

    # Find closest horizontal (Y) edge/center snap within tolerance
    best_dy: float | None = None
    best_y_guide: float | None = None
    for edge_val in (top, center_y_in, bottom):
        for target in y_targets:
            delta = target - edge_val
            if abs(delta) <= tolerance_in:
                if best_dy is None or abs(delta) < abs(best_dy):
                    best_dy = delta
                    best_y_guide = target

    guides: list[ModularSnapGuide] = []
    inc = max(0.25, float(snap_increment_in))
    origin_x = bounds.x if bounds is not None else 0.0
    origin_y = bounds.y if bounds is not None else 0.0

    if best_dx is not None and best_x_guide is not None:
        snapped_cx = center_x_in + best_dx
        guides.append(ModularSnapGuide("v", best_x_guide))
    else:
        # Snap left edge cleanly onto the increment grid
        snapped_left = origin_x + round((left - origin_x) / inc) * inc
        snapped_cx = snapped_left + hw

    if best_dy is not None and best_y_guide is not None:
        snapped_cy = center_y_in + best_dy
        guides.append(ModularSnapGuide("h", best_y_guide))
    else:
        snapped_top = origin_y + round((top - origin_y) / inc) * inc
        snapped_cy = snapped_top + hh

    return (round(snapped_cx, 4), round(snapped_cy, 4), guides)


def create_grid_geometry(
    spec: GridSpec,
    *,
    canvas_bounds: RectBounds | None = None,
) -> GridGeometry:
    """Factory that constructs the appropriate GridGeometry for a GridSpec."""
    if spec.grid_type == "square":
        return SquareGrid.from_spec(spec)
    if spec.grid_type == "on_point":
        return OnPointGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "modular":
        return ModularGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "hex":
        return HexGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "diamond":
        return DiamondGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "triangle":
        return TriangleGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "wedding_ring":
        return WeddingRingGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    raise ValueError(f"Unsupported grid_type: {spec.grid_type!r}.")


def grid_bounds_in(
    spec: GridSpec,
    *,
    canvas_bounds: RectBounds | None = None,
) -> RectBounds:
    """Compute the tight bounding rectangle in quilt inches for any GridSpec."""
    geom = create_grid_geometry(spec, canvas_bounds=canvas_bounds)
    if hasattr(geom, "bounds_in"):
        return geom.bounds_in()  # type: ignore[no-any-return]
    return _bounds_from_polygons(
        [geom.cell_polygon(k) for k in geom.all_cell_keys()],
        spec.origin_x_in,
        spec.origin_y_in,
    )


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


def _is_full_unit_square(points: list[Point]) -> bool:
    if len(points) != 4:
        return False
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if min(xs) > 1e-5 or max(xs) < 1.0 - 1e-5 or min(ys) > 1e-5 or max(ys) < 1.0 - 1e-5:
        return False
    return abs(abs(polygon_signed_area(points)) - 1.0) < 1e-4


def _is_convex_polygon(points: list[Point]) -> bool:
    n = len(points)
    if n < 3:
        return False
    sign = 0
    for i in range(n):
        a = points[i]
        b = points[(i + 1) % n]
        c = points[(i + 2) % n]
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cross) <= 1e-8:
            continue
        cur = 1 if cross > 0 else -1
        if sign == 0:
            sign = cur
        elif cur != sign:
            return False
    return True


def _rotate_point_in_aspect(
    pt: Point,
    deg: float,
    *,
    aspect_w_over_h: float,
    center: Point,
) -> Point:
    """Rotate normalized point ``pt`` by ``deg`` CW in true geometric aspect space."""
    rad = math.radians(deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    sx = (pt[0] - center[0]) * aspect_w_over_h
    sy = pt[1] - center[1]
    rx = sx * cos_a - sy * sin_a
    ry = sx * sin_a + sy * cos_a
    return (center[0] + rx / aspect_w_over_h, center[1] + ry)


def _transform_polygon_block_points(
    points: list[Point],
    geometry_family: str,
    *,
    rotation_deg: int = 0,
    flip_h: bool = False,
    flip_v: bool = False,
) -> list[Point]:
    """Apply native polygon-preserving flips and rotations in [0, 1]^2 space."""
    pts = list(points)
    if flip_h:
        pts = [(1.0 - x, y) for x, y in pts]
    if flip_v and geometry_family != "triangle":
        pts = [(x, 1.0 - y) for x, y in pts]

    rot = rotation_deg % 360
    if rot == 0:
        return pts

    if geometry_family == "hex":
        aspect = math.sqrt(3.0) / 2.0
        return [
            _rotate_point_in_aspect(pt, float(rot), aspect_w_over_h=aspect, center=(0.5, 0.5))
            for pt in pts
        ]
    if geometry_family == "triangle":
        aspect = 2.0 / math.sqrt(3.0)
        # Snap to nearest 120° step so equilateral triangle stays vertex-aligned
        step_deg = round(rot / 120.0) * 120.0
        if step_deg % 360 == 0:
            return pts
        return [
            _rotate_point_in_aspect(
                pt, step_deg, aspect_w_over_h=aspect, center=(0.5, 2.0 / 3.0)
            )
            for pt in pts
        ]
    if geometry_family == "diamond":
        # Diamond preserves symmetry under 180° rotation
        if (round(rot / 180.0) % 2) == 1:
            return [(1.0 - x, 1.0 - y) for x, y in pts]
        return pts

    return transform_normalized_polygon(
        points, rotation_deg=rotation_deg, flip_h=flip_h, flip_v=flip_v
    )


def _is_vertical_diamond_quad(cell_polygon: list[Point]) -> bool:
    if len(cell_polygon) != 4:
        return False
    p0, p1, p2, p3 = cell_polygon
    return abs(p0[0] - p2[0]) < 1e-3 and abs(p1[1] - p3[1]) < 1e-3


def map_patch_to_cell(
    points: list[Point],
    cell_polygon: list[Point],
    *,
    rotation_deg: int = 0,
    flip_h: bool = False,
    flip_v: bool = False,
    clip_polygon: list[Point] | None = None,
    geometry_family: str = "square",
) -> list[Point]:
    """Map normalized [0, 1] patch coordinates onto any cell polygon in quilt inches.

    - Native polygon blocks (``hex``, ``triangle``, ``diamond``) map vertex-exact onto
      matching tessellation cells (with 60°/120°/180° native rotations and zero clipping
      distortion) as well as directly onto Modular/Freeform rectangles.
    - For 4-vertex quads (SquareGrid, OnPointGrid, DiamondGrid, cornerstones): bilinear mapping.
    - For full unit-square patches (Solid Square) on any simple polygon (including concave
      WeddingRingGrid centers): returns the exact cell silhouette directly.
    - For convex N-gon cells (TriangleGrid, HexGrid, melons, arc wedges): maps onto bbox and
      clips cleanly against the convex cell polygon via Sutherland-Hodgman.
    - If clip_polygon is provided (e.g., quilt canvas crop rect), clips the mapped patch
      cleanly to clip_polygon so seams stay aligned along cropped quilt edges.
    """
    if geometry_family in ("hex", "triangle", "diamond"):
        transformed = _transform_polygon_block_points(
            points,
            geometry_family,
            rotation_deg=rotation_deg,
            flip_h=flip_h,
            flip_v=flip_v,
        )
        xs = [pt[0] for pt in cell_polygon]
        ys = [pt[1] for pt in cell_polygon]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        width = max_x - min_x
        height = max_y - min_y

        if geometry_family == "hex" and len(cell_polygon) == 6:
            result = [(min_x + u * width, min_y + v * height) for u, v in transformed]
        elif geometry_family == "triangle" and len(cell_polygon) == 3:
            # Identify upright vs inverted triangle apex for exact barycentric mapping
            v0, v1, v2 = cell_polygon
            ys_v = [v0[1], v1[1], v2[1]]
            if min(ys_v) == v0[1] and abs(v1[1] - v2[1]) < 1e-3:
                # Upright: apex=v0, right=v1, left=v2
                apex = v0
                v_right, v_left = (v1, v2) if v1[0] >= v2[0] else (v2, v1)
            else:
                # Inverted: apex=lowest vertex, right/left ordered as 180° rotated upright
                apex_idx = max(range(3), key=lambda i: cell_polygon[i][1])
                apex = cell_polygon[apex_idx]
                others = [cell_polygon[i] for i in range(3) if i != apex_idx]
                # Rotated 180°: right-of-apex is the smaller x on the top edge
                a_pt, b_pt = others[0], others[1]
                v_right, v_left = (a_pt, b_pt) if a_pt[0] <= b_pt[0] else (b_pt, a_pt)
            result = []
            for u, v in transformed:
                a = 1.0 - v
                b = u - 0.5 * a
                c = 1.0 - a - b
                result.append(
                    (
                        a * apex[0] + b * v_right[0] + c * v_left[0],
                        a * apex[1] + b * v_right[1] + c * v_left[1],
                    )
                )
        elif geometry_family == "diamond" and _is_vertical_diamond_quad(cell_polygon):
            result = [(min_x + u * width, min_y + v * height) for u, v in transformed]
        elif len(cell_polygon) == 4:
            # Modular / Freeform rectangular cell: map polygon silhouette directly inside quad
            p0, p1, p2, p3 = cell_polygon
            result = [
                (
                    (1.0 - u) * (1.0 - v) * p0[0]
                    + u * (1.0 - v) * p1[0]
                    + u * v * p2[0]
                    + (1.0 - u) * v * p3[0],
                    (1.0 - u) * (1.0 - v) * p0[1]
                    + u * (1.0 - v) * p1[1]
                    + u * v * p2[1]
                    + (1.0 - u) * v * p3[1],
                )
                for u, v in transformed
            ]
        else:
            mapped_bbox = [(min_x + u * width, min_y + v * height) for u, v in transformed]
            result = (
                clip_polygon_to_convex(mapped_bbox, cell_polygon)
                if _is_convex_polygon(cell_polygon)
                else mapped_bbox
            )

        if clip_polygon is not None and result:
            return clip_polygon_to_convex(result, clip_polygon)
        return result

    transformed = transform_normalized_polygon(
        points,
        rotation_deg=rotation_deg,
        flip_h=flip_h,
        flip_v=flip_v,
    )

    if len(cell_polygon) == 4:
        p0, p1, p2, p3 = cell_polygon
        result: list[Point] = []
        for u, v in transformed:
            x = (
                (1.0 - u) * (1.0 - v) * p0[0]
                + u * (1.0 - v) * p1[0]
                + u * v * p2[0]
                + (1.0 - u) * v * p3[0]
            )
            y = (
                (1.0 - u) * (1.0 - v) * p0[1]
                + u * (1.0 - v) * p1[1]
                + u * v * p2[1]
                + (1.0 - u) * v * p3[1]
            )
            result.append((x, y))
    elif len(cell_polygon) >= 3:
        if _is_full_unit_square(transformed):
            result = list(cell_polygon)
        else:
            xs = [pt[0] for pt in cell_polygon]
            ys = [pt[1] for pt in cell_polygon]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            width = max_x - min_x
            height = max_y - min_y
            if _is_convex_polygon(cell_polygon):
                mapped_bbox = [(min_x + u * width, min_y + v * height) for u, v in transformed]
                result = clip_polygon_to_convex(mapped_bbox, cell_polygon)
            else:
                # For concave cells (e.g., Wedding Ring centers), fit multi-patch blocks
                # cleanly inside the inscribed central area so they stay inside curved edges
                cx = 0.5 * (min_x + max_x)
                cy = 0.5 * (min_y + max_y)
                inner_w = width * 0.62
                inner_h = height * 0.62
                result = [
                    (cx + (u - 0.5) * inner_w, cy + (v - 0.5) * inner_h)
                    for u, v in transformed
                ]
    else:
        raise ValueError("cell_polygon must have at least 3 vertices.")

    if clip_polygon is not None and result:
        return clip_polygon_to_convex(result, clip_polygon)
    return result
