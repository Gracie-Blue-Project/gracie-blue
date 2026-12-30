from __future__ import annotations

import math
from dataclasses import dataclass

from gracie_blue.geometry.block_builder import polygon_signed_area
from gracie_blue.geometry.grid.curved import AppleCoreGrid, ClamshellGrid, TumblerGrid
from gracie_blue.geometry.grid.hex_triangle import HexGrid, TriangleGrid
from gracie_blue.geometry.grid.onpoint_diamond import DiamondGrid
from gracie_blue.geometry.grid.wedding_ring import WeddingRingGrid
from gracie_blue.models.assets import Point
from gracie_blue.models.layers import GridSpec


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
    # Filter duplicate/zero-length consecutive vertices BEFORE building edges so indices match
    dedup: list[Point] = []
    for pt in pts:
        if not dedup or math.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1]) > 1e-9:
            dedup.append(pt)
    if (
        len(dedup) > 1
        and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) <= 1e-9
    ):
        dedup.pop()
    pts = dedup
    n = len(pts)
    if n < 3:
        return list(polygon)

    lines: list[tuple[Point, Point]] = []
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        length = math.hypot(dx, dy)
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
