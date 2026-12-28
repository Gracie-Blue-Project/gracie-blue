from __future__ import annotations

import math

from gracie_blue.models.assets import Block, Patch, Point


def _rect_pts(x0: float, y0: float, x1: float, y1: float) -> list[Point]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _strip_poly(
    grid: list[list[tuple[str, tuple[int, ...]]]],
    n: int,
) -> list[Patch]:
    """Tessellate an n x n cell grid where each cell carries a sub-shape recipe."""
    step = 1.0 / n
    patches: list[Patch] = []
    idx = 0

    def add_patch(pts: list[Point], slot: int) -> None:
        nonlocal idx
        patches.append(Patch(patch_index=idx, points=pts, color_slot=slot, shape_type="polygon"))
        idx += 1

    for r in range(n):
        y0, y1 = r * step, (r + 1) * step
        ym = 0.5 * (y0 + y1)
        for c in range(n):
            x0, x1 = c * step, (c + 1) * step
            xm = 0.5 * (x0 + x1)
            kind, slots = grid[r][c]
            if kind == "sq":
                add_patch(_rect_pts(x0, y0, x1, y1), slots[0])
            elif kind == "hst_tl_br":
                add_patch([(x0, y0), (x1, y0), (x1, y1)], slots[0])
                add_patch([(x0, y0), (x1, y1), (x0, y1)], slots[1])
            elif kind == "hst_tr_bl":
                add_patch([(x0, y0), (x1, y0), (x0, y1)], slots[0])
                add_patch([(x1, y0), (x1, y1), (x0, y1)], slots[1])
            elif kind == "qst":
                add_patch([(x0, y0), (x1, y0), (xm, ym)], slots[0])
                add_patch([(x1, y0), (x1, y1), (xm, ym)], slots[1])
                add_patch([(x1, y1), (x0, y1), (xm, ym)], slots[2])
                add_patch([(x0, y1), (x0, y0), (xm, ym)], slots[3])
            elif kind == "geese_u":
                add_patch([(xm, y0), (x1, y1), (x0, y1)], slots[0])
                add_patch([(x0, y0), (xm, y0), (x0, y1)], slots[1])
                add_patch([(xm, y0), (x1, y0), (x1, y1)], slots[2])
            elif kind == "geese_d":
                add_patch([(x0, y0), (x1, y0), (xm, y1)], slots[0])
                add_patch([(x0, y0), (xm, y1), (x0, y1)], slots[1])
                add_patch([(x1, y0), (x1, y1), (xm, y1)], slots[2])
            elif kind == "geese_r":
                add_patch([(x0, y0), (x1, ym), (x0, y1)], slots[0])
                add_patch([(x0, y0), (x1, y0), (x1, ym)], slots[1])
                add_patch([(x1, ym), (x1, y1), (x0, y1)], slots[2])
            elif kind == "geese_l":
                add_patch([(x0, ym), (x1, y0), (x1, y1)], slots[0])
                add_patch([(x0, y0), (x1, y0), (x0, ym)], slots[1])
                add_patch([(x0, ym), (x1, y1), (x0, y1)], slots[2])
            elif kind == "bars_h":
                add_patch(_rect_pts(x0, y0, x1, ym), slots[0])
                add_patch(_rect_pts(x0, ym, x1, y1), slots[1])
            elif kind == "bars_v":
                add_patch(_rect_pts(x0, y0, xm, y1), slots[0])
                add_patch(_rect_pts(xm, y0, x1, y1), slots[1])
            elif kind == "four":
                add_patch(_rect_pts(x0, y0, xm, ym), slots[0])
                add_patch(_rect_pts(xm, y0, x1, ym), slots[1])
                add_patch(_rect_pts(xm, ym, x1, y1), slots[2])
                add_patch(_rect_pts(x0, ym, xm, y1), slots[3])
            else:
                raise ValueError(f"Unknown cell kind: {kind}")
    return patches


def _subrect_patches(
    rects: list[tuple[float, float, float, float, int]],
    start_idx: int = 0,
) -> list[Patch]:
    return [
        Patch(
            patch_index=start_idx + i,
            points=_rect_pts(x0, y0, x1, y1),
            color_slot=slot,
            shape_type="polygon",
        )
        for i, (x0, y0, x1, y1, slot) in enumerate(rects)
    ]


def _block(
    name: str,
    patches: list[Patch],
    *,
    cols: int = 4,
    rows: int = 4,
    min_in: float = 6.0,
    suggested_in: float = 12.0,
) -> Block:
    return Block(
        name=name,
        patches=patches,
        grid_cols=cols,
        grid_rows=rows,
        is_builtin=True,
        min_size_in=min_in,
        suggested_size_in=suggested_in,
    )


def _rot90(pt: Point, k: int) -> Point:
    x, y = pt
    for _ in range(k % 4):
        x, y = 1.0 - y, x
    return (round(x, 8), round(y, 8))


def _poly_patch(idx: int, pts: list[Point], slot: int) -> Patch:
    return Patch(patch_index=idx, points=pts, color_slot=slot, shape_type="polygon")


# ---------------------------------------------------------------------------
# Creative Grids (CG) correlated blocks
# ---------------------------------------------------------------------------


