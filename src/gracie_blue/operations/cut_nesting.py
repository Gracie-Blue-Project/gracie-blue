from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from shapely import affinity, make_valid
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.geometry import box as shapely_box

from gracie_blue.models import Point, QuiltDocument
from gracie_blue.operations.cut_pieces import (
    CollectedCutPiece,
    collect_quilt_cut_pieces,
)

GrainMode = Literal["locked_0_180", "rot_90", "free"]


@dataclass(frozen=True)
class CutterBedPreset:
    """Standard laser cutter, digital cutting mat, and WOF strip sheet preset."""

    key: str
    name: str
    width_in: float
    height_in: float
    notes: str = ""


CUTTER_BED_PRESETS: tuple[CutterBedPreset, ...] = (
    CutterBedPreset("cricut_12x12", 'Cricut / Silhouette 12" × 12" Mat', 11.5, 11.5),
    CutterBedPreset("cricut_12x24", 'Cricut / Silhouette 12" × 24" Mat', 11.5, 23.5),
    CutterBedPreset("glowforge", 'Glowforge Bed (19.5" × 10.9")', 19.5, 10.9),
    CutterBedPreset("laser_24x18", 'Standard Laser Bed (24" × 18")', 24.0, 18.0),
    CutterBedPreset("laser_36x24", 'Large Laser Bed (36" × 24")', 36.0, 24.0),
    CutterBedPreset("wof_strip", 'Half-Yard / WOF Bolt Sheet (40" × 18")', 40.0, 18.0),
)


@dataclass
class CutSheetConfig:
    """Configuration for 2D nesting, seam allowances, grain locking, and CAM output."""

    sheet_width_in: float = 24.0
    sheet_height_in: float = 18.0
    margin_in: float = 0.25
    seam_allowance_in: float | None = None
    kerf_spacing_in: float = 0.125
    grain_mode: GrainMode = "rot_90"
    blunt_dog_ears: bool = True
    dog_ear_miter_limit: float = 1.65
    include_score_lines: bool = True
    include_labels: bool = True
    include_calibration_square: bool = True
    include_hidden: bool = False


@dataclass(frozen=True)
class NestedCutPiece:
    """One cut + score polygon nested at physical coordinates onto a cut sheet."""

    piece_id: str
    label: str
    fabric_id: str | None
    fabric_name: str
    source_label: str
    rotation_deg: float
    cut_outline_in: list[Point]
    cut_holes_in: tuple[tuple[Point, ...], ...]
    score_outline_in: list[Point]
    score_holes_in: tuple[tuple[Point, ...], ...]
    label_pos_in: Point
    bounds_in: tuple[float, float, float, float]


@dataclass(frozen=True)
class NestedCutSheet:
    """One physical sheet / cutting mat page packed for a single fabric."""

    sheet_index: int
    global_sheet_number: int
    fabric_id: str | None
    fabric_name: str
    color_hex: str
    sheet_width_in: float
    sheet_height_in: float
    margin_in: float
    pieces: list[NestedCutPiece] = field(default_factory=list)
    utilization_pct: float = 0.0
    calibration_rect_in: tuple[float, float, float, float] | None = None


@dataclass(frozen=True)
class NestedCutPlan:
    """Complete multi-fabric nested cut-sheet layout ready for SVG/DXF export."""

    quilt_name: str
    config: CutSheetConfig
    sheets: list[NestedCutSheet]
    oversized_piece_ids: list[str]
    total_piece_count: int
    average_utilization_pct: float


def _as_largest_polygon(geom: object) -> ShapelyPolygon:
    gtype = getattr(geom, "geom_type", "")
    if gtype == "Polygon":
        return geom  # type: ignore[return-value]
    if gtype in ("MultiPolygon", "GeometryCollection"):
        polys = [g for g in geom.geoms if getattr(g, "geom_type", "") == "Polygon" and g.area > 0]  # type: ignore[attr-defined]
        if polys:
            return max(polys, key=lambda g: g.area)  # type: ignore[return-value]
    return ShapelyPolygon()


def _ring_coords(coords: object) -> list[Point]:
    pts = list(coords)  # type: ignore[arg-type]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return [(float(x), float(y)) for x, y in pts]


