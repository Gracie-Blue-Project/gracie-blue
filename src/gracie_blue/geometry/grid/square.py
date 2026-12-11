from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from gracie_blue.geometry.grid.base import _parse_col_row_key
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import GridSpec, RectBounds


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
