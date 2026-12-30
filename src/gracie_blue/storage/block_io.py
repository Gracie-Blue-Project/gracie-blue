from __future__ import annotations

import json
import math
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gracie_blue.geometry.block_builder import polygon_signed_area
from gracie_blue.models import (
    Block,
    Patch,
    Point,
    deserialize_slot_specs,
    serialize_slot_specs,
)
from gracie_blue.storage.project_io import load_project

BLOCK_PACK_SCHEMA_VERSION = 1

_NAMED_SVG_COLORS: dict[str, str] = {
    "black": "#000000",
    "white": "#FFFFFF",
    "red": "#FF0000",
    "green": "#008000",
    "blue": "#0000FF",
    "yellow": "#FFFF00",
    "navy": "#000080",
    "teal": "#008080",
    "gray": "#808080",
    "grey": "#808080",
    "silver": "#C0C0C0",
    "maroon": "#800000",
    "olive": "#808000",
    "purple": "#800080",
    "orange": "#FFA500",
    "gold": "#FFD700",
    "indigo": "#4B0082",
    "ivory": "#FFFFF0",
    "beige": "#F5F5DC",
    "cream": "#FFFDD0",
}

_NUMBER_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_PATH_TOKEN_RE = re.compile(
    r"[MmLlHhVvCcQqZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
)
_TRANSFORM_RE = re.compile(r"([a-zA-Z]+)\s*\(([^)]*)\)")

Matrix2D = tuple[float, float, float, float, float, float]
IDENTITY_MATRIX: Matrix2D = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul_matrix(m1: Matrix2D, m2: Matrix2D) -> Matrix2D:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _apply_matrix(m: Matrix2D, pt: Point) -> Point:
    a, b, c, d, e, f = m
    x, y = pt
    return (a * x + c * y + e, b * x + d * y + f)


def _parse_transform(attr: str | None) -> Matrix2D:
    if not attr:
        return IDENTITY_MATRIX
    mat = IDENTITY_MATRIX
    for fn, raw_args in _TRANSFORM_RE.findall(attr):
        nums = [float(n) for n in _NUMBER_RE.findall(raw_args)]
        fn_lower = fn.lower()
        step = IDENTITY_MATRIX
        if fn_lower == "translate" and nums:
            tx = nums[0]
            ty = nums[1] if len(nums) > 1 else 0.0
            step = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif fn_lower == "scale" and nums:
            sx = nums[0]
            sy = nums[1] if len(nums) > 1 else sx
            step = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif fn_lower == "rotate" and nums:
            rad = math.radians(nums[0])
            cos_a, sin_a = math.cos(rad), math.sin(rad)
            rot: Matrix2D = (cos_a, sin_a, -sin_a, cos_a, 0.0, 0.0)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                step = _mul_matrix(
                    (1.0, 0.0, 0.0, 1.0, cx, cy),
                    _mul_matrix(rot, (1.0, 0.0, 0.0, 1.0, -cx, -cy)),
                )
            else:
                step = rot
        elif fn_lower == "matrix" and len(nums) >= 6:
            step = (nums[0], nums[1], nums[2], nums[3], nums[4], nums[5])
        mat = _mul_matrix(mat, step)
    return mat


def _normalize_svg_fill(elem: ET.Element, inherited_fill: str | None) -> str | None:
    raw = elem.attrib.get("fill")
    style = elem.attrib.get("style", "")
    if style:
        for decl in style.split(";"):
            if ":" in decl:
                prop, val = decl.split(":", 1)
                if prop.strip().lower() == "fill":
                    raw = val.strip()
    if raw is None:
        return inherited_fill
    cleaned = raw.strip().lower()
    if cleaned in ("none", "transparent"):
        return "none"
    if cleaned.startswith("#"):
        if len(cleaned) == 4:
            r, g, b = cleaned[1], cleaned[2], cleaned[3]
            return f"#{r}{r}{g}{g}{b}{b}".upper()
        return cleaned.upper()
    if cleaned.startswith("rgb(") and cleaned.endswith(")"):
        nums = [int(float(v)) for v in _NUMBER_RE.findall(cleaned)]
        if len(nums) >= 3:
            r, g, b = (max(0, min(255, n)) for n in nums[:3])
            return f"#{r:02X}{g:02X}{b:02X}"
    return _NAMED_SVG_COLORS.get(cleaned, cleaned.upper())


