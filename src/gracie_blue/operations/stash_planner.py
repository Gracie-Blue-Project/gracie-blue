from __future__ import annotations

import copy
import csv
import io
import math
import random
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from gracie_blue.models import (
    STASH_CUT_KINDS,
    ColorwayVariation,
    Fabric,
    QuiltDocument,
    StashCutKind,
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
# 1. One-Line Shorthand Quick-Add Parser
# ======================================================================

_FRACTION_YARDS_RE = re.compile(
    r"\b(?P<whole>\d+)?\s*(?P<num>\d+)/(?P<den>\d+)\s*(?:yd|yds|yard|yards)\b",
    re.IGNORECASE,
)
_DECIMAL_YARDS_RE = re.compile(
    r"\b(?P<val>\d+(?:\.\d+)?)\s*(?:yd|yds|yard|yards)\b",
    re.IGNORECASE,
)
_INCHES_DIM_RE = re.compile(
    r"\b(?P<w>\d+(?:\.\d+)?)\s*[x×]\s*(?P<l>\d+(?:\.\d+)?)\s*(?:in|\"|inch|inches)?\b",
    re.IGNORECASE,
)
_WOF_RE = re.compile(
    r"\b(?P<wof>\d+(?:\.\d+)?)\s*(?:in|\"|wof)\b",
    re.IGNORECASE,
)
_LOCATION_RE = re.compile(
    r"\b(?P<loc>(?:bin|shelf|drawer|tote|box|cubby|rack|closet|cabinet)\s+[A-Za-z0-9\-]+)\b",
    re.IGNORECASE,
)
_PREWASHED_RE = re.compile(r"\b(?:pre[\-\s]?washed|washed)\b", re.IGNORECASE)
_PRECUT_PATTERNS: tuple[tuple[re.Pattern[str], StashCutKind, float, float, int, str], ...] = (
    (
        re.compile(r"\b(?:(?P<qty>\d+)\s*)?(?:fq|fqs|fat\s+quarters?)\b", re.IGNORECASE),
        "fat_quarter",
        22.0,
        18.0,
        1,
        "",
    ),
    (
        re.compile(r"\b(?:(?P<qty>\d+)\s*)?(?:fe|fes|fat\s+eighths?)\b", re.IGNORECASE),
        "fat_eighth",
        22.0,
        9.0,
        1,
        "",
    ),
    (
        re.compile(r"\b(?:(?P<qty>\d+)\s*)?(?:half\s+yards?|hy)\b", re.IGNORECASE),
        "half_yard",
        44.0,
        18.0,
        1,
        "",
    ),
    (
        re.compile(r"\b(?:(?P<qty>\d+)\s*)?(?:charm\s+packs?|charms?)\b", re.IGNORECASE),
        "precut",
        5.0,
        5.0,
        42,
        "Charm Pack",
    ),
    (
        re.compile(r"\b(?:(?P<qty>\d+)\s*)?(?:layer\s+cakes?)\b", re.IGNORECASE),
        "precut",
        10.0,
        10.0,
        42,
        "Layer Cake",
    ),
    (
        re.compile(r"\b(?:(?P<qty>\d+)\s*)?(?:jelly\s+rolls?)\b", re.IGNORECASE),
        "precut",
        42.0,
        2.5,
        40,
        "Jelly Roll",
    ),
)


@dataclass(frozen=True)
class ParsedStashEntry:
    """Result of parsing a single shorthand stash entry line."""

    fabric: Fabric
    cut_kind: StashCutKind
    width_in: float
    length_in: float
    quantity: int
    location: str = ""
    prewashed: bool = False
    notes: str = ""

    def to_stash_item(self) -> StashItem:
        if self.fabric.source_library_id is None:
            raise ValueError(f"Fabric {self.fabric.name!r} has no library ID.")
        return StashItem(
            fabric_id=self.fabric.source_library_id,
            cut_kind=self.cut_kind,
            width_in=self.width_in,
            length_in=self.length_in,
            quantity=self.quantity,
            location=self.location,
            prewashed=self.prewashed,
            notes=self.notes,
        )


def _match_fabric_from_query(query: str, fabrics: Sequence[Fabric]) -> Fabric | None:
    cleaned = re.sub(r"\s+", " ", query).strip(" ,;:-")
    if not cleaned:
        return None
    q_lower = cleaned.lower()

    # 1. Exact case-insensitive match
    for fab in fabrics:
        if fab.name.lower() == q_lower:
            return fab

    # 2. Substring match (prefer shortest name containing query)
    substr = [fab for fab in fabrics if q_lower in fab.name.lower()]
    if substr:
        substr.sort(key=lambda f: (not f.name.lower().startswith(q_lower), len(f.name)))
        return substr[0]

    # 3. Token overlap against name + brand + collection
    q_tokens = [t for t in re.split(r"[^a-z0-9]+", q_lower) if t]
    if not q_tokens:
        return None
    best: tuple[int, int, Fabric] | None = None
    for fab in fabrics:
        hay = " ".join([fab.name, fab.manufacturer or "", fab.collection or ""]).lower()
        hits = sum(1 for tok in q_tokens if tok in hay)
        if hits > 0:
            score = (hits, -len(fab.name))
            if best is None or score > (best[0], best[1]):
                best = (hits, -len(fab.name), fab)
    return best[2] if best is not None else None


def parse_stash_shorthand(
    line: str,
    fabrics: Sequence[Fabric],
    *,
    default_location: str = "",
    default_wof_in: float = 44.0,
    default_prewashed: bool = False,
) -> ParsedStashEntry:
    """Parse a natural shorthand line like '3 fq Kona Indigo Bin B prewashed' into a stash cut."""
    working = line.strip()
    if not working:
        raise ValueError("Enter a shorthand stash line (e.g. '3 fq Kona Indigo Bin B').")

    prewashed = default_prewashed
    if _PREWASHED_RE.search(working):
        prewashed = True
        working = _PREWASHED_RE.sub(" ", working)

    location = default_location
    loc_match = _LOCATION_RE.search(working)
    if loc_match is not None:
        location = loc_match.group("loc").strip()
        working = working[: loc_match.start()] + " " + working[loc_match.end() :]

    wof_in = float(default_wof_in)
    wof_match = _WOF_RE.search(working)
    if wof_match is not None:
        wof_val = float(wof_match.group("wof"))
        if 12.0 <= wof_val <= 120.0:
            wof_in = wof_val
            working = working[: wof_match.start()] + " " + working[wof_match.end() :]

    cut_kind: StashCutKind = "yardage"
    width_in = wof_in
    length_in = 36.0
    quantity = 1
    notes = ""
    matched_cut = False

    # Check precut / FQ / FE / Half Yard patterns first
    for pat, kind, pw, pl, pack_mult, note_label in _PRECUT_PATTERNS:
        m = pat.search(working)
        if m is not None:
            raw_qty = m.group("qty")
            packs = max(1, int(raw_qty)) if raw_qty else 1
            cut_kind = kind
            width_in = pw if kind != "half_yard" else wof_in
            length_in = pl
            quantity = packs * pack_mult
            notes = note_label
            working = working[: m.start()] + " " + working[m.end() :]
            matched_cut = True
            break

    # Fractional yardage (e.g. "1 1/2 yd" or "1/2 yd")
    if not matched_cut:
        fm = _FRACTION_YARDS_RE.search(working)
        if fm is not None:
            whole = float(fm.group("whole") or 0)
            num = float(fm.group("num"))
            den = max(1.0, float(fm.group("den")))
            yards = whole + (num / den)
            cut_kind = "half_yard" if abs(yards - 0.5) < 1e-6 else "yardage"
            width_in = wof_in
            length_in = round(yards * 36.0, 2)
            working = working[: fm.start()] + " " + working[fm.end() :]
            matched_cut = True

    # Decimal yardage (e.g. "2.5yd" or "3 yards")
    if not matched_cut:
        dm = _DECIMAL_YARDS_RE.search(working)
        if dm is not None:
            yards = float(dm.group("val"))
            if yards <= 0:
                raise ValueError("Yardage must be greater than zero.")
            cut_kind = "half_yard" if abs(yards - 0.5) < 1e-6 else "yardage"
            width_in = wof_in
            length_in = round(yards * 36.0, 2)
            working = working[: dm.start()] + " " + working[dm.end() :]
            matched_cut = True

    # Explicit remnant dimensions (e.g. "14x20")
    if not matched_cut:
        rm = _INCHES_DIM_RE.search(working)
        if rm is not None:
            cut_kind = "remnant"
            width_in = max(1.0, float(rm.group("w")))
            length_in = max(1.0, float(rm.group("l")))
            working = working[: rm.start()] + " " + working[rm.end() :]
            matched_cut = True

    # Optional trailing or leading standalone multiplier integer (e.g. "Kona Snow 2")
    num_match = re.search(r"\b(\d+)\b", working)
    if num_match is not None and matched_cut and quantity == 1:
        qty_val = int(num_match.group(1))
        if 1 <= qty_val <= 100:
            quantity = qty_val
            working = working[: num_match.start()] + " " + working[num_match.end() :]

    fabric = _match_fabric_from_query(working, fabrics)
    if fabric is None:
        raise ValueError(f"Could not match a fabric in your library from: {working.strip()!r}")

    return ParsedStashEntry(
        fabric=fabric,
        cut_kind=cut_kind,
        width_in=width_in,
        length_in=length_in,
        quantity=quantity,
        location=location,
        prewashed=prewashed,
        notes=notes,
    )


# ======================================================================
# 2. Stash CSV Import / Export
# ======================================================================


def export_stash_csv(repo: LibraryRepository) -> str:
    """Export all active personal stash cuts to a portable CSV string."""
    fabrics_by_id = {
        f.source_library_id: f
        for f in repo.list_fabrics()
        if f.source_library_id is not None
    }
    items = repo.list_stash_items(include_empty=False)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "fabric_name",
            "color_hex",
            "cut_kind",
            "width_in",
            "length_in",
            "quantity",
            "location",
            "prewashed",
            "notes",
        ]
    )
    for item in items:
        fab = fabrics_by_id.get(item.fabric_id)
        writer.writerow(
            [
                fab.name if fab is not None else f"Fabric #{item.fabric_id}",
                fab.color_hex if fab is not None else "",
                item.cut_kind,
                f"{item.width_in:.2f}",
                f"{item.length_in:.2f}",
                str(item.quantity),
                item.location,
                "yes" if item.prewashed else "no",
                item.notes,
            ]
        )
    return buf.getvalue()


