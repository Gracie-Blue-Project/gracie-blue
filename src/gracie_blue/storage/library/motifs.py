from __future__ import annotations

import json
import sqlite3

from gracie_blue.models.assets import (
    AppliqueMotif,
    BezierAnchor,
    MotifPiece,
    deserialize_slot_specs,
    serialize_slot_specs,
)


def serialize_motif_piece(piece: MotifPiece) -> dict[str, object]:
    """Serialize one MotifPiece into a JSON-compatible dictionary."""
    return {
        "id": piece.id,
        "name": piece.name,
        "anchors": [
            {
                "x": a.x,
                "y": a.y,
                "in_dx": a.in_dx,
                "in_dy": a.in_dy,
                "out_dx": a.out_dx,
                "out_dy": a.out_dy,
                "smooth": a.smooth,
            }
            for a in piece.anchors
        ],
        "points": [[pt[0], pt[1]] for pt in piece.points],
        "holes": [[[pt[0], pt[1]] for pt in ring] for ring in piece.holes],
        "color_slot": piece.color_slot,
        "group_id": piece.group_id,
        "z_order": piece.z_order,
    }


def deserialize_motif_piece(raw: dict[str, object]) -> MotifPiece:
    """Deserialize a MotifPiece from a JSON dictionary."""
    anchors = [
        BezierAnchor(
            x=float(a["x"]),  # type: ignore[arg-type]
            y=float(a["y"]),  # type: ignore[arg-type]
            in_dx=float(a.get("in_dx", 0.0)),  # type: ignore[arg-type]
            in_dy=float(a.get("in_dy", 0.0)),  # type: ignore[arg-type]
            out_dx=float(a.get("out_dx", 0.0)),  # type: ignore[arg-type]
            out_dy=float(a.get("out_dy", 0.0)),  # type: ignore[arg-type]
            smooth=bool(a.get("smooth", True)),
        )
        for a in raw.get("anchors", [])  # type: ignore[attr-defined]
    ]
    points = [
        (float(pt[0]), float(pt[1]))
        for pt in raw.get("points", [])  # type: ignore[attr-defined]
    ]
    holes = [
        [(float(pt[0]), float(pt[1])) for pt in ring]
        for ring in raw.get("holes", [])  # type: ignore[attr-defined]
    ]
    return MotifPiece(
        id=str(raw["id"]),
        name=str(raw.get("name", "Piece")),
        anchors=anchors,
        points=points,
        holes=holes,
        color_slot=int(raw.get("color_slot", 1)),  # type: ignore[call-overload]
        group_id=str(raw["group_id"]) if raw.get("group_id") is not None else None,
        z_order=int(raw.get("z_order", 0)),  # type: ignore[call-overload]
    )