def _parse_points_attr(raw: str) -> list[Point]:
    nums = [float(n) for n in _NUMBER_RE.findall(raw)]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]


def _flatten_cubic(p0: Point, p1: Point, p2: Point, p3: Point, steps: int = 8) -> list[Point]:
    pts: list[Point] = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def _flatten_quadratic(p0: Point, p1: Point, p2: Point, steps: int = 8) -> list[Point]:
    pts: list[Point] = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**2) * p0[0] + 2 * mt * t * p1[0] + (t**2) * p2[0]
        y = (mt**2) * p0[1] + 2 * mt * t * p1[1] + (t**2) * p2[1]
        pts.append((x, y))
    return pts


def _parse_svg_path(d_attr: str) -> list[list[Point]]:
    """Parse an SVG path 'd' attribute into one or more polygon vertex lists."""
    tokens = _PATH_TOKEN_RE.findall(d_attr)
    polygons: list[list[Point]] = []
    current: list[Point] = []
    cx, cy = 0.0, 0.0
    start_x, start_y = 0.0, 0.0
    cmd: str | None = None
    idx = 0

    def is_cmd(tok: str) -> bool:
        return len(tok) == 1 and tok.isalpha()

    while idx < len(tokens):
        if is_cmd(tokens[idx]):
            cmd = tokens[idx]
            idx += 1
        elif cmd is None:
            break

        if cmd in ("Z", "z"):
            if len(current) >= 3:
                polygons.append(current)
            current = []
            cx, cy = start_x, start_y
            cmd = None
            continue

        if cmd in ("M", "m"):
            if len(current) >= 3:
                polygons.append(current)
            current = []
            if idx + 1 >= len(tokens):
                break
            x, y = float(tokens[idx]), float(tokens[idx + 1])
            idx += 2
            if cmd == "m":
                cx += x
                cy += y
            else:
                cx, cy = x, y
            start_x, start_y = cx, cy
            current.append((cx, cy))
            # Subsequent coordinate pairs after M/m are treated as implicit L/l
            cmd = "l" if cmd == "m" else "L"
        elif cmd in ("L", "l"):
            if idx + 1 >= len(tokens):
                break
            x, y = float(tokens[idx]), float(tokens[idx + 1])
            idx += 2
            if cmd == "l":
                cx += x
                cy += y
            else:
                cx, cy = x, y
            current.append((cx, cy))
        elif cmd in ("H", "h"):
            x = float(tokens[idx])
            idx += 1
            cx = cx + x if cmd == "h" else x
            current.append((cx, cy))
        elif cmd in ("V", "v"):
            y = float(tokens[idx])
            idx += 1
            cy = cy + y if cmd == "v" else y
            current.append((cx, cy))
        elif cmd in ("C", "c"):
            if idx + 5 >= len(tokens):
                break
            vals = [float(tokens[idx + k]) for k in range(6)]
            idx += 6
            if cmd == "c":
                p1 = (cx + vals[0], cy + vals[1])
                p2 = (cx + vals[2], cy + vals[3])
                p3 = (cx + vals[4], cy + vals[5])
            else:
                p1 = (vals[0], vals[1])
                p2 = (vals[2], vals[3])
                p3 = (vals[4], vals[5])
            current.extend(_flatten_cubic((cx, cy), p1, p2, p3))
            cx, cy = p3
        elif cmd in ("Q", "q"):
            if idx + 3 >= len(tokens):
                break
            vals = [float(tokens[idx + k]) for k in range(4)]
            idx += 4
            if cmd == "q":
                p1 = (cx + vals[0], cy + vals[1])
                p2 = (cx + vals[2], cy + vals[3])
            else:
                p1 = (vals[0], vals[1])
                p2 = (vals[2], vals[3])
            current.extend(_flatten_quadratic((cx, cy), p1, p2))
            cx, cy = p2
        else:
            idx += 1

    if len(current) >= 3:
        polygons.append(current)
    return polygons


