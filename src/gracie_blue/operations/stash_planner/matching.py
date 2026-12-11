from __future__ import annotations

import copy
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass

from gracie_blue.models import (
    ColorwayVariation,
    Fabric,
    QuiltDocument,
    StashItem,
)
from gracie_blue.operations.colorways import save_colorway
from gracie_blue.operations.recolor import swap_fabric_in_document
from gracie_blue.operations.yardage import (
    FabricYardageEntry,
    QuiltYardageReport,
    format_yardage_fraction,
)
from gracie_blue.storage.library import LibraryRepository
from gracie_blue.storage.swatches import analyze_hex_color

# ======================================================================
# 3. Color Distance, Eligible Stash Fabric Matcher & Cut-Size Feasibility
# ======================================================================


def _hex_to_rgb(color_hex: str) -> tuple[int, int, int]:
    cleaned = color_hex.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        return (128, 128, 128)
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return (128, 128, 128)


def perceptual_color_distance(hex_a: str, hex_b: str) -> float:
    """Redmean weighted perceptual RGB distance in [0..~765] (fast, accurate for fabrics)."""
    r1, g1, b1 = _hex_to_rgb(hex_a)
    r2, g2, b2 = _hex_to_rgb(hex_b)
    rmean = (r1 + r2) / 2.0
    dr = r1 - r2
    dg = g1 - g2
    db = b1 - b2
    return math.sqrt(
        (2.0 + rmean / 256.0) * dr * dr
        + 4.0 * dg * dg
        + (2.0 + (255.0 - rmean) / 256.0) * db * db
    )


def _largest_required_piece(entry: FabricYardageEntry) -> tuple[float, float]:
    """Return (max_long_side_in, max_short_side_in) across all cutting groups for a fabric."""
    best_long = 0.0
    best_short = 0.0
    for grp in entry.cutting_groups:
        long_side = max(grp.cut_width_in, grp.cut_height_in)
        short_side = min(grp.cut_width_in, grp.cut_height_in)
        if long_side > best_long or (
            abs(long_side - best_long) < 1e-6 and short_side > best_short
        ):
            best_long = long_side
            best_short = short_side
    return (round(best_long, 2), round(best_short, 2))


def _check_cut_size_feasibility(
    cuts: Sequence[StashItem],
    max_long_in: float,
    max_short_in: float,
) -> tuple[bool, str]:
    """Verify whether at least one owned stash cut can yield the largest required strip/piece."""
    if max_long_in <= 1e-6 or not cuts:
        return (True, "")
    for cut in cuts:
        cut_long = max(cut.width_in, cut.length_in)
        cut_short = min(cut.width_in, cut.length_in)
        if cut_long + 1e-6 >= max_long_in and cut_short + 1e-6 >= max_short_in:
            return (True, "")
    biggest = max(max(c.width_in, c.length_in) for c in cuts)
    return (
        False,
        (
            f'Largest piece needs {max_long_in:.1f}" '
            f'(owned cuts max {biggest:.1f}" — requires piecing)'
        ),
    )


@dataclass(frozen=True)
class EligibleStashCandidate:
    """A personal stash fabric evaluated for a specific quilt fabric role."""

    fabric: Fabric
    needed_yards: float
    on_hand_yards: float
    has_enough_yardage: bool
    cut_size_feasible: bool
    color_distance: float
    cuts_summary: str
    feasibility_note: str