class LibraryMotifsMixin:
    """SQLite CRUD mixin for reusable AppliqueMotif records."""

    @staticmethod
    def _row_to_motif(row: sqlite3.Row) -> AppliqueMotif:
        raw_tags = row["tags_json"] or "[]"
        raw_pieces = row["pieces_json"] or "[]"
        try:
            parsed_tags = json.loads(raw_tags)
            tags = [str(t) for t in parsed_tags] if isinstance(parsed_tags, list) else []
        except (ValueError, TypeError):
            tags = []
        try:
            parsed_pieces = json.loads(raw_pieces)
            pieces = (
                [
                    deserialize_motif_piece(item)
                    for item in parsed_pieces
                    if isinstance(item, dict)
                ]
                if isinstance(parsed_pieces, list)
                else []
            )
        except (ValueError, TypeError, KeyError, AttributeError, IndexError):
            pieces = []
        keys = row.keys()
        raw_specs = row["slot_specs_json"] if "slot_specs_json" in keys else "{}"
        try:
            slot_specs = deserialize_slot_specs(json.loads(str(raw_specs or "{}")))
        except (json.JSONDecodeError, TypeError, ValueError):
            slot_specs = {}
        return AppliqueMotif(
            source_library_id=int(row["id"]),
            name=str(row["name"]),
            pieces=pieces,
            default_width_in=float(row["default_width_in"]),
            default_height_in=float(row["default_height_in"]),
            symmetry_mode=str(row["symmetry_mode"] or "none"),
            tags=tags,
            is_builtin=bool(row["is_builtin"]),
            created_at=row["created_at"],
            slot_specs=slot_specs,
        )

    def _next_unique_motif_name(self, desired: str) -> str:
        base = desired.strip() or "Appliqué Motif"
        if self.get_motif_by_name(base) is None:
            return base
        idx = 2
        while self.get_motif_by_name(f"{base} ({idx})") is not None:
            idx += 1
        return f"{base} ({idx})"

    def add_motif(
        self,
        motif: AppliqueMotif,
        *,
        rename_if_exists: bool = False,
    ) -> AppliqueMotif:
        """Insert a new AppliqueMotif into SQLite and return the hydrated record."""
        name = (
            self._next_unique_motif_name(motif.name)
            if rename_if_exists
            else motif.name.strip()
        )
        pieces_json = json.dumps([serialize_motif_piece(p) for p in motif.pieces])
        tags_json = json.dumps(list(motif.tags))
        slot_specs_json = json.dumps(serialize_slot_specs(motif.slot_specs))
        with self._conn:  # type: ignore[attr-defined]
            cur = self._conn.execute(  # type: ignore[attr-defined]
                """
                INSERT INTO applique_motifs (
                    name, default_width_in, default_height_in, symmetry_mode,
                    tags_json, pieces_json, is_builtin, slot_specs_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    motif.default_width_in,
                    motif.default_height_in,
                    motif.symmetry_mode,
                    tags_json,
                    pieces_json,
                    1 if motif.is_builtin else 0,
                    slot_specs_json,
                ),
            )
            motif_id = int(cur.lastrowid)
        loaded = self.get_motif(motif_id)
        if loaded is None:
            raise RuntimeError("Failed to load inserted appliqué motif.")
        return loaded

    def update_motif(self, motif_id: int, motif: AppliqueMotif) -> AppliqueMotif:
        """Update an existing AppliqueMotif row in place."""
        pieces_json = json.dumps([serialize_motif_piece(p) for p in motif.pieces])
        tags_json = json.dumps(list(motif.tags))
        slot_specs_json = json.dumps(serialize_slot_specs(motif.slot_specs))
        with self._conn:  # type: ignore[attr-defined]
            self._conn.execute(  # type: ignore[attr-defined]
                """
                UPDATE applique_motifs
                SET name = ?, default_width_in = ?, default_height_in = ?,
                    symmetry_mode = ?, tags_json = ?, pieces_json = ?, is_builtin = ?,
                    slot_specs_json = ?
                WHERE id = ?
                """,
                (
                    motif.name.strip(),
                    motif.default_width_in,
                    motif.default_height_in,
                    motif.symmetry_mode,
                    tags_json,
                    pieces_json,
                    1 if motif.is_builtin else 0,
                    slot_specs_json,
                    motif_id,
                ),
            )
        loaded = self.get_motif(motif_id)
        if loaded is None:
            raise KeyError(f"Appliqué motif id {motif_id} not found.")
        return loaded

    def get_motif(self, motif_id: int) -> AppliqueMotif | None:
        """Return an AppliqueMotif by primary key ID, or None."""
        row = self._conn.execute(  # type: ignore[attr-defined]
            "SELECT * FROM applique_motifs WHERE id = ?",
            (motif_id,),
        ).fetchone()
        return self._row_to_motif(row) if row is not None else None

    def get_motif_by_name(self, name: str) -> AppliqueMotif | None:
        """Return an AppliqueMotif matching name (case-insensitive), or None."""
        row = self._conn.execute(  # type: ignore[attr-defined]
            "SELECT * FROM applique_motifs WHERE name = ? COLLATE NOCASE",
            (name.strip(),),
        ).fetchone()
        return self._row_to_motif(row) if row is not None else None

    def list_motifs(self) -> list[AppliqueMotif]:
        """List all AppliqueMotif templates ordered built-in first then alphabetically."""
        rows = self._conn.execute(  # type: ignore[attr-defined]
            "SELECT * FROM applique_motifs ORDER BY is_builtin DESC, name COLLATE NOCASE ASC"
        ).fetchall()
        return [self._row_to_motif(r) for r in rows]

    def delete_motif(self, motif_id: int) -> bool:
        """Delete an AppliqueMotif by ID."""
        with self._conn:  # type: ignore[attr-defined]
            cur = self._conn.execute(  # type: ignore[attr-defined]
                "DELETE FROM applique_motifs WHERE id = ?",
                (motif_id,),
            )
            return cur.rowcount > 0
