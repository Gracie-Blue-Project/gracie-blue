from __future__ import annotations

import math
from dataclasses import dataclass, field

from gracie_blue.geometry.block_builder import point_in_polygon, polygon_signed_area
from gracie_blue.geometry.grid.base import (
    _bounds_from_polygons,
    _point_in_bounds,
    _rect_to_polygon,
    _resolve_clip_bounds,
    clip_polygon_to_convex,
)
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import GridSpec, RectBounds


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