def find_eligible_stash_fabrics(
    doc: QuiltDocument,
    report: QuiltYardageReport,
    target_fabric_id: str,
    repo: LibraryRepository,
    *,
    include_insufficient: bool = False,
) -> list[EligibleStashCandidate]:
    """Find stash fabrics eligible to fill ``target_fabric_id``, sorted by color closeness."""
    entry = report.entry_by_fabric_id(target_fabric_id)
    target_fab = doc.fabrics.get(target_fabric_id)
    target_hex = target_fab.color_hex if target_fab is not None else entry.color_hex
    needed = entry.recommended_yards
    max_long, max_short = _largest_required_piece(entry)

    stash_ids = repo.stash_fabric_ids()
    candidates: list[EligibleStashCandidate] = []
    for lib_id in stash_ids:
        fab = repo.get_fabric(lib_id)
        if fab is None:
            continue
        cuts = repo.list_stash_items(fabric_id=lib_id, include_empty=False)
        if not cuts:
            continue
        on_hand = sum(c.equivalent_yards(reference_wof_in=fab.width_in) for c in cuts)
        enough = on_hand + 1e-6 >= needed
        if not enough and not include_insufficient:
            continue
        feasible, warn_msg = _check_cut_size_feasibility(cuts, max_long, max_short)
        dist = perceptual_color_distance(target_hex, fab.color_hex)
        cuts_str = "; ".join(c.display_summary() for c in cuts[:2])
        if len(cuts) > 2:
            cuts_str += f" (+{len(cuts) - 2} more)"

        if not enough:
            note = f"Short by {format_yardage_fraction(max(0.0, needed - on_hand))}"
        elif not feasible:
            note = warn_msg
        else:
            note = f"Ready ({on_hand:.2f} yd on hand)"

        candidates.append(
            EligibleStashCandidate(
                fabric=fab,
                needed_yards=needed,
                on_hand_yards=round(on_hand, 3),
                has_enough_yardage=enough,
                cut_size_feasible=feasible,
                color_distance=round(dist, 2),
                cuts_summary=cuts_str,
                feasibility_note=note,
            )
        )

    candidates.sort(
        key=lambda c: (
            not c.has_enough_yardage,
            not c.cut_size_feasible,
            c.color_distance,
            c.fabric.name.lower(),
        )
    )
    return candidates


# ======================================================================
# 4. Auto-Color From My Stash Generator
# ======================================================================


@dataclass(frozen=True)
class StashColorwayProposal:
    """A feasible colorway mapping each quilt fabric role to an owned stash fabric."""

    name: str
    description: str
    role_to_fabric: dict[str, Fabric]  # doc fabric_key -> Library Fabric
    all_roles_covered: bool


def generate_stash_colorways(
    doc: QuiltDocument,
    report: QuiltYardageReport,
    repo: LibraryRepository,
    *,
    count: int = 4,
    seed: int = 14,
) -> list[StashColorwayProposal]:
    """Generate 3–5 feasible quilt colorways built strictly from owned stash fabrics."""
    if not report.entries:
        return []

    stash_pool: list[tuple[Fabric, float]] = []
    for lib_id in sorted(repo.stash_fabric_ids()):
        fab = repo.get_fabric(lib_id)
        if fab is None:
            continue
        cuts = repo.list_stash_items(fabric_id=lib_id, include_empty=False)
        yds = sum(c.equivalent_yards(reference_wof_in=fab.width_in) for c in cuts)
        if yds > 1e-6:
            stash_pool.append((fab, yds))

    if not stash_pool:
        return []

    entries = list(report.entries)
    entries_by_need = sorted(entries, key=lambda e: -e.recommended_yards)

    def _pick_for_roles(
        scorer: object,
        *,
        name: str,
        desc: str,
    ) -> StashColorwayProposal:
        remaining = {f.source_library_id: yds for f, yds in stash_pool}
        used_ids: set[int] = set()
        mapping: dict[str, Fabric] = {}
        all_ok = True

        for entry in entries_by_need:
            eligible = [
                f
                for f, _yds in stash_pool
                if remaining.get(f.source_library_id, 0.0) + 1e-6 >= entry.recommended_yards
            ]
            # Prefer distinct fabrics across roles when possible
            unused_eligible = [f for f in eligible if f.source_library_id not in used_ids]
            candidates = unused_eligible or eligible
            if not candidates:
                all_ok = False
                unused_any = [
                    f for f, _yds in stash_pool if f.source_library_id not in used_ids
                ]
                candidates = unused_any or [f for f, _yds in stash_pool]

            chosen = min(candidates, key=lambda f: scorer(entry, f))  # type: ignore[operator]
            mapping[entry.fabric_id] = chosen
            if chosen.source_library_id is not None:
                used_ids.add(chosen.source_library_id)
                remaining[chosen.source_library_id] = max(
                    0.0,
                    remaining.get(chosen.source_library_id, 0.0) - entry.recommended_yards,
                )

        return StashColorwayProposal(
            name=name,
            description=desc,
            role_to_fabric=mapping,
            all_roles_covered=all_ok,
        )

    def _entry_val(entry: FabricYardageEntry) -> float:
        return analyze_hex_color(entry.color_hex)[1]

    def _fab_val(fab: Fabric) -> float:
        if fab.color_value is not None:
            return fab.color_value
        return analyze_hex_color(fab.color_hex)[1]

    proposals: list[StashColorwayProposal] = []

    # 1. Closest perceptual color match
    proposals.append(
        _pick_for_roles(
            lambda entry, fab: perceptual_color_distance(entry.color_hex, fab.color_hex),
            name="Stash: Closest Color Match",
            desc="Matches each quilt fabric to the closest color you own with enough yardage",
        )
    )

    # 2. Value-matched harmony (matches light/medium/dark value with contrasting hue)
    proposals.append(
        _pick_for_roles(
            lambda entry, fab: abs(_entry_val(entry) - _fab_val(fab)) * 4.0
            - min(180.0, perceptual_color_distance(entry.color_hex, fab.color_hex)) * 0.2,
            name="Stash: Value-Matched Harmony",
            desc="Preserves light/medium/dark contrast while exploring fresh stash hues",
        )
    )

    # 3. High-contrast light/dark invert or bold pairing
    proposals.append(
        _pick_for_roles(
            lambda entry, fab: (
                abs((100.0 - _entry_val(entry)) - _fab_val(fab))
                if len(entries) >= 2
                else -_fab_val(fab)
            ),
            name="Stash: Inverted Contrast",
            desc="Flips light and dark values using eligible fabrics from your shelf",
        )
    )

    # 4+. Curated deterministic stash shuffles
    rng = random.Random(seed)
    for idx in range(3, max(3, count)):
        jitter = {
            fab.source_library_id: rng.uniform(0.0, 100.0) for fab, _yds in stash_pool
        }
        proposals.append(
            _pick_for_roles(
                lambda entry, fab, j=jitter: abs(_entry_val(entry) - _fab_val(fab)) * 0.7
                + j.get(fab.source_library_id, 0.0),
                name=f"Stash: Curated Mix {idx - 2}",
                desc="Balanced stash combination ensuring yardage coverage across every role",
            )
        )

    # Deduplicate identical mappings while keeping order
    unique: list[StashColorwayProposal] = []
    seen_sigs: set[tuple[tuple[str, int | None], ...]] = set()
    for prop in proposals:
        sig = tuple(sorted((k, v.source_library_id) for k, v in prop.role_to_fabric.items()))
        if sig not in seen_sigs:
            seen_sigs.add(sig)
            unique.append(prop)
        if len(unique) >= count:
            break
    return unique


