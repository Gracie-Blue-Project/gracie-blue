from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from gracie_blue.models.assets import (
    AppliqueMotif,
    ColorPalette,
    ColorPaletteEntry,
    Fabric,
    MotifPiece,
)
from gracie_blue.models.stash import StashItem
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.storage.library.schema import CURRENT_LIBRARY_SCHEMA_VERSION
from gracie_blue.storage.swatches import SwatchStore, import_fabric_folder


def _create_v1_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE fabrics (
            id              INTEGER PRIMARY KEY,
            name            TEXT NOT NULL,
            manufacturer    TEXT,
            color_hex       TEXT NOT NULL DEFAULT '#CCCCCC',
            image_path      TEXT,
            swatch_scale_in REAL NOT NULL DEFAULT 4.0,
            width_in        REAL NOT NULL DEFAULT 42.0,
            notes           TEXT,
            created_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE blocks (
            id              INTEGER PRIMARY KEY,
            name            TEXT NOT NULL UNIQUE,
            geometry_family TEXT NOT NULL DEFAULT 'square',
            grid_cols       INTEGER NOT NULL DEFAULT 3,
            grid_rows       INTEGER NOT NULL DEFAULT 3,
            is_builtin      INTEGER NOT NULL DEFAULT 0,
            created_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE block_patches (
            id              INTEGER PRIMARY KEY,
            block_id        INTEGER NOT NULL REFERENCES blocks(id) ON DELETE CASCADE,
            patch_index     INTEGER NOT NULL,
            shape_type      TEXT NOT NULL DEFAULT 'polygon',
            points_json     TEXT NOT NULL,
            color_slot      INTEGER NOT NULL DEFAULT 1,
            UNIQUE (block_id, patch_index)
        );
        INSERT INTO fabrics (name, color_hex) VALUES ('   ', '#2B5B9E');
        INSERT INTO fabrics (name, color_hex) VALUES ('Legacy Cream', '#F5F0E1');
        PRAGMA user_version = 1;
        """
    )
    conn.close()


def test_migration_v1_to_v6_with_blank_fabric_name(tmp_path: Path) -> None:
    db_path = tmp_path / "v1.db"
    _create_v1_db(db_path)

    with LibraryRepository(db_path, seed=False) as repo:
        ok, msgs = repo.integrity_check()
        assert ok is True, msgs
        conn = sqlite3.connect(str(db_path))
        ver = int(conn.execute("PRAGMA user_version;").fetchone()[0])
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        conn.close()
        assert ver == CURRENT_LIBRARY_SCHEMA_VERSION
        assert {
            "tags",
            "fabric_tags",
            "stash_items",
            "stash_transactions",
            "fpp_patterns",
            "color_palettes",
            "color_palette_entries",
            "applique_motifs",
        }.issubset(tables)


def test_future_schema_version_rejected_without_mutation(tmp_path: Path) -> None:
    db_path = tmp_path / "future.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE sentinel (id INTEGER PRIMARY KEY);")
    conn.execute(f"PRAGMA user_version = {CURRENT_LIBRARY_SCHEMA_VERSION + 2};")
    conn.commit()
    conn.close()

    with pytest.raises(RuntimeError, match="newer than supported"):
        LibraryRepository(db_path, seed=False)

    conn = sqlite3.connect(str(db_path))
    tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    conn.close()
    assert tables == {"sentinel"}


def test_migration_tx_rolls_back_atomically_on_failure(tmp_path: Path) -> None:
    db_path = tmp_path / "rollback.db"
    with LibraryRepository(db_path, seed=False) as repo:

        def _failing_migration() -> None:
            repo._conn.execute("CREATE TABLE should_rollback (id INTEGER PRIMARY KEY);")
            repo._conn.execute("PRAGMA user_version = 99;")
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError, match="boom"):
            repo._run_migration_tx(_failing_migration)

        row = repo._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='should_rollback'"
        ).fetchone()
        assert row is None
        ver = int(repo._conn.execute("PRAGMA user_version;").fetchone()[0])
        assert ver == CURRENT_LIBRARY_SCHEMA_VERSION


def test_merge_fabrics_preserves_palettes_and_stash_revert(tmp_path: Path) -> None:
    db_path = tmp_path / "merge.db"
    with LibraryRepository(db_path, seed=False) as repo:
        f_keep = repo.add_fabric(Fabric(name="Keep Blue", color_hex="#224488"))
        f_dup = repo.add_fabric(Fabric(name="Dup Blue", color_hex="#224488"))
        assert f_keep.source_library_id is not None
        assert f_dup.source_library_id is not None

        pal = repo.add_color_palette(
            ColorPalette(
                name="Blues",
                entries=[
                    ColorPaletteEntry(
                        fabric_library_id=f_dup.source_library_id,
                        color_hex="#224488",
                        name="Dup Blue",
                    )
                ],
            )
        )
        assert pal.source_library_id is not None

        item = repo.add_stash_item(
            StashItem(
                fabric_id=f_dup.source_library_id,
                cut_kind="yardage",
                width_in=42.0,
                length_in=36.0,
                quantity=1,
            )
        )
        assert item.id is not None

        batch_id, _ = repo.deduct_project_from_stash(
            "Test Quilt",
            {f_dup.source_library_id: 1.0},
        )
        assert repo.delete_stash_item(item.id) is True
        assert repo.get_stash_item(item.id) is None

        merged_count = repo.merge_fabrics(f_keep.source_library_id, [f_dup.source_library_id])
        assert merged_count == 1

        reloaded_pal = repo.get_color_palette(pal.source_library_id)
        assert reloaded_pal is not None
        assert reloaded_pal.entries[0].fabric_library_id == f_keep.source_library_id

        # Reverting the batch MUST re-insert the stash item linked to f_keep without FK error
        reverted = repo.revert_stash_batch(batch_id)
        assert reverted >= 1
        restored = repo.get_stash_item(item.id)
        assert restored is not None
        assert restored.fabric_id == f_keep.source_library_id


def test_update_missing_palette_and_motif_raise_key_error(tmp_path: Path) -> None:
    with LibraryRepository(tmp_path / "missing.db", seed=False) as repo:
        pal = ColorPalette(
            source_library_id=9999,
            name="Ghost",
            entries=[ColorPaletteEntry(color_hex="#112233", name="Swatch")],
        )
        with pytest.raises(KeyError):
            repo.update_color_palette(pal)

        motif = AppliqueMotif(
            name="Ghost Motif",
            pieces=[
                MotifPiece(
                    id="p1",
                    name="Petals",
                    points=[(0.0, 0.0), (1.0, 0.0), (0.5, 1.0)],
                )
            ],
        )
        with pytest.raises(KeyError):
            repo.update_motif(9999, motif)


def test_fts5_unicode_and_like_fallback_with_tags_and_wildcards(tmp_path: Path) -> None:
    with LibraryRepository(tmp_path / "search.db", seed=False) as repo:
        repo.add_fabric(Fabric(name="Crème Cotton", color_hex="#FFF8E7", tags=["warm_linen"]))
        repo.add_fabric(Fabric(name="100% Pure Navy", color_hex="#112244", tags=["solid"]))

        hits = repo.query_fabrics(search="Crème")
        assert [f.name for f in hits] == ["Crème Cotton"]

        # Test LIKE fallback (including tag matching and % / _ escaping)
        repo._fts_enabled = False
        tag_hits = repo.query_fabrics(search="warm_linen")
        assert [f.name for f in tag_hits] == ["Crème Cotton"]
        pct_hits = repo.query_fabrics(search="100%")
        assert [f.name for f in pct_hits] == ["100% Pure Navy"]
        under_hits = repo.query_fabrics(search="warm_x")
        assert under_hits == []


def test_corrupt_json_columns_handled_gracefully(tmp_path: Path) -> None:
    db_path = tmp_path / "corrupt.db"
    with LibraryRepository(db_path, seed=False) as repo:
        repo._conn.execute(
            "INSERT INTO blocks (name, geometry_family, grid_cols, grid_rows) "
            "VALUES ('Broken', 'square', 2, 2)"
        )
        bid = int(repo._conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        repo._conn.execute(
            "INSERT INTO block_patches "
            "(block_id, patch_index, shape_type, points_json, color_slot) "
            "VALUES (?, 0, 'polygon', '{bad json', 1)",
            (bid,),
        )
        repo._conn.execute(
            "INSERT INTO fpp_patterns (name, width_in, height_in, sections_json) "
            "VALUES ('Broken FPP', 12, 12, '{bad')"
        )
        repo._conn.execute(
            "INSERT INTO color_palettes (name, tags_json) VALUES ('Bad Pal', '\"abc\"')"
        )
        repo._conn.execute(
            "INSERT INTO applique_motifs (name, tags_json, pieces_json) "
            "VALUES ('Bad Motif', '\"abc\"', '[123, {\"id\": \"x\", \"points\": [[0]]}]')"
        )
        repo._conn.commit()

        assert repo.list_blocks()[0].patches == []
        assert repo.list_fpp_patterns()[0].sections == []
        assert repo.list_color_palettes()[0].tags == []
        motifs = repo.list_motifs()
        assert motifs[0].tags == []
        assert motifs[0].pieces == []


def test_swatch_store_fresh_process_dedupe(tmp_path: Path) -> None:
    code = (
        "from PIL import Image\n"
        "from pathlib import Path\n"
        "from gracie_blue.storage.swatches import SwatchStore\n"
        f"store = SwatchStore(Path({str(tmp_path / 'swatches')!r}))\n"
        "img = Image.new('RGB', (32, 32), (40, 90, 160))\n"
        "a = store.ingest_pil_image(img)\n"
        "b = store.ingest_pil_image(img)\n"
        "assert a.tile_path == b.tile_path\n"
        "assert not a.deduplicated\n"
        "assert b.deduplicated\n"
        "assert len(list(store.tiles_dir.iterdir())) == 1\n"
    )
    res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


def test_swatch_store_alpha_16bit_poisoned_tile_and_corrupt_folder(tmp_path: Path) -> None:
    store = SwatchStore(tmp_path / "swatches")

    # Transparent RGBA composites onto white (not black)
    rgba = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    ing_alpha = store.ingest_pil_image(rgba)
    assert ing_alpha.color_hex == "#FFFFFF"

    # Poisoned 0-byte tile is repaired on re-ingest
    ing_alpha.tile_path.write_bytes(b"")
    repaired = store.ingest_pil_image(rgba)
    assert repaired.deduplicated is False
    assert repaired.tile_path.stat().st_size > 0

    # 16-bit scanner grayscale scales properly instead of clamping >255 to 255
    img16 = Image.new("I;16", (16, 16), 32768)
    ing16 = store.ingest_pil_image(img16)
    with Image.open(ing16.tile_path) as out:
        r, g, b = out.convert("RGB").getpixel((8, 8))
    assert 115 <= r <= 140 and 115 <= g <= 140 and 115 <= b <= 140

    # Folder import skips corrupt file and AppleDouble ._* file
    folder = tmp_path / "imports"
    folder.mkdir()
    Image.new("RGB", (64, 64), (180, 60, 40)).save(folder / "good_fabric.png")
    (folder / "corrupt.png").write_bytes(b"not-a-real-png")
    (folder / "._good_fabric.png").write_bytes(b"appledouble")

    imported = import_fabric_folder(folder, store, auto_dpi_scale=False)
    assert len(imported) == 1
    assert json.dumps([f.name for f in imported]) != "[]"
