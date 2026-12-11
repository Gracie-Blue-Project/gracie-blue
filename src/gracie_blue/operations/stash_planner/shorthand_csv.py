from __future__ import annotations

import csv
import io
import re
from collections.abc import Sequence
from dataclasses import dataclass

from gracie_blue.models import (
    STASH_CUT_KINDS,
    Fabric,
    StashCutKind,
    StashItem,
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
