from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Sequence

from gracie_blue.models.assets import Fabric

_UNSET = object()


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
        has_image: bool | None = None,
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
            tokens = [
                tok for tok in re.findall(r"\w+", cleaned_search, flags=re.UNICODE)
                if tok.strip("_")
            ]
            if self._fts_enabled and tokens:
                fts_expr = " AND ".join(f'"{tok}"*' for tok in tokens)
                joins.append("JOIN fabrics_fts ON fabrics_fts.rowid = f.id")
                where.append("fabrics_fts MATCH ?")
                params.append(fts_expr)
            else:
                escaped = (
                    cleaned_search.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                )
                like = f"%{escaped}%"
                where.append(
                    "(f.name LIKE ? ESCAPE '\\' "
                    "OR COALESCE(f.manufacturer, '') LIKE ? ESCAPE '\\' "
                    "OR COALESCE(f.collection, '') LIKE ? ESCAPE '\\' "
                    "OR COALESCE(f.notes, '') LIKE ? ESCAPE '\\' "
                    "OR EXISTS ("
                    "SELECT 1 FROM fabric_tags ft_s "
                    "JOIN tags t_s ON t_s.id = ft_s.tag_id "
                    "WHERE ft_s.fabric_id = f.id AND t_s.name LIKE ? ESCAPE '\\'"
                    "))"
                )
                params.extend([like, like, like, like, like])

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
        if has_image is True:
            where.append("f.image_path IS NOT NULL AND TRIM(f.image_path) != ''")
        elif has_image is False:
            where.append("(f.image_path IS NULL OR TRIM(f.image_path) = '')")
        if tag:
            joins.append("JOIN fabric_tags ft ON ft.fabric_id = f.id")
            joins.append("JOIN tags t ON t.id = ft.tag_id")
            where.append("t.name = ? COLLATE NOCASE")
            params.append(tag)
        if library_ids is not None:
            id_list = sorted({int(i) for i in library_ids})
            if not id_list:
                return []
            if len(id_list) <= 500:
                placeholders = ",".join("?" for _ in id_list)
                where.append(f"f.id IN ({placeholders})")
                params.extend(id_list)
            else:
                chunks = []
                for start in range(0, len(id_list), 500):
                    chunk = id_list[start : start + 500]
                    placeholders = ",".join("?" for _ in chunk)
                    chunks.append(f"f.id IN ({placeholders})")
                    params.extend(chunk)
                where.append(f"({' OR '.join(chunks)})")

        if sort_by == "stash_desc":
            joins.append(
                "LEFT JOIN ("
                "SELECT si.fabric_id, "
                "SUM(si.width_in * si.length_in * si.quantity) AS stash_area "
                "FROM stash_items si "
                "WHERE si.quantity > 0 AND si.length_in > 0 "
                "GROUP BY si.fabric_id"
                ") st_sum ON st_sum.fabric_id = f.id"
            )

        sort_map = {
            "id": "f.id ASC",
            "name": "f.name COLLATE NOCASE ASC",
            "hue": "f.color_hue ASC, f.color_value DESC, f.name COLLATE NOCASE ASC",
            "value_asc": "f.color_value ASC, f.name COLLATE NOCASE ASC",
            "value_desc": "f.color_value DESC, f.name COLLATE NOCASE ASC",
            "stash_desc": (
                "COALESCE(st_sum.stash_area, 0.0) / (MAX(1.0, COALESCE(f.width_in, 42.0)) * 36.0) "
                "DESC, f.name COLLATE NOCASE ASC"
            ),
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

    def _prune_orphan_tags_in_tx(self) -> None:
        self._conn.execute(
            "DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM fabric_tags)"
        )

    def delete_fabric(self, fabric_id: int) -> bool:
        with self._conn:
            cursor = self._conn.execute("DELETE FROM fabrics WHERE id = ?", (fabric_id,))
            if cursor.rowcount > 0:
                if self._fts_enabled:
                    self._conn.execute("DELETE FROM fabrics_fts WHERE rowid = ?", (fabric_id,))
                self._prune_orphan_tags_in_tx()
        return cursor.rowcount > 0

    def delete_fabrics_bulk(self, fabric_ids: Sequence[int]) -> int:
        """Delete multiple fabrics atomically, cascading stash/tags and cleaning FTS/orphans."""
        ids = sorted({int(fid) for fid in fabric_ids})
        if not ids:
            return 0
        deleted = 0
        with self._conn:
            chunk_size = 500
            for start in range(0, len(ids), chunk_size):
                chunk = ids[start : start + chunk_size]
                placeholders = ",".join("?" for _ in chunk)
                cursor = self._conn.execute(
                    f"DELETE FROM fabrics WHERE id IN ({placeholders})",
                    chunk,
                )
                deleted += max(0, int(cursor.rowcount))
                if self._fts_enabled:
                    self._conn.execute(
                        f"DELETE FROM fabrics_fts WHERE rowid IN ({placeholders})",
                        chunk,
                    )
            if deleted > 0:
                self._prune_orphan_tags_in_tx()
        return deleted

    def duplicate_fabric(self, fabric_id: int, *, new_name: str | None = None) -> Fabric:
        """Create an editable copy of a library fabric with a unique name."""
        src = self.get_fabric(fabric_id)
        if src is None:
            raise KeyError(f"Fabric id {fabric_id} not found.")
        existing_lower = {
            str(r["name"]).strip().lower()
            for r in self._conn.execute("SELECT name FROM fabrics").fetchall()
        }
        if new_name is not None and new_name.strip():
            candidate = new_name.strip()
        else:
            base = f"{src.name} Copy"
            candidate = base
            idx = 2
            while candidate.lower() in existing_lower:
                candidate = f"{base} {idx}"
                idx += 1
        return self.add_fabric(
            Fabric(
                name=candidate,
                manufacturer=src.manufacturer,
                collection=src.collection,
                fabric_type=src.fabric_type,
                color_hex=src.color_hex,
                image_path=src.image_path,
                thumb_path=src.thumb_path,
                swatch_hash=src.swatch_hash,
                swatch_scale_in=src.swatch_scale_in,
                width_in=src.width_in,
                notes=src.notes,
                color_hue=src.color_hue,
                color_value=src.color_value,
                is_favorite=src.is_favorite,
                tags=list(src.tags),
            )
        )

    def bulk_update_fabrics(
        self,
        fabric_ids: Sequence[int],
        *,
        manufacturer: str | None | object = _UNSET,
        collection: str | None | object = _UNSET,
        fabric_type: str | None | object = _UNSET,
        width_in: float | None | object = _UNSET,
        swatch_scale_in: float | None | object = _UNSET,
        is_favorite: bool | None | object = _UNSET,
        add_tags: Sequence[str] | None = None,
        remove_tags: Sequence[str] | None = None,
    ) -> int:
        """Atomically apply metadata and tag updates across multiple fabrics."""
        ids = sorted({int(fid) for fid in fabric_ids})
        if not ids:
            return 0
        add_clean = [t.strip() for t in (add_tags or ()) if t and t.strip()]
        rem_lower = {t.strip().lower() for t in (remove_tags or ()) if t and t.strip()}
        updated_count = 0
        with self._conn:
            for fid in ids:
                fab = self.get_fabric(fid)
                if fab is None:
                    continue
                if manufacturer is not _UNSET:
                    fab.manufacturer = (
                        str(manufacturer).strip() or None if manufacturer is not None else None
                    )
                if collection is not _UNSET:
                    fab.collection = (
                        str(collection).strip() or None if collection is not None else None
                    )
                if fabric_type is not _UNSET and fabric_type:
                    fab.fabric_type = str(fabric_type).strip()
                if width_in is not _UNSET and width_in is not None:
                    fab.width_in = max(1.0, float(width_in))  # type: ignore[arg-type]
                if swatch_scale_in is not _UNSET and swatch_scale_in is not None:
                    fab.swatch_scale_in = max(0.1, float(swatch_scale_in))  # type: ignore[arg-type]
                if is_favorite is not _UNSET and is_favorite is not None:
                    fab.is_favorite = bool(is_favorite)

                tags = [t for t in fab.tags if t.lower() not in rem_lower]
                existing_lower = {t.lower() for t in tags}
                for t in add_clean:
                    if t.lower() not in existing_lower:
                        tags.append(t)
                        existing_lower.add(t.lower())

                self._conn.execute(
                    """
                    UPDATE fabrics
                    SET manufacturer = ?, collection = ?, fabric_type = ?,
                        width_in = ?, swatch_scale_in = ?, is_favorite = ?
                    WHERE id = ?
                    """,
                    (
                        fab.manufacturer,
                        fab.collection,
                        fab.fabric_type,
                        fab.width_in,
                        fab.swatch_scale_in,
                        1 if fab.is_favorite else 0,
                        fid,
                    ),
                )
                fab.tags = self._set_fabric_tags_in_tx(fid, tags)
                self._sync_fabric_fts_in_tx(fid, fab)
                updated_count += 1
            if updated_count > 0:
                self._prune_orphan_tags_in_tx()
        return updated_count

    def merge_fabrics(self, keep_fabric_id: int, merge_fabric_ids: Sequence[int]) -> int:
        """Merge duplicate fabrics into ``keep_fabric_id``, preserving stash & tags."""
        keep = self.get_fabric(keep_fabric_id)
        if keep is None:
            raise KeyError(f"Keep fabric id {keep_fabric_id} not found.")
        merge_ids = sorted({int(fid) for fid in merge_fabric_ids if int(fid) != keep_fabric_id})
        if not merge_ids:
            return 0

        merged_tags = list(keep.tags)
        seen_tags = {t.lower() for t in merged_tags}
        is_fav = bool(keep.is_favorite)
        actual_merge_ids: list[int] = []

        with self._conn:
            for mid in merge_ids:
                other = self.get_fabric(mid)
                if other is None:
                    continue
                actual_merge_ids.append(mid)
                if other.is_favorite:
                    is_fav = True
                for t in other.tags:
                    if t.lower() not in seen_tags:
                        merged_tags.append(t)
                        seen_tags.add(t.lower())
                # Reassign stash & palette references BEFORE deleting merged fabric
                self._conn.execute(
                    "UPDATE stash_items SET fabric_id = ? WHERE fabric_id = ?",
                    (keep_fabric_id, mid),
                )
                self._conn.execute(
                    "UPDATE stash_transactions SET fabric_id = ? WHERE fabric_id = ?",
                    (keep_fabric_id, mid),
                )
                self._conn.execute(
                    "UPDATE color_palette_entries SET fabric_library_id = ? "
                    "WHERE fabric_library_id = ?",
                    (keep_fabric_id, mid),
                )

            if not actual_merge_ids:
                return 0

            merge_id_set = set(actual_merge_ids)
            tx_rows = self._conn.execute(
                "SELECT id, revert_payload_json FROM stash_transactions "
                "WHERE revert_payload_json IS NOT NULL"
            ).fetchall()
            for tx_row in tx_rows:
                raw_payload = tx_row["revert_payload_json"]
                try:
                    payload = json.loads(raw_payload)
                except (ValueError, TypeError):
                    continue
                if not isinstance(payload, dict):
                    continue
                changed = False
                for snap in payload.get("restored_items", []):
                    if isinstance(snap, dict) and snap.get("fabric_id") in merge_id_set:
                        snap["fabric_id"] = keep_fabric_id
                        changed = True
                if changed:
                    self._conn.execute(
                        "UPDATE stash_transactions SET revert_payload_json = ? WHERE id = ?",
                        (json.dumps(payload), int(tx_row["id"])),
                    )

            for start in range(0, len(actual_merge_ids), 500):
                chunk = actual_merge_ids[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                self._conn.execute(
                    f"DELETE FROM fabrics WHERE id IN ({placeholders})",
                    chunk,
                )
                if self._fts_enabled:
                    self._conn.execute(
                        f"DELETE FROM fabrics_fts WHERE rowid IN ({placeholders})",
                        chunk,
                    )

            self._conn.execute(
                "UPDATE fabrics SET is_favorite = ? WHERE id = ?",
                (1 if is_fav else 0, keep_fabric_id),
            )
            keep.is_favorite = is_fav
            keep.tags = self._set_fabric_tags_in_tx(keep_fabric_id, merged_tags)
            self._sync_fabric_fts_in_tx(keep_fabric_id, keep)
            self._prune_orphan_tags_in_tx()
        return len(actual_merge_ids)

    def find_duplicate_fabrics(self, *, delta_e_threshold: float = 2.0) -> list[list[Fabric]]:
        """Detect exact-hash, duplicate-name, and near-identical same-brand solid clusters."""
        from gracie_blue.operations.color_harmony import cielab_distance

        fabrics = self.list_fabrics()
        n = len(fabrics)
        if n < 2:
            return []

        parent = list(range(n))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        by_hash: dict[str, int] = {}
        by_name: dict[str, int] = {}
        by_brand_type: dict[tuple[str, str], list[int]] = {}

        for idx, fab in enumerate(fabrics):
            h = (fab.swatch_hash or "").strip()
            if h:
                if h in by_hash:
                    union(idx, by_hash[h])
                else:
                    by_hash[h] = idx

            norm_name = fab.name.strip().lower()
            if norm_name:
                if norm_name in by_name:
                    union(idx, by_name[norm_name])
                else:
                    by_name[norm_name] = idx

            mfr = (fab.manufacturer or "").strip().lower()
            ftype = (fab.fabric_type or "").strip().lower()
            if mfr and not h:
                by_brand_type.setdefault((mfr, ftype), []).append(idx)

        for indices in by_brand_type.values():
            if len(indices) < 2:
                continue
            for i in range(len(indices)):
                idx_a = indices[i]
                hex_a = fabrics[idx_a].color_hex
                for j in range(i + 1, len(indices)):
                    idx_b = indices[j]
                    if cielab_distance(hex_a, fabrics[idx_b].color_hex) <= delta_e_threshold:
                        union(idx_a, idx_b)

        groups: dict[int, list[Fabric]] = {}
        for idx, fab in enumerate(fabrics):
            groups.setdefault(find(idx), []).append(fab)

        clusters = [grp for grp in groups.values() if len(grp) >= 2]
        clusters.sort(key=lambda grp: (-len(grp), grp[0].name.lower()))
        return clusters

    def rename_tag(self, old_tag: str, new_tag: str) -> int:
        """Rename or merge ``old_tag`` into ``new_tag``, returning affected fabric count."""
        old_clean = old_tag.strip()
        new_clean = new_tag.strip()
        if not old_clean or not new_clean:
            return 0
        old_row = self._conn.execute(
            "SELECT id, name FROM tags WHERE name = ? COLLATE NOCASE",
            (old_clean,),
        ).fetchone()
        if old_row is None:
            return 0
        old_id = int(old_row["id"])
        affected_rows = self._conn.execute(
            "SELECT fabric_id FROM fabric_tags WHERE tag_id = ?",
            (old_id,),
        ).fetchall()
        affected_ids = [int(r["fabric_id"]) for r in affected_rows]

        with self._conn:
            target_row = self._conn.execute(
                "SELECT id FROM tags WHERE name = ? COLLATE NOCASE",
                (new_clean,),
            ).fetchone()
            if target_row is None or int(target_row["id"]) == old_id:
                self._conn.execute(
                    "UPDATE tags SET name = ? WHERE id = ?",
                    (new_clean, old_id),
                )
            else:
                target_id = int(target_row["id"])
                for fid in affected_ids:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO fabric_tags (fabric_id, tag_id) VALUES (?, ?)",
                        (fid, target_id),
                    )
                self._conn.execute("DELETE FROM tags WHERE id = ?", (old_id,))

            for fid in affected_ids:
                fab = self.get_fabric(fid)
                if fab is not None:
                    self._sync_fabric_fts_in_tx(fid, fab)
        return len(affected_ids)

    def delete_tag(self, tag_name: str) -> bool:
        """Delete a tag from the library and update FTS for affected fabrics."""
        cleaned = tag_name.strip()
        if not cleaned:
            return False
        row = self._conn.execute(
            "SELECT id FROM tags WHERE name = ? COLLATE NOCASE",
            (cleaned,),
        ).fetchone()
        if row is None:
            return False
        tag_id = int(row["id"])
        affected_ids = [
            int(r["fabric_id"])
            for r in self._conn.execute(
                "SELECT fabric_id FROM fabric_tags WHERE tag_id = ?",
                (tag_id,),
            ).fetchall()
        ]
        with self._conn:
            cursor = self._conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
            for fid in affected_ids:
                fab = self.get_fabric(fid)
                if fab is not None:
                    self._sync_fabric_fts_in_tx(fid, fab)
        return cursor.rowcount > 0

    def list_tag_counts(self) -> list[tuple[str, int]]:
        rows = self._conn.execute(
            """
            SELECT t.name, COUNT(ft.fabric_id) AS cnt
            FROM tags t
            LEFT JOIN fabric_tags ft ON ft.tag_id = t.id
            GROUP BY t.id
            ORDER BY cnt DESC, t.name COLLATE NOCASE ASC
            """
        ).fetchall()
        return [(str(r["name"]), int(r["cnt"])) for r in rows]

    def list_manufacturer_counts(self) -> list[tuple[str, int]]:
        rows = self._conn.execute(
            """
            SELECT manufacturer, COUNT(*) AS cnt
            FROM fabrics
            WHERE manufacturer IS NOT NULL AND TRIM(manufacturer) != ''
            GROUP BY manufacturer
            ORDER BY cnt DESC, manufacturer COLLATE NOCASE ASC
            """
        ).fetchall()
        return [(str(r["manufacturer"]), int(r["cnt"])) for r in rows]

    def list_collection_counts(self) -> list[tuple[str, int]]:
        rows = self._conn.execute(
            """
            SELECT collection, COUNT(*) AS cnt
            FROM fabrics
            WHERE collection IS NOT NULL AND TRIM(collection) != ''
            GROUP BY collection
            ORDER BY cnt DESC, collection COLLATE NOCASE ASC
            """
        ).fetchall()
        return [(str(r["collection"]), int(r["cnt"])) for r in rows]

    def library_fabric_stats(self) -> dict[str, int | float]:
        """Return aggregate counts and stash yardage metrics for the fabric library."""
        row = self._conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN image_path IS NOT NULL AND TRIM(image_path) != ''
                    THEN 1 ELSE 0 END) AS image_swatches,
                SUM(CASE WHEN is_favorite = 1 THEN 1 ELSE 0 END) AS favorites,
                COUNT(DISTINCT NULLIF(TRIM(COALESCE(manufacturer, '')), '')) AS manufacturers,
                COUNT(DISTINCT NULLIF(TRIM(COALESCE(collection, '')), '')) AS collections
            FROM fabrics
            """
        ).fetchone()
        total = int(row["total"]) if row is not None else 0
        image_swatches = int(row["image_swatches"] or 0) if row is not None else 0
        favorites = int(row["favorites"] or 0) if row is not None else 0
        manufacturers = int(row["manufacturers"] or 0) if row is not None else 0
        collections = int(row["collections"] or 0) if row is not None else 0

        tag_row = self._conn.execute("SELECT COUNT(*) AS cnt FROM tags").fetchone()
        tags_count = int(tag_row["cnt"]) if tag_row is not None else 0

        stash_map = self.stash_summary_by_fabric()  # type: ignore[attr-defined]
        return {
            "total": total,
            "image_swatches": image_swatches,
            "solids": max(0, total - image_swatches),
            "favorites": favorites,
            "in_stash": len(stash_map),
            "total_stash_yards": round(sum(stash_map.values()), 3),
            "manufacturers": manufacturers,
            "collections": collections,
            "tags": tags_count,
        }