def _lemoyne_star_cg() -> Block:
    """Authentic 8-pointed 45-degree LeMoyne Star (Creative Grids Star Tools)."""
    a = 0.5 - 0.5 / math.sqrt(2.0)
    c = (0.5, 0.5)
    tips: list[Point] = []
    valleys: list[Point] = []
    for k in range(8):
        ang_tip = -math.pi / 2.0 + k * (math.pi / 4.0)
        tips.append(
            (round(0.5 + 0.5 * math.cos(ang_tip), 8), round(0.5 + 0.5 * math.sin(ang_tip), 8))
        )
        ang_val = ang_tip + math.pi / 8.0
        rv = 0.25 / math.cos(math.pi / 8.0)
        valleys.append(
            (round(0.5 + rv * math.cos(ang_val), 8), round(0.5 + rv * math.sin(ang_val), 8))
        )

    patches: list[Patch] = []
    idx = 0
    for k in range(8):
        v_prev = valleys[(k - 1) % 8]
        v_next = valleys[k]
        slot = 1 if k % 2 == 0 else 3
        patches.append(_poly_patch(idx, [c, v_prev, tips[k], v_next], slot))
        idx += 1

    base_square = [(0.0, 0.0), (a, 0.0), (a, a), (0.0, a)]
    v_n_nw = valleys[7]
    v_w_nw = valleys[6]
    tip_nw = tips[7]
    base_top_set = [(a, 0.0), (0.5, 0.0), v_n_nw, tip_nw]
    base_left_set = [(0.0, a), tip_nw, v_w_nw, (0.0, 0.5)]
    for rot in range(4):
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in base_square], 4))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in base_top_set], 2))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in base_left_set], 2))
        idx += 1

    return _block("LeMoyne Star (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)


def _pineapple_cg() -> Block:
    """Creative Grids Pineapple Trim Tool block (center square + rotated concentric rings)."""
    patches: list[Patch] = []
    idx = 0
    patches.append(_poly_patch(idx, _rect_pts(0.40, 0.40, 0.60, 0.60), 3))
    idx += 1

    tri_base = [(0.40, 0.40), (0.50, 0.30), (0.60, 0.40)]
    for rot in range(4):
        patches.append(
            _poly_patch(idx, [_rot90(p, rot) for p in tri_base], 1 if rot % 2 == 0 else 2)
        )
        idx += 1

    def add_diag_ring(u: float, d0: float, d1: float, slots: tuple[int, int]) -> None:
        nonlocal idx
        p1 = (round(0.5 - u, 8), round(0.5 + u - d0, 8))
        p2 = (round(0.5 - u, 8), round(0.5 + u - d1, 8))
        p3 = (round(0.5 + u - d1, 8), round(0.5 - u, 8))
        p4 = (round(0.5 + u - d0, 8), round(0.5 - u, 8))
        for rot in range(4):
            patches.append(
                _poly_patch(idx, [_rot90(p, rot) for p in (p1, p2, p3, p4)], slots[rot % 2])
            )
            idx += 1

    def add_straight_ring(u0: float, u1: float, d: float, slots: tuple[int, int]) -> None:
        nonlocal idx
        hw0 = d - u0
        hw1 = d - u1
        pts = [
            (round(0.5 - hw0, 8), round(0.5 - u0, 8)),
            (round(0.5 - hw1, 8), round(0.5 - u1, 8)),
            (round(0.5 + hw1, 8), round(0.5 - u1, 8)),
            (round(0.5 + hw0, 8), round(0.5 - u0, 8)),
        ]
        for rot in range(4):
            patches.append(_poly_patch(idx, [_rot90(p, rot) for p in pts], slots[rot % 2]))
            idx += 1

    add_diag_ring(0.20, 0.20, 0.34, (2, 2))
    add_straight_ring(0.20, 0.32, 0.34, (1, 4))
    add_diag_ring(0.32, 0.34, 0.56, (2, 2))
    add_straight_ring(0.32, 0.50, 0.56, (1, 4))
    add_diag_ring(0.50, 0.56, 0.76, (2, 2))

    corner_base = [(0.0, 0.0), (0.24, 0.0), (0.0, 0.24)]
    for rot in range(4):
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in corner_base], 3))
        idx += 1

    return _block("Pineapple (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=10.0)


def _kaleidoscope_cg() -> Block:
    """Creative Grids Kaleidoscope Ruler block (octagon wedges + 4 corner triangles)."""
    a = 1.0 - 1.0 / math.sqrt(2.0)
    b = 1.0 - a
    ring_pts: list[Point] = [
        (a, 0.0),
        (b, 0.0),
        (1.0, a),
        (1.0, b),
        (b, 1.0),
        (a, 1.0),
        (0.0, b),
        (0.0, a),
    ]
    c = (0.5, 0.5)
    patches: list[Patch] = []
    idx = 0
    for k in range(8):
        p1 = ring_pts[k]
        p2 = ring_pts[(k + 1) % 8]
        slot = 1 if k % 2 == 0 else 3
        patches.append(_poly_patch(idx, [c, p1, p2], slot))
        idx += 1
    corner = [(0.0, 0.0), (a, 0.0), (0.0, a)]
    for rot in range(4):
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in corner], 2))
        idx += 1
    return _block("Kaleidoscope (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=8.0)


def _spider_web_cg() -> Block:
    """Creative Grids 45° Spider Web block (central striped kites + corner fans)."""
    patches: list[Patch] = []
    idx = 0
    c = (0.5, 0.5)

    def ray_l(t: float) -> Point:
        return (0.5 - 0.5 * t, 0.5 - 0.25 * t)

    def ray_r(t: float) -> Point:
        return (0.5 - 0.25 * t, 0.5 - 0.5 * t)

    ts = [0.0, 0.34, 0.67, 1.0]
    for rot in range(4):
        wedge = [(0.25, 0.0), (0.75, 0.0), c]
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in wedge], 2))
        idx += 1
        patches.append(
            _poly_patch(idx, [_rot90(p, rot) for p in [c, ray_r(ts[1]), ray_l(ts[1])]], 3)
        )
        idx += 1
        for k in range(1, 3):
            quad = [ray_l(ts[k]), ray_r(ts[k]), ray_r(ts[k + 1]), ray_l(ts[k + 1])]
            slot = 1 if k % 2 == 1 else 4
            patches.append(_poly_patch(idx, [_rot90(p, rot) for p in quad], slot))
            idx += 1
        patches.append(
            _poly_patch(
                idx,
                [_rot90(p, rot) for p in [(0.0, 0.0), (0.25, 0.0), (0.0, 0.25)]],
                1,
            )
        )
        idx += 1
    return _block("Spider Web (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)


def _curvy_log_cabin_cg() -> Block:
    """Creative Grids Curvy Log Cabin (off-center core + alternating wide & skinny logs)."""
    patches: list[Patch] = [Patch(0, _rect_pts(0.16, 0.16, 0.28, 0.28), color_slot=3)]
    idx = 1
    x0, y0, x1, y1 = 0.16, 0.16, 0.28, 0.28
    for r in range(4):
        nx0 = round(max(0.0, x0 - 0.04), 8)
        ny0 = round(max(0.0, y0 - 0.04), 8)
        nx1 = round(min(1.0, x1 + 0.18), 8)
        ny1 = round(min(1.0, y1 + 0.18), 8)
        light_slot = 2 if r % 2 == 0 else 4
        patches.append(_poly_patch(idx, _rect_pts(x0, ny0, x1, y0), light_slot))
        idx += 1
        patches.append(_poly_patch(idx, _rect_pts(nx0, ny0, x0, y1), light_slot))
        idx += 1
        patches.append(_poly_patch(idx, _rect_pts(nx0, y1, x1, ny1), 1))
        idx += 1
        patches.append(_poly_patch(idx, _rect_pts(x1, ny0, nx1, ny1), 1))
        idx += 1
        x0, y0, x1, y1 = nx0, ny0, nx1, ny1
    return _block("Curvy Log Cabin (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=10.0)


def _courthouse_steps_cg() -> Block:
    """Creative Grids Courthouse Steps (symmetric opposing light/dark steps around center)."""
    patches: list[Patch] = [Patch(0, _rect_pts(0.40, 0.40, 0.60, 0.60), color_slot=3)]
    idx = 1
    x0, y0, x1, y1 = 0.40, 0.40, 0.60, 0.60
    for r in range(4):
        nx0 = round(x0 - 0.10, 8)
        ny0 = round(y0 - 0.10, 8)
        nx1 = round(x1 + 0.10, 8)
        ny1 = round(y1 + 0.10, 8)
        h_slot = 1 if r % 2 == 0 else 4
        patches.append(_poly_patch(idx, _rect_pts(x0, ny0, x1, y0), h_slot))
        idx += 1
        patches.append(_poly_patch(idx, _rect_pts(x0, y1, x1, ny1), h_slot))
        idx += 1
        patches.append(_poly_patch(idx, _rect_pts(nx0, ny0, x0, ny1), 2))
        idx += 1
        patches.append(_poly_patch(idx, _rect_pts(x1, ny0, nx1, ny1), 2))
        idx += 1
        x0, y0, x1, y1 = nx0, ny0, nx1, ny1
    return _block("Courthouse Steps (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)


def _cats_cradle_cg() -> Block:
    """Creative Grids Cat's Cradle Tool (2x2 rotational Cat's Cradle pinwheel quadrants)."""
    unit: list[tuple[list[Point], int]] = [
        ([(0.0, 0.0), (0.5, 0.0), (0.5, 0.5)], 1),
        ([(0.0, 0.25), (0.25, 0.25), (0.25, 0.5), (0.0, 0.5)], 3),
        ([(0.0, 0.0), (0.25, 0.25), (0.0, 0.25)], 2),
        ([(0.25, 0.25), (0.5, 0.5), (0.25, 0.5)], 2),
    ]
    patches: list[Patch] = []
    idx = 0
    for rot in range(4):
        for pts, slot in unit:
            patches.append(_poly_patch(idx, [_rot90(p, rot) for p in pts], slot))
            idx += 1
    return _block("Cat's Cradle (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)


def _hunters_star_cg() -> Block:
    """Creative Grids Rapid Fire Hunter's Star (4 mirrored star quadrants forming 8 points)."""
    base_unit = [
        ([(0.25, 0.25), (0.5, 0.25), (0.5, 0.5), (0.25, 0.5)], 1),
        ([(0.25, 0.0), (0.5, 0.25), (0.25, 0.25)], 1),
        ([(0.25, 0.0), (0.5, 0.0), (0.5, 0.25)], 2),
        ([(0.0, 0.25), (0.25, 0.25), (0.25, 0.5)], 1),
        ([(0.0, 0.25), (0.25, 0.5), (0.0, 0.5)], 2),
        ([(0.0, 0.0), (0.25, 0.0), (0.25, 0.25), (0.0, 0.25)], 2),
    ]
    patches: list[Patch] = []
    idx = 0
    for mx, my in ((False, False), (True, False), (True, True), (False, True)):
        for pts, slot in base_unit:
            mir_pts = [
                (round(1.0 - x if mx else x, 8), round(1.0 - y if my else y, 8))
                for x, y in pts
            ]
            patches.append(_poly_patch(idx, mir_pts, slot))
            idx += 1
    return _block("Hunter's Star (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)


def _hrt_cg() -> Block:
    """Creative Grids 2:1 Half-Rectangle Triangle (4 opposing 1:2 HRTs around center square)."""
    patches: list[Patch] = [
        _poly_patch(0, _rect_pts(1.0 / 3.0, 1.0 / 3.0, 2.0 / 3.0, 2.0 / 3.0), 3)
    ]
    idx = 1
    rect_inner: list[Point] = [(2.0 / 3.0, 0.0), (2.0 / 3.0, 1.0 / 3.0), (0.0, 1.0 / 3.0)]
    rect_outer: list[Point] = [(0.0, 0.0), (2.0 / 3.0, 0.0), (0.0, 1.0 / 3.0)]
    for rot in range(4):
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in rect_inner], 1))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in rect_outer], 2))
        idx += 1
    return _block(
        "Half-Rectangle Triangle (CG)",
        patches,
        cols=3,
        rows=3,
        min_in=6.0,
        suggested_in=9.0,
    )