def _dedup_consecutive(points: list[Point]) -> list[Point]:
    cleaned: list[Point] = []
    for pt in points:
        if not cleaned or math.hypot(pt[0] - cleaned[-1][0], pt[1] - cleaned[-1][1]) > 1e-6:
            cleaned.append(pt)
    if (
        len(cleaned) > 1
        and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 1e-6
    ):
        cleaned.pop()
    return cleaned


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _extract_svg_shapes(
    svg_text: str,
) -> tuple[ET.Element, list[tuple[list[Point], str | None, str | None]]]:
    """Walk an SVG document and return ``(root, [(points, fill_hex_or_none, elem_id), ...])``."""
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid SVG XML: {exc}") from exc

    if _local_tag(root.tag) != "svg":
        raise ValueError("SVG root element must be <svg>.")

    extracted: list[tuple[list[Point], str | None, str | None]] = []

    def walk(elem: ET.Element, parent_mat: Matrix2D, inherited_fill: str | None) -> None:
        mat = _mul_matrix(parent_mat, _parse_transform(elem.attrib.get("transform")))
        fill = _normalize_svg_fill(elem, inherited_fill)
        tag = _local_tag(elem.tag)
        elem_id = (elem.attrib.get("id") or "").strip() or None

        if tag in ("defs", "clippath", "mask", "symbol", "metadata"):
            return

        if tag in ("polygon", "polyline"):
            pts = _parse_points_attr(elem.attrib.get("points", ""))
            if len(pts) >= 3:
                extracted.append(([_apply_matrix(mat, p) for p in pts], fill, elem_id))
        elif tag == "rect":
            x = float(elem.attrib.get("x", "0"))
            y = float(elem.attrib.get("y", "0"))
            w = float(elem.attrib.get("width", "0"))
            h = float(elem.attrib.get("height", "0"))
            if w > 0 and h > 0:
                rect_pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
                extracted.append(([_apply_matrix(mat, p) for p in rect_pts], fill, elem_id))
        elif tag == "circle":
            cx = float(elem.attrib.get("cx", "0"))
            cy = float(elem.attrib.get("cy", "0"))
            r = float(elem.attrib.get("r", "0"))
            if r > 0:
                steps = 28
                c_pts = [
                    (
                        cx + r * math.cos(2.0 * math.pi * i / steps),
                        cy + r * math.sin(2.0 * math.pi * i / steps),
                    )
                    for i in range(steps)
                ]
                extracted.append(([_apply_matrix(mat, p) for p in c_pts], fill, elem_id))
        elif tag == "ellipse":
            cx = float(elem.attrib.get("cx", "0"))
            cy = float(elem.attrib.get("cy", "0"))
            rx = float(elem.attrib.get("rx", "0"))
            ry = float(elem.attrib.get("ry", "0"))
            if rx > 0 and ry > 0:
                steps = 28
                e_pts = [
                    (
                        cx + rx * math.cos(2.0 * math.pi * i / steps),
                        cy + ry * math.sin(2.0 * math.pi * i / steps),
                    )
                    for i in range(steps)
                ]
                extracted.append(([_apply_matrix(mat, p) for p in e_pts], fill, elem_id))
        elif tag == "path":
            for poly in _parse_svg_path(elem.attrib.get("d", "")):
                if len(poly) >= 3:
                    extracted.append(([_apply_matrix(mat, p) for p in poly], fill, elem_id))

        for child in elem:
            walk(child, mat, fill)

    walk(root, IDENTITY_MATRIX, None)

    valid_shapes: list[tuple[list[Point], str | None, str | None]] = []
    for raw_pts, fill, elem_id in extracted:
        pts = _dedup_consecutive(raw_pts)
        if len(pts) >= 3 and abs(polygon_signed_area(pts)) > 1e-6:
            valid_shapes.append((pts, fill, elem_id))

    filled_shapes = [(pts, fill, eid) for pts, fill, eid in valid_shapes if fill != "none"]
    chosen_shapes = filled_shapes if filled_shapes else valid_shapes
    if not chosen_shapes:
        raise ValueError("No closed polygon shapes found in SVG.")
    return root, chosen_shapes


