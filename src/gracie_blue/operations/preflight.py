from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from gracie_blue.geometry.borders import analyze_pieced_border_fit
from gracie_blue.models import (
    BorderLayer,
    Point,
    QuiltDocument,
)
from gracie_blue.operations.cut_pieces import (
    CollectedCutPiece,
    collect_quilt_cut_pieces,
)
from gracie_blue.operations.layer_relationships import detect_layer_overlaps
from gracie_blue.operations.stash import compare_yardage_with_stash
from gracie_blue.operations.yardage import QuiltYardageReport, estimate_yardage

if TYPE_CHECKING:
    from gracie_blue.storage.library import LibraryRepository

PreflightSeverity = Literal["error", "warning", "info"]
PreflightCategory = Literal[
    "fabrics",
    "layers",
    "borders",
    "fpp",
    "blocks",
    "stash",
    "general",
]


@dataclass(frozen=True)
class PreflightIssue:
    """One non-blocking diagnostic surfaced by the Quilt Pre-Flight Check."""

    code: str
    severity: PreflightSeverity
    category: PreflightCategory
    title: str
    detail: str
    layer_id: str | None = None
    suggestion: str = ""


@dataclass(frozen=True)
class PreflightReport:
    """Summary of readiness checks across an entire QuiltDocument."""

    quilt_name: str
    total_pieces: int
    yardage_report: QuiltYardageReport
    issues: list[PreflightIssue] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.issues if item.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for item in self.issues if item.severity == "warning")

    @property
    def info_count(self) -> int:
        return sum(1 for item in self.issues if item.severity == "info")

    @property
    def is_ready(self) -> bool:
        """Return True when no errors or warnings exist."""
        return self.error_count == 0 and self.warning_count == 0

    def format_text_report(self) -> str:
        status = (
            "READY TO SEW / EXPORT"
            if self.is_ready
            else f"{self.error_count} error(s), {self.warning_count} warning(s)"
        )
        lines = [
            f"Pre-Flight Readiness Check — {self.quilt_name}",
            f"Status: {status} | Pieces: {self.total_pieces} | "
            f"Total Fabric: {self.yardage_report.total_recommended_yards:.3g} yd",
            "",
        ]
        if not self.issues:
            lines.append("All checks passed cleanly.")
            return "\n".join(lines)
        for item in self.issues:
            lines.append(
                f"[{item.severity.upper()}] ({item.category}) {item.title}: {item.detail}"
            )
            if item.suggestion:
                lines.append(f"  -> {item.suggestion}")
        return "\n".join(lines)


def _polygon_min_angle_and_width_in(poly_in: list[Point]) -> tuple[float, float]:
    """Return (min_interior_angle_deg, min_perpendicular_width_in) for a polygon."""
    n = len(poly_in)
    if n < 3:
        return (180.0, 0.0)

    min_ang = 180.0
    for i in range(n):
        a = poly_in[i - 1]
        b = poly_in[i]
        c = poly_in[(i + 1) % n]
        ux, uy = a[0] - b[0], a[1] - b[1]
        vx, vy = c[0] - b[0], c[1] - b[1]
        lu = math.hypot(ux, uy)
        lv = math.hypot(vx, vy)
        if lu <= 1e-7 or lv <= 1e-7:
            continue
        cos_a = max(-1.0, min(1.0, (ux * vx + uy * vy) / (lu * lv)))
        ang = math.degrees(math.acos(cos_a))
        if ang < min_ang:
            min_ang = ang

    min_w = float("inf")
    for i in range(n):
        p0 = poly_in[i]
        p1 = poly_in[(i + 1) % n]
        ex, ey = p1[0] - p0[0], p1[1] - p0[1]
        el = math.hypot(ex, ey)
        if el <= 1e-7:
            continue
        nx, ny = -ey / el, ex / el
        projs = [pt[0] * nx + pt[1] * ny for pt in poly_in]
        span = max(projs) - min(projs)
        if span < min_w:
            min_w = span
    if min_w == float("inf"):
        min_w = 0.0
    return (min_ang, min_w)