def import_stash_csv(csv_text: str, repo: LibraryRepository) -> tuple[int, list[str]]:
    """Import stash cuts from CSV text into library.db.

    Matches existing library fabrics by name (case-insensitive) and optionally creates a new
    solid fabric if ``color_hex`` is supplied for an unknown fabric name.
    Returns ``(added_count, skipped_names)``.
    """
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        return (0, [])

    fabrics_by_name = {
        f.name.lower(): f
        for f in repo.list_fabrics()
        if f.source_library_id is not None
    }

    added = 0
    skipped: list[str] = []
    for raw_row in reader:
        row = {
            (k.strip().lower() if k else ""): (v.strip() if v else "")
            for k, v in raw_row.items()
        }
        fab_name = row.get("fabric_name") or row.get("fabric") or row.get("name") or ""
        if not fab_name:
            continue

        fab = fabrics_by_name.get(fab_name.lower())
        if fab is None:
            raw_hex = row.get("color_hex") or row.get("hex") or ""
            if raw_hex:
                if not raw_hex.startswith("#"):
                    raw_hex = f"#{raw_hex}"
                hue, val = analyze_hex_color(raw_hex)
                fab = repo.save_fabric(
                    Fabric(
                        name=fab_name,
                        color_hex=raw_hex.upper(),
                        fabric_type="solid",
                        color_hue=hue,
                        color_value=val,
                    )
                )
                fabrics_by_name[fab.name.lower()] = fab
            else:
                skipped.append(fab_name)
                continue

        assert fab.source_library_id is not None
        raw_kind = row.get("cut_kind") or row.get("type") or "yardage"
        cut_kind: StashCutKind = (
            raw_kind if raw_kind in STASH_CUT_KINDS else "yardage"  # type: ignore[assignment]
        )

        try:
            width_in = float(row.get("width_in") or row.get("wof") or 44.0)
        except ValueError:
            width_in = 44.0

        raw_yards = row.get("yards") or row.get("yd")
        if raw_yards:
            try:
                length_in = float(raw_yards) * 36.0
            except ValueError:
                length_in = 36.0
        else:
            try:
                length_in = float(row.get("length_in") or 36.0)
            except ValueError:
                length_in = 36.0

        try:
            qty = max(1, int(float(row.get("quantity") or row.get("qty") or 1)))
        except ValueError:
            qty = 1

        prewashed = (row.get("prewashed") or "").lower() in ("1", "true", "yes", "y")
        location = row.get("location") or row.get("bin") or ""
        notes = row.get("notes") or ""

        repo.add_stash_item(
            StashItem(
                fabric_id=fab.source_library_id,
                cut_kind=cut_kind,
                width_in=max(1.0, width_in),
                length_in=max(0.5, length_in),
                quantity=qty,
                location=location,
                prewashed=prewashed,
                notes=notes,
            )
        )
        added += 1

    return (added, skipped)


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


