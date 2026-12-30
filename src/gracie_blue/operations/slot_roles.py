"""Pure template color-role helpers: paint-first auto-slots, OKLab reduction & smart mapping."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from gracie_blue.models import Fabric, SlotSpec, is_sketch_fabric, make_sketch_fabric
from gracie_blue.storage.solid_color_cards import _hex_to_rgb_array, _srgb_to_oklab_batch

DEFAULT_SLOT_COLOR_HEXES: tuple[str, ...] = (
    "#2B4C7E",  # 1: Indigo
    "#F7F7F4",  # 2: Snow
    "#C88A2B",  # 3: Ochre
    "#7A9A7E",  # 4: Sage
    "#C45B43",  # 5: Terracotta
    "#6B8299",  # 6: Slate
    "#15803D",  # 7: Forest
    "#9333EA",  # 8: Violet
    "#E11D48",  # 9: Crimson
    "#0284C7",  # 10: Azure
    "#CA8A04",  # 11: Mustard
    "#0D9488",  # 12: Teal
    "#EA580C",  # 13: Tangerine
    "#4F46E5",  # 14: Cobalt
    "#65A30D",  # 15: Olive
    "#BE185D",  # 16: Berry
    "#334155",  # 17: Charcoal
    "#D97706",  # 18: Marigold
)

DEFAULT_SLOT_ROLE_NAMES: tuple[str, ...] = (
    "Indigo",
    "Snow",
    "Ochre",
    "Sage",
    "Terracotta",
    "Slate",
)


def _fallback_hex(slot_num: int) -> str:
    return DEFAULT_SLOT_COLOR_HEXES[(max(1, int(slot_num)) - 1) % len(DEFAULT_SLOT_COLOR_HEXES)]


def _fallback_name(slot_num: int) -> str:
    n = max(1, int(slot_num))
    if n <= len(DEFAULT_SLOT_ROLE_NAMES):
        return DEFAULT_SLOT_ROLE_NAMES[n - 1]
    return f"Slot {n}"


def _oklab_matrix(hex_codes: Sequence[str]) -> np.ndarray:
    if not hex_codes:
        return np.zeros((0, 3), dtype=np.float64)
    return _srgb_to_oklab_batch(_hex_to_rgb_array(hex_codes))


def _fabrics_match_for_slot(existing: Fabric, candidate: Fabric) -> bool:
    if is_sketch_fabric(existing) != is_sketch_fabric(candidate):
        return False
    if is_sketch_fabric(existing):
        return existing.color_hex.upper() == candidate.color_hex.upper()
    if (
        existing.source_library_id is not None
        and candidate.source_library_id is not None
    ):
        return existing.source_library_id == candidate.source_library_id
    return (
        existing.name.strip().lower() == candidate.name.strip().lower()
        and existing.color_hex.upper() == candidate.color_hex.upper()
    )


def resolve_or_create_slot_for_fabric(
    slot_fabrics: dict[int, Fabric],
    fabric: Fabric,
    *,
    prefer_new: bool = False,
) -> tuple[int, bool]:
    """Return ``(slot_num, created)`` reusing a matching slot or creating the next slot."""
    if not prefer_new:
        for slot_num in sorted(slot_fabrics):
            if _fabrics_match_for_slot(slot_fabrics[slot_num], fabric):
                return slot_num, False
    next_slot = max(slot_fabrics, default=0) + 1
    slot_fabrics[next_slot] = fabric
    return next_slot, True


def merge_slots_remap(source_slots: Sequence[int], target_slot: int) -> dict[int, int]:
    """Build a ``{old_slot: target_slot}`` remap merging ``source_slots`` into ``target_slot``."""
    tgt = max(1, int(target_slot))
    return {
        int(s): tgt
        for s in source_slots
        if int(s) >= 1 and int(s) != tgt
    }


def plan_slot_reduction(
    used_slots: Sequence[int],
    slot_hexes: dict[int, str],
    target_count: int,
) -> dict[int, int]:
    """Iteratively cluster perceptually closest slots in OKLab down to ``target_count``."""
    unique_slots = sorted({int(s) for s in used_slots if int(s) >= 1})
    limit = max(1, int(target_count))
    if len(unique_slots) <= limit:
        return {}

    hex_list = [slot_hexes.get(s) or _fallback_hex(s) for s in unique_slots]
    labs = _oklab_matrix(hex_list)
    slot_to_lab = {s: labs[i] for i, s in enumerate(unique_slots)}
    clusters: list[list[int]] = [[s] for s in unique_slots]

    def _centroid(members: list[int]) -> np.ndarray:
        return np.mean([slot_to_lab[m] for m in members], axis=0)

    while len(clusters) > limit:
        centroids = [_centroid(c) for c in clusters]
        best_pair: tuple[int, int] = (0, 1)
        best_dist = float("inf")
        for i in range(len(clusters)):
            ci = centroids[i]
            for j in range(i + 1, len(clusters)):
                dist = float(np.sum((ci - centroids[j]) ** 2))
                if dist < best_dist - 1e-12:
                    best_dist = dist
                    best_pair = (i, j)
                elif abs(dist - best_dist) <= 1e-12:
                    pair_min = (min(clusters[i]), min(clusters[j]))
                    best_min = (min(clusters[best_pair[0]]), min(clusters[best_pair[1]]))
                    if pair_min < best_min:
                        best_pair = (i, j)
        i, j = best_pair
        clusters[i].extend(clusters[j])
        del clusters[j]

    remap: dict[int, int] = {}
    for members in clusters:
        canonical = min(members)
        for m in members:
            if m != canonical:
                remap[m] = canonical
    return remap


def slot_specs_from_fabrics(
    used_slots: Sequence[int],
    slot_fabrics: dict[int, Fabric],
    slot_labels: dict[int, str] | None = None,
) -> dict[int, SlotSpec]:
    """Build template ``SlotSpec`` metadata for used slots and explicitly customized roles."""
    labels = slot_labels or {}
    candidate_slots: set[int] = {int(s) for s in used_slots if int(s) >= 1}
    for s, lbl in labels.items():
        if int(s) >= 1 and str(lbl).strip():
            candidate_slots.add(int(s))
    for s, fab in slot_fabrics.items():
        s_int = int(s)
        if s_int < 1:
            continue
        if not is_sketch_fabric(fab):
            candidate_slots.add(s_int)
        elif fab.color_hex.upper() != _fallback_hex(s_int).upper():
            candidate_slots.add(s_int)

    specs: dict[int, SlotSpec] = {}
    for s in sorted(candidate_slots):
        fab = slot_fabrics.get(s)
        label = str(labels.get(s, "")).strip()
        default_hex = fab.color_hex.upper() if fab is not None else ""
        default_fabric_name = (
            fab.name.strip() if (fab is not None and not is_sketch_fabric(fab)) else ""
        )
        if label or default_hex or default_fabric_name:
            specs[s] = SlotSpec(
                label=label,
                default_hex=default_hex,
                default_fabric_name=default_fabric_name,
            )
    return specs


def hydrate_slot_fabrics_from_specs(
    slot_specs: dict[int, SlotSpec],
    used_slots: Sequence[int],
    library_fabrics: Sequence[Fabric],
    *,
    min_slots: int = 6,
) -> tuple[dict[int, Fabric], dict[int, str], int]:
    """Restore designer ``(slot_fabrics, slot_labels, slot_count)`` from template metadata."""
    slot_count = max(
        max(1, int(min_slots)),
        max((int(s) for s in used_slots if int(s) >= 1), default=0),
        max((int(s) for s in slot_specs if int(s) >= 1), default=0),
    )
    lib_by_name: dict[str, Fabric] = {}
    for fab in library_fabrics:
        key = fab.name.strip().lower()
        if key and key not in lib_by_name:
            lib_by_name[key] = fab

    slot_fabrics: dict[int, Fabric] = {}
    slot_labels: dict[int, str] = {}
    for s in range(1, slot_count + 1):
        spec = slot_specs.get(s)
        if spec is not None:
            if spec.label:
                slot_labels[s] = spec.label
            matched = (
                lib_by_name.get(spec.default_fabric_name.strip().lower())
                if spec.default_fabric_name
                else None
            )
            if matched is not None:
                slot_fabrics[s] = matched
            else:
                hex_col = spec.default_hex or _fallback_hex(s)
                name = spec.label or spec.default_fabric_name or _fallback_name(s)
                slot_fabrics[s] = make_sketch_fabric(hex_col, name)
        else:
            slot_fabrics[s] = make_sketch_fabric(_fallback_hex(s), _fallback_name(s))
    return slot_fabrics, slot_labels, slot_count


def _is_background_label(label: str) -> bool:
    low = label.strip().lower()
    if not low:
        return False
    return "background" in low or low == "bg" or low.startswith("bg ") or low.endswith(" bg")


def smart_map_palette_to_slots(
    slots: Sequence[int],
    slot_specs: dict[int, SlotSpec],
    candidates: Sequence[Fabric],
    *,
    overrides: dict[int, Fabric] | None = None,
) -> dict[int, Fabric]:
    """Map candidate palette fabrics onto template color slots using role & OKLab hints.

    Preserves exact legacy round-robin ordering when ``slot_specs`` has no metadata for
    the unmapped slots.
    """
    resolved: dict[int, Fabric] = {}
    override_map = overrides or {}
    unmapped_slots: list[int] = []
    for slot in slots:
        if slot in override_map:
            resolved[slot] = override_map[slot]
        else:
            unmapped_slots.append(slot)

    if not unmapped_slots or not candidates:
        return resolved

    # Preserve exact legacy ordering when template carries no role metadata for these slots.
    if not any(s in slot_specs for s in unmapped_slots):
        for idx, slot in enumerate(slots):
            if slot in resolved:
                continue
            resolved[slot] = candidates[idx % len(candidates)]
        return resolved

    cand_list = list(candidates)
    cand_by_name: dict[str, int] = {}
    for idx, fab in enumerate(cand_list):
        key = fab.name.strip().lower()
        if key and key not in cand_by_name:
            cand_by_name[key] = idx
    cand_labs = _oklab_matrix([f.color_hex for f in cand_list])
    used_indices: set[int] = set()

    # Pass 1: exact named fabric matches from slot_specs
    remaining: list[int] = []
    for slot in unmapped_slots:
        spec = slot_specs.get(slot)
        if spec is not None and spec.default_fabric_name:
            c_idx = cand_by_name.get(spec.default_fabric_name.strip().lower())
            if c_idx is not None:
                resolved[slot] = cand_list[c_idx]
                used_indices.add(c_idx)
                continue
        remaining.append(slot)

    # Pass 2: background role -> lightest unused candidate (highest OKLab L)
    after_bg: list[int] = []
    for slot in remaining:
        spec = slot_specs.get(slot)
        if spec is not None and _is_background_label(spec.label):
            pool = [i for i in range(len(cand_list)) if i not in used_indices] or list(
                range(len(cand_list))
            )
            best_i = max(pool, key=lambda i: float(cand_labs[i, 0]))
            resolved[slot] = cand_list[best_i]
            used_indices.add(best_i)
        else:
            after_bg.append(slot)

    # Pass 3: closest OKLab match for slots with default_hex
    after_hex: list[int] = []
    for slot in after_bg:
        spec = slot_specs.get(slot)
        if spec is not None and spec.default_hex:
            target_lab = _oklab_matrix([spec.default_hex])[0]
            pool = [i for i in range(len(cand_list)) if i not in used_indices] or list(
                range(len(cand_list))
            )
            best_i = min(
                pool,
                key=lambda i: float(np.sum((cand_labs[i] - target_lab) ** 2)),
            )
            resolved[slot] = cand_list[best_i]
            used_indices.add(best_i)
        else:
            after_hex.append(slot)

    # Pass 4: round-robin remaining unannotated slots across unused candidates first
    for idx, slot in enumerate(after_hex):
        pool = [i for i in range(len(cand_list)) if i not in used_indices]
        if pool:
            pick = pool[0]
            used_indices.add(pick)
            resolved[slot] = cand_list[pick]
        else:
            resolved[slot] = cand_list[idx % len(cand_list)]

    return resolved
