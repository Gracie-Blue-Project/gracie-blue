from __future__ import annotations

import re
import sqlite3

from gracie_blue.models.assets import Fabric


class LibraryFabricsMixin:
    """Fabric CRUD, FTS queries, tags, and favorites."""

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
