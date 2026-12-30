from __future__ import annotations

import json
import sqlite3
import uuid

from gracie_blue.models.stash import StashItem, StashTransaction


class LibraryStashMixin:
    """Personal fabric stash items and deduction transactions."""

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
                    try:
                        payload = json.loads(tx.revert_payload_json)
                    except (ValueError, TypeError):
                        payload = {}
                    if not isinstance(payload, dict):
                        payload = {}
                    for created_id in payload.get("created_item_ids", []):
                        try:
                            self._conn.execute(
                                "DELETE FROM stash_items WHERE id = ?",
                                (int(created_id),),
                            )
                        except (ValueError, TypeError):
                            continue
                    for snap in payload.get("restored_items", []):
                        if not isinstance(snap, dict):
                            continue
                        try:
                            snap_id = int(snap["id"])
                            fab_id = int(snap["fabric_id"])
                            cut_kind = str(snap["cut_kind"])
                            width_in = float(snap["width_in"])
                            length_in = float(snap["length_in"])
                            quantity = int(snap["quantity"])
                        except (KeyError, ValueError, TypeError):
                            continue
                        location = str(snap.get("location", ""))
                        prewashed = 1 if snap.get("prewashed") else 0
                        notes = str(snap.get("notes", ""))
                        existing = self._conn.execute(
                            "SELECT id FROM stash_items WHERE id = ?",
                            (snap_id,),
                        ).fetchone()
                        if existing is not None:
                            self._conn.execute(
                                """
                                UPDATE stash_items
                                SET cut_kind = ?, width_in = ?, length_in = ?, quantity = ?,
                                    location = ?, prewashed = ?, notes = ?,
                                    updated_at = datetime('now')
                                WHERE id = ?
                                """,
                                (
                                    cut_kind,
                                    width_in,
                                    length_in,
                                    quantity,
                                    location,
                                    prewashed,
                                    notes,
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
                                    fab_id,
                                    cut_kind,
                                    width_in,
                                    length_in,
                                    quantity,
                                    location,
                                    prewashed,
                                    notes,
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
