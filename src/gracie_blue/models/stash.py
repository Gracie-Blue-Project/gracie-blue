from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

StashCutKind = Literal[
    "yardage",
    "half_yard",
    "fat_quarter",
    "fat_eighth",
    "precut",
    "remnant",
]

STASH_CUT_KINDS: tuple[StashCutKind, ...] = (
    "yardage",
    "half_yard",
    "fat_quarter",
    "fat_eighth",
    "precut",
    "remnant",
)

StashTransactionReason = Literal["added", "project_cut", "adjustment", "reverted"]

STASH_CUT_LABELS: dict[StashCutKind, str] = {
    "yardage": "Yardage",
    "half_yard": "Half Yard",
    "fat_quarter": "Fat Quarter",
    "fat_eighth": "Fat Eighth",
    "precut": "Pre-Cut",
    "remnant": "Remnant",
}

# (preset_label, cut_kind, width_in, length_in)
STASH_CUT_PRESETS: tuple[tuple[str, StashCutKind, float, float], ...] = (
    ('Yardage — 1 yd (42" WOF)', "yardage", 42.0, 36.0),
    ('Yardage — 2 yd (42" WOF)', "yardage", 42.0, 72.0),
    ('Wideback — 1 yd (108" WOF)', "yardage", 108.0, 36.0),
    ('Half Yard (18" × 42" WOF)', "half_yard", 42.0, 18.0),
    ('Fat Quarter (18" × 22")', "fat_quarter", 22.0, 18.0),
    ('Fat Eighth (9" × 22")', "fat_eighth", 22.0, 9.0),
    ('Jelly Roll Strip (2.5" × 42")', "precut", 42.0, 2.5),
    ('Layer Cake Square (10" × 10")', "precut", 10.0, 10.0),
    ('Charm Square (5" × 5")', "precut", 5.0, 5.0),
    ('Custom Remnant (12" × 18")', "remnant", 18.0, 12.0),
)


@dataclass
class StashItem:
    """Physical fabric cut owned in the user's personal stash (stored in library.db)."""

    fabric_id: int
    cut_kind: StashCutKind = "yardage"
    width_in: float = 42.0
    length_in: float = 36.0
    quantity: int = 1
    location: str = ""
    prewashed: bool = False
    notes: str = ""
    id: int | None = None
    updated_at: str | None = None

    def __post_init__(self) -> None:
        if self.cut_kind not in STASH_CUT_KINDS:
            raise ValueError(f"Unsupported stash cut_kind: {self.cut_kind!r}.")
        if self.width_in <= 0.0:
            raise ValueError("Stash width_in must be positive.")
        if self.length_in < 0.0:
            raise ValueError("Stash length_in must be non-negative.")
        if self.quantity < 0:
            raise ValueError("Stash quantity must be non-negative.")

    @property
    def total_area_sq_in(self) -> float:
        return self.width_in * self.length_in * float(self.quantity)

    @property
    def is_available(self) -> bool:
        return self.quantity > 0 and self.length_in > 1e-6

    def equivalent_yards(self, reference_wof_in: float = 42.0) -> float:
        """Convert this cut's total area into equivalent yards at reference_wof_in."""
        ref_wof = max(1.0, float(reference_wof_in))
        return self.total_area_sq_in / (ref_wof * 36.0)

    def display_summary(self) -> str:
        qty_prefix = f"{self.quantity} × " if self.quantity != 1 else ""
        if self.cut_kind == "yardage":
            yds = self.length_in / 36.0
            return f'{qty_prefix}{yds:.2f} yd ({self.width_in:.0f}" WOF)'
        label = STASH_CUT_LABELS.get(self.cut_kind, self.cut_kind)
        return f'{qty_prefix}{label} ({self.length_in:.1f}" × {self.width_in:.1f}")'


@dataclass
class StashTransaction:
    """Audit log entry for stash additions, reversible project deductions, and adjustments."""

    fabric_id: int
    delta_length_in: float
    reason: StashTransactionReason
    stash_item_id: int | None = None
    project_name: str = ""
    notes: str = ""
    batch_id: str | None = None
    reverted: bool = False
    revert_payload_json: str | None = None
    id: int | None = None
    created_at: str | None = None
