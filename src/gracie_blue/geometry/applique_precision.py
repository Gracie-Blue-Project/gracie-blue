"""Precision geometry transforms, Bezier editing & preview helpers for Appliqué Motifs."""

from __future__ import annotations

import copy
import math
from collections.abc import Sequence
from typing import Literal

from shapely import affinity
from shapely.geometry import Polygon as ShapelyPolygon

from gracie_blue.geometry.applique_motif import (
    _new_piece_id,
    _reindex_z_orders,
    piece_bounds_norm,
    piece_polygon_points,
    piece_to_shapely,
    scale_piece_from_center,
    translate_piece,
)
from gracie_blue.models import BezierAnchor, MotifPiece, Point

AlignAxisMode = Literal["left", "center_x", "right", "top", "center_y", "bottom"]


def selection_bounds_norm(
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
) -> tuple[float, float, float, float] | None:
    """Return combined ``(min_x, min_y, max_x, max_y)`` for selected motif pieces."""
    sel = [p for p in pieces if p.id in selected_ids]
    if not sel:
        return None
    bounds = [piece_bounds_norm(p) for p in sel]
    return (
        min(b[0] for b in bounds),
        min(b[1] for b in bounds),
        max(b[2] for b in bounds),
        max(b[3] for b in bounds),
    )


def flip_piece(
    piece: MotifPiece,
    *,
    vertical: bool = False,
    origin: Point = (0.5, 0.5),
) -> MotifPiece:
    """Mirror a MotifPiece horizontally or vertically around ``origin``."""
    ox, oy = origin

    def _mp(px: float, py: float) -> Point:
        return (px, 2.0 * oy - py) if vertical else (2.0 * ox - px, py)

    new_anchors = [
        BezierAnchor(
            x=(a.x if vertical else 2.0 * ox - a.x),
            y=(2.0 * oy - a.y if vertical else a.y),
            in_dx=(a.in_dx if vertical else -a.in_dx),
            in_dy=(-a.in_dy if vertical else a.in_dy),
            out_dx=(a.out_dx if vertical else -a.out_dx),
            out_dy=(-a.out_dy if vertical else a.out_dy),
            smooth=a.smooth,
        )
        for a in piece.anchors
    ]
    new_points = [_mp(px, py) for px, py in piece.points]
    new_holes = [[_mp(px, py) for px, py in ring] for ring in piece.holes]
    return MotifPiece(
        id=piece.id,
        name=piece.name,
        anchors=new_anchors,
        points=new_points,
        holes=new_holes,
        color_slot=piece.color_slot,
        group_id=piece.group_id,
        z_order=piece.z_order,
    )


def duplicate_pieces(
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
    *,
    dx: float = 0.04,
    dy: float = 0.04,
) -> tuple[list[MotifPiece], set[str]]:
    """Duplicate selected pieces with unique IDs shifted by ``(dx, dy)``."""
    out = [copy.deepcopy(p) for p in pieces]
    new_ids: set[str] = set()
    max_z = max((p.z_order for p in out), default=-1) + 1
    for p in list(pieces):
        if p.id not in selected_ids:
            continue
        clone = translate_piece(copy.deepcopy(p), dx, dy)
        clone.id = _new_piece_id("dup")
        clone.z_order = max_z
        max_z += 1
        out.append(clone)
        new_ids.add(clone.id)
    return _reindex_z_orders(out), new_ids


def apply_mirror_symmetry(
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
    *,
    axis: Literal["h", "v", "both"] = "h",
    origin: Point = (0.5, 0.5),
) -> list[MotifPiece]:
    """Stamp mirrored copies of selected pieces across X, Y, or both axes."""
    out = [copy.deepcopy(p) for p in pieces]
    targets = [p for p in pieces if p.id in selected_ids]
    if not targets:
        return out
    max_z = max((p.z_order for p in out), default=-1) + 1
    ops: list[tuple[bool, bool]]
    if axis == "h":
        ops = [(True, False)]
    elif axis == "v":
        ops = [(False, True)]
    else:
        ops = [(True, False), (False, True), (True, True)]

    for p in targets:
        for flip_h, flip_v in ops:
            clone = copy.deepcopy(p)
            if flip_h:
                clone = flip_piece(clone, vertical=False, origin=origin)
            if flip_v:
                clone = flip_piece(clone, vertical=True, origin=origin)
            clone.id = _new_piece_id("mir")
            clone.z_order = max_z
            max_z += 1
            out.append(clone)
    return _reindex_z_orders(out)


