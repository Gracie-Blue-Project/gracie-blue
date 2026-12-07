from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from gracie_blue.models import QuiltDocument, StashTransaction
from gracie_blue.operations.yardage import (
    QuiltYardageReport,
    format_yardage_fraction,
    round_up_eighth_yard,
)
from gracie_blue.storage.library import LibraryRepository

StashCoverageStatus = Literal["sufficient", "short", "not_owned", "unlinked"]

STASH_STATUS_LABELS: dict[StashCoverageStatus, str] = {
    "sufficient": "Sufficient",
    "short": "Short",
    "not_owned": "Not Owned",
    "unlinked": "Not in Library",
}


@dataclass(frozen=True)
class FabricStashComparison:
    """Comparison of a quilt fabric's needed yardage against personal stash inventory."""

    fabric_id: str
    source_library_id: int | None
    fabric_name: str
    color_hex: str
    width_in: float
    needed_yards: float
    on_hand_yards: float
    shortfall_yards: float
    status: StashCoverageStatus
    cuts_summary: str = ""


@dataclass(frozen=True)
class StashCrossCheckReport:
    """Full Yardage-to-Stash cross-check report and Shopping List builder."""

    quilt_name: str
    items: list[FabricStashComparison] = field(default_factory=list)
    total_needed_yards: float = 0.0
    total_on_hand_used_yards: float = 0.0
    total_shortfall_yards: float = 0.0

    def item_by_fabric_id(self, fabric_id: str) -> FabricStashComparison:
        for item in self.items:
            if item.fabric_id == fabric_id:
                return item
        raise KeyError(f"Fabric {fabric_id!r} not in stash comparison report.")

    def shopping_items(self) -> list[FabricStashComparison]:
        """Return only fabrics that have a positive shortfall to purchase."""
        return [item for item in self.items if item.shortfall_yards > 1e-6]

    def deductible_yards_by_library_id(self) -> dict[int, float]:
        """Map library fabric ID -> yardage to deduct (capped at available stash)."""
        deductions: dict[int, float] = {}
        for item in self.items:
            if item.source_library_id is not None and item.on_hand_yards > 1e-6:
                usable = min(item.needed_yards, item.on_hand_yards)
                if usable > 1e-6:
                    deductions[item.source_library_id] = (
                        deductions.get(item.source_library_id, 0.0) + usable
                    )
        return deductions

    def format_shopping_list_text(self) -> str:
        """Render a clean Shopping List containing only missing fabric yardage."""
        to_buy = self.shopping_items()
        lines = [
            f"Gracie Blue Shopping List — {self.quilt_name}",
            "=" * 64,
        ]
        if not to_buy:
            lines.append("All quilt top fabrics are covered by your personal stash!")
            return "\n".join(lines)

        for item in to_buy:
            on_hand_str = (
                f"{item.on_hand_yards:.2f} yd on hand"
                if item.on_hand_yards > 1e-6
                else "none in stash"
            )
            lines.append(
                f"[ ] {item.fabric_name} ({item.color_hex}, {item.width_in:.0f}\" WOF) — "
                f"Buy {format_yardage_fraction(item.shortfall_yards)} "
                f"(Need {format_yardage_fraction(item.needed_yards)}, {on_hand_str})"
            )
        lines.append("-" * 64)
        lines.append(
            f"Total to Buy: {format_yardage_fraction(self.total_shortfall_yards)} "
            f"across {len(to_buy)} fabric(s)"
        )
        return "\n".join(lines)


def _resolve_library_fabric_id(
    doc: QuiltDocument,
    fabric_id: str,
    repo: LibraryRepository,
) -> int | None:
    fab = doc.fabrics.get(fabric_id)
    if fab is None:
        return None
    if fab.source_library_id is not None and repo.get_fabric(fab.source_library_id) is not None:
        return fab.source_library_id
    # Graceful fallback for older or shared .gracie files: match by exact name
    matches = repo.query_fabrics(search=fab.name, limit=25)
    for cand in matches:
        if cand.name.lower() == fab.name.lower() and cand.source_library_id is not None:
            return cand.source_library_id
    return None


def compare_yardage_with_stash(
    doc: QuiltDocument,
    report: QuiltYardageReport,
    repo: LibraryRepository,
) -> StashCrossCheckReport:
    """Compare each fabric in a QuiltYardageReport against personal stash inventory."""
    items: list[FabricStashComparison] = []
    total_needed = 0.0
    total_covered = 0.0
    total_shortfall = 0.0

    for entry in report.entries:
        lib_id = _resolve_library_fabric_id(doc, entry.fabric_id, repo)
        needed = entry.recommended_yards
        total_needed += needed

        if lib_id is None:
            shortfall = round_up_eighth_yard(needed)
            total_shortfall += shortfall
            items.append(
                FabricStashComparison(
                    fabric_id=entry.fabric_id,
                    source_library_id=None,
                    fabric_name=entry.fabric_name,
                    color_hex=entry.color_hex,
                    width_in=entry.width_in,
                    needed_yards=needed,
                    on_hand_yards=0.0,
                    shortfall_yards=shortfall,
                    status="unlinked",
                    cuts_summary="",
                )
            )
            continue

        cuts = repo.list_stash_items(fabric_id=lib_id, include_empty=False)
        on_hand = sum(c.equivalent_yards(reference_wof_in=entry.width_in) for c in cuts)
        cuts_summary = "; ".join(c.display_summary() for c in cuts[:3])
        if len(cuts) > 3:
            cuts_summary += f" (+{len(cuts) - 3} more)"

        if on_hand + 1e-6 >= needed:
            status: StashCoverageStatus = "sufficient"
            shortfall = 0.0
            total_covered += needed
        elif on_hand <= 1e-6:
            status = "not_owned"
            shortfall = round_up_eighth_yard(needed)
            total_shortfall += shortfall
        else:
            status = "short"
            shortfall = round_up_eighth_yard(max(0.0, needed - on_hand))
            total_covered += on_hand
            total_shortfall += shortfall

        items.append(
            FabricStashComparison(
                fabric_id=entry.fabric_id,
                source_library_id=lib_id,
                fabric_name=entry.fabric_name,
                color_hex=entry.color_hex,
                width_in=entry.width_in,
                needed_yards=needed,
                on_hand_yards=round(on_hand, 3),
                shortfall_yards=shortfall,
                status=status,
                cuts_summary=cuts_summary,
            )
        )

    return StashCrossCheckReport(
        quilt_name=report.quilt_name,
        items=items,
        total_needed_yards=round(total_needed, 3),
        total_on_hand_used_yards=round(total_covered, 3),
        total_shortfall_yards=round(total_shortfall, 3),
    )


def deduct_quilt_from_stash(
    doc: QuiltDocument,
    report: QuiltYardageReport,
    repo: LibraryRepository,
) -> tuple[str, list[StashTransaction]]:
    """Deduct all available quilt fabric yardage from stash with one reversible batch_id."""
    comparison = compare_yardage_with_stash(doc, report, repo)
    deductions = comparison.deductible_yards_by_library_id()
    if not deductions:
        return ("", [])
    return repo.deduct_project_from_stash(doc.name, deductions)
