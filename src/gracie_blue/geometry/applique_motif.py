from __future__ import annotations

import copy
import math
import uuid

from shapely import affinity, make_valid
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from gracie_blue.models import (
    AppliqueMotif,
    BezierAnchor,
    FreeformPolygon,
    MotifPiece,
    Point,
)

MIN_PIECE_AREA = 1e-5


def _new_piece_id(prefix: str = "piece") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def sample_bezier_contour(
    anchors: list[BezierAnchor],
    samples_per_segment: int = 12,
) -> list[Point]:
    """Sample a closed cubic Bezier anchor loop into a polyline ring of Points."""
    n = len(anchors)
    if n < 3:
        return [(a.x, a.y) for a in anchors]
    steps = max(2, int(samples_per_segment))
    pts: list[Point] = []
    for i in range(n):
        a0 = anchors[i]
        a1 = anchors[(i + 1) % n]
        if (
            abs(a0.out_dx) < 1e-9
            and abs(a0.out_dy) < 1e-9
            and abs(a1.in_dx) < 1e-9
            and abs(a1.in_dy) < 1e-9
        ):
            pts.append((a0.x, a0.y))
            continue
        p0 = (a0.x, a0.y)
        c1 = (a0.x + a0.out_dx, a0.y + a0.out_dy)
        c2 = (a1.x + a1.in_dx, a1.y + a1.in_dy)
        p3 = (a1.x, a1.y)
        for s in range(steps):
            t = s / float(steps)
            mt = 1.0 - t
            b0 = mt * mt * mt
            b1 = 3.0 * mt * mt * t
            b2 = 3.0 * mt * t * t
            b3 = t * t * t
            x = b0 * p0[0] + b1 * c1[0] + b2 * c2[0] + b3 * p3[0]
            y = b0 * p0[1] + b1 * c1[1] + b2 * c2[1] + b3 * p3[1]
            pts.append((x, y))
    return pts


def piece_polygon_points(
    piece: MotifPiece,
    samples_per_segment: int = 12,
) -> list[Point]:
    """Return the outer closed polygon vertices for a MotifPiece."""
    if len(piece.anchors) >= 3:
        return sample_bezier_contour(piece.anchors, samples_per_segment=samples_per_segment)
    return list(piece.points)


def piece_to_shapely(
    piece: MotifPiece,
    samples_per_segment: int = 12,
) -> BaseGeometry:
    """Convert a MotifPiece (outer contour + interior holes) into a valid Shapely geometry."""
    outer = piece_polygon_points(piece, samples_per_segment=samples_per_segment)
    if len(outer) < 3:
        return ShapelyPolygon()
    holes = [ring for ring in piece.holes if len(ring) >= 3]
    geom: BaseGeometry = ShapelyPolygon(outer, holes)
    if not geom.is_valid:
        geom = make_valid(geom)
    if not geom.is_valid:
        geom = geom.buffer(0)
    return geom


def _extract_polygons(geom: BaseGeometry) -> list[ShapelyPolygon]:
    if geom.is_empty:
        return []
    gtype = geom.geom_type
    if gtype == "Polygon":
        poly = geom
        return [poly] if not poly.is_empty and poly.area >= MIN_PIECE_AREA else []  # type: ignore[list-item]
    if gtype in ("MultiPolygon", "GeometryCollection"):
        out: list[ShapelyPolygon] = []
        for sub in geom.geoms:  # type: ignore[attr-defined]
            out.extend(_extract_polygons(sub))
        return out
    return []


def _clean_ring(coords: object, *, clamp_unit: bool = True) -> list[Point]:
    pts = list(coords)  # type: ignore[arg-type]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    out: list[Point] = []
    for x, y in pts:
        fx, fy = float(x), float(y)
        if clamp_unit:
            fx = max(0.0, min(1.0, fx))
            fy = max(0.0, min(1.0, fy))
        out.append((fx, fy))
    return out


def shapely_to_pieces(
    geom: BaseGeometry,
    *,
    color_slot: int,
    base_name: str,
    group_id: str | None = None,
    z_order: int = 0,
    clamp_unit: bool = True,
) -> list[MotifPiece]:
    """Convert a Shapely geometry into one or more MotifPiece dataclasses."""
    polys = _extract_polygons(geom)
    pieces: list[MotifPiece] = []
    for i, poly in enumerate(polys):
        outer = _clean_ring(poly.exterior.coords, clamp_unit=clamp_unit)
        if len(outer) < 3:
            continue
        holes: list[list[Point]] = []
        for interior in poly.interiors:
            ring = _clean_ring(interior.coords, clamp_unit=clamp_unit)
            if len(ring) >= 3:
                holes.append(ring)
        pieces.append(
            MotifPiece(
                id=_new_piece_id("motif"),
                name=base_name if len(polys) == 1 else f"{base_name} #{i + 1}",
                anchors=[],
                points=outer,
                holes=holes,
                color_slot=color_slot,
                group_id=group_id,
                z_order=z_order,
            )
        )
    return pieces


