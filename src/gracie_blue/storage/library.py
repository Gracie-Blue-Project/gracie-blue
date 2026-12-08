from __future__ import annotations

import json
import re
import sqlite3
import uuid
from pathlib import Path
from types import TracebackType

from gracie_blue.models.assets import Block, Fabric, Patch
from gracie_blue.models.layers import FPPPattern, FPPPiece, FPPSection
from gracie_blue.models.stash import StashItem, StashTransaction
from gracie_blue.storage.starter_catalog import (
    builtin_starter_blocks,
    builtin_starter_fabrics,
    builtin_starter_fpp_patterns,
)

CURRENT_LIBRARY_SCHEMA_VERSION = 4

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS fabrics (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    manufacturer        TEXT,
    color_hex           TEXT NOT NULL DEFAULT '#CCCCCC',
    image_path          TEXT,
    swatch_scale_in     REAL NOT NULL DEFAULT 4.0,
    width_in            REAL NOT NULL DEFAULT 42.0,
    notes               TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS blocks (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    geometry_family     TEXT NOT NULL DEFAULT 'square',
    grid_cols           INTEGER NOT NULL DEFAULT 3,
    grid_rows           INTEGER NOT NULL DEFAULT 3,
    is_builtin          INTEGER NOT NULL DEFAULT 0,
    suggested_size_in   REAL,
    min_size_in         REAL,
    suggested_height_in REAL,
    min_height_in       REAL,
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS block_patches (
    id                  INTEGER PRIMARY KEY,
    block_id            INTEGER NOT NULL REFERENCES blocks(id) ON DELETE CASCADE,
    patch_index         INTEGER NOT NULL,
    shape_type          TEXT NOT NULL DEFAULT 'polygon',
    points_json         TEXT NOT NULL,
    color_slot          INTEGER NOT NULL DEFAULT 1,
    UNIQUE (block_id, patch_index)
);
"""


def default_library_path() -> Path:
    """Return the per-user SQLite library path inside Gracie Blue's data directory."""
    from gracie_blue.paths import default_data_dir

    return default_data_dir() / "library.db"


class LibraryRepository:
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
        self._conn = sqlite3.connect(conn_target)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA temp_store = MEMORY;")
        self._conn.execute("PRAGMA cache_size = -8000;")
        if conn_target != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL;")
            self._conn.execute("PRAGMA synchronous = NORMAL;")
        self._init_schema()
        if seed:
            self.seed_defaults()

    def _init_schema(self) -> None:
        self._conn.executescript(SCHEMA_SQL)
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._fts_enabled = False
        version = int(self._conn.execute("PRAGMA user_version;").fetchone()[0])
        if version < 2:
            self._migrate_to_v2()
        else:
            row = self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='fabrics_fts'"
            ).fetchone()
            self._fts_enabled = row is not None
        if version < 3:
            self._migrate_to_v3()
        if version < 4:
            self._migrate_to_v4()
        self._ensure_block_size_columns()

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
        with self._conn:
            for col_name, col_def in additions:
                if col_name not in existing_cols:
                    self._conn.execute(f"ALTER TABLE fabrics ADD COLUMN {col_name} {col_def};")

            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tags (
                    id      INTEGER PRIMARY KEY,
                    name    TEXT NOT NULL UNIQUE COLLATE NOCASE
                );

                CREATE TABLE IF NOT EXISTS fabric_tags (
                    fabric_id   INTEGER NOT NULL REFERENCES fabrics(id) ON DELETE CASCADE,
                    tag_id      INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                    PRIMARY KEY (fabric_id, tag_id)
                );

                CREATE INDEX IF NOT EXISTS idx_fabrics_manufacturer ON fabrics(manufacturer);
                CREATE INDEX IF NOT EXISTS idx_fabrics_collection ON fabrics(collection);
                CREATE INDEX IF NOT EXISTS idx_fabrics_type ON fabrics(fabric_type);
                CREATE INDEX IF NOT EXISTS idx_fabrics_hue ON fabrics(color_hue);
                CREATE INDEX IF NOT EXISTS idx_fabrics_value ON fabrics(color_value);
                CREATE INDEX IF NOT EXISTS idx_fabrics_favorite ON fabrics(is_favorite);
                CREATE INDEX IF NOT EXISTS idx_fabrics_hash ON fabrics(swatch_hash);
                CREATE INDEX IF NOT EXISTS idx_fabric_tags_tag ON fabric_tags(tag_id);
                """
            )
            self._conn.execute("PRAGMA foreign_keys = ON;")

            # Backfill hue/value on any pre-v2 fabric rows
            legacy_rows = self._conn.execute(
                "SELECT id, name, color_hex, image_path FROM fabrics"
            ).fetchall()
            for r in legacy_rows:
                fab = Fabric(
                    name=r["name"],
                    color_hex=r["color_hex"],
                    image_path=r["image_path"],
                )
                self._conn.execute(
                    "UPDATE fabrics SET color_hue = ?, color_value = ? WHERE id = ?",
                    (fab.color_hue, fab.color_value, int(r["id"])),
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

    def _migrate_to_v3(self) -> None:
        """Upgrade library.db to schema v3 (personal fabric stash & transaction ledger)."""
        with self._conn:
            self._conn.executescript(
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
                );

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
                );

                CREATE INDEX IF NOT EXISTS idx_stash_items_fabric ON stash_items(fabric_id);
                CREATE INDEX IF NOT EXISTS idx_stash_tx_fabric ON stash_transactions(fabric_id);
                CREATE INDEX IF NOT EXISTS idx_stash_tx_batch ON stash_transactions(batch_id);
                """
            )
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute("PRAGMA user_version = 3;")

    def _migrate_to_v4(self) -> None:
        """Upgrade library.db to schema v4 (reusable FPPPattern library table)."""
        with self._conn:
            self._conn.executescript(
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
                );
                """
            )
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute(f"PRAGMA user_version = {CURRENT_LIBRARY_SCHEMA_VERSION};")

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

        existing_fpp_names = {
            row["name"]
            for row in self._conn.execute("SELECT name FROM fpp_patterns").fetchall()
        }
        for pat in builtin_starter_fpp_patterns():
            if pat.name not in existing_fpp_names:
                self.add_fpp_pattern(pat)

    # ------------------------------------------------------------------
    # Fabrics CRUD
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_fabric(row: sqlite3.Row, *, tags: list[str] | None = None) -> Fabric:
        return Fabric(
            source_library_id=int(row["id"]),
            name=row["name"],
            manufacturer=row["manufacturer"],
            color_hex=row["color_hex"],
            image_path=row["image_path"],
            swatch_scale_in=float(row["swatch_scale_in"]),
            width_in=float(row["width_in"]),
            notes=row["notes"],
            created_at=row["created_at"],
            collection=row["collection"],
            fabric_type=row["fabric_type"] or "solid",
            swatch_hash=row["swatch_hash"],
            thumb_path=row["thumb_path"],
            color_hue=float(row["color_hue"]),
            color_value=float(row["color_value"]),
            is_favorite=bool(row["is_favorite"]),
            tags=list(tags) if tags is not None else [],
        )

    def _load_tags_map(self, fabric_ids: list[int]) -> dict[int, list[str]]:
        if not fabric_ids:
            return {}
        result: dict[int, list[str]] = {}
        # Chunk to stay well within SQLite variable limits even at 10,000+ rows
        chunk_size = 500
        for start in range(0, len(fabric_ids), chunk_size):
            chunk = fabric_ids[start : start + chunk_size]
            placeholders = ",".join("?" for _ in chunk)
            rows = self._conn.execute(
                f"""
                SELECT ft.fabric_id, t.name
                FROM fabric_tags ft
                JOIN tags t ON t.id = ft.tag_id
                WHERE ft.fabric_id IN ({placeholders})
                ORDER BY t.name COLLATE NOCASE ASC
                """,
                chunk,
            ).fetchall()
            for r in rows:
                result.setdefault(int(r["fabric_id"]), []).append(str(r["name"]))
        return result

    def add_fabric(self, fabric: Fabric) -> Fabric:
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO fabrics (
                    name, manufacturer, color_hex, image_path,
                    swatch_scale_in, width_in, notes,
                    collection, fabric_type, swatch_hash, thumb_path,
                    color_hue, color_value, is_favorite
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fabric.name,
                    fabric.manufacturer,
                    fabric.color_hex,
                    fabric.image_path,
                    fabric.swatch_scale_in,
                    fabric.width_in,
                    fabric.notes,
                    fabric.collection,
                    fabric.fabric_type,
                    fabric.swatch_hash,
                    fabric.thumb_path,
                    fabric.color_hue if fabric.color_hue is not None else 0.0,
                    fabric.color_value if fabric.color_value is not None else 50.0,
                    1 if fabric.is_favorite else 0,
                ),
            )
            fabric_id = int(cursor.lastrowid)  # type: ignore[arg-type]
            if fabric.tags:
                self._set_fabric_tags_in_tx(fabric_id, fabric.tags)
            self._sync_fabric_fts_in_tx(fabric_id, fabric)
        saved = self.get_fabric(fabric_id)
        assert saved is not None
        return saved

    def add_fabrics_bulk(self, fabrics: list[Fabric]) -> int:
        """Insert many fabrics inside a single SQLite transaction for high-volume imports."""
        if not fabrics:
            return 0
        inserted = 0
        with self._conn:
            for fab in fabrics:
                cursor = self._conn.execute(
                    """
                    INSERT INTO fabrics (
                        name, manufacturer, color_hex, image_path,
                        swatch_scale_in, width_in, notes,
                        collection, fabric_type, swatch_hash, thumb_path,
                        color_hue, color_value, is_favorite
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        fab.name,
                        fab.manufacturer,
                        fab.color_hex,
                        fab.image_path,
                        fab.swatch_scale_in,
                        fab.width_in,
                        fab.notes,
                        fab.collection,
                        fab.fabric_type,
                        fab.swatch_hash,
                        fab.thumb_path,
                        fab.color_hue if fab.color_hue is not None else 0.0,
                        fab.color_value if fab.color_value is not None else 50.0,
                        1 if fab.is_favorite else 0,
                    ),
                )
                fid = int(cursor.lastrowid)  # type: ignore[arg-type]
                if fab.tags:
                    self._set_fabric_tags_in_tx(fid, fab.tags)
                self._sync_fabric_fts_in_tx(fid, fab)
                inserted += 1
        return inserted

    def get_fabric(self, fabric_id: int) -> Fabric | None:
        row = self._conn.execute(
            "SELECT * FROM fabrics WHERE id = ?",
            (fabric_id,),
        ).fetchone()
        if row is None:
            return None
        tags = self._load_tags_map([fabric_id]).get(fabric_id, [])
        return self._row_to_fabric(row, tags=tags)

    def list_fabrics(self) -> list[Fabric]:
        rows = self._conn.execute("SELECT * FROM fabrics ORDER BY id ASC").fetchall()
        tags_map = self._load_tags_map([int(r["id"]) for r in rows])
        return [self._row_to_fabric(r, tags=tags_map.get(int(r["id"]), [])) for r in rows]

    def query_fabrics(
        self,
        *,
        search: str = "",
        manufacturer: str | None = None,
        collection: str | None = None,
        fabric_type: str | None = None,
        tag: str | None = None,
        favorites_only: bool = False,
        in_stash_only: bool = False,
        library_ids: list[int] | set[int] | None = None,
        sort_by: str = "id",
        limit: int | None = None,
        offset: int = 0,
    ) -> list[Fabric]:
        """Fast indexed + FTS5 query across large fabric libraries (5,000+ fabrics)."""
        joins: list[str] = []
        where: list[str] = []
        params: list[object] = []

        cleaned_search = search.strip()
        if cleaned_search:
            tokens = re.findall(r"[0-9A-Za-z_]+", cleaned_search)
            if self._fts_enabled and tokens:
                fts_expr = " AND ".join(f'"{tok}"*' for tok in tokens)
                joins.append("JOIN fabrics_fts ON fabrics_fts.rowid = f.id")
                where.append("fabrics_fts MATCH ?")
                params.append(fts_expr)
            else:
                like = f"%{cleaned_search}%"
                where.append(
                    "(f.name LIKE ? OR COALESCE(f.manufacturer, '') LIKE ? "
                    "OR COALESCE(f.collection, '') LIKE ? OR COALESCE(f.notes, '') LIKE ?)"
                )
                params.extend([like, like, like, like])

        if manufacturer:
            where.append("f.manufacturer = ?")
            params.append(manufacturer)
        if collection:
            where.append("f.collection = ?")
            params.append(collection)
        if fabric_type:
            where.append("f.fabric_type = ?")
            params.append(fabric_type)
        if favorites_only:
            where.append("f.is_favorite = 1")
        if in_stash_only:
            where.append(
                "EXISTS (SELECT 1 FROM stash_items si "
                "WHERE si.fabric_id = f.id AND si.quantity > 0 AND si.length_in > 0)"
            )
        if tag:
            joins.append("JOIN fabric_tags ft ON ft.fabric_id = f.id")
            joins.append("JOIN tags t ON t.id = ft.tag_id")
            where.append("t.name = ? COLLATE NOCASE")
            params.append(tag)
        if library_ids is not None:
            id_list = sorted({int(i) for i in library_ids})
            if not id_list:
                return []
            placeholders = ",".join("?" for _ in id_list)
            where.append(f"f.id IN ({placeholders})")
            params.extend(id_list)

        sort_map = {
            "id": "f.id ASC",
            "name": "f.name COLLATE NOCASE ASC",
            "hue": "f.color_hue ASC, f.color_value DESC, f.name COLLATE NOCASE ASC",
            "value_asc": "f.color_value ASC, f.name COLLATE NOCASE ASC",
            "value_desc": "f.color_value DESC, f.name COLLATE NOCASE ASC",
        }
        order_sql = sort_map.get(sort_by, "f.id ASC")
        join_sql = " ".join(joins)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        limit_sql = ""
        if limit is not None:
            limit_sql = " LIMIT ? OFFSET ?"
            params.extend([int(limit), int(offset)])

        rows = self._conn.execute(
            f"SELECT DISTINCT f.* FROM fabrics f {join_sql} {where_sql} "
            f"ORDER BY {order_sql}{limit_sql}",
            params,
        ).fetchall()
        tags_map = self._load_tags_map([int(r["id"]) for r in rows])
        return [self._row_to_fabric(r, tags=tags_map.get(int(r["id"]), [])) for r in rows]

    def count_fabrics(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM fabrics").fetchone()
        return int(row["cnt"]) if row is not None else 0

    def list_manufacturers(self) -> list[str]:
        rows = self._conn.execute(
            """
            SELECT DISTINCT manufacturer FROM fabrics
            WHERE manufacturer IS NOT NULL AND TRIM(manufacturer) != ''
            ORDER BY manufacturer COLLATE NOCASE ASC
            """
        ).fetchall()
        return [str(r["manufacturer"]) for r in rows]

    def list_collections(self) -> list[str]:
        rows = self._conn.execute(
            """
            SELECT DISTINCT collection FROM fabrics
            WHERE collection IS NOT NULL AND TRIM(collection) != ''
            ORDER BY collection COLLATE NOCASE ASC
            """
        ).fetchall()
        return [str(r["collection"]) for r in rows]

    def list_tags(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT name FROM tags ORDER BY name COLLATE NOCASE ASC"
        ).fetchall()
        return [str(r["name"]) for r in rows]

    def set_fabric_favorite(self, fabric_id: int, is_favorite: bool) -> bool:
        with self._conn:
            cursor = self._conn.execute(
                "UPDATE fabrics SET is_favorite = ? WHERE id = ?",
                (1 if is_favorite else 0, fabric_id),
            )
        return cursor.rowcount > 0

    def set_fabric_tags(self, fabric_id: int, tags: list[str]) -> list[str]:
        fab = self.get_fabric(fabric_id)
        if fab is None:
            raise KeyError(f"Fabric id {fabric_id} not found.")
        with self._conn:
            saved_tags = self._set_fabric_tags_in_tx(fabric_id, tags)
            fab.tags = saved_tags
            self._sync_fabric_fts_in_tx(fabric_id, fab)
        return saved_tags

    def update_fabric(self, fabric: Fabric) -> Fabric:
        if fabric.source_library_id is None:
            raise ValueError("Cannot update fabric without source_library_id.")
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE fabrics
                SET name = ?, manufacturer = ?, color_hex = ?, image_path = ?,
                    swatch_scale_in = ?, width_in = ?, notes = ?,
                    collection = ?, fabric_type = ?, swatch_hash = ?, thumb_path = ?,
                    color_hue = ?, color_value = ?, is_favorite = ?
                WHERE id = ?
                """,
                (
                    fabric.name,
                    fabric.manufacturer,
                    fabric.color_hex,
                    fabric.image_path,
                    fabric.swatch_scale_in,
                    fabric.width_in,
                    fabric.notes,
                    fabric.collection,
                    fabric.fabric_type,
                    fabric.swatch_hash,
                    fabric.thumb_path,
                    fabric.color_hue if fabric.color_hue is not None else 0.0,
                    fabric.color_value if fabric.color_value is not None else 50.0,
                    1 if fabric.is_favorite else 0,
                    fabric.source_library_id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Fabric id {fabric.source_library_id} not found.")
            self._set_fabric_tags_in_tx(fabric.source_library_id, fabric.tags)
            self._sync_fabric_fts_in_tx(fabric.source_library_id, fabric)
        updated = self.get_fabric(fabric.source_library_id)
        assert updated is not None
        return updated

    def delete_fabric(self, fabric_id: int) -> bool:
        with self._conn:
            cursor = self._conn.execute("DELETE FROM fabrics WHERE id = ?", (fabric_id,))
            if cursor.rowcount > 0 and self._fts_enabled:
                self._conn.execute("DELETE FROM fabrics_fts WHERE rowid = ?", (fabric_id,))
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Blocks CRUD
    # ------------------------------------------------------------------

    def _load_patches_for_block(self, block_id: int) -> list[Patch]:
        rows = self._conn.execute(
            """
            SELECT patch_index, shape_type, points_json, color_slot
            FROM block_patches
            WHERE block_id = ?
            ORDER BY patch_index ASC
            """,
            (block_id,),
        ).fetchall()
        return [
            Patch(
                patch_index=int(row["patch_index"]),
                shape_type=row["shape_type"],
                points=[(float(pt[0]), float(pt[1])) for pt in json.loads(row["points_json"])],
                color_slot=int(row["color_slot"]),
            )
            for row in rows
        ]

    def _row_to_block(self, row: sqlite3.Row) -> Block:
        block_id = int(row["id"])
        keys = row.keys()
        sugg = row["suggested_size_in"] if "suggested_size_in" in keys else None
        min_s = row["min_size_in"] if "min_size_in" in keys else None
        sugg_h = row["suggested_height_in"] if "suggested_height_in" in keys else None
        min_h = row["min_height_in"] if "min_height_in" in keys else None
        return Block(
            source_library_id=block_id,
            name=row["name"],
            geometry_family=row["geometry_family"],
            grid_cols=int(row["grid_cols"]),
            grid_rows=int(row["grid_rows"]),
            is_builtin=bool(row["is_builtin"]),
            created_at=row["created_at"],
            suggested_size_in=float(sugg) if sugg is not None else None,
            min_size_in=float(min_s) if min_s is not None else None,
            suggested_height_in=float(sugg_h) if sugg_h is not None else None,
            min_height_in=float(min_h) if min_h is not None else None,
            patches=self._load_patches_for_block(block_id),
        )

    def add_block(self, block: Block) -> Block:
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO blocks (
                    name, geometry_family, grid_cols, grid_rows, is_builtin,
                    suggested_size_in, min_size_in, suggested_height_in, min_height_in
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    block.name,
                    block.geometry_family,
                    block.grid_cols,
                    block.grid_rows,
                    1 if block.is_builtin else 0,
                    block.suggested_size_in,
                    block.min_size_in,
                    block.suggested_height_in,
                    block.min_height_in,
                ),
            )
            block_id = cursor.lastrowid
            assert block_id is not None
            self._insert_block_patches(int(block_id), block.patches)
        saved = self.get_block(int(block_id))
        assert saved is not None
        return saved

    def _insert_block_patches(self, block_id: int, patches: list[Patch]) -> None:
        self._conn.executemany(
            """
            INSERT INTO block_patches (block_id, patch_index, shape_type, points_json, color_slot)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    block_id,
                    patch.patch_index,
                    patch.shape_type,
                    json.dumps([[pt[0], pt[1]] for pt in patch.points]),
                    patch.color_slot,
                )
                for patch in patches
            ],
        )

    def get_block(self, block_id: int) -> Block | None:
        row = self._conn.execute(
            "SELECT * FROM blocks WHERE id = ?",
            (block_id,),
        ).fetchone()
        return self._row_to_block(row) if row is not None else None

    def get_block_by_name(self, name: str) -> Block | None:
        row = self._conn.execute(
            "SELECT * FROM blocks WHERE name = ?",
            (name,),
        ).fetchone()
        return self._row_to_block(row) if row is not None else None

    def list_blocks(self, *, geometry_family: str | None = None) -> list[Block]:
        if geometry_family is None:
            rows = self._conn.execute("SELECT * FROM blocks ORDER BY id ASC").fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM blocks WHERE geometry_family = ? ORDER BY id ASC",
                (geometry_family,),
            ).fetchall()
        return [self._row_to_block(row) for row in rows]

    def update_block(self, block: Block) -> Block:
        if block.source_library_id is None:
            raise ValueError("Cannot update block without source_library_id.")
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE blocks
                SET name = ?, geometry_family = ?, grid_cols = ?, grid_rows = ?, is_builtin = ?,
                    suggested_size_in = ?, min_size_in = ?,
                    suggested_height_in = ?, min_height_in = ?
                WHERE id = ?
                """,
                (
                    block.name,
                    block.geometry_family,
                    block.grid_cols,
                    block.grid_rows,
                    1 if block.is_builtin else 0,
                    block.suggested_size_in,
                    block.min_size_in,
                    block.suggested_height_in,
                    block.min_height_in,
                    block.source_library_id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Block id {block.source_library_id} not found.")
            self._conn.execute(
                "DELETE FROM block_patches WHERE block_id = ?",
                (block.source_library_id,),
            )
            self._insert_block_patches(block.source_library_id, block.patches)
        updated = self.get_block(block.source_library_id)
        assert updated is not None
        return updated

    def delete_block(self, block_id: int) -> bool:
        with self._conn:
            cursor = self._conn.execute("DELETE FROM blocks WHERE id = ?", (block_id,))
        return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Personal Fabric Stash CRUD & Reversible Deductions (Milestone 10)
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_stash_item(row: sqlite3.Row) -> StashItem:
        return StashItem(
            id=int(row["id"]),
            fabric_id=int(row["fabric_id"]),
            cut_kind=row["cut_kind"],
            width_in=float(row["width_in"]),
            length_in=float(row["length_in"]),
            quantity=int(row["quantity"]),
            location=str(row["location"] or ""),
            prewashed=bool(row["prewashed"]),
            notes=str(row["notes"] or ""),
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_stash_tx(row: sqlite3.Row) -> StashTransaction:
        return StashTransaction(
            id=int(row["id"]),
            stash_item_id=(
                int(row["stash_item_id"]) if row["stash_item_id"] is not None else None
            ),
            fabric_id=int(row["fabric_id"]),
            delta_length_in=float(row["delta_length_in"]),
            project_name=str(row["project_name"] or ""),
            reason=row["reason"],
            notes=str(row["notes"] or ""),
            batch_id=row["batch_id"],
            reverted=bool(row["reverted"]),
            revert_payload_json=row["revert_payload_json"],
            created_at=row["created_at"],
        )

    def add_stash_item(self, item: StashItem, *, record_transaction: bool = True) -> StashItem:
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO stash_items (
                    fabric_id, cut_kind, width_in, length_in, quantity,
                    location, prewashed, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.fabric_id,
                    item.cut_kind,
                    item.width_in,
                    item.length_in,
                    item.quantity,
                    item.location,
                    1 if item.prewashed else 0,
                    item.notes,
                ),
            )
            item_id = cursor.lastrowid
            assert item_id is not None
            if record_transaction and item.is_available:
                fab = self.get_fabric(item.fabric_id)
                ref_wof = fab.width_in if fab is not None else max(1.0, item.width_in)
                eq_len = item.total_area_sq_in / max(1.0, ref_wof)
                self._conn.execute(
                    """
                    INSERT INTO stash_transactions (
                        stash_item_id, fabric_id, delta_length_in,
                        project_name, reason, notes
                    )
                    VALUES (?, ?, ?, '', 'added', ?)
                    """,
                    (int(item_id), item.fabric_id, round(eq_len, 3), item.display_summary()),
                )
        saved = self.get_stash_item(int(item_id))
        assert saved is not None
        return saved

    def get_stash_item(self, item_id: int) -> StashItem | None:
        row = self._conn.execute(
            "SELECT * FROM stash_items WHERE id = ?",
            (item_id,),
        ).fetchone()
        return self._row_to_stash_item(row) if row is not None else None

    def list_stash_items(
        self,
        *,
        fabric_id: int | None = None,
        include_empty: bool = False,
    ) -> list[StashItem]:
        where: list[str] = []
        params: list[object] = []
        if fabric_id is not None:
            where.append("fabric_id = ?")
            params.append(fabric_id)
        if not include_empty:
            where.append("quantity > 0 AND length_in > 0")
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        rows = self._conn.execute(
            f"SELECT * FROM stash_items {where_sql} ORDER BY fabric_id ASC, id ASC",
            params,
        ).fetchall()
        return [self._row_to_stash_item(r) for r in rows]

    def update_stash_item(self, item: StashItem) -> StashItem:
        if item.id is None:
            raise ValueError("Cannot update StashItem without id.")
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE stash_items
                SET fabric_id = ?, cut_kind = ?, width_in = ?, length_in = ?,
                    quantity = ?, location = ?, prewashed = ?, notes = ?,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (
                    item.fabric_id,
                    item.cut_kind,
                    item.width_in,
                    item.length_in,
                    item.quantity,
                    item.location,
                    1 if item.prewashed else 0,
                    item.notes,
                    item.id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"StashItem id {item.id} not found.")
        updated = self.get_stash_item(item.id)
        assert updated is not None
        return updated

    def delete_stash_item(self, item_id: int) -> bool:
        with self._conn:
            cursor = self._conn.execute("DELETE FROM stash_items WHERE id = ?", (item_id,))
        return cursor.rowcount > 0

    def stash_fabric_ids(self) -> set[int]:
        """Return all library fabric IDs that currently have available stash cuts."""
        rows = self._conn.execute(
            "SELECT DISTINCT fabric_id FROM stash_items WHERE quantity > 0 AND length_in > 0"
        ).fetchall()
        return {int(r["fabric_id"]) for r in rows}

    def stash_summary_by_fabric(self) -> dict[int, float]:
        """Return total equivalent yards on hand per library fabric ID."""
        rows = self._conn.execute(
            """
            SELECT si.fabric_id,
                   SUM(si.width_in * si.length_in * si.quantity) AS total_area,
                   COALESCE(f.width_in, 42.0) AS ref_wof
            FROM stash_items si
            JOIN fabrics f ON f.id = si.fabric_id
            WHERE si.quantity > 0 AND si.length_in > 0
            GROUP BY si.fabric_id
            """
        ).fetchall()
        result: dict[int, float] = {}
        for r in rows:
            ref_wof = max(1.0, float(r["ref_wof"]))
            result[int(r["fabric_id"])] = float(r["total_area"]) / (ref_wof * 36.0)
        return result

    def list_stash_transactions(
        self,
        *,
        fabric_id: int | None = None,
        batch_id: str | None = None,
        limit: int = 100,
    ) -> list[StashTransaction]:
        where: list[str] = []
        params: list[object] = []
        if fabric_id is not None:
            where.append("fabric_id = ?")
            params.append(fabric_id)
        if batch_id is not None:
            where.append("batch_id = ?")
            params.append(batch_id)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""
        params.append(int(limit))
        rows = self._conn.execute(
            f"SELECT * FROM stash_transactions {where_sql} ORDER BY id DESC LIMIT ?",
            params,
        ).fetchall()
        return [self._row_to_stash_tx(r) for r in rows]

    def deduct_project_from_stash(
        self,
        project_name: str,
        yards_by_fabric_id: dict[int, float],
    ) -> tuple[str, list[StashTransaction]]:
        """Deduct project yardage from available stash cuts atomically with lossless revert."""
        batch_id = uuid.uuid4().hex[:12]
        cut_priority = {
            "yardage": 0,
            "half_yard": 1,
            "fat_quarter": 2,
            "fat_eighth": 3,
            "remnant": 4,
            "precut": 5,
        }
        created_tx_ids: list[int] = []

        with self._conn:
            for fabric_id, needed_yards in yards_by_fabric_id.items():
                if needed_yards <= 1e-6:
                    continue
                fab = self.get_fabric(fabric_id)
                if fab is None:
                    continue
                ref_wof = max(1.0, fab.width_in)
                remaining_area = needed_yards * 36.0 * ref_wof

                cuts = self.list_stash_items(fabric_id=fabric_id, include_empty=False)
                cuts.sort(key=lambda c: (cut_priority.get(c.cut_kind, 9), -c.length_in, c.id or 0))
                if not cuts:
                    continue

                consumed_total_area = 0.0
                restored_items: list[dict[str, object]] = []
                created_item_ids: list[int] = []
                primary_item_id: int | None = None

                for cut in cuts:
                    if remaining_area <= 1e-6:
                        break
                    assert cut.id is not None
                    if primary_item_id is None:
                        primary_item_id = cut.id
                    piece_area = cut.width_in * cut.length_in
                    total_cut_area = piece_area * float(cut.quantity)
                    if total_cut_area <= 1e-6:
                        continue

                    restored_items.append(
                        {
                            "id": cut.id,
                            "fabric_id": cut.fabric_id,
                            "cut_kind": cut.cut_kind,
                            "width_in": cut.width_in,
                            "length_in": cut.length_in,
                            "quantity": cut.quantity,
                            "location": cut.location,
                            "prewashed": cut.prewashed,
                            "notes": cut.notes,
                        }
                    )

                    if total_cut_area <= remaining_area + 1e-6:
                        self._conn.execute(
                            """
                            UPDATE stash_items
                            SET length_in = 0.0, quantity = 0, updated_at = datetime('now')
                            WHERE id = ?
                            """,
                            (cut.id,),
                        )
                        consumed_total_area += total_cut_area
                        remaining_area -= total_cut_area
                    else:
                        whole = int(remaining_area // piece_area)
                        leftover_area = remaining_area - float(whole) * piece_area
                        remaining_pieces = cut.quantity - whole

                        if leftover_area <= 1e-6:
                            self._conn.execute(
                                """
                                UPDATE stash_items
                                SET quantity = ?, updated_at = datetime('now')
                                WHERE id = ?
                                """,
                                (remaining_pieces, cut.id),
                            )
                        elif remaining_pieces == 1:
                            new_len = max(
                                0.0, round(cut.length_in - leftover_area / cut.width_in, 3)
                            )
                            self._conn.execute(
                                """
                                UPDATE stash_items
                                SET quantity = 1, length_in = ?, updated_at = datetime('now')
                                WHERE id = ?
                                """,
                                (new_len, cut.id),
                            )
                        else:
                            new_len = max(
                                0.0, round(cut.length_in - leftover_area / cut.width_in, 3)
                            )
                            self._conn.execute(
                                """
                                UPDATE stash_items
                                SET quantity = ?, updated_at = datetime('now')
                                WHERE id = ?
                                """,
                                (remaining_pieces - 1, cut.id),
                            )
                            if new_len > 1e-3:
                                rem_kind = "yardage" if cut.cut_kind == "yardage" else "remnant"
                                rem_cur = self._conn.execute(
                                    """
                                    INSERT INTO stash_items (
                                        fabric_id, cut_kind, width_in, length_in, quantity,
                                        location, prewashed, notes
                                    )
                                    VALUES (?, ?, ?, ?, 1, ?, ?, ?)
                                    """,
                                    (
                                        cut.fabric_id,
                                        rem_kind,
                                        cut.width_in,
                                        new_len,
                                        cut.location,
                                        1 if cut.prewashed else 0,
                                        cut.notes,
                                    ),
                                )
                                assert rem_cur.lastrowid is not None
                                created_item_ids.append(int(rem_cur.lastrowid))

                        consumed_total_area += remaining_area
                        remaining_area = 0.0

                if consumed_total_area > 1e-6:
                    delta_len = -round(consumed_total_area / ref_wof, 3)
                    payload = json.dumps(
                        {
                            "restored_items": restored_items,
                            "created_item_ids": created_item_ids,
                        }
                    )
                    tx_cur = self._conn.execute(
                        """
                        INSERT INTO stash_transactions (
                            stash_item_id, fabric_id, delta_length_in, project_name,
                            reason, notes, batch_id, reverted, revert_payload_json
                        )
                        VALUES (?, ?, ?, ?, 'project_cut', ?, ?, 0, ?)
                        """,
                        (
                            primary_item_id,
                            fabric_id,
                            delta_len,
                            project_name,
                            f"Deducted {-delta_len / 36.0:.2f} yd for {project_name}",
                            batch_id,
                            payload,
                        ),
                    )
                    assert tx_cur.lastrowid is not None
                    created_tx_ids.append(int(tx_cur.lastrowid))

        txs = [
            self._row_to_stash_tx(r)
            for r in self._conn.execute(
                "SELECT * FROM stash_transactions WHERE batch_id = ? ORDER BY id ASC",
                (batch_id,),
            ).fetchall()
        ]
        return (batch_id, txs)

    def revert_stash_batch(self, batch_id: str) -> int:
        """Atomically revert a previous project deduction batch, restoring exact stash cuts."""
        rows = self._conn.execute(
            """
            SELECT * FROM stash_transactions
            WHERE batch_id = ? AND reason = 'project_cut' AND reverted = 0
            ORDER BY id ASC
            """,
            (batch_id,),
        ).fetchall()
        if not rows:
            return 0

        reverted_count = 0
        with self._conn:
            for row in rows:
                tx = self._row_to_stash_tx(row)
                if tx.revert_payload_json:
                    payload = json.loads(tx.revert_payload_json)
                    for created_id in payload.get("created_item_ids", []):
                        self._conn.execute(
                            "DELETE FROM stash_items WHERE id = ?",
                            (int(created_id),),
                        )
                    for snap in payload.get("restored_items", []):
                        snap_id = int(snap["id"])
                        existing = self._conn.execute(
                            "SELECT id FROM stash_items WHERE id = ?",
                            (snap_id,),
                        ).fetchone()
                        if existing is not None:
                            self._conn.execute(
                                """
                                UPDATE stash_items
                                SET width_in = ?, length_in = ?, quantity = ?,
                                    updated_at = datetime('now')
                                WHERE id = ?
                                """,
                                (
                                    float(snap["width_in"]),
                                    float(snap["length_in"]),
                                    int(snap["quantity"]),
                                    snap_id,
                                ),
                            )
                        else:
                            self._conn.execute(
                                """
                                INSERT INTO stash_items (
                                    id, fabric_id, cut_kind, width_in, length_in,
                                    quantity, location, prewashed, notes
                                )
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    snap_id,
                                    int(snap["fabric_id"]),
                                    str(snap["cut_kind"]),
                                    float(snap["width_in"]),
                                    float(snap["length_in"]),
                                    int(snap["quantity"]),
                                    str(snap.get("location", "")),
                                    1 if snap.get("prewashed") else 0,
                                    str(snap.get("notes", "")),
                                ),
                            )

                self._conn.execute(
                    "UPDATE stash_transactions SET reverted = 1 WHERE id = ?",
                    (tx.id,),
                )
                self._conn.execute(
                    """
                    INSERT INTO stash_transactions (
                        stash_item_id, fabric_id, delta_length_in, project_name,
                        reason, notes, batch_id, reverted
                    )
                    VALUES (?, ?, ?, ?, 'reverted', ?, ?, 1)
                    """,
                    (
                        tx.stash_item_id,
                        tx.fabric_id,
                        round(-tx.delta_length_in, 3),
                        tx.project_name,
                        f"Reverted deduction batch {batch_id}",
                        batch_id,
                    ),
                )
                reverted_count += 1
        return reverted_count

    # ------------------------------------------------------------------
    # FPP Patterns CRUD (Library Schema v4)
    # ------------------------------------------------------------------

    @staticmethod
    def _serialize_fpp_sections(sections: list[FPPSection]) -> str:
        payload = [
            {
                "id": sec.id,
                "label": sec.label,
                "x_in": sec.x_in,
                "y_in": sec.y_in,
                "width_in": sec.width_in,
                "height_in": sec.height_in,
                "rotation_deg": sec.rotation_deg,
                "pieces": [
                    {
                        "piece_number": p.piece_number,
                        "points": [[pt[0], pt[1]] for pt in p.points],
                        "color_slot": p.color_slot,
                        "fabric_id": p.fabric_id,
                        "label": p.label,
                    }
                    for p in sec.pieces
                ],
            }
            for sec in sections
        ]
        return json.dumps(payload)

    @staticmethod
    def _deserialize_fpp_sections(raw_json: str) -> list[FPPSection]:
        raw_list = json.loads(raw_json)
        sections: list[FPPSection] = []
        for s in raw_list:
            pieces = [
                FPPPiece(
                    piece_number=int(p["piece_number"]),
                    points=[(float(pt[0]), float(pt[1])) for pt in p["points"]],
                    color_slot=int(p.get("color_slot", 1)),
                    fabric_id=p.get("fabric_id"),
                    label=str(p.get("label", "")),
                )
                for p in s.get("pieces", [])
            ]
            sections.append(
                FPPSection(
                    id=str(s["id"]),
                    label=str(s.get("label", "A")),
                    x_in=float(s.get("x_in", 0.0)),
                    y_in=float(s.get("y_in", 0.0)),
                    width_in=float(s.get("width_in", 12.0)),
                    height_in=float(s.get("height_in", 12.0)),
                    rotation_deg=float(s.get("rotation_deg", 0.0)),
                    pieces=pieces,
                )
            )
        return sections

    @classmethod
    def _row_to_fpp_pattern(cls, row: sqlite3.Row) -> FPPPattern:
        return FPPPattern(
            source_library_id=int(row["id"]),
            name=str(row["name"]),
            width_in=float(row["width_in"]),
            height_in=float(row["height_in"]),
            sections=cls._deserialize_fpp_sections(row["sections_json"]),
            notes=str(row["notes"] or ""),
            is_builtin=bool(row["is_builtin"]),
            created_at=row["created_at"],
        )

    def add_fpp_pattern(self, pattern: FPPPattern) -> FPPPattern:
        sections_json = self._serialize_fpp_sections(pattern.sections)
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO fpp_patterns (
                    name, width_in, height_in, sections_json, notes, is_builtin
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    pattern.name.strip(),
                    pattern.width_in,
                    pattern.height_in,
                    sections_json,
                    pattern.notes,
                    1 if pattern.is_builtin else 0,
                ),
            )
            new_id = cur.lastrowid
        assert new_id is not None
        loaded = self.get_fpp_pattern(int(new_id))
        assert loaded is not None
        return loaded

    def update_fpp_pattern(self, pattern_id: int, pattern: FPPPattern) -> FPPPattern:
        sections_json = self._serialize_fpp_sections(pattern.sections)
        with self._conn:
            self._conn.execute(
                """
                UPDATE fpp_patterns
                SET name = ?, width_in = ?, height_in = ?, sections_json = ?, notes = ?
                WHERE id = ?
                """,
                (
                    pattern.name.strip(),
                    pattern.width_in,
                    pattern.height_in,
                    sections_json,
                    pattern.notes,
                    pattern_id,
                ),
            )
        loaded = self.get_fpp_pattern(pattern_id)
        if loaded is None:
            raise KeyError(f"FPP pattern id {pattern_id} not found.")
        return loaded

    def delete_fpp_pattern(self, pattern_id: int) -> bool:
        with self._conn:
            cur = self._conn.execute("DELETE FROM fpp_patterns WHERE id = ?", (pattern_id,))
        return cur.rowcount > 0

    def get_fpp_pattern(self, pattern_id: int) -> FPPPattern | None:
        row = self._conn.execute(
            "SELECT * FROM fpp_patterns WHERE id = ?", (pattern_id,)
        ).fetchone()
        return self._row_to_fpp_pattern(row) if row is not None else None

    def get_fpp_pattern_by_name(self, name: str) -> FPPPattern | None:
        row = self._conn.execute(
            "SELECT * FROM fpp_patterns WHERE name = ? COLLATE NOCASE", (name.strip(),)
        ).fetchone()
        return self._row_to_fpp_pattern(row) if row is not None else None

    def list_fpp_patterns(self, *, search: str = "") -> list[FPPPattern]:
        q = search.strip()
        if q:
            like = f"%{q}%"
            rows = self._conn.execute(
                """
                SELECT * FROM fpp_patterns
                WHERE name LIKE ? OR notes LIKE ?
                ORDER BY is_builtin DESC, name COLLATE NOCASE ASC
                """,
                (like, like),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM fpp_patterns
                ORDER BY is_builtin DESC, name COLLATE NOCASE ASC
                """
            ).fetchall()
        return [self._row_to_fpp_pattern(r) for r in rows]

    def count_fpp_patterns(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM fpp_patterns").fetchone()[0])
