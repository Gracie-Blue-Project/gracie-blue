from __future__ import annotations

import json
import sqlite3

from gracie_blue.models.assets import (
    ColorPalette,
    ColorPaletteEntry,
    Fabric,
    make_sketch_fabric,
)


class LibraryPalettesMixin:
    """Reusable ColorPalette CRUD and fabric resolution for LibraryRepository."""

    # ------------------------------------------------------------------
    # Color Palettes CRUD (Library Schema v5)
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_palette(
        row: sqlite3.Row,
        entry_rows: list[sqlite3.Row],
    ) -> ColorPalette:
        raw_tags = row["tags_json"] or "[]"
        try:
            parsed_tags = json.loads(raw_tags)
            tags = [str(t) for t in parsed_tags] if isinstance(parsed_tags, list) else []
        except (ValueError, TypeError):
            tags = []
        entries = [
            ColorPaletteEntry(
                fabric_library_id=(
                    int(er["fabric_library_id"])
                    if er["fabric_library_id"] is not None
                    else None
                ),
                color_hex=str(er["color_hex"] or "#CCCCCC"),
                name=str(er["entry_name"] or ""),
                role=str(er["role"] or ""),
            )
            for er in entry_rows
        ]
        return ColorPalette(
            source_library_id=int(row["id"]),
            name=str(row["name"]),
            entries=entries,
            source=str(row["source"] or "custom"),
            notes=str(row["notes"] or ""),
            tags=tags,
            is_builtin=bool(row["is_builtin"]),
            created_at=row["created_at"],
        )

    def _next_unique_palette_name(self, desired: str) -> str:
        base = desired.strip() or "Color Palette"
        if self.get_color_palette_by_name(base) is None:
            return base
        idx = 2
        while self.get_color_palette_by_name(f"{base} ({idx})") is not None:
            idx += 1
        return f"{base} ({idx})"

    def add_color_palette(
        self,
        palette: ColorPalette,
        *,
        unique_name: bool = False,
    ) -> ColorPalette:
        name = (
            self._next_unique_palette_name(palette.name)
            if unique_name
            else palette.name.strip()
        )
        tags_json = json.dumps(list(palette.tags))
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO color_palettes (name, source, notes, tags_json, is_builtin)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    name,
                    palette.source,
                    palette.notes,
                    tags_json,
                    1 if palette.is_builtin else 0,
                ),
            )
            pal_id = int(cur.lastrowid)
            for idx, entry in enumerate(palette.entries):
                self._conn.execute(
                    """
                    INSERT INTO color_palette_entries (
                        palette_id, position, fabric_library_id, color_hex, entry_name, role
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pal_id,
                        idx,
                        entry.fabric_library_id,
                        entry.color_hex,
                        entry.name,
                        entry.role,
                    ),
                )
        loaded = self.get_color_palette(pal_id)
        assert loaded is not None
        return loaded

    def get_color_palette(self, palette_id: int) -> ColorPalette | None:
        row = self._conn.execute(
            "SELECT * FROM color_palettes WHERE id = ?",
            (int(palette_id),),
        ).fetchone()
        if row is None:
            return None
        entry_rows = self._conn.execute(
            """
            SELECT * FROM color_palette_entries
            WHERE palette_id = ?
            ORDER BY position ASC, id ASC
            """,
            (int(palette_id),),
        ).fetchall()
        return self._row_to_palette(row, entry_rows)

    def get_color_palette_by_name(self, name: str) -> ColorPalette | None:
        row = self._conn.execute(
            "SELECT * FROM color_palettes WHERE LOWER(name) = LOWER(?)",
            (name.strip(),),
        ).fetchone()
        if row is None:
            return None
        return self.get_color_palette(int(row["id"]))

    def list_color_palettes(
        self,
        *,
        search: str = "",
        source: str | None = None,
    ) -> list[ColorPalette]:
        clauses: list[str] = []
        params: list[object] = []
        if source and source != "all":
            clauses.append("source = ?")
            params.append(source)
        q = search.strip().lower()
        if q:
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{escaped}%"
            clauses.append(
                "(LOWER(name) LIKE ? ESCAPE '\\' OR LOWER(notes) LIKE ? ESCAPE '\\' "
                "OR LOWER(tags_json) LIKE ? ESCAPE '\\')"
            )
            params.extend((like, like, like))
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"""
            SELECT * FROM color_palettes
            {where_sql}
            ORDER BY is_builtin ASC, LOWER(name) ASC, id ASC
            """,
            params,
        ).fetchall()
        if not rows:
            return []
        pal_ids = [int(r["id"]) for r in rows]
        by_pid: dict[int, list[sqlite3.Row]] = {pid: [] for pid in pal_ids}
        for start in range(0, len(pal_ids), 500):
            chunk = pal_ids[start : start + 500]
            placeholders = ",".join("?" for _ in chunk)
            all_entries = self._conn.execute(
                f"""
                SELECT * FROM color_palette_entries
                WHERE palette_id IN ({placeholders})
                ORDER BY palette_id ASC, position ASC, id ASC
                """,
                chunk,
            ).fetchall()
            for er in all_entries:
                by_pid[int(er["palette_id"])].append(er)
        return [self._row_to_palette(r, by_pid[int(r["id"])]) for r in rows]

    def update_color_palette(self, palette: ColorPalette) -> ColorPalette:
        if palette.source_library_id is None:
            raise ValueError("Cannot update ColorPalette without source_library_id.")
        pal_id = int(palette.source_library_id)
        tags_json = json.dumps(list(palette.tags))
        with self._conn:
            cur = self._conn.execute(
                """
                UPDATE color_palettes
                SET name = ?, source = ?, notes = ?, tags_json = ?, is_builtin = ?
                WHERE id = ?
                """,
                (
                    palette.name.strip(),
                    palette.source,
                    palette.notes,
                    tags_json,
                    1 if palette.is_builtin else 0,
                    pal_id,
                ),
            )
            if cur.rowcount == 0:
                raise KeyError(f"ColorPalette {pal_id} not found.")
            self._conn.execute(
                "DELETE FROM color_palette_entries WHERE palette_id = ?",
                (pal_id,),
            )
            for idx, entry in enumerate(palette.entries):
                self._conn.execute(
                    """
                    INSERT INTO color_palette_entries (
                        palette_id, position, fabric_library_id, color_hex, entry_name, role
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pal_id,
                        idx,
                        entry.fabric_library_id,
                        entry.color_hex,
                        entry.name,
                        entry.role,
                    ),
                )
        loaded = self.get_color_palette(pal_id)
        if loaded is None:
            raise KeyError(f"ColorPalette {pal_id} not found.")
        return loaded

    def duplicate_color_palette(
        self,
        palette_id: int,
        new_name: str | None = None,
    ) -> ColorPalette:
        src = self.get_color_palette(palette_id)
        if src is None:
            raise KeyError(f"ColorPalette {palette_id} not found.")
        clone = ColorPalette(
            name=new_name.strip() if new_name and new_name.strip() else f"{src.name} Copy",
            entries=[
                ColorPaletteEntry(
                    fabric_library_id=e.fabric_library_id,
                    color_hex=e.color_hex,
                    name=e.name,
                    role=e.role,
                )
                for e in src.entries
            ],
            source="custom" if src.is_builtin else src.source,
            notes=src.notes,
            tags=list(src.tags),
            is_builtin=False,
        )
        return self.add_color_palette(clone, unique_name=True)

    def delete_color_palette(self, palette_id: int) -> bool:
        with self._conn:
            cur = self._conn.execute(
                "DELETE FROM color_palettes WHERE id = ?",
                (int(palette_id),),
            )
        return cur.rowcount > 0

    def resolve_palette_fabrics(self, palette: ColorPalette) -> list[Fabric]:
        """Resolve palette entries into Fabric objects (falling back to Sketch colors)."""
        fabrics: list[Fabric] = []
        for entry in palette.entries:
            resolved: Fabric | None = None
            if entry.fabric_library_id is not None:
                resolved = self.get_fabric(entry.fabric_library_id)  # type: ignore[attr-defined]
            if resolved is not None:
                fabrics.append(resolved)
            else:
                fabrics.append(make_sketch_fabric(entry.color_hex, entry.name or None))
        return fabrics
