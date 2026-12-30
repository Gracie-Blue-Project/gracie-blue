from __future__ import annotations

import json
import sqlite3

from gracie_blue.models.assets import (
    Block,
    Patch,
    deserialize_slot_specs,
    serialize_slot_specs,
)


class LibraryBlocksMixin:
    """Block and patch CRUD."""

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
        patches: list[Patch] = []
        for row in rows:
            try:
                raw_pts = json.loads(row["points_json"])
                if not isinstance(raw_pts, list):
                    continue
                pts = [(float(pt[0]), float(pt[1])) for pt in raw_pts]
                patches.append(
                    Patch(
                        patch_index=int(row["patch_index"]),
                        shape_type=row["shape_type"],
                        points=pts,
                        color_slot=int(row["color_slot"]),
                    )
                )
            except (ValueError, TypeError, KeyError, IndexError):
                continue
        return patches

    def _row_to_block(self, row: sqlite3.Row) -> Block:
        block_id = int(row["id"])
        keys = row.keys()
        sugg = row["suggested_size_in"] if "suggested_size_in" in keys else None
        min_s = row["min_size_in"] if "min_size_in" in keys else None
        sugg_h = row["suggested_height_in"] if "suggested_height_in" in keys else None
        min_h = row["min_height_in"] if "min_height_in" in keys else None
        raw_specs = row["slot_specs_json"] if "slot_specs_json" in keys else "{}"
        try:
            slot_specs = deserialize_slot_specs(json.loads(str(raw_specs or "{}")))
        except (json.JSONDecodeError, TypeError, ValueError):
            slot_specs = {}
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
            slot_specs=slot_specs,
        )

    def add_block(self, block: Block) -> Block:
        slot_specs_json = json.dumps(serialize_slot_specs(block.slot_specs))
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO blocks (
                    name, geometry_family, grid_cols, grid_rows, is_builtin,
                    suggested_size_in, min_size_in, suggested_height_in, min_height_in,
                    slot_specs_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    slot_specs_json,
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
        slot_specs_json = json.dumps(serialize_slot_specs(block.slot_specs))
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE blocks
                SET name = ?, geometry_family = ?, grid_cols = ?, grid_rows = ?, is_builtin = ?,
                    suggested_size_in = ?, min_size_in = ?,
                    suggested_height_in = ?, min_height_in = ?, slot_specs_json = ?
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
                    slot_specs_json,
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
