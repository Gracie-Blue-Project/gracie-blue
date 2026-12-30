from __future__ import annotations

import copy
import math
from collections.abc import Sequence

from gracie_blue.geometry.block_builder import (
    polygon_interior_point,
    polygon_signed_area,
)
from gracie_blue.geometry.fpp.polygon_ops import (
    FPPTemplateGeometry,
    FPPTemplatePiece,
    _clean_polygon,
)
from gracie_blue.geometry.grid import map_patch_to_cell
from gracie_blue.models import Block, FPPPattern, FPPPiece, FPPSection, Patch, Point

# ======================================================================
# Template & Geometry Helpers
# ======================================================================


def offset_polygon_outward(polygon: list[Point], offset_in: float) -> list[Point]:
    """Expand a simple polygon outward by offset_in inches (with miter clamping)."""
    if len(polygon) < 3 or offset_in <= 0:
        return list(polygon)

    pts = list(polygon)
    # Normalize to clockwise in Y-down coordinates (positive signed area)
    if polygon_signed_area(pts) < 0:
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

    offset_lines: list[tuple[Point, Point]] = []
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        length = math.hypot(dx, dy)
        # Outward unit normal for clockwise polygon in Y-down coordinates: (dy, -dx) / len
        nx = dy / length
        ny = -dx / length
        offset_lines.append(
            (
                (a[0] + nx * offset_in, a[1] + ny * offset_in),
                (b[0] + nx * offset_in, b[1] + ny * offset_in),
            )
        )

    m = len(offset_lines)
    if m < 3:
        return list(polygon)

    result: list[Point] = []
    miter_limit = offset_in * 4.0
    for i in range(m):
        p1, p2 = offset_lines[(i - 1) % m]
        p3, p4 = offset_lines[i]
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


def fpp_section_from_block(
    block: Block,
    *,
    section_id: str = "sec_1",
    label: str = "A",
    x_in: float = 0.0,
    y_in: float = 0.0,
    width_in: float = 12.0,
    height_in: float = 12.0,
    rotation_deg: float = 0.0,
    slot_fabrics: dict[int, str] | None = None,
) -> FPPSection:
    """Convert any reusable Block into a numbered FPPSection ordered from center outward."""
    slots = slot_fabrics or {}
    ordered_patches = sorted(
        block.patches,
        key=lambda p: (
            round(
                math.hypot(
                    polygon_interior_point(p.points)[0] - 0.5,
                    polygon_interior_point(p.points)[1] - 0.5,
                ),
                4,
            ),
            p.patch_index,
        ),
    )
    pieces = [
        FPPPiece(
            piece_number=idx + 1,
            points=list(patch.points),
            color_slot=patch.color_slot,
            fabric_id=slots.get(patch.color_slot),
        )
        for idx, patch in enumerate(ordered_patches)
    ]
    return FPPSection(
        id=section_id,
        label=label,
        x_in=x_in,
        y_in=y_in,
        width_in=width_in,
        height_in=height_in,
        rotation_deg=rotation_deg,
        pieces=pieces,
    )


def block_from_fpp_pattern(pattern: FPPPattern) -> Block:
    """Convert any FPPPattern into a placeable Block carrying full FPP metadata.

    Maps each piece polygon from its section's local [0, 1]^2 coordinates through
    the section's position/size/rotation inside the pattern into unified [0, 1]^2
    block coordinates, while retaining a deep copy of ``pattern`` on ``Block.fpp_pattern``.
    """
    pw = max(1e-6, float(pattern.width_in))
    ph = max(1e-6, float(pattern.height_in))
    patches: list[Patch] = []
    patch_idx = 0

    for sec in pattern.sections:
        quad = sec.section_quad_in()
        for piece in sorted(sec.pieces, key=lambda p: p.piece_number):
            world_pts = map_patch_to_cell(piece.points, quad)
            if len(world_pts) < 3:
                continue
            norm_pts = [(round(px / pw, 6), round(py / ph, 6)) for px, py in world_pts]
            patches.append(
                Patch(
                    patch_index=patch_idx,
                    points=norm_pts,
                    color_slot=piece.color_slot,
                    fpp_section_label=sec.label,
                    fpp_piece_number=piece.piece_number,
                    fpp_label=piece.label,
                )
            )
            patch_idx += 1

    if not patches:
        patches.append(
            Patch(
                patch_index=0,
                points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                color_slot=1,
                fpp_section_label="A",
                fpp_piece_number=1,
            )
        )

    return Block(
        name=pattern.name,
        patches=patches,
        geometry_family="square",
        grid_cols=1,
        grid_rows=1,
        is_builtin=pattern.is_builtin,
        source_library_id=None,
        suggested_size_in=pattern.width_in,
        suggested_height_in=pattern.height_in,
        fpp_pattern=copy.deepcopy(pattern),
    )


