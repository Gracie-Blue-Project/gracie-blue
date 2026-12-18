from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from gracie_blue.geometry.block_builder import polygon_signed_area
from gracie_blue.geometry.borders import (
    analyze_shaped_border,
    build_border_pieces,
    outermost_shaped_border_layer,
)
from gracie_blue.geometry.fpp import world_fpp_piece_polygons
from gracie_blue.geometry.grid import (
    build_sashing_pieces,
    cell_placement_polygon,
    create_grid_geometry,
    map_patch_to_cell,
)
from gracie_blue.models import (
    BORDER_EDGE_SHAPE_LABELS,
    BackgroundLayer,
    BorderLayer,
    FPPLayer,
    FreeformLayer,
    GridLayer,
    Point,
    QuiltDocument,
    RectBounds,
    StripCutMode,
)
from gracie_blue.operations.recolor import (
    resolve_floating_patch_fabric,
    resolve_patch_fabric,
)
from gracie_blue.operations.strip_cutting import (
    FabricStripCutPlan,
    compute_strip_cut_plan,
)

DEFAULT_WASTE_FACTOR = 1.15
DEFAULT_USABLE_WOF_TRIM_IN = 2.0
DEFAULT_BACKING_OVERAGE_IN = 8.0
DEFAULT_BINDING_STRIP_WIDTH_IN = 2.5
DEFAULT_BINDING_OVERAGE_IN = 12.0


def round_up_eighth_yard(yards: float) -> float:
    """Round yardage up to the nearest 1/8 yard (0.125 yd)."""
    if yards <= 0.0:
        return 0.0
    return math.ceil(yards * 8.0 - 1e-9) / 8.0


def format_yardage_fraction(yards: float) -> str:
    """Format a 1/8-yard multiple cleanly (e.g., 1.375 -> '1 3/8 yd')."""
    if yards <= 0.0:
        return "0 yd"
    eighths = round(yards * 8.0)
    whole, rem = divmod(eighths, 8)
    frac_map = {
        0: "",
        1: "1/8",
        2: "1/4",
        3: "3/8",
        4: "1/2",
        5: "5/8",
        6: "3/4",
        7: "7/8",
    }
    frac = frac_map[rem]
    if whole > 0 and frac:
        return f"{whole} {frac} yd"
    if whole > 0:
        return f"{whole} yd"
    return f"{frac} yd"


def min_bounding_box_dimensions(points: list[Point]) -> tuple[float, float]:
    """Return (short_side, long_side) of the minimum-area bounding box for a polygon."""
    if len(points) < 3:
        return (0.0, 0.0)

    angles: set[float] = {0.0}
    n = len(points)
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        dx = x1 - x0
        dy = y1 - y0
        if math.hypot(dx, dy) > 1e-9:
            angles.add(round(math.atan2(dy, dx) % (math.pi / 2.0), 4))

    best_area = float("inf")
    best_dims = (0.0, 0.0)
    for angle in angles:
        cos_a = math.cos(-angle)
        sin_a = math.sin(-angle)
        xs = [px * cos_a - py * sin_a for px, py in points]
        ys = [px * sin_a + py * cos_a for px, py in points]
        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        area = w * h
        if area < best_area:
            best_area = area
            best_dims = (min(w, h), max(w, h))
    return best_dims


@dataclass(frozen=True)
class CuttingGroup:
    """Grouped cut-piece dimensions for a fabric's cutting list."""

    cut_width_in: float
    cut_height_in: float
    count: int
    sources: tuple[str, ...] = ()
    cut_mode: StripCutMode = "pieced_wof"

    @property
    def label(self) -> str:
        suffix = " [cont.]" if self.cut_mode == "continuous" else ""
        return f'{self.count} × ({self.cut_width_in:.2f}" × {self.cut_height_in:.2f}"){suffix}'


@dataclass(frozen=True)
class FabricYardageEntry:
    """Yardage and cutting summary for a single fabric across the quilt."""

    fabric_id: str
    fabric_name: str
    color_hex: str
    width_in: float
    usable_wof_in: float
    piece_count: int
    finished_area_sq_in: float
    cut_area_sq_in: float
    linear_inches: float
    exact_yards: float
    recommended_yards: float
    cutting_groups: list[CuttingGroup] = field(default_factory=list)


@dataclass(frozen=True)
class OnPointSettingTriangleSpec:
    """Exact straight-of-grain oversized cutting specs for On-Point setting & corner triangles."""

    layer_name: str
    finished_block_in: float
    side_triangle_count: int
    side_squares_to_cut: int
    side_square_cut_in: float
    corner_triangle_count: int
    corner_squares_to_cut: int
    corner_square_cut_in: float

    @property
    def summary_line(self) -> str:
        def _fmt_in(val: float) -> str:
            return f"{val:.3f}".rstrip("0").rstrip(".") + '"'

        return (
            f"{self.layer_name} ({_fmt_in(self.finished_block_in)} blocks): "
            f"Side Setting = cut {self.side_squares_to_cut} square(s) at "
            f"{_fmt_in(self.side_square_cut_in)} "
            f"(cut diagonally ×2 → {self.side_triangle_count} pcs); "
            f"Corners = cut {self.corner_squares_to_cut} square(s) at "
            f"{_fmt_in(self.corner_square_cut_in)} "
            f"(cut diagonally ×1 → {self.corner_triangle_count} pcs)"
        )