def import_block_from_svg_text(
    svg_text: str,
    *,
    name: str = "Imported SVG Block",
) -> Block:
    """Parse an SVG document into a normalized [0.0, 1.0] Block with auto-clustered color slots."""
    root, chosen_shapes = _extract_svg_shapes(svg_text)

    # Compute normalization bounds (use viewBox if all shapes fit inside it, else tight bbox)
    xs = [p[0] for pts, _, _ in chosen_shapes for p in pts]
    ys = [p[1] for pts, _, _ in chosen_shapes for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    viewbox_attr = root.attrib.get("viewBox")
    if viewbox_attr:
        vb = [float(n) for n in _NUMBER_RE.findall(viewbox_attr)]
        if len(vb) == 4 and vb[2] > 0 and vb[3] > 0:
            vx, vy, vw, vh = vb
            if (
                min_x >= vx - 1e-3
                and min_y >= vy - 1e-3
                and max_x <= vx + vw + 1e-3
                and max_y <= vy + vh + 1e-3
            ):
                min_x, min_y, max_x, max_y = vx, vy, vx + vw, vy + vh

    width = max_x - min_x
    height = max_y - min_y
    if width <= 1e-9 or height <= 1e-9:
        raise ValueError("SVG shapes have degenerate bounding box.")

    color_to_slot: dict[str, int] = {}
    patches: list[Patch] = []
    for idx, (pts, fill, _eid) in enumerate(chosen_shapes):
        color_key = fill if fill and fill != "none" else "#000000"
        slot = color_to_slot.get(color_key)
        if slot is None:
            slot = len(color_to_slot) + 1
            color_to_slot[color_key] = slot

        norm_pts: list[Point] = [
            (
                max(0.0, min(1.0, (x - min_x) / width)),
                max(0.0, min(1.0, (y - min_y) / height)),
            )
            for x, y in pts
        ]
        # Ensure consistent clockwise orientation in Y-down coordinates
        if polygon_signed_area(norm_pts) < 0:
            norm_pts.reverse()

        patches.append(
            Patch(
                patch_index=idx,
                points=norm_pts,
                color_slot=slot,
                shape_type="polygon",
            )
        )

    return Block(
        name=name.strip() or "Imported SVG Block",
        patches=patches,
        geometry_family="square",
        grid_cols=4,
        grid_rows=4,
        is_builtin=False,
    )


def import_block_from_svg(path: Path | str, *, name: str | None = None) -> Block:
    """Load and import a Block from an SVG file."""
    file_path = Path(path)
    svg_text = file_path.read_text(encoding="utf-8")
    inferred_name = (
        name
        if name and name.strip()
        else file_path.stem.replace("_", " ").replace("-", " ").title()
    )
    return import_block_from_svg_text(svg_text, name=inferred_name)


@dataclass(frozen=True)
class SvgAppliqueShape:
    """Single closed appliqué shape extracted from an SVG preserving aspect ratio & layout."""

    name: str
    local_points: list[Point]  # centered around (0, 0) in inches
    offset_x_in: float  # center offset relative to overall SVG motif center
    offset_y_in: float
    fill_hex: str | None = None


def import_applique_from_svg_text(
    svg_text: str,
    *,
    target_size_in: float = 10.0,
    base_name: str = "SVG Motif",
) -> list[SvgAppliqueShape]:
    """Parse an SVG into aspect-preserving appliqué shapes sized to ``target_size_in``."""
    _root, chosen_shapes = _extract_svg_shapes(svg_text)
    xs = [p[0] for pts, _, _ in chosen_shapes for p in pts]
    ys = [p[1] for pts, _, _ in chosen_shapes for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span = max(max_x - min_x, max_y - min_y)
    if span <= 1e-9:
        raise ValueError("SVG shapes have degenerate bounding box.")

    scale = max(0.5, float(target_size_in)) / span
    motif_cx = (min_x + max_x) * 0.5
    motif_cy = (min_y + max_y) * 0.5

    results: list[SvgAppliqueShape] = []
    for idx, (pts, fill, elem_id) in enumerate(chosen_shapes, start=1):
        scaled = [((x - motif_cx) * scale, (y - motif_cy) * scale) for x, y in pts]
        if polygon_signed_area(scaled) < 0:
            scaled.reverse()
        sxs = [p[0] for p in scaled]
        sys = [p[1] for p in scaled]
        cx = (min(sxs) + max(sxs)) * 0.5
        cy = (min(sys) + max(sys)) * 0.5
        local_pts = [(x - cx, y - cy) for x, y in scaled]
        clean_id = (
            elem_id.replace("_", " ").replace("-", " ").title()
            if elem_id
            else (base_name if len(chosen_shapes) == 1 else f"{base_name} {idx}")
        )
        fill_hex = fill if (fill and fill.startswith("#") and len(fill) == 7) else None
        results.append(
            SvgAppliqueShape(
                name=clean_id,
                local_points=local_pts,
                offset_x_in=cx,
                offset_y_in=cy,
                fill_hex=fill_hex,
            )
        )
    return results


def import_applique_from_svg(
    path: Path | str,
    *,
    target_size_in: float = 10.0,
) -> list[SvgAppliqueShape]:
    """Load an SVG file into aspect-preserving appliqué shapes."""
    file_path = Path(path)
    svg_text = file_path.read_text(encoding="utf-8")
    base = file_path.stem.replace("_", " ").replace("-", " ").title()
    return import_applique_from_svg_text(
        svg_text,
        target_size_in=target_size_in,
        base_name=base,
    )


# ------------------------------------------------------------------
# Native .gracieblock JSON packs & .gracie project block extraction
# ------------------------------------------------------------------


def _block_to_pack_dict(block: Block) -> dict[str, Any]:
    from gracie_blue.storage.fpp_io import _serialize_fpp_pattern

    out_patches: list[dict[str, Any]] = []
    for patch in block.patches:
        pdict: dict[str, Any] = {
            "patch_index": patch.patch_index,
            "shape_type": patch.shape_type,
            "points": [[pt[0], pt[1]] for pt in patch.points],
            "color_slot": patch.color_slot,
        }
        if patch.fpp_section_label:
            pdict["fpp_section_label"] = patch.fpp_section_label
        if patch.fpp_piece_number is not None:
            pdict["fpp_piece_number"] = patch.fpp_piece_number
        if patch.fpp_label:
            pdict["fpp_label"] = patch.fpp_label
        out_patches.append(pdict)

    out: dict[str, Any] = {
        "name": block.name,
        "geometry_family": block.geometry_family,
        "grid_cols": block.grid_cols,
        "grid_rows": block.grid_rows,
        "patches": out_patches,
    }
    if block.suggested_size_in is not None:
        out["suggested_size_in"] = block.suggested_size_in
    if block.min_size_in is not None:
        out["min_size_in"] = block.min_size_in
    if block.suggested_height_in is not None:
        out["suggested_height_in"] = block.suggested_height_in
    if block.min_height_in is not None:
        out["min_height_in"] = block.min_height_in
    if block.fpp_pattern is not None:
        pat_dict = _serialize_fpp_pattern(block.fpp_pattern)
        pat_dict["is_builtin"] = block.fpp_pattern.is_builtin
        pat_dict["source_library_id"] = block.fpp_pattern.source_library_id
        out["fpp_pattern"] = pat_dict
    if block.slot_specs:
        serialized_specs = serialize_slot_specs(block.slot_specs)
        if serialized_specs:
            out["slot_specs"] = serialized_specs
    return out


def _block_from_pack_dict(data: dict[str, Any]) -> Block:
    from gracie_blue.storage.fpp_io import _deserialize_fpp_pattern

    if not isinstance(data, dict):
        raise ValueError("Invalid block pack entry: expected JSON object.")
    try:
        raw_sugg = data.get("suggested_size_in")
        raw_min = data.get("min_size_in")
        raw_sugg_h = data.get("suggested_height_in")
        raw_min_h = data.get("min_height_in")
        raw_fpp = data.get("fpp_pattern")
        fpp_pat = None
        if raw_fpp is not None:
            if not isinstance(raw_fpp, dict):
                raise ValueError("Invalid block 'fpp_pattern': expected JSON object.")
            fpp_pat = _deserialize_fpp_pattern(raw_fpp)
            fpp_pat.is_builtin = bool(raw_fpp.get("is_builtin", False))
            fpp_pat.source_library_id = raw_fpp.get("source_library_id")
        raw_patches = data.get("patches", [])
        if not isinstance(raw_patches, list):
            raise ValueError("Invalid block 'patches': expected list.")
        patches: list[Patch] = []
        for p in raw_patches:
            if not isinstance(p, dict):
                raise ValueError("Invalid patch entry: expected JSON object.")
            raw_num = p.get("fpp_piece_number")
            patches.append(
                Patch(
                    patch_index=int(p["patch_index"]),
                    shape_type=str(p.get("shape_type", "polygon")),
                    points=[(float(pt[0]), float(pt[1])) for pt in p["points"]],
                    color_slot=int(p.get("color_slot", 1)),
                    fpp_section_label=str(p.get("fpp_section_label", "")),
                    fpp_piece_number=int(raw_num) if raw_num is not None else None,
                    fpp_label=str(p.get("fpp_label", "")),
                )
            )
        return Block(
            name=str(data["name"]),
            geometry_family=str(data.get("geometry_family", "square")),
            grid_cols=int(data.get("grid_cols", 4)),
            grid_rows=int(data.get("grid_rows", 4)),
            is_builtin=False,
            suggested_size_in=float(raw_sugg) if raw_sugg is not None else None,
            min_size_in=float(raw_min) if raw_min is not None else None,
            suggested_height_in=float(raw_sugg_h) if raw_sugg_h is not None else None,
            min_height_in=float(raw_min_h) if raw_min_h is not None else None,
            patches=patches,
            fpp_pattern=fpp_pat,
            slot_specs=deserialize_slot_specs(data.get("slot_specs")),
        )
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"Invalid block pack data: {exc}") from exc


def export_blocks_pack(blocks: list[Block], path: Path | str) -> None:
    """Atomically export one or more Blocks into a shareable .gracieblock JSON file."""
    target_path = Path(path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(
            {
                "schema_version": BLOCK_PACK_SCHEMA_VERSION,
                "format": "gracieblock",
                "blocks": [_block_to_pack_dict(block) for block in blocks],
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target_path.parent),
        prefix=f".{target_path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, target_path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def import_blocks_pack(path: Path | str) -> list[Block]:
    """Import one or more Blocks from a .gracieblock / JSON file."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
        parsed = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Invalid block pack JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("Block pack JSON root must be an object.")

    # Convenience: also accept a single block dict directly
    if "blocks" not in parsed and "patches" in parsed and "name" in parsed:
        return [_block_from_pack_dict(parsed)]

    raw_version = parsed.get("schema_version", 1)
    try:
        schema_version = int(raw_version)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid block pack schema_version: {raw_version!r}.") from exc
    if schema_version != BLOCK_PACK_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported block pack schema_version: {schema_version} "
            f"(expected {BLOCK_PACK_SCHEMA_VERSION})."
        )

    raw_blocks = parsed.get("blocks")
    if not isinstance(raw_blocks, list) or not raw_blocks:
        raise ValueError("Block pack contains no blocks.")
    return [_block_from_pack_dict(item) for item in raw_blocks]


def extract_blocks_from_project(path: Path | str) -> list[Block]:
    """Extract all block definitions embedded inside an existing .gracie quilt file."""
    import copy

    doc = load_project(path)
    blocks: list[Block] = []
    for block in doc.blocks.values():
        blocks.append(
            Block(
                name=block.name,
                patches=[copy.deepcopy(p) for p in block.patches],
                geometry_family=block.geometry_family,
                grid_cols=block.grid_cols,
                grid_rows=block.grid_rows,
                is_builtin=False,
                source_library_id=None,
                suggested_size_in=block.suggested_size_in,
                min_size_in=block.min_size_in,
                suggested_height_in=block.suggested_height_in,
                min_height_in=block.min_height_in,
                fpp_pattern=copy.deepcopy(block.fpp_pattern)
                if block.fpp_pattern is not None
                else None,
            )
        )
    return blocks