def world_fpp_piece_polygons(section: FPPSection) -> list[tuple[FPPPiece, list[Point]]]:
    """Map every FPPPiece in a section into quilt-inch world coordinates."""
    quad = section.section_quad_in()
    result: list[tuple[FPPPiece, list[Point]]] = []
    for piece in sorted(section.pieces, key=lambda p: p.piece_number):
        pts = map_patch_to_cell(piece.points, quad)
        if len(pts) >= 3:
            result.append((piece, pts))
    return result


def swap_fpp_piece_order(section: FPPSection, piece_num_a: int, piece_num_b: int) -> bool:
    """Swap sewing-order piece_number between two pieces in an FPPSection."""
    if piece_num_a == piece_num_b:
        return False
    pa = section.get_piece(piece_num_a)
    pb = section.get_piece(piece_num_b)
    pa.piece_number, pb.piece_number = pb.piece_number, pa.piece_number
    section.pieces.sort(key=lambda p: p.piece_number)
    return True


def convex_hull_polygon(points: Sequence[Point]) -> list[Point]:
    """Compute the clean clockwise (Y-down) convex hull polygon of 2D points."""
    uniq = sorted({(round(float(p[0]), 6), round(float(p[1]), 6)) for p in points})
    if len(uniq) < 3:
        return list(uniq)

    def _cross(o: Point, a: Point, b: Point) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[Point] = []
    for p in uniq:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 1e-9:
            lower.pop()
        lower.append(p)
    upper: list[Point] = []
    for p in reversed(uniq):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 1e-9:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    cleaned = _clean_polygon(hull)
    if len(cleaned) < 4:
        return cleaned
    # Scale-invariant collinearity simplification (drops <0.1° rounding kinks on long edges)
    simplified: list[Point] = []
    n = len(cleaned)
    for i in range(n):
        a = cleaned[(i - 1) % n]
        b = cleaned[i]
        c = cleaned[(i + 1) % n]
        abx, aby = b[0] - a[0], b[1] - a[1]
        bcx, bcy = c[0] - b[0], c[1] - b[1]
        lab = math.hypot(abx, aby)
        lbc = math.hypot(bcx, bcy)
        if lab > 1e-9 and lbc > 1e-9:
            sin_ang = abs(abx * bcy - aby * bcx) / (lab * lbc)
            dot = abx * bcx + aby * bcy
            if sin_ang < 2e-3 and dot > 0:
                continue
        simplified.append(b)
    return simplified if len(simplified) >= 3 else cleaned