def scale_pieces_around_anchor(
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
    sx: float,
    sy: float,
    anchor: Point,
) -> list[MotifPiece]:
    """Scale selected pieces around ``anchor`` (clamping tiny scale magnitudes)."""
    cx, cy = anchor
    eff_sx = math.copysign(max(0.05, abs(sx)), sx if sx != 0 else 1.0)
    eff_sy = math.copysign(max(0.05, abs(sy)), sy if sy != 0 else 1.0)
    out: list[MotifPiece] = []
    for p in pieces:
        if p.id in selected_ids:
            out.append(scale_piece_from_center(p, eff_sx, eff_sy, cx=cx, cy=cy))
        else:
            out.append(copy.deepcopy(p))
    return out


def rotate_pieces_around_anchor(
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
    angle_deg: float,
    anchor: Point,
) -> list[MotifPiece]:
    """Rotate selected pieces around ``anchor`` by ``angle_deg`` degrees."""
    rad = math.radians(angle_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    ax, ay = anchor

    def _rp(px: float, py: float) -> Point:
        dx, dy = px - ax, py - ay
        return (ax + dx * cos_a - dy * sin_a, ay + dx * sin_a + dy * cos_a)

    def _rv(dx: float, dy: float) -> Point:
        return (dx * cos_a - dy * sin_a, dx * sin_a + dy * cos_a)

    out: list[MotifPiece] = []
    for p in pieces:
        if p.id not in selected_ids:
            out.append(copy.deepcopy(p))
            continue
        new_anchors = [
            BezierAnchor(
                x=_rp(a.x, a.y)[0],
                y=_rp(a.x, a.y)[1],
                in_dx=_rv(a.in_dx, a.in_dy)[0],
                in_dy=_rv(a.in_dx, a.in_dy)[1],
                out_dx=_rv(a.out_dx, a.out_dy)[0],
                out_dy=_rv(a.out_dx, a.out_dy)[1],
                smooth=a.smooth,
            )
            for a in p.anchors
        ]
        new_points = [_rp(px, py) for px, py in p.points]
        new_holes = [[_rp(px, py) for px, py in ring] for ring in p.holes]
        out.append(
            MotifPiece(
                id=p.id,
                name=p.name,
                anchors=new_anchors,
                points=new_points,
                holes=new_holes,
                color_slot=p.color_slot,
                group_id=p.group_id,
                z_order=p.z_order,
            )
        )
    return out


def align_motif_pieces(
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
    mode: AlignAxisMode,
) -> list[MotifPiece]:
    """Align 1 piece to the [0, 1] board or 2+ pieces to their combined selection bounds."""
    sel = [p for p in pieces if p.id in selected_ids]
    if not sel:
        return [copy.deepcopy(p) for p in pieces]
    if len(sel) == 1:
        ref = (0.0, 0.0, 1.0, 1.0)
    else:
        b = selection_bounds_norm(pieces, selected_ids)
        if b is None:
            return [copy.deepcopy(p) for p in pieces]
        ref = b
    rmin_x, rmin_y, rmax_x, rmax_y = ref
    rcx = (rmin_x + rmax_x) * 0.5
    rcy = (rmin_y + rmax_y) * 0.5

    out: list[MotifPiece] = []
    for p in pieces:
        if p.id not in selected_ids:
            out.append(copy.deepcopy(p))
            continue
        bmin_x, bmin_y, bmax_x, bmax_y = piece_bounds_norm(p)
        dx = dy = 0.0
        if mode == "left":
            dx = rmin_x - bmin_x
        elif mode == "center_x":
            dx = rcx - (bmin_x + bmax_x) * 0.5
        elif mode == "right":
            dx = rmax_x - bmax_x
        elif mode == "top":
            dy = rmin_y - bmin_y
        elif mode == "center_y":
            dy = rcy - (bmin_y + bmax_y) * 0.5
        elif mode == "bottom":
            dy = rmax_y - bmax_y
        out.append(translate_piece(p, dx, dy))
    return out


def distribute_motif_pieces(
    pieces: Sequence[MotifPiece],
    selected_ids: set[str],
    axis: Literal["horizontal", "vertical"],
) -> list[MotifPiece]:
    """Evenly space 3+ selected motif pieces by center coordinate along ``axis``."""
    sel = [p for p in pieces if p.id in selected_ids]
    if len(sel) < 3:
        return [copy.deepcopy(p) for p in pieces]

    def _center(p: MotifPiece) -> float:
        bx0, by0, bx1, by1 = piece_bounds_norm(p)
        return (bx0 + bx1) * 0.5 if axis == "horizontal" else (by0 + by1) * 0.5

    ordered = sorted(sel, key=_center)
    first_c = _center(ordered[0])
    last_c = _center(ordered[-1])
    step = (last_c - first_c) / float(len(ordered) - 1)
    shift_by_id: dict[str, float] = {}
    for idx, p in enumerate(ordered):
        target = first_c + idx * step
        shift_by_id[p.id] = target - _center(p)

    out: list[MotifPiece] = []
    for p in pieces:
        d = shift_by_id.get(p.id)
        if d is None:
            out.append(copy.deepcopy(p))
        elif axis == "horizontal":
            out.append(translate_piece(p, d, 0.0))
        else:
            out.append(translate_piece(p, 0.0, d))
    return out


def toggle_anchor_smooth(piece: MotifPiece, anchor_idx: int) -> MotifPiece:
    """Toggle a Bezier anchor between smooth curve and sharp corner."""
    out = copy.deepcopy(piece)
    n = len(out.anchors)
    if not (0 <= anchor_idx < n):
        return out
    cur = out.anchors[anchor_idx]
    if cur.smooth:
        cur.smooth = False
        cur.in_dx = 0.0
        cur.in_dy = 0.0
        cur.out_dx = 0.0
        cur.out_dy = 0.0
    else:
        cur.smooth = True
        prev_a = out.anchors[(anchor_idx - 1) % n]
        next_a = out.anchors[(anchor_idx + 1) % n]
        tx = (next_a.x - prev_a.x) * 0.18
        ty = (next_a.y - prev_a.y) * 0.18
        cur.in_dx, cur.in_dy = -tx, -ty
        cur.out_dx, cur.out_dy = tx, ty
    return out


def _eval_cubic(p0: Point, p1: Point, p2: Point, p3: Point, t: float) -> Point:
    mt = 1.0 - t
    x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
    y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
    return (x, y)


def insert_bezier_anchor(piece: MotifPiece, norm_pt: Point) -> tuple[MotifPiece, int]:
    """Insert a new smooth Bezier anchor on the closest curve segment via de Casteljau."""
    out = copy.deepcopy(piece)
    n = len(out.anchors)
    if n < 2:
        return out, -1

    best_idx = 0
    best_t = 0.5
    best_dist = float("inf")
    for i in range(n):
        a0 = out.anchors[i]
        a1 = out.anchors[(i + 1) % n]
        p0 = (a0.x, a0.y)
        p1 = (a0.x + a0.out_dx, a0.y + a0.out_dy)
        p2 = (a1.x + a1.in_dx, a1.y + a1.in_dy)
        p3 = (a1.x, a1.y)
        for s in range(1, 20):
            t = s / 20.0
            q = _eval_cubic(p0, p1, p2, p3, t)
            d = math.hypot(q[0] - norm_pt[0], q[1] - norm_pt[1])
            if d < best_dist:
                best_dist = d
                best_idx = i
                best_t = t

    a0 = out.anchors[best_idx]
    a1 = out.anchors[(best_idx + 1) % n]
    p0 = (a0.x, a0.y)
    p1 = (a0.x + a0.out_dx, a0.y + a0.out_dy)
    p2 = (a1.x + a1.in_dx, a1.y + a1.in_dy)
    p3 = (a1.x, a1.y)

    def _lerp(u: Point, v: Point, t: float) -> Point:
        return (u[0] + (v[0] - u[0]) * t, u[1] + (v[1] - u[1]) * t)

    q0 = _lerp(p0, p1, best_t)
    q1 = _lerp(p1, p2, best_t)
    q2 = _lerp(p2, p3, best_t)
    r0 = _lerp(q0, q1, best_t)
    r1 = _lerp(q1, q2, best_t)
    mid = _lerp(r0, r1, best_t)

    a0.out_dx, a0.out_dy = q0[0] - p0[0], q0[1] - p0[1]
    a1.in_dx, a1.in_dy = q2[0] - p3[0], q2[1] - p3[1]
    new_anchor = BezierAnchor(
        x=mid[0],
        y=mid[1],
        in_dx=r0[0] - mid[0],
        in_dy=r0[1] - mid[1],
        out_dx=r1[0] - mid[0],
        out_dy=r1[1] - mid[1],
        smooth=True,
    )
    insert_at = best_idx + 1
    out.anchors.insert(insert_at, new_anchor)
    return out, insert_at


def delete_bezier_anchor(piece: MotifPiece, anchor_idx: int) -> MotifPiece:
    """Remove a Bezier anchor when more than 3 anchors remain."""
    out = copy.deepcopy(piece)
    if len(out.anchors) <= 3 or not (0 <= anchor_idx < len(out.anchors)):
        return out
    out.anchors.pop(anchor_idx)
    return out


def piece_vertices_and_segments(
    pieces: Sequence[MotifPiece],
    *,
    exclude_ids: set[str] | None = None,
) -> tuple[list[Point], list[tuple[Point, Point]]]:
    """Collect snap vertices & rough boundary segments from non-excluded motif pieces."""
    verts: list[Point] = []
    segs: list[tuple[Point, Point]] = []
    excl = exclude_ids or set()
    for p in pieces:
        if p.id in excl:
            continue
        bx0, by0, bx1, by1 = piece_bounds_norm(p)
        verts.extend(
            [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1), ((bx0 + bx1) * 0.5, (by0 + by1) * 0.5)]
        )
        if p.anchors:
            for a in p.anchors:
                verts.append((a.x, a.y))
        pts = piece_polygon_points(p, samples_per_segment=4)
        n = len(pts)
        for i in range(n):
            segs.append((pts[i], pts[(i + 1) % n]))
    return verts, segs


