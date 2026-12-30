from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from shapely import affinity, get_coordinates, make_valid, set_coordinates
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
        shrunk_geom = hole_poly.buffer(-sa, join_style="mitre", mitre_limit=miter)
        parts: list[ShapelyPolygon] = []
        if isinstance(shrunk_geom, ShapelyPolygon):
            parts = [shrunk_geom]
        elif hasattr(shrunk_geom, "geoms"):
            parts = [g for g in shrunk_geom.geoms if isinstance(g, ShapelyPolygon)]
        for part in parts:
            if not part.is_empty and part.area > 1e-4:
                coords = _ring_coords(part.exterior.coords)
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


def _is_axis_aligned_rect(poly: ShapelyPolygon) -> bool:
    """Return True when ``poly`` has no holes and fills its axis-aligned bounding box."""
    if poly.is_empty or poly.interiors:
        return False
    b = poly.bounds
    area = poly.area
    return abs(area - (b[2] - b[0]) * (b[3] - b[1])) <= 1e-4 * max(1.0, area)


@dataclass(frozen=True)
class _CutVariant:
    deg: float
    cut: ShapelyPolygon
    cut_coords: np.ndarray
    score: ShapelyPolygon
    width: float
    height: float
    area: float
    is_rect: bool


@dataclass
class _PlacedEntry:
    piece: NestedCutPiece
    cut_geom: ShapelyPolygon
    guard_geom: ShapelyPolygon
    bounds: tuple[float, float, float, float]
    guard_bounds: tuple[float, float, float, float]
    is_rect: bool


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
    calibration_guard_bounds: tuple[float, float, float, float] | None
    usable_area: float
    used_area: float = 0.0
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
    cal_guard_bounds: tuple[float, float, float, float] | None = None
    if (
        include_calibration
        and (width_in - 2 * margin_in) >= 2.0
        and (height_in - 2 * margin_in) >= 1.5
    ):
        cx0 = max(margin_in, width_in - margin_in - 1.0)
        cy0 = margin_in
        cal_rect = (cx0, cy0, 1.0, 1.0)
        pad = max(0.0, kerf_in * 0.995)
        cal_guard_bounds = (cx0 - pad, cy0 - pad, cx0 + 1.0 + pad, cy0 + 1.0 + pad)
        cal_guard = shapely_box(*cal_guard_bounds)
    usable_area = max(
        1e-4,
        (width_in - 2.0 * margin_in) * (height_in - 2.0 * margin_in),
    )
    anchors: list[Point] = [(margin_in, margin_in)]
    if cal_guard_bounds is not None:
        anchors.append((margin_in, cal_guard_bounds[3]))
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
        calibration_guard_bounds=cal_guard_bounds,
        usable_area=usable_area,
        anchors=anchors,
    )