def _reindex_z_orders(pieces: list[MotifPiece]) -> list[MotifPiece]:
    ordered = sorted(pieces, key=lambda p: p.z_order)
    result: list[MotifPiece] = []
    for idx, piece in enumerate(ordered):
        copied = copy.deepcopy(piece)
        copied.z_order = idx
        result.append(copied)
    return result


def boolean_weld_pieces(
    pieces: list[MotifPiece],
    selected_ids: set[str],
) -> list[MotifPiece]:
    """Union all selected MotifPieces into a single welded piece (or multi-piece if disjoint)."""
    if len(selected_ids) < 2:
        return [copy.deepcopy(p) for p in pieces]
    selected = [p for p in pieces if p.id in selected_ids]
    if len(selected) < 2:
        return [copy.deepcopy(p) for p in pieces]
    remaining = [copy.deepcopy(p) for p in pieces if p.id not in selected_ids]
    geoms = [piece_to_shapely(p) for p in selected]
    geoms = [g for g in geoms if not g.is_empty]
    if not geoms:
        return [copy.deepcopy(p) for p in pieces]
    welded_geom = unary_union(geoms)
    selected_sorted = sorted(selected, key=lambda p: p.z_order)
    template = selected_sorted[0]
    welded_pieces = shapely_to_pieces(
        welded_geom,
        color_slot=template.color_slot,
        base_name=f"{template.name} (Welded)",
        group_id=template.group_id,
        z_order=template.z_order,
    )
    if not welded_pieces:
        return [copy.deepcopy(p) for p in pieces]
    return _reindex_z_orders(remaining + welded_pieces)


def boolean_punch_hole(
    pieces: list[MotifPiece],
    cutter_id: str,
    target_ids: set[str] | None = None,
) -> list[MotifPiece]:
    """Subtract a cutter MotifPiece from target pieces underneath it, creating real holes."""
    cutter = next((p for p in pieces if p.id == cutter_id), None)
    if cutter is None:
        return [copy.deepcopy(p) for p in pieces]
    cutter_geom = piece_to_shapely(cutter)
    if cutter_geom.is_empty:
        return [copy.deepcopy(p) for p in pieces]

    out: list[MotifPiece] = []
    for piece in pieces:
        if piece.id == cutter_id:
            continue
        is_target = (target_ids is None) or (piece.id in target_ids)
        if not is_target:
            out.append(copy.deepcopy(piece))
            continue
        target_geom = piece_to_shapely(piece)
        if target_geom.is_empty or not target_geom.intersects(cutter_geom):
            out.append(copy.deepcopy(piece))
            continue
        diff_geom = target_geom.difference(cutter_geom)
        if not diff_geom.is_valid:
            diff_geom = make_valid(diff_geom)
        punched = shapely_to_pieces(
            diff_geom,
            color_slot=piece.color_slot,
            base_name=piece.name,
            group_id=piece.group_id,
            z_order=piece.z_order,
        )
        out.extend(punched)
    return _reindex_z_orders(out)


def apply_underlap_bulk_trim(
    pieces: list[MotifPiece],
    overlap_margin_norm: float = 0.025,
) -> list[MotifPiece]:
    """Trim overlapped core behind upper appliqué layers while keeping a sewing underlap margin."""
    ordered = sorted(pieces, key=lambda p: p.z_order)
    if len(ordered) < 2:
        return [copy.deepcopy(p) for p in pieces]

    geoms = [piece_to_shapely(p) for p in ordered]
    margin = max(0.0, float(overlap_margin_norm))
    trimmed_all: list[MotifPiece] = []

    for i, piece in enumerate(ordered):
        lower_geom = geoms[i]
        if lower_geom.is_empty:
            continue
        upper_geoms = [g for g in geoms[i + 1 :] if not g.is_empty]
        if not upper_geoms:
            trimmed_all.append(copy.deepcopy(piece))
            continue
        upper_union = unary_union(upper_geoms)
        trim_core = upper_union.buffer(-margin) if margin > 1e-6 else upper_union
        if trim_core.is_empty or not lower_geom.intersects(trim_core):
            trimmed_all.append(copy.deepcopy(piece))
            continue
        reduced = lower_geom.difference(trim_core)
        if not reduced.is_valid:
            reduced = make_valid(reduced)
        new_pieces = shapely_to_pieces(
            reduced,
            color_slot=piece.color_slot,
            base_name=piece.name,
            group_id=piece.group_id,
            z_order=piece.z_order,
        )
        if new_pieces:
            trimmed_all.extend(new_pieces)
    return _reindex_z_orders(trimmed_all)


