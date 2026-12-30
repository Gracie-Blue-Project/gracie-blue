from __future__ import annotations

import copy
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from gracie_blue.geometry.block_builder import (
    SymmetryMode,
    point_in_polygon,
)
from gracie_blue.geometry.fpp.assembly import (
    FPPAssemblyValidation,
    inter_section_seam_segments,
    validate_fpp_section_assembly,
)
from gracie_blue.geometry.fpp.drafting import (
    FPPEditableVertex,
    FPPPieceWarning,
    FPPSnapResult,
    analyze_fpp_sewability,
    expand_symmetric_segments,
    extend_split_segment_to_bounds,
    find_editable_vertices,
    find_shared_seam_at_point,
    snap_fpp_point,
    validate_moved_vertex_pieces,
)
from gracie_blue.geometry.fpp.polygon_ops import (
    FPPSectionValidation,
    _shared_seam_segments,
    merge_adjacent_polygons,
    split_polygon_by_line,
    validate_fpp_section_sewing_order,
)
from gracie_blue.geometry.fpp.templates import fpp_section_from_block
from gracie_blue.models import Block, FPPPattern, FPPPiece, FPPSection, Point

# ======================================================================
# FPP Section Label Helpers (unlimited A..Z, AA..AZ, BA...)
# ======================================================================


def section_index_to_label(index: int) -> str:
    """Convert 0-based section index to A..Z, AA..AZ, BA.. (unlimited sections)."""
    idx = max(0, int(index))
    chars: list[str] = []
    while True:
        chars.append(chr(ord("A") + (idx % 26)))
        idx = idx // 26 - 1
        if idx < 0:
            break
    return "".join(reversed(chars))


def section_label_sort_key(label: str) -> tuple[int, str]:
    """Natural sort key for section labels so A..Z precede AA..AZ."""
    cleaned = label.strip().upper()
    return (len(cleaned), cleaned)


def next_section_label(existing: Iterable[str]) -> str:
    """Return the first unused Excel-style section label (A..Z, AA..)."""
    taken = {str(s).strip().upper() for s in existing if str(s).strip()}
    idx = 0
    while True:
        candidate = section_index_to_label(idx)
        if candidate not in taken:
            return candidate
        idx += 1


# ======================================================================
# FPP Designer Workshop Drafting State (with Undo/Redo)
# ======================================================================


@dataclass
class FPPDesignerPiece:
    """Mutable piece inside FPPDesignerState."""

    piece_id: int
    points: list[Point]
    section_label: str = "A"
    piece_number: int = 1
    color_slot: int = 1
    fabric_name: str = ""