def offset_cut_geometry(
    points_in: list[Point],
    holes_in: tuple[tuple[Point, ...], ...] = (),
    *,
    seam_allowance_in: float = 0.25,
    blunt_dog_ears: bool = True,
    dog_ear_miter_limit: float = 1.65,
) -> tuple[ShapelyPolygon, ShapelyPolygon]:
    """Return (cut_poly, score_poly) in local polygon coordinates.

    When ``blunt_dog_ears=True`` and ``dog_ear_miter_limit=1.65``, 90-degree square corners stay
    exact (miter ratio ~1.414 < 1.65) while sharp 45-degree acute dog-ear tips (ratio ~2.613) are
    neatly blunted so they sew cleanly without protruding ears.
    """
    score_geom = ShapelyPolygon(points_in, [list(h) for h in holes_in if len(h) >= 3])
    if not score_geom.is_valid:
        score_geom = make_valid(score_geom)
    score_poly = _as_largest_polygon(score_geom)
    if score_poly.is_empty:
        return (ShapelyPolygon(), ShapelyPolygon())

    sa = max(0.0, float(seam_allowance_in))
    if sa <= 1e-6:
        return (score_poly, score_poly)

    miter = float(dog_ear_miter_limit) if blunt_dog_ears else 12.0
    ext_only = ShapelyPolygon(score_poly.exterior)
    cut_ext_geom = ext_only.buffer(sa, join_style="mitre", mitre_limit=miter)
    cut_poly = _as_largest_polygon(cut_ext_geom)
    if cut_poly.is_empty:
        return (score_poly, score_poly)

    surviving_holes: list[list[Point]] = []
    for interior in score_poly.interiors:
        hole_poly = ShapelyPolygon(interior)
        if not hole_poly.is_valid:
            hole_poly = _as_largest_polygon(make_valid(hole_poly))
        shrunk = _as_largest_polygon(
            hole_poly.buffer(-sa, join_style="mitre", mitre_limit=miter)
        )
        if not shrunk.is_empty and shrunk.area > 1e-4:
            coords = _ring_coords(shrunk.exterior.coords)
            if len(coords) >= 3:
                surviving_holes.append(coords)

    if surviving_holes:
        cut_poly = _as_largest_polygon(ShapelyPolygon(cut_poly.exterior, surviving_holes))
    return (cut_poly, score_poly)


def _rotation_candidates(grain_mode: GrainMode) -> tuple[float, ...]:
    if grain_mode == "locked_0_180":
        return (0.0, 180.0)
    if grain_mode == "free":
        return (0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0)
    return (0.0, 90.0, 180.0, 270.0)


@dataclass
class _PlacedEntry:
    piece: NestedCutPiece
    cut_geom: ShapelyPolygon
    guard_geom: ShapelyPolygon
    bounds: tuple[float, float, float, float]


@dataclass
class _OpenSheet:
    fabric_id: str | None
    fabric_name: str
    color_hex: str
    sheet_index: int
    width_in: float
    height_in: float
    margin_in: float
    calibration_rect_in: tuple[float, float, float, float] | None
    calibration_guard: ShapelyPolygon | None
    entries: list[_PlacedEntry] = field(default_factory=list)
    anchors: list[Point] = field(default_factory=list)


def _make_open_sheet(
    *,
    fabric_id: str | None,
    fabric_name: str,
    color_hex: str,
    sheet_index: int,
    width_in: float,
    height_in: float,
    margin_in: float,
    kerf_in: float,
    include_calibration: bool,
) -> _OpenSheet:
    cal_rect: tuple[float, float, float, float] | None = None
    cal_guard: ShapelyPolygon | None = None
    if (
        include_calibration
        and (width_in - 2 * margin_in) >= 2.0
        and (height_in - 2 * margin_in) >= 1.5
    ):
        cx0 = max(margin_in, width_in - margin_in - 1.0)
        cy0 = margin_in
        cal_rect = (cx0, cy0, 1.0, 1.0)
        pad = max(0.0, kerf_in * 0.995)
        cal_guard = shapely_box(cx0 - pad, cy0 - pad, cx0 + 1.0 + pad, cy0 + 1.0 + pad)
    return _OpenSheet(
        fabric_id=fabric_id,
        fabric_name=fabric_name,
        color_hex=color_hex,
        sheet_index=sheet_index,
        width_in=width_in,
        height_in=height_in,
        margin_in=margin_in,
        calibration_rect_in=cal_rect,
        calibration_guard=cal_guard,
        anchors=[(margin_in, margin_in)],
    )