def build_fpp_template(
    section: FPPSection,
    *,
    seam_allowance_in: float = 0.25,
    mirror: bool = True,
) -> FPPTemplateGeometry:
    """Build a 1:1 printable FPP template (mirrored by default) with seam-allowance cut outline.

    Automatically computes a tight polygonal boundary (exact convex hull for irregular organic
    sections, exact rectangle for rectangular sections) so triangular and trapezoidal sections
    print with true angled 1/4" seam allowances without blank margin waste.
    """
    sa = max(0.0, float(seam_allowance_in))
    full_w = section.width_in
    full_h = section.height_in

    if section.pieces:
        raw_pts = [
            (((1.0 - u) if mirror else u) * full_w, v * full_h)
            for piece in section.pieces
            for (u, v) in piece.points
        ]
        min_x = min(pt[0] for pt in raw_pts)
        max_x = max(pt[0] for pt in raw_pts)
        min_y = min(pt[1] for pt in raw_pts)
        max_y = max(pt[1] for pt in raw_pts)
        w = max(0.25, max_x - min_x)
        h = max(0.25, max_y - min_y)
        shifted_raw = [(sa + pt[0] - min_x, sa + pt[1] - min_y) for pt in raw_pts]
        # Prefer exact union of piece polygons so non-convex L/U sections preserve notches
        hull = []
        try:
            from shapely.geometry import Polygon as ShapelyPolygon
            from shapely.ops import unary_union

            piece_polys = []
            for piece in section.pieces:
                p_pts = [
                    (
                        sa + (((1.0 - u) if mirror else u) * full_w) - min_x,
                        sa + (v * full_h) - min_y,
                    )
                    for (u, v) in piece.points
                ]
                if len(p_pts) >= 3:
                    sp = ShapelyPolygon(p_pts)
                    if not sp.is_valid:
                        sp = sp.buffer(0)
                    if not sp.is_empty and sp.area > 1e-6:
                        piece_polys.append(sp)
            if piece_polys:
                merged = unary_union(piece_polys).buffer(0).simplify(1e-4, preserve_topology=True)
                hull_geom = merged.convex_hull
                if (
                    merged.geom_type == "Polygon"
                    and not merged.is_empty
                    and (hull_geom.area - merged.area) > max(1e-3, merged.area * 1e-3)
                ):
                    coords = list(merged.exterior.coords)
                    if len(coords) > 1 and coords[0] == coords[-1]:
                        coords = coords[:-1]
                    if len(coords) >= 3:
                        hull = [(float(x), float(y)) for x, y in coords]
        except Exception:
            hull = []
        if len(hull) < 3:
            hull = convex_hull_polygon(shifted_raw)
    else:
        min_x = 0.0
        min_y = 0.0
        w = full_w
        h = full_h
        hull = []

    finished_outline: list[Point] = (
        hull
        if len(hull) >= 3
        else [
            (sa, sa),
            (sa + w, sa),
            (sa + w, sa + h),
            (sa, sa + h),
        ]
    )
    cut_outline = offset_polygon_outward(finished_outline, sa)

    # Shift if any acute angled miter protrudes past x=0 or y=0 so nothing clips on PDF tiles
    shift_x = -min(0.0, min(pt[0] for pt in cut_outline)) if cut_outline else 0.0
    shift_y = -min(0.0, min(pt[1] for pt in cut_outline)) if cut_outline else 0.0
    if shift_x > 1e-6 or shift_y > 1e-6:
        finished_outline = [(pt[0] + shift_x, pt[1] + shift_y) for pt in finished_outline]
        cut_outline = [(pt[0] + shift_x, pt[1] + shift_y) for pt in cut_outline]

    template_pieces: list[FPPTemplatePiece] = []
    for piece in sorted(section.pieces, key=lambda p: p.piece_number):
        pts_in: list[Point] = []
        for u, v in piece.points:
            mu = (1.0 - u) if mirror else u
            pts_in.append((sa + shift_x + mu * full_w - min_x, sa + shift_y + v * full_h - min_y))
        if polygon_signed_area(pts_in) < 0:
            pts_in.reverse()
        label_pos = polygon_interior_point(pts_in)
        template_pieces.append(
            FPPTemplatePiece(
                piece_number=piece.piece_number,
                label=section.piece_display_label(piece),
                points_in=pts_in,
                label_pos_in=label_pos,
                color_slot=piece.color_slot,
                fabric_id=piece.fabric_id,
            )
        )

    tmpl_w = max(w + 2.0 * sa, max((pt[0] for pt in cut_outline), default=w + 2.0 * sa))
    tmpl_h = max(h + 2.0 * sa, max((pt[1] for pt in cut_outline), default=h + 2.0 * sa))

    return FPPTemplateGeometry(
        section_id=section.id,
        section_label=section.label,
        mirrored=mirror,
        seam_allowance_in=sa,
        width_in=tmpl_w,
        height_in=tmpl_h,
        pieces=template_pieces,
        finished_outline_in=finished_outline,
        cut_outline_in=cut_outline,
    )
