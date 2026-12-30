from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

from gracie_blue.geometry.drafting_grid import (
    ConstructionItem,
    DraftingGridSpec,
    RulerGuide,
    SnapSettings,
    apply_numeric_length_angle,
    build_drafting_grid_geometry,
    build_drafting_grid_snap_points,
    compute_segment_intersections,
    edge_detect_image_to_rgba,
    parallel_offset_segment,
    radiate_fan_segments,
    snap_drafting_point,
    subdivide_segment_points,
)


def test_octagonal_inch_polar_and_isometric_grids() -> None:
    # Octagonal 1:sqrt(2) coordinates include ~0.29289 and ~0.70711
    oct_pts = build_drafting_grid_snap_points(
        DraftingGridSpec(mode="octagonal", octagonal_divisions=2)
    )
    a = 1.0 / (2.0 + math.sqrt(2.0))
    assert any(abs(p[0] - a) < 1e-3 and abs(p[1] - a) < 1e-3 for p in oct_pts)
    assert any(abs(p[0] - (1.0 - a)) < 1e-3 and abs(p[1] - (1.0 - a)) < 1e-3 for p in oct_pts)

    # Physical-inch grid on rectangular 10" x 7" block snaps cleanly on 0.5" ticks
    inch_lines, _ = build_drafting_grid_geometry(
        DraftingGridSpec(mode="inch", inch_step=0.5), width_in=10.0, height_in=7.0
    )
    v_lines = [ln for ln in inch_lines if abs(ln[0][0] - ln[1][0]) < 1e-6]
    h_lines = [ln for ln in inch_lines if abs(ln[0][1] - ln[1][1]) < 1e-6]
    assert len(v_lines) == 19  # 0.5, 1.0, ..., 9.5
    assert len(h_lines) == 13  # 0.5, 1.0, ..., 6.5

    # Polar grid produces concentric ellipses + rays + intersections
    polar_lines, polar_ellipses = build_drafting_grid_geometry(
        DraftingGridSpec(mode="polar", polar_rings=4, polar_rays=16),
        width_in=12.0,
        height_in=12.0,
    )
    assert len(polar_ellipses) == 4
    assert len(polar_lines) == 16
    polar_snaps = build_drafting_grid_snap_points(
        DraftingGridSpec(mode="polar", polar_rings=4, polar_rays=16),
        width_in=12.0,
        height_in=12.0,
    )
    assert (0.5, 0.5) in polar_snaps
    assert len(polar_snaps) >= 49

    # Isometric grid produces 60-degree diagonal lines in physical inches
    iso_lines, _ = build_drafting_grid_geometry(
        DraftingGridSpec(mode="isometric", iso_divisions=6),
        width_in=12.0,
        height_in=12.0,
    )
    angles = {
        round(math.degrees(math.atan2(b[1] - a_[1], b[0] - a_[0])) % 180.0, 1)
        for a_, b in iso_lines
    }
    assert any(abs(ang - 60.0) < 0.5 for ang in angles)
    assert any(abs(ang - 120.0) < 0.5 for ang in angles)


def test_layered_snap_engine_and_constructions() -> None:
    segs = [((0.0, 0.0), (1.0, 1.0)), ((0.0, 1.0), (1.0, 0.0))]
    hits = compute_segment_intersections(segs)
    assert any(math.hypot(x - 0.5, y - 0.5) < 1e-4 for x, y in hits)

    # Intersection snap beats grid when enabled
    res_i = snap_drafting_point(
        (0.51, 0.49),
        settings=SnapSettings(snap_grid=False, snap_intersections=True),
        grid_spec=DraftingGridSpec(),
        segments=segs,
    )
    assert res_i.kind == "intersection"
    assert math.hypot(res_i.point[0] - 0.5, res_i.point[1] - 0.5) < 1e-4

    # Construction circle x horizontal guide intersection
    circ = ConstructionItem(id="c1", kind="circle", p1=(0.5, 0.5), p2=(0.8, 0.5))
    guide = RulerGuide(id="g1", orientation="h", pos_norm=0.5)
    c_hits = compute_segment_intersections((), constructions=(circ,), guides=(guide,))
    assert any(abs(x - 0.8) < 1e-3 and abs(y - 0.5) < 1e-3 for x, y in c_hits)

    # Suspend (Alt) bypasses all snapping
    res_sus = snap_drafting_point(
        (0.51234, 0.49876),
        settings=SnapSettings(enabled=True),
        grid_spec=DraftingGridSpec(),
        segments=segs,
        suspend=True,
    )
    assert res_sus.kind == "none"
    assert abs(res_sus.point[0] - 0.51234) < 1e-4

    # Edge thirds snap
    res_third = snap_drafting_point(
        (0.34, 0.01),
        settings=SnapSettings(
            snap_vertices=False,
            snap_intersections=False,
            snap_midpoints=False,
            snap_edge_thirds=True,
            snap_grid=False,
        ),
        grid_spec=DraftingGridSpec(),
        segments=[((0.0, 0.0), (1.0, 0.0))],
    )
    assert res_third.kind == "third"
    assert abs(res_third.point[0] - 1.0 / 3.0) < 1e-3


def test_precision_cad_helpers_and_sobel_edge_detect(tmp_path: Path) -> None:
    off = parallel_offset_segment(
        (0.0, 0.0), (1.0, 0.0), 2.5, width_in=10.0, height_in=10.0, side=1.0
    )
    assert off is not None
    assert abs(off[0][1] - 0.25) < 1e-4 and abs(off[1][1] - 0.25) < 1e-4

    sub = subdivide_segment_points((0.0, 0.0), (1.0, 0.0), 4)
    assert [p[0] for p in sub] == [0.25, 0.5, 0.75]

    fan = radiate_fan_segments((0.5, 0.0), (0.0, 1.0), (1.0, 1.0), 4)
    assert len(fan) == 3

    ep = apply_numeric_length_angle(
        (0.0, 0.0), (0.5, 0.0), length_in=5.0, angle_deg=0.0, width_in=10.0, height_in=10.0
    )
    assert abs(ep[0] - 0.5) < 1e-4 and abs(ep[1]) < 1e-4

    img_path = tmp_path / "contrast.png"
    img = Image.new("RGB", (64, 64), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([16, 16, 48, 48], fill=(20, 20, 20))
    img.save(img_path)
    edges = edge_detect_image_to_rgba(str(img_path))
    assert edges is not None
    ew, eh, buf = edges
    assert (ew, eh) == (64, 64)
    assert len(buf) == 64 * 64 * 4
    assert max(buf[3::4]) > 180