def _place_on_sheet(
    sheet: _OpenSheet,
    *,
    cp: CollectedCutPiece,
    fabric_name: str,
    variants: list[_CutVariant],
    kerf_in: float,
) -> bool:
    usable_x1 = sheet.width_in - sheet.margin_in + 1e-6
    usable_y1 = sheet.height_in - sheet.margin_in + 1e-6
    x_min_lim = sheet.margin_in - 1e-6
    y_min_lim = sheet.margin_in - 1e-6
    max_usable_w = usable_x1 - x_min_lim
    max_usable_h = usable_y1 - y_min_lim
    cal_gb = sheet.calibration_guard_bounds
    entries = sheet.entries

    best_score: tuple[float, float, float] | None = None
    best_choice: tuple[_CutVariant, float, float, ShapelyPolygon | None] | None = None

    # Deduplicate & sort top-left anchors so we probe compact positions first
    sorted_anchors = sorted(
        {(round(ax, 4), round(ay, 4)) for ax, ay in sheet.anchors},
        key=lambda a: (a[1], a[0]),
    )
    if len(sorted_anchors) > 48:
        sorted_anchors = sorted_anchors[:48]

    for v in variants:
        pw = v.width
        ph = v.height
        if pw > max_usable_w + 1e-5 or ph > max_usable_h + 1e-5:
            continue
        v_is_rect = v.is_rect
        v_cut = v.cut
        v_coords = v.cut_coords
        v_buf = np.empty_like(v_coords)

        for ax, ay in sorted_anchors:
            cand_x1 = ax + pw
            cand_y1 = ay + ph
            if cand_x1 > usable_x1 or cand_y1 > usable_y1:
                continue

            # Prune non-improving positions before running any geometry intersection checks
            score_key = (cand_y1, cand_x1, ay)
            if best_score is not None and score_key >= best_score:
                continue

            if cal_gb is not None and not (
                cand_x1 <= cal_gb[0]
                or ax >= cal_gb[2]
                or cand_y1 <= cal_gb[1]
                or ay >= cal_gb[3]
            ):
                continue

            cand_cut: ShapelyPolygon | None = None
            collides = False
            for existing in entries:
                eb = existing.guard_bounds
                if cand_x1 <= eb[0] or ax >= eb[2] or cand_y1 <= eb[1] or ay >= eb[3]:
                    continue
                if v_is_rect and existing.is_rect:
                    collides = True
                    break
                if cand_cut is None:
                    np.add(v_coords, (ax, ay), out=v_buf)
                    cand_cut = set_coordinates(v_cut, v_buf)
                if cand_cut.intersects(existing.guard_geom):
                    collides = True
                    break
            if collides:
                continue

            best_score = score_key
            best_choice = (v, ax, ay, cand_cut)
            # Early exit on tightest possible top-left placement for this variant
            if ay <= sheet.margin_in + 0.01 and ax <= sheet.margin_in + 0.01:
                break

    if best_choice is None:
        return False

    chosen_v, ax, ay, maybe_cut = best_choice
    final_cut = (
        maybe_cut if maybe_cut is not None else affinity.translate(chosen_v.cut, xoff=ax, yoff=ay)
    )
    final_score = affinity.translate(chosen_v.score, xoff=ax, yoff=ay)
    fb = final_cut.bounds
    guard = (
        _as_largest_polygon(final_cut.buffer(max(0.0, kerf_in * 0.995)))
        if kerf_in > 1e-6
        else final_cut
    )
    gb = guard.bounds
    entry_is_rect = _is_axis_aligned_rect(guard)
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
        rotation_deg=chosen_v.deg,
        cut_outline_in=_ring_coords(final_cut.exterior.coords),
        cut_holes_in=cut_holes,
        score_outline_in=_ring_coords(final_score.exterior.coords),
        score_holes_in=score_holes,
        label_pos_in=(float(rep_pt.x), float(rep_pt.y)),
        bounds_in=(float(fb[0]), float(fb[1]), float(fb[2]), float(fb[3])),
    )
    sheet.entries.append(
        _PlacedEntry(
            piece=nested,
            cut_geom=final_cut,
            guard_geom=guard,
            bounds=fb,
            guard_bounds=gb,
            is_rect=entry_is_rect,
        )
    )
    sheet.used_area += final_cut.area

    # Candidate anchors: right of piece, below piece, and same-bbox TL (for non-rect interlocking)
    new_anchors: list[Point] = [
        (fb[2] + kerf_in, fb[1]),
        (fb[0], fb[3] + kerf_in),
    ]
    if not chosen_v.is_rect:
        new_anchors.append((fb[0], fb[1]))
    # Prune dead anchors outside usable bounds or strictly inside the new rect guard
    eps = 1e-4
    pruned: list[Point] = []
    for px, py in sheet.anchors:
        if px >= usable_x1 or py >= usable_y1:
            continue
        if entry_is_rect and gb[0] + eps < px < gb[2] - eps and gb[1] + eps < py < gb[3] - eps:
            continue
        pruned.append((px, py))
    pruned.extend(new_anchors)
    sheet.anchors = pruned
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
        if cp.kind == "background":
            continue
        if len(cp.points_in) >= 3 and cp.finished_area_sq_in > 1e-6:
            grouped[cp.fabric_id].append(cp)

    def _fabric_sort_key(fid: str | None) -> tuple[int, str]:
        if fid is not None and fid in doc.fabrics:
            return (0, doc.fabrics[fid].name.lower())
        return (1, "zzz_unassigned")

    all_open_sheets: list[_OpenSheet] = []
    oversized_ids: list[str] = []
    variant_cache: dict[
        tuple[tuple[tuple[float, float], ...], tuple[tuple[tuple[float, float], ...], ...]],
        tuple[list[_CutVariant], float],
    ] = {}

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
            ox = min(p[0] for p in cp.points_in)
            oy = min(p[1] for p in cp.points_in)
            ext_key = tuple((round(x - ox, 4), round(y - oy, 4)) for x, y in cp.points_in)
            holes_key = tuple(
                tuple((round(x - ox, 4), round(y - oy, 4)) for x, y in h)
                for h in cp.holes_in
                if len(h) >= 3
            )
            shape_key = (ext_key, holes_key)
            cached_entry = variant_cache.get(shape_key)
            if cached_entry is not None:
                variants, cut_area = cached_entry
            else:
                base_cut, base_score = offset_cut_geometry(
                    cp.points_in,
                    cp.holes_in,
                    seam_allowance_in=sa,
                    blunt_dog_ears=cfg.blunt_dog_ears,
                    dog_ear_miter_limit=cfg.dog_ear_miter_limit,
                )
                if base_cut.is_empty:
                    variant_cache[shape_key] = ([], 0.0)
                    continue

                variants = []
                origin = base_cut.centroid
                for deg in rotations:
                    if abs(deg) < 1e-6:
                        r_cut, r_score = base_cut, base_score
                    else:
                        r_cut = _as_largest_polygon(affinity.rotate(base_cut, deg, origin=origin))
                        r_score = _as_largest_polygon(
                            affinity.rotate(base_score, deg, origin=origin)
                        )
                    if not r_cut.is_empty:
                        # Normalize each rotated variant to (0, 0) for fast anchor translation
                        b = r_cut.bounds
                        n_cut = affinity.translate(r_cut, xoff=-b[0], yoff=-b[1])
                        n_score = affinity.translate(r_score, xoff=-b[0], yoff=-b[1])
                        area_v = float(n_cut.area)
                        variants.append(
                            _CutVariant(
                                deg=deg,
                                cut=n_cut,
                                cut_coords=get_coordinates(n_cut),
                                score=n_score,
                                width=float(b[2] - b[0]),
                                height=float(b[3] - b[1]),
                                area=area_v,
                                is_rect=_is_axis_aligned_rect(n_cut),
                            )
                        )
                cut_area = float(base_cut.area)
                variant_cache[shape_key] = (variants, cut_area)

            if not variants:
                continue

            placed = False
            for sh in fab_sheets:
                if sh.usable_area - sh.used_area < cut_area - 1e-4:
                    continue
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
                    v.width <= usable_w + 1e-5 and v.height <= usable_h + 1e-5 for v in variants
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
                    if _place_on_sheet(
                        sh,
                        cp=cp,
                        fabric_name=fab_name,
                        variants=variants,
                        kerf_in=kerf,
                    ):
                        fab_sheets.append(sh)
                        placed = True
                if not placed:
                    # Auto-size dedicated oversized sheet (room for calibration square + kerf)
                    smallest_var = min(variants, key=lambda v: max(v.width, v.height))
                    cal_extra = (1.0 + kerf) if cfg.include_calibration_square else 0.0
                    over_w = max(sheet_w, smallest_var.width + 2.0 * margin + cal_extra + 0.25)
                    over_h = max(sheet_h, smallest_var.height + 2.0 * margin + cal_extra + 0.25)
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
                    ok = _place_on_sheet(
                        sh,
                        cp=cp,
                        fabric_name=fab_name,
                        variants=[smallest_var],
                        kerf_in=kerf,
                    )
                    if not ok and cfg.include_calibration_square:
                        # Final fallback without calibration square so a piece is never dropped
                        sh = _make_open_sheet(
                            fabric_id=fid,
                            fabric_name=fab_name,
                            color_hex=fab_hex,
                            sheet_index=len(fab_sheets) + 1,
                            width_in=max(sheet_w, smallest_var.width + 2.0 * margin + 0.25),
                            height_in=max(sheet_h, smallest_var.height + 2.0 * margin + 0.25),
                            margin_in=margin,
                            kerf_in=kerf,
                            include_calibration=False,
                        )
                        ok = _place_on_sheet(
                            sh,
                            cp=cp,
                            fabric_name=fab_name,
                            variants=[smallest_var],
                            kerf_in=kerf,
                        )
                    if ok:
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