def build_turn_under_preview_polygons(
    pieces: Sequence[MotifPiece],
    allowance_in: float,
    *,
    width_in: float,
    height_in: float,
) -> list[list[Point]]:
    """Offset motif piece silhouettes outward by ``allowance_in`` inches for needle-turn preview."""
    w = max(0.5, float(width_in))
    h = max(0.5, float(height_in))
    allow = max(0.0, float(allowance_in))
    if allow <= 1e-6:
        return []
    outlines: list[list[Point]] = []
    for p in pieces:
        geom = piece_to_shapely(p)
        if geom.is_empty:
            continue
        phys = affinity.scale(geom, xfact=w, yfact=h, origin=(0.0, 0.0))
        expanded = phys.buffer(allow, join_style="round")
        geoms = [expanded] if isinstance(expanded, ShapelyPolygon) else list(expanded.geoms)
        for g in geoms:
            if isinstance(g, ShapelyPolygon) and not g.is_empty:
                ring = [(x / w, y / h) for x, y in list(g.exterior.coords)[:-1]]
                if len(ring) >= 3:
                    outlines.append(ring)
    return outlines


def svg_shapes_to_motif_pieces(
    shapes: Sequence[object],
    *,
    start_z: int = 0,
) -> list[MotifPiece]:
    """Normalize ``SvgAppliqueShape`` entries into editable [0, 1] ``MotifPiece``s."""
    if not shapes:
        return []
    all_pts: list[Point] = []
    raw_polys: list[tuple[str, list[Point], str | None]] = []
    for sh in shapes:
        pts = getattr(sh, "local_points", ())
        ox = float(getattr(sh, "offset_x_in", 0.0))
        oy = float(getattr(sh, "offset_y_in", 0.0))
        world = [(float(px) + ox, float(py) + oy) for px, py in pts]
        if len(world) >= 3:
            all_pts.extend(world)
            raw_polys.append(
                (str(getattr(sh, "name", "SVG Shape")), world, getattr(sh, "fill_hex", None))
            )
    if not raw_polys or not all_pts:
        return []

    xs = [p[0] for p in all_pts]
    ys = [p[1] for p in all_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span = max(1e-6, max(max_x - min_x, max_y - min_y))
    scale = 0.84 / span
    cx = (min_x + max_x) * 0.5
    cy = (min_y + max_y) * 0.5

    slot_by_hex: dict[str, int] = {}
    out: list[MotifPiece] = []
    for idx, (name, world, fill_hex) in enumerate(raw_polys):
        hex_key = (fill_hex or f"slot_{idx}").upper()
        if hex_key not in slot_by_hex:
            slot_by_hex[hex_key] = (len(slot_by_hex) % 6) + 1
        norm_pts = [(0.5 + (x - cx) * scale, 0.5 + (y - cy) * scale) for x, y in world]
        out.append(
            MotifPiece(
                id=_new_piece_id("svg"),
                name=name,
                points=norm_pts,
                color_slot=slot_by_hex[hex_key],
                z_order=start_z + idx,
            )
        )
    return out
