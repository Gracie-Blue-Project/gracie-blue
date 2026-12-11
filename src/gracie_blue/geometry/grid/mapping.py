from __future__ import annotations

import math

from gracie_blue.geometry.block_builder import polygon_signed_area
from gracie_blue.geometry.grid.base import clip_polygon_to_convex, transform_normalized_polygon
from gracie_blue.models.assets import Point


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
