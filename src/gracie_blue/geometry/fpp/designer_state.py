from __future__ import annotations

import copy
import math
from collections.abc import Iterable
from dataclasses import dataclass

from gracie_blue.geometry.block_builder import (
    point_in_polygon,
)
from gracie_blue.geometry.fpp.polygon_ops import (
    FPPSectionValidation,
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
        self._undo_stack: list[tuple[list[FPPDesignerPiece], int]] = []
        self._redo_stack: list[tuple[list[FPPDesignerPiece], int]] = []

    def capture_snapshot(self) -> tuple[list[FPPDesignerPiece], int]:
        return (copy.deepcopy(self.pieces), self._next_id)

    def push_manual_undo_snapshot(self, snapshot: tuple[list[FPPDesignerPiece], int]) -> None:
        self._undo_stack.append(snapshot)
        if len(self._undo_stack) > 60:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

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
        self.pieces, self._next_id = self._undo_stack.pop()
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append((copy.deepcopy(self.pieces), self._next_id))
        self.pieces, self._next_id = self._redo_stack.pop()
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

    def piece_at_point(self, pt: Point) -> FPPDesignerPiece | None:
        for p in self.pieces:
            if point_in_polygon(pt, p.points):
                return p
        return None

    def snap_point(
        self,
        pt: Point,
        *,
        grid_divisions: int = 8,
        tolerance: float = 0.035,
    ) -> Point:
        """Snap normalized point to existing piece vertices, edge midpoints, border, or grid."""
        x = max(0.0, min(1.0, float(pt[0])))
        y = max(0.0, min(1.0, float(pt[1])))

        # 1. Existing piece vertices & edge midpoints (highest priority for clean seam joins!)
        best_pt: Point | None = None
        best_d = tolerance
        for piece in self.pieces:
            n = len(piece.points)
            for i in range(n):
                v = piece.points[i]
                dv = math.hypot(x - v[0], y - v[1])
                if dv < best_d:
                    best_d = dv
                    best_pt = v
                nxt = piece.points[(i + 1) % n]
                mid = ((v[0] + nxt[0]) * 0.5, (v[1] + nxt[1]) * 0.5)
                dm = math.hypot(x - mid[0], y - mid[1])
                if dm < best_d * 0.85:
                    best_d = dm
                    best_pt = mid
        if best_pt is not None:
            return best_pt

        # 2. Snap onto any existing piece edge (T-junction clean join)
        edge_pt: Point | None = None
        edge_d = tolerance * 0.75
        for piece in self.pieces:
            n = len(piece.points)
            for i in range(n):
                a, b = piece.points[i], piece.points[(i + 1) % n]
                dx, dy = b[0] - a[0], b[1] - a[1]
                l2 = dx * dx + dy * dy
                if l2 <= 1e-10:
                    continue
                t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
                proj = (a[0] + t * dx, a[1] + t * dy)
                dp = math.hypot(x - proj[0], y - proj[1])
                if dp < edge_d:
                    edge_d = dp
                    edge_pt = (round(proj[0], 5), round(proj[1], 5))
        if edge_pt is not None:
            return edge_pt

        # 3. Optional snap grid
        if grid_divisions >= 2:
            gx = round(x * grid_divisions) / grid_divisions
            gy = round(y * grid_divisions) / grid_divisions
            if math.hypot(x - gx, y - gy) <= tolerance:
                return (round(gx, 5), round(gy, 5))

        # 4. Outer canvas edges
        if x < tolerance:
            x = 0.0
        elif 1.0 - x < tolerance:
            x = 1.0
        if y < tolerance:
            y = 0.0
        elif 1.0 - y < tolerance:
            y = 1.0
        return (round(x, 5), round(y, 5))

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

    def add_split_line(self, p1: Point, p2: Point) -> int:
        """Split every piece crossed by straight segment p1 -> p2; return count of splits."""
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-4:
            return 0
        new_pieces: list[FPPDesignerPiece] = []
        split_count = 0
        affected_sections: set[str] = set()
        next_id = self._next_id

        for piece in self.pieces:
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

        if split_count == 0:
            return 0

        self._push_undo()
        self.pieces = new_pieces
        self._next_id = next_id
        for sec_lbl in affected_sections:
            self._renumber_section(sec_lbl)
        return split_count

    def merge_pieces(self, id_a: int, id_b: int) -> bool:
        """Merge two adjacent pieces into one polygon."""
        if id_a == id_b:
            return False
        pa = next((p for p in self.pieces if p.piece_id == id_a), None)
        pb = next((p for p in self.pieces if p.piece_id == id_b), None)
        if pa is None or pb is None:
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
            self._renumber_section(lbl)
        return self.validate_all_sections()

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