def apply_stash_proposal_as_colorway(
    doc: QuiltDocument,
    proposal: StashColorwayProposal,
) -> ColorwayVariation:
    """Apply a StashColorwayProposal to ``doc`` and save it as a named ColorwayVariation."""
    # Ensure original state is preserved if no colorway exists yet
    if not doc.colorways:
        save_colorway(doc, "Original")

    # Ensure every target library fabric has a key in doc.fabrics
    role_to_new_key: dict[str, str] = {}
    for old_key, lib_fab in proposal.role_to_fabric.items():
        existing_key = next(
            (
                k
                for k, f in doc.fabrics.items()
                if (
                    lib_fab.source_library_id is not None
                    and f.source_library_id == lib_fab.source_library_id
                )
                or f.name == lib_fab.name
            ),
            None,
        )
        if existing_key is None:
            idx = 1
            while f"fab_{idx}" in doc.fabrics:
                idx += 1
            existing_key = f"fab_{idx}"
            doc.fabrics[existing_key] = copy.deepcopy(lib_fab)
        role_to_new_key[old_key] = existing_key

    # Perform two-phase swap via temporary sentinel keys to avoid collisions (e.g. A<->B)
    temp_map: dict[str, str] = {}
    for i, (old_key, new_key) in enumerate(role_to_new_key.items()):
        if old_key == new_key:
            continue
        tmp_key = f"__stash_tmp_{i}__"
        doc.fabrics[tmp_key] = copy.deepcopy(doc.fabrics[new_key])
        swap_fabric_in_document(doc, old_key, tmp_key)
        temp_map[tmp_key] = new_key

    for tmp_key, final_key in temp_map.items():
        swap_fabric_in_document(doc, tmp_key, final_key)
        doc.fabrics.pop(tmp_key, None)

    return save_colorway(doc, proposal.name)
