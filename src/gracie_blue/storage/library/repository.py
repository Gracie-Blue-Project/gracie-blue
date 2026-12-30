from __future__ import annotations

import sqlite3
from pathlib import Path
from types import TracebackType

from gracie_blue.models.assets import (
    Block,
    ColorPalette,
    ColorPaletteEntry,
    Fabric,
    _hex_to_hue_value,
)
from gracie_blue.storage.library.blocks import LibraryBlocksMixin
from gracie_blue.storage.library.fabrics import LibraryFabricsMixin
from gracie_blue.storage.library.fpp import LibraryFPPMixin
from gracie_blue.storage.library.motifs import LibraryMotifsMixin
from gracie_blue.storage.library.palettes import LibraryPalettesMixin
from gracie_blue.storage.library.schema import (
    CURRENT_LIBRARY_SCHEMA_VERSION,
    SCHEMA_SQL,
    default_library_path,
)
from gracie_blue.storage.library.stash import LibraryStashMixin
from gracie_blue.storage.starter_catalog import (
    builtin_starter_blocks,
    builtin_starter_fabrics,
    builtin_starter_fpp_patterns,
    builtin_starter_palettes,
)
from gracie_blue.storage.starter_motifs import builtin_starter_motifs


class LibraryRepository(
    LibraryFabricsMixin,
    LibraryBlocksMixin,
    LibraryStashMixin,
    LibraryFPPMixin,
    LibraryPalettesMixin,
    LibraryMotifsMixin,
):
    """SQLite repository managing central shared fabrics and block templates."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        *,
        seed: bool = True,
    ) -> None:
        if db_path is None:
            resolved_path: Path | str = default_library_path()
        else:
            resolved_path = db_path

        if isinstance(resolved_path, Path):
            resolved_path.parent.mkdir(parents=True, exist_ok=True)
            conn_target = str(resolved_path)
        elif resolved_path != ":memory:":
            path_obj = Path(resolved_path)
            path_obj.parent.mkdir(parents=True, exist_ok=True)
            conn_target = str(path_obj)
        else:
            conn_target = ":memory:"

        self.db_path = resolved_path
        self._conn = sqlite3.connect(conn_target, timeout=10.0)
        try:
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute("PRAGMA busy_timeout = 10000;")
            self._conn.execute("PRAGMA temp_store = MEMORY;")
            self._conn.execute("PRAGMA cache_size = -8000;")
            if conn_target != ":memory:":
                try:
                    self._conn.execute("PRAGMA journal_mode = WAL;")
                    self._conn.execute("PRAGMA synchronous = NORMAL;")
                except sqlite3.OperationalError:
                    pass
            self._init_schema()
            if seed:
                self.seed_defaults()
        except BaseException:
            self._conn.close()
            raise

    def _run_migration_tx(self, fn) -> None:  # type: ignore[no-untyped-def]
        """Run DDL + DML + user_version update inside an explicit atomic transaction."""
        prev_isolation = self._conn.isolation_level
        self._conn.isolation_level = None
        try:
            self._conn.execute("BEGIN IMMEDIATE;")
            fn()
            self._conn.execute("COMMIT;")
        except BaseException:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK;")
            raise
        finally:
            self._conn.isolation_level = prev_isolation

    def _probe_fts5(self) -> bool:
        row = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='fabrics_fts'"
        ).fetchone()
        if row is None:
            return False
        try:
            self._conn.execute("SELECT rowid FROM fabrics_fts LIMIT 0;").fetchall()
            return True
        except sqlite3.OperationalError:
            return False

    def integrity_check(self) -> tuple[bool, list[str]]:
        """Run SQLite PRAGMA integrity_check and return (ok, messages)."""
        rows = self._conn.execute("PRAGMA integrity_check;").fetchall()
        msgs = [str(r[0]) for r in rows]
        return (len(msgs) == 1 and msgs[0].lower() == "ok", msgs)

    def rebuild_fts_index(self) -> bool:
        """Rebuild the FTS5 fabric search index if supported by this SQLite build."""
        if not self._fts_enabled:
            try:
                with self._conn:
                    self._conn.execute(
                        """
                        CREATE VIRTUAL TABLE IF NOT EXISTS fabrics_fts USING fts5(
                            name, manufacturer, collection, notes, tags_text,
                            tokenize='unicode61'
                        );
                        """
                    )
                self._fts_enabled = True
            except sqlite3.OperationalError:
                return False
        with self._conn:
            self._rebuild_fts_index_in_tx()
        return True

    def _init_schema(self) -> None:
        version = int(self._conn.execute("PRAGMA user_version;").fetchone()[0])
        if version > CURRENT_LIBRARY_SCHEMA_VERSION:
            raise RuntimeError(
                f"Library database schema version {version} is newer than supported "
                f"version {CURRENT_LIBRARY_SCHEMA_VERSION}. Please upgrade Gracie Blue."
            )
        self._conn.executescript(SCHEMA_SQL)
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._fts_enabled = False
        if version < 2:
            self._migrate_to_v2()
        else:
            self._fts_enabled = self._probe_fts5()
            if not self._fts_enabled:
                self.rebuild_fts_index()
        if version < 3:
            self._migrate_to_v3()
        if version < 4:
            self._migrate_to_v4()
        if version < 5:
            self._migrate_to_v5()
        if version < 6:
            self._migrate_to_v6()
        if version < 7:
            self._migrate_to_v7()
        self._ensure_block_size_columns()
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS library_meta (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def _ensure_block_size_columns(self) -> None:
        """Idempotently add optional suggested/minimum size columns on blocks."""
        existing = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(blocks)").fetchall()
        }
        with self._conn:
            for col in (
                "suggested_size_in",
                "min_size_in",
                "suggested_height_in",
                "min_height_in",
            ):
                if col not in existing:
                    self._conn.execute(f"ALTER TABLE blocks ADD COLUMN {col} REAL;")

    def _migrate_to_v2(self) -> None:
        """Upgrade library.db to schema v2 (fabric metadata, tags, indexes, FTS5)."""
        existing_cols = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(fabrics)").fetchall()
        }
        additions = (
            ("collection", "TEXT"),
            ("fabric_type", "TEXT NOT NULL DEFAULT 'solid'"),
            ("swatch_hash", "TEXT"),
            ("thumb_path", "TEXT"),
            ("color_hue", "REAL NOT NULL DEFAULT 0.0"),
            ("color_value", "REAL NOT NULL DEFAULT 50.0"),
            ("is_favorite", "INTEGER NOT NULL DEFAULT 0"),
        )
        stmts = (
            """
            CREATE TABLE IF NOT EXISTS tags (
                id      INTEGER PRIMARY KEY,
                name    TEXT NOT NULL UNIQUE COLLATE NOCASE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS fabric_tags (
                fabric_id   INTEGER NOT NULL REFERENCES fabrics(id) ON DELETE CASCADE,
                tag_id      INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                PRIMARY KEY (fabric_id, tag_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_fabrics_manufacturer ON fabrics(manufacturer)",
            "CREATE INDEX IF NOT EXISTS idx_fabrics_collection ON fabrics(collection)",
            "CREATE INDEX IF NOT EXISTS idx_fabrics_type ON fabrics(fabric_type)",
            "CREATE INDEX IF NOT EXISTS idx_fabrics_hue ON fabrics(color_hue)",
            "CREATE INDEX IF NOT EXISTS idx_fabrics_value ON fabrics(color_value)",
            "CREATE INDEX IF NOT EXISTS idx_fabrics_favorite ON fabrics(is_favorite)",
            "CREATE INDEX IF NOT EXISTS idx_fabrics_hash ON fabrics(swatch_hash)",
            "CREATE INDEX IF NOT EXISTS idx_fabric_tags_tag ON fabric_tags(tag_id)",
        )

        def _apply() -> None:
            for col_name, col_def in additions:
                if col_name not in existing_cols:
                    self._conn.execute(f"ALTER TABLE fabrics ADD COLUMN {col_name} {col_def};")
            for stmt in stmts:
                self._conn.execute(stmt)

            # Backfill hue/value on any pre-v2 fabric rows without failing on blank names
            legacy_rows = self._conn.execute(
                "SELECT id, color_hex FROM fabrics"
            ).fetchall()
            for r in legacy_rows:
                hue_deg, val_pct = _hex_to_hue_value(str(r["color_hex"] or "#CCCCCC"))
                self._conn.execute(
                    "UPDATE fabrics SET color_hue = ?, color_value = ? WHERE id = ?",
                    (hue_deg, val_pct, int(r["id"])),
                )

            try:
                self._conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS fabrics_fts USING fts5(
                        name,
                        manufacturer,
                        collection,
                        notes,
                        tags_text,
                        tokenize='unicode61'
                    );
                    """
                )
                self._fts_enabled = True
                self._rebuild_fts_index_in_tx()
            except sqlite3.OperationalError:
                self._fts_enabled = False

            self._conn.execute("PRAGMA user_version = 2;")

        self._run_migration_tx(_apply)

    def _migrate_to_v3(self) -> None:
        """Upgrade library.db to schema v3 (personal fabric stash & transaction ledger)."""
        stmts = (
            """
            CREATE TABLE IF NOT EXISTS stash_items (
                id          INTEGER PRIMARY KEY,
                fabric_id   INTEGER NOT NULL REFERENCES fabrics(id) ON DELETE CASCADE,
                cut_kind    TEXT NOT NULL DEFAULT 'yardage',
                width_in    REAL NOT NULL DEFAULT 42.0,
                length_in   REAL NOT NULL DEFAULT 36.0,
                quantity    INTEGER NOT NULL DEFAULT 1,
                location    TEXT NOT NULL DEFAULT '',
                prewashed   INTEGER NOT NULL DEFAULT 0,
                notes       TEXT NOT NULL DEFAULT '',
                updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS stash_transactions (
                id                  INTEGER PRIMARY KEY,
                stash_item_id       INTEGER REFERENCES stash_items(id) ON DELETE SET NULL,
                fabric_id           INTEGER NOT NULL REFERENCES fabrics(id) ON DELETE CASCADE,
                delta_length_in     REAL NOT NULL,
                project_name        TEXT NOT NULL DEFAULT '',
                reason              TEXT NOT NULL DEFAULT 'adjustment',
                notes               TEXT NOT NULL DEFAULT '',
                batch_id            TEXT,
                reverted            INTEGER NOT NULL DEFAULT 0,
                revert_payload_json TEXT,
                created_at          TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_stash_items_fabric ON stash_items(fabric_id)",
            "CREATE INDEX IF NOT EXISTS idx_stash_tx_fabric ON stash_transactions(fabric_id)",
            "CREATE INDEX IF NOT EXISTS idx_stash_tx_batch ON stash_transactions(batch_id)",
        )

        def _apply() -> None:
            for stmt in stmts:
                self._conn.execute(stmt)
            self._conn.execute("PRAGMA user_version = 3;")

        self._run_migration_tx(_apply)

    def _migrate_to_v4(self) -> None:
        """Upgrade library.db to schema v4 (reusable FPPPattern library table)."""

        def _apply() -> None:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS fpp_patterns (
                    id              INTEGER PRIMARY KEY,
                    name            TEXT NOT NULL UNIQUE,
                    width_in        REAL NOT NULL DEFAULT 12.0,
                    height_in       REAL NOT NULL DEFAULT 12.0,
                    sections_json   TEXT NOT NULL,
                    notes           TEXT NOT NULL DEFAULT '',
                    is_builtin      INTEGER NOT NULL DEFAULT 0,
                    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            self._conn.execute("PRAGMA user_version = 4;")

        self._run_migration_tx(_apply)

    def _migrate_to_v5(self) -> None:
        """Upgrade library.db to schema v5 (reusable ColorPalette tables)."""

        def _apply() -> None:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS color_palettes (
                    id          INTEGER PRIMARY KEY,
                    name        TEXT NOT NULL UNIQUE,
                    source      TEXT NOT NULL DEFAULT 'custom',
                    notes       TEXT NOT NULL DEFAULT '',
                    tags_json   TEXT NOT NULL DEFAULT '[]',
                    is_builtin  INTEGER NOT NULL DEFAULT 0,
                    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS color_palette_entries (
                    id                  INTEGER PRIMARY KEY,
                    palette_id          INTEGER NOT NULL
                                        REFERENCES color_palettes(id) ON DELETE CASCADE,
                    position            INTEGER NOT NULL,
                    fabric_library_id   INTEGER REFERENCES fabrics(id) ON DELETE SET NULL,
                    color_hex           TEXT NOT NULL DEFAULT '#CCCCCC',
                    entry_name          TEXT NOT NULL DEFAULT '',
                    role                TEXT NOT NULL DEFAULT ''
                )
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_palette_entries_palette
                    ON color_palette_entries (palette_id, position)
                """
            )
            self._conn.execute("PRAGMA user_version = 5;")

        self._run_migration_tx(_apply)

    def _migrate_to_v6(self) -> None:
        """Upgrade library.db to schema v6 (reusable AppliqueMotif table)."""

        def _apply() -> None:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS applique_motifs (
                    id                INTEGER PRIMARY KEY,
                    name              TEXT NOT NULL UNIQUE,
                    default_width_in  REAL NOT NULL DEFAULT 8.0,
                    default_height_in REAL NOT NULL DEFAULT 8.0,
                    symmetry_mode     TEXT NOT NULL DEFAULT 'none',
                    tags_json         TEXT NOT NULL DEFAULT '[]',
                    pieces_json       TEXT NOT NULL DEFAULT '[]',
                    is_builtin        INTEGER NOT NULL DEFAULT 0,
                    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            self._conn.execute("PRAGMA user_version = 6;")

        self._run_migration_tx(_apply)

    def _migrate_to_v7(self) -> None:
        """Upgrade library.db to schema v7 (template slot_specs_json color role metadata)."""

        def _apply() -> None:
            for table in ("blocks", "fpp_patterns", "applique_motifs"):
                existing_cols = {
                    row["name"]
                    for row in self._conn.execute(f"PRAGMA table_info({table})").fetchall()
                }
                if "slot_specs_json" not in existing_cols:
                    self._conn.execute(
                        f"ALTER TABLE {table} "
                        "ADD COLUMN slot_specs_json TEXT NOT NULL DEFAULT '{}';"
                    )
            self._conn.execute(f"PRAGMA user_version = {CURRENT_LIBRARY_SCHEMA_VERSION};")

        self._run_migration_tx(_apply)

    def _rebuild_fts_index_in_tx(self) -> None:
        if not self._fts_enabled:
            return
        self._conn.execute("DELETE FROM fabrics_fts;")
        rows = self._conn.execute(
            """
            SELECT f.id, f.name, COALESCE(f.manufacturer, '') AS mfr,
                   COALESCE(f.collection, '') AS coll, COALESCE(f.notes, '') AS notes,
                   COALESCE(GROUP_CONCAT(t.name, ' '), '') AS tags_text
            FROM fabrics f
            LEFT JOIN fabric_tags ft ON ft.fabric_id = f.id
            LEFT JOIN tags t ON t.id = ft.tag_id
            GROUP BY f.id
            """
        ).fetchall()
        self._conn.executemany(
            """
            INSERT INTO fabrics_fts (rowid, name, manufacturer, collection, notes, tags_text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    int(r["id"]),
                    r["name"],
                    r["mfr"],
                    r["coll"],
                    r["notes"],
                    r["tags_text"],
                )
                for r in rows
            ],
        )

    def _sync_fabric_fts_in_tx(
        self,
        fabric_id: int,
        fabric: Fabric,
    ) -> None:
        if not self._fts_enabled:
            return
        self._conn.execute("DELETE FROM fabrics_fts WHERE rowid = ?", (fabric_id,))
        self._conn.execute(
            """
            INSERT INTO fabrics_fts (rowid, name, manufacturer, collection, notes, tags_text)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                fabric_id,
                fabric.name,
                fabric.manufacturer or "",
                fabric.collection or "",
                fabric.notes or "",
                " ".join(fabric.tags),
            ),
        )

    def _set_fabric_tags_in_tx(self, fabric_id: int, tags: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(t.strip() for t in tags if t and t.strip()))
        self._conn.execute("DELETE FROM fabric_tags WHERE fabric_id = ?", (fabric_id,))
        for tag_name in cleaned:
            self._conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag_name,))
            tag_row = self._conn.execute(
                "SELECT id FROM tags WHERE name = ? COLLATE NOCASE", (tag_name,)
            ).fetchone()
            if tag_row is not None:
                self._conn.execute(
                    "INSERT OR IGNORE INTO fabric_tags (fabric_id, tag_id) VALUES (?, ?)",
                    (fabric_id, int(tag_row["id"])),
                )
        return cleaned

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> LibraryRepository:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def seed_defaults(self) -> None:
        """Idempotently populate built-in starter fabrics and blocks."""
        meta_row = self._conn.execute(
            "SELECT value FROM library_meta WHERE key = 'starter_fabrics_seeded'"
        ).fetchone()
        if meta_row is None or str(meta_row["value"]) != "1":
            existing_fabric_names = {
                row["name"]
                for row in self._conn.execute("SELECT name FROM fabrics").fetchall()
            }
            missing_fabrics = [
                fabric
                for fabric in builtin_starter_fabrics()
                if fabric.name not in existing_fabric_names
            ]
            if missing_fabrics:
                self.add_fabrics_bulk(missing_fabrics)
            with self._conn:
                self._conn.execute(
                    "INSERT OR REPLACE INTO library_meta (key, value) "
                    "VALUES ('starter_fabrics_seeded', '1')"
                )

        starter_blocks = builtin_starter_blocks()
        starter_by_name = {block.name: block for block in starter_blocks}
        existing_block_rows = self._conn.execute(
            "SELECT id, name, is_builtin FROM blocks"
        ).fetchall()
        existing_by_name: dict[str, tuple[int, bool]] = {
            str(row["name"]): (int(row["id"]), bool(row["is_builtin"]))
            for row in existing_block_rows
        }

        # Prune retired built-in blocks without ever touching user custom blocks.
        retired_builtin_ids = [
            block_id
            for name, (block_id, is_builtin) in existing_by_name.items()
            if is_builtin and name not in starter_by_name
        ]
        if retired_builtin_ids:
            with self._conn:
                self._conn.executemany(
                    "DELETE FROM blocks WHERE id = ? AND is_builtin = 1",
                    [(block_id,) for block_id in retired_builtin_ids],
                )

        # Insert new built-ins and refresh existing built-ins if geometry/colors changed.
        for block in starter_blocks:
            existing_entry = existing_by_name.get(block.name)
            if existing_entry is None:
                self.add_block(block)
                continue
            block_id, is_builtin = existing_entry
            if not is_builtin:
                continue
            current = self.get_block(block_id)
            if current is None:
                continue
            if (
                current.geometry_family != block.geometry_family
                or current.grid_cols != block.grid_cols
                or current.grid_rows != block.grid_rows
                or current.suggested_size_in != block.suggested_size_in
                or current.min_size_in != block.min_size_in
                or current.suggested_height_in != block.suggested_height_in
                or current.min_height_in != block.min_height_in
                or current.patches != block.patches
            ):
                refreshed = Block(
                    source_library_id=block_id,
                    name=block.name,
                    geometry_family=block.geometry_family,
                    grid_cols=block.grid_cols,
                    grid_rows=block.grid_rows,
                    is_builtin=True,
                    suggested_size_in=block.suggested_size_in,
                    min_size_in=block.min_size_in,
                    suggested_height_in=block.suggested_height_in,
                    min_height_in=block.min_height_in,
                    patches=block.patches,
                )
                self.update_block(refreshed)

        fpp_meta = self._conn.execute(
            "SELECT value FROM library_meta WHERE key = 'starter_fpp_seeded'"
        ).fetchone()
        if fpp_meta is None or str(fpp_meta["value"]) != "1":
            existing_fpp_names = {
                row["name"]
                for row in self._conn.execute("SELECT name FROM fpp_patterns").fetchall()
            }
            for pat in builtin_starter_fpp_patterns():
                if pat.name not in existing_fpp_names:
                    self.add_fpp_pattern(pat)
            with self._conn:
                self._conn.execute(
                    "INSERT OR REPLACE INTO library_meta (key, value) "
                    "VALUES ('starter_fpp_seeded', '1')"
                )

        pal_meta = self._conn.execute(
            "SELECT value FROM library_meta WHERE key = 'starter_palettes_seeded'"
        ).fetchone()
        if pal_meta is None or str(pal_meta["value"]) != "1":
            fabric_lookup = {
                row["name"]: (int(row["id"]), str(row["color_hex"]))
                for row in self._conn.execute("SELECT id, name, color_hex FROM fabrics").fetchall()
            }
            for pal_name, notes, blueprints in builtin_starter_palettes():
                if self.get_color_palette_by_name(pal_name) is not None:
                    continue
                entries: list[ColorPaletteEntry] = []
                for fab_name, fallback_hex, role in blueprints:
                    match = fabric_lookup.get(fab_name)
                    entries.append(
                        ColorPaletteEntry(
                            fabric_library_id=match[0] if match is not None else None,
                            color_hex=match[1] if match is not None else fallback_hex,
                            name=fab_name,
                            role=role,
                        )
                    )
                self.add_color_palette(
                    ColorPalette(
                        name=pal_name,
                        entries=entries,
                        source="builtin",
                        notes=notes,
                        tags=["starter"],
                        is_builtin=True,
                    )
                )
            with self._conn:
                self._conn.execute(
                    "INSERT OR REPLACE INTO library_meta (key, value) "
                    "VALUES ('starter_palettes_seeded', '1')"
                )

        motif_meta = self._conn.execute(
            "SELECT value FROM library_meta WHERE key = 'starter_motifs_seeded'"
        ).fetchone()
        if motif_meta is None or str(motif_meta["value"]) != "1":
            for motif in builtin_starter_motifs():
                if self.get_motif_by_name(motif.name) is None:
                    self.add_motif(motif)
            with self._conn:
                self._conn.execute(
                    "INSERT OR REPLACE INTO library_meta (key, value) "
                    "VALUES ('starter_motifs_seeded', '1')"
                )

    def restore_starter_fabrics(self) -> int:
        """Restore any deleted built-in starter fabrics without duplicating existing ones."""
        existing_fabric_names = {
            row["name"]
            for row in self._conn.execute("SELECT name FROM fabrics").fetchall()
        }
        missing_fabrics = [
            fabric
            for fabric in builtin_starter_fabrics()
            if fabric.name not in existing_fabric_names
        ]
        inserted = self.add_fabrics_bulk(missing_fabrics)
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO library_meta (key, value) "
                "VALUES ('starter_fabrics_seeded', '1')"
            )
        return inserted