def _peaky_and_spike_cg() -> Block:
    """Creative Grids Peaky & Spike (steep 2:1 isosceles star points)."""
    p1 = 1.0 / 3.0
    p2 = 2.0 / 3.0
    patches: list[Patch] = [_poly_patch(0, _rect_pts(p1, p1, p2, p2), 3)]
    idx = 1
    sq = _rect_pts(0.0, 0.0, p1, p1)
    spike = [(0.5, 0.0), (p2, p1), (p1, p1)]
    peaky_l = [(p1, 0.0), (0.5, 0.0), (p1, p1)]
    peaky_r = [(0.5, 0.0), (p2, 0.0), (p2, p1)]
    for rot in range(4):
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in sq], 2))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in spike], 1))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in peaky_l], 4))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in peaky_r], 4))
        idx += 1
    return _block("Peaky & Spike (CG)", patches, cols=3, rows=3, min_in=6.0, suggested_in=9.0)


def _corner_pop_star_cg() -> Block:
    """Creative Grids Corner Pop Star (star center with clipped Corner Pop corners)."""
    patches: list[Patch] = [
        _poly_patch(0, [(0.5, 0.25), (0.75, 0.5), (0.5, 0.75), (0.25, 0.5)], 3)
    ]
    idx = 1
    in_tri = [(0.25, 0.25), (0.5, 0.25), (0.25, 0.5)]
    for rot in range(4):
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in in_tri], 4))
        idx += 1
    point_l = [(0.25, 0.0), (0.5, 0.25), (0.25, 0.25)]
    point_r = [(0.75, 0.0), (0.75, 0.25), (0.5, 0.25)]
    notch_bg = [(0.25, 0.0), (0.75, 0.0), (0.5, 0.25)]
    pop_outer = [(0.0, 0.0), (0.14, 0.0), (0.0, 0.14)]
    pop_inner = [(0.14, 0.0), (0.25, 0.0), (0.25, 0.25), (0.0, 0.25), (0.0, 0.14)]
    for rot in range(4):
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in point_l], 1))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in point_r], 1))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in notch_bg], 2))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in pop_outer], 1))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in pop_inner], 2))
        idx += 1
    return _block("Corner Pop Star (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)


def _strippy_star_cg() -> Block:
    """Creative Grids Strippy Star (center square + 4 layered diagonal strip arms)."""
    patches: list[Patch] = [_poly_patch(0, _rect_pts(0.30, 0.30, 0.70, 0.70), 3)]
    idx = 1
    corner = _rect_pts(0.0, 0.0, 0.30, 0.30)
    ray_outer_l = [(0.30, 0.30), (0.50, 0.0), (0.50, 0.14), (0.39, 0.30)]
    ray_outer_r = [(0.50, 0.0), (0.70, 0.30), (0.61, 0.30), (0.50, 0.14)]
    ray_inner = [(0.39, 0.30), (0.50, 0.14), (0.61, 0.30)]
    flank_l = [(0.30, 0.0), (0.50, 0.0), (0.30, 0.30)]
    flank_r = [(0.50, 0.0), (0.70, 0.0), (0.70, 0.30)]
    for rot in range(4):
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in corner], 2))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in ray_outer_l], 1))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in ray_outer_r], 1))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in ray_inner], 4))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in flank_l], 2))
        idx += 1
        patches.append(_poly_patch(idx, [_rot90(p, rot) for p in flank_r], 2))
        idx += 1
    return _block("Strippy Star (CG)", patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)