# ======================================================================
# 5. Backing & Wideback Stash Finder
# ======================================================================


@dataclass(frozen=True)
class BackingStashCandidate:
    """Evaluates whether an owned stash fabric can back the current quilt."""

    fabric: Fabric
    mode: str  # "1-Piece Wideback" | "2-Panel Pieced" | "3-Panel Pieced" | ...
    required_yards: float
    on_hand_yards: float
    is_sufficient: bool
    is_seamless: bool
    detail: str


def find_backing_stash_candidates(
    quilt_width_in: float,
    quilt_height_in: float,
    repo: LibraryRepository,
    *,
    overage_per_side_in: float = 4.0,
    include_insufficient: bool = False,
) -> list[BackingStashCandidate]:
    """Find stash widebacks and yardage cuts that can back a quilt of given dimensions."""
    back_w = max(4.0, quilt_width_in + 2.0 * overage_per_side_in)
    back_h = max(4.0, quilt_height_in + 2.0 * overage_per_side_in)
    short_dim = min(back_w, back_h)
    long_dim = max(back_w, back_h)

    results: list[BackingStashCandidate] = []
    for lib_id in repo.stash_fabric_ids():
        fab = repo.get_fabric(lib_id)
        if fab is None:
            continue
        cuts = repo.list_stash_items(fabric_id=lib_id, include_empty=False)
        if not cuts:
            continue

        # Check for single-piece seamless wideback cut first
        best_wide_cut: StashItem | None = None
        for c in cuts:
            usable_w = c.width_in
            usable_l = c.length_in * c.quantity if c.cut_kind == "yardage" else c.length_in
            if usable_w >= short_dim and usable_l >= long_dim:
                best_wide_cut = c
                break
            if usable_w >= long_dim and usable_l >= short_dim:
                best_wide_cut = c
                break

        max_wof = max(c.width_in for c in cuts)
        if best_wide_cut is not None or max_wof >= short_dim:
            req_len_in = short_dim if max_wof >= long_dim else long_dim
            req_yd = round(req_len_in / 36.0, 2)
            on_hand_yd = round(
                sum(c.length_in * c.quantity for c in cuts if c.width_in >= short_dim) / 36.0,
                2,
            )
            suff = on_hand_yd + 1e-6 >= req_yd
            if suff or include_insufficient:
                results.append(
                    BackingStashCandidate(
                        fabric=fab,
                        mode="1-Piece Seamless Wideback",
                        required_yards=req_yd,
                        on_hand_yards=on_hand_yd,
                        is_sufficient=suff,
                        is_seamless=True,
                        detail=(
                            f'Backing {back_w:.0f}" × {back_h:.0f}" fits 1 piece on '
                            f'{max_wof:.0f}" WOF ({on_hand_yd:.2f} / {req_yd:.2f} yd)'
                        ),
                    )
                )
            continue

        # Standard pieced backing (only consider yardage / half-yard cuts >= 36" WOF)
        yardage_cuts = [c for c in cuts if c.width_in >= 36.0]
        if not yardage_cuts:
            continue
        wof = max(c.width_in for c in yardage_cuts)
        usable_panel_w = max(12.0, wof - 0.5)
        panels_v = math.ceil(short_dim / usable_panel_w)
        len_v_in = panels_v * long_dim
        panels_h = math.ceil(long_dim / usable_panel_w)
        len_h_in = panels_h * short_dim

        if len_v_in <= len_h_in:
            panels = panels_v
            req_in = len_v_in
        else:
            panels = panels_h
            req_in = len_h_in

        req_yd = round(req_in / 36.0, 2)
        on_hand_yd = round(sum(c.length_in * c.quantity for c in yardage_cuts) / 36.0, 2)
        suff = on_hand_yd + 1e-6 >= req_yd
        if not suff and not include_insufficient:
            continue

        results.append(
            BackingStashCandidate(
                fabric=fab,
                mode=f"{panels}-Panel Pieced Backing",
                required_yards=req_yd,
                on_hand_yards=on_hand_yd,
                is_sufficient=suff,
                is_seamless=False,
                detail=(
                    f'{panels} panels × {wof:.0f}" WOF for {back_w:.0f}" × {back_h:.0f}" '
                    f"({on_hand_yd:.2f} / {req_yd:.2f} yd)"
                ),
            )
        )

    results.sort(
        key=lambda r: (
            not r.is_sufficient,
            not r.is_seamless,
            r.required_yards,
            r.fabric.name.lower(),
        )
    )
    return results


