from __future__ import annotations

from pathlib import Path

from gracie_blue.models import Fabric, StashItem
from gracie_blue.storage import (
    LibraryRepository,
    export_fabrics_csv,
    export_fabrics_json,
    parse_solids_csv,
    parse_solids_json,
)


def test_deleted_starter_fabric_stays_deleted_and_can_be_restored(tmp_path: Path) -> None:
    db_file = tmp_path / "library.db"
    with LibraryRepository(db_file) as repo:
        indigo = next(f for f in repo.list_fabrics() if f.name == "Kona Indigo")
        assert indigo.source_library_id is not None
        initial_count = repo.count_fabrics()
        assert repo.delete_fabric(indigo.source_library_id) is True
        assert repo.count_fabrics() == initial_count - 1

    # Reopening does not re-seed the deleted starter fabric
    with LibraryRepository(db_file) as repo:
        names = {f.name for f in repo.list_fabrics()}
        assert "Kona Indigo" not in names
        assert repo.count_fabrics() == initial_count - 1

        restored = repo.restore_starter_fabrics()
        assert restored == 1
        assert repo.count_fabrics() == initial_count
        assert "Kona Indigo" in {f.name for f in repo.list_fabrics()}


def test_bulk_delete_prunes_orphan_tags_and_fts() -> None:
    with LibraryRepository(":memory:", seed=False) as repo:
        f1 = repo.add_fabric(
            Fabric(name="Blue Print", color_hex="#1D4ED8", tags=["floral", "blue"])
        )
        f2 = repo.add_fabric(Fabric(name="Red Solid", color_hex="#DC2626", tags=["red", "shared"]))
        f3 = repo.add_fabric(Fabric(name="Pink Solid", color_hex="#EC4899", tags=["shared"]))
        assert f1.source_library_id is not None
        assert f2.source_library_id is not None
        assert f3.source_library_id is not None

        deleted = repo.delete_fabrics_bulk([f1.source_library_id, f2.source_library_id])
        assert deleted == 2
        assert repo.list_tags() == ["shared"]
        assert repo.query_fabrics(search="Blue Print") == []
        assert [f.name for f in repo.query_fabrics(search="Pink")] == ["Pink Solid"]


def test_duplicate_and_bulk_update_fabrics() -> None:
    with LibraryRepository(":memory:", seed=False) as repo:
        a = repo.add_fabric(
            Fabric(
                name="Ocean Mist",
                manufacturer="Moda",
                color_hex="#38BDF8",
                tags=["aqua", "light"],
                is_favorite=True,
            )
        )
        b = repo.add_fabric(
            Fabric(
                name="Coral Reef",
                manufacturer="Moda",
                color_hex="#FB7185",
                tags=["coral", "legacy"],
            )
        )
        assert a.source_library_id is not None
        assert b.source_library_id is not None

        copy1 = repo.duplicate_fabric(a.source_library_id)
        copy2 = repo.duplicate_fabric(a.source_library_id)
        assert copy1.name == "Ocean Mist Copy"
        assert copy2.name == "Ocean Mist Copy 2"
        assert copy1.tags == ["aqua", "light"]
        assert copy1.is_favorite is True

        updated = repo.bulk_update_fabrics(
            [a.source_library_id, b.source_library_id],
            collection="Coastal 2026",
            width_in=44.0,
            add_tags=["summer"],
            remove_tags=["legacy"],
        )
        assert updated == 2
        a_new = repo.get_fabric(a.source_library_id)
        b_new = repo.get_fabric(b.source_library_id)
        assert a_new is not None and b_new is not None
        assert a_new.collection == "Coastal 2026"
        assert b_new.width_in == 44.0
        assert "summer" in a_new.tags
        assert "legacy" not in b_new.tags
        assert "summer" in b_new.tags