# ---------------------------------------------------------------------------
# Classic Traditional & Modern Quilt Blocks
# ---------------------------------------------------------------------------


def _bear_paw() -> Block:
    """Classic 7x7 Bear Paw block (4 paw pads with HST claws + sashing + center)."""
    grid: list[list[tuple[str, tuple[int, ...]]]] = [
        [
            ("sq", (2,)),
            ("hst_tl_br", (2, 1)),
            ("hst_tl_br", (2, 1)),
            ("sq", (4,)),
            ("hst_tr_bl", (2, 1)),
            ("hst_tr_bl", (2, 1)),
            ("sq", (2,)),
        ],
        [
            ("hst_tl_br", (1, 2)),
            ("sq", (1,)),
            ("sq", (1,)),
            ("sq", (4,)),
            ("sq", (1,)),
            ("sq", (1,)),
            ("hst_tr_bl", (1, 2)),
        ],
        [
            ("hst_tl_br", (1, 2)),
            ("sq", (1,)),
            ("sq", (1,)),
            ("sq", (4,)),
            ("sq", (1,)),
            ("sq", (1,)),
            ("hst_tr_bl", (1, 2)),
        ],
        [
            ("sq", (4,)),
            ("sq", (4,)),
            ("sq", (4,)),
            ("sq", (3,)),
            ("sq", (4,)),
            ("sq", (4,)),
            ("sq", (4,)),
        ],
        [
            ("hst_tr_bl", (2, 1)),
            ("sq", (1,)),
            ("sq", (1,)),
            ("sq", (4,)),
            ("sq", (1,)),
            ("sq", (1,)),
            ("hst_tl_br", (2, 1)),
        ],
        [
            ("hst_tr_bl", (2, 1)),
            ("sq", (1,)),
            ("sq", (1,)),
            ("sq", (4,)),
            ("sq", (1,)),
            ("sq", (1,)),
            ("hst_tl_br", (2, 1)),
        ],
        [
            ("sq", (2,)),
            ("hst_tr_bl", (1, 2)),
            ("hst_tr_bl", (1, 2)),
            ("sq", (4,)),
            ("hst_tl_br", (1, 2)),
            ("hst_tl_br", (1, 2)),
            ("sq", (2,)),
        ],
    ]
    return _block("Bear Paw", _strip_poly(grid, 7), cols=7, rows=7, min_in=7.0, suggested_in=14.0)


