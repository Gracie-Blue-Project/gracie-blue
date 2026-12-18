from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from gracie_blue.geometry import polygon_signed_area
from gracie_blue.models import Block, Fabric, Patch, QuiltDocument, block_boundary_polygon
from gracie_blue.storage import LibraryRepository


def test_library_seeds_starter_fabrics_and_blocks_idempotently(tmp_path: Path) -> None:
    db_file = tmp_path / "library.db"
    with LibraryRepository(db_file) as repo:
        fabrics = repo.list_fabrics()
        blocks = repo.list_blocks()

        assert len(fabrics) >= 60
        fabric_names = {f.name for f in fabrics}
        assert {
            "Kona Indigo",
            "Kona Snow",
            "Kona Ochre",
            "Bella Porcelain",
            "AGF Pine Lullaby",
            "Essex Linen Flax",
            "Kona Wideback Snow",
        }.issubset(fabric_names)

        block_by_name = {b.name: b for b in blocks}
        assert len(blocks) == 52
        assert {
            "Solid Square",
            "Half-Square Triangle",
            "Quarter-Square Triangle",
            "Four-Patch",
            "Nine-Patch",
            "Rail Fence",
            "Flying Geese",
            "Pinwheel",
            "Sawtooth Star",
            "Ohio Star",
            "Churn Dash",
            "Shoo Fly",
            "Economy Block",
            "Snowball",
            "Log Cabin",
            "Drunkard's Path",
            "Flying Geese (2:1)",
            "Brick Tile (2:1)",
            "Tall House (3:4)",
            "Hexagon Star (Hex)",
            "Kaleidoscope Wedge (60° Tri)",
            "Tumbling Star (60° Dia)",
            "LeMoyne Star (CG)",
            "Pineapple (CG)",
            "Bear Paw",
            "Storm at Sea",
        }.issubset(set(block_by_name))
        assert len(block_by_name["Solid Square"].patches) == 1
        assert len(block_by_name["Half-Square Triangle"].patches) == 2
        assert len(block_by_name["Quarter-Square Triangle"].patches) == 4
        assert len(block_by_name["Nine-Patch"].patches) == 9
        assert all(b.is_builtin for b in blocks)

        # Verify normalized coordinates stay within [0.0, 1.0] and match exact boundary area
        for block in blocks:
            total_area = 0.0
            for patch in block.patches:
                for x, y in patch.points:
                    assert -1e-6 <= x <= 1.0 + 1e-6
                    assert -1e-6 <= y <= 1.0 + 1e-6
                area = abs(polygon_signed_area(patch.points))
                assert area > 1e-6
                total_area += area
            expected_area = abs(polygon_signed_area(block_boundary_polygon(block.geometry_family)))
            assert total_area == pytest.approx(expected_area, abs=1e-4)

        # Calling seed_defaults again does not duplicate rows
        repo.seed_defaults()
        assert len(repo.list_fabrics()) == len(fabrics)
        assert len(repo.list_blocks()) == len(blocks)

    # Reopening the same DB file preserves exact counts
    with LibraryRepository(db_file) as repo:
        assert len(repo.list_fabrics()) == len(fabrics)
        assert len(repo.list_blocks()) == len(blocks)


def test_library_fabric_crud() -> None:
    with LibraryRepository(":memory:", seed=False) as repo:
        assert repo.list_fabrics() == []

        added = repo.add_fabric(
            Fabric(
                name="Chambray Blue",
                manufacturer="Moda",
                color_hex="#5A7EA6",
                swatch_scale_in=3.5,
                width_in=44.0,
                notes="Woven texture",
            )
        )
        assert added.source_library_id is not None
        assert added.created_at is not None

        fetched = repo.get_fabric(added.source_library_id)
        assert fetched == added

        added.color_hex = "#4A6E96"
        added.notes = "Updated notes"
        updated = repo.update_fabric(added)
        assert updated.color_hex == "#4A6E96"
        assert updated.notes == "Updated notes"

        assert repo.delete_fabric(added.source_library_id) is True
        assert repo.delete_fabric(added.source_library_id) is False
        assert repo.get_fabric(added.source_library_id) is None