class FPPDesignerState:
    """Interactive drafting state for the FPP Designer Workshop with Undo/Redo."""

    def __init__(
        self,
        *,
        name: str = "Custom FPP Pattern",
        width_in: float = 12.0,
        height_in: float = 12.0,
        notes: str = "",
    ) -> None:
        self.name: str = name
        self.width_in: float = max(1.0, float(width_in))
        self.height_in: float = max(1.0, float(height_in))
        self.notes: str = notes
        self._next_id: int = 2
        self.pieces: list[FPPDesignerPiece] = [
            FPPDesignerPiece(
                piece_id=1,
                points=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
                section_label="A",
                piece_number=1,
                color_slot=1,
            )
        ]
        self.hidden_sections: set[str] = set()
        self.locked_sections: set[str] = set()
        self.solo_section: str | None = None
        self.section_names: dict[str, str] = {}
        self._undo_stack: list[tuple[list[FPPDesignerPiece], int]] = []
        self._redo_stack: list[tuple[list[FPPDesignerPiece], int]] = []
        self._undo_meta: list[dict[str, object]] = []
        self._redo_meta: list[dict[str, object]] = []

    def _capture_meta(self) -> dict[str, object]:
        return {
            "hidden": set(self.hidden_sections),
            "locked": set(self.locked_sections),
            "solo": self.solo_section,
            "names": dict(self.section_names),
        }

    def _restore_meta(self, meta: dict[str, object]) -> None:
        self.hidden_sections = set(meta.get("hidden", ()))  # type: ignore[arg-type]
        self.locked_sections = set(meta.get("locked", ()))  # type: ignore[arg-type]
        solo_val = meta.get("solo")
        self.solo_section = solo_val if isinstance(solo_val, str) else None
        self.section_names = dict(meta.get("names", {}))  # type: ignore[arg-type]

    def capture_snapshot(self) -> tuple[list[FPPDesignerPiece], int]:
        return (copy.deepcopy(self.pieces), self._next_id)

    def push_manual_undo_snapshot(self, snapshot: tuple[list[FPPDesignerPiece], int]) -> None:
        self._undo_stack.append(snapshot)
        self._undo_meta.append(self._capture_meta())
        if len(self._undo_stack) > 60:
            self._undo_stack.pop(0)
            self._undo_meta.pop(0)
        self._redo_stack.clear()
        self._redo_meta.clear()

    def _push_undo(self) -> None:
        self.push_manual_undo_snapshot(self.capture_snapshot())

    def clear_to_blank(self) -> bool:
        """Reset all cuts back to a single blank square piece A1 (undoable)."""
        blank_pts: list[Point] = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        if (
            len(self.pieces) == 1
            and self.pieces[0].section_label == "A"
            and self.pieces[0].color_slot == 1
            and not self.pieces[0].fabric_name
            and self.pieces[0].points == blank_pts
        ):
            return False
        self._push_undo()
        self.pieces = [
            FPPDesignerPiece(
                piece_id=1,
                points=blank_pts,
                section_label="A",
                piece_number=1,
                color_slot=1,
            )
        ]
        self._next_id = 2
        self.hidden_sections.clear()
        self.locked_sections.clear()
        self.solo_section = None
        self.section_names.clear()
        return True

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append((copy.deepcopy(self.pieces), self._next_id))
        self._redo_meta.append(self._capture_meta())
        self.pieces, self._next_id = self._undo_stack.pop()
        if self._undo_meta:
            self._restore_meta(self._undo_meta.pop())
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append((copy.deepcopy(self.pieces), self._next_id))
        self._undo_meta.append(self._capture_meta())
        self.pieces, self._next_id = self._redo_stack.pop()
        if self._redo_meta:
            self._restore_meta(self._redo_meta.pop())
        return True

    @classmethod
    def from_pattern(cls, pattern: FPPPattern) -> FPPDesignerState:
        state = cls(
            name=pattern.name,
            width_in=pattern.width_in,
            height_in=pattern.height_in,
            notes=pattern.notes,
        )
        pieces: list[FPPDesignerPiece] = []
        pid = 1
        for sec in pattern.sections:
            for p in sorted(sec.pieces, key=lambda x: x.piece_number):
                pieces.append(
                    FPPDesignerPiece(
                        piece_id=pid,
                        points=list(p.points),
                        section_label=sec.label,
                        piece_number=p.piece_number,
                        color_slot=p.color_slot,
                        fabric_name=p.fabric_id or "",
                    )
                )
                pid += 1
        if pieces:
            state.pieces = pieces
            state._next_id = pid
        return state

    @classmethod
    def from_block(
        cls, block: Block, *, width_in: float = 12.0, height_in: float = 12.0
    ) -> FPPDesignerState:
        sec = fpp_section_from_block(block, width_in=width_in, height_in=height_in)
        pat = FPPPattern(
            name=f"{block.name} (FPP)",
            width_in=width_in,
            height_in=height_in,
            sections=[sec],
        )
        return cls.from_pattern(pat)

    def section_labels(self) -> list[str]:
        return sorted({p.section_label for p in self.pieces}, key=section_label_sort_key)

    def pieces_in_section(self, section_label: str) -> list[FPPDesignerPiece]:
        return sorted(
            [p for p in self.pieces if p.section_label == section_label],
            key=lambda p: (p.piece_number, p.piece_id),
        )

    def is_section_hidden(self, section_label: str) -> bool:
        return section_label.strip().upper() in self.hidden_sections

    def is_section_visible(self, section_label: str) -> bool:
        lbl = section_label.strip().upper()
        if self.solo_section is not None:
            return lbl == self.solo_section
        return lbl not in self.hidden_sections

    def is_section_locked(self, section_label: str) -> bool:
        return section_label.strip().upper() in self.locked_sections

    def toggle_section_hidden(self, section_label: str) -> bool:
        lbl = section_label.strip().upper()
        if lbl in self.hidden_sections:
            self.hidden_sections.remove(lbl)
            return False
        self.hidden_sections.add(lbl)
        return True

    def toggle_section_locked(self, section_label: str) -> bool:
        lbl = section_label.strip().upper()
        if lbl in self.locked_sections:
            self.locked_sections.remove(lbl)
            return False
        self.locked_sections.add(lbl)
        return True

    def set_section_solo(self, section_label: str | None) -> None:
        if section_label is None:
            self.solo_section = None
        else:
            lbl = section_label.strip().upper()
            self.solo_section = None if self.solo_section == lbl else lbl

    def section_name(self, section_label: str) -> str:
        return self.section_names.get(section_label.strip().upper(), "")

    def set_section_name(
        self, section_label: str, name: str, *, record_undo: bool = True
    ) -> bool:
        lbl = section_label.strip().upper()
        cleaned = name.strip()
        prev = self.section_names.get(lbl, "")
        if prev == cleaned:
            return False
        if record_undo:
            self._push_undo()
        if cleaned:
            self.section_names[lbl] = cleaned
        else:
            self.section_names.pop(lbl, None)
        return True

    def piece_at_point(
        self, pt: Point, *, include_hidden: bool = False
    ) -> FPPDesignerPiece | None:
        for p in self.pieces:
            if not include_hidden and not self.is_section_visible(p.section_label):
                continue
            if point_in_polygon(pt, p.points):
                return p
        return None

    def snap_point_detailed(
        self,
        pt: Point,
        *,
        grid_divisions: int = 8,
        tolerance: float = 0.035,
    ) -> FPPSnapResult:
        """Snap normalized point and return both coordinates and snap type."""
        return snap_fpp_point(
            self.pieces, pt, grid_divisions=grid_divisions, tolerance=tolerance
        )

    def snap_point(
        self,
        pt: Point,
        *,
        grid_divisions: int = 8,
        tolerance: float = 0.035,
    ) -> Point:
        """Snap normalized point to existing piece vertices, edge midpoints, border, or grid."""
        return self.snap_point_detailed(
            pt, grid_divisions=grid_divisions, tolerance=tolerance
        ).point

    def find_shared_seam_at_point(
        self, pt: Point, *, tolerance: float = 0.025
    ) -> tuple[int, int, tuple[Point, Point]] | None:
        """Return `(id_a, id_b, seam_segment)` for closest unlocked visible shared seam."""
        return find_shared_seam_at_point(
            self.pieces,
            pt,
            tolerance=tolerance,
            visible_check=self.is_section_visible,
            locked_check=self.is_section_locked,
        )

    def sewability_warnings(
        self,
        *,
        min_angle_deg: float = 18.0,
        min_width_in: float = 0.50,
        min_area_sq_in: float = 0.15,
    ) -> list[FPPPieceWarning]:
        """Return tiny-piece and sharp-angle sewability warnings in physical inches."""
        return analyze_fpp_sewability(
            self.pieces,
            width_in=self.width_in,
            height_in=self.height_in,
            min_angle_deg=min_angle_deg,
            min_width_in=min_width_in,
            min_area_sq_in=min_area_sq_in,
        )

    def editable_vertices(self) -> list[FPPEditableVertex]:
        """Return shared seam/border vertices safe to nudge without breaking locked sections."""
        return find_editable_vertices(self.pieces, locked_check=self.is_section_locked)

    def move_shared_vertex(
        self,
        old_pt: Point,
        target_pt: Point,
        *,
        record_undo: bool = True,
    ) -> Point | None:
        """Nudge an editable seam/border vertex toward `target_pt` while preserving convexity."""
        candidates = self.editable_vertices()
        vertex: FPPEditableVertex | None = None
        best_d = 0.025
        for cand in candidates:
            d = math.hypot(cand.point[0] - old_pt[0], cand.point[1] - old_pt[1])
            if d < best_d:
                best_d = d
                vertex = cand
        if vertex is None:
            return None

        tx = max(0.0, min(1.0, float(target_pt[0])))
        ty = max(0.0, min(1.0, float(target_pt[1])))
        if vertex.constraint == "border_x":
            cand_pt: Point = (round(max(0.01, min(0.99, tx)), 5), vertex.point[1])
        elif vertex.constraint == "border_y":
            cand_pt = (vertex.point[0], round(max(0.01, min(0.99, ty)), 5))
        elif vertex.constraint == "edge_slide" and vertex.slide_line is not None:
            a, b = vertex.slide_line
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            if l2 <= 1e-10:
                return None
            t = max(0.02, min(0.98, ((tx - a[0]) * dx + (ty - a[1]) * dy) / l2))
            cand_pt = (round(a[0] + t * dx, 5), round(a[1] + t * dy, 5))
        else:
            cand_pt = (
                round(max(0.01, min(0.99, tx)), 5),
                round(max(0.01, min(0.99, ty)), 5),
            )

        if math.hypot(cand_pt[0] - vertex.point[0], cand_pt[1] - vertex.point[1]) <= 1e-6:
            return None
        updated = validate_moved_vertex_pieces(self.pieces, vertex.point, cand_pt)
        if updated is None:
            return None

        if record_undo:
            self._push_undo()
        for p in self.pieces:
            if p.piece_id in updated:
                p.points = updated[p.piece_id]
        return cand_pt

    def _renumber_section(self, section_label: str) -> None:
        sec_pieces = self.pieces_in_section(section_label)
        val = validate_fpp_section_sewing_order(
            [(p.piece_id, p.points) for p in sec_pieces],
            section_label=section_label,
        )
        if val.is_valid and val.valid_order:
            by_id = {p.piece_id: p for p in sec_pieces}
            for idx, pid in enumerate(val.valid_order, start=1):
                by_id[pid].piece_number = idx
        else:
            for idx, p in enumerate(sec_pieces, start=1):
                p.piece_number = idx

    def _apply_split_line_no_undo(self, p1: Point, p2: Point) -> tuple[int, set[str]]:
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-4:
            return (0, set())
        new_pieces: list[FPPDesignerPiece] = []
        split_count = 0
        affected_sections: set[str] = set()
        next_id = self._next_id

        for piece in self.pieces:
            if self.is_section_locked(piece.section_label):
                new_pieces.append(piece)
                continue
            res = split_polygon_by_line(piece.points, p1, p2, require_segment_overlap=True)
            if res is None:
                new_pieces.append(piece)
                continue
            side_a, side_b = res
            split_count += 1
            affected_sections.add(piece.section_label)
            p_a = FPPDesignerPiece(
                piece_id=piece.piece_id,
                points=side_a,
                section_label=piece.section_label,
                piece_number=piece.piece_number,
                color_slot=piece.color_slot,
                fabric_name=piece.fabric_name,
            )
            p_b = FPPDesignerPiece(
                piece_id=next_id,
                points=side_b,
                section_label=piece.section_label,
                piece_number=piece.piece_number + 100,
                color_slot=piece.color_slot,
                fabric_name=piece.fabric_name,
            )
            next_id += 1
            new_pieces.extend([p_a, p_b])

        if split_count > 0:
            self.pieces = new_pieces
            self._next_id = next_id
        return (split_count, affected_sections)

    def add_split_line(
        self,
        p1: Point,
        p2: Point,
        *,
        auto_extend: bool = False,
        symmetry: SymmetryMode = SymmetryMode.NONE,
    ) -> int:
        """Split crossed pieces along `p1 -> p2` (with optional extend and mirror symmetry)."""
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-4:
            return 0
        raw_segments = expand_symmetric_segments(p1, p2, symmetry)
        if auto_extend:
            unlocked_polys = [
                p.points
                for p in self.pieces
                if self.is_section_visible(p.section_label)
                and not self.is_section_locked(p.section_label)
            ]
            segments = [
                extend_split_segment_to_bounds(sa, sb, polygons=unlocked_polys)
                for sa, sb in raw_segments
            ]
        else:
            segments = raw_segments

        pre_snapshot = self.capture_snapshot()
        total_splits = 0
        affected_sections: set[str] = set()
        for sa, sb in segments:
            cnt, secs = self._apply_split_line_no_undo(sa, sb)
            total_splits += cnt
            affected_sections.update(secs)

        if total_splits == 0:
            return 0

        self.push_manual_undo_snapshot(pre_snapshot)
        for sec_lbl in affected_sections:
            self._renumber_section(sec_lbl)
        return total_splits

    def merge_pieces(self, id_a: int, id_b: int) -> bool:
        """Merge two adjacent pieces into one polygon."""
        if id_a == id_b:
            return False
        pa = next((p for p in self.pieces if p.piece_id == id_a), None)
        pb = next((p for p in self.pieces if p.piece_id == id_b), None)
        if pa is None or pb is None:
            return False
        if self.is_section_locked(pa.section_label) or self.is_section_locked(pb.section_label):
            return False
        merged_pts = merge_adjacent_polygons(pa.points, pb.points)
        if merged_pts is None:
            return False
        self._push_undo()
        affected = {pa.section_label, pb.section_label}
        pa.points = merged_pts
        self.pieces = [p for p in self.pieces if p.piece_id != id_b]
        for lbl in affected:
            self._renumber_section(lbl)
        return True

    def assign_section(
        self, piece_id: int, section_label: str, *, record_undo: bool = True
    ) -> bool:
        lbl = section_label.strip().upper() or "A"
        piece = next((p for p in self.pieces if p.piece_id == piece_id), None)
        if piece is None or piece.section_label == lbl:
            return False
        if self.is_section_locked(piece.section_label) or self.is_section_locked(lbl):
            return False
        if record_undo:
            self._push_undo()
        old_lbl = piece.section_label
        piece.section_label = lbl
        piece.piece_number = 999
        self._renumber_section(old_lbl)
        self._renumber_section(lbl)
        return True

    def paint_piece(
        self,
        piece_id: int,
        *,
        color_slot: int,
        fabric_name: str = "",
        record_undo: bool = True,
    ) -> bool:
        piece = next((p for p in self.pieces if p.piece_id == piece_id), None)
        if piece is None:
            return False
        if self.is_section_locked(piece.section_label):
            return False
        if piece.color_slot == color_slot and piece.fabric_name == fabric_name:
            return False
        if record_undo:
            self._push_undo()
        piece.color_slot = max(1, int(color_slot))
        piece.fabric_name = fabric_name
        return True

    def validate_all_sections(self) -> dict[str, FPPSectionValidation]:
        results: dict[str, FPPSectionValidation] = {}
        for lbl in self.section_labels():
            sec_pieces = self.pieces_in_section(lbl)
            results[lbl] = validate_fpp_section_sewing_order(
                [(p.piece_id, p.points) for p in sec_pieces],
                section_label=lbl,
            )
        return results

    def auto_number_all_sections(self) -> dict[str, FPPSectionValidation]:
        self._push_undo()
        for lbl in self.section_labels():
            if not self.is_section_locked(lbl):
                self._renumber_section(lbl)
        return self.validate_all_sections()

    def validate_assembly(self) -> FPPAssemblyValidation:
        return validate_fpp_section_assembly(
            [(p.section_label, p.points) for p in self.pieces],
            section_order=self.section_labels(),
        )

    def inter_section_seams(self) -> dict[tuple[str, str], list[tuple[Point, Point]]]:
        return inter_section_seam_segments(
            [(p.section_label, p.points) for p in self.pieces],
            section_order=self.section_labels(),
        )

    def section_connected_components(self, section_label: str) -> list[list[int]]:
        """Return connected piece-ID components inside `section_label`."""
        lbl = section_label.strip().upper()
        sec_pieces = self.pieces_in_section(lbl)
        if not sec_pieces:
            return []
        ids = [p.piece_id for p in sec_pieces]
        by_id = {p.piece_id: p for p in sec_pieces}
        adj: dict[int, set[int]] = {pid: set() for pid in ids}
        for i in range(len(ids)):
            pid_a = ids[i]
            pts_a = by_id[pid_a].points
            for j in range(i + 1, len(ids)):
                pid_b = ids[j]
                if _shared_seam_segments(pts_a, by_id[pid_b].points):
                    adj[pid_a].add(pid_b)
                    adj[pid_b].add(pid_a)

        seen: set[int] = set()
        comps: list[list[int]] = []
        for start in ids:
            if start in seen:
                continue
            comp: list[int] = []
            stack = [start]
            seen.add(start)
            while stack:
                cur = stack.pop()
                comp.append(cur)
                for nxt in adj[cur]:
                    if nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)
            comp.sort(key=lambda pid: (by_id[pid].piece_number, pid))
            comps.append(comp)
        return comps

    def split_disconnected_islands(self, section_label: str) -> list[str]:
        """Keep the first island in `section_label` and split extra islands into new sections."""
        lbl = section_label.strip().upper()
        if self.is_section_locked(lbl):
            return []
        comps = self.section_connected_components(lbl)
        if len(comps) <= 1:
            return []
        self._push_undo()
        existing = set(self.section_labels())
        new_labels: list[str] = []
        by_id = {p.piece_id: p for p in self.pieces}
        for island in comps[1:]:
            new_lbl = next_section_label(existing)
            existing.add(new_lbl)
            new_labels.append(new_lbl)
            for pid in island:
                by_id[pid].section_label = new_lbl
                by_id[pid].piece_number += 100
        self._renumber_section(lbl)
        for nl in new_labels:
            self._renumber_section(nl)
        return new_labels

    def merge_section_into(self, source_label: str, target_label: str) -> bool:
        """Move all pieces from `source_label` into `target_label` cleanly."""
        src = source_label.strip().upper()
        dst = target_label.strip().upper()
        if not src or not dst or src == dst:
            return False
        if self.is_section_locked(src) or self.is_section_locked(dst):
            return False
        src_pieces = self.pieces_in_section(src)
        if not src_pieces:
            return False
        self._push_undo()
        offset = max((p.piece_number for p in self.pieces_in_section(dst)), default=0) + 100
        for p in src_pieces:
            p.section_label = dst
            p.piece_number += offset
        self.hidden_sections.discard(src)
        self.locked_sections.discard(src)
        if self.solo_section == src:
            self.solo_section = dst
        self.section_names.pop(src, None)
        self._renumber_section(dst)
        return True

    def reorder_sections(self, new_order: Sequence[str]) -> dict[str, str]:
        """Re-letter existing sections into canonical `A, B, C...` matching `new_order`."""
        current = self.section_labels()
        cleaned: list[str] = []
        for s in new_order:
            u = s.strip().upper()
            if u in current and u not in cleaned:
                cleaned.append(u)
        for s in current:
            if s not in cleaned:
                cleaned.append(s)
        if cleaned == current:
            return {}
        target_labels = [section_index_to_label(i) for i in range(len(cleaned))]
        mapping = dict(zip(cleaned, target_labels, strict=True))
        if all(k == v for k, v in mapping.items()):
            return {}
        if any(k != v and self.is_section_locked(k) for k, v in mapping.items()):
            return {}
        self._push_undo()
        for p in self.pieces:
            if p.section_label in mapping:
                p.section_label = mapping[p.section_label]
        self.hidden_sections = {mapping.get(s, s) for s in self.hidden_sections}
        self.locked_sections = {mapping.get(s, s) for s in self.locked_sections}
        if self.solo_section is not None:
            self.solo_section = mapping.get(self.solo_section, self.solo_section)
        self.section_names = {
            mapping.get(k, k): v for k, v in self.section_names.items() if v
        }
        return mapping

    def swap_piece_order(self, section_label: str, id_a: int, id_b: int) -> bool:
        """Swap manual sewing order numbers between two pieces in `section_label`."""
        lbl = section_label.strip().upper()
        if id_a == id_b or self.is_section_locked(lbl):
            return False
        sec_pieces = self.pieces_in_section(lbl)
        pa = next((p for p in sec_pieces if p.piece_id == id_a), None)
        pb = next((p for p in sec_pieces if p.piece_id == id_b), None)
        if pa is None or pb is None:
            return False
        self._push_undo()
        for idx, p in enumerate(sec_pieces, start=1):
            p.piece_number = idx
        pa.piece_number, pb.piece_number = pb.piece_number, pa.piece_number
        return True

    def set_anchor_piece(self, section_label: str, piece_id: int) -> bool:
        """Set `piece_id` as Piece #1 (anchor) in `section_label` and renumber cleanly."""
        lbl = section_label.strip().upper()
        if self.is_section_locked(lbl):
            return False
        sec_pieces = self.pieces_in_section(lbl)
        target = next((p for p in sec_pieces if p.piece_id == piece_id), None)
        if target is None:
            return False
        val = validate_fpp_section_sewing_order(
            [(p.piece_id, p.points) for p in sec_pieces],
            section_label=lbl,
            preferred_first_id=piece_id,
        )
        self._push_undo()
        by_id = {p.piece_id: p for p in sec_pieces}
        if val.is_valid and val.valid_order and val.valid_order[0] == piece_id:
            for idx, pid in enumerate(val.valid_order, start=1):
                by_id[pid].piece_number = idx
        else:
            others = [p for p in sec_pieces if p.piece_id != piece_id]
            target.piece_number = 1
            for idx, p in enumerate(others, start=2):
                p.piece_number = idx
        return True

    def delete_or_reassign_section(
        self, source_label: str, target_label: str | None = None
    ) -> bool:
        """Reassign `source_label` into `target_label` (or nearest neighbor if None)."""
        src = source_label.strip().upper()
        labels = self.section_labels()
        if src not in labels or len(labels) <= 1 or self.is_section_locked(src):
            return False
        if target_label is not None:
            return self.merge_section_into(src, target_label)
        # Prefer an unlocked neighbor sharing seams with `src`
        src_polys = [p.points for p in self.pieces_in_section(src)]
        best_target: str | None = None
        best_len = -1.0
        for candidate in labels:
            if candidate == src or self.is_section_locked(candidate):
                continue
            cand_polys = [p.points for p in self.pieces_in_section(candidate)]
            seam_len = 0.0
            for pa in src_polys:
                for pb in cand_polys:
                    for a, b in _shared_seam_segments(pa, pb):
                        seam_len += math.hypot(b[0] - a[0], b[1] - a[1])
            if seam_len > best_len:
                best_len = seam_len
                best_target = candidate
        if best_target is None:
            return False
        return self.merge_section_into(src, best_target)

    def remap_color_slots(
        self, remap: dict[int, int], *, clear_fabric_override: bool = False
    ) -> bool:
        """Undoably remap piece color slots using ``{old_slot: new_slot}``."""
        if not remap:
            return False
        changed = any(
            p.color_slot in remap and max(1, int(remap[p.color_slot])) != p.color_slot
            for p in self.pieces
        )
        if not changed:
            return False
        self._push_undo()
        for piece in self.pieces:
            if piece.color_slot in remap:
                target = max(1, int(remap[piece.color_slot]))
                if target != piece.color_slot:
                    piece.color_slot = target
                    if clear_fabric_override:
                        piece.fabric_name = ""
        return True

    def to_pattern(self) -> FPPPattern:
        sections: list[FPPSection] = []
        for idx, lbl in enumerate(self.section_labels(), start=1):
            sec_pieces = self.pieces_in_section(lbl)
            fpp_pieces = [
                FPPPiece(
                    piece_number=i,
                    points=list(p.points),
                    color_slot=p.color_slot,
                    fabric_id=p.fabric_name or None,
                )
                for i, p in enumerate(sec_pieces, start=1)
            ]
            sections.append(
                FPPSection(
                    id=f"sec_{lbl.lower()}_{idx}",
                    label=lbl,
                    x_in=0.0,
                    y_in=0.0,
                    width_in=self.width_in,
                    height_in=self.height_in,
                    rotation_deg=0.0,
                    pieces=fpp_pieces,
                )
            )
        return FPPPattern(
            name=self.name.strip() or "Custom FPP Pattern",
            width_in=self.width_in,
            height_in=self.height_in,
            sections=sections,
            notes=self.notes.strip(),
        )
