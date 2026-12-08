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
    "clamshell",
    "apple_core",
    "tumbler",
)

BLOCK_GRID_TYPES: frozenset[str] = frozenset({"square", "on_point", "modular"})
FABRIC_ONLY_GRID_TYPES: frozenset[str] = frozenset(
    {"hex", "diamond", "triangle", "wedding_ring", "clamshell", "apple_core", "tumbler"}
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


@dataclass(frozen=True)
class SpecialtyGridTemplate:
    """1:1 physical-scale cutting template for a specialty curved or shaped quilt piece."""

    label: str
    subtitle: str
    finished_points: list[Point]
    cut_points: list[Point]
    notches: list[tuple[Point, Point]]
    grainline: tuple[Point, Point]
    finished_width_in: float
    finished_height_in: float
    cut_width_in: float
    cut_height_in: float
    finished_area_sq_in: float


def _offset_simple_polygon(polygon: list[Point], offset_in: float) -> list[Point]:
    """Expand a simple (convex or concave) polygon outward by offset_in inches."""
    if len(polygon) < 3 or offset_in <= 0.0:
        return list(polygon)
    pts = list(polygon)
    if polygon_signed_area(pts) < 0.0:
        pts.reverse()
    n = len(pts)
    lines: list[tuple[Point, Point]] = []
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        length = math.hypot(dx, dy)
        if length <= 1e-9:
            continue
        nx, ny = dy / length, -dx / length
        lines.append(
            (
                (a[0] + nx * offset_in, a[1] + ny * offset_in),
                (b[0] + nx * offset_in, b[1] + ny * offset_in),
            )
        )
    m = len(lines)
    if m < 3:
        return list(polygon)
    result: list[Point] = []
    miter_limit = offset_in * 3.0
    for i in range(m):
        p1, p2 = lines[(i - 1) % m]
        p3, p4 = lines[i]
        ax, ay = p2[0] - p1[0], p2[1] - p1[1]
        bx, by = p4[0] - p3[0], p4[1] - p3[1]
        denom = ax * by - ay * bx
        if abs(denom) <= 1e-9:
            result.append(p3)
            continue
        t = ((p3[0] - p1[0]) * by - (p3[1] - p1[1]) * bx) / denom
        ix = p1[0] + t * ax
        iy = p1[1] + t * ay
        orig = pts[i % len(pts)]
        if math.hypot(ix - orig[0], iy - orig[1]) > miter_limit:
            result.append(p2)
            result.append(p3)
        else:
            result.append((ix, iy))
    return result


def _make_template_record(
    label: str,
    subtitle: str,
    raw_finished: list[Point],
    notch_specs: list[tuple[Point, Point]],
    *,
    seam_allowance_in: float = 0.25,
) -> SpecialtyGridTemplate:
    """Normalize finished & offset-cut template geometry into local [0..cut_w] x [0..cut_h] in."""
    sa = max(0.0, float(seam_allowance_in))
    raw_cut = _offset_simple_polygon(raw_finished, sa) if sa > 1e-6 else list(raw_finished)

    f_xs = [p[0] for p in raw_finished]
    f_ys = [p[1] for p in raw_finished]
    fin_w = max(f_xs) - min(f_xs)
    fin_h = max(f_ys) - min(f_ys)

    c_xs = [p[0] for p in raw_cut]
    c_ys = [p[1] for p in raw_cut]
    min_x, min_y = min(c_xs), min(c_ys)
    cut_w = max(c_xs) - min_x
    cut_h = max(c_ys) - min_y

    def _shift(pt: Point) -> Point:
        return (pt[0] - min_x, pt[1] - min_y)

    fin_shifted = [_shift(p) for p in raw_finished]
    cut_shifted = [_shift(p) for p in raw_cut]

    notch_len = max(0.14, min(0.28, sa * 0.9 if sa > 0.05 else 0.16))
    notches: list[tuple[Point, Point]] = []
    for pt, normal in notch_specs:
        nx, ny = normal
        nlen = math.hypot(nx, ny)
        if nlen <= 1e-9:
            continue
        ux, uy = nx / nlen, ny / nlen
        sx, sy = _shift(pt)
        # Tick extends slightly inside seam line and into seam allowance
        notches.append(
            (
                (sx - ux * 0.08, sy - uy * 0.08),
                (sx + ux * notch_len, sy + uy * notch_len),
            )
        )

    # Vertical straight-of-grain arrow centered inside the template
    cx = (min(f_xs) + max(f_xs)) * 0.5 - min_x
    cy = (min(f_ys) + max(f_ys)) * 0.5 - min_y
    g_half = max(0.35, min(fin_h * 0.28, 1.4))
    grainline = ((cx, cy - g_half), (cx, cy + g_half))

    return SpecialtyGridTemplate(
        label=label,
        subtitle=subtitle,
        finished_points=fin_shifted,
        cut_points=cut_shifted,
        notches=notches,
        grainline=grainline,
        finished_width_in=round(fin_w, 3),
        finished_height_in=round(fin_h, 3),
        cut_width_in=round(cut_w, 3),
        cut_height_in=round(cut_h, 3),
        finished_area_sq_in=round(abs(polygon_signed_area(raw_finished)), 3),
    )


def build_specialty_grid_templates(
    spec: GridSpec,
    *,
    seam_allowance_in: float = 0.25,
) -> list[SpecialtyGridTemplate]:
    """Generate 1:1 physical-scale cutting templates with seam allowances & registration notches."""
    gtype = spec.grid_type
    sa = max(0.0, float(seam_allowance_in))

    if gtype == "clamshell":
        grid = ClamshellGrid(cols=1, rows=1, cell_width_in=spec.cell_width_in)
        raw = grid._raw_polygon(0, 0)
        r = grid.radius_in
        cx, cy = r, r
        s45 = math.sqrt(0.5)
        notches = [
            ((cx, cy - r), (0.0, -1.0)),  # top crest center
            ((cx - r * s45, cy - r * s45), (-s45, -s45)),  # upper-left 45° registration
            ((cx + r * s45, cy - r * s45), (s45, -s45)),  # upper-right 45° registration
            ((cx - r, cy), (-1.0, 0.0)),  # left tip
            ((cx + r, cy), (1.0, 0.0)),  # right tip
            ((cx, cy + r), (0.0, 1.0)),  # bottom valley tip
        ]
        return [
            _make_template_record(
                f'Clamshell ({spec.cell_width_in:g}" Wide)',
                "Curved piecing template • Match crest & 45° shoulder notches when pinning arcs",
                raw,
                notches,
                seam_allowance_in=sa,
            )
        ]

    if gtype == "apple_core":
        grid = AppleCoreGrid(cols=1, rows=1, cell_width_in=spec.cell_width_in)
        raw = grid._raw_polygon(0, 0)
        s = spec.cell_width_in
        b = grid.bulge_in
        notches = [
            ((s * 0.5, -b), (0.0, -1.0)),  # top convex peak
            ((s * 0.5, s + b), (0.0, 1.0)),  # bottom convex peak
            ((b, s * 0.5), (-1.0, 0.0)),  # left concave waist
            ((s - b, s * 0.5), (1.0, 0.0)),  # right concave waist
        ]
        return [
            _make_template_record(
                f'Apple Core ({s:g}" Unit)',
                "Single universal template (rotate 90° for alternating rows) • Match waist & peak",
                raw,
                notches,
                seam_allowance_in=sa,
            )
        ]

    if gtype == "tumbler":
        grid = TumblerGrid(
            cols=1,
            rows=1,
            cell_width_in=spec.cell_width_in,
            cell_height_in=spec.cell_height_in,
        )
        raw = grid._raw_polygon(0, 0)
        p0, p1, p2, p3 = raw
        notches = [
            (((p0[0] + p1[0]) * 0.5, p0[1]), (0.0, -1.0)),  # narrow top midpoint
            (((p2[0] + p3[0]) * 0.5, p2[1]), (0.0, 1.0)),  # wide bottom midpoint
            (((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5), (1.0, 0.0)),  # right angled edge
            (((p3[0] + p0[0]) * 0.5, (p3[1] + p0[1]) * 0.5), (-1.0, 0.0)),  # left angled edge
        ]
        return [
            _make_template_record(
                f'Tumbler ({spec.cell_width_in:g}" × {spec.cell_height_in:g}")',
                "Single universal trapezoid template (flip 180° for alternating pieces)",
                raw,
                notches,
                seam_allowance_in=sa,
            )
        ]

    if gtype == "hex":
        orient = "flat" if spec.orientation == "flat" else "pointy"
        grid = HexGrid(cols=1, rows=1, cell_width_in=spec.cell_width_in, orientation=orient)
        raw = grid._raw_polygon(0, 0)
        notches = []
        for i in range(6):
            a, b_pt = raw[i], raw[(i + 1) % 6]
            mx, my = (a[0] + b_pt[0]) * 0.5, (a[1] + b_pt[1]) * 0.5
            dx, dy = b_pt[0] - a[0], b_pt[1] - a[1]
            notches.append(((mx, my), (dy, -dx)))
        return [
            _make_template_record(
                f'Hexagon ({spec.cell_width_in:g}" Flat-to-Flat)',
                "English Paper Piecing / Y-seam cutting template • Center ticks on all 6 edges",
                raw,
                notches,
                seam_allowance_in=sa,
            )
        ]

    if gtype == "triangle":
        orient = "vertical" if spec.orientation == "vertical" else "horizontal"
        grid = TriangleGrid(
            cols=1,
            rows=1,
            cell_width_in=spec.cell_width_in,
            cell_height_in=spec.cell_height_in,
            orientation=orient,
        )
        raw = grid._raw_polygon(0, 0)
        notches = []
        for i in range(3):
            a, b_pt = raw[i], raw[(i + 1) % 3]
            mx, my = (a[0] + b_pt[0]) * 0.5, (a[1] + b_pt[1]) * 0.5
            dx, dy = b_pt[0] - a[0], b_pt[1] - a[1]
            notches.append(((mx, my), (dy, -dx)))
        return [
            _make_template_record(
                f'Triangle ({spec.cell_width_in:g}" × {spec.cell_height_in:g}")',
                "Pyramid / 60° triangle cutting template • Center ticks on all 3 sides",
                raw,
                notches,
                seam_allowance_in=sa,
            )
        ]

    if gtype == "diamond":
        grid = DiamondGrid(
            cols=1,
            rows=1,
            cell_width_in=spec.cell_width_in,
            cell_height_in=spec.cell_height_in,
        )
        raw = grid._raw_polygon(0, 0)
        notches = []
        for i in range(4):
            a, b_pt = raw[i], raw[(i + 1) % 4]
            mx, my = (a[0] + b_pt[0]) * 0.5, (a[1] + b_pt[1]) * 0.5
            dx, dy = b_pt[0] - a[0], b_pt[1] - a[1]
            notches.append(((mx, my), (dy, -dx)))
        return [
            _make_template_record(
                f'Diamond ({spec.cell_width_in:g}" × {spec.cell_height_in:g}")',
                "60° / custom diamond cutting template • Center ticks on all 4 sides",
                raw,
                notches,
                seam_allowance_in=sa,
            )
        ]

    if gtype == "wedding_ring":
        grid = WeddingRingGrid(cols=2, rows=2, cell_width_in=spec.cell_width_in)
        templates: list[SpecialtyGridTemplate] = []
        for prefix, title, desc in (
            (
                "c:",
                "Double Wedding Ring — Center",
                "Curved pillow center piece • Match 4 edge midpoints",
            ),
            ("mh:", "Double Wedding Ring — Melon", "Football / melon connector between rings"),
            ("aht:", "Double Wedding Ring — Arc Wedge", "Curved ring arc wedge (sew 3 per arc)"),
            ("x:", "Double Wedding Ring — Cornerstone", "Corner square joining 4 arcs"),
        ):
            key = next((k for k in grid.all_cell_keys() if k.startswith(prefix)), None)
            if key is None:
                continue
            raw = grid.cell_polygon(key)
            xs = [p[0] for p in raw]
            ys = [p[1] for p in raw]
            cx = (min(xs) + max(xs)) * 0.5
            cy = (min(ys) + max(ys)) * 0.5
            # Place 4 cardinal registration ticks on closest boundary points
            notches = []
            for nx, ny in ((0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0)):
                best_pt = max(
                    raw, key=lambda pt, dx=nx, dy=ny: (pt[0] - cx) * dx + (pt[1] - cy) * dy
                )
                notches.append((best_pt, (nx, ny)))
            templates.append(
                _make_template_record(
                    f'{title} ({spec.cell_width_in:g}" Ring)',
                    desc,
                    raw,
                    notches,
                    seam_allowance_in=sa,
                )
            )
        return templates

    return []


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
    if spec.grid_type == "clamshell":
        return ClamshellGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "apple_core":
        return AppleCoreGrid.from_spec(spec, canvas_bounds=canvas_bounds)
    if spec.grid_type == "tumbler":
        return TumblerGrid.from_spec(spec, canvas_bounds=canvas_bounds)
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
            if width > height + 1e-4:
                # Flat-top hexagon: rotate canonical pointy-top hex coordinates +90°
                cx = (min_x + max_x) * 0.5
                cy = (min_y + max_y) * 0.5
                sqrt3 = math.sqrt(3.0)
                result = []
                for u, v in transformed:
                    xc = (u - 0.5) * sqrt3
                    yc = (v - 0.5) * 2.0
                    xf, yf = -yc, xc
                    result.append((cx + xf * (width * 0.5), cy + yf * (height / sqrt3)))
            else:
                result = [(min_x + u * width, min_y + v * height) for u, v in transformed]
        elif geometry_family == "triangle" and len(cell_polygon) == 3:
            # Identify apex and base for horizontal (Up/Down) OR vertical (Left/Right) triangles
            v0, v1, v2 = cell_polygon
            if abs(v1[1] - v2[1]) < 1e-3 and min(v0[1], v1[1], v2[1]) == v0[1]:
                # Horizontal upright: apex=top
                apex = v0
                v_right, v_left = (v1, v2) if v1[0] >= v2[0] else (v2, v1)
            elif (
                abs(v0[1] - v1[1]) < 1e-3
                or abs(v0[1] - v2[1]) < 1e-3
                or abs(v1[1] - v2[1]) < 1e-3
            ):
                # Horizontal upright or inverted: find unique-Y apex
                if abs(v0[1] - v1[1]) < 1e-3:
                    apex, others = v2, (v0, v1)
                elif abs(v0[1] - v2[1]) < 1e-3:
                    apex, others = v1, (v0, v2)
                else:
                    apex, others = v0, (v1, v2)
                a_pt, b_pt = others
                if polygon_signed_area([apex, a_pt, b_pt]) >= 0:
                    v_right, v_left = a_pt, b_pt
                else:
                    v_right, v_left = b_pt, a_pt
            else:
                # Vertical Left/Right triangle: find unique-X apex and preserve CW winding
                if abs(v0[0] - v1[0]) < 1e-3:
                    apex, others = v2, (v0, v1)
                elif abs(v0[0] - v2[0]) < 1e-3:
                    apex, others = v1, (v0, v2)
                else:
                    apex, others = v0, (v1, v2)
                a_pt, b_pt = others
                if polygon_signed_area([apex, a_pt, b_pt]) >= 0:
                    v_right, v_left = a_pt, b_pt
                else:
                    v_right, v_left = b_pt, a_pt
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
