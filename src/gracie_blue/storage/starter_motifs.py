from __future__ import annotations

from functools import lru_cache

from gracie_blue.geometry.applique_motif import (
    apply_radial_symmetry,
    boolean_punch_hole,
    boolean_weld_pieces,
    build_preset_motif_piece,
    rotate_piece_around_center,
)
from gracie_blue.models.assets import AppliqueMotif, BezierAnchor, MotifPiece


def _baltimore_rose() -> AppliqueMotif:
    """Classic Baltimore Rose medallion with 8 petals, 4 outer leaves, and center bud."""
    leaf_base = build_preset_motif_piece(
        "leaf", cx=0.5, cy=0.14, rx=0.11, ry=0.12, color_slot=4, name="Leaf", z_order=0
    )
    leaves = [
        rotate_piece_around_center(leaf_base, 45.0 + 90.0 * k) for k in range(4)
    ]
    for i, leaf in enumerate(leaves):
        leaf.name = f"Rose Leaf {i + 1}"
        leaf.z_order = i

    outer_petal = build_preset_motif_piece(
        "petal", cx=0.5, cy=0.25, rx=0.15, ry=0.16, color_slot=1, name="Outer Petal", z_order=4
    )
    outer_ring = apply_radial_symmetry([outer_petal], {outer_petal.id}, folds=4)
    for i, p in enumerate(outer_ring):
        p.z_order = 4 + i

    inner_petal = build_preset_motif_piece(
        "petal", cx=0.5, cy=0.33, rx=0.12, ry=0.12, color_slot=2, name="Inner Petal", z_order=8
    )
    inner_rotated = [rotate_piece_around_center(inner_petal, 45.0 + 90.0 * k) for k in range(4)]
    for i, p in enumerate(inner_rotated):
        p.z_order = 8 + i

    center = build_preset_motif_piece(
        "circle", cx=0.5, cy=0.5, rx=0.11, ry=0.11, color_slot=3, name="Rose Center", z_order=12
    )
    return AppliqueMotif(
        name="Baltimore Rose",
        pieces=leaves + outer_ring + inner_rotated + [center],
        default_width_in=10.0,
        default_height_in=10.0,
        symmetry_mode="radial_4",
        tags=["floral", "baltimore", "medallion", "starter"],
        is_builtin=True,
    )


def _dresden_medallion() -> AppliqueMotif:
    """8-blade Dresden floral plate medallion with scalloped outer petals and center circle."""
    blade = build_preset_motif_piece(
        "teardrop", cx=0.5, cy=0.24, rx=0.14, ry=0.20, color_slot=1, name="Blade", z_order=0
    )
    blades = apply_radial_symmetry([blade], {blade.id}, folds=8)
    for idx, b in enumerate(blades):
        b.color_slot = 1 if idx % 2 == 0 else 2
        b.z_order = idx
    center = build_preset_motif_piece(
        "circle", cx=0.5, cy=0.5, rx=0.14, ry=0.14, color_slot=3, name="Center Button", z_order=8
    )
    return AppliqueMotif(
        name="Dresden Medallion",
        pieces=blades + [center],
        default_width_in=9.0,
        default_height_in=9.0,
        symmetry_mode="radial_8",
        tags=["dresden", "medallion", "radial", "starter"],
        is_builtin=True,
    )


def _botanical_leaf_sprig() -> AppliqueMotif:
    """Graceful curved bias stem with 4 alternating leaves and terminal bud."""
    stem = MotifPiece(
        id="sprig_stem",
        name="Curved Stem",
        anchors=[
            BezierAnchor(0.47, 0.90, 0.0, 0.0, -0.10, -0.22, False),
            BezierAnchor(0.46, 0.18, 0.06, 0.20, 0.02, -0.02, True),
            BezierAnchor(0.51, 0.18, 0.0, 0.0, 0.08, 0.22, False),
            BezierAnchor(0.52, 0.90, -0.04, -0.20, 0.0, 0.0, True),
        ],
        color_slot=4,
        z_order=0,
    )
    l1 = rotate_piece_around_center(
        build_preset_motif_piece(
            "leaf", cx=0.33, cy=0.66, rx=0.12, ry=0.13, color_slot=4, name="Lower Left Leaf"
        ),
        -32.0,
    )
    l1 = build_preset_motif_piece(
        "leaf", cx=0.32, cy=0.68, rx=0.11, ry=0.12, color_slot=4, name="Lower Left Leaf", z_order=1
    )
    l2 = build_preset_motif_piece(
        "leaf", cx=0.64, cy=0.56, rx=0.11, ry=0.12, color_slot=4, name="Mid Right Leaf", z_order=2
    )
    l3 = build_preset_motif_piece(
        "leaf", cx=0.35, cy=0.38, rx=0.10, ry=0.11, color_slot=4, name="Upper Left Leaf", z_order=3
    )
    bud = build_preset_motif_piece(
        "teardrop", cx=0.49, cy=0.16, rx=0.09, ry=0.11, color_slot=1, name="Terminal Bud", z_order=4
    )
    return AppliqueMotif(
        name="Botanical Leaf Sprig",
        pieces=[stem, l1, l2, l3, bud],
        default_width_in=6.0,
        default_height_in=10.0,
        symmetry_mode="none",
        tags=["leaf", "botanical", "stem", "starter"],
        is_builtin=True,
    )