def _snails_trail() -> Block:
    """Traditional Snail's Trail block (alternating spiraling arms around central 4-patch)."""
    patches: list[Patch] = []
    idx = 0
    tri0 = [(0.0, 0.0), (0.5, 0.0), (0.0, 0.5)]
    for rot in range(4):
        patches.append(
            _poly_patch(idx, [_rot90(p, rot) for p in tri0], 1 if rot % 2 == 0 else 2)
        )
        idx += 1
    tri1 = [(0.5, 0.0), (0.75, 0.25), (0.25, 0.25)]
    for rot in range(4):
        patches.append(
            _poly_patch(idx, [_rot90(p, rot) for p in tri1], 1 if rot % 2 == 0 else 2)
        )
        idx += 1
    tri2 = [(0.25, 0.25), (0.5, 0.25), (0.25, 0.5)]
    for rot in range(4):
        patches.append(
            _poly_patch(idx, [_rot90(p, rot) for p in tri2], 2 if rot % 2 == 0 else 1)
        )
        idx += 1
    tri3 = [(0.5, 0.25), (0.625, 0.375), (0.375, 0.375)]
    for rot in range(4):
        patches.append(
            _poly_patch(idx, [_rot90(p, rot) for p in tri3], 2 if rot % 2 == 0 else 1)
        )
        idx += 1
    patches.append(_poly_patch(idx, _rect_pts(0.375, 0.375, 0.5, 0.5), 1))
    idx += 1
    patches.append(_poly_patch(idx, _rect_pts(0.5, 0.375, 0.625, 0.5), 2))
    idx += 1
    patches.append(_poly_patch(idx, _rect_pts(0.5, 0.5, 0.625, 0.625), 1))
    idx += 1
    patches.append(_poly_patch(idx, _rect_pts(0.375, 0.5, 0.5, 0.625), 2))
    return _block("Snail's Trail", patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)


