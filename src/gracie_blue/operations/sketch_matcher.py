"""1-Click Sketch-Color → Real Fabric / Stash / Solid Card matcher & shopping list."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass

from gracie_blue.models import Fabric, QuiltDocument, is_sketch_fabric
from gracie_blue.operations.recolor import swap_fabric_in_document
from gracie_blue.operations.yardage import estimate_yardage
from gracie_blue.storage.solid_color_cards import (
    SolidCardSwatch,
    builtin_solid_color_cards,
    rank_closest_fabrics_oklab,
)


@dataclass(frozen=True)
class SketchColorMatchRow:
    """One used Sketch Color paired with its required yardage and top OKLab matches."""

    fabric_key: str
    sketch_fabric: Fabric
    required_yards: float
    piece_count: int
    candidates: list[tuple[Fabric, float]]


def build_sketch_match_plan(
    doc: QuiltDocument,
    *,
    library_fabrics: Sequence[Fabric] = (),
    stash_yards_by_lib_id: dict[int, float] | None = None,
    include_library: bool = True,
    include_stash: bool = True,
    include_solid_cards: bool = True,
    custom_solid_cards: Sequence[SolidCardSwatch] = (),
    require_sufficient_stash: bool = False,
    waste_factor: float = 1.15,
    top_k: int = 8,
) -> list[SketchColorMatchRow]:
    """Find every used Sketch Color in ``doc`` and rank real fabric candidates via OKLab."""
    report = estimate_yardage(doc, waste_factor=waste_factor, include_hidden=True)
    yard_by_key = {e.fabric_id: (e.recommended_yards, e.piece_count) for e in report.entries}

    # Build base candidate pool
    pool: list[Fabric] = []
    seen_keys: set[tuple[str, str]] = set()
    stash_map = stash_yards_by_lib_id or {}

    for fab in library_fabrics:
        if is_sketch_fabric(fab):
            continue
        is_in_stash = fab.source_library_id is not None and fab.source_library_id in stash_map
        if is_in_stash and not include_stash and not include_library:
            continue
        if not is_in_stash and not include_library:
            continue
        k = (fab.name.lower(), fab.color_hex.upper())
        if k not in seen_keys:
            seen_keys.add(k)
            pool.append(fab)

    if include_solid_cards:
        cards = list(custom_solid_cards) or builtin_solid_color_cards()
        for sw in cards:
            fab = sw.to_fabric()
            k = (fab.name.lower(), fab.color_hex.upper())
            if k not in seen_keys:
                seen_keys.add(k)
                pool.append(fab)

    rows: list[SketchColorMatchRow] = []
    for fab_key, fab in doc.fabrics.items():
        if not is_sketch_fabric(fab):
            continue
        req_yd, pc_cnt = yard_by_key.get(fab_key, (0.0, 0))
        if pc_cnt == 0 and not (
            doc.canvas_background.mode == "fabric"
            and doc.canvas_background.fabric_id == fab_key
        ):
            continue

        eligible = pool
        if require_sufficient_stash and req_yd > 0:
            eligible = [
                f
                for f in pool
                if (
                    f.source_library_id is not None
                    and stash_map.get(f.source_library_id, 0.0) + 1e-4 >= req_yd
                )
            ]
        matches = rank_closest_fabrics_oklab(fab.color_hex, eligible, top_k=top_k)
        rows.append(
            SketchColorMatchRow(
                fabric_key=fab_key,
                sketch_fabric=fab,
                required_yards=req_yd,
                piece_count=pc_cnt,
                candidates=matches,
            )
        )

    rows.sort(key=lambda r: (-r.required_yards, r.sketch_fabric.name.lower()))
    return rows


def apply_sketch_fabric_replacements(
    doc: QuiltDocument,
    replacements: dict[str, Fabric],
) -> int:
    """Replace Sketch Colors in ``doc`` with real Fabrics (merging duplicates cleanly)."""
    if not replacements:
        return 0
    changed = 0
    key_by_real_sig: dict[tuple[str, str], str] = {}
    for existing_key, existing_fab in doc.fabrics.items():
        if not is_sketch_fabric(existing_fab):
            key_by_real_sig[(existing_fab.name.lower(), existing_fab.color_hex.upper())] = (
                existing_key
            )

    for sketch_key, real_fab in replacements.items():
        if sketch_key not in doc.fabrics:
            continue
        sig = (real_fab.name.lower(), real_fab.color_hex.upper())
        existing_real_key = key_by_real_sig.get(sig)
        if existing_real_key is not None and existing_real_key != sketch_key:
            swap_fabric_in_document(
                doc, sketch_key, existing_real_key, respect_locks=False
            )
            doc.fabrics.pop(sketch_key, None)
            changed += 1
        else:
            doc.fabrics[sketch_key] = copy.deepcopy(real_fab)
            key_by_real_sig[sig] = sketch_key
            changed += 1
    return changed


def format_fabric_shopping_list(
    rows: Sequence[SketchColorMatchRow],
    chosen_by_key: dict[str, Fabric],
    *,
    quilt_name: str = "Quilt",
) -> str:
    """Format a grouped fabric shopping / stash pull list with totals."""
    agg: dict[tuple[str, str, str], float] = {}
    for row in rows:
        chosen = chosen_by_key.get(row.fabric_key)
        if chosen is None:
            continue
        key = (chosen.name, chosen.manufacturer or "", chosen.color_hex.upper())
        agg[key] = agg.get(key, 0.0) + max(0.0, row.required_yards)

    lines = [f"# Fabric Shopping List — {quilt_name}", ""]
    total = 0.0
    for (name, mfr, hx), yds in sorted(agg.items(), key=lambda kv: -kv[1]):
        mfr_str = f" ({mfr})" if mfr else ""
        lines.append(f"- **{name}**{mfr_str} `{hx}` — **{yds:.3f} yd**")
        total += yds
    lines.extend(["", f"**Total Estimated Yardage:** {total:.3f} yd"])
    return "\n".join(lines)