def _round_up_eighth_inch(inches: float) -> float:
    return math.ceil(inches * 8.0 - 1e-9) / 8.0


def compute_on_point_setting_triangles(
    layer: GridLayer,
    *,
    seam_allowance_in: float = 0.25,
    canvas_bounds: RectBounds | None = None,
) -> OnPointSettingTriangleSpec:
    """Compute oversized straight-of-grain cutting sizes for On-Point setting & corner triangles.

    Standard quilting formulas (straight of grain on the outer quilt edges):
      - Side setting triangles (QST — square cut diagonally twice, 4 per square):
        ``finished_block * sqrt(2) + 5 * seam_allowance`` (at 1/4" SA: ``B * sqrt(2) + 1.25"``)
      - Corner setting triangles (HST — square cut diagonally once, 2 per square):
        ``finished_block / sqrt(2) + 3.5 * seam_allowance`` (at 1/4" SA: ``B / sqrt(2) + 0.875"``)
    """
    spec = layer.grid_spec
    b_in = max(0.5, float(spec.cell_width_in))
    sa = max(0.0, float(seam_allowance_in))
    diag = b_in * math.sqrt(2.0)

    side_cut = _round_up_eighth_inch(diag + 5.0 * sa)
    corner_cut = _round_up_eighth_inch((b_in / math.sqrt(2.0)) + 3.5 * sa)

    bounds = (
        canvas_bounds
        if canvas_bounds is not None and canvas_bounds.width > 0 and canvas_bounds.height > 0
        else RectBounds(
            spec.origin_x_in,
            spec.origin_y_in,
            spec.clip_width_in or (spec.cols * diag),
            spec.clip_height_in or (spec.rows * diag),
        )
    )
    across_w = max(1, round(bounds.width / diag))
    across_h = max(1, round(bounds.height / diag))
    # Perimeter setting triangles: 2*(across_w - 1) top/bottom + 2*(across_h - 1) left/right
    side_count = max(4, 2 * max(1, across_w - 1) + 2 * max(1, across_h - 1))
    side_squares = max(1, math.ceil(side_count / 4))
    corner_count = 4
    corner_squares = 2  # 2 squares cut diagonally once = 4 straight-of-grain corners

    return OnPointSettingTriangleSpec(
        layer_name=layer.name,
        finished_block_in=round(b_in, 2),
        side_triangle_count=side_count,
        side_squares_to_cut=side_squares,
        side_square_cut_in=side_cut,
        corner_triangle_count=corner_count,
        corner_squares_to_cut=corner_squares,
        corner_square_cut_in=corner_cut,
    )


