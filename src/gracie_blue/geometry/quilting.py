from __future__ import annotations

import math

from gracie_blue.models import Point, QuiltingOverlaySpec


def _clip_line_to_rect(
    p0: Point,
    p1: Point,
    width: float,
    height: float,
) -> tuple[Point, Point] | None:
    """Liang-Barsky clip of segment p0->p1 to [0, width] x [0, height]."""
    x0, y0 = p0
    x1, y1 = p1
    dx = x1 - x0
    dy = y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, x0),
        (dx, width - x0),
        (-dy, y0),
        (dy, height - y0),
    ):
        if abs(p) <= 1e-12:
            if q < -1e-9:
                return None
        else:
            r = q / p
            if p < 0:
                if r > t1 + 1e-9:
                    return None
                t0 = max(t0, r)
            else:
                if r < t0 - 1e-9:
                    return None
                t1 = min(t1, r)
    if t1 < t0 - 1e-9:
        return None
    a = (x0 + t0 * dx, y0 + t0 * dy)
    b = (x0 + t1 * dx, y0 + t1 * dy)
    if math.hypot(b[0] - a[0], b[1] - a[1]) <= 1e-6:
        return None
    return (a, b)


def _parallel_lines(
    width: float,
    height: float,
    spacing: float,
    angle_deg: float,
) -> list[list[Point]]:
    rad = math.radians(angle_deg % 180.0)
    # Direction along line and normal perpendicular to line
    ux, uy = math.cos(rad), math.sin(rad)
    nx, ny = -uy, ux
    corners = [(0.0, 0.0), (width, 0.0), (width, height), (0.0, height)]
    proj_n = [cx * nx + cy * ny for cx, cy in corners]
    min_n, max_n = min(proj_n), max(proj_n)
    span = math.hypot(width, height) + 2.0

    paths: list[list[Point]] = []
    d = math.floor(min_n / spacing) * spacing + spacing
    guard = 0
    while d < max_n and guard < 2000:
        guard += 1
        cx, cy = d * nx, d * ny
        p0 = (cx - span * ux, cy - span * uy)
        p1 = (cx + span * ux, cy + span * uy)
        clipped = _clip_line_to_rect(p0, p1, width, height)
        if clipped is not None:
            paths.append([clipped[0], clipped[1]])
        d += spacing
    return paths


def _echo_paths(width: float, height: float, spacing: float) -> list[list[Point]]:
    paths: list[list[Point]] = []
    inset = spacing
    guard = 0
    while inset * 2.0 < min(width, height) - 1e-6 and guard < 500:
        guard += 1
        x0, y0 = inset, inset
        x1, y1 = width - inset, height - inset
        paths.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)])
        inset += spacing
    return paths


def _stipple_paths(width: float, height: float, spacing: float) -> list[list[Point]]:
    """Generate deterministic organic meandering stipple quilting rows."""
    pitch = max(0.5, spacing)
    amp = pitch * 0.42
    paths: list[list[Point]] = []
    rows = max(1, int(height / pitch))
    step_x = max(0.2, pitch / 4.0)

    for r in range(rows):
        base_y = (r + 0.5) * pitch
        if base_y >= height - 0.1:
            break
        phase = (r % 3) * 1.15
        pts: list[Point] = []
        x = 0.0
        guard = 0
        while x <= width + 1e-6 and guard < 2000:
            guard += 1
            clamped_x = min(width, x)
            t = clamped_x / pitch
            # Blended multi-harmonic meander curve for authentic free-motion stipple look
            dy = amp * (
                0.68 * math.sin(2.0 * math.pi * t + phase)
                + 0.32 * math.cos(4.0 * math.pi * t - 0.7 * phase)
            )
            y = max(0.1, min(height - 0.1, base_y + dy))
            pts.append((clamped_x, y))
            if clamped_x >= width:
                break
            x += step_x
        if len(pts) >= 2:
            paths.append(pts)
    return paths


def build_quilting_paths(
    width_in: float,
    height_in: float,
    spec: QuiltingOverlaySpec,
) -> list[list[Point]]:
    """Build non-destructive quilting stitch polylines in quilt inches."""
    if not spec.enabled or spec.pattern == "none" or width_in <= 0 or height_in <= 0:
        return []
    spacing = max(0.25, spec.spacing_in)
    if spec.pattern == "matchstick":
        return _parallel_lines(width_in, height_in, spacing, spec.angle_deg)
    if spec.pattern == "crosshatch":
        first = _parallel_lines(width_in, height_in, spacing, spec.angle_deg)
        second = _parallel_lines(width_in, height_in, spacing, (spec.angle_deg + 90.0) % 180.0)
        return first + second
    if spec.pattern == "echo":
        return _echo_paths(width_in, height_in, spacing)
    if spec.pattern == "stipple":
        return _stipple_paths(width_in, height_in, spacing)
    return []
