from __future__ import annotations

import json
from pathlib import Path

from gracie_blue.models.assets import AppliqueMotif
from gracie_blue.storage.library.motifs import (
    deserialize_motif_piece,
    serialize_motif_piece,
)

MOTIF_PACK_SCHEMA_VERSION = 1
MOTIF_PACK_FORMAT = "gracie-blue-motif-pack"


def export_motif_pack(motifs: list[AppliqueMotif], path: Path | str) -> Path:
    """Export one or more AppliqueMotif templates to a portable .graciemotif JSON file."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format": MOTIF_PACK_FORMAT,
        "version": MOTIF_PACK_SCHEMA_VERSION,
        "motifs": [
            {
                "name": m.name,
                "default_width_in": m.default_width_in,
                "default_height_in": m.default_height_in,
                "symmetry_mode": m.symmetry_mode,
                "tags": list(m.tags),
                "pieces": [serialize_motif_piece(p) for p in m.pieces],
            }
            for m in motifs
        ],
    }
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target


def import_motif_pack(path: Path | str) -> list[AppliqueMotif]:
    """Import AppliqueMotif templates from a portable .graciemotif JSON pack."""
    source = Path(path)
    raw = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Invalid .graciemotif file: expected JSON object.")
    raw_motifs = raw.get("motifs", [])
    if not isinstance(raw_motifs, list):
        raise ValueError("Invalid .graciemotif file: 'motifs' must be a list.")

    loaded: list[AppliqueMotif] = []
    for item in raw_motifs:
        if not isinstance(item, dict):
            continue
        pieces = [deserialize_motif_piece(p) for p in item.get("pieces", [])]
        loaded.append(
            AppliqueMotif(
                name=str(item.get("name", "Imported Motif")),
                pieces=pieces,
                default_width_in=float(item.get("default_width_in", 8.0)),
                default_height_in=float(item.get("default_height_in", 8.0)),
                symmetry_mode=str(item.get("symmetry_mode", "none")),
                tags=[str(t) for t in item.get("tags", [])],
                is_builtin=False,
            )
        )
    return loaded