@dataclass(frozen=True)
class QuiltYardageReport:
    """Complete quilt top, backing, and binding yardage estimate."""

    quilt_name: str
    quilt_width_in: float
    quilt_height_in: float
    seam_allowance_in: float
    waste_factor: float
    entries: list[FabricYardageEntry]
    unassigned_piece_count: int
    total_piece_count: int
    total_recommended_yards: float
    backing_width_in: float
    backing_height_in: float
    backing_yards: float
    binding_strips: int
    binding_strip_width_in: float
    binding_yards: float
    binding_is_bias: bool = False
    binding_perimeter_in: float = 0.0
    binding_edge_shape: str = "straight"
    setting_triangle_specs: list[OnPointSettingTriangleSpec] = field(default_factory=list)
    strip_cut_plans: list[FabricStripCutPlan] = field(default_factory=list)
    size_warnings: list[str] = field(default_factory=list)

    def entry_by_fabric_id(self, fabric_id: str) -> FabricYardageEntry:
        for entry in self.entries:
            if entry.fabric_id == fabric_id:
                return entry
        raise KeyError(f"Fabric {fabric_id!r} not present in yardage report.")

    def format_text_report(self) -> str:
        """Render a clean plain-text yardage and cutting list suitable for copying."""
        lines = [
            f"Gracie Blue Yardage & Cutting Report — {self.quilt_name}",
            (
                f'Quilt Size: {self.quilt_width_in:.2f}" × {self.quilt_height_in:.2f}" | '
                f'Seam Allowance: {self.seam_allowance_in:.2f}" | '
                f"Waste Buffer: {(self.waste_factor - 1.0) * 100.0:.0f}%"
            ),
            "=" * 72,
        ]
        if not self.entries:
            lines.append("No fabric pieces assigned yet.")
        else:
            for entry in self.entries:
                lines.append(
                    f"{entry.fabric_name} ({entry.color_hex}, WOF {entry.width_in:.0f}\"): "
                    f"{format_yardage_fraction(entry.recommended_yards)} "
                    f"(exact {entry.exact_yards:.2f} yd, {entry.piece_count} pcs)"
                )
                for grp in entry.cutting_groups[:6]:
                    src = f" [{', '.join(grp.sources)}]" if grp.sources else ""
                    lines.append(f"    • {grp.label}{src}")
                if len(entry.cutting_groups) > 6:
                    lines.append(f"    • ... and {len(entry.cutting_groups) - 6} more sizes")
        lines.append("-" * 72)
        lines.append(
            f"Quilt Top Total: {format_yardage_fraction(self.total_recommended_yards)} "
            f"({self.total_piece_count} pieces)"
        )
        if self.unassigned_piece_count > 0:
            lines.append(f"Unassigned Pieces: {self.unassigned_piece_count}")
        lines.append(
            f'Backing ({self.backing_width_in:.1f}" × {self.backing_height_in:.1f}", 42" WOF): '
            f"{format_yardage_fraction(self.backing_yards)}"
        )
        if self.binding_is_bias:
            shape_lbl = BORDER_EDGE_SHAPE_LABELS.get(
                self.binding_edge_shape,  # type: ignore[arg-type]
                self.binding_edge_shape,
            )
            lines.append(
                f"Bias Binding Required ({shape_lbl}, curved perimeter "
                f'{self.binding_perimeter_in:.1f}", {self.binding_strips} bias strips × '
                f'{self.binding_strip_width_in:.1f}"): '
                f"{format_yardage_fraction(self.binding_yards)}"
            )
        else:
            lines.append(
                f'Binding ({self.binding_strips} strips × {self.binding_strip_width_in:.1f}" WOF): '
                f"{format_yardage_fraction(self.binding_yards)}"
            )
        if self.setting_triangle_specs:
            lines.append("-" * 72)
            lines.append("On-Point Setting & Corner Triangles (Straight-of-Grain Oversized):")
            for st in self.setting_triangle_specs:
                lines.append(f"  • {st.summary_line}")
        if self.strip_cut_plans:
            lines.append("-" * 72)
            lines.append("Strip Quilt WOF Cutting Plan:")
            for plan in self.strip_cut_plans:
                lines.append(
                    f"  {plan.fabric_name}: {plan.total_wof_strips} WOF strip(s) "
                    f"({plan.total_yardage_yd:.3f} yd)"
                )
                for grp in plan.groups:
                    jr_note = (
                        f" (~{grp.jelly_roll_strips_equiv} Jelly Roll strip(s))"
                        if grp.jelly_roll_strips_equiv > 0
                        else ""
                    )
                    lines.append(
                        f'    • {grp.cut_width_in:.2f}" cut × '
                        f"{grp.wof_strips_needed} WOF strip(s) "
                        f"[{grp.piece_count} seg(s)]{jr_note}"
                    )
        if self.size_warnings:
            lines.append("-" * 72)
            lines.append("Block Size Advisories:")
            for warn in self.size_warnings:
                lines.append(f"  • {warn}")
        return "\n".join(lines)


@dataclass(frozen=True)
class CutPieceRect:
    """Single cut piece rectangle laid onto a WOF strip in inches."""

    x_in: float
    y_in: float
    width_in: float
    height_in: float
    label: str


@dataclass(frozen=True)
class WofStripLayout:
    """One cross-cut Width-of-Fabric strip and its packed sub-cut pieces."""

    strip_index: int
    y_offset_in: float
    strip_height_in: float
    pieces: list[CutPieceRect] = field(default_factory=list)
    strip_label: str = ""


@dataclass(frozen=True)
class FabricCuttingDiagram:
    """Visual WOF bolt strip-cutting diagram for one fabric in a yardage report."""

    fabric_id: str
    fabric_name: str
    color_hex: str
    wof_in: float
    usable_wof_in: float
    total_linear_in: float
    recommended_yards: float
    strips: list[WofStripLayout] = field(default_factory=list)