def _place_on_sheet(
    sheet: _OpenSheet,
    *,
    cp: CollectedCutPiece,
    fabric_name: str,
    variants: list[tuple[float, ShapelyPolygon, ShapelyPolygon]],
    kerf_in: float,
) -> bool:
    usable_x1 = sheet.width_in - sheet.margin_in + 1e-6
    usable_y1 = sheet.height_in - sheet.margin_in + 1e-6
    x_min_lim = sheet.margin_in - 1e-6
    y_min_lim = sheet.margin_in - 1e-6

    best_score: tuple[float, float, float] | None = None
    best_payload: tuple[float, ShapelyPolygon, ShapelyPolygon] | None = None

    # Deduplicate & sort top-left anchors so we probe compact positions first
    sorted_anchors = sorted(
        {(round(ax, 4), round(ay, 4)) for ax, ay in sheet.anchors},
        key=lambda a: (a[1], a[0]),
    )
    if len(sorted_anchors) > 48:
        sorted_anchors = sorted_anchors[:48]

    for deg, base_cut, base_score in variants:
        cx0, cy0, cx1, cy1 = base_cut.bounds
        pw = cx1 - cx0
        ph = cy1 - cy0
        if pw > (usable_x1 - x_min_lim) + 1e-5 or ph > (usable_y1 - y_min_lim) + 1e-5:
            continue

        for ax, ay in sorted_anchors:
            if ax + pw > usable_x1 or ay + ph > usable_y1:
                continue
            dx = ax - cx0
            dy = ay - cy0
            cand_bounds = (ax, ay, ax + pw, ay + ph)

            if sheet.calibration_guard is not None:
                gb = sheet.calibration_guard.bounds
                if not (
                    cand_bounds[2] <= gb[0]
                    or cand_bounds[0] >= gb[2]
                    or cand_bounds[3] <= gb[1]
                    or cand_bounds[1] >= gb[3]
                ):
                    continue

            cand_cut = affinity.translate(base_cut, xoff=dx, yoff=dy)
            collides = False
            for existing in sheet.entries:
                eb = existing.guard_geom.bounds
                if (
                    cand_bounds[2] <= eb[0]
                    or cand_bounds[0] >= eb[2]
                    or cand_bounds[3] <= eb[1]
                    or cand_bounds[1] >= eb[3]
                ):
                    continue
                if cand_cut.intersects(existing.guard_geom):
                    collides = True
                    break
            if collides:
                continue

            score_key = (cand_bounds[3], cand_bounds[2], ay)
            if best_score is None or score_key < best_score:
                best_score = score_key
                cand_score = affinity.translate(base_score, xoff=dx, yoff=dy)
                best_payload = (deg, cand_cut, cand_score)
                # Early exit on tightest possible top-left placement
                if ay <= sheet.margin_in + 0.01 and ax <= sheet.margin_in + 0.01:
                    break
        if best_score is not None and best_score[2] <= sheet.margin_in + 0.01:
            break

    if best_payload is None:
        return False

    deg, final_cut, final_score = best_payload
    fb = final_cut.bounds
    guard = (
        _as_largest_polygon(final_cut.buffer(max(0.0, kerf_in * 0.995)))
        if kerf_in > 1e-6
        else final_cut
    )
    rep_pt = final_cut.representative_point()
    cut_holes = tuple(tuple(_ring_coords(h.coords)) for h in final_cut.interiors)
    score_holes = tuple(tuple(_ring_coords(h.coords)) for h in final_score.interiors)
    label = cp.label or cp.block_name or cp.piece_id
    nested = NestedCutPiece(
        piece_id=cp.piece_id,
        label=label,
        fabric_id=cp.fabric_id,
        fabric_name=fabric_name,
        source_label=cp.source_label,
        rotation_deg=deg,
        cut_outline_in=_ring_coords(final_cut.exterior.coords),
        cut_holes_in=cut_holes,
        score_outline_in=_ring_coords(final_score.exterior.coords),
        score_holes_in=score_holes,
        label_pos_in=(float(rep_pt.x), float(rep_pt.y)),
        bounds_in=(float(fb[0]), float(fb[1]), float(fb[2]), float(fb[3])),
    )
    sheet.entries.append(
        _PlacedEntry(piece=nested, cut_geom=final_cut, guard_geom=guard, bounds=fb)
    )
    # Candidate anchors: right of piece, below piece, and same-bbox TL (for triangle interlocking!)
    sheet.anchors.extend(
        [
            (fb[2] + kerf_in, fb[1]),
            (fb[0], fb[3] + kerf_in),
            (fb[0], fb[1]),
        ]
    )
    return True