def _folk_art_tulip() -> AppliqueMotif:
    """Traditional Pennsylvania Dutch Folk Art Tulip bloom with twin leaves."""
    stem = build_preset_motif_piece(
        "stem", cx=0.50, cy=0.68, rx=0.16, ry=0.24, color_slot=4, name="Tulip Stem", z_order=0
    )
    left_leaf = build_preset_motif_piece(
        "leaf", cx=0.31, cy=0.68, rx=0.13, ry=0.17, color_slot=4, name="Left Leaf", z_order=1
    )
    right_leaf = build_preset_motif_piece(
        "leaf", cx=0.69, cy=0.68, rx=0.13, ry=0.17, color_slot=4, name="Right Leaf", z_order=2
    )
    left_cup = build_preset_motif_piece(
        "petal", cx=0.38, cy=0.32, rx=0.14, ry=0.18, color_slot=2, name="Left Petal", z_order=3
    )
    right_cup = build_preset_motif_piece(
        "petal", cx=0.62, cy=0.32, rx=0.14, ry=0.18, color_slot=2, name="Right Petal", z_order=4
    )
    center_petal = build_preset_motif_piece(
        "petal", cx=0.50, cy=0.26, rx=0.14, ry=0.20, color_slot=1, name="Center Petal", z_order=5
    )
    base_cup = build_preset_motif_piece(
        "circle", cx=0.50, cy=0.40, rx=0.14, ry=0.10, color_slot=2, name="Cup Base", z_order=6
    )
    return AppliqueMotif(
        name="Folk Art Tulip",
        pieces=[stem, left_leaf, right_leaf, left_cup, right_cup, center_petal, base_cup],
        default_width_in=7.5,
        default_height_in=9.0,
        symmetry_mode="none",
        tags=["tulip", "folk", "floral", "starter"],
        is_builtin=True,
    )


def _heart_wreath() -> AppliqueMotif:
    """Four-fold symmetrical Folk Heart Wreath encircling a scalloped center star."""
    heart = build_preset_motif_piece(
        "heart", cx=0.5, cy=0.23, rx=0.16, ry=0.15, color_slot=1, name="Heart", z_order=0
    )
    hearts = apply_radial_symmetry([heart], {heart.id}, folds=4)
    star = build_preset_motif_piece(
        "star", cx=0.5, cy=0.5, rx=0.15, ry=0.15, color_slot=3, name="Center Star", z_order=5
    )
    return AppliqueMotif(
        name="Heart Wreath",
        pieces=hearts + [star],
        default_width_in=8.5,
        default_height_in=8.5,
        symmetry_mode="radial_4",
        tags=["heart", "wreath", "star", "starter"],
        is_builtin=True,
    )


def _scalloped_halo_frame() -> AppliqueMotif:
    """Welded scalloped medallion frame with a punched center ring hole."""
    lobe = build_preset_motif_piece(
        "circle", cx=0.5, cy=0.30, rx=0.18, ry=0.18, color_slot=1, name="Lobe", z_order=0
    )
    lobes = apply_radial_symmetry([lobe], {lobe.id}, folds=8)
    welded = boolean_weld_pieces(lobes, {p.id for p in lobes})
    cutter = build_preset_motif_piece(
        "circle", cx=0.5, cy=0.5, rx=0.20, ry=0.20, color_slot=2, name="Hole Cutter", z_order=5
    )
    ring_pieces = boolean_punch_hole(welded + [cutter], cutter.id)
    for p in ring_pieces:
        p.name = "Scalloped Frame"
    star = build_preset_motif_piece(
        "star", cx=0.5, cy=0.5, rx=0.13, ry=0.13, color_slot=3, name="Inner Star", z_order=1
    )
    return AppliqueMotif(
        name="Scalloped Halo Frame",
        pieces=ring_pieces + [star],
        default_width_in=9.0,
        default_height_in=9.0,
        symmetry_mode="radial_8",
        tags=["frame", "scallop", "hole", "medallion", "starter"],
        is_builtin=True,
    )


@lru_cache(maxsize=1)
def _build_starter_motifs_cached() -> tuple[AppliqueMotif, ...]:
    return (
        _baltimore_rose(),
        _dresden_medallion(),
        _botanical_leaf_sprig(),
        _folk_art_tulip(),
        _heart_wreath(),
        _scalloped_halo_frame(),
    )


def builtin_starter_motifs() -> list[AppliqueMotif]:
    """Return fresh deep copies of the curated starter appliqué motifs."""
    import copy

    return [copy.deepcopy(m) for m in _build_starter_motifs_cached()]
