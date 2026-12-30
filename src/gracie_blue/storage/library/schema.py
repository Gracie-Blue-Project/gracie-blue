from __future__ import annotations

from pathlib import Path

CURRENT_LIBRARY_SCHEMA_VERSION = 7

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
    slot_specs_json     TEXT NOT NULL DEFAULT '{}',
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