def build_nested_cut_plan(
    doc: QuiltDocument,
    config: CutSheetConfig | None = None,
) -> NestedCutPlan:
    """Nest every quilt cut piece by fabric onto cutter sheets with offset, kerf & grain rules."""
    cfg = config or CutSheetConfig()
    sa = (
        max(0.0, float(cfg.seam_allowance_in))
        if cfg.seam_allowance_in is not None
        else max(0.0, float(doc.seam_allowance_in))
    )
    kerf = max(0.0, float(cfg.kerf_spacing_in))
    margin = max(0.0, float(cfg.margin_in))
    sheet_w = max(2.0, float(cfg.sheet_width_in))
    sheet_h = max(2.0, float(cfg.sheet_height_in))
    rotations = _rotation_candidates(cfg.grain_mode)

    bundle = collect_quilt_cut_pieces(doc, include_hidden=cfg.include_hidden, need_polygons=True)
    grouped: dict[str | None, list[CollectedCutPiece]] = defaultdict(list)
    for cp in bundle.pieces:
        if len(cp.points_in) >= 3 and cp.finished_area_sq_in > 1e-6:
            grouped[cp.fabric_id].append(cp)

    def _fabric_sort_key(fid: str | None) -> tuple[int, str]:
        if fid is not None and fid in doc.fabrics:
            return (0, doc.fabrics[fid].name.lower())
        return (1, "zzz_unassigned")

    all_open_sheets: list[_OpenSheet] = []
    oversized_ids: list[str] = []

    for fid in sorted(grouped.keys(), key=_fabric_sort_key):
        fab = doc.fabrics.get(fid) if fid is not None else None
        fab_name = fab.name if fab is not None else "Unassigned"
        fab_hex = fab.color_hex if fab is not None else "#D1D5DB"

        # Sort pieces largest area first for crisp FFD-like 2D packing
        fab_pieces = sorted(
            grouped[fid],
            key=lambda p: (-p.finished_area_sq_in, -p.finished_long_in, p.piece_id),
        )
        fab_sheets: list[_OpenSheet] = []

        for cp in fab_pieces:
            base_cut, base_score = offset_cut_geometry(
                cp.points_in,
                cp.holes_in,
                seam_allowance_in=sa,
                blunt_dog_ears=cfg.blunt_dog_ears,
                dog_ear_miter_limit=cfg.dog_ear_miter_limit,
            )
            if base_cut.is_empty:
                continue

            variants: list[tuple[float, ShapelyPolygon, ShapelyPolygon]] = []
            origin = base_cut.centroid
            for deg in rotations:
                if abs(deg) < 1e-6:
                    r_cut, r_score = base_cut, base_score
                else:
                    r_cut = _as_largest_polygon(affinity.rotate(base_cut, deg, origin=origin))
                    r_score = _as_largest_polygon(affinity.rotate(base_score, deg, origin=origin))
                if not r_cut.is_empty:
                    # Normalize each rotated variant to (0, 0) origin for fast anchor translation
                    b = r_cut.bounds
                    n_cut = affinity.translate(r_cut, xoff=-b[0], yoff=-b[1])
                    n_score = affinity.translate(r_score, xoff=-b[0], yoff=-b[1])
                    variants.append((deg, n_cut, n_score))

            placed = False
            for sh in fab_sheets:
                if _place_on_sheet(
                    sh,
                    cp=cp,
                    fabric_name=fab_name,
                    variants=variants,
                    kerf_in=kerf,
                ):
                    placed = True
                    break

            if not placed:
                # Check if piece fits cleanly on a fresh standard sheet
                usable_w = max(0.5, sheet_w - 2.0 * margin)
                usable_h = max(0.5, sheet_h - 2.0 * margin)
                fits_standard = any(
                    (v[1].bounds[2] - v[1].bounds[0]) <= usable_w + 1e-5
                    and (v[1].bounds[3] - v[1].bounds[1]) <= usable_h + 1e-5
                    for v in variants
                )
                if fits_standard:
                    sh = _make_open_sheet(
                        fabric_id=fid,
                        fabric_name=fab_name,
                        color_hex=fab_hex,
                        sheet_index=len(fab_sheets) + 1,
                        width_in=sheet_w,
                        height_in=sheet_h,
                        margin_in=margin,
                        kerf_in=kerf,
                        include_calibration=cfg.include_calibration_square,
                    )
                    _place_on_sheet(
                        sh,
                        cp=cp,
                        fabric_name=fab_name,
                        variants=variants,
                        kerf_in=kerf,
                    )
                    fab_sheets.append(sh)
                else:
                    # Auto-size dedicated oversized sheet for continuous strip/border exceeding bed
                    smallest_var = min(
                        variants,
                        key=lambda v: max(
                            v[1].bounds[2] - v[1].bounds[0],
                            v[1].bounds[3] - v[1].bounds[1],
                        ),
                    )
                    vw = smallest_var[1].bounds[2] - smallest_var[1].bounds[0]
                    vh = smallest_var[1].bounds[3] - smallest_var[1].bounds[1]
                    over_w = max(sheet_w, vw + 2.0 * margin + 0.25)
                    over_h = max(sheet_h, vh + 2.0 * margin + 0.25)
                    sh = _make_open_sheet(
                        fabric_id=fid,
                        fabric_name=fab_name,
                        color_hex=fab_hex,
                        sheet_index=len(fab_sheets) + 1,
                        width_in=over_w,
                        height_in=over_h,
                        margin_in=margin,
                        kerf_in=kerf,
                        include_calibration=cfg.include_calibration_square,
                    )
                    _place_on_sheet(
                        sh,
                        cp=cp,
                        fabric_name=fab_name,
                        variants=[smallest_var],
                        kerf_in=kerf,
                    )
                    fab_sheets.append(sh)
                    oversized_ids.append(cp.piece_id)

        all_open_sheets.extend(fab_sheets)

    final_sheets: list[NestedCutSheet] = []
    for global_idx, sh in enumerate(all_open_sheets, start=1):
        usable_area = max(
            1e-4,
            (sh.width_in - 2.0 * sh.margin_in) * (sh.height_in - 2.0 * sh.margin_in),
        )
        pieces_area = sum(entry.cut_geom.area for entry in sh.entries)
        util = min(100.0, (pieces_area / usable_area) * 100.0)
        final_sheets.append(
            NestedCutSheet(
                sheet_index=sh.sheet_index,
                global_sheet_number=global_idx,
                fabric_id=sh.fabric_id,
                fabric_name=sh.fabric_name,
                color_hex=sh.color_hex,
                sheet_width_in=sh.width_in,
                sheet_height_in=sh.height_in,
                margin_in=sh.margin_in,
                pieces=[e.piece for e in sh.entries],
                utilization_pct=round(util, 1),
                calibration_rect_in=sh.calibration_rect_in,
            )
        )

    total_pcs = sum(len(s.pieces) for s in final_sheets)
    avg_util = (
        round(sum(s.utilization_pct for s in final_sheets) / len(final_sheets), 1)
        if final_sheets
        else 0.0
    )
    return NestedCutPlan(
        quilt_name=doc.name,
        config=cfg,
        sheets=final_sheets,
        oversized_piece_ids=oversized_ids,
        total_piece_count=total_pcs,
        average_utilization_pct=avg_util,
    )
