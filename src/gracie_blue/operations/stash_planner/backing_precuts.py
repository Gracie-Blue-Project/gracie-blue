from __future__ import annotations

import math
from dataclasses import dataclass, field

from gracie_blue.models import (
    Fabric,
    StashItem,
)
from gracie_blue.storage.library import LibraryRepository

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

        # Check for single-piece seamless wideback cut first (MUST be a single continuous cut)
        best_wide_cut: StashItem | None = None
        best_wide_len_in = 0.0
        req_wide_len_in = long_dim
        for c in cuts:
            cut_w = c.width_in
            cut_l = c.length_in * c.quantity if c.cut_kind == "yardage" else c.length_in
            if cut_w >= long_dim and cut_l >= short_dim:
                if best_wide_cut is None or cut_l > best_wide_len_in:
                    best_wide_cut = c
                    best_wide_len_in = cut_l
                    req_wide_len_in = short_dim
            elif cut_w >= short_dim and cut_l >= long_dim:
                if best_wide_cut is None or cut_l > best_wide_len_in:
                    best_wide_cut = c
                    best_wide_len_in = cut_l
                    req_wide_len_in = long_dim

        if best_wide_cut is not None:
            req_yd = math.ceil((req_wide_len_in / 36.0) * 8.0 - 1e-9) / 8.0
            on_hand_yd = round(best_wide_len_in / 36.0, 2)
            suff = best_wide_len_in + 1e-6 >= req_wide_len_in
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
                            f'{best_wide_cut.width_in:.0f}" WOF '
                            f"({on_hand_yd:.2f} / {req_yd:.2f} yd)"
                        ),
                    )
                )
            continue

        # Standard pieced backing (group cuts of matching width >= 36" WOF; 1/2" backing seam)
        yardage_cuts = [c for c in cuts if c.width_in >= 36.0]
        if not yardage_cuts:
            continue
        by_wof: dict[int, list[StashItem]] = {}
        for c in yardage_cuts:
            by_wof.setdefault(round(c.width_in), []).append(c)

        best_candidate: BackingStashCandidate | None = None
        for _, wof_cuts in sorted(by_wof.items(), key=lambda kv: -kv[0]):
            wof = min(c.width_in for c in wof_cuts)
            usable = max(12.0, wof - 2.0)
            eff_panel = max(1.0, usable - 1.0)  # 1/2" backing seam = 1.0" width loss per join

            panels_v = (
                1 if short_dim <= usable else 1 + math.ceil((short_dim - usable) / eff_panel)
            )
            len_v_in = panels_v * long_dim
            panels_h = (
                1 if long_dim <= usable else 1 + math.ceil((long_dim - usable) / eff_panel)
            )
            len_h_in = panels_h * short_dim

            if len_v_in <= len_h_in:
                panels, panel_len, req_in = panels_v, long_dim, len_v_in
            else:
                panels, panel_len, req_in = panels_h, short_dim, len_h_in

            # Count how many full-length panels can actually be cut from matching-width cuts
            usable_panel_count = sum(
                int((c.length_in * c.quantity) // panel_len)
                if c.cut_kind == "yardage"
                else int(c.length_in // panel_len) * c.quantity
                for c in wof_cuts
            )
            req_yd = math.ceil((req_in / 36.0) * 8.0 - 1e-9) / 8.0
            on_hand_yd = round(sum(c.length_in * c.quantity for c in wof_cuts) / 36.0, 2)
            suff = usable_panel_count >= panels and (on_hand_yd + 1e-6) >= (req_in / 36.0)
            cand = BackingStashCandidate(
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
            if best_candidate is None or (cand.is_sufficient and not best_candidate.is_sufficient):
                best_candidate = cand

        if best_candidate is None or (
            not best_candidate.is_sufficient and not include_insufficient
        ):
            continue
        results.append(best_candidate)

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