def _is_fpp_cut_piece(piece: CollectedCutPiece, doc: QuiltDocument) -> bool:
    if piece.kind == "fpp_piece":
        return True
    if piece.block_name:
        for blk in doc.blocks.values():
            if blk.name == piece.block_name and blk.is_fpp:
                return True
    return False


def run_quilt_preflight(
    doc: QuiltDocument,
    *,
    library_repo: LibraryRepository | None = None,
    waste_factor: float = 1.15,
    min_fpp_width_in: float = 0.50,
    min_fpp_angle_deg: float = 18.0,
) -> PreflightReport:
    """Run non-blocking sewability, layout, fabric, border, FPP, and stash checks."""
    bundle = collect_quilt_cut_pieces(doc, include_hidden=False, need_polygons=True)
    yardage = estimate_yardage(doc, waste_factor=waste_factor)
    issues: list[PreflightIssue] = []

    # 1. Empty quilt check
    if bundle.total_count == 0:
        issues.append(
            PreflightIssue(
                code="empty_quilt",
                severity="warning",
                category="general",
                title="Quilt has no visible pieced or appliqué pieces",
                detail="No blocks, strips, borders, FPP sections, or appliqué shapes were found.",
                suggestion="Place blocks on a grid, add a border, or stamp an appliqué motif.",
            )
        )

    # 2. Unassigned fabrics grouped per layer
    unassigned = bundle.unassigned_pieces(doc)
    by_layer: dict[tuple[str, str], int] = {}
    for cp in unassigned:
        key = (cp.layer_id, cp.layer_name)
        by_layer[key] = by_layer.get(key, 0) + 1
    for (lid, lname), cnt in by_layer.items():
        issues.append(
            PreflightIssue(
                code="unassigned_fabrics",
                severity="warning",
                category="fabrics",
                title=f"Unassigned fabrics in '{lname}'",
                detail=(
                    f"{cnt} cut piece(s) have no fabric assigned and will show fallback swatches."
                ),
                layer_id=lid,
                suggestion=(
                    "Use Paint Bucket (G), Fill Empty Cells, or Properties to assign fabrics."
                ),
            )
        )

    # 3. Unmatched sketch / concept fabrics
    sketch_names = [
        doc.fabrics[entry.fabric_id].name
        for entry in yardage.entries
        if entry.fabric_id in doc.fabrics and doc.fabrics[entry.fabric_id].fabric_type == "sketch"
    ]
    if sketch_names:
        sample = ", ".join(sketch_names[:4])
        extra = f" (+{len(sketch_names) - 4} more)" if len(sketch_names) > 4 else ""
        issues.append(
            PreflightIssue(
                code="sketch_colors",
                severity="info",
                category="fabrics",
                title="Concept Sketch Colors still in use",
                detail=f"{len(sketch_names)} sketch color(s) used ({sample}{extra}).",
                suggestion="Run 'Match Quilt Sketch Colors…' before ordering fabric.",
            )
        )

    # 4. Layer overlaps
    overlaps = detect_layer_overlaps(doc)
    for ov in overlaps:
        issues.append(
            PreflightIssue(
                code="layer_overlap",
                severity="warning",
                category="layers",
                title=f"Layers '{ov.layer_a_name}' & '{ov.layer_b_name}' overlap",
                detail=f"Pieced regions intersect across {ov.overlap_area_sq_in:.1f} sq in.",
                layer_id=ov.layer_a_id,
                suggestion="Wrap Borders cleanly via Properties or adjust grid placement.",
            )
        )

    # 5. Pieced border whole-unit mismatches
    for layer in doc.layers:
        if not layer.visible or not isinstance(layer, BorderLayer):
            continue
        if layer.border_spec.fill_mode != "pieced":
            continue
        fit = analyze_pieced_border_fit(layer.border_spec)
        if not fit.all_exact:
            bad_edges = ", ".join(
                f"{e} (+{f.remainder_in:.2f}\")"
                for e, f in fit.edges.items()
                if not f.is_exact
            )
            issues.append(
                PreflightIssue(
                    code="border_unit_mismatch",
                    severity="warning",
                    category="borders",
                    title=f"Pieced border '{layer.name}' has non-whole unit spans",
                    detail=(
                        f"Edges do not divide evenly into whole units ({bad_edges}); "
                        f'suggested unit length {fit.suggested_unit_length_in:.2f}".'
                    ),
                    layer_id=layer.id,
                    suggestion="Use 'Fit Whole Units' in Border Properties to add exact spacers.",
                )
            )

    # 6. Tiny or sharp-angled FPP pieces
    seen_fpp_sigs: set[tuple[str, str]] = set()
    for cp in bundle.pieces:
        if not _is_fpp_cut_piece(cp, doc) or len(cp.points_in) < 3:
            continue
        min_ang, min_w = _polygon_min_angle_and_width_in(cp.points_in)
        if min_w + 1e-6 >= min_fpp_width_in and min_ang + 1e-6 >= min_fpp_angle_deg:
            continue
        lbl = cp.label or cp.block_name or cp.piece_id
        sig = (cp.layer_id, lbl)
        if sig in seen_fpp_sigs:
            continue
        seen_fpp_sigs.add(sig)
        reasons: list[str] = []
        if min_w < min_fpp_width_in:
            reasons.append(f'width {min_w:.2f}" < {min_fpp_width_in:.2f}"')
        if min_ang < min_fpp_angle_deg:
            reasons.append(f"angle {min_ang:.1f}° < {min_fpp_angle_deg:.0f}°")
        issues.append(
            PreflightIssue(
                code="fpp_tiny_piece",
                severity="warning",
                category="fpp",
                title=f"Tiny / sharp FPP piece '{lbl}' in '{cp.layer_name}'",
                detail=", ".join(reasons) + " may be bulky or difficult to paper-piece cleanly.",
                layer_id=cp.layer_id,
                suggestion="Increase pattern dimensions or simplify sharp acute split angles.",
            )
        )

    # 7. Blocks scaled below recommended minimum sewable size
    for msg in yardage.size_warnings:
        issues.append(
            PreflightIssue(
                code="block_below_min_size",
                severity="warning",
                category="blocks",
                title="Block scaled below minimum recommended size",
                detail=msg,
                suggestion="Enlarge grid cell / block size or pick a simpler block template.",
            )
        )

    # 8. Personal Stash shortfalls (when repository has stash items)
    if library_repo is not None and library_repo.list_stash_items():
        stash_report = compare_yardage_with_stash(doc, yardage, library_repo)
        for item in stash_report.items:
            if item.status == "short":
                issues.append(
                    PreflightIssue(
                        code="stash_shortfall",
                        severity="warning",
                        category="stash",
                        title=f"Stash short for '{item.fabric_name}'",
                        detail=(
                            f"Need {item.needed_yards:.2f} yd, own {item.on_hand_yards:.2f} yd "
                            f"(shortfall {item.shortfall_yards:.2f} yd)."
                        ),
                        suggestion="Purchase additional yardage or swap via Smart Stash Matcher.",
                    )
                )
            elif item.status in ("not_owned", "unlinked"):
                issues.append(
                    PreflightIssue(
                        code="stash_shortfall",
                        severity="info",
                        category="stash",
                        title=f"'{item.fabric_name}' not in personal stash inventory",
                        detail=(
                            f"Requires {item.needed_yards:.2f} yd "
                            f"({item.status.replace('_', ' ')})."
                        ),
                        suggestion="Link or purchase this fabric before cutting.",
                    )
                )

    return PreflightReport(
        quilt_name=doc.name,
        total_pieces=bundle.total_count,
        yardage_report=yardage,
        issues=issues,
    )