def _rotate_point_center(x: float, y: float, angle_rad: float) -> Point:
    dx, dy = x - 0.5, y - 0.5
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return (0.5 + dx * c - dy * s, 0.5 + dx * s + dy * c)


def _rotate_vec(dx: float, dy: float, angle_rad: float) -> Point:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return (dx * c - dy * s, dx * s + dy * c)


def rotate_piece_around_center(piece: MotifPiece, angle_deg: float) -> MotifPiece:
    """Return a rotated copy of a MotifPiece around motif center (0.5, 0.5)."""
    rad = math.radians(angle_deg)
    new_anchors: list[BezierAnchor] = []
    for a in piece.anchors:
        rx, ry = _rotate_point_center(a.x, a.y, rad)
        in_dx, in_dy = _rotate_vec(a.in_dx, a.in_dy, rad)
        out_dx, out_dy = _rotate_vec(a.out_dx, a.out_dy, rad)
        new_anchors.append(
            BezierAnchor(
                x=rx,
                y=ry,
                in_dx=in_dx,
                in_dy=in_dy,
                out_dx=out_dx,
                out_dy=out_dy,
                smooth=a.smooth,
            )
        )
    new_points = [_rotate_point_center(px, py, rad) for px, py in piece.points]
    new_holes = [[_rotate_point_center(px, py, rad) for px, py in ring] for ring in piece.holes]
    return MotifPiece(
        id=_new_piece_id("sym"),
        name=piece.name,
        anchors=new_anchors,
        points=new_points,
        holes=new_holes,
        color_slot=piece.color_slot,
        group_id=piece.group_id,
        z_order=piece.z_order,
    )


def translate_piece(piece: MotifPiece, dx: float, dy: float) -> MotifPiece:
    """Return a translated copy of a MotifPiece within normalized motif space."""
    new_anchors = [
        BezierAnchor(
            x=a.x + dx,
            y=a.y + dy,
            in_dx=a.in_dx,
            in_dy=a.in_dy,
            out_dx=a.out_dx,
            out_dy=a.out_dy,
            smooth=a.smooth,
        )
        for a in piece.anchors
    ]
    new_points = [(px + dx, py + dy) for px, py in piece.points]
    new_holes = [[(px + dx, py + dy) for px, py in ring] for ring in piece.holes]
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


def scale_piece_from_center(
    piece: MotifPiece,
    sx: float,
    sy: float,
    cx: float = 0.5,
    cy: float = 0.5,
) -> MotifPiece:
    """Return a scaled copy of a MotifPiece around (cx, cy)."""
    new_anchors = [
        BezierAnchor(
            x=cx + (a.x - cx) * sx,
            y=cy + (a.y - cy) * sy,
            in_dx=a.in_dx * sx,
            in_dy=a.in_dy * sy,
            out_dx=a.out_dx * sx,
            out_dy=a.out_dy * sy,
            smooth=a.smooth,
        )
        for a in piece.anchors
    ]
    new_points = [(cx + (px - cx) * sx, cy + (py - cy) * sy) for px, py in piece.points]
    new_holes = [
        [(cx + (px - cx) * sx, cy + (py - cy) * sy) for px, py in ring]
        for ring in piece.holes
    ]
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


def apply_radial_symmetry(
    pieces: list[MotifPiece],
    selected_ids: set[str],
    folds: int = 4,
) -> list[MotifPiece]:
    """Duplicate selected pieces into k-fold radial symmetry copies around (0.5, 0.5)."""
    k = max(2, int(folds))
    if not selected_ids:
        return [copy.deepcopy(p) for p in pieces]
    out = [copy.deepcopy(p) for p in pieces]
    max_z = max((p.z_order for p in out), default=-1)
    for piece in pieces:
        if piece.id not in selected_ids:
            continue
        for step in range(1, k):
            angle = 360.0 * step / float(k)
            max_z += 1
            clone = rotate_piece_around_center(piece, angle)
            clone.name = f"{piece.name} ({int(round(angle))}°)"
            clone.z_order = max_z
            out.append(clone)
    return _reindex_z_orders(out)