# ======================================================================
# 6. Precut "What Can I Make?" Calculator
# ======================================================================


@dataclass(frozen=True)
class PrecutQuiltPlan:
    """An immediately buildable quilt layout derived from owned precuts in stash."""

    title: str
    precut_label: str
    available_pieces: int
    cols: int
    rows: int
    cell_size_in: float
    quilt_width_in: float
    quilt_height_in: float
    summary: str
    fabric_ids: list[int] = field(default_factory=list)


def suggest_precut_quilt_plans(repo: LibraryRepository) -> list[PrecutQuiltPlan]:
    """Analyze owned Fat Quarters, Charm Packs, Layer Cakes, and Jelly Rolls for quilt ideas."""
    items = repo.list_stash_items(include_empty=False)
    if not items:
        return []

    fq_count = 0
    fq_fabrics: list[int] = []
    charm_count = 0
    charm_fabrics: list[int] = []
    layer_count = 0
    layer_fabrics: list[int] = []
    jelly_count = 0
    jelly_fabrics: list[int] = []

    for it in items:
        short_s = min(it.width_in, it.length_in)
        long_s = max(it.width_in, it.length_in)
        if it.cut_kind == "fat_quarter":
            fq_count += it.quantity
            if it.fabric_id not in fq_fabrics:
                fq_fabrics.append(it.fabric_id)
        elif it.cut_kind == "precut":
            if 4.5 <= short_s <= 5.5 and 4.5 <= long_s <= 5.5:
                charm_count += it.quantity
                if it.fabric_id not in charm_fabrics:
                    charm_fabrics.append(it.fabric_id)
            elif 9.5 <= short_s <= 10.5 and 9.5 <= long_s <= 10.5:
                layer_count += it.quantity
                if it.fabric_id not in layer_fabrics:
                    layer_fabrics.append(it.fabric_id)
            elif 2.0 <= short_s <= 3.0 and long_s >= 36.0:
                jelly_count += it.quantity
                if it.fabric_id not in jelly_fabrics:
                    jelly_fabrics.append(it.fabric_id)

    plans: list[PrecutQuiltPlan] = []

    def _grid_for_count(n: int) -> tuple[int, int]:
        cols = max(2, int(math.floor(math.sqrt(n))))
        rows = max(2, n // cols)
        return (cols, rows)

    if charm_count >= 4:
        cols, rows = _grid_for_count(charm_count)
        block_in = 4.5  # 5" charm square finishes at 4.5"
        qw, qh = round(cols * block_in, 1), round(rows * block_in, 1)
        plans.append(
            PrecutQuiltPlan(
                title=f'Charm Square Patchwork ({qw:.0f}" × {qh:.0f}")',
                precut_label='5" Charm Squares',
                available_pieces=charm_count,
                cols=cols,
                rows=rows,
                cell_size_in=block_in,
                quilt_width_in=qw,
                quilt_height_in=qh,
                summary=(
                    f'{charm_count} charm squares → {cols}×{rows} grid of 4.5" finished squares'
                ),
                fabric_ids=charm_fabrics,
            )
        )

    if layer_count >= 4:
        cols, rows = _grid_for_count(layer_count)
        block_in = 9.5  # 10" layer cake square finishes at 9.5"
        qw, qh = round(cols * block_in, 1), round(rows * block_in, 1)
        plans.append(
            PrecutQuiltPlan(
                title=f'Layer Cake Big-Block Quilt ({qw:.0f}" × {qh:.0f}")',
                precut_label='10" Layer Cake Squares',
                available_pieces=layer_count,
                cols=cols,
                rows=rows,
                cell_size_in=block_in,
                quilt_width_in=qw,
                quilt_height_in=qh,
                summary=(
                    f'{layer_count} layer cake squares → {cols}×{rows} grid of '
                    f'9.5" finished blocks (or {layer_count * 2} HSTs)'
                ),
                fabric_ids=layer_fabrics,
            )
        )

    if jelly_count >= 8:
        # 2.5" x 42" strips finish at 2.0" tall; 4-strip rail fence blocks finish at 8"x8"
        blocks = max(4, (jelly_count * 40) // 32)
        cols, rows = _grid_for_count(blocks)
        block_in = 8.0
        qw, qh = round(cols * block_in, 1), round(rows * block_in, 1)
        plans.append(
            PrecutQuiltPlan(
                title=f'Jelly Roll Rail Fence / Strip Quilt ({qw:.0f}" × {qh:.0f}")',
                precut_label='2.5" × 42" Jelly Roll Strips',
                available_pieces=jelly_count,
                cols=cols,
                rows=rows,
                cell_size_in=block_in,
                quilt_width_in=qw,
                quilt_height_in=qh,
                summary=(
                    f'{jelly_count} strips → {cols}×{rows} grid of 8" finished Rail Fence blocks'
                ),
                fabric_ids=jelly_fabrics,
            )
        )

    if fq_count >= 4:
        # Each 18"x22" Fat Quarter yields ~2 full 10" or 12" pieced blocks
        blocks = fq_count * 2
        cols, rows = _grid_for_count(blocks)
        block_in = 10.0
        qw, qh = round(cols * block_in, 1), round(rows * block_in, 1)
        plans.append(
            PrecutQuiltPlan(
                title=f'Fat Quarter Sampler ({qw:.0f}" × {qh:.0f}")',
                precut_label='18" × 22" Fat Quarters',
                available_pieces=fq_count,
                cols=cols,
                rows=rows,
                cell_size_in=block_in,
                quilt_width_in=qw,
                quilt_height_in=qh,
                summary=(
                    f'{fq_count} fat quarters → {cols}×{rows} grid of 10" finished quilt blocks'
                ),
                fabric_ids=fq_fabrics,
            )
        )

    return plans
