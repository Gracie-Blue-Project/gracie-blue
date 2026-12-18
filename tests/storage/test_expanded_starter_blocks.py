from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication
from shapely.geometry import Polygon
from shapely.ops import unary_union

from gracie_blue.geometry.block_builder.primitives import polygon_signed_area
from gracie_blue.models import block_boundary_polygon
from gracie_blue.storage import LibraryRepository, builtin_starter_blocks
from gracie_blue.ui.icons import render_block_icon
from gracie_blue.ui.palette import AssetPaletteWidget


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_expanded_starter_blocks_and_creative_grids_exact_partition() -> None:
    blocks = builtin_starter_blocks()
    assert len(blocks) == 52

    cg_blocks = [b for b in blocks if "(CG)" in b.name]
    assert len(cg_blocks) >= 12
    expected_cg = {
        "LeMoyne Star (CG)",
        "Pineapple (CG)",
        "Kaleidoscope (CG)",
        "Spider Web (CG)",
        "Curvy Log Cabin (CG)",
        "Courthouse Steps (CG)",
        "Cat's Cradle (CG)",
        "Hunter's Star (CG)",
        "Half-Rectangle Triangle (CG)",
        "Peaky & Spike (CG)",
        "Corner Pop Star (CG)",
        "Strippy Star (CG)",
    }
    assert expected_cg.issubset({b.name for b in cg_blocks})

    classic_expected = {
        "Bear Paw",
        "Bow Tie",
        "Broken Dishes",
        "Card Trick",
        "Friendship Star",
        "Evening Star",
        "Dutchman's Puzzle",
        "Jacob's Ladder",
        "Maple Leaf",
        "Snail's Trail",
        "Spool",
        "Single Irish Chain",
        "Double Irish Chain",
        "Bento Box",
        "Disappearing Nine-Patch",
        "Chevron",
        "Storm at Sea",
    }
    assert classic_expected.issubset({b.name for b in blocks})

    # Verify non-overlapping exact boundary union for every square & polygon block
    for blk in blocks:
        polys = [Polygon(p.points) for p in blk.patches]
        for i, poly in enumerate(polys):
            assert poly.is_valid, f"{blk.name} patch {i} invalid"
            assert poly.area > 1e-5, f"{blk.name} patch {i} area too small"
        expected_area = abs(polygon_signed_area(block_boundary_polygon(blk.geometry_family)))
        union_area = unary_union(polys).area
        sum_area = sum(p.area for p in polys)
        assert union_area == pytest.approx(expected_area, abs=1e-3), blk.name
        assert sum_area == pytest.approx(expected_area, abs=1e-3), blk.name


def test_palette_creative_grids_filter_and_icons(qapp: QApplication) -> None:
    repo = LibraryRepository(":memory:")
    try:
        pal = AssetPaletteWidget(detached_panels=False)
        blocks = repo.list_blocks()
        pal.set_assets(blocks, repo.list_fabrics()[:8])
        assert pal.block_list.count() == 52

        cg_idx = pal.block_filter_combo.findData("cg")
        assert cg_idx >= 0
        pal.block_filter_combo.setCurrentIndex(cg_idx)
        assert pal.block_list.count() == 12
        for row in range(pal.block_list.count()):
            assert "(CG)" in pal.block_list.item(row).text()

        # Icons render crisply for CG and classic blocks
        for name in ("LeMoyne Star (CG)", "Pineapple (CG)", "Bear Paw", "Storm at Sea"):
            blk = next(b for b in blocks if b.name == name)
            icon = render_block_icon(blk, size=48)
            assert not icon.isNull()
    finally:
        repo.close()