def test_library_block_crud_and_cascade_delete() -> None:
    with LibraryRepository(":memory:", seed=False) as repo:
        custom = Block(
            name="Flying Geese",
            geometry_family="square",
            grid_cols=2,
            grid_rows=1,
            patches=[
                Patch(0, [(0.0, 0.0), (0.5, 0.0), (0.0, 1.0)], color_slot=2),
                Patch(1, [(0.5, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=1),
                Patch(2, [(0.5, 0.0), (1.0, 0.0), (1.0, 1.0)], color_slot=2),
            ],
        )
        saved = repo.add_block(custom)
        assert saved.source_library_id is not None
        assert repo.get_block_by_name("Flying Geese") == saved

        # Unique name constraint enforced
        with pytest.raises(sqlite3.IntegrityError):
            repo.add_block(custom)

        # Filter by geometry_family
        assert len(repo.list_blocks(geometry_family="square")) == 1
        assert repo.list_blocks(geometry_family="hex") == []

        # Update replaces patches transactionally
        saved.patches = [Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], color_slot=1)]
        updated = repo.update_block(saved)
        assert len(updated.patches) == 1

        # Deleting block cascades to block_patches
        assert repo.delete_block(saved.source_library_id) is True
        assert repo.get_block(saved.source_library_id) is None
        patch_count = repo._conn.execute("SELECT COUNT(*) FROM block_patches").fetchone()[0]
        assert patch_count == 0


def test_snapshot_isolation_between_library_and_quilt() -> None:
    with LibraryRepository(":memory:") as repo:
        indigo = next(f for f in repo.list_fabrics() if f.name == "Kona Indigo")
        hst = repo.get_block_by_name("Half-Square Triangle")
        assert hst is not None

        doc = QuiltDocument(name="Isolated Quilt")
        fab_key = doc.ensure_library_fabric(indigo)
        blk_key = doc.ensure_library_block(hst)

        # Modify and delete assets in library.db
        indigo.color_hex = "#FF0000"
        repo.update_fabric(indigo)
        assert hst.source_library_id is not None
        repo.delete_block(hst.source_library_id)

        # Snapshot in quilt remains intact and preserves source_library_id
        assert doc.fabrics[fab_key].color_hex == "#2B4C7E"
        assert doc.fabrics[fab_key].source_library_id == indigo.source_library_id
        assert doc.blocks[blk_key].name == "Half-Square Triangle"
        assert doc.blocks[blk_key].source_library_id == hst.source_library_id


def test_seed_defaults_prunes_retired_and_refreshes_builtins_without_touching_custom(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "upgrade_library.db"
    with LibraryRepository(db_file, seed=False) as repo:
        # Simulate an older library.db containing a retired built-in, an outdated built-in,
        # and a user-created custom block.
        retired = repo.add_block(
            Block(
                name="Bear's Paw",
                geometry_family="square",
                grid_cols=4,
                grid_rows=4,
                is_builtin=True,
                patches=[Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], 1)],
            )
        )
        outdated_star = repo.add_block(
            Block(
                name="Sawtooth Star",
                geometry_family="square",
                grid_cols=4,
                grid_rows=4,
                is_builtin=True,
                patches=[Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], 1)],
            )
        )
        custom = repo.add_block(
            Block(
                name="My Studio Star",
                geometry_family="square",
                grid_cols=2,
                grid_rows=2,
                is_builtin=False,
                patches=[Patch(0, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], 1)],
            )
        )
        assert retired.source_library_id is not None
        assert outdated_star.source_library_id is not None
        assert custom.source_library_id is not None

    # Re-opening with seed=True upgrades built-ins in place and preserves custom blocks
    with LibraryRepository(db_file, seed=True) as repo:
        assert repo.get_block_by_name("Bear's Paw") is None
        refreshed_star = repo.get_block_by_name("Sawtooth Star")
        assert refreshed_star is not None
        assert refreshed_star.source_library_id == outdated_star.source_library_id
        assert len(refreshed_star.patches) == 17
        assert refreshed_star.is_builtin is True

        kept_custom = repo.get_block_by_name("My Studio Star")
        assert kept_custom is not None
        assert kept_custom.source_library_id == custom.source_library_id
        assert kept_custom.is_builtin is False
        assert len(repo.list_blocks()) == 53  # 52 curated built-ins + 1 custom block