def _storm_at_sea() -> Block:
    """Classic Storm at Sea block (center Square-in-Square + Diamonds-in-Rectangles + corners)."""
    patches: list[Patch] = [_poly_patch(0, _rect_pts(0.375, 0.375, 0.625, 0.625), 3)]
    idx = 1
    for rot in range(4):
        inner_units = [
            ([(0.5, 0.25), (0.625, 0.375), (0.375, 0.375)], 1),
            ([(0.25, 0.25), (0.5, 0.25), (0.25, 0.5)], 2),
            ([(0.5, 0.0), (0.75, 0.125), (0.5, 0.25), (0.25, 0.125)], 4),
            ([(0.25, 0.0), (0.5, 0.0), (0.25, 0.125)], 2),
            ([(0.5, 0.0), (0.75, 0.0), (0.75, 0.125)], 2),
            ([(0.75, 0.125), (0.75, 0.25), (0.5, 0.25)], 2),
            ([(0.25, 0.125), (0.5, 0.25), (0.25, 0.25)], 2),
            ([(0.125, 0.0), (0.25, 0.125), (0.125, 0.25), (0.0, 0.125)], 1),
            ([(0.0, 0.0), (0.125, 0.0), (0.0, 0.125)], 2),
            ([(0.125, 0.0), (0.25, 0.0), (0.25, 0.125)], 2),
            ([(0.25, 0.125), (0.25, 0.25), (0.125, 0.25)], 2),
            ([(0.0, 0.125), (0.125, 0.25), (0.0, 0.25)], 2),
        ]
        for pts, slot in inner_units:
            patches.append(_poly_patch(idx, [_rot90(p, rot) for p in pts], slot))
            idx += 1
    return _block("Storm at Sea", patches, cols=4, rows=4, min_in=8.0, suggested_in=12.0)


