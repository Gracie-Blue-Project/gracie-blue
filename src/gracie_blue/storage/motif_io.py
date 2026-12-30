from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from gracie_blue.models.assets import (
    AppliqueMotif,
    deserialize_slot_specs,
    serialize_slot_specs,
)
from gracie_blue.storage.library.motifs import (
    deserialize_motif_piece,
    serialize_motif_piece,
)

MOTIF_PACK_SCHEMA_VERSION = 1
MOTIF_PACK_FORMAT = "gracie-blue-motif-pack"


def export_motif_pack(motifs: list[AppliqueMotif], path: Path | str) -> Path:
    """Atomically export one or more AppliqueMotif templates to a .graciemotif JSON file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(
            {
                "format": MOTIF_PACK_FORMAT,
                "schema_version": MOTIF_PACK_SCHEMA_VERSION,
                "version": MOTIF_PACK_SCHEMA_VERSION,
                "motifs": [
                    {
                        "name": m.name,
                        "default_width_in": m.default_width_in,
                        "default_height_in": m.default_height_in,
                        "symmetry_mode": m.symmetry_mode,
                        "tags": list(m.tags),
                        "pieces": [serialize_motif_piece(p) for p in m.pieces],
                        **(
                            {"slot_specs": serialize_slot_specs(m.slot_specs)}
                            if m.slot_specs and serialize_slot_specs(m.slot_specs)
                            else {}
                        ),
                    }
                    for m in motifs
                ],
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent),
        prefix=f".{target.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, target)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return target


def import_motif_pack(path: Path | str) -> list[AppliqueMotif]:
    """Import AppliqueMotif templates from a portable .graciemotif JSON pack."""
    source = Path(path)
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Invalid .graciemotif JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("Invalid .graciemotif file: expected JSON object.")

    raw_version = raw.get("schema_version", raw.get("version", 1))
    try:
        version = int(raw_version)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid .graciemotif version: {raw_version!r}.") from exc
    if version != MOTIF_PACK_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported .graciemotif version: {version} "
            f"(expected {MOTIF_PACK_SCHEMA_VERSION})."
        )

    raw_motifs = raw.get("motifs")
    if not isinstance(raw_motifs, list) or not raw_motifs:
        raise ValueError("Invalid .graciemotif file: 'motifs' must be a non-empty list.")

    loaded: list[AppliqueMotif] = []
    try:
        for item in raw_motifs:
            if not isinstance(item, dict):
                raise ValueError("Invalid .graciemotif entry: expected JSON object.")
            raw_pieces = item.get("pieces", [])
            if not isinstance(raw_pieces, list):
                raise ValueError("Invalid .graciemotif entry: 'pieces' must be a list.")
            pieces = [deserialize_motif_piece(p) for p in raw_pieces]
            raw_tags = item.get("tags", [])
            if not isinstance(raw_tags, list):
                raise ValueError("Invalid .graciemotif entry: 'tags' must be a list.")
            loaded.append(
                AppliqueMotif(
                    name=str(item.get("name", "Imported Motif")),
                    pieces=pieces,
                    default_width_in=float(item.get("default_width_in", 8.0)),
                    default_height_in=float(item.get("default_height_in", 8.0)),
                    symmetry_mode=str(item.get("symmetry_mode", "none")),
                    tags=[str(t) for t in raw_tags],
                    is_builtin=False,
                    slot_specs=deserialize_slot_specs(item.get("slot_specs")),
                )
            )
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Invalid .graciemotif data: {exc}") from exc
    return loaded