def test_merge_fabrics_preserves_stash_tags_and_favorites() -> None:
    with LibraryRepository(":memory:", seed=False) as repo:
        keep = repo.add_fabric(
            Fabric(
                name="Kona Navy",
                manufacturer="Robert Kaufman",
                color_hex="#1B2A49",
                tags=["blue"],
            )
        )
        dup = repo.add_fabric(
            Fabric(
                name="Kona Navy Dup",
                manufacturer="Robert Kaufman",
                color_hex="#1B2A49",
                tags=["dark", "blue"],
                is_favorite=True,
            )
        )
        assert keep.source_library_id is not None
        assert dup.source_library_id is not None

        repo.add_stash_item(
            StashItem(
                fabric_id=dup.source_library_id,
                cut_kind="yardage",
                width_in=42.0,
                length_in=72.0,
                quantity=1,
                location="Bin A",
            )
        )
        merged_count = repo.merge_fabrics(keep.source_library_id, [dup.source_library_id])
        assert merged_count == 1
        assert repo.get_fabric(dup.source_library_id) is None

        kept = repo.get_fabric(keep.source_library_id)
        assert kept is not None
        assert kept.is_favorite is True
        assert set(kept.tags) == {"blue", "dark"}

        stash_items = repo.list_stash_items(fabric_id=keep.source_library_id)
        assert len(stash_items) == 1
        assert stash_items[0].location == "Bin A"
        txs = repo.list_stash_transactions(fabric_id=keep.source_library_id)
        assert len(txs) == 1


def test_find_duplicates_tags_queries_and_export_round_trip() -> None:
    with LibraryRepository(":memory:", seed=False) as repo:
        # Hash duplicate prints
        p1 = repo.add_fabric(
            Fabric(
                name="Daisy A",
                fabric_type="print",
                image_path="/tmp/a.webp",
                swatch_hash="abc123",
                color_hex="#FFFFFF",
                tags=["floral"],
            )
        )
        p2 = repo.add_fabric(
            Fabric(
                name="Daisy B",
                fabric_type="print",
                image_path="/tmp/b.webp",
                swatch_hash="abc123",
                color_hex="#FFFFFF",
                tags=["florals"],
            )
        )
        # Distinct print with different hash & similar color should NOT cluster
        p3 = repo.add_fabric(
            Fabric(
                name="Dot White",
                fabric_type="print",
                manufacturer="Moda",
                image_path="/tmp/c.webp",
                swatch_hash="zzz999",
                color_hex="#FFFFFF",
            )
        )
        # Near-identical same-brand solids
        s1 = repo.add_fabric(
            Fabric(name="Solid A", manufacturer="Moda", fabric_type="solid", color_hex="#2B4C7E")
        )
        s2 = repo.add_fabric(
            Fabric(name="Solid B", manufacturer="Moda", fabric_type="solid", color_hex="#2B4D7F")
        )
        assert p1.source_library_id and p2.source_library_id and p3.source_library_id
        assert s1.source_library_id and s2.source_library_id

        clusters = repo.find_duplicate_fabrics(delta_e_threshold=2.5)
        cluster_name_sets = [{f.name for f in grp} for grp in clusters]
        assert {"Daisy A", "Daisy B"} in cluster_name_sets
        assert {"Solid A", "Solid B"} in cluster_name_sets
        assert all("Dot White" not in s for s in cluster_name_sets)

        # Rename/merge tags and verify FTS + stats + queries
        affected = repo.rename_tag("florals", "floral")
        assert affected == 1
        assert repo.list_tag_counts() == [("floral", 2)]
        assert repo.delete_tag("floral") is True
        assert repo.list_tags() == []

        repo.add_stash_item(
            StashItem(
                fabric_id=s1.source_library_id,
                cut_kind="yardage",
                width_in=42.0,
                length_in=72.0,
                quantity=1,
            )
        )
        imgs = repo.query_fabrics(has_image=True)
        assert {f.name for f in imgs} == {"Daisy A", "Daisy B", "Dot White"}
        stash_sorted = repo.query_fabrics(sort_by="stash_desc")
        assert stash_sorted[0].name == "Solid A"

        stats = repo.library_fabric_stats()
        assert stats["total"] == 5
        assert stats["image_swatches"] == 3
        assert stats["solids"] == 2
        assert stats["in_stash"] == 1
        assert stats["total_stash_yards"] == 2.0

        csv_text = export_fabrics_csv([s1, p1])
        json_text = export_fabrics_json([s1, p1])
        parsed_csv = parse_solids_csv(csv_text)
        parsed_json = parse_solids_json(json_text)
        assert [f.name for f in parsed_csv] == ["Solid A", "Daisy A"]
        assert [f.name for f in parsed_json] == ["Solid A", "Daisy A"]