def build_wof_cutting_diagram(entry: FabricYardageEntry) -> FabricCuttingDiagram:
    """Lay out optimal WOF cross-cut strips and sub-cut rectangles for visual cutting guides."""
    usable_wof = max(1.0, entry.usable_wof_in)
    strips: list[WofStripLayout] = []
    y_cursor = 0.0
    strip_idx = 0

    # Track pooled pieced long strips so consecutive WOF diagrams match pooled math
    pieced_long_pools: dict[float, float] = defaultdict(float)

    for grp in entry.cutting_groups:
        short_in = min(grp.cut_width_in, grp.cut_height_in)
        long_in = max(grp.cut_width_in, grp.cut_height_in)
        if grp.count <= 0 or short_in <= 0 or long_in <= 0:
            continue

        if grp.cut_mode == "continuous" and long_in > usable_wof:
            per_w = max(1, int(usable_wof // short_in))
            batches = math.ceil(grp.count / per_w)
            for _ in range(batches):
                strip_idx += 1
                strips.append(
                    WofStripLayout(
                        strip_index=strip_idx,
                        y_offset_in=round(y_cursor, 3),
                        strip_height_in=round(long_in, 3),
                        pieces=[
                            CutPieceRect(
                                x_in=round(k * short_in, 3),
                                y_in=round(y_cursor, 3),
                                width_in=round(short_in, 3),
                                height_in=round(min(long_in, usable_wof), 3),
                                label=f'{short_in:.2g}"×{long_in:.2g}" (cont.)',
                            )
                            for k in range(min(per_w, grp.count))
                        ],
                        strip_label=(
                            f"Lengthwise Cut {strip_idx}: {min(per_w, grp.count)} × "
                            f'({short_in:.2f}" × {long_in:.2f}" continuous)'
                        ),
                    )
                )
                y_cursor += long_in
        elif long_in <= usable_wof and not ({"Border", "Strip"} & set(grp.sources)):
            per_a = max(1, int(usable_wof // long_in))
            lin_a = math.ceil(grp.count / per_a) * short_in
            per_b = max(1, int(usable_wof // short_in))
            lin_b = math.ceil(grp.count / per_b) * long_in
            if lin_a <= lin_b:
                strip_h, piece_w, per_strip = short_in, long_in, per_a
            else:
                strip_h, piece_w, per_strip = long_in, short_in, per_b

            remaining = grp.count
            while remaining > 0:
                strip_idx += 1
                take = min(per_strip, remaining)
                pieces = [
                    CutPieceRect(
                        x_in=round(i * piece_w, 3),
                        y_in=round(y_cursor, 3),
                        width_in=round(piece_w, 3),
                        height_in=round(strip_h, 3),
                        label=f'{piece_w:.2g}"×{strip_h:.2g}"',
                    )
                    for i in range(take)
                ]
                strips.append(
                    WofStripLayout(
                        strip_index=strip_idx,
                        y_offset_in=round(y_cursor, 3),
                        strip_height_in=round(strip_h, 3),
                        pieces=pieces,
                        strip_label=(
                            f'Strip {strip_idx}: cut {strip_h:.2f}" × WOF → '
                            f'{take} × ({piece_w:.2f}" × {strip_h:.2f}")'
                        ),
                    )
                )
                y_cursor += strip_h
                remaining -= take
        else:
            pieced_long_pools[short_in] += long_in * grp.count

    for short_in, total_len in sorted(pieced_long_pools.items()):
        eff_join = max(12.0, usable_wof - 0.5)
        strips_needed = (
            1
            if total_len <= usable_wof
            else 1 + math.ceil((total_len - usable_wof) / eff_join)
        )
        for _ in range(strips_needed):
            strip_idx += 1
            strips.append(
                WofStripLayout(
                    strip_index=strip_idx,
                    y_offset_in=round(y_cursor, 3),
                    strip_height_in=round(short_in, 3),
                    pieces=[
                        CutPieceRect(
                            x_in=0.0,
                            y_in=round(y_cursor, 3),
                            width_in=round(usable_wof, 3),
                            height_in=round(short_in, 3),
                            label=f'WOF × {short_in:.2g}" (join)',
                        )
                    ],
                    strip_label=f'Strip {strip_idx}: cut {short_in:.2f}" × WOF (join strip)',
                )
            )
            y_cursor += short_in

    return FabricCuttingDiagram(
        fabric_id=entry.fabric_id,
        fabric_name=entry.fabric_name,
        color_hex=entry.color_hex,
        wof_in=entry.width_in,
        usable_wof_in=usable_wof,
        total_linear_in=round(y_cursor, 2),
        recommended_yards=entry.recommended_yards,
        strips=strips,
    )


def _strip_linear_inches_for_group(
    short_in: float,
    long_in: float,
    count: int,
    usable_wof_in: float,
) -> float:
    """Estimate cross-cut WOF strip linear inches needed for count rectangles."""
    if count <= 0 or short_in <= 0 or long_in <= 0:
        return 0.0
    if long_in <= usable_wof_in:
        # Option A: cut strips of height short_in, placing long_in across WOF
        per_strip_a = max(1, int(usable_wof_in // long_in))
        linear_a = math.ceil(count / per_strip_a) * short_in
        # Option B: cut strips of height long_in, placing short_in across WOF
        per_strip_b = max(1, int(usable_wof_in // short_in))
        linear_b = math.ceil(count / per_strip_b) * long_in
        return min(linear_a, linear_b)

    # Piece is longer than usable WOF (e.g., long border strip): piece across strips
    strips_per_piece = math.ceil(long_in / usable_wof_in)
    return float(strips_per_piece * count) * short_in


def _estimate_backing_yards(
    quilt_w: float,
    quilt_h: float,
    *,
    backing_wof_in: float = 42.0,
    trim_in: float = DEFAULT_USABLE_WOF_TRIM_IN,
    overage_in: float = DEFAULT_BACKING_OVERAGE_IN,
) -> tuple[float, float, float]:
    """Compute backing dimensions (+overage) and minimum 1/8-yard purchase."""
    bw = quilt_w + overage_in
    bh = quilt_h + overage_in
    usable = max(12.0, backing_wof_in - trim_in)

    # Compare vertical seams vs horizontal seams and choose fewer linear inches
    panels_v = max(1, math.ceil(bw / usable))
    linear_v = panels_v * bh

    panels_h = max(1, math.ceil(bh / usable))
    linear_h = panels_h * bw

    best_linear = min(linear_v, linear_h)
    return (bw, bh, round_up_eighth_yard(best_linear / 36.0))


def _estimate_binding(
    quilt_w: float,
    quilt_h: float,
    *,
    binding_wof_in: float = 42.0,
    trim_in: float = DEFAULT_USABLE_WOF_TRIM_IN,
    strip_width_in: float = DEFAULT_BINDING_STRIP_WIDTH_IN,
    overage_in: float = DEFAULT_BINDING_OVERAGE_IN,
) -> tuple[int, float]:
    """Compute number of WOF binding strips and recommended yardage."""
    usable = max(12.0, binding_wof_in - trim_in)
    perimeter = 2.0 * (quilt_w + quilt_h) + overage_in
    strips = max(1, math.ceil(perimeter / usable))
    yards = round_up_eighth_yard((strips * strip_width_in) / 36.0)
    return (strips, yards)


def estimate_yardage(
    doc: QuiltDocument,
    *,
    waste_factor: float = DEFAULT_WASTE_FACTOR,
    usable_wof_trim_in: float = DEFAULT_USABLE_WOF_TRIM_IN,
    include_hidden: bool = False,
) -> QuiltYardageReport:
    """Estimate fabric yardage and cutting groups across all layers in a QuiltDocument."""
    if waste_factor < 1.0:
        raise ValueError("waste_factor must be >= 1.0.")
    if usable_wof_trim_in < 0.0:
        raise ValueError("usable_wof_trim_in must be >= 0.0.")

    sa = max(0.0, doc.seam_allowance_in)
    canvas_bounds = RectBounds(0.0, 0.0, doc.width_in, doc.height_in)

    # Collect (fabric_id | None, polygon_points_in, source_label, strip_cut_mode) for geometry
    collected: list[tuple[str | None, list[Point], str, StripCutMode]] = []
    # Pre-measured (fabric_id | None, area, short_fin, long_fin, source_label, cut_mode)
    premeasured: list[tuple[str | None, float, float, float, str, StripCutMode]] = []
    setting_triangle_specs: list[OnPointSettingTriangleSpec] = []
    size_warnings: list[str] = []
    seen_size_warnings: set[tuple[str, float, float]] = set()

    def _record_block_size_warning(
        block_obj: object,
        w_in: float,
        h_in: float,
        *,
        rotation_deg: float = 0.0,
    ) -> None:
        eff_min = (
            block_obj.effective_min_size_in()  # type: ignore[attr-defined]
            if hasattr(block_obj, "effective_min_size_in")
            else None
        )
        if eff_min is None:
            min_s = getattr(block_obj, "min_size_in", None)
            if min_s is None:
                return
            min_w = min_h = float(min_s)
        else:
            min_w, min_h = eff_min
        rot_swapped = round(rotation_deg / 90.0) % 2 == 1
        eff_w, eff_h = (h_in, w_in) if rot_swapped else (w_in, h_in)
        if eff_w + 1e-4 >= min_w and eff_h + 1e-4 >= min_h:
            return
        name = str(getattr(block_obj, "name", "Block"))
        sig = (name, round(w_in, 2), round(h_in, 2))
        if sig in seen_size_warnings:
            return
        seen_size_warnings.add(sig)
        smallest = (
            block_obj.smallest_piece_at_rect_in(eff_w, eff_h)  # type: ignore[attr-defined]
            if hasattr(block_obj, "smallest_piece_at_rect_in")
            else block_obj.smallest_piece_at_size_in(min(eff_w, eff_h))  # type: ignore[attr-defined]
        )
        min_lbl = f'{min_w:g}"' if abs(min_w - min_h) < 1e-4 else f'{min_w:g}" × {min_h:g}"'
        size_warnings.append(
            f'{name} placed at {w_in:.1f}" × {h_in:.1f}" '
            f'(below {min_lbl} recommended min; smallest piece ≈ {smallest:.2f}")'
        )

    # Cache (area, short_fin, long_fin) per (block_key, patch_index, cw, ch, quarter_turn)
    square_patch_metrics: dict[
        tuple[str, float, float, bool], list[tuple[int, float, float, float]]
    ] = {}

    for layer in doc.layers:
        if not include_hidden and not layer.visible:
            continue

        if isinstance(layer, GridLayer):
            if layer.grid_spec.grid_type == "on_point":
                setting_triangle_specs.append(
                    compute_on_point_setting_triangles(
                        layer,
                        seam_allowance_in=sa,
                        canvas_bounds=canvas_bounds,
                    )
                )
            for sp in build_sashing_pieces(layer.grid_spec):
                if len(sp.points) >= 3:
                    collected.append((sp.fabric_id, sp.points, "Sashing", "pieced_wof"))
            geom = create_grid_geometry(layer.grid_spec, canvas_bounds=canvas_bounds)
            clip_poly = geom.clip_polygon() if hasattr(geom, "clip_polygon") else None
            is_fast_square = layer.grid_spec.grid_type == "square" and clip_poly is None
            cw_in = layer.grid_spec.cell_width_in
            ch_in = layer.grid_spec.cell_height_in
            for cell_key in geom.all_cell_keys():
                placement = layer.cells.get(cell_key)
                if placement is None or placement.block_key not in doc.blocks:
                    continue
                block = doc.blocks[placement.block_key]
                has_custom_xf = placement.has_custom_transform()
                eff_w, eff_h = placement.effective_size_in(cw_in, ch_in)
                _record_block_size_warning(
                    block, eff_w, eff_h, rotation_deg=placement.rotation_deg
                )
                if is_fast_square and not has_custom_xf:
                    is_quarter = (placement.rotation_deg % 180) == 90
                    m_key = (placement.block_key, cw_in, ch_in, is_quarter)
                    metrics = square_patch_metrics.get(m_key)
                    if metrics is None:
                        ref_rect: list[Point] = [
                            (0.0, 0.0),
                            (cw_in, 0.0),
                            (cw_in, ch_in),
                            (0.0, ch_in),
                        ]
                        ref_rot = 90 if is_quarter else 0
                        metrics = []
                        for patch in block.patches:
                            pts = map_patch_to_cell(
                                patch.points,
                                ref_rect,
                                rotation_deg=ref_rot,
                                geometry_family=block.geometry_family,
                            )
                            if len(pts) < 3:
                                continue
                            area = abs(polygon_signed_area(pts))
                            if area <= 1e-6:
                                continue
                            s_fin, l_fin = min_bounding_box_dimensions(pts)
                            metrics.append((patch.patch_index, area, s_fin, l_fin))
                        square_patch_metrics[m_key] = metrics
                    for pidx, area, s_fin, l_fin in metrics:
                        fab_id = resolve_patch_fabric(doc, layer, cell_key, pidx)
                        premeasured.append((fab_id, area, s_fin, l_fin, "Grid", "pieced_wof"))
                    continue
                unclipped = (
                    geom.unclipped_cell_polygon(cell_key)
                    if hasattr(geom, "unclipped_cell_polygon")
                    else geom.cell_polygon(cell_key)
                )
                target_poly = (
                    cell_placement_polygon(unclipped, placement) if has_custom_xf else unclipped
                )
                patch_rot = 0 if has_custom_xf else placement.rotation_deg
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        target_poly,
                        rotation_deg=patch_rot,
                        flip_h=placement.flip_h,
                        flip_v=placement.flip_v,
                        clip_polygon=clip_poly,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_patch_fabric(doc, layer, cell_key, patch.patch_index)
                    strip_mode: StripCutMode = (
                        layer.grid_spec.strip_cut_mode
                        if layer.grid_spec.grid_type == "strip"
                        else "pieced_wof"
                    )
                    src_lbl = "Strip" if layer.grid_spec.grid_type == "strip" else "Grid"
                    collected.append((fab_id, pts, src_lbl, strip_mode))
            for fb in layer.modular_blocks:
                block = doc.blocks.get(fb.block_key)
                if block is None:
                    continue
                _record_block_size_warning(
                    block, fb.width_in * fb.scale, fb.height_in * fb.scale
                )
                cell_poly = fb.cell_polygon()
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        cell_poly,
                        flip_h=fb.flip_h,
                        flip_v=fb.flip_v,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_floating_patch_fabric(doc, layer, fb.id, patch.patch_index)
                    collected.append((fab_id, pts, "Modular", "pieced_wof"))

        elif isinstance(layer, BorderLayer):
            b_cut_mode: StripCutMode = (
                layer.border_spec.strip_cut_mode
                if layer.border_spec.fill_mode == "solid"
                else "pieced_wof"
            )
            b_src = "Border" if layer.border_spec.fill_mode == "solid" else "Border Pieced"
            for piece in build_border_pieces(layer.border_spec, doc):
                if len(piece.points) >= 3:
                    collected.append((piece.fabric_id, piece.points, b_src, b_cut_mode))

        elif isinstance(layer, FreeformLayer):
            for poly in layer.polygons:
                pts = poly.world_points()
                if len(pts) >= 3:
                    collected.append((poly.fabric_id, pts, "Freeform", "pieced_wof"))
            for fb in layer.blocks:
                block = doc.blocks.get(fb.block_key)
                if block is None:
                    continue
                _record_block_size_warning(
                    block, fb.width_in * fb.scale, fb.height_in * fb.scale
                )
                cell_poly = fb.cell_polygon()
                for patch in block.patches:
                    pts = map_patch_to_cell(
                        patch.points,
                        cell_poly,
                        flip_h=fb.flip_h,
                        flip_v=fb.flip_v,
                        geometry_family=block.geometry_family,
                    )
                    if len(pts) < 3:
                        continue
                    fab_id = resolve_floating_patch_fabric(doc, layer, fb.id, patch.patch_index)
                    collected.append((fab_id, pts, "Freeform", "pieced_wof"))

        elif isinstance(layer, FPPLayer):
            for section in layer.sections:
                for piece, pts in world_fpp_piece_polygons(section):
                    collected.append((piece.fabric_id, pts, "FPP", "pieced_wof"))

        elif isinstance(layer, BackgroundLayer):
            if layer.yardage_mode == "whole_piece":
                b = layer.effective_bounds_in(doc.width_in, doc.height_in)
                premeasured.append(
                    (
                        layer.fabric_id,
                        b.width * b.height,
                        min(b.width, b.height),
                        max(b.width, b.height),
                        "Background",
                        "pieced_wof",
                    )
                )

    # Aggregate per fabric
    unassigned_count = 0
    per_fabric_finished: dict[str, float] = defaultdict(float)
    per_fabric_cut_area: dict[str, float] = defaultdict(float)
    per_fabric_count: dict[str, int] = defaultdict(int)
    # Keyed by (rounded_short, rounded_long, cut_mode) -> (count, set of sources)
    per_fabric_groups: dict[
        str, dict[tuple[float, float, StripCutMode], list[object]]
    ] = defaultdict(dict)

    def _record_piece(
        fab_id: str | None,
        area: float,
        short_fin: float,
        long_fin: float,
        source: str,
        cut_mode: StripCutMode,
    ) -> None:
        nonlocal unassigned_count
        if area <= 1e-6:
            return
        if fab_id is None or fab_id not in doc.fabrics:
            unassigned_count += 1
            return

        cut_short = short_fin + 2.0 * sa
        cut_long = long_fin + 2.0 * sa

        per_fabric_count[fab_id] += 1
        per_fabric_finished[fab_id] += area
        per_fabric_cut_area[fab_id] += cut_short * cut_long

        # Group cut dimensions to nearest 1/8 inch (0.125") for clean cutting lists
        key = (round(cut_short * 8.0) / 8.0, round(cut_long * 8.0) / 8.0, cut_mode)
        bucket = per_fabric_groups[fab_id].get(key)
        if bucket is None:
            per_fabric_groups[fab_id][key] = [1, {source}]
        else:
            bucket[0] = int(bucket[0]) + 1  # type: ignore[arg-type]
            bucket[1].add(source)  # type: ignore[union-attr]

    for fab_id, area, short_fin, long_fin, source, cut_mode in premeasured:
        _record_piece(fab_id, area, short_fin, long_fin, source, cut_mode)

    for fab_id, pts, source, cut_mode in collected:
        area = abs(polygon_signed_area(pts))
        if area <= 1e-6:
            continue
        if fab_id is None or fab_id not in doc.fabrics:
            unassigned_count += 1
            continue
        short_fin, long_fin = min_bounding_box_dimensions(pts)
        _record_piece(fab_id, area, short_fin, long_fin, source, cut_mode)

    entries: list[FabricYardageEntry] = []
    for fab_id in sorted(per_fabric_count.keys(), key=lambda fid: doc.fabrics[fid].name.lower()):
        fabric = doc.fabrics[fab_id]
        usable_wof = max(12.0, fabric.width_in - usable_wof_trim_in)

        groups: list[CuttingGroup] = []
        strip_linear_in = 0.0
        pieced_strip_pools: dict[float, list[float]] = defaultdict(list)
        continuous_strip_pools: dict[float, list[float]] = defaultdict(list)

        for (cw, ch, cmode), bucket in sorted(
            per_fabric_groups[fab_id].items(),
            key=lambda kv: (-int(kv[1][0]), -kv[0][1], -kv[0][0]),  # type: ignore[arg-type]
        ):
            cnt = int(bucket[0])  # type: ignore[arg-type]
            srcs = tuple(sorted(bucket[1]))  # type: ignore[arg-type]
            groups.append(
                CuttingGroup(
                    cut_width_in=cw,
                    cut_height_in=ch,
                    count=cnt,
                    sources=srcs,
                    cut_mode=cmode,
                )
            )
            if cmode == "continuous":
                continuous_strip_pools[cw].extend([ch] * cnt)
            elif ch > usable_wof or bool({"Border", "Strip"} & set(srcs)):
                pieced_strip_pools[cw].extend([ch] * cnt)
            else:
                strip_linear_in += _strip_linear_inches_for_group(cw, ch, cnt, usable_wof)

        eff_join_wof = max(12.0, usable_wof - 2.0 * sa)
        for cw, lengths in pieced_strip_pools.items():
            total_len = sum(lengths)
            if total_len <= usable_wof:
                strip_linear_in += cw
            else:
                wof_count = 1 + math.ceil((total_len - usable_wof) / eff_join_wof)
                strip_linear_in += wof_count * cw

        for cw, lengths in continuous_strip_pools.items():
            per_bolt_width = max(1, int(usable_wof // cw))
            lengths_sorted = sorted(lengths, reverse=True)
            for idx in range(0, len(lengths_sorted), per_bolt_width):
                strip_linear_in += max(lengths_sorted[idx : idx + per_bolt_width])

        area_linear_in = per_fabric_cut_area[fab_id] / usable_wof
        linear_in = max(strip_linear_in, area_linear_in) * waste_factor
        exact_yards = linear_in / 36.0
        rec_yards = round_up_eighth_yard(exact_yards)

        entries.append(
            FabricYardageEntry(
                fabric_id=fab_id,
                fabric_name=fabric.name,
                color_hex=fabric.color_hex,
                width_in=fabric.width_in,
                usable_wof_in=usable_wof,
                piece_count=per_fabric_count[fab_id],
                finished_area_sq_in=per_fabric_finished[fab_id],
                cut_area_sq_in=per_fabric_cut_area[fab_id],
                linear_inches=linear_in,
                exact_yards=exact_yards,
                recommended_yards=rec_yards,
                cutting_groups=groups,
            )
        )

    total_pieces = sum(e.piece_count for e in entries) + unassigned_count
    total_rec_yards = sum(e.recommended_yards for e in entries)
    backing_w, backing_h, backing_yards = _estimate_backing_yards(
        doc.width_in,
        doc.height_in,
        trim_in=usable_wof_trim_in,
    )
    shaped_border = outermost_shaped_border_layer(doc)
    binding_is_bias = False
    binding_perimeter_in = 2.0 * (doc.width_in + doc.height_in)
    binding_edge_shape = "straight"
    if shaped_border is not None:
        sinfo = analyze_shaped_border(shaped_border.border_spec)
        binding_is_bias = sinfo.needs_bias_binding
        binding_perimeter_in = sinfo.perimeter_in
        binding_edge_shape = sinfo.edge_shape
        usable_wof = max(18.0, 42.0 - usable_wof_trim_in)
        if binding_is_bias:
            # 45° bias binding requires ~1.35x fabric for diagonal cutting & seam joins
            bias_len = binding_perimeter_in + 16.0
            binding_strips = max(1, math.ceil(bias_len / max(18.0, usable_wof * 0.72)))
            bias_area_sq_in = bias_len * DEFAULT_BINDING_STRIP_WIDTH_IN * 1.35
            binding_yards = round_up_eighth_yard((bias_area_sq_in / usable_wof) / 36.0)
        else:
            total_len = binding_perimeter_in + 14.0
            binding_strips = max(1, math.ceil(total_len / usable_wof))
            binding_yards = round_up_eighth_yard(
                (binding_strips * DEFAULT_BINDING_STRIP_WIDTH_IN) / 36.0
            )
    else:
        binding_strips, binding_yards = _estimate_binding(
            doc.width_in,
            doc.height_in,
            trim_in=usable_wof_trim_in,
        )

    strip_cut_plans = compute_strip_cut_plan(
        doc,
        seam_allowance_in=doc.seam_allowance_in,
        include_hidden=include_hidden,
    )
    return QuiltYardageReport(
        quilt_name=doc.name,
        quilt_width_in=doc.width_in,
        quilt_height_in=doc.height_in,
        seam_allowance_in=sa,
        waste_factor=waste_factor,
        entries=entries,
        unassigned_piece_count=unassigned_count,
        total_piece_count=total_pieces,
        total_recommended_yards=total_rec_yards,
        backing_width_in=backing_w,
        backing_height_in=backing_h,
        backing_yards=backing_yards,
        binding_strips=binding_strips,
        binding_strip_width_in=DEFAULT_BINDING_STRIP_WIDTH_IN,
        binding_yards=binding_yards,
        binding_is_bias=binding_is_bias,
        binding_perimeter_in=round(binding_perimeter_in, 2),
        binding_edge_shape=binding_edge_shape,
        setting_triangle_specs=setting_triangle_specs,
        strip_cut_plans=strip_cut_plans,
        size_warnings=size_warnings,
    )