def build_preset_motif_piece(
    kind: str,
    *,
    cx: float = 0.5,
    cy: float = 0.5,
    rx: float = 0.22,
    ry: float = 0.22,
    color_slot: int = 1,
    name: str | None = None,
    z_order: int = 0,
) -> MotifPiece:
    """Create an editable MotifPiece with Bezier anchors from a built-in appliqué preset."""
    norm_kind = kind.strip().lower()
    k = 0.5522847498
    anchors: list[BezierAnchor] = []
    points: list[Point] = []
    default_label = "Piece"

    if norm_kind == "circle":
        default_label = "Circle"
        anchors = [
            BezierAnchor(cx, cy - ry, -rx * k, 0.0, rx * k, 0.0, True),
            BezierAnchor(cx + rx, cy, 0.0, -ry * k, 0.0, ry * k, True),
            BezierAnchor(cx, cy + ry, rx * k, 0.0, -rx * k, 0.0, True),
            BezierAnchor(cx - rx, cy, 0.0, ry * k, 0.0, -ry * k, True),
        ]
    elif norm_kind == "petal":
        default_label = "Petal"
        anchors = [
            BezierAnchor(cx, cy - ry, rx * 0.55, ry * 0.15, rx * 0.55, ry * 0.15, False),
            BezierAnchor(cx + rx * 0.68, cy - ry * 0.05, 0.0, -ry * 0.45, 0.0, ry * 0.55, True),
            BezierAnchor(cx, cy + ry, rx * 0.45, -ry * 0.05, -rx * 0.45, -ry * 0.05, False),
            BezierAnchor(cx - rx * 0.68, cy - ry * 0.05, 0.0, ry * 0.55, 0.0, -ry * 0.45, True),
        ]
    elif norm_kind == "leaf":
        default_label = "Leaf"
        anchors = [
            BezierAnchor(cx, cy - ry, 0.0, 0.0, rx * 0.9, ry * 0.25, False),
            BezierAnchor(
                cx + rx * 0.68, cy + ry * 0.05, rx * 0.05, -ry * 0.45, -rx * 0.1, ry * 0.55, True
            ),
            BezierAnchor(cx, cy + ry, 0.0, 0.0, -rx * 0.9, -ry * 0.25, False),
            BezierAnchor(
                cx - rx * 0.68, cy + ry * 0.05, -rx * 0.05, ry * 0.45, rx * 0.1, -ry * 0.55, True
            ),
        ]
    elif norm_kind == "teardrop":
        default_label = "Teardrop"
        anchors = [
            BezierAnchor(cx, cy - ry, 0.0, 0.0, rx * 0.3, ry * 0.5, False),
            BezierAnchor(cx + rx * 0.72, cy + ry * 0.35, 0.0, -ry * 0.45, 0.0, ry * 0.42, True),
            BezierAnchor(cx, cy + ry, rx * 0.45, 0.0, -rx * 0.45, 0.0, True),
            BezierAnchor(cx - rx * 0.72, cy + ry * 0.35, 0.0, ry * 0.42, 0.0, -ry * 0.45, True),
        ]
    elif norm_kind == "heart":
        default_label = "Heart"
        anchors = [
            BezierAnchor(
                cx, cy - ry * 0.42, -rx * 0.18, -ry * 0.38, rx * 0.18, -ry * 0.38, False
            ),
            BezierAnchor(
                cx + rx * 0.95, cy - ry * 0.35, -rx * 0.15, -ry * 0.48, 0.0, ry * 0.48, True
            ),
            BezierAnchor(cx, cy + ry, rx * 0.42, -ry * 0.25, -rx * 0.42, -ry * 0.25, False),
            BezierAnchor(
                cx - rx * 0.95, cy - ry * 0.35, 0.0, ry * 0.48, rx * 0.15, -ry * 0.48, True
            ),
        ]
    elif norm_kind == "stem":
        default_label = "Stem"
        w = max(0.025, rx * 0.16)
        anchors = [
            BezierAnchor(cx - w, cy - ry, 0.0, 0.0, w * 0.2, 0.0, False),
            BezierAnchor(cx + w, cy - ry, -w * 0.2, 0.0, rx * 0.45, ry * 0.75, False),
            BezierAnchor(cx + w, cy + ry, rx * 0.45, -ry * 0.75, -w * 0.2, 0.0, False),
            BezierAnchor(cx - w, cy + ry, w * 0.2, 0.0, rx * 0.45, -ry * 0.75, False),
        ]
    elif norm_kind == "star":
        default_label = "Star"
        r_in = 0.42
        for i in range(10):
            ang = -math.pi / 2.0 + i * (math.pi / 5.0)
            rad_x = rx if i % 2 == 0 else rx * r_in
            rad_y = ry if i % 2 == 0 else ry * r_in
            anchors.append(
                BezierAnchor(
                    x=cx + rad_x * math.cos(ang),
                    y=cy + rad_y * math.sin(ang),
                    smooth=False,
                )
            )
    else:
        default_label = "Oval"
        anchors = [
            BezierAnchor(cx, cy - ry, -rx * k, 0.0, rx * k, 0.0, True),
            BezierAnchor(cx + rx, cy, 0.0, -ry * k, 0.0, ry * k, True),
            BezierAnchor(cx, cy + ry, rx * k, 0.0, -rx * k, 0.0, True),
            BezierAnchor(cx - rx, cy, 0.0, ry * k, 0.0, -ry * k, True),
        ]

    return MotifPiece(
        id=_new_piece_id(norm_kind or "piece"),
        name=name or default_label,
        anchors=anchors,
        points=points,
        color_slot=color_slot,
        z_order=z_order,
    )


