from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from gracie_blue.models import (
    FPPPattern,
    FPPPiece,
    FPPSection,
    deserialize_slot_specs,
    serialize_slot_specs,
)
from gracie_blue.models.layers import FussyCutTransform

FPP_PACK_SCHEMA_VERSION = 1


def _serialize_fussy_cut(fc: FussyCutTransform) -> dict[str, Any]:
    return {
        "offset_x_in": fc.offset_x_in,
        "offset_y_in": fc.offset_y_in,
        "rotation_deg": fc.rotation_deg,
        "scale": fc.scale,
        "flip_h": fc.flip_h,
    }


def _deserialize_fussy_cut(data: Any) -> FussyCutTransform | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("Invalid fussy_cut metadata: expected an object.")
    return FussyCutTransform(
        offset_x_in=float(data.get("offset_x_in", 0.0)),
        offset_y_in=float(data.get("offset_y_in", 0.0)),
        rotation_deg=float(data.get("rotation_deg", 0.0)),
        scale=float(data.get("scale", 1.0)),
        flip_h=bool(data.get("flip_h", False)),
    )


def _serialize_fpp_pattern(pattern: FPPPattern) -> dict[str, Any]:
    out: dict[str, Any] = {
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
                        **(
                            {"fussy_cut": _serialize_fussy_cut(p.fussy_cut)}
                            if p.fussy_cut is not None
                            else {}
                        ),
                    }
                    for p in sec.pieces
                ],
            }
            for sec in pattern.sections
        ],
    }
    if pattern.slot_specs:
        serialized_specs = serialize_slot_specs(pattern.slot_specs)
        if serialized_specs:
            out["slot_specs"] = serialized_specs
    return out


def _deserialize_fpp_pattern(data: dict[str, Any]) -> FPPPattern:
    if not isinstance(data, dict):
        raise ValueError("Invalid FPP pattern data: expected an object.")
    try:
        raw_sections = data.get("sections", [])
        if not isinstance(raw_sections, list):
            raise ValueError("Invalid FPP pattern: 'sections' must be a list.")
        sections: list[FPPSection] = []
        for raw_sec in raw_sections:
            if not isinstance(raw_sec, dict):
                raise ValueError("Invalid FPP section: expected an object.")
            raw_pieces = raw_sec.get("pieces", [])
            if not isinstance(raw_pieces, list):
                raise ValueError("Invalid FPP section: 'pieces' must be a list.")
            pieces = [
                FPPPiece(
                    piece_number=int(p["piece_number"]),
                    points=[(float(pt[0]), float(pt[1])) for pt in p["points"]],
                    color_slot=int(p.get("color_slot", 1)),
                    fabric_id=p.get("fabric_id"),
                    label=str(p.get("label", "")),
                    fussy_cut=_deserialize_fussy_cut(p.get("fussy_cut")),
                )
                for p in raw_pieces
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
        raw_steps = data.get("assembly_steps", [])
        steps = (
            [str(s) for s in raw_steps if isinstance(s, str)]
            if isinstance(raw_steps, list)
            else []
        )
        return FPPPattern(
            name=str(data["name"]),
            width_in=float(data.get("width_in", 12.0)),
            height_in=float(data.get("height_in", 12.0)),
            notes=str(data.get("notes", "")),
            assembly_steps=steps,
            sections=sections,
            is_builtin=False,
            slot_specs=deserialize_slot_specs(data.get("slot_specs")),
        )
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Invalid FPP pattern data: {exc}") from exc


def export_fpp_pack(patterns: list[FPPPattern], path: Path | str) -> Path:
    """Atomically export one or more FPPPattern designs to a shareable .graciefpp JSON pack."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(
            {
                "format": "gracie-blue-fpp-pack",
                "schema_version": FPP_PACK_SCHEMA_VERSION,
                "patterns": [_serialize_fpp_pattern(p) for p in patterns],
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    fd, tmp_name = tempfile.mkstemp(
        dir=str(out_path.parent),
        prefix=f".{out_path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, out_path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return out_path


def import_fpp_pack(path: Path | str) -> list[FPPPattern]:
    """Load one or more FPPPattern designs from a .graciefpp or .json file."""
    src_path = Path(path)
    try:
        raw = json.loads(src_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Invalid FPP pack JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("FPP pack JSON root must be an object.")
    if "patterns" in raw:
        raw_version = raw.get("schema_version", 1)
        try:
            schema_version = int(raw_version)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid FPP pack schema_version: {raw_version!r}.") from exc
        if schema_version != FPP_PACK_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported FPP pack schema_version: {schema_version} "
                f"(expected {FPP_PACK_SCHEMA_VERSION})."
            )
        raw_patterns = raw["patterns"]
        if not isinstance(raw_patterns, list) or not raw_patterns:
            raise ValueError("FPP pack contains no patterns.")
        return [_deserialize_fpp_pattern(item) for item in raw_patterns]
    if "sections" in raw and "name" in raw:
        return [_deserialize_fpp_pattern(raw)]
    raise ValueError("File does not contain valid Gracie Blue FPP pattern data.")
