"""Width-of-Fabric (WOF) strip cutting plans & Jelly-Roll/Honeybun estimators for StripGrid."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from gracie_blue.geometry import StripGrid, create_grid_geometry
from gracie_blue.models import GridLayer, QuiltDocument, RectBounds, StripCutMode
from gracie_blue.operations.recolor import resolve_patch_fabric


def _round_eighth_yard(yards: float) -> float:
    if yards <= 0.0:
        return 0.0
    return math.ceil(yards * 8.0 - 1e-9) / 8.0


def _round_up_eighth_inch(inches: float) -> float:
    if inches <= 0.0:
        return 0.0
    return max(0.125, math.ceil(inches * 8.0 - 1e-9) / 8.0)


def _pack_lengths_into_wof_strips(
    lengths_in: list[float],
    usable_wof_in: float,
    *,
    seam_allowance_in: float = 0.25,
) -> int:
    """Pack or piece cut strip lengths onto usable WOF strips."""
    if not lengths_in:
        return 0
    cap = max(12.0, float(usable_wof_in))
    sa = max(0.0, float(seam_allowance_in))
    if any(float(ln) > cap for ln in lengths_in):
        # Pool end-to-end piecing across all strips of this cut width
        total_len = sum(max(0.25, float(ln)) for ln in lengths_in)
        if total_len <= cap:
            return 1
        eff_join = max(12.0, cap - 2.0 * sa)
        return 1 + math.ceil((total_len - cap) / eff_join)

    pieces = sorted((max(0.25, float(ln)) for ln in lengths_in), reverse=True)
    bins: list[float] = []
    for piece_len in pieces:
        placed = False
        for idx, used in enumerate(bins):
            if used + piece_len <= cap + 1e-6:
                bins[idx] = used + piece_len
                placed = True
                break
        if not placed:
            bins.append(piece_len)
    return len(bins)


@dataclass(frozen=True)
class StripCutGroup:
    """Sub-cut WOF strip requirements for one cut width on one fabric."""

    cut_width_in: float
    finished_width_in: float
    piece_count: int
    piece_lengths_cut_in: list[float] = field(default_factory=list)
    total_linear_in: float = 0.0
    wof_strips_needed: int = 0
    jelly_roll_strips_equiv: int = 0
    yardage_yd: float = 0.0
    cut_mode: StripCutMode = "pieced_wof"


@dataclass(frozen=True)
class FabricStripCutPlan:
    """Per-fabric Width-of-Fabric strip cutting breakdown across StripGrid layers."""

    fabric_id: str
    fabric_name: str
    color_hex: str
    groups: list[StripCutGroup] = field(default_factory=list)
    total_pieces: int = 0
    total_wof_strips: int = 0
    total_yardage_yd: float = 0.0


def compute_strip_cut_plan(
    doc: QuiltDocument,
    *,
    wof_in: float = 42.0,
    usable_wof_trim_in: float = 2.0,
    seam_allowance_in: float | None = None,
    include_hidden: bool = False,
) -> list[FabricStripCutPlan]:
    """Compute exact WOF strip cutting counts & yardage across all visible StripGrid layers."""
    sa = max(
        0.0,
        float(seam_allowance_in if seam_allowance_in is not None else doc.seam_allowance_in),
    )
    trim = max(0.0, float(usable_wof_trim_in))
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)

    # Map: fabric_id -> (cut_width_rounded, cut_mode) -> (finished_width, list[cut_length_in])
    buckets: dict[str, dict[tuple[float, StripCutMode], tuple[float, list[float]]]] = defaultdict(
        dict
    )

    for layer in doc.layers:
        if not include_hidden and not layer.visible:
            continue
        if not isinstance(layer, GridLayer) or layer.grid_spec.grid_type != "strip":
            continue
        geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
        if not isinstance(geom, StripGrid):
            continue
        cmode = layer.grid_spec.strip_cut_mode
        for cell_key in geom.all_cell_keys():
            placement = layer.cells.get(cell_key)
            if placement is None:
                continue
            block = doc.blocks.get(placement.block_key)
            if block is not None and len(block.patches) > 1:
                # Multi-patch block on a strip grid: count patches using block patch lookup
                fin_w, fin_l = geom.cell_dimensions_in(cell_key)
                for patch in block.patches:
                    fab_id = resolve_patch_fabric(doc, layer, cell_key, patch.patch_index)
                    if not fab_id or fab_id not in doc.fabrics:
                        continue
                    xs = [p[0] for p in patch.points]
                    ys = [p[1] for p in patch.points]
                    pw = fin_w * max(1e-3, max(ys) - min(ys))
                    pl = fin_l * max(1e-3, max(xs) - min(xs))
                    cut_w = _round_up_eighth_inch(pw + 2.0 * sa)
                    cut_l = _round_up_eighth_inch(pl + 2.0 * sa)
                    b_key = (cut_w, cmode)
                    entry = buckets[fab_id].get(b_key)
                    if entry is None:
                        buckets[fab_id][b_key] = (round(pw, 3), [cut_l])
                    else:
                        entry[1].append(cut_l)
                continue
            fab_id = resolve_patch_fabric(doc, layer, cell_key, 0)
            if not fab_id or fab_id not in doc.fabrics:
                continue
            fin_w, fin_l = geom.cell_dimensions_in(cell_key)
            cut_w = _round_up_eighth_inch(fin_w + 2.0 * sa)
            cut_l = _round_up_eighth_inch(fin_l + 2.0 * sa)
            b_key = (cut_w, cmode)
            entry = buckets[fab_id].get(b_key)
            if entry is None:
                buckets[fab_id][b_key] = (round(fin_w, 3), [cut_l])
            else:
                entry[1].append(cut_l)

    plans: list[FabricStripCutPlan] = []
    usable_wof = max(12.0, float(wof_in) - trim)
    for fab_id in sorted(buckets.keys(), key=lambda fid: doc.fabrics[fid].name.lower()):
        fab = doc.fabrics[fab_id]
        fab_usable = max(12.0, float(fab.width_in if fab.width_in > 0 else wof_in) - trim)
        eff_wof = min(usable_wof, fab_usable) if wof_in != 42.0 else fab_usable

        groups: list[StripCutGroup] = []
        total_linear_yd_raw = 0.0
        for cut_w, cmode in sorted(buckets[fab_id].keys()):
            fin_w, lengths = buckets[fab_id][(cut_w, cmode)]
            if cmode == "continuous":
                if cut_w > eff_wof:
                    # Requires multi-panel piecing across width
                    panels = 1 + math.ceil((cut_w - eff_wof) / max(1.0, eff_wof - 2.0 * sa))
                    linear_in = sum(lengths) * panels
                    wof_strips = 0
                else:
                    per_w = max(1, int(eff_wof // cut_w))
                    s_lengths = sorted(lengths, reverse=True)
                    linear_in = sum(
                        max(s_lengths[i : i + per_w]) for i in range(0, len(s_lengths), per_w)
                    )
                    # Bolt runs are lengthwise cuts, not cross-cut WOF strips
                    wof_strips = 0
                jr_equiv = 0
                raw_yd = linear_in / 36.0
            else:
                wof_strips = _pack_lengths_into_wof_strips(
                    lengths, eff_wof, seam_allowance_in=sa
                )
                jr_equiv = wof_strips if abs(cut_w - 2.5) <= 0.06 else 0
                raw_yd = (wof_strips * cut_w) / 36.0
            total_linear_yd_raw += raw_yd
            groups.append(
                StripCutGroup(
                    cut_width_in=cut_w,
                    finished_width_in=fin_w,
                    piece_count=len(lengths),
                    piece_lengths_cut_in=sorted(lengths, reverse=True),
                    total_linear_in=round(sum(lengths), 2),
                    wof_strips_needed=wof_strips,
                    jelly_roll_strips_equiv=jr_equiv,
                    yardage_yd=_round_eighth_yard(raw_yd),
                    cut_mode=cmode,
                )
            )
        plans.append(
            FabricStripCutPlan(
                fabric_id=fab_id,
                fabric_name=fab.name,
                color_hex=fab.color_hex,
                groups=groups,
                total_pieces=sum(g.piece_count for g in groups),
                total_wof_strips=sum(g.wof_strips_needed for g in groups),
                total_yardage_yd=_round_eighth_yard(total_linear_yd_raw),
            )
        )
    return plans
