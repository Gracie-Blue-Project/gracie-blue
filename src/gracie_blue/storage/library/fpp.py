from __future__ import annotations

import json
import sqlite3

from gracie_blue.models.assets import deserialize_slot_specs, serialize_slot_specs
from gracie_blue.models.layers import FPPPattern, FPPPiece, FPPSection


class LibraryFPPMixin:
    """Reusable FPPPattern CRUD and section serialization."""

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
        try:
            raw_list = json.loads(raw_json)
        except (ValueError, TypeError):
            return []
        if not isinstance(raw_list, list):
            return []
        sections: list[FPPSection] = []
        for s in raw_list:
            if not isinstance(s, dict):
                continue
            try:
                raw_pieces = s.get("pieces", [])
                if not isinstance(raw_pieces, list):
                    raw_pieces = []
                pieces: list[FPPPiece] = []
                for p in raw_pieces:
                    if not isinstance(p, dict):
                        continue
                    try:
                        pieces.append(
                            FPPPiece(
                                piece_number=int(p["piece_number"]),
                                points=[(float(pt[0]), float(pt[1])) for pt in p["points"]],
                                color_slot=int(p.get("color_slot", 1)),
                                fabric_id=p.get("fabric_id"),
                                label=str(p.get("label", "")),
                            )
                        )
                    except (ValueError, TypeError, KeyError, IndexError):
                        continue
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
            except (ValueError, TypeError, KeyError, IndexError):
                continue
        return sections

    @classmethod
    def _row_to_fpp_pattern(cls, row: sqlite3.Row) -> FPPPattern:
        keys = row.keys()
        raw_specs = row["slot_specs_json"] if "slot_specs_json" in keys else "{}"
        try:
            slot_specs = deserialize_slot_specs(json.loads(str(raw_specs or "{}")))
        except (json.JSONDecodeError, TypeError, ValueError):
            slot_specs = {}
        return FPPPattern(
            source_library_id=int(row["id"]),
            name=str(row["name"]),
            width_in=float(row["width_in"]),
            height_in=float(row["height_in"]),
            sections=cls._deserialize_fpp_sections(row["sections_json"]),
            notes=str(row["notes"] or ""),
            is_builtin=bool(row["is_builtin"]),
            created_at=row["created_at"],
            slot_specs=slot_specs,
        )

    def add_fpp_pattern(self, pattern: FPPPattern) -> FPPPattern:
        sections_json = self._serialize_fpp_sections(pattern.sections)
        slot_specs_json = json.dumps(serialize_slot_specs(pattern.slot_specs))
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO fpp_patterns (
                    name, width_in, height_in, sections_json, notes, is_builtin, slot_specs_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pattern.name.strip(),
                    pattern.width_in,
                    pattern.height_in,
                    sections_json,
                    pattern.notes,
                    1 if pattern.is_builtin else 0,
                    slot_specs_json,
                ),
            )
            new_id = cur.lastrowid
        assert new_id is not None
        loaded = self.get_fpp_pattern(int(new_id))
        assert loaded is not None
        return loaded

    def update_fpp_pattern(self, pattern_id: int, pattern: FPPPattern) -> FPPPattern:
        sections_json = self._serialize_fpp_sections(pattern.sections)
        slot_specs_json = json.dumps(serialize_slot_specs(pattern.slot_specs))
        with self._conn:
            self._conn.execute(
                """
                UPDATE fpp_patterns
                SET name = ?, width_in = ?, height_in = ?, sections_json = ?, notes = ?,
                    slot_specs_json = ?
                WHERE id = ?
                """,
                (
                    pattern.name.strip(),
                    pattern.width_in,
                    pattern.height_in,
                    sections_json,
                    pattern.notes,
                    slot_specs_json,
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
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{escaped}%"
            rows = self._conn.execute(
                """
                SELECT * FROM fpp_patterns
                WHERE name LIKE ? ESCAPE '\\' OR notes LIKE ? ESCAPE '\\'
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