def build_extra_starter_blocks() -> list[Block]:
    """Return expanded built-in traditional, modern, and Creative Grids (CG) quilt blocks."""
    blocks: list[Block] = [
        _lemoyne_star_cg(),
        _pineapple_cg(),
        _kaleidoscope_cg(),
        _spider_web_cg(),
        _curvy_log_cabin_cg(),
        _courthouse_steps_cg(),
        _cats_cradle_cg(),
        _hunters_star_cg(),
        _hrt_cg(),
        _peaky_and_spike_cg(),
        _corner_pop_star_cg(),
        _strippy_star_cg(),
    ]

    # 13. Square in a Square
    sq_in_sq_patches = [_poly_patch(0, [(0.5, 0.0), (1.0, 0.5), (0.5, 1.0), (0.0, 0.5)], 1)]
    sq_tri = [(0.0, 0.0), (0.5, 0.0), (0.0, 0.5)]
    for rot in range(4):
        sq_in_sq_patches.append(_poly_patch(rot + 1, [_rot90(p, rot) for p in sq_tri], 2))
    blocks.append(
        _block("Square in a Square", sq_in_sq_patches, cols=2, rows=2, min_in=4.0, suggested_in=8.0)
    )

    # 14. Broken Dishes
    blocks.append(
        _block(
            "Broken Dishes",
            _strip_poly(
                [
                    [("qst", (1, 2, 1, 2)), ("qst", (2, 1, 2, 1))],
                    [("qst", (2, 1, 2, 1)), ("qst", (1, 2, 1, 2))],
                ],
                2,
            ),
            cols=2,
            rows=2,
            min_in=4.0,
            suggested_in=8.0,
        )
    )

    # 15. Bear Paw
    blocks.append(_bear_paw())

    # 16. Bow Tie
    blocks.append(
        _block(
            "Bow Tie",
            [
                _poly_patch(0, _rect_pts(0.0, 0.0, 0.5, 0.5), 1),
                _poly_patch(1, _rect_pts(0.5, 0.5, 1.0, 1.0), 1),
                _poly_patch(2, [(0.5, 0.25), (0.75, 0.5), (0.5, 0.5)], 3),
                _poly_patch(
                    3, [(0.5, 0.0), (1.0, 0.0), (1.0, 0.5), (0.75, 0.5), (0.5, 0.25)], 2
                ),
                _poly_patch(4, [(0.25, 0.5), (0.5, 0.5), (0.5, 0.75)], 3),
                _poly_patch(
                    5, [(0.0, 0.5), (0.25, 0.5), (0.5, 0.75), (0.5, 1.0), (0.0, 1.0)], 2
                ),
            ],
            cols=2,
            rows=2,
            min_in=4.0,
            suggested_in=8.0,
        )
    )

    # 17. Card Trick
    blocks.append(
        _block(
            "Card Trick",
            _strip_poly(
                [
                    [("hst_tr_bl", (2, 1)), ("qst", (2, 3, 1, 1)), ("hst_tl_br", (2, 3))],
                    [("qst", (1, 5, 5, 2)), ("qst", (1, 3, 4, 5)), ("qst", (3, 2, 4, 3))],
                    [("hst_tl_br", (5, 2)), ("qst", (4, 4, 2, 5)), ("hst_tr_bl", (4, 2))],
                ],
                3,
            ),
            cols=3,
            rows=3,
            min_in=6.0,
            suggested_in=9.0,
        )
    )

    # 18. Friendship Star
    blocks.append(
        _block(
            "Friendship Star",
            _strip_poly(
                [
                    [("sq", (2,)), ("hst_tl_br", (2, 1)), ("sq", (2,))],
                    [("hst_tr_bl", (2, 1)), ("sq", (3,)), ("hst_tr_bl", (1, 2))],
                    [("sq", (2,)), ("hst_tl_br", (1, 2)), ("sq", (2,))],
                ],
                3,
            ),
            cols=3,
            rows=3,
            min_in=4.5,
            suggested_in=9.0,
        )
    )

    # 19. Evening Star
    blocks.append(
        _block(
            "Evening Star",
            _strip_poly(
                [
                    [("sq", (2,)), ("hst_tl_br", (2, 1)), ("hst_tr_bl", (2, 1)), ("sq", (2,))],
                    [("hst_tl_br", (1, 2)), ("sq", (3,)), ("sq", (4,)), ("hst_tr_bl", (1, 2))],
                    [("hst_tr_bl", (2, 1)), ("sq", (4,)), ("sq", (3,)), ("hst_tl_br", (2, 1))],
                    [("sq", (2,)), ("hst_tr_bl", (1, 2)), ("hst_tl_br", (1, 2)), ("sq", (2,))],
                ],
                4,
            ),
            cols=4,
            rows=4,
            min_in=6.0,
            suggested_in=12.0,
        )
    )

    # 20. Dutchman's Puzzle
    dp_patches: list[Patch] = []
    idx = 0
    for g_idx, (y0, y1) in enumerate(((0.0, 0.25), (0.25, 0.5))):
        ym = 0.5 * (y0 + y1)
        g_pts = [(0.0, y0), (0.5, ym), (0.0, y1)]
        t_pts = [(0.0, y0), (0.5, y0), (0.5, ym)]
        b_pts = [(0.5, ym), (0.5, y1), (0.0, y1)]
        for rot in range(4):
            g_slot = 1 if g_idx == 0 else 3
            dp_patches.append(_poly_patch(idx, [_rot90(p, rot) for p in g_pts], g_slot))
            idx += 1
            dp_patches.append(_poly_patch(idx, [_rot90(p, rot) for p in t_pts], 2))
            idx += 1
            dp_patches.append(_poly_patch(idx, [_rot90(p, rot) for p in b_pts], 2))
            idx += 1
    blocks.append(
        _block("Dutchman's Puzzle", dp_patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0)
    )

    # 21. Jacob's Ladder
    blocks.append(
        _block(
            "Jacob's Ladder",
            _strip_poly(
                [
                    [("four", (1, 2, 1, 2)), ("hst_tr_bl", (2, 3)), ("four", (1, 2, 1, 2))],
                    [("hst_tr_bl", (2, 3)), ("four", (1, 2, 1, 2)), ("hst_tr_bl", (3, 2))],
                    [("four", (1, 2, 1, 2)), ("hst_tr_bl", (3, 2)), ("four", (1, 2, 1, 2))],
                ],
                3,
            ),
            cols=3,
            rows=3,
            min_in=6.0,
            suggested_in=9.0,
        )
    )

    # 22. Maple Leaf
    ml_step = 1.0 / 3.0
    ml_t2 = 2.0 / 3.0
    ml_w = 0.045
    ml_patches: list[Patch] = [
        _poly_patch(0, _rect_pts(0.0, 0.0, ml_step, ml_step), 2),
        _poly_patch(1, [(ml_step, 0.0), (ml_t2, 0.0), (ml_step, ml_step)], 2),
        _poly_patch(2, [(ml_t2, 0.0), (ml_t2, ml_step), (ml_step, ml_step)], 1),
        _poly_patch(3, _rect_pts(ml_t2, 0.0, 1.0, ml_step), 1),
        _poly_patch(4, [(0.0, ml_step), (ml_step, ml_step), (0.0, ml_t2)], 2),
        _poly_patch(5, [(ml_step, ml_step), (ml_step, ml_t2), (0.0, ml_t2)], 1),
        _poly_patch(6, _rect_pts(ml_step, ml_step, ml_t2, ml_t2), 1),
        _poly_patch(7, _rect_pts(ml_t2, ml_step, 1.0, ml_t2), 1),
        # Bottom-left stem cell (2, 0)
        _poly_patch(8, [(0.0, ml_t2), (ml_step - ml_w, ml_t2), (0.0, 1.0 - ml_w)], 2),
        _poly_patch(
            9,
            [
                (ml_step - ml_w, ml_t2),
                (ml_step, ml_t2),
                (ml_step, ml_t2 + ml_w),
                (ml_w, 1.0),
                (0.0, 1.0),
                (0.0, 1.0 - ml_w),
            ],
            3,
        ),
        _poly_patch(10, [(ml_step, ml_t2 + ml_w), (ml_step, 1.0), (ml_w, 1.0)], 2),
        _poly_patch(11, _rect_pts(ml_step, ml_t2, ml_t2, 1.0), 1),
        _poly_patch(12, [(ml_t2, ml_t2), (1.0, ml_t2), (ml_t2, 1.0)], 1),
        _poly_patch(13, [(1.0, ml_t2), (1.0, 1.0), (ml_t2, 1.0)], 2),
    ]
    blocks.append(
        _block("Maple Leaf", ml_patches, cols=3, rows=3, min_in=6.0, suggested_in=9.0)
    )

    # 23. Snail's Trail
    blocks.append(_snails_trail())

    # 24. Spool
    blocks.append(
        _block(
            "Spool",
            _strip_poly(
                [
                    [("hst_tl_br", (2, 1)), ("sq", (1,)), ("hst_tr_bl", (1, 2))],
                    [("sq", (2,)), ("sq", (3,)), ("sq", (2,))],
                    [("hst_tr_bl", (2, 1)), ("sq", (1,)), ("hst_tl_br", (1, 2))],
                ],
                3,
            ),
            cols=3,
            rows=3,
            min_in=4.5,
            suggested_in=9.0,
        )
    )

    # 25. Single Irish Chain
    blocks.append(
        _block(
            "Single Irish Chain",
            _strip_poly(
                [
                    [("sq", (1 if r == c or r + c == 4 else 2,)) for c in range(5)]
                    for r in range(5)
                ],
                5,
            ),
            cols=5,
            rows=5,
            min_in=5.0,
            suggested_in=10.0,
        )
    )

    # 26. Double Irish Chain
    def _dic_slot(r: int, c: int) -> int:
        if r == c or r + c == 4:
            return 1
        if abs(r - c) == 2 or r + c in (2, 6):
            return 3
        return 2

    blocks.append(
        _block(
            "Double Irish Chain",
            _strip_poly([[("sq", (_dic_slot(r, c),)) for c in range(5)] for r in range(5)], 5),
            cols=5,
            rows=5,
            min_in=5.0,
            suggested_in=10.0,
        )
    )

    # 27. Bento Box
    bento_unit = [
        _rect_pts(0.0, 0.0, 0.5, 0.16),
        _rect_pts(0.0, 0.16, 0.16, 0.5),
        _rect_pts(0.16, 0.16, 0.5, 0.34),
        _rect_pts(0.16, 0.34, 0.34, 0.5),
        _rect_pts(0.34, 0.34, 0.5, 0.5),
    ]
    bento_slots = [1, 1, 2, 2, 3]
    bento_patches: list[Patch] = []
    idx = 0
    for rot in range(4):
        for pts, slot in zip(bento_unit, bento_slots, strict=True):
            use_slot = slot if rot % 2 == 0 else (4 if slot == 1 else slot)
            bento_patches.append(_poly_patch(idx, [_rot90(p, rot) for p in pts], use_slot))
            idx += 1
    blocks.append(_block("Bento Box", bento_patches, cols=4, rows=4, min_in=6.0, suggested_in=12.0))

    # 28. Disappearing Nine-Patch (TR & BL quarters rotated 180°)
    t, h, u = 1.0 / 3.0, 0.5, 2.0 / 3.0
    s1, s5 = 1.0 / 6.0, 5.0 / 6.0
    d9_rects = [
        # TL quarter
        (0.0, 0.0, t, t, 1),
        (t, 0.0, h, t, 2),
        (0.0, t, t, h, 2),
        (t, t, h, h, 3),
        # TR quarter (rotated 180°)
        (h, 0.0, s5, s1, 2),
        (s5, 0.0, 1.0, s1, 3),
        (h, s1, s5, h, 1),
        (s5, s1, 1.0, h, 2),
        # BR quarter
        (h, h, u, u, 3),
        (u, h, 1.0, u, 2),
        (h, u, u, 1.0, 2),
        (u, u, 1.0, 1.0, 1),
        # BL quarter (rotated 180°)
        (0.0, h, s1, s5, 2),
        (s1, h, h, s5, 1),
        (0.0, s5, s1, 1.0, 3),
        (s1, s5, h, 1.0, 2),
    ]
    blocks.append(
        _block(
            "Disappearing Nine-Patch",
            _subrect_patches(d9_rects),
            cols=4,
            rows=4,
            min_in=6.0,
            suggested_in=12.0,
        )
    )

    # 29. Chevron
    blocks.append(
        _block(
            "Chevron",
            _strip_poly(
                [
                    [
                        ("hst_tr_bl", (2, 1)),
                        ("hst_tl_br", (2, 1)),
                        ("hst_tr_bl", (2, 1)),
                        ("hst_tl_br", (2, 1)),
                    ],
                    [
                        ("hst_tr_bl", (1, 3)),
                        ("hst_tl_br", (1, 3)),
                        ("hst_tr_bl", (1, 3)),
                        ("hst_tl_br", (1, 3)),
                    ],
                    [
                        ("hst_tr_bl", (3, 1)),
                        ("hst_tl_br", (3, 1)),
                        ("hst_tr_bl", (3, 1)),
                        ("hst_tl_br", (3, 1)),
                    ],
                    [
                        ("hst_tr_bl", (1, 2)),
                        ("hst_tl_br", (1, 2)),
                        ("hst_tr_bl", (1, 2)),
                        ("hst_tl_br", (1, 2)),
                    ],
                ],
                4,
            ),
            cols=4,
            rows=4,
            min_in=6.0,
            suggested_in=12.0,
        )
    )

    # 30. Storm at Sea
    blocks.append(_storm_at_sea())

    return blocks
