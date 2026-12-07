from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from gracie_blue.models import FPPPattern, FPPPiece, FPPSection

FPP_PACK_SCHEMA_VERSION = 1


def _serialize_fpp_pattern(pattern: FPPPattern) -> dict[str, Any]:
    return {
        "name": pattern.name,
        "width_in": pattern.width_in,
        "height_in": pattern.height_in,
        "notes": pattern.notes,
        "assembly_steps": list(pattern.assembly_steps),
        "sections": [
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
            for sec in pattern.sections
        ],
    }


def _deserialize_fpp_pattern(data: dict[str, Any]) -> FPPPattern:
    sections: list[FPPSection] = []
    for raw_sec in data.get("sections", []):
        pieces = [
            FPPPiece(
                piece_number=int(p["piece_number"]),
                points=[(float(pt[0]), float(pt[1])) for pt in p["points"]],
                color_slot=int(p.get("color_slot", 1)),
                fabric_id=p.get("fabric_id"),
                label=str(p.get("label", "")),
            )
            for p in raw_sec.get("pieces", [])
        ]
        sections.append(
            FPPSection(
                id=str(raw_sec["id"]),
                label=str(raw_sec.get("label", "A")),
                x_in=float(raw_sec.get("x_in", 0.0)),
                y_in=float(raw_sec.get("y_in", 0.0)),
                width_in=float(raw_sec.get("width_in", data.get("width_in", 12.0))),
                height_in=float(raw_sec.get("height_in", data.get("height_in", 12.0))),
                rotation_deg=float(raw_sec.get("rotation_deg", 0.0)),
                pieces=pieces,
            )
        )
    return FPPPattern(
        name=str(data["name"]),
        width_in=float(data.get("width_in", 12.0)),
        height_in=float(data.get("height_in", 12.0)),
        notes=str(data.get("notes", "")),
        assembly_steps=[str(s) for s in data.get("assembly_steps", []) if isinstance(s, str)],
        sections=sections,
        is_builtin=False,
    )


def export_fpp_pack(patterns: list[FPPPattern], path: Path | str) -> Path:
    """Export one or more FPPPattern designs to a shareable .graciefpp JSON pack."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format": "gracie-blue-fpp-pack",
        "schema_version": FPP_PACK_SCHEMA_VERSION,
        "patterns": [_serialize_fpp_pattern(p) for p in patterns],
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return out_path


def import_fpp_pack(path: Path | str) -> list[FPPPattern]:
    """Load one or more FPPPattern designs from a .graciefpp or .json file."""
    src_path = Path(path)
    raw = json.loads(src_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("FPP pack JSON root must be an object.")
    if "patterns" in raw and isinstance(raw["patterns"], list):
        return [_deserialize_fpp_pattern(item) for item in raw["patterns"]]
    if "sections" in raw and "name" in raw:
        return [_deserialize_fpp_pattern(raw)]
    raise ValueError("File does not contain valid Gracie Blue FPP pattern data.")