def stamp_motif_to_freeform_polygons(
    motif: AppliqueMotif,
    *,
    x_in: float,
    y_in: float,
    width_in: float | None = None,
    height_in: float | None = None,
    slot_fabrics: dict[int, str] | None = None,
    group_id: str | None = None,
    samples_per_segment: int = 12,
) -> list[FreeformPolygon]:
    """Instantiate an AppliqueMotif as Z-ordered FreeformPolygons in quilt inches."""
    w_in = float(width_in if width_in is not None else motif.default_width_in)
    h_in = float(height_in if height_in is not None else motif.default_height_in)
    motif_gid = group_id or f"motif_{uuid.uuid4().hex[:10]}"
    slots_map = slot_fabrics or {}
    ordered = sorted(motif.pieces, key=lambda p: p.z_order)
    result: list[FreeformPolygon] = []

    for piece in ordered:
        outer_norm = piece_polygon_points(piece, samples_per_segment=samples_per_segment)
        if len(outer_norm) < 3:
            continue
        world_outer = [
            (x_in + (px - 0.5) * w_in, y_in + (py - 0.5) * h_in)
            for px, py in outer_norm
        ]
        xs = [p[0] for p in world_outer]
        ys = [p[1] for p in world_outer]
        pcx = 0.5 * (min(xs) + max(xs))
        pcy = 0.5 * (min(ys) + max(ys))
        local_outer = [(wx - pcx, wy - pcy) for wx, wy in world_outer]
        local_holes = [
            [
                ((x_in + (hx - 0.5) * w_in) - pcx, (y_in + (hy - 0.5) * h_in) - pcy)
                for hx, hy in ring
            ]
            for ring in piece.holes
            if len(ring) >= 3
        ]
        result.append(
            FreeformPolygon(
                id=_new_piece_id("ffp"),
                points=local_outer,
                holes=local_holes,
                x_in=pcx,
                y_in=pcy,
                fabric_id=slots_map.get(piece.color_slot),
                name=f"{motif.name}: {piece.name}",
                motif_group_id=motif_gid,
            )
        )
    return result


def piece_bounds_norm(piece: MotifPiece) -> tuple[float, float, float, float]:
    """Return (min_x, min_y, max_x, max_y) in normalized coordinates."""
    pts = piece_polygon_points(piece)
    if not pts:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def scale_shapely_piece_uniform(
    piece: MotifPiece, factor: float, origin: Point = (0.5, 0.5)
) -> MotifPiece:
    """Scale a MotifPiece uniformly using Shapely or Bezier coordinates."""
    if piece.anchors:
        return scale_piece_from_center(piece, factor, factor, origin[0], origin[1])
    geom = piece_to_shapely(piece)
    scaled = affinity.scale(geom, xfact=factor, yfact=factor, origin=origin)
    out = shapely_to_pieces(
        scaled,
        color_slot=piece.color_slot,
        base_name=piece.name,
        group_id=piece.group_id,
        z_order=piece.z_order,
    )
    return out[0] if out else copy.deepcopy(piece)
